import assert from 'node:assert/strict';
import test from 'node:test';
import { cases, categories, needs, recipients, roster, weekly } from './sample.ts';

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
