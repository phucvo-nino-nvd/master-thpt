import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { feedbackDetails, isCorrect } from './helpers.ts';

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
