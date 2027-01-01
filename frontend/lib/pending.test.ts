import assert from 'node:assert/strict';
import test, { type TestContext } from 'node:test';
import { clearAttempt, gradingDraft, readPending, saveSession } from './pending.ts';

function session(t: TestContext) {
	const data = new Map<string, string>();
	const storage = {
		setItem: (key: string, value: string) => data.set(key, value),
		getItem: (key: string) => data.get(key),
		removeItem: (key: string) => data.delete(key),
	};
	const previous = Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage');
	Object.defineProperty(globalThis, 'sessionStorage', { configurable: true, value: storage });
	t.after(() => {
		if (previous) Object.defineProperty(globalThis, 'sessionStorage', previous);
		else Reflect.deleteProperty(globalThis, 'sessionStorage');
	});
	return storage;
}

test('the opening room keeps only the matching draft if grading finishes before loading', t => {
	session(t);
	const draft = { attemptId: 'one', answers: { first: 'A' } };
	const key = 'exam:student:exam:paper';
	saveSession(key, draft);
	saveSession('grading:student', { draftKey: key, body: { attempt_id: 'one' } });
	const opening = gradingDraft('student');
	assert.equal(gradingDraft('other'), undefined);
	clearAttempt(key, 'one');
	assert.deepEqual(opening, { key, draft });
	assert.equal(gradingDraft('student'), undefined);
	saveSession(key, { attemptId: 'two' });
	assert.equal(gradingDraft('student'), undefined);
});

test('a late grading receipt cannot delete a newer draft', t => {
	const storage = session(t);
	const key = 'exam:student';
	const read = () => readPending(key, 'sessionStorage');
	assert.ok(saveSession(key, { attemptId: 'one' }));
	storage.setItem = () => { throw new DOMException('Full', 'QuotaExceededError'); };
	const next = { attemptId: 'two', answers: { first: 'A' } };
	assert.equal(saveSession(key, next), false);
	clearAttempt(key, 'one');
	assert.deepEqual(read(), next);
	clearAttempt(key, 'two');
	assert.equal(read(), null);
});
