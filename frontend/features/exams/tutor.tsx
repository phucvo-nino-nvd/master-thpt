'use client';

import { FormEvent, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useAccount } from '@/components/account-provider';
import { CheckIcon, ChevronLeftIcon } from '@/components/icons';
import { AnswerPayload, ChatMessage, ExamQuestion, MOCK_ACCOUNT, readAloud, saveChatFeedback, streamChat } from '@/shared/api/client';
import { getApiErrorMessage, PROMPT_TOO_LONG, RESPONSE_TOO_LONG } from '@/shared/api/error-message';
import { MathText } from './components/math-text';
import { feedbackDetails } from './lib/helpers';
import s from './tutor.module.css';

const PRESETS = [
	['Giải thích lại', 'Giải thích lại câu này theo cách dễ hiểu hơn giúp em.'],
	['Soi lời giải', 'Soi bài làm của em, em sai hoặc thiếu ở bước nào?'],
	['Lý thuyết', 'Câu này dùng kiến thức lý thuyết nào, nhắc lại giúp em.'],
	['Câu tương tự', 'Cho em một câu tương tự để luyện thêm.'],
];

type Reply = { id: string; content: string; at: number; followUps?: Turn[] };
type Turn = { prompt: string; replies: Reply[]; selected: number };
type Feedback = { reasons: string[]; details: string };
type FeedbackState = { draft?: Feedback; saving?: boolean; error?: string };
type Rating = 'up' | Feedback | undefined;
export type TutorThread = {
	chats: Turn[][];
	active: number;
	ratings: Record<string, Rating>;
	drafts?: Record<number, string>;
	feedback?: Record<string, FeedbackState | undefined>;
};

function chatHistory(turns: Turn[]): ChatMessage[] {
	return turns.flatMap<ChatMessage>(({ prompt, replies, selected }) => [
		{ role: 'user', content: prompt },
		{ role: 'assistant', content: replies[selected].content },
	]);
}

function selectReply(turns: Turn[], index: number, choice: number | Reply): Turn[] {
	const { prompt, selected, replies } = turns[index];
	const versions = [...replies];
	// Follow-up questions belong to the version the student saw.
	versions[selected] = { ...replies[selected], followUps: turns.slice(index + 1) };
	const next = typeof choice === 'number' ? choice : versions.push(choice) - 1;
	const { followUps = [], ...reply } = versions[next];
	versions[next] = reply;
	return [...turns.slice(0, index), { prompt, replies: versions, selected: next }, ...followUps];
}

function branchAt(turns: Turn[], index: number): Turn[] {
	return turns.slice(0, index + 1).map(({ prompt, replies, selected }) => ({
		prompt, replies: [replies[selected]], selected: 0,
	}));
}

type TutorProps = {
	question: ExamQuestion;
	number: number;
	answer?: AnswerPayload;
	thread: TutorThread;
	onThread: (update: (current: TutorThread) => TutorThread) => void;
	onClose: () => void;
};

