import assert from 'node:assert/strict';
import test from 'node:test';
import { historyLoader } from './refresh.ts';

test('tab switches queue just one read that includes later attempts', async () => {
	const first = Promise.withResolvers<number>();
	let attempts = 1, calls = 0;
	const loader = historyLoader(() => ++calls === 1 ? first.promise : Promise.resolve(attempts));
	const old = loader.read();
	const next = loader.read();
	attempts++;
	assert.equal(loader.read(), next);
	assert.equal(calls, 1);
	first.resolve(1);
	assert.equal(await old, 1);
	assert.equal(await next, 2);
	assert.equal(calls, 2);
	assert.equal(loader.pending, false);
});

test('a failed read does not discard a queued refresh or block retry', async () => {
	let calls = 0;
	const loader = historyLoader(async () => {
		if (++calls === 1) throw new Error('offline');
		return calls;
	});
	const failed = loader.read();
	const next = loader.read();
	await assert.rejects(failed, /offline/);
	assert.equal(await next, 2);
	assert.equal(await loader.read(), 3);
});
