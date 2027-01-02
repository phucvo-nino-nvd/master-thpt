import axios, { type AxiosAdapter } from 'axios';
import { getApiErrorMessage, RESPONSE_TOO_LONG } from './error-message.ts';

export const MOCK_ACCOUNT = process.env.MOCK_ACCOUNT?.toLowerCase() === 'true';

type QuestionType = 'multiple_choice' | 'true_false' | 'short_answer';

export type ExamQuestion = {
	id: string;
	section: string;
	number: number;
	type: QuestionType;
	content: string;
	options: { label: string; content: string }[];
	parts: { label: string; content: string; solution?: string }[];
	images: { url: string; alt?: string | null }[];
	answer: string | boolean[];
};

export type ReviewFocus = { knowledge: string | null; reason: string | null; seconds_per_question: number };

export type Exam = {
	exam_id: string;
	title: string;
	subject: string;
	grade: number;
	total_questions: number;
	duration_minutes: number;
	deadline?: string;
	questions: ExamQuestion[];
	focus?: ReviewFocus;
};

export type DocumentItem = {
	id: string;
	title: string;
	subject: string;
	grade: number;
	year: number | null;
	source: string;
	total_questions: number;
	duration: number;
	is_completed: boolean;
};

export type PracticeUpdate = { sets: DocumentItem[]; authoring: boolean };

export type AnswerPayload = string | Array<boolean | null>;

export type Evaluation = {
	score: number;
	correct: boolean;
	part_correct: boolean[];
	feedback: string;
};

export type HistoryMode = 'exam' | 'practice' | 'placement' | 'checkpoint' | 'obstacle' | 'review' | 'skip';

export type SubmitExamBody = {
	exam_id: string;
	attempt_id?: string;
	answers: { question_id: string; student_answer: AnswerPayload }[];
	duration_seconds?: number;
	mode?: HistoryMode;
	guest?: boolean;
};

export type SubmitExamResponse = {
	exam_id: string;
	history_id: string;
	total_score: number;
	correct_count: number;
	per_question: Record<string, Evaluation>;
};
export type GradingStatus = { exam_id: string | null; result?: SubmitExamResponse | null; error?: string | null };

type HistoryItem = {
	history_id: string;
	exam_id: string;
	mode: HistoryMode;
	total_score: number;
	correct_count: number;
	total_questions: number;
	duration_seconds: number | null;
	created_at: string;
};

export type HistoryDetail = HistoryItem & {
	questions: { question_id: string; student_answer: AnswerPayload; evaluation: Evaluation }[];
};

export type KnowledgeNode = {
	id: string;
	label: string;
	grade: number;
	status: 'weak' | 'learning' | 'mastered' | 'untouched';
	score: number | null;
};

export type KnowledgeGraph = {
	nodes: KnowledgeNode[];
	edges: { source: string; target: string; relation: string }[];
	streak: number;
};

type QuestStatus = 'passed' | 'current' | 'blocked' | 'locked';

export type QuestStation = {
	id: string;
	name: string;
	total_questions: number;
	status: QuestStatus;
};

export type QuestStage = QuestStation & { stations: QuestStation[] };

export type Quest = {
	placement: { done: boolean; grade: number | null; probe: string | null; start: string | null };
	current: string | null;
	obstacle: { id: string; depth: number; knowledge_ids: string[]; total_questions: number } | null;
	missing: string[];
	skip_review: string[];
	stages: QuestStage[];
};

type Plan = 'free' | 'pro';

export type Account = {
	role: 'student' | 'teacher';
	name: string;
	grade: number | null;
	goal: number | null;
	avatar: number;
	plan: Plan;
	joined_at: string | null;
	xp: number;
	streak: number;
	kept_today: boolean;
	week: boolean[];
	daily: { id: string; title: string; current: number; target: number }[];
	gains: { name: string; from: number; to: number }[];
	activity: { date: string; count: number }[];
	saved_exam_ids: string[];
	settings: { remind: boolean; sound: boolean; minutes: number; timezone: string };
};

