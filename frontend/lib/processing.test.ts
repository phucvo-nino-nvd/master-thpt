import assert from 'node:assert/strict';
import test from 'node:test';
import { isAnswered, isCorrect } from '../features/exams/lib/helpers.ts';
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
	for (const [stage, phase] of [['planning', 'finding'], ['crawler_agent', 'finding'], ['parser_agent', 'parsing'], ['author_agent', 'authoring'], ['item_bank', 'indexing'], [null, 'idle']]) {
		snapshot.practice.stage = stage;
		assert.equal(processingPhase(snapshot, false), phase);
	}
});
