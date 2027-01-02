'use client';

import Link from 'next/link';
import { useEffect, useId, useRef, useState } from 'react';
import { AgentIcon, PencilIcon } from '@/components/icons';
import { examHref } from '@/lib/format';
import { diagnose, transcribe } from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';
import { type AnswerValue, type VoiceMeter, formatArithmetic, recordAnswer, voiceWav } from './lib/helpers';
import { checkStep, stepCount, stepFor, type Step } from './lib/step-review';
import s from './review-feedback.module.css';

function answerLabel(value: AnswerValue | undefined) {
	if (!Array.isArray(value)) return value?.trim() || 'Bỏ trống';
	return value.map((part, index) =>
		`${String.fromCharCode(97 + index)}) ${part == null ? 'Bỏ trống' : part ? 'Đúng' : 'Sai'}`
	).join(' · ');
}

function StepCheck({ guidance }: { guidance: NonNullable<Awaited<ReturnType<typeof diagnose>>> }) {
	const [index, setIndex] = useState(0);
	const step = stepFor(guidance, index);
	if (!step) return null;
	return (
		<details className={s.tryStep}>
			<summary>{step.title}</summary>
			<StepInputs step={step} key={index} index={index} onNext={index + 1 < stepCount ? () => setIndex(index + 1) : undefined} />
		</details>
	);
}

function StepInputs({ step, index, onNext }: { step: Step; index: number; onNext?: () => void }) {
	const [answers, setAnswers] = useState(() => step.fields.map(() => ''));
	const [feedback, setFeedback] = useState<ReturnType<typeof checkStep>>();
	const fields = useRef<(HTMLInputElement | null)[]>([]);
	const prefix = useId();
	const update = (n: number, value: string) => {
		setAnswers(current => current.map((answer, i) => i === n ? value : answer));
		setFeedback(undefined);
	};
	const toggleSign = (n: number) => {
		// Decimal keyboards on some phones have no minus key.
		const raw = answers[n].trim();
		update(n, /^[-−]/.test(raw) ? raw.slice(1) : '-' + raw.replace(/^\+/, ''));
		fields.current[n]?.focus();
	};
	const check = () => setFeedback(checkStep(step, answers));
	const completed = !!feedback?.correct && !onNext;
	return (
		<fieldset className={s.stepFields}>
			<legend>
				<span className={s.stepProgress}>
					Tự kiểm {index + 1}/{stepCount}
					<span aria-hidden="true">
						{Array.from({ length: stepCount }, (_, i) => (
							<i key={i} className={i < index || (i === index && feedback?.correct) ? s.done : i === index ? s.current : ''} />
						))}
					</span>
				</span>
				{step.prompt}
			</legend>
			<div className={s.answerRow}>
				{step.fields.map(([label], n) => (
					<div className={s.numberField} key={label}>
						<label htmlFor={prefix + n}>{label}</label>
						<input id={prefix + n} ref={el => { fields.current[n] = el; }} type="text" inputMode="decimal"
							autoComplete="off" maxLength={16} value={answers[n]} autoFocus={index > 0 && n === 0}
							onChange={event => update(n, event.target.value)}
							onKeyDown={event => {
								if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
									event.preventDefault();
									event.stopPropagation();
									check();
								}
							}} />
						<button type="button" className={s.sign} aria-label={'Đổi dấu ô ' + label}
							title="Đổi dấu" onClick={() => toggleSign(n)}>±</button>
					</div>
				))}
				{!completed && (feedback?.correct && onNext
					? <button type="button" onClick={onNext}>Thử số khác</button>
					: <button type="button" onClick={check}>Kiểm tra bước này</button>)}
			</div>
			<div role="status" className={feedback?.correct ? s.stepRight : s.stepHint}>
				{feedback && <p><strong>{feedback.correct ? 'Đúng rồi.' : 'Thử lại nhé.'}</strong> {feedback.message}</p>}
				{completed && <p>Em đã làm đúng cả {stepCount} lượt. Hãy thử lại bước này trong bài gốc.</p>}
			</div>
			<p className={s.hint}>Tự kiểm không thay đổi điểm và tiến độ.</p>
		</fieldset>
	);
}

type Guidance = Awaited<ReturnType<typeof diagnose>>;
export type VoiceNote = 'unclear' | (VoiceMeter & {
	transcript: string;
	typed?: boolean;
	result?: Guidance;
	revising?: { transcript: string; result: Guidance };
	pending?: Blob | Blob[];
	sending?: boolean;
	error?: string;
});

