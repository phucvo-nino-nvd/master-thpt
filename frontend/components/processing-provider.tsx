'use client';

import { useAuth } from '@clerk/clerk-react';
import { isAxiosError } from 'axios';
import { useRouter } from 'next/navigation';
import { createContext, useContext, useEffect, useRef, useState, type MutableRefObject, type ReactNode } from 'react';
import { clearAttempt, gradingDraft, gradingKeyFor, readPending, saveSession } from '@/lib/pending';
import { pendingSources } from '@/lib/processing';
import { questResultHref } from '@/lib/quest';
import { useAccount } from './account-provider';
import {
	MOCK_ACCOUNT, approveIngestSource, pollGrading, getProcessingSnapshot, rejectIngestSource, requestPractice, setIngestMode, submitExam,
	type PracticeUpdate, type ProcessingSnapshot, type SubmitExamBody, type SubmitExamResponse,
} from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';

type Submission = {
	body: SubmitExamBody & { attempt_id: string };
	draftKey: string;
	quest: boolean;
	retake?: boolean;
};

type ProcessingContextValue = {
	snapshot: ProcessingSnapshot | null;
	submitting: boolean;
	savedAttempt: string | null;
	opening: MutableRefObject<ReturnType<typeof gradingDraft>>;
	result: SubmitExamResponse | null;
	href: string;
	error: string;
	busy: boolean;
	remaining: number;
	enabled: boolean;
	refresh: () => void;
	submit: (submission: Submission, onAccepted?: () => void) => Promise<SubmitExamResponse>;
	discard: (attemptId: string) => void;
	retry: (() => void) | null;
	dismiss: () => void;
	changeMode: (manual: boolean) => Promise<boolean>;
	process: (urls: string[], approve: boolean) => Promise<boolean>;
	request: (query: string) => Promise<PracticeUpdate | null>;
};

const ProcessingContext = createContext<ProcessingContextValue | null>(null);
const pause = (signal: AbortSignal) => new Promise<void>((resolve, reject) => {
	if (signal.aborted) { reject(signal.reason); return; }
	const abort = () => { clearTimeout(timer); reject(signal.reason); };
	const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve(); }, 2000);
	signal.addEventListener('abort', abort, { once: true });
});

