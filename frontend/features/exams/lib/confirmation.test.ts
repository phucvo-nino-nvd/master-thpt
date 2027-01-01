import assert from 'node:assert/strict';
import test from 'node:test';
import { repeatsOpener } from './confirmation.ts';

const opened = { detail: 1, clientX: 844, clientY: 521, timeStamp: 1234 };

test('a second click at the opener cannot confirm an unfinished exam, even with a reset click count', () => {
	for (const delay of [15, 24, 125, 131, 207, 212, 500]) {
		for (const detail of [1, 2]) {
			assert.ok(repeatsOpener(opened, { ...opened, detail, clientX: 841, timeStamp: opened.timeStamp + delay }));
		}
	}
});

test('a separate click, keyboard confirmation, and assistive activation remain available', () => {
	assert.equal(repeatsOpener(null, opened), false);
	assert.equal(repeatsOpener(opened, { ...opened, clientY: 411 }), false);
	assert.equal(repeatsOpener(opened, { ...opened, timeStamp: opened.timeStamp + 700 }), false);
	assert.equal(repeatsOpener(opened, { ...opened, detail: 0 }), false);
	assert.equal(repeatsOpener({ ...opened, detail: 0 }, opened), false);
});