export function ReviewFeedback({ historyId, questionId, answer, missedParts, note, onNote }: {
	historyId: string;
	questionId: string;
	answer?: AnswerValue;
	missedParts: string[];
	note?: VoiceNote;
	onNote: (note?: VoiceNote) => void;
}) {
	const session = useRef<AbortController | null>(null);
	const inFlight = useRef(false);
	const message = useRef<HTMLHeadingElement>(null);
	const editor = useRef<HTMLTextAreaElement>(null);
	const follow = useRef(false);
	const [capture, setCapture] = useState<VoiceMeter | 'opening'>();
	const [transcribing, setTranscribing] = useState(false);
	const [error, setError] = useState('');
	const draft = typeof note === 'object' ? note : undefined;
	const meter = capture === 'opening' ? undefined : capture ?? draft;
	const result = draft?.result;
	const editing = !!draft && !draft.pending && result === undefined;

	useEffect(() => () => session.current?.abort('leave'), []);
	useEffect(() => {
		if (!follow.current) return;
		const target = editing && !draft?.sending ? editor.current : result !== undefined ? message.current : null;
		if (target) {
			follow.current = false;
			target.focus({ preventScroll: true });
			target.scrollIntoView({ block: 'nearest' });
		}
	}, [editing, result, draft?.sending]);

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
			follow.current = true;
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

	const restore = () => {
		if (!draft?.revising || draft.sending) return;
		follow.current = true;
		onNote({ ...draft, ...draft.revising, revising: undefined, error: undefined });
	};

	const edit = () => {
		setError('');
		follow.current = true;
		onNote(draft && result !== undefined
			? { ...draft, result: undefined, revising: { transcript: draft.transcript, result } }
			: { typed: true, transcript: '', levels: [], seconds: 0 });
	};

	const transcript = draft?.transcript.trim() ?? '';
	const followUp = draft?.revising?.result?.status === 'clarify' ? draft.revising.result.action : null;
	const unchanged = !!followUp && transcript === draft?.revising?.transcript;
	const canSend = draft && editing && !draft.sending && !unchanged && transcript.length > 0 && transcript.length <= 12000;
	const send = async () => {
		if (!canSend || inFlight.current) return;
		inFlight.current = true;
		onNote({ ...draft, sending: true, error: undefined });
		try {
			const response = await diagnose(historyId, questionId, transcript);
			follow.current = true;
			onNote({ ...draft, result: response, transcript, revising: undefined, error: undefined });
		} catch (failure) {
			onNote({ ...draft, error: getApiErrorMessage(failure, 'Chưa gửi được. Em thử lại nhé.') });
		} finally {
			inFlight.current = false;
		}
	};

	const opening = capture === 'opening';
	const listening = !!capture && !opening;
	const focus = missedParts.length ? `ý ${missedParts.join(', ')}` : '';
	const label = opening ? 'Đang mở micro…' : note === 'unclear' ? 'Chưa nghe rõ · Ghi lại' : 'Chia sẻ cách làm';
	const practice = result?.status === 'guided' && result.knowledge_id && result.practice_question_id
		? `${examHref(result.knowledge_id, 'practice')}&question=${encodeURIComponent(result.practice_question_id)}`
		: null;

	return (
		<section className={s.coach} aria-label="Cùng xem lại cách làm">
			{result !== undefined ? (
				<>
					<div className={s.heading}>
						<AgentIcon size={32} aria-hidden="true" />
						<h2 ref={message} tabIndex={-1}>
							{result?.title ?? 'Đã nhận cách làm của em'}
						</h2>
					</div>
					{result?.concept && (
						<p className={s.topic}>
							{result.prerequisite_for ? 'Kiến thức nền' : 'Ôn lại'} · {result.concept}
						</p>
					)}
					{result?.prerequisite_for && <p className={s.hint}>Ôn phần này trước khi quay lại chủ đề “{result.prerequisite_for}”.</p>}
					<p className={s.action}>{result?.action ?? 'Chưa có nhận xét cho câu này. Em có thể xem lời giải để đối chiếu.'}</p>
					{result?.arithmetic_checks?.length ? (
						<div className={s.calculations}>
							<strong>Phép tính đã kiểm tra</strong>
							{result.arithmetic_checks.map(check => <code key={check}>{formatArithmetic(check)}</code>)}
						</div>
					) : null}
					<details className={s.evidence}>
						<summary>Đối chiếu với bài làm</summary>
						<dl>
							<dt>Em đã trả lời</dt><dd>{answerLabel(answer)}</dd>
							{focus && <><dt>Cần xem lại</dt><dd>{focus}</dd></>}
							<dt>{draft?.typed ? 'Cách làm em viết' : 'Bản chép em đã gửi'}</dt><dd>{transcript}</dd>
						</dl>
						<p>
							{result?.status === 'guided' && typeof result.confidence === 'number' &&
								`Độ tin cậy AI tự ước lượng ${result.confidence.toLocaleString('vi-VN', { maximumFractionDigits: 2 })}/1. `}
							Nhận xét này không thay đổi điểm bài làm.
						</p>
					</details>
					{result?.status === 'guided' && <StepCheck guidance={result} />}
					{result?.status === 'guided' && !practice && <p className={s.hint}>Chưa có câu mới phù hợp trong kho. Em có thể kiểm tra lại bài gốc theo gợi ý trên.</p>}
					{practice && result?.practice_reason && (
						<p className={s.reason}><strong>Vì sao luyện câu này?</strong>{result.practice_reason}</p>
					)}
					<div className={s.buttons}>
						{practice && <Link className={s.go} href={practice} prefetch={false}>Thử một câu mới</Link>}
						<button type="button" className={result?.status === 'clarify' ? s.go : s.textButton} onClick={edit}>
							<PencilIcon size={16} aria-hidden="true" /> {result?.status === 'clarify' ? 'Bổ sung cách làm' : 'Sửa cách làm'}
						</button>
					</div>
				</>
			) : (
				<>
					<div className={s.heading}>
						<AgentIcon size={32} aria-hidden="true" />
						<h2>{followUp ? 'Bổ sung một bước' : focus ? `Em đã làm ${focus} thế nào?` : 'Em đã làm thế nào?'}</h2>
					</div>
					{followUp && <p className={s.action}>{followUp}</p>}
					<p className={s.hint}>
						{followUp ? 'Em sửa hoặc viết tiếp vào phần đã gửi bên dưới.' :
							editing && !draft?.typed ? 'Em kiểm tra lại dấu âm, số mũ và phân số trong bản chép trước khi gửi nhé.' :
							'Kể lại một bước em đã làm để AI giúp em tìm chỗ vướng. Đừng ghi thông tin cá nhân.'}
					</p>
					{!editing && (
						<div className={s.buttons}>
							<div className={`${s.voice} ${note === 'unclear' ? s.unclear : ''}`}>
								{meter ? (
									<div className={s.capture}>
										<button type="button" aria-label="Hủy bản ghi" title="Hủy bản ghi" onClick={cancel}>
											<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6" /></svg>
										</button>
										<span className={s.wave} aria-hidden="true">
											{meter.levels.map((level, i) => <i key={i} style={{ transform: `scaleY(${level})` }} />)}
										</span>
										<span className={s.elapsed}>{Math.floor(meter.seconds / 60)}:{String(meter.seconds % 60).padStart(2, '0')}</span>
										{listening && (
											<button type="button" autoFocus className={s.stopVoice} aria-label="Dừng ghi âm" title="Dừng ghi âm" onClick={() => session.current?.abort()}>
												<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor" /></svg>
											</button>
										)}
									</div>
								) : (
									<button type="button" className={s.record} onClick={start} disabled={opening}>
										<svg viewBox="0 0 24 24" aria-hidden="true">
											<rect x="8.5" y="2" width="7" height="13" rx="3.5" />
											<path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6" />
										</svg>
										{label}
									</button>
								)}
							</div>
							{!meter && !opening && <button className={s.textButton} type="button" onClick={edit}>
								<PencilIcon size={16} aria-hidden="true" /> Nhập bằng chữ
							</button>}
							{draft?.pending && !transcribing && (
								<button type="button" className={s.textButton} onClick={() => prepareTranscript(draft, draft.pending!, draft.transcript)}>
									{draft.error ? 'Thử lại' : 'Xem bản chép'}
								</button>
							)}
						</div>
					)}
					{editing && draft && (
						<>
							<textarea ref={editor} className={s.transcript}
								aria-label={draft.typed ? 'Cách làm của em' : 'Bản chép lời giải thích'}
								placeholder="Em đã dùng công thức nào? Em tính đến bước nào?"
								rows={3} maxLength={12000} readOnly={draft.sending} value={draft.transcript}
								onChange={(event) => onNote({ ...draft, transcript: event.target.value, error: undefined })} />
							<div className={s.buttons}>
								<button type="button" className={s.go} disabled={!canSend} onClick={send}>
									{draft.sending ? <><span className={s.spinner} /> Đang phân tích…</> : 'Gửi lời giải thích'}
								</button>
								{draft.revising && (
									<button type="button" className={s.textButton} disabled={draft.sending} onClick={restore}>Quay lại nhận xét</button>
								)}
								<button type="button" className={s.textButton} disabled={draft.sending} onClick={cancel}>Hủy</button>
							</div>
						</>
					)}
					<p role="status" className={s.status}>
						{transcribing ? 'Đang chuyển giọng nói thành chữ…' : listening ? 'Đang ghi âm, tối đa 5 phút.' :
							draft?.sending ? 'AI đang xem lại cách làm của em.' : ''}
					</p>
					{(draft?.error || error) && <p className={s.voiceError} role="alert">{draft?.error || error}</p>}
					{transcript.length > 12000 && <p className={s.voiceError} role="alert">Em rút gọn bản chép còn tối đa 12.000 ký tự nhé.</p>}
				</>
			)}
		</section>
	);
}