export function Tutor({ question, number, answer, thread, onThread, onClose }: TutorProps) {
	const { name } = useAccount();
	const [pending, setPending] = useState<{ index: number; prompt: string; text: string } | null>(null);
	const [error, setError] = useState('');
	const dialog = useRef<HTMLDialogElement>(null);
	const body = useRef<HTMLDivElement>(null);
	const input = useRef<HTMLTextAreaElement>(null);
	const request = useRef<AbortController | null>(null);
	const stick = useRef(true);
	const { voice, stop, toggle } = useReadAloud();
	const label = String(number).padStart(2, '0');
	const { chats, active, ratings } = thread;
	const turns = chats[active];
	const draft = thread.drafts?.[active] ?? '';
	const setDraft = (value: string) => onThread(current => ({ ...current, drafts: { ...current.drafts, [active]: value } }));

	useLayoutEffect(() => {
		const sheet = dialog.current!;
		sheet.showModal();
		const failed = body.current?.querySelector('[role="alert"]');
		if (failed) {
			stick.current = false;
			failed.scrollIntoView({ block: 'center' });
		}
		return () => {
			request.current?.abort();
			sheet.close();
		};
	}, []);

	useEffect(() => {
		if (stick.current) body.current?.scrollTo({ top: body.current.scrollHeight });
	}, [turns, pending, error]);

	const update = (next: Turn[], sent?: string) => onThread(current => ({
		...current,
		chats: current.chats.map((chat, i) => i === active ? next : chat),
		drafts: sent && current.drafts?.[active] === sent ? { ...current.drafts, [active]: '' } : current.drafts,
	}));

	const openChat = (index: number, branches = chats) => {
		stop();
		setError('');
		stick.current = true;
		onThread(current => ({ ...current, chats: branches, active: index }));
		input.current?.focus();
	};

	const send = async (raw: string, index = turns.length) => {
		const prompt = raw.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, '');
		if (!prompt || request.current) return;
		stick.current = true;
		if (Array.from(prompt).length > 16000) {
			setError(PROMPT_TOO_LONG);
			return;
		}
		const retry = index < turns.length;
		const controller = new AbortController();
		request.current = controller;
		let text = '';
		if (retry) {
			stop();
			input.current?.focus({ preventScroll: true });
		}
		setError('');
		setPending({ index, prompt, text });
		try {
			const history = chatHistory(turns.slice(0, index));
			const id = await streamChat({ message: prompt, history, question_id: question.id, student_answer: answer }, (chunk) => {
				text += chunk;
				setPending({ index, prompt, text });
			}, undefined, controller.signal);
			if (controller.signal.aborted) return;
			if (!/\P{White_Space}/u.test(text)) throw new Error('Trợ lý chưa trả lời được. Em thử lại nhé.');
			if (Array.from(text).length > 64000) throw new Error(RESPONSE_TOO_LONG);
			const reply = { id, content: text, at: Date.now() };
			if (retry) update(selectReply(turns, index, reply));
			else update([...turns, { prompt, replies: [reply], selected: 0 }], raw);
		} catch (failure) {
			if (controller.signal.aborted) return;
			setError(getApiErrorMessage(failure, 'Trợ lý chưa trả lời được. Em thử lại nhé.'));
			if (!retry && !draft) onThread(current => current.drafts?.[active] ? current : {
				...current, drafts: { ...current.drafts, [active]: raw },
			});
		} finally {
			request.current = null;
			setPending(null);
		}
	};

	const rate = async (prompt: string, reply: Reply, rating: Rating) => {
		if (!MOCK_ACCOUNT) {
			await saveChatFeedback({
				reply_id: reply.id, question_id: question.id, prompt, response: reply.content,
				rating: rating === 'up' ? 'up' : rating ? 'down' : null,
				...(typeof rating === 'object' ? rating : {}),
			});
		}
		onThread(current => ({
			...current, ratings: { ...current.ratings, [reply.id]: rating },
			feedback: { ...current.feedback, [reply.id]: undefined },
		}));
	};

	const submit = (event: FormEvent) => {
		event.preventDefault();
		void send(draft);
	};

	return (
		<dialog ref={dialog} className={s.backdrop} aria-labelledby="tutor-title" onCancel={onClose} onClick={onClose}>
			<section className={s.sheet} onClick={(event) => event.stopPropagation()}>
				<header className={s.head}>
					<h2 id="tutor-title">Hỏi trợ lý về câu {label}</h2>
					{chats.length > 1 && (
						<label className={s.branches}>
							<ActionIcon name="branch" />
							<select aria-label="Cuộc trò chuyện" value={active} disabled={!!pending} onChange={(event) => openChat(Number(event.target.value))}>
								{chats.map((_, i) => <option key={i} value={i}>{i === 0 ? 'Bản gốc' : `Nhánh ${i}`}</option>)}
							</select>
						</label>
					)}
					<button type="button" className={s.close} onClick={onClose} aria-label="Đóng trợ lý">
						✕
					</button>
				</header>

				<div
					ref={body}
					className={s.body}
					onScroll={(event) => {
						const el = event.currentTarget;
						stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
					}}
				>
					<div className={s.seed}>
						Em đang hỏi về <strong>Câu {label}</strong>: <MathText text={question.content} />
						{[...question.options, ...question.parts].map((choice, i) => (
							<div key={choice.label} className={`${s.choice} ${answer === choice.label ? s.picked : ''}`}>
								<b>{choice.label}</b>
								<span>
									<MathText text={choice.content} />
								</span>
								{Array.isArray(answer) && answer[i] !== undefined && <em>Em chọn: {answer[i] ? 'Đúng' : 'Sai'}</em>}
							</div>
						))}
					</div>
					{turns.slice(0, pending?.index).map((turn, i) => {
						const reply = turn.replies[turn.selected];
						return (
							<div className={s.turn} key={turn.replies[0].at}>
								<Message student={name} text={turn.prompt} />
								<Message text={reply.content} />
								<TutorActions
									key={reply.id}
									turn={turn}
									disabled={!!pending}
									rating={ratings[reply.id]}
									state={thread.feedback?.[reply.id]}
									onFeedback={state => onThread(current => ({
										...current, feedback: { ...current.feedback, [reply.id]: state },
									}))}
									onRate={(rating) => rate(turn.prompt, reply, rating)}
									voice={voice?.at === reply.at ? voice : null}
									onSpeak={() => void toggle(reply)}
									onRetry={() => void send(turn.prompt, i)}
									onBranch={() => openChat(chats.length, [...chats, branchAt(turns, i)])}
									onVersion={(version) => {
										stop();
										setError('');
										stick.current = false;
										update(selectReply(turns, i, version));
									}}
								/>
							</div>
						);
					})}
					{pending && <Message student={name} text={pending.prompt} />}
					{pending && (pending.text ? (
						<Message text={pending.text} />
					) : (
						<div className={s.typing} role="status">
							<span className={s.dots} aria-hidden="true"><i /><i /><i /></span>
							Trợ lý đang soi lại đáp án của em
						</div>
					))}
					{error && <div role="alert" className={s.error}>{error}</div>}
				</div>

				<form className={s.foot} onSubmit={submit}>
					{turns.length > 0 && !MOCK_ACCOUNT && (
						<small>Khi em đánh giá, hệ thống lưu lượt hỏi đáp này và góp ý của em để huấn luyện trợ lý.</small>
					)}
					<div className={s.pills}>
						{PRESETS.map(([title, message]) => (
							<button key={title} type="button" className={s.pill} disabled={!!pending} onClick={() => void send(message)}>
								{title}
							</button>
						))}
					</div>
					<div className={s.compose}>
						<textarea
							ref={input}
							className={s.input}
							rows={1}
							value={draft}
							placeholder="Hỏi thêm về câu hỏi này…"
							aria-label="Hỏi thêm về câu hỏi này"
							onChange={(event) => setDraft(event.target.value)}
							onKeyDown={(event) => {
								if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
							}}
						/>
						<button type="submit" className={s.send} disabled={!/\P{White_Space}/u.test(draft) || !!pending}>
							GỬI
						</button>
					</div>
				</form>
			</section>
		</dialog>
	);
}