export type AccountUpdate = Partial<Omit<Account, 'settings'>> & { settings?: Partial<Account['settings']> };

type IngestSource = { url: string; title: string; score: number };
export type IngestState = {
	manual: boolean;
	batches: { request: { concept: string; grade: number }; docs: IngestSource[] }[];
};
export type PracticeStatus = { concept: string | null; stage: string | null; step: number; total: number };
export type ProcessingSnapshot = { ingest: IngestState; practice: PracticeStatus; grading: GradingStatus };

export const MAX_HINT_LEVEL = 3;

const mockAdapter: AxiosAdapter = (config) => import('./mock').then(({ handle }) => handle(config));

const api = axios.create({
	baseURL: process.env.NEXT_PUBLIC_API_URL?.trim() || '/api',
	timeout: 180000,
	adapter: MOCK_ACCOUNT ? mockAdapter : undefined,
});

type TokenGetter = () => Promise<string | null>;

let getToken: TokenGetter | null = null;

export function setClerkToken(getter: TokenGetter | null) {
	getToken = getter;
}

api.interceptors.request.use(async (config) => {
	const token = await getToken?.();

	if (token) {
		config.headers.set('Authorization', `Bearer ${token}`);
	}

	return config;
});

const get = <T>(url: string, params?: object) => api.get<T>(url, { params }).then((res) => res.data);
const post = <T>(url: string, body?: object) => api.post<T>(url, body).then((res) => res.data);

export const getAccount = () => get<Account>('/me');
export const updateAccount = (body: AccountUpdate) => api.patch<Account>('/me', body).then((res) => res.data);

export const getPushKey = () => get<{ public_key: string }>('/push/key');
export const subscribeDevice = (endpoint: string) => api.put('/push/subscription', { endpoint }, { timeout: 10000 });
export const unsubscribeDevice = (endpoint: string) => api.delete('/push/subscription', { data: { endpoint }, timeout: 2000 });

export type ClassAssignment = { id: string; title: string; duration: number; count: number; member_ids?: string[]; deadline?: string; submitted?: boolean };
export type AssignmentResults = {
	total: number; submitted: number; grading: number; graded: number; missing: number;
	average: number | null;
	students: (ClassMember & { status: 'grading' | 'graded' | 'missing'; score: number | null })[];
};
export type Classroom = { id: string; name: string; grade: number; teacher_name: string; assignments?: ClassAssignment[] };
export type ClassMember = { id: string; name: string };
export type TeacherClass = Classroom & { invite_code: string; students: ClassMember[] };
type ClassResult = { score: number | null; mastery: number | null };
export type ClassDashboard = {
	class_id: string;
	weekly: (ClassResult & { week: string; date: string; graded: number })[];
	topics: {
		id: string; name: string; mastery: number | null; count: number; answered: number;
		mistakes: Record<string, { wrong: number; total: number; assignments: string[] }>;
	}[];
	students: Record<string, ClassResult>;
};

export const getClasses = () => get<Classroom[]>('/classes');
export const getTeacherClasses = () => get<TeacherClass[]>('/classes');
export const getClassDashboard = (id: string, week?: string) =>
	get<ClassDashboard>(`/classes/${encodeURIComponent(id)}/dashboard`, { week });
export const getAssignmentResults = (classId: string, assignmentId: string) =>
	get<AssignmentResults>(`/classes/${encodeURIComponent(classId)}/assignments/${encodeURIComponent(assignmentId)}/results`);
export const assignWorksheet = (id: string, sheet: ({ document_id: string } | { title: string; duration: number; questions: object[] }) & { tags?: string[][]; member_ids?: string[]; deadline: string }) =>
	post<ClassAssignment>(`/classes/${encodeURIComponent(id)}/assignments`, sheet);
