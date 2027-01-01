import assert from 'node:assert/strict';
import test from 'node:test';
import { askHint } from './client.ts';

test('only a complete hint stream can consume a turn', async t => {
	const chunk = { type: 'content', content: 'Em thử ' };
	const done = { type: 'done' };
	const failed = { type: 'error' };
	const full = [chunk, { type: 'content', content: 'xét dấu nhé.' }, done];
	const replies = [[], [chunk], [chunk, failed], [{ type: 'content', content: null }, done], [done], [chunk, done, chunk], full];
	t.mock.method(globalThis, 'fetch', async () => new Response(
		replies.shift()!.map(event => 'data: ' + JSON.stringify(event) + '\n\n').join(''),
	));
	const turns: string[] = [];
	async function retry() {
		let text = '';
		await askHint('q', 1, '', chunk => { text += chunk; });
		turns.push(text);
	}
	while (replies.length > 1) await assert.rejects(retry());
	await retry();
	assert.deepEqual(turns, ['Em thử xét dấu nhé.']);
});
