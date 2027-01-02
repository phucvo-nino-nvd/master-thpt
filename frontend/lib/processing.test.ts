import assert from 'node:assert/strict';
import test, { type TestContext } from 'node:test';
import { feedbackDetails, isAnswered, isCorrect } from '../features/exams/lib/helpers.ts';
import { clearAttempt, gradingDraft, readPending, saveSession } from './pending.ts';
import { dueAssignments, pastReminders, pendingSources, processingPhase, sourceHref } from './processing.ts';

test('the bell lists only unsubmitted assignments in the last hour, soonest first', () => {
	const now = Date.parse('2027-01-02T09:00:00Z');
	const work = (id: string, minutes: number) => ({
		id, title: id, count: 1, duration: 15, deadline: new Date(now + minutes * 60000).toISOString(),
	});
	const rooms = [{ id: 'class', name: '12A', grade: 12, teacher_name: 'An', assignments: [
		work('boundary', 60), work('too early', 61), work('past', -1), work('grading', 12),
		{ ...work('done', 2), submitted: true }, work('due now', 0), work('soon', 5),
	] }];
	const due = dueAssignments(rooms, now, 'grading');
	assert.deepEqual(due.map(w => w.id), ['soon', 'boundary']);
	assert.deepEqual(pastReminders([now, now - 3600000], due), [now - 3600000]);
	assert.deepEqual(pastReminders([now], []), [now]);
	assert.deepEqual(dueAssignments(rooms, now + 61 * 60000), []);
});

test('guest scoring compares exact decimals without rounding or parsing text as numbers', () => {
	const correct = (answer: string, value: string) => isCorrect({ answer }, value);
	for (const [key, input] of [['1990', '1990,0'], ['43', '43.0'], ['5,91', '5,910'], ['0', '-0,0'], ['0.25', '+.25']]) {
		assert.ok(correct(key, input));
	}
	for (const input of ['43,1', '43.000000000000001', '43kg', '4.3e1', '']) assert.ok(!correct('43', input));
	assert.ok(correct('C', ' c '));
	for (const input of ['$+01990{,}00$', '1.990', '1 990', '1.990,0', '1\ufeff990,0']) assert.ok(correct('1990', input));
	for (const input of ['1.990,1', '1,990', '1 99 0', '1.99']) assert.ok(!correct('1990', input));
	assert.ok(correct('−0.25', '$-,25$'));
	assert.ok(correct('1,99', '1.990'));
	assert.ok(correct('-1000000,5', '-1.000.000,50'));
	assert.ok(!correct('43', '4\ufeff3'));
});

test('true/false is complete only after all statements have a choice', () => {
	for (const parts of [[null, null, null, null], [false, null, null, null], [false, true, false, null], [true]]) {
		assert.equal(isAnswered(parts, 4), false);
	}
	assert.equal(isAnswered([false, false, false, false], 4), true);
	assert.equal(isAnswered('0'), true);
	assert.equal(isAnswered(''), false);
});

test('deduplicates source URLs and rejects unsafe links', () => {
	const source = { url: 'https://example.org/a.pdf', title: 'Đề A', score: 1 };
	assert.equal(pendingSources({ manual: true, batches: [
		{ request: { concept: 'A', grade: 12 }, docs: [source] },
		{ request: { concept: 'B', grade: 12 }, docs: [source] },
	] }).length, 1);
	assert.equal(sourceHref(source.url), source.url);
	for (const value of ['javascript:alert(1)', 'data:text/html,test', 'file:///etc/passwd', 'not a URL']) assert.equal(sourceHref(value), null);
});

test('uses real backend stages and does not treat idle as success', () => {
	const snapshot = { ingest: { manual: true, batches: [] }, grading: { exam_id: null }, practice: { concept: null, stage: null as string | null, step: 0, total: 0 } };
	assert.equal(processingPhase(null, false), 'idle');
	assert.equal(processingPhase(snapshot, true), 'grading');
	for (const [stage, phase] of [['planning', 'finding'], ['crawler_agent', 'finding'], ['parser_agent', 'parsing'], ['author_agent', 'authoring'], ['item_bank', 'indexing'], ['busy', 'busy'], [null, 'idle']]) {
		snapshot.practice.stage = stage;
		assert.equal(processingPhase(snapshot, false), phase);
	}
});

test('feedback counts the code points sent to the API and keeps overlong text intact', () => {
	for (const count of [1999, 2000, 2001]) {
		const details = '🧑‍🔬e\u0301' + '🎯'.repeat(count - 5);
		assert.deepEqual(feedbackDetails('  ' + details + '\n'), { details, count, tooLong: count > 2000 });
	}
});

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
