import assert from 'node:assert/strict';
import test from 'node:test';
import { Axios, AxiosError } from 'axios';
import { askHint, createHistory, pollGrading, recoverCheck, streamChat } from './client.ts';
import { getApiErrorMessage, RESPONSE_TOO_LONG } from './error-message.ts';

test('translates FastAPI validation lists without stringifying objects or echoing input', () => {
	const invalid = (field: string) => getApiErrorMessage({ response: { status: 422, data: {
		detail: [{ loc: ['body', field], type: 'string_too_long', input: 'private' }],
	} } }, 'Lỗi mạng');
	assert.match(invalid('message'), /16\.000/);
	assert.equal(invalid('prompt'), invalid('message'));
	assert.match(invalid('response'), /64\.000/);
	assert.match(invalid('history'), /Lịch sử/);
	assert.match(invalid('details'), /kiểm tra lại/);
});

test('reads API messages and safely falls back for malformed responses', () => {
	const fallback = 'Không tải được dữ liệu.';
	for (const [data, expected] of [
		[{ message: 'Lỗi', detail: 'Chi tiết' }, 'Lỗi'],
		[{ detail: 'Chi tiết' }, 'Chi tiết'],
		[{ message: ['Lỗi đầu', 'Lỗi sau'] }, 'Lỗi đầu'],
		[{ detail: ['Chi tiết'] }, 'Chi tiết'],
		[{ detail: [{ msg: 'Invalid input' }] }, fallback],
		[{ message: [] }, fallback],
		[{ message: '  ' }, fallback],
		[{ message: 400 }, fallback],
		[null, fallback],
	] as const) {
		assert.equal(getApiErrorMessage({ response: { data } }, fallback), expected);
	}
	assert.equal(getApiErrorMessage(new Error('Thử lại'), fallback), 'Thử lại');
	assert.equal(getApiErrorMessage(new AxiosError('Network Error'), fallback), fallback);
	for (const offline of [new TypeError('Failed to fetch'), new AxiosError('Network Error', 'ERR_NETWORK')]) {
		assert.match(getApiErrorMessage(offline, fallback), /kiểm tra mạng/);
	}
	for (const value of [null, undefined, 400, 'error', {}, new Error(' '), new TypeError('Invalid audio format')]) {
		assert.equal(getApiErrorMessage(value, fallback), fallback);
	}
});

test('explains authentication, outages and timeouts without exposing technical errors', () => {
	const fallback = 'Em thử lại nhé.';
	const http = (status: number, detail: string) => getApiErrorMessage({ response: { status, data: { detail } } }, fallback);
	assert.match(http(401, 'Unauthorized'), /đăng nhập/);
	assert.match(http(402, 'Payment Required'), /Pro.*kiểm tra/);
	assert.match(http(403, 'Not authenticated'), /đăng nhập/);
	assert.match(http(503, 'Bad Gateway'), /thử lại/);
	assert.match(http(503, 'Chưa cấu hình SmartReader. Hãy chọn Datalab.'), /Datalab/);
	for (const error of [new DOMException('Timeout', 'TimeoutError'), new AxiosError('timeout', 'ECONNABORTED')]) {
		assert.match(getApiErrorMessage(error, fallback), /quá lâu.*thử lại/);
	}
	for (const error of [new Error('Internal Server Error'), new SyntaxError('Unexpected token'), new DOMException('Failed')]) {
		assert.equal(getApiErrorMessage(error, fallback), fallback);
	}
});

test('a practice retry reuses its attempt and resuming an exam only reads its own grade', async t => {
	const paper = { exam_id: 'paper', attempt_id: 'attempt', answers: [] };
	const calls: string[] = [];
	t.mock.method(Axios.prototype, 'request', async ({ method, url, data, params, headers }) => {
		calls.push(method + ' ' + url);
		if (url === '/history') {
			assert.deepEqual(data, { exam_id: 'paper', mode: 'practice' });
			assert.equal(headers?.['Idempotency-Key'], calls.length === 1 ? undefined : paper.attempt_id);
			return { data: { history_id: 'run' } };
		}
		assert.equal(params.attempt_id, paper.attempt_id);
		return { data: { result: { exam_id: paper.exam_id, history_id: 'grade' } } };
	});
	await createHistory('paper', 'practice');
	await createHistory('paper', 'practice', paper.attempt_id);
	await createHistory('paper', 'practice', paper.attempt_id);
	assert.equal((await pollGrading(paper)).history_id, 'grade');
	assert.deepEqual(calls, ['post /history', 'post /history', 'post /history', 'get /exams/grading-status']);
});

