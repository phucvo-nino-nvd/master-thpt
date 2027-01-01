import assert from 'node:assert/strict';
import test from 'node:test';
import axios from 'axios';

test('practice recovery waits for grading and reads only the pending answer', async t => {
	const api = axios.create();
	t.mock.method(axios, 'create', () => api);
	const { recoverCheck } = await import('./client.ts');
	const saved = { question_id: 'second', student_answer: 'C', evaluation: { correct: true } };
	const requests: string[] = [];
	t.mock.method(api, 'get', async (path: string) => {
		requests.push(path);
		return path === '/exams/grading-status'
			? { data: { exam_id: requests.length === 1 ? 'paper' : null } }
			: { data: { questions: [{ question_id: 'first' }, saved] } };
	});
	const controller = new AbortController();
	const read = (id: string) => recoverCheck('paper', 'run', id, controller.signal);
	assert.equal(await read('second'), saved);
	assert.deepEqual(requests, ['/exams/grading-status', '/exams/grading-status', '/history/run']);
	assert.equal(await read('missing'), undefined);
	controller.abort();
	await assert.rejects(read('second'), { name: 'AbortError' });
	assert.equal(requests.filter(path => path === '/history/run').length, 2);
});