export const createClass = (name: string, grade: number, teacher_name: string) =>
	post<TeacherClass>('/classes', { name, grade, teacher_name });
export const renewInvite = (id: string) => post<{ invite_code: string }>(`/classes/${encodeURIComponent(id)}/invite`);
export const previewClass = (code: string) => post<Classroom & { joined: boolean }>('/classes/preview', { code });
export const joinClass = (code: string, student_name: string) => post<Classroom>('/classes/join', { code, student_name });
export const removeMember = (id: string, memberId: string) =>
	api.delete<void>(`/classes/${encodeURIComponent(id)}/members/${encodeURIComponent(memberId)}`).then(res => res.data);
export const leaveClass = (id: string) => removeMember(id, 'me');

export const getDocuments = () => get<DocumentItem[]>('/documents');
export const getDocument = (id: string, historyId?: string) =>
	get<Exam>(`/documents/${encodeURIComponent(id)}`, historyId ? { history_id: historyId } : undefined);
export const getTeacherQuestions = (knowledgeId?: string) =>
	get<{
		topics: { id: string; name: string; count: number }[];
		questions: (ExamQuestion & { source_title: string })[];
	}>('/teacher/questions', knowledgeId ? { knowledge_id: knowledgeId } : undefined);
export const getReview = () => get<Exam>('/review');
export const getKnowledgeGraph = () => get<KnowledgeGraph>('/knowledge_graph');

export const getQuest = () => get<Quest>('/quest');
export const getQuestTest = (id: string) => get<Exam>(`/quest/${encodeURIComponent(id)}`);
export const startPath = () => post<Quest>('/quest/start');
export const resetQuest = () => post<Quest>('/quest/reset');

export async function submitExam(body: SubmitExamBody, onAccepted?: () => void) {
	const status = (await api.post<GradingStatus>('/exams/submit', body)).data;
	if (status.exam_id || status.result) onAccepted?.();
	return pollGrading(body, status);
}

const gradingStatus = (attempt_id?: string, signal?: AbortSignal) =>
	api.get<GradingStatus>('/exams/grading-status', { params: { attempt_id }, signal, timeout: 10000 }).then(response => response.data);

export async function pollGrading(body: SubmitExamBody, status?: GradingStatus) {
	while (!status || status.exam_id) {
		if (status) await new Promise((resolve) => setTimeout(resolve, 2000));
		status = await gradingStatus(body.attempt_id);
	}
	if (status.result?.exam_id !== body.exam_id) throw new Error(status.error || 'Chưa chấm xong bài. Bấm Nộp lại để chấm tiếp.');
	return status.result;
}

export async function recoverCheck(examId: string, historyId: string, questionId: string, signal: AbortSignal, limit = 60000) {
	// One deadline covers every request and pause, so a silent server cannot keep the room busy.
	const deadline = AbortSignal.any([signal, AbortSignal.timeout(limit)]);
	// The original check may still be writing its result. A failed read says nothing, so ask again.
	while (!deadline.aborted) {
		try {
			const { exam_id } = await gradingStatus(undefined, deadline);
			const history = await getHistory(historyId, deadline);
			const result = history.questions.find(entry => entry.question_id === questionId);
			if (result || exam_id !== examId) return result;
		} catch {
			signal.throwIfAborted();
		}
		await new Promise(resolve => setTimeout(resolve, 1000));
	}
	signal.throwIfAborted();
	throw new Error('Chưa lấy được kết quả câu này. Em kiểm tra mạng rồi bấm Kiểm tra lại nhé.');
}

export async function getProcessingSnapshot(signal?: AbortSignal): Promise<ProcessingSnapshot> {
	const config = { signal, timeout: 10000 };
	const [ingest, practice, grading] = await Promise.all([
		api.get<IngestState>('/ingest', config),
		api.get<PracticeStatus>('/practice/status', config),
		api.get<GradingStatus>('/exams/grading-status', config),
	]);
	return { ingest: ingest.data, practice: practice.data, grading: grading.data };
}

