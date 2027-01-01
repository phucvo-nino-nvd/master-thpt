import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { isCorrect } from './helpers.ts';

test('guest scoring and teacher grading use the same decimal cases', () => {
	const cases = new URL('../../../../backend/tests/units/answers.json', import.meta.url);
	for (const [answer, input, expected] of JSON.parse(readFileSync(cases, 'utf8'))) {
		assert.equal(isCorrect({ answer }, input), expected, `${input} against ${answer}`);
	}
});
