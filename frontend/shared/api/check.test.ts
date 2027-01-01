import assert from 'node:assert/strict';
import test from 'node:test';
import axios from 'axios';

test('practice recovery keeps asking until the server gives a conclusive answer', async t => {
	const api = axios.create();
	t.mock.method(axios, 'create', () => api);
	t.mock.method(globalThis, 'setTimeout', (run: () => void) => { setImmediate(run); return 0; });
	const { recoverCheck } = await import('./client.ts');
	const saved = { question_id: 'second', student_answer: 'C', evaluation: { correct: true } };
	// Each step is one status read and one history read. 'fail' is a lost request.
	let steps: ['busy' | 'idle' | 'fail', 'saved' | 'empty' | 'fail' | 'silent'][] = [];
	t.mock.method(api, 'get', async (path: string, { signal }: { signal: AbortSignal }) => {
		const [status, history] = steps[0];
		if (path === '/exams/grading-status') {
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
