import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { feedbackDetails, formatArithmetic, isCorrect } from './helpers.ts';

test('review distinguishes a rounded verifier decimal from the exact fraction', () => {
	assert.equal(formatArithmetic('1/3 = 1/3 = 0.333333'), '1 ÷ 3 = 1/3 ≈ 0,333333');
	assert.equal(formatArithmetic('2+3*4 = 14'), '2+3 × 4 = 14');
	assert.equal(formatArithmetic('1.2+1 = 2.2'), '1,2+1 = 2,2');
});

test('guest scoring and teacher grading use the same decimal cases', () => {
	const cases = new URL('../../../../backend/tests/units/answers.json', import.meta.url);
	for (const [answer, input, expected] of JSON.parse(readFileSync(cases, 'utf8'))) {
		assert.equal(isCorrect({ answer }, input), expected, `${input} against ${answer}`);
	}
});

test('feedback counts the code points sent to the API and keeps overlong text intact', () => {
	for (const count of [1999, 2000, 2001]) {
		const details = '🧑‍🔬e\u0301' + '🎯'.repeat(count - 5);
		assert.deepEqual(feedbackDetails('  ' + details + '\n'), { details, count, tooLong: count > 2000 });
	}
});