export function ProcessingProvider({ children }: { children: ReactNode }) {
	const router = useRouter();
	const { isLoaded, isSignedIn, userId } = useAuth();
	const { account, loading, reload } = useAccount();
	const enabled = !!isLoaded && (!!isSignedIn || MOCK_ACCOUNT) && !loading && account.role !== 'teacher';
	const [snapshot, setSnapshot] = useState<ProcessingSnapshot | null>(null);
	const [submitting, setSubmitting] = useState(false);
	const [savedAttempt, setSavedAttempt] = useState<string | null>(null);
	const [result, setResult] = useState<SubmitExamResponse | null>(null);
	const [href, setHref] = useState('');
	const [error, setError] = useState('');
	const [connectionError, setConnectionError] = useState('');
	const [busy, setBusy] = useState(false);
	const [remaining, setRemaining] = useState(0);
	const [version, setVersion] = useState(0);
	const operation = useRef<AbortController | null>(null);
	const generation = useRef(0);
	const latestRequest = useRef(0);
	const failed = useRef<Submission | null>(null);
	const opening = useRef<ReturnType<typeof gradingDraft>>();
	const gradingKey = gradingKeyFor(userId);

	async function read(signal: AbortSignal) {
		const request = ++latestRequest.current;
		const next = await getProcessingSnapshot(signal);
		if (!signal.aborted && request === latestRequest.current) {
			setSnapshot(next);
			setConnectionError('');
		}
		return next;
	}

	useEffect(() => {
		const owner = ++generation.current;
		failed.current = null;
		setSavedAttempt(null);
		setSnapshot(null); setResult(null); setHref(''); setError(''); setConnectionError(''); setSubmitting(false); setBusy(false); setRemaining(0);
		const pending = enabled && readPending<Submission>(gradingKey, 'sessionStorage');
		// The result can arrive and clear the draft before the exam page has mounted.
		opening.current = pending && location.pathname.startsWith('/exams/') ? gradingDraft(userId) : undefined;
		if (pending && pending.body?.attempt_id) queueMicrotask(() => {
			if (owner === generation.current) void submit(pending, undefined, true).catch(() => {});
		});
		return () => { generation.current++; operation.current?.abort(); operation.current = null; };
	}, [userId, enabled]);

	useEffect(() => {
		if (!enabled) return;
		const controller = new AbortController();
		let timer: ReturnType<typeof setTimeout>;
		const poll = async () => {
			let delay = 10000;
			try {
				const next = await read(controller.signal);
				if (next.practice.stage || next.grading.exam_id || operation.current) delay = 2000;
			} catch (failure) {
				if (!controller.signal.aborted) setConnectionError(getApiErrorMessage(failure, 'Không tải được tiến trình.'));
			} finally {
				if (!controller.signal.aborted) timer = setTimeout(poll, delay);
			}
		};
		void poll();
		return () => { controller.abort(); clearTimeout(timer); };
	}, [enabled, userId, version]);

	const refresh = () => { setError(''); setVersion((value) => value + 1); };

	async function mutate(task: (signal: AbortSignal) => Promise<void>) {
		if (!enabled || operation.current) return false;
		const controller = new AbortController();
		operation.current = controller;
		setBusy(true); setError('');
		try {
			await task(controller.signal);
			return true;
		} catch (failure) {
			if (!controller.signal.aborted) setError(getApiErrorMessage(failure, 'Chưa xử lý được nguồn. Tải lại trạng thái để kiểm tra.'));
			return false;
		} finally {
			if (!controller.signal.aborted) {
				operation.current = null;
				setBusy(false); setRemaining(0); setVersion((value) => value + 1);
			}
		}
	}

	async function process(urls: string[], approve: boolean) {
		return mutate(async (signal) => {
			const unique = [...new Set(urls)];
			for (const [index, url] of unique.entries()) {
				setRemaining(unique.length - index);
				if (!approve) { await rejectIngestSource(url, signal); await read(signal); continue; }
				const deadline = Date.now() + 20 * 60 * 1000;
				let accepted = false;
				while (!signal.aborted) {
					const state = await read(signal);
					const queued = pendingSources(state.ingest).some((source) => source.url === url);
					if (!queued && !state.practice.stage) break;
					if (Date.now() > deadline) throw new Error('Nguồn xử lý lâu hơn dự kiến. Tải lại trạng thái trước khi duyệt tiếp.');
					if (queued && !state.practice.stage && !accepted) {
						try { await approveIngestSource(url, signal); accepted = true; }
						catch (failure) { if (!isAxiosError(failure) || failure.response?.status !== 409) throw failure; }
					}
					await pause(signal);
				}
			}
		});
	}

	function discard(attemptId: string) {
		if (failed.current?.body.attempt_id === attemptId) {
			failed.current = null;
			setError('');
		}
		if (readPending<Submission>(gradingKey, 'sessionStorage')?.body?.attempt_id === attemptId) saveSession(gradingKey, null);
	}

	async function submit(submission: Submission, onAccepted?: () => void, resume = false) {
		const { body, draftKey, quest, retake } = submission;
		const owner = generation.current;
		let accepted = false;
		let navigate = onAccepted;
		failed.current = null;
		setSubmitting(true); setResult(null); setSavedAttempt(null); setHref(''); setError('');
		try {
			const response = resume ? await pollGrading(body) : await submitExam(body, () => {
				accepted = true;
				if (owner !== generation.current) return;
				// Keep the room open until the result if a reload would lose the retry.
				if (saveSession(gradingKey, submission)) {
					navigate?.();
					navigate = undefined;
				}
			}).catch(async failure => {
				if (!isAxiosError(failure) || failure.response?.status !== 409) throw failure;
				// Another tab may have submitted different answers for this attempt.
				const recorded = await pollGrading(body).catch(() => null);
				if (!recorded) throw failure;
				navigate = () => router.replace(`/history/${encodeURIComponent(recorded.history_id)}`);
				return recorded;
			});
			if (owner === generation.current) {
				clearAttempt(draftKey, body.attempt_id);
				saveSession(gradingKey, null);
				reload();
				setSavedAttempt(body.attempt_id);
				setResult(response);
				setHref(quest ? questResultHref(body.exam_id, response.correct_count, body.answers.length, retake)
					: `/history/${encodeURIComponent(response.history_id)}`);
				navigate?.();
			}
			return response;
		} catch (failure) {
			if (owner === generation.current && (accepted || !onAccepted)) {
				const forbidden = submission.body.exam_id.startsWith('assignment:') && isAxiosError(failure) && failure.response?.status === 403;
				if (!forbidden) failed.current = submission;
				setError(getApiErrorMessage(failure, 'Chưa nhận được kết quả chấm. Bấm Nộp lại để chấm tiếp.'));
			}
			throw failure;
		} finally {
			if (owner === generation.current) { setSubmitting(false); setVersion((value) => value + 1); }
		}
	}

	const retry = failed.current && !submitting ? () => { void submit(failed.current!).catch(() => {}); } : null;

	return <ProcessingContext.Provider value={{ snapshot, submitting, savedAttempt, opening, result, href, error: error || connectionError, busy, remaining, enabled, refresh, submit, discard, retry, process,
		dismiss: () => { setResult(null); setHref(''); },
		changeMode: (manual) => mutate(async (signal) => { await setIngestMode(manual, signal); await read(signal); }),
		request: async (query) => {
			let update: PracticeUpdate | null = null;
			const ok = await mutate(async (signal) => { update = await requestPractice(query, signal); await read(signal); });
			return ok ? update : null;
		},
	}}>{children}</ProcessingContext.Provider>;
}

export function useProcessing() {
	const context = useContext(ProcessingContext);
	if (!context) throw new Error('ProcessingProvider is missing.');
	return context;
}
