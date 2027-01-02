'use client';

import { useAuth } from '@clerk/clerk-react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { useAccount } from '@/components/account-provider';
import { useProcessing } from '@/components/processing-provider';
import { CheckIcon, ChecklistIcon, ChevronLeftIcon, LogoutIcon } from '@/components/icons';
import page from '@/components/page.module.css';
import { deadlineText } from '@/lib/format';
import { ATTEMPT_KEY, clearAttempt, readPending, saveSession, writePending } from '@/lib/pending';
import {
	Evaluation,
	Exam,
	ExamQuestion,
	HistoryDetail,
	HistoryMode,
	MAX_HINT_LEVEL,
	MOCK_ACCOUNT,
	askHint,
	askSolution,
	checkQuestion,
	createHistory,
	diagnose,
	getHistory,
	recoverCheck,
	transcribe,
} from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';
import { MathInline, MathText, SolutionText } from './components/math-text';
import { AnswerValue, VoiceMeter, isAnswered, isCorrect, recordAnswer, voiceWav } from './lib/helpers';
import { Tutor, type TutorThread } from './tutor';
import { PlanSheet } from '@/components/plans';
import s from './exam-room.module.css';

const PRACTICE_MODES: HistoryMode[] = ['review', 'practice'];
const HINT_ERROR = 'Chưa lấy được gợi ý.';
export const QUEST_MODES: HistoryMode[] = ['checkpoint', 'obstacle', 'placement', 'skip'];
const TAGS: Record<HistoryMode, string> = {
	exam: 'Đề thi',
	practice: 'Tự luyện',
	review: 'Nhiệm vụ hôm nay',
	checkpoint: 'Vượt trạm',
	obstacle: 'Gỡ bom',
	placement: 'Xác định trình độ',
	skip: 'Học vượt',
};