export const setIngestMode = (manual: boolean, signal?: AbortSignal) =>
	api.post<IngestState>('/ingest/mode', null, { params: { manual }, signal }).then((response) => response.data);
export const approveIngestSource = (url: string, signal?: AbortSignal) =>
	api.post<IngestState>('/ingest/approve', null, { params: { url }, signal }).then((response) => response.data);
export async function readWorksheet(file: File, provider: 'datalab' | 'smartreader', signal: AbortSignal) {
	if (MOCK_ACCOUNT) throw new Error('Cần kết nối backend để đọc đề tự động.');
	const body = new FormData();
	body.append('file', file);
	const { data } = await api.post<Exam & { warnings?: string[]; pages_read?: number }>('/ingest/approve', body, { params: { provider }, signal, timeout: 360000 });
	return data;
}
export const rejectIngestSource = (url: string, signal?: AbortSignal) =>
	api.delete<IngestState>('/ingest', { params: { url }, signal }).then((response) => response.data);
export const requestPractice = (request: string, signal?: AbortSignal) =>
	api.post<PracticeUpdate>('/practice/update', { request }, { signal }).then((response) => response.data);
export const getPracticeSets = (query: string) => get<DocumentItem[]>('/practice/sets', { query });
export const createHistory = (exam_id: string, mode: HistoryMode, attempt_id: string) =>
	post<{ history_id: string }>('/history', { exam_id, mode, attempt_id });
export const checkQuestion = (history_id: string, question_id: string, student_answer: AnswerPayload) =>
	post<Evaluation>('/practice/check-question', { history_id, question_id, student_answer });

export const getHistoryList = () => get<HistoryItem[]>('/history');
export const getHistory = (id: string, signal?: AbortSignal) =>
	api.get<HistoryDetail>(`/history/${encodeURIComponent(id)}`, { signal }).then((response) => response.data);

export const askHint = (question_id: string, level: number, student_answer: AnswerPayload | undefined, onChunk: (text: string) => void, previous_hint?: string) =>
	stream('/hints', { question_id, level, student_answer, previous_hint: previous_hint?.slice(0, 4000) }, onChunk);
export const askSolution = (history_id: string, question_id: string, onChunk: (text: string) => void) =>
	stream('/solutions', { history_id, question_id }, onChunk);

export type ChatMessage = { role: 'user' | 'assistant'; content: string };
type ChatBody = { message: string; history: ChatMessage[]; question_id: string; student_answer?: AnswerPayload };

export const readAloud = (text: string, signal: AbortSignal) =>
	api.post<{ audio_url: string }>('/voice/tts', { text }, { signal }).then((response) => response.data.audio_url);

export async function transcribe(audio: Blob, signal?: AbortSignal) {
	const body = new FormData();
	body.append('audio', audio, 'answer.wav');
	try {
		const { data: { transcript } } = await api.post<{ transcript: string }>('/voice/stt', body, { signal });
		return typeof transcript === 'string' ? transcript.trim() : '';
	} catch (failure) {
		if (axios.isAxiosError(failure) && failure.response?.status === 422 && failure.response.headers?.['x-stt-result'] === 'no-speech') return '';
		throw failure;
	}
}

export type ReviewGuidance = {
	status: 'guided' | 'clarify';
	title: string;
	action: string;
	concept: string | null;
	prerequisite_for: string | null;
	knowledge_id: string | null;
	practice_question_id: string | null;
	practice_reason: string | null;
	arithmetic_checks: string[];
};

type DiagnosisResponse = {
	diagnoses: Record<string, { error_type: string; confidence: number; knowledge_id: string | null } | null>;
	feedback?: Record<string, ReviewGuidance>;
};