test('practice recovery keeps asking until the server gives a conclusive answer', async t => {
	t.mock.method(globalThis, 'setTimeout', (run: () => void) => { setImmediate(run); return 0; });
	const saved = { question_id: 'second', student_answer: 'C', evaluation: { correct: true } };
	let steps: ['busy' | 'idle' | 'fail', 'saved' | 'empty' | 'fail' | 'silent'][] = [];
	t.mock.method(Axios.prototype, 'request', async ({ url, signal }) => {
		const [status, history] = steps[0];
		if (url === '/exams/grading-status') {
			if (status === 'fail') { steps.shift(); throw new Error('offline'); }
			return { data: { exam_id: status === 'busy' ? 'paper' : null } };
		}
		if (steps.length > 1) steps.shift();
		if (history === 'fail') throw new Error('offline');
		if (history === 'silent') return new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason)));
		return { data: { questions: history === 'saved' ? [{ question_id: 'first' }, saved] : [{ question_id: 'first' }] } };
	});
	const controller = new AbortController();
	const read = () => recoverCheck('paper', 'run', 'second', controller.signal, 40);
	steps = [['fail', 'empty'], ['busy', 'empty'], ['idle', 'fail'], ['idle', 'saved']];
	assert.equal(await read(), saved);
	steps = [['busy', 'saved']];
	assert.equal(await read(), saved);
	steps = [['idle', 'empty']];
	assert.equal(await read(), undefined);
	for (const history of ['empty', 'silent'] as const) {
		steps = [['busy', history]];
		await assert.rejects(read(), /Chưa lấy được kết quả/);
	}
	controller.abort();
	await assert.rejects(read(), { name: 'AbortError' });
});

test('only a complete hint stream can consume a turn', async t => {
	const chunk = { type: 'content', content: 'Em thử ' };
	const done = { type: 'done' };
	const failed = { type: 'error' };
	const full = [chunk, { type: 'content', content: 'xét dấu nhé.' }, done];
	const replies = [[], [chunk], [chunk, failed], [{ type: 'content', content: null }, done], [done], [chunk, done, chunk], full];
	t.mock.method(globalThis, 'fetch', async () => new Response(
		replies.shift()!.map(event => 'data: ' + JSON.stringify(event) + '\n\n').join(''),
	));
	const turns: string[] = [];
	async function retry() {
		let text = '';
		await askHint('q', 1, '', chunk => { text += chunk; });
		turns.push(text);
	}
	while (replies.length > 1) await assert.rejects(retry());
	await retry();
	assert.deepEqual(turns, ['Em thử xét dấu nhé.']);
});

test('interrupted teacher replies cannot be rated as completed answers', async t => {
	const text = 'data: {"type":"content","content":"Em thử"}\n\n';
	const done = 'data: {"type":"done","reply_id":"reply"}\n\n';
	const replies = [text, text + 'data: {"type":"done"}\n\n', text + done];
	t.mock.method(globalThis, 'fetch', async () => new Response(replies.shift()));
	const ask = () => streamChat({ question_id: 'q', message: 'Giải thích', history: [] }, () => {});
	await assert.rejects(ask(), /gián đoạn/);
	await assert.rejects(ask(), /gián đoạn/);
	assert.equal(await ask(), 'reply');
});

test('teacher stream errors use the same safe messages as other API calls', async t => {
	const replies = [
		new Response('{"detail":"private"}', { status: 401 }),
		new Response('data: {"type":"error","code":"response_too_long","content":"private"}\n\n'),
	];
	t.mock.method(globalThis, 'fetch', async () => replies.shift());
	const ask = () => streamChat({ question_id: 'q', message: 'Giải thích', history: [] }, () => {}).catch(error => getApiErrorMessage(error, ''));
	assert.match(await ask(), /đăng nhập/);
	assert.equal(await ask(), RESPONSE_TOO_LONG);
});
