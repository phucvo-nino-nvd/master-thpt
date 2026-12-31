import assert from 'node:assert/strict';
import test from 'node:test';
import { cases, categories, fold, needs, papers, recipients, roster, sameQuestion, validQuestion, weekly } from './sample.ts';

test('12A1 excludes missing submissions from the average', () => {
	const latest = weekly.at(-1)!;
	assert.equal(roster.length, 40);
	assert.equal(latest.submitted, 37);
	assert.equal(latest.score.toFixed(1), '7.5');
	assert.equal(latest.mastery, 71);
	assert.equal(needs.length, 7);
});

test('error groups count each student once across questions and keep the original groups', () => {
	const groups = recipients.filter(group => categories.includes(group.name));
	assert.deepEqual(groups.map(group => group.ids.length), [11, 8, 4]);
	assert.deepEqual(cases[0].groups[0].ids, [0, 3, 4, 7, 8, 10, 14, 19]);
	for (const { ids } of groups) assert.equal(new Set(ids).size, ids.length);
});

test('each sample paper covers all six topics with valid questions', () => {
	assert.equal(papers.length, 3);
	for (const { questions } of papers) {
		assert.deepEqual(questions.map(q => q.topic), [0, 1, 2, 3, 4, 5]);
		assert.ok(questions.every(validQuestion));
	}
	assert.equal(fold('ĐỀ ÔN TẬP'), 'de on tap');
});

test('duplicates ignore topic and outer whitespace but preserve answer and option order', () => {
	const q = papers[0].questions[0];
	assert.ok(sameQuestion(q, { ...q, topic: 4, text: ' ' + q.text, answer: q.answer + ' ', options: q.options?.map(x => x + ' ') }));
	assert.ok(!sameQuestion(q, { ...q, answer: 'A' }));
	assert.ok(!sameQuestion(q, { ...q, options: q.options?.slice().reverse() }));
	assert.ok(!sameQuestion(q, { ...q, type: 'short' }));
});

test('question validation rejects missing fields and invalid answer keys', () => {
	const [choice, binary, , short] = papers[0].questions;
	assert.ok(!validQuestion({ ...short, text: ' ' }));
	assert.ok(!validQuestion({ ...short, answer: ' ' }));
	assert.ok(!validQuestion({ ...binary, answer: 'A' }));
	assert.ok(!validQuestion({ ...choice, answer: 'E' }));
	assert.ok(!validQuestion({ ...choice, options: ['1', '2', '3'] }));
	assert.ok(!validQuestion({ ...choice, options: ['1', '2', '3', ' '] }));
});