const clock = (seconds: number) => `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;

function optionTone(question: ExamQuestion, label: string, answer: AnswerValue | undefined, evaluation?: Evaluation) {
	if (!evaluation) return answer === label ? s.selected : '';
	if (answer === label) return evaluation.correct ? s.right : s.wrong;
	return !evaluation.correct && label === question.answer ? s.right : '';
}

type ExamRoomProps = { exam: Exam; mode: HistoryMode; review?: HistoryDetail; retake?: boolean; limit?: number };
type ExamDraft = {
	attemptId: string;
	questions?: ExamQuestion[];
	startedAt: number;
	submittedAt: number | null;
	historyId: string | null;
	index: number;
	answers: Record<string, AnswerValue>;
	checked: Record<string, Evaluation>;
	flags: Record<string, boolean>;
	hints: Record<string, string[]>;
	pendingHint?: string;
	pendingCheck?: string;
};

export function ExamRoom({ exam, mode, review, retake, limit: questionLimit }: ExamRoomProps) {
	const router = useRouter();
	const { account, reload } = useAccount();
	const { submit: submitExam, submitting, savedAttempt, opening, href, discard } = useProcessing();
	const { isSignedIn, userId } = useAuth();
	const guest = !isSignedIn && !MOCK_ACCOUNT;
	const readOnly = !!review;
	const practice = !readOnly && PRACTICE_MODES.includes(mode);
	const dynamic = practice || mode === 'skip';
	const scope = dynamic ? questionLimit ?? 'all' : exam.questions.map(q => q.id).join(',');
	const draftKey = `exam:${userId ?? 'guest'}:${mode}:${exam.exam_id}:${!!retake}:${scope}`;
	const [draft] = useState(() => {
		if (readOnly) return null;
		const saved = readPending<ExamDraft>(draftKey, 'sessionStorage') ??
			(opening.current?.key === draftKey && opening.current.draft.attemptId === savedAttempt ? opening.current.draft as ExamDraft : null);
		return saved?.attemptId && Number.isFinite(saved.startedAt) && (saved.questions ?? exam.questions)[saved.index] ? saved : null;
	});
	const questions = draft?.questions ?? exam.questions;
	const last = questions.length - 1;
	const [attemptId] = useState(() => draft?.attemptId ?? crypto.randomUUID());
	const [startedAt] = useState(() => draft?.startedAt ?? Date.now());
	const [submittedAt, setSubmittedAt] = useState(draft?.submittedAt ?? null);
	const [historyId, setHistoryId] = useState(review?.history_id ?? (MOCK_ACCOUNT ? null : draft?.historyId ?? null));
	const [index, setIndex] = useState(draft?.index ?? 0);
	const [answers, setAnswers] = useState<ExamDraft['answers']>(() => draft?.answers ??
		Object.fromEntries(review?.questions.map((entry) => [entry.question_id, entry.student_answer]) ?? []),
	);
	const [checked, setChecked] = useState<ExamDraft['checked']>(() => draft?.checked ??
		Object.fromEntries(review?.questions.map((entry) => [entry.question_id, entry.evaluation]) ?? []),
	);
	const [flags, setFlags] = useState<ExamDraft['flags']>(draft?.flags ?? {});
	const [hints, setHints] = useState<ExamDraft['hints']>(draft?.hints ?? {});
	const [pendingHint, setPendingHint] = useState<{ id: string; error?: string } | null>(() =>
		draft?.pendingHint ? { id: draft.pendingHint, error: 'Gợi ý bị gián đoạn. Em thử lại ở mức này nhé.' } : null,
	);
	const [solutions, setSolutions] = useState<Record<string, string>>({});
	const [threads, setThreads] = useState<Record<string, TutorThread>>({});
	const [notes, setNotes] = useState<Record<string, VoiceNote | undefined>>({});
	const [tutorOpen, setTutorOpen] = useState(false);
	const [working, setWorking] = useState<string | null>(historyId ? draft?.pendingCheck ?? null : null);
	const [errors, setErrors] = useState<Record<string, string>>({});
	const [storageError, setStorageError] = useState(false);
	const [submitError, setSubmitError] = useState('');
	const [confirmation, setConfirmation] = useState<'leave' | 'end' | 'submit' | null>(null);
	const confirmationDialog = useRef<HTMLDialogElement>(null);
	const article = useRef<HTMLElement>(null);
	const heading = useRef<HTMLDivElement>(null);
	const shown = useRef(index);
	const closed = useRef(false);
	const sending = useRef(false);
	const [now, setNow] = useState(Date.now());
	const [late, setLate] = useState(false);

	const question = questions[index];
	const thread = threads[question.id] ?? { chats: [[]], active: 0, ratings: {} };
	const noteKey = `${review?.history_id}:${question.id}`;
	const answer = answers[question.id];
	const evaluation = checked[question.id];
	const elapsed = Math.floor(((submittedAt ?? now) - startedAt) / 1000);
	const limit = exam.duration_minutes * 60;
	const deadline = !readOnly && exam.deadline ? Date.parse(exam.deadline) : Infinity;
	const pastDue = late || now >= deadline;
	const remaining = limit ? Math.max(0, Math.min(limit - elapsed, Math.ceil((deadline - now) / 1000))) : null;
	const expired = !readOnly && !practice && remaining === 0;
	const frozen = submittedAt !== null || expired;
	const saved = savedAttempt === attemptId;
	const busy = !!working || (!readOnly && !practice && submitting);
	const locked = readOnly || !!evaluation || working === question.id || frozen;
	const error = errors[question.id];
	const answered = (entry: ExamQuestion) => isAnswered(answers[entry.id], entry.type === 'true_false' ? entry.parts.length : 0);
	const answeredCount = questions.filter(answered).length;
	const missing = (entry: ExamQuestion) => {
		if (entry.type !== 'true_false') return 0;
		const value = answers[entry.id];
		return entry.parts.length - (Array.isArray(value) ? value.filter(part => typeof part === 'boolean').length : 0);
	};
	const missingParts = questions.reduce((total, entry) => total + missing(entry), 0);
	const hintLevel = hints[question.id]?.length ?? 0;
	const hintLoading = !!pendingHint && !pendingHint.error;
	const shownPendingHint = pendingHint?.id === question.id ? pendingHint : null;

	useEffect(() => {
		if (readOnly || saved || pastDue || closed.current) return;
		const current: ExamDraft = {
			attemptId, startedAt, submittedAt, historyId, index, answers, checked, flags, hints,
			pendingHint: pendingHint?.id,
			pendingCheck: practice && historyId && working && !checked[working] ? working : undefined,
			questions: dynamic ? questions : undefined,
		};
		setStorageError(!saveSession(draftKey, current));
	}, [readOnly, saved, pastDue, draftKey, attemptId, startedAt, submittedAt, historyId, index, answers, checked, flags, hints, pendingHint?.id, practice, working, dynamic, questions]);

	useEffect(() => {
		if (saved) opening.current = undefined;
	}, [saved, opening]);

	useEffect(() => {
		const id = draft?.pendingCheck;
		if (!id || !draft.historyId || MOCK_ACCOUNT) return;
		const controller = new AbortController();
		const { signal } = controller;
		recoverCheck(exam.exam_id, draft.historyId, id, signal).then(result => {
			if (signal.aborted || !result) return;
			setAnswers(prev => ({ ...prev, [id]: result.student_answer }));
			setChecked(prev => ({ ...prev, [id]: result.evaluation }));
		}).catch(failure => {
			if (!signal.aborted) setErrors(prev => ({ ...prev, [id]: getApiErrorMessage(failure, 'Em hãy kiểm tra lại câu này.') }));
		}).finally(() => {
			if (!signal.aborted) setWorking(null);
		});
		return () => controller.abort();
	}, [draft, exam.exam_id]);

	useEffect(() => {
		if (!storageError || saved) return;
		const warn = (event: BeforeUnloadEvent) => {
			if (!closed.current) event.preventDefault();
		};
		window.addEventListener('beforeunload', warn);
		return () => window.removeEventListener('beforeunload', warn);
	}, [storageError, saved]);

	const clearDraft = () => {
		closed.current = true;
		clearAttempt(draftKey, attemptId);
		discard(attemptId);
	};

	const run = async (task: () => Promise<void>, fallback: string) => {
		setWorking(question.id);
		setErrors(prev => ({ ...prev, [question.id]: '' }));
		try {
			await task();
		} catch (failure) {
			setErrors(prev => ({ ...prev, [question.id]: getApiErrorMessage(failure, fallback) }));
		} finally {
			setWorking(null);
		}
	};

	const confirmSubmit = () => {
		if (busy) return;
		if (frozen || answeredCount === questions.length) submit();
		else setConfirmation('submit');
	};

	const exit = (end: boolean) => {
		if (!readOnly) clearDraft();
		if (end) router.push('/practice');
		else router.back();
	};

	const leave = (end = false) => {
		if (busy) return;
		const unfinished = pendingHint || questions.some(entry => !checked[entry.id] && (answers[entry.id] !== undefined || flags[entry.id] || hints[entry.id]));
		if (readOnly || saved || (!frozen && !unfinished)) exit(end);
		else setConfirmation(end ? 'end' : 'leave');
	};

	useEffect(() => {
		if (shown.current === index) return;
		shown.current = index;
		heading.current?.focus({ preventScroll: true });
		if (article.current && article.current.getBoundingClientRect().top < 0) article.current.scrollIntoView();
	}, [index]);

	useEffect(() => {
		const dialog = confirmationDialog.current;
		if (confirmation && !busy) dialog?.showModal();
		else {
			dialog?.close();
			if (confirmation) setConfirmation(null);
		}
	}, [confirmation, busy]);

	const submit = () => {
		if (sending.current || readOnly || saved) return;
		setSubmitError('');
		if (Date.now() >= deadline) return setLate(true);
		const sentAt = submittedAt ?? (expired ? startedAt + limit * 1000 : Date.now());
		const body = {
			exam_id: exam.exam_id,
			attempt_id: attemptId,
			answers: questions.map((entry) => ({ question_id: entry.id, student_answer: answers[entry.id] ?? '' })),
			duration_seconds: Math.floor((sentAt - startedAt) / 1000),
			mode,
		};
		const quest = QUEST_MODES.includes(mode);
		if (guest && quest) {
			try {
				writePending(ATTEMPT_KEY, body);
			} catch {
				setSubmitError('Chưa lưu được bài. Em kiểm tra dung lượng và quyền lưu dữ liệu rồi nộp lại nhé.');
				return;
			}
			clearDraft();
			const wrong = questions.filter((entry, i) => !isCorrect(entry, body.answers[i].student_answer));
			router.push(`/onboarding?step=streak&correct=${questions.length - wrong.length}&total=${questions.length}`);
			return;
		}
		sending.current = true;
		setSubmittedAt(sentAt);
		submitExam({ body, draftKey, quest, retake }, () => router.push(quest ? '/learning_path' : '/history')).catch(failure => {
			sending.current = false;
			const message = getApiErrorMessage(failure, 'Chưa xác nhận được bài nộp.');
			if (exam.deadline && message === 'Đã hết hạn nộp bài.') setLate(true);
			else setSubmitError(message);
		});
	};

	useEffect(() => {
		if (readOnly || pastDue || (submittedAt !== null && !exam.deadline)) return;
		const timer = setInterval(() => setNow(Date.now()), 1000);
		return () => clearInterval(timer);
	}, [readOnly, pastDue, submittedAt, exam.deadline]);

	useEffect(() => {
		if (expired && !pastDue && !busy && submittedAt === null) submit();
	}, [expired, pastDue, busy, submittedAt]);

	if (exam.deadline && pastDue && !saved && !(submittedAt !== null && submitting)) return (
		<main className={page.main}>
			<div className={page.inner}>
				<h1 className={s.title}><MathInline text={exam.title} /></h1>
				<p role="alert" className={page.error}>Đã hết hạn nộp bài lúc {deadlineText(exam.deadline, account.settings.timezone)}.</p>
				<div className={page.chips}>
					<Link className={page.chip} href="/classes">Về lớp học</Link>
					<Link className={page.chip} href="/history">Xem lịch sử</Link>
				</div>
			</div>
		</main>
	);

	const setAnswer = (value: AnswerValue) => setAnswers((prev) => ({ ...prev, [question.id]: value }));

	const setPart = (part: number, value: boolean) => {
		const parts = Array.isArray(answer) ? [...answer] : question.parts.map(() => null);
		parts[part] = value;
		setAnswer(parts);
	};

	const check = () =>
		run(async () => {
			const id = historyId ?? (await createHistory(exam.exam_id, mode, attemptId)).history_id;
			setHistoryId(id);
			const verdict = await checkQuestion(id, question.id, answer).catch(async failure => {
				const history = await getHistory(id).catch(() => null);
				const saved = history?.questions.find(entry => entry.question_id === question.id);
				if (!saved) throw failure;
				setAnswers(prev => ({ ...prev, [question.id]: saved.student_answer }));
				return saved.evaluation;
			});
			setChecked((prev) => ({ ...prev, [question.id]: verdict }));
			reload();
		}, 'Chưa kiểm tra được câu này.');

	const hint = async () => {
		const id = question.id;
		let text = '';
		setPendingHint({ id });
		try {
			await askHint(id, hintLevel + 1, answer, chunk => { text += chunk; }, hints[id]?.at(-1));
			if (!text.trim()) throw new Error(HINT_ERROR);
			setHints((prev) => ({ ...prev, [id]: [...(prev[id] ?? []), text] }));
			setPendingHint(null);
		} catch (failure) {
			setPendingHint({ id, error: getApiErrorMessage(failure, HINT_ERROR) });
		}
	};

	const solve = () =>
		run(async () => {
			if (!historyId) return;
			const id = question.id;
			let text = '';
			setSolutions((prev) => ({ ...prev, [id]: '' }));
			try {
				await askSolution(historyId, id, (chunk) => {
					text += chunk;
					setSolutions((prev) => ({ ...prev, [id]: text }));
				});
				if (!text.trim()) throw new Error('Chưa nhận được lời giải. Thử lại nha.');
			} catch (failure) {
				setSolutions(({ [id]: _, ...rest }) => rest);
				throw failure;
			}
		}, 'Chưa lấy được lời giải.');

	const next = () => setIndex((i) => Math.min(last, i + 1));

	const primary = readOnly
		? index < last
			? { label: 'Câu tiếp →', action: next }
			: { label: 'Về lịch sử', action: () => router.push('/history') }
		: practice
			? !evaluation
				? { label: working === question.id ? 'ĐANG KIỂM TRA…' : 'KIỂM TRA', action: check, disabled: !answered(question) || busy }
				: index < last
					? { label: 'Câu tiếp →', action: next }
					: { label: 'Hoàn thành', action: () => leave(true) }
			: index < last
				? { label: 'Câu tiếp →', action: next }
				: saved
					? { label: 'Xem kết quả', action: () => router.push(href) }
					: { label: 'Nộp bài', action: confirmSubmit, disabled: busy };

	return (
		<main className={s.main}>
			<div className={s.inner}>
				<header className={s.topbar}>
					<button type="button" className={s.back} onClick={() => leave()} disabled={busy} aria-label="Quay lại">
						<ChevronLeftIcon size={20} strokeWidth={3} />
					</button>
					<div>
						<h1 className={s.title}><MathInline text={exam.title} /></h1>
						<div className={s.meta}>
							<span className={s.tag}>{TAGS[mode]}</span>
							<span>{questions.length} câu</span>
							{exam.duration_minutes > 0 && <span>{exam.duration_minutes} phút</span>}
						</div>
					</div>
				</header>

				<div className={s.progressRow}>
					<span className={s.progress}>
						<span style={{ width: `${(100 * answeredCount) / questions.length}%` }} />
					</span>
					<span className={s.progressCopy}>
						{answeredCount} / {questions.length} câu
					</span>
				</div>

				{storageError && !saved && <div role="alert" className={page.error}>Không lưu được bản nháp trên máy này. Đừng tải lại trang khi đang làm bài.</div>}
				{saved ? <div role="status" className={s.note}>Bài của em đã được chấm. <Link href={href}>Xem kết quả</Link></div>
				: (submittedAt !== null || submitError) && <div role="status" className={submitting ? s.note : page.error}>
					{submitting ? 'Đang gửi bài…' : <>{submitError || 'Chưa xác nhận được bài nộp.'} <button type="button" className={s.retry} onClick={submit}>Nộp lại</button></>}
				</div>}
				{error && <div role="alert" className={`${page.error} ${s.error}`}>{error}</div>}

				<section className={s.layout}>
					<article ref={article} className={s.question}>
						<div className={s.questionHead}>
							<div ref={heading} tabIndex={-1} className={s.questionLabel}>
								<span className={s.questionNum}>{index + 1}</span>
								CÂU {index + 1} / {questions.length}
							</div>
							<div className={s.tools}>
								{!readOnly && (
									<button
										type="button"
										className={`${s.tool} ${flags[question.id] ? s.flagged : ''}`}
										disabled={frozen}
										onClick={() => setFlags((prev) => ({ ...prev, [question.id]: !prev[question.id] }))}
									>
										{flags[question.id] ? 'Bỏ đánh dấu' : 'Đánh dấu câu'}
									</button>
								)}
								{readOnly && (
									<button type="button" className={`${s.tool} ${s.ask}`} onClick={() => setTutorOpen(true)}>
										{account.plan === 'pro' ? 'Hỏi trợ lý' : 'Hỏi trợ lý · PRO'}
									</button>
								)}
								{evaluation && historyId ? (
									solutions[question.id] === undefined && (
										<button type="button" className={`${s.tool} ${s.hint}`} onClick={solve} disabled={busy}>
											Xem lời giải
										</button>
									)
								) : (
									!readOnly &&
									!guest && (
										<button type="button" className={`${s.tool} ${s.hint}`} onClick={hint} disabled={busy || frozen || hintLoading || hintLevel >= MAX_HINT_LEVEL}>
											Gợi ý ({hintLevel}/{MAX_HINT_LEVEL})
										</button>
									)
								)}
							</div>
						</div>

						<div key={question.id} className={s.prompt}>
							<MathText text={question.content} />
						</div>

						{(hintLevel > 0 || shownPendingHint) && (
							<div className={s.hints}>
								{hints[question.id]?.map((text, i) => (
									<div key={i}>
										<strong>Gợi ý {i + 1}:</strong> <MathText text={text} />
									</div>
								))}
								{shownPendingHint && (
									<div aria-live="polite">
										<strong>Gợi ý {hintLevel + 1}:</strong>{' '}
										{shownPendingHint.error ? (
											<>
												{shownPendingHint.error}{' '}
												<button type="button" className={s.retry} disabled={busy || frozen || !!evaluation} onClick={hint}>
													Thử lại
												</button>
											</>
										) : (
											'Đang lấy gợi ý…'
										)}
									</div>
								)}
							</div>
						)}

						{question.type === 'multiple_choice' && (
							<div className={s.options}>
								{question.options.map((option) => {
									const tone = optionTone(question, option.label, answer, evaluation);
									return (
										<button
											key={option.label}
											type="button"
											disabled={locked}
											aria-pressed={answer === option.label}
											className={`${s.option} ${tone}`}
											onClick={() => setAnswer(option.label)}
										>
											<span className={s.letter}>{option.label}</span>
											<span className={s.optionCopy}>
												<MathText text={option.content} />
											</span>
											{tone && <span className={s.mark} aria-hidden="true">{tone === s.wrong ? '✕' : '✓'}</span>}
										</button>
									);
								})}
							</div>
						)}

						{question.type === 'true_false' && (
							<div className={s.options}>
								{question.parts.map((part, i) => {
									const value = Array.isArray(answer) ? answer[i] : null;
									const tone = evaluation ? (evaluation.part_correct[i] ? s.right : s.wrong) : '';
									const graded = readOnly || !!evaluation;
									return (
										<div key={part.label} className={`${s.part} ${tone}`}>
											<div>
												<strong>{part.label})</strong> <MathText text={part.content} />
											</div>
											<div className={s.truth} role="group" aria-label={`Mệnh đề ${part.label}${evaluation ? (evaluation.part_correct[i] ? ', em trả lời đúng' : ', em trả lời chưa đúng') : ''}`}>
												<button type="button" disabled={locked} aria-pressed={value === true} className={value === true ? (graded ? s.yes : s.picked) : ''} onClick={() => setPart(i, true)}>
													Đúng
												</button>
												<button type="button" disabled={locked} aria-pressed={value === false} className={value === false ? (graded ? s.no : s.picked) : ''} onClick={() => setPart(i, false)}>
													Sai
												</button>
											</div>
										</div>
									);
								})}
							</div>
						)}

						{question.type === 'short_answer' && (
							<input
								className={s.short}
								value={typeof answer === 'string' ? answer : ''}
								disabled={locked}
								onChange={(event) => setAnswer(event.target.value)}
								placeholder="Điền đáp số của em…"
							/>
						)}

						{evaluation && (
							<div className={`${s.feedback} ${evaluation.correct ? '' : s.miss}`}>
								<MathText text={evaluation.feedback || (evaluation.correct ? 'Chính xác!' : 'Chưa đúng.')} />
							</div>
						)}

						{solutions[question.id] !== undefined && (
							<div className={s.solution}>
								{solutions[question.id] ? <SolutionText text={solutions[question.id]} /> : <strong role="status">Đang viết lời giải…</strong>}
							</div>
						)}

						<div className={s.foot}>
							<button type="button" className={s.secondary} disabled={index === 0} onClick={() => setIndex(index - 1)}>
								← Câu trước
							</button>
							<button type="button" className={s.primary} disabled={primary.disabled} onClick={primary.action}>
								{primary.label}
							</button>
						</div>
					</article>

					<aside className={s.side}>
						<div className={s.timer}>
							<p className={s.timerLabel}>{review ? 'THỜI GIAN LÀM' : remaining !== null ? 'THỜI GIAN CÒN LẠI' : 'THỜI GIAN'}</p>
							<p className={s.timerValue}>
								{review ? (review.duration_seconds === null ? '--:--' : clock(review.duration_seconds)) : clock(remaining ?? elapsed)}
							</p>
							<p className={s.timerNote}>
								{review ? `Đúng ${review.correct_count}/${review.total_questions} câu` : exam.deadline ? `Hạn nộp ${deadlineText(exam.deadline, account.settings.timezone)}` : 'Cố lên, em đang làm rất ổn!'}
							</p>
						</div>

						<div className={s.navigator}>
							<div className={s.navTitle}>
								Danh sách câu
								<span className={s.navCount}>{answeredCount} đã làm</span>
							</div>
							<div className={s.grid}>
								{questions.map((entry, i) => {
									const verdict = checked[entry.id];
									const left = missing(entry);
									const tone =
										i === index
											? s.current
											: verdict
												? verdict.correct
													? s.right
													: s.wrong
												: flags[entry.id]
													? s.flagged
													: answered(entry)
														? s.answered
														: '';
									return (
										<button key={entry.id} type="button" className={`${s.cell} ${tone}`} onClick={() => setIndex(i)}>
											{String(i + 1).padStart(2, '0')}
											{!readOnly && left > 0 && left < entry.parts.length && <small>còn {left} ý</small>}
										</button>
									);
								})}
							</div>
							<div className={s.legend}>
								{!readOnly && missingParts > 0 && <strong>Còn {missingParts} ý đúng/sai chưa trả lời</strong>}
								<span>
									<i className={s.cur} />
									Đang làm
								</span>
								<span>
									<i />
									{readOnly || practice ? 'Đúng' : 'Đã trả lời'}
								</span>
								<span>
									<i className={s.flag} />
									{readOnly || practice ? 'Sai' : 'Cần xem lại'}
								</span>
							</div>
						</div>

						{review && !guest && evaluation?.correct === false && (
							<VoiceShare
								key={noteKey}
								historyId={review.history_id}
								questionId={question.id}
								note={notes[noteKey]}
								onNote={(note) => setNotes((prev) => ({ ...prev, [noteKey]: note }))}
							/>
						)}

						{readOnly ? (
							<Link href="/history" className={s.submit}>
								VỀ LỊCH SỬ
							</Link>
						) : saved ? (
							<Link href={href} className={s.submit}>XEM KẾT QUẢ</Link>
						) : practice ? (
							<button type="button" className={s.submit} disabled={busy} onClick={() => leave(true)}>
								KẾT THÚC LUYỆN TẬP
							</button>
						) : (
							<button type="button" className={s.submit} disabled={busy} onClick={confirmSubmit}>
								NỘP BÀI & CHẤM NGAY
							</button>
						)}

						<div className={s.note}>
							<strong>Mẹo nhỏ:</strong> Câu khó có thể bỏ qua và quay lại sau. Đừng để một câu giữ chân em quá lâu nhé.
						</div>
					</aside>
				</section>
			</div>

			<dialog ref={confirmationDialog} className={s.confirmDialog} aria-labelledby="exam-confirm-title" aria-describedby="exam-confirm-copy" onCancel={() => setConfirmation(null)} onClose={() => setConfirmation(null)}>
				<div className={s.confirmIcon}>{confirmation === 'submit' ? <ChecklistIcon size={24} /> : <LogoutIcon size={24} />}</div>
				<h2 id="exam-confirm-title">{confirmation === 'submit' ? 'Nộp bài luôn nhé?' : 'Thoát bài làm?'}</h2>
				<p id="exam-confirm-copy">{confirmation === 'submit'
					? `Em còn ${questions.length - answeredCount} câu chưa hoàn tất.${missingParts ? ` Còn ${missingParts} ý đúng/sai chưa trả lời.` : ''} Em có thể quay lại làm tiếp trước khi nộp.`
					: 'Thoát bài sẽ xóa bản nháp trên máy này. Em muốn tiếp tục làm bài chứ?'}</p>
				<div className={s.confirmActions}>
					<button type="button" className={s.primary} autoFocus onClick={() => setConfirmation(null)}>Làm tiếp</button>
					<button type="button" className={s.secondary} disabled={busy} onClick={() => {
						const action = confirmation;
						setConfirmation(null);
						if (action === 'submit') submit();
						else if (action) exit(action === 'end');
					}}>{confirmation === 'submit' ? 'Nộp bài' : 'Thoát bài'}</button>
				</div>
			</dialog>

			{tutorOpen && account.plan !== 'pro' && (
				<PlanSheet title="Hỏi trợ lý dành cho gói Pro" onClose={() => setTutorOpen(false)} run={(task) => run(task, 'Chưa đổi được gói.')} onCheckout={() => setTutorOpen(false)} />
			)}
			{tutorOpen && account.plan === 'pro' && (
				<Tutor
					key={question.id}
					question={question}
					number={index + 1}
					answer={answer}
					thread={thread}
					onThread={(update) => setThreads(prev => ({ ...prev, [question.id]: update(prev[question.id] ?? thread) }))}
					onClose={() => setTutorOpen(false)}
				/>
			)}
		</main>
	);
}

type VoiceNote = 'sent' | 'unclear' | (VoiceMeter & {
	transcript: string;
	pending?: Blob | Blob[];
	sending?: boolean;
	error?: string;
});

function VoiceShare({ historyId, questionId, note, onNote }: {
	historyId: string;
	questionId: string;
	note?: VoiceNote;
	onNote: (note?: VoiceNote) => void;
}) {
	const session = useRef<AbortController | null>(null);
	const [capture, setCapture] = useState<VoiceMeter | 'opening'>();
	const [transcribing, setTranscribing] = useState(false);
	const [error, setError] = useState('');
	const draft = typeof note === 'object' ? note : undefined;
	const meter = capture === 'opening' ? undefined : capture ?? draft;

	useEffect(() => () => session.current?.abort('leave'), []);

	const prepareTranscript = async ({ levels, seconds }: VoiceMeter, pending: Blob | Blob[], transcript = '') => {
		const controller = new AbortController();
		session.current = controller;
		setTranscribing(true);
		onNote({ levels, seconds, pending, transcript });
		try {
			if (pending instanceof Blob) pending = await voiceWav(pending);
			while (pending.length) {
				if (controller.signal.aborted) return;
				const part = await transcribe(pending[0], controller.signal);
				if (controller.signal.aborted) return;
				if (part) transcript = [transcript, part].join(' ').trim();
				pending = pending.slice(1);
				if (pending.length) onNote({ levels, seconds, pending, transcript });
			}
			onNote(transcript ? { levels, seconds, transcript } : 'unclear');
		} catch (failure) {
			if (controller.signal.aborted) return;
			if (failure instanceof DOMException) return onNote('unclear');
			onNote({ levels, seconds, pending, transcript, error: getApiErrorMessage(failure, 'Chưa chuyển được giọng nói thành chữ.') });
		} finally {
			if (session.current === controller) {
				session.current = null;
				setTranscribing(false);
			}
		}
	};

	const start = async () => {
		if (session.current) return;
		if (note === 'unclear') onNote();
		const controller = new AbortController();
		session.current = controller;
		setError('');
		setCapture('opening');
		try {
			const recording = await recordAnswer(controller.signal, (value) => {
				if (session.current === controller) setCapture(value);
			});
			if (session.current !== controller || !recording) return;
			setCapture(undefined);
			if (controller.signal.reason === 'leave') {
				onNote({ levels: recording.levels, seconds: recording.seconds, pending: recording.audio, transcript: '' });
			} else {
				void prepareTranscript(recording, recording.audio);
			}
		} catch (failure) {
			if (session.current !== controller) return;
			if (failure instanceof DOMException) {
				setError(failure.name === 'NotAllowedError' ? 'Em cho phép dùng micro để ghi âm nhé.' : 'Không mở được micro. Em kiểm tra lại nhé.');
			} else {
				setError(getApiErrorMessage(failure, 'Chưa ghi âm được. Em thử lại nhé.'));
			}
		} finally {
			if (session.current === controller) {
				session.current = null;
				setCapture(undefined);
			}
		}
	};

	const cancel = () => {
		session.current?.abort();
		session.current = null;
		setCapture(undefined);
		setTranscribing(false);
		setError('');
		onNote();
	};

	const transcript = draft?.transcript.trim() ?? '';
	const canSend = draft && !draft.pending && !draft.sending && transcript.length > 0 && transcript.length <= 12000;
	const send = async () => {
		if (!canSend) return;
		onNote({ ...draft, sending: true, error: undefined });
		try {
			await diagnose(historyId, questionId, transcript);
			onNote('sent');
		} catch (failure) {
			onNote({ ...draft, error: getApiErrorMessage(failure, 'Chưa gửi được. Em thử lại nhé.') });
		}
	};

	const sent = note === 'sent';
	const opening = capture === 'opening';
	const unclear = note === 'unclear';
	const label = opening ? 'Đang mở micro…' : sent ? 'Đã chia sẻ' : unclear ? 'Chưa nghe rõ · Ghi lại' : 'Chia sẻ cách làm';
	const sendLabel = draft?.sending ? 'Đang gửi' : 'Gửi lời giải thích';
	const status = draft?.sending ? 'Đang gửi' : draft ? 'Em có thể sửa bản chép trước khi gửi.' : 'Đang ghi âm, tối đa 5 phút.';
	return (
		<div role="group" aria-label="Chia sẻ cách làm" onKeyDown={(event) => {
			if (event.key === 'Escape' && event.target instanceof HTMLButtonElement && (capture || draft) && !draft?.sending) cancel();
		}}>
			<div className={`${s.voice} ${sent ? s.sent : unclear ? s.unclear : ''}`}>
				{meter ? (
					<div className={s.capture}>
						<button type="button" aria-label="Hủy bản ghi" title="Hủy bản ghi" disabled={draft?.sending} onClick={cancel}>
							<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6" /></svg>
						</button>
						<span className={s.wave} aria-hidden="true">
							{meter.levels.map((level, i) => <i key={i} style={{ transform: `scaleY(${level})` }} />)}
						</span>
						<span className={s.elapsed}>{clock(meter.seconds)}</span>
						{draft ? (
							<button type="button" className={s.sendVoice} aria-label={sendLabel} disabled={!canSend} onClick={send}>
								{transcribing || draft.sending ? <span className={s.spinner} /> : (
									<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21.5 2.5 15 21l-4-8-8-4 18.5-6.5ZM11 13 21.5 2.5" /></svg>
								)}
							</button>
						) : (
							<button type="button" autoFocus className={s.stopVoice} aria-label="Dừng ghi âm" title="Dừng ghi âm" onClick={() => session.current?.abort()}>
								<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor" /></svg>
							</button>
						)}
					</div>
				) : (
					<button type="button" className={s.record} onClick={start} disabled={sent || opening}>
						{sent ? <CheckIcon /> : (
							<svg viewBox="0 0 24 24" aria-hidden="true">
								<rect x="8.5" y="2" width="7" height="13" rx="3.5" />
								<path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6" />
							</svg>
						)}
						{label}
					</button>
				)}
			</div>
			{draft && !draft.pending && (
				<textarea
					className={s.transcript}
					aria-label="Bản chép lời giải thích"
					rows={3}
					maxLength={12000}
					readOnly={draft.sending}
					value={draft.transcript}
					onChange={(event) => onNote({ ...draft, transcript: event.target.value, error: undefined })}
				/>
			)}
			<span className={transcribing ? s.transcribing : s.voiceStatus} role="status">
				{transcribing ? 'Đang chuyển giọng nói thành chữ…' : draft?.pending ? '' : meter ? status : label}
			</span>
			{(draft?.error || error) && <p className={s.voiceError} role="alert">{draft?.error || error}</p>}
			{draft?.pending && !transcribing && (
				<button type="button" className={s.retry} onClick={() => prepareTranscript(draft, draft.pending!, draft.transcript)}>
					{draft.error ? 'Thử lại' : 'Xem bản chép'}
				</button>
			)}
			{transcript.length > 12000 && <p className={s.voiceError} role="alert">Em rút gọn bản chép còn tối đa 12.000 ký tự nhé.</p>}
		</div>
	);
}
