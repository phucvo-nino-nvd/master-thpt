import assert from 'node:assert/strict';
import test from 'node:test';
import { clearAttempt, readPending, saveSession } from './pending.ts';

test('a late grading receipt cannot delete a newer draft', t => {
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