function Message({ student, text }: { student?: string; text: string }) {
	return (
		<div className={`${s.msg} ${student ? s.student : s.ai}`}>
			<span className={s.who}>{student || 'Trợ lý'}</span>
			<div className={s.text}>{student ? text : <MathText text={text} />}</div>
		</div>
	);
}

type Voice = { at: number; loading?: boolean; error?: string };

function useReadAloud() {
	const [voice, setVoice] = useState<Voice | null>(null);
	const current = useRef<AbortController | null>(null);
	const links = useRef(new Map<number, string>());

	useEffect(() => () => current.current?.abort(), []);

	const stop = () => {
		current.current?.abort();
		current.current = null;
		setVoice(null);
	};

	const toggle = async ({ at, content }: Reply) => {
		stop();
		if (voice?.at === at && !voice.error) return;
		const text = content.replace(/\*\*/g, '').trim();
		if (text.length > 5000) {
			setVoice({ at, error: 'Giọng đọc chỉ hỗ trợ tối đa 5.000 ký tự.' });
			return;
		}

		const controller = new AbortController();
		const { signal } = controller;
		current.current = controller;
		setVoice({ at, loading: true });
		const playing = () => { if (!signal.aborted) setVoice({ at }); };
		const done = () => { if (!signal.aborted) stop(); };
		const fail = (error?: unknown) => {
			if (signal.aborted) return;
			links.current.delete(at);
			stop();
			setVoice({ at, error: getApiErrorMessage(error, 'Chưa phát được giọng đọc. Em thử lại nhé.') });
		};

		try {
			if (MOCK_ACCOUNT) {
				const speech = new SpeechSynthesisUtterance(text);
				speech.lang = 'vi-VN';
				speech.onstart = playing;
				speech.onend = done;
				speech.onerror = () => fail();
				signal.addEventListener('abort', () => speechSynthesis.cancel());
				speechSynthesis.speak(speech);
				return;
			}
			const url = links.current.get(at) ?? await readAloud(text, signal);
			if (signal.aborted) return;
			links.current.set(at, url);
			const audio = new Audio(url);
			audio.onplaying = playing;
			audio.onended = done;
			audio.onerror = () => fail();
			signal.addEventListener('abort', () => audio.pause());
			await audio.play();
		} catch (error) {
			fail(error instanceof DOMException ? undefined : error);
		}
	};

	return { voice, stop, toggle };
}