export async function diagnose(history_id: string, question_id: string, transcript: string) {
	const data = await post<DiagnosisResponse>('/learner/diagnose', {
		history_id, transcripts: [{ question_id, transcript }], include_feedback: true,
	});
	// The aggregate concept can be a mastery fallback for a different question.
	const entry = data.feedback?.[question_id];
	const diagnosis = data.diagnoses[question_id];
	if (!entry || (entry.status === 'guided' && (!entry.knowledge_id || entry.knowledge_id !== diagnosis?.knowledge_id))) {
		return null;
	}
	return { ...entry, confidence: diagnosis?.confidence, error_type: diagnosis?.error_type };
}

export const streamChat = (body: ChatBody, onChunk: (text: string) => void, onModel?: (model: string) => void, cancel?: AbortSignal) =>
	stream('/teacher/chat', body, onChunk, onModel, cancel);

export const saveChatFeedback = (feedback: {
	reply_id: string; question_id: string; prompt: string; response: string;
	rating: 'up' | 'down' | null; reasons?: string[]; details?: string;
}) => api.post('/teacher/feedback', feedback, { timeout: 10000 });

const HINT_INTERRUPTED = 'Gợi ý bị gián đoạn. Em kiểm tra mạng rồi thử lại nhé.';
const INTERRUPTED = 'Phản hồi bị gián đoạn. Em kiểm tra mạng rồi thử lại nhé.';

async function stream(path: string, body: object, onChunk: (text: string) => void, onModel?: (model: string) => void, cancel?: AbortSignal) {
	if (MOCK_ACCOUNT) {
		const reply = await post<{ model: string; content: string }>(path, body);
		onModel?.(reply.model);
		onChunk(reply.content);
		return crypto.randomUUID();
	}

	const token = await getToken?.();
	const signal = AbortSignal.timeout(90000);
	try {
		const response = await fetch(`${api.defaults.baseURL}${path}`, {
			method: 'POST',
			headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
			body: JSON.stringify(body),
			signal: cancel ? AbortSignal.any([signal, cancel]) : signal,
		});
		if (!response.ok || !response.body) {
			const data = await response.json().catch(() => null);
			throw new Error(getApiErrorMessage({ response: { data, status: response.status } }, 'Trợ lý chưa trả lời được. Em thử lại nhé.'));
		}

		const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
		let buffer = '';
		let replyId = '';
		let complete = false;
		let hasHint = false;
		for (let chunk = await reader.read(); !chunk.done; chunk = await reader.read()) {
			const events = (buffer + chunk.value).split('\n\n');
			buffer = events.pop() ?? '';
			for (const event of events) {
				const data = JSON.parse(event.replace(/^data: /, ''));
				if (data.type === 'error') throw new Error(data.code === 'response_too_long' ? RESPONSE_TOO_LONG : 'Trợ lý chưa trả lời được. Em thử lại nhé.');
				if (path === '/hints') {
					const valid = data.type === 'done' ? hasHint : data.type === 'content' && typeof data.content === 'string';
					if (complete || !valid) throw new Error(HINT_INTERRUPTED);
					if (data.type === 'content' && data.content.trim()) hasHint = true;
				}
				if (data.type === 'done') {
					complete = true;
					replyId = data.reply_id ?? '';
				} else if (data.type === 'model') onModel?.(data.content);
				else if (data.type === 'content') onChunk(data.content);
			}
		}
		if (path === '/hints' && !complete) throw new Error(HINT_INTERRUPTED);
		// Solutions end at EOF. Only question-specific chat has a signed final event.
		if (buffer.trim() || (path === '/teacher/chat' && 'question_id' in body && body.question_id && !replyId)) throw new Error(INTERRUPTED);
		return replyId;
	} catch (error) {
		if (cancel?.aborted) throw error;
		if (signal.aborted) throw signal.reason;
		if (error instanceof SyntaxError || error instanceof TypeError || (error instanceof Error && error.name === 'AbortError')) {
			throw new Error(INTERRUPTED);
		}
		throw error;
	}
}