const REASONS = [
	'Sai hoặc thiếu thông tin', 'Không làm theo yêu cầu', 'Lạc đề',
	'Quên ngữ cảnh', 'Phản hồi chậm hoặc bị lỗi', 'Vấn đề an toàn hoặc pháp lý', 'Khác',
];

type ActionProps = {
	turn: Turn;
	disabled: boolean;
	rating: Rating;
	state?: FeedbackState;
	onFeedback: (state: FeedbackState) => void;
	onRate: (rating: Rating) => Promise<void>;
	voice: Voice | null;
	onSpeak: () => void;
	onRetry: () => void;
	onBranch: () => void;
	onVersion: (version: number) => void;
};

function TutorActions({ turn, disabled, rating, state, onFeedback, onRate, voice, onSpeak, onRetry, onBranch, onVersion }: ActionProps) {
	const { account } = useAccount();
	const { replies, selected } = turn;
	const { id, content, at } = replies[selected];
	const { draft, saving = false, error = '' } = state ?? {};
	const [notice, setNotice] = useState('');
	const [feedback, setFeedback] = useState(false);
	const menu = useRef<HTMLDialogElement>(null);
	const [expanded, setExpanded] = useState(false);
	const speaking = voice && !voice.error;
	const readLabel = voice?.loading ? 'Hủy tạo giọng đọc' : speaking ? 'Dừng đọc' : 'Đọc to';
	const disliked = feedback || (rating && rating !== 'up');
	const canOpen = !disabled && (!saving || feedback) && !!id;
	const previous = selected > 0 && !disabled;
	const next = selected < replies.length - 1 && !disabled;

	useEffect(() => {
		if (!notice) return;
		const timer = setTimeout(() => setNotice(''), 2200);
		return () => clearTimeout(timer);
	}, [notice]);

	useEffect(() => {
		if (!expanded) return;
		const dismiss = () => menu.current?.close();
		window.addEventListener('resize', dismiss);
		return () => window.removeEventListener('resize', dismiss);
	}, [expanded]);

	const save = async (value?: Rating) => {
		if (saving) return;
		const pendingDraft = typeof value === 'object' ? value : draft;
		onFeedback({ draft: pendingDraft, saving: true });
		setNotice('');
		try {
			await onRate(value);
			setFeedback(false);
			setNotice(value ? (MOCK_ACCOUNT ? 'Đã lưu tạm' : 'Đã gửi góp ý') : 'Đã xóa góp ý');
		} catch (failure) {
			onFeedback({ draft: pendingDraft, error: getApiErrorMessage(failure, 'Chưa lưu được góp ý. Em kiểm tra kết nối rồi thử lại nhé.') });
		}
	};

	const copy = async (share = false) => {
		try {
			if (share && navigator.share) {
				await navigator.share({ text: content });
				return;
			}
			await navigator.clipboard.writeText(content);
			setNotice(share ? 'Đã sao chép để chia sẻ' : 'Đã sao chép');
		} catch (error) {
			if (error instanceof Error && error.name === 'AbortError') return;
			setNotice(share ? 'Chưa chia sẻ được câu trả lời.' : 'Chưa sao chép được câu trả lời.');
		}
	};

	const openMenu = (button: HTMLButtonElement) => {
		const rect = button.getBoundingClientRect();
		const popup = menu.current!;
		popup.showModal();
		const below = rect.bottom + 4;
		const above = rect.top - popup.offsetHeight - 4;
		popup.style.top = `${Math.max(8, below + popup.offsetHeight <= window.innerHeight - 8 ? below : above)}px`;
		popup.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - popup.offsetWidth - 8))}px`;
		setExpanded(true);
	};

	return (
		<>
			<div className={s.actions} role="group" aria-label="Thao tác với câu trả lời">
				{replies.length > 1 && (
					<div className={s.versions}>
						<button type="button" aria-label="Phiên bản trước" aria-disabled={!previous} onClick={() => previous && onVersion(selected - 1)}>
							<ChevronLeftIcon />
						</button>
						<span aria-live="polite">{selected + 1}/{replies.length}</span>
						<button type="button" aria-label="Phiên bản sau" aria-disabled={!next} onClick={() => next && onVersion(selected + 1)}>
							<ChevronLeftIcon className={s.inverted} />
						</button>
					</div>
				)}
				<button type="button" aria-label="Sao chép" onClick={() => void copy()}>
					{notice === 'Đã sao chép' ? <CheckIcon /> : <ActionIcon name="copy" />}
				</button>
				{!disliked && (
					<button type="button" aria-label="Hữu ích" aria-pressed={rating === 'up'} disabled={disabled || saving || !id} onClick={() => void save(rating ? undefined : 'up')}>
						<ActionIcon name="thumb" />
					</button>
				)}
				{rating !== 'up' && (
					<button type="button" aria-label="Chưa hữu ích" aria-pressed={!!disliked} aria-haspopup="dialog" disabled={!canOpen}
						onClick={() => {
							if (error) onFeedback({ draft });
							setFeedback(true);
						}}>
						<ActionIcon name="thumb" className={s.inverted} />
					</button>
				)}
				<button type="button" aria-label={readLabel} aria-pressed={!!speaking} onClick={onSpeak}>
					{voice?.loading ? <span className={s.spinner} /> : speaking ? <ActionIcon name="stop" /> : <ActionIcon name="speaker" />}
				</button>
				<button type="button" aria-label="Chia sẻ" onClick={() => void copy(true)}><ActionIcon name="share" /></button>
				<button type="button" aria-label="Thêm tùy chọn" aria-expanded={expanded} aria-haspopup="dialog" disabled={disabled} onClick={(event) => openMenu(event.currentTarget)}>
					<ActionIcon name="more" />
				</button>
			</div>
			{notice && <div className={s.notice} role="status">{notice}</div>}
			{error && !feedback && <div className={s.voiceError} role="alert">{error}</div>}
			{voice?.error && <div className={s.voiceError} role="alert">{voice.error}</div>}
			<dialog
				ref={menu}
				className={s.menu}
				aria-label="Tùy chọn câu trả lời"
				onCancel={(event) => event.stopPropagation()}
				onClose={() => setExpanded(false)}
				onClick={(event) => { if (event.target === event.currentTarget) menu.current?.close(); }}
			>
				<time dateTime={new Date(at).toISOString()}>{new Date(at).toLocaleString('vi-VN', { timeZone: account.settings.timezone, dateStyle: 'short', timeStyle: 'short' })}</time>
				<button type="button" onClick={() => { menu.current?.close(); onRetry(); }}><ActionIcon name="retry" /> Thử lại</button>
				<button type="button" onClick={() => { menu.current?.close(); onBranch(); }}><ActionIcon name="branch" /> Tách nhánh trong chat mới</button>
			</dialog>
			{feedback && (
				<FeedbackDialog
					initial={draft ?? (rating === 'up' ? undefined : rating)}
					editing={typeof rating === 'object'}
					saving={saving}
					error={error}
					onClose={draft => { onFeedback({ draft }); setFeedback(false); }}
					onSave={save}
				/>
			)}
		</>
	);
}

function FeedbackDialog({ initial, editing, saving, error, onClose, onSave }: {
	initial?: Feedback;
	editing: boolean;
	saving: boolean;
	error: string;
	onClose: (draft: Feedback) => void;
	onSave: (value?: Feedback) => void;
}) {
	const modal = useRef<HTMLDialogElement>(null);
	const [reasons, setReasons] = useState(initial?.reasons ?? []);
	const [details, setDetails] = useState(initial?.details ?? '');
	const { count, tooLong, details: trimmed } = feedbackDetails(details);
	const invalid = tooLong || (!reasons.length && !trimmed);
	const close = () => { if (!saving) onClose({ reasons, details }); };

	useLayoutEffect(() => {
		const dialog = modal.current!;
		dialog.showModal();
		return () => dialog.close();
	}, []);

	return (
		<dialog
			ref={modal}
			className={s.feedback}
			aria-label="Chia sẻ góp ý"
			onCancel={(event) => { event.stopPropagation(); event.preventDefault(); close(); }}
			onClick={(event) => { if (event.target === event.currentTarget) close(); }}
		>
			<form onSubmit={(event) => { event.preventDefault(); if (!invalid) onSave({ reasons, details: trimmed }); }}>
				<header>
					<h3>Chia sẻ góp ý</h3>
					<button type="button" aria-label="Đóng góp ý" disabled={saving} onClick={close}>✕</button>
				</header>
				<div className={s.reasons} role="group" aria-label="Lý do góp ý">
					{REASONS.map((reason) => {
						const picked = reasons.includes(reason);
						return (
							<button key={reason} type="button" disabled={saving} aria-pressed={picked} onClick={() => setReasons(picked ? reasons.filter((item) => item !== reason) : [...reasons, reason])}>
								{picked ? <CheckIcon /> : <span aria-hidden="true">+</span>}
								{reason}
							</button>
						);
					})}
				</div>
				<textarea aria-label="Chi tiết góp ý" aria-invalid={tooLong} aria-describedby="feedback-limit"
					placeholder="Chia sẻ thêm chi tiết (không bắt buộc)" rows={4} disabled={saving} value={details} onChange={(event) => setDetails(event.target.value)} />
				<p id="feedback-limit">{count.toLocaleString('vi-VN')}/2.000 ký tự</p>
				<p>{MOCK_ACCOUNT ? 'Góp ý chỉ được giữ trong lần xem bài này.' : 'Em đừng ghi tên, số điện thoại hay thông tin riêng tư vào góp ý nhé.'}</p>
				{(tooLong || error) && <div role="alert" className={s.error}>
					{tooLong ? 'Góp ý dài quá 2.000 ký tự. Em hãy viết ngắn hơn trước khi gửi nhé.' : error}
				</div>}
				<footer>
					<button type="submit" disabled={saving} aria-disabled={invalid}>
						{saving ? 'Đang lưu…' : MOCK_ACCOUNT ? 'Lưu tạm' : editing ? 'Cập nhật' : 'Gửi góp ý'}
					</button>
					{editing && <button type="button" disabled={saving} onClick={() => {
						if (window.confirm('Xóa góp ý cho câu trả lời này?')) onSave(undefined);
					}}>Xóa góp ý</button>}
				</footer>
			</form>
		</dialog>
	);
}

const ACTION_ICONS = {
	copy: <><rect x="3" y="7" width="14" height="14" rx="3" /><path d="M7 7V6a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-1" /></>,
	thumb: <><rect x="2.5" y="10" width="3.5" height="11" rx="1.5" /><path d="M9 10c2.6-2.7 3.6-5.1 3.8-7.5 3.4-.5 4 2.4 2.7 6.5h3.6a2.5 2.5 0 0 1 2.4 3.1l-1.7 6.7a3 3 0 0 1-2.9 2.2H11l-2-1z" /></>,
	speaker: <path d="M3.5 8.5H7l5-4.4a.6.6 0 0 1 1 .5v14.8a.6.6 0 0 1-1 .5l-5-4.4H3.5A1.5 1.5 0 0 1 2 14v-4a1.5 1.5 0 0 1 1.5-1.5ZM16.7 8.5a5.5 5.5 0 0 1 0 7M19.7 5.6a9.7 9.7 0 0 1 0 12.8" />,
	stop: <rect x="5" y="5" width="14" height="14" rx="3" fill="currentColor" />,
	share: <path d="M12 15V3m-5 5 5-5 5 5M4 13v4.5A3.5 3.5 0 0 0 7.5 21h9a3.5 3.5 0 0 0 3.5-3.5V13" />,
	more: <><circle cx="4.5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19.5" cy="12" r="1.8" /></>,
	retry: <path d="M21 4v5h-5M3 20v-5h5M4 9a8.5 8.5 0 0 1 14-3l3 3M20 15a8.5 8.5 0 0 1-14 3l-3-3" />,
	branch: <><circle cx="6" cy="5" r="2.5" /><circle cx="18" cy="5" r="2.5" /><circle cx="6" cy="19" r="2.5" /><path d="M6 7.5v9m12-9c0 7-12 2-12 9" /></>,
};

function ActionIcon({ name, className }: { name: keyof typeof ACTION_ICONS; className?: string }) {
	return (
		<svg className={className} width="16" height="16" viewBox="0 0 24 24" fill={name === 'more' ? 'currentColor' : 'none'}
			stroke={name === 'more' ? 'none' : 'currentColor'} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
			{ACTION_ICONS[name]}
		</svg>
	);
}
