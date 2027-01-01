import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import Latex from 'react-latex-next';

import { normalizeMath } from './math-normalize.ts';

test('the six repaired questions and the complex-number solution render without raw TeX', () => {
	const bank = readFileSync(new URL('../../../../artifacts/item_bank.jsonl', import.meta.url), 'utf8');
	const ids = new Set(['a7cb2d05', '37f93af6', '8aed2a80', '225c9c80', '5e924a75', 'dcc8287a', '578c0e59']);
	for (const line of bank.trim().split('\n')) {
		const item = JSON.parse(line);
		if (!ids.delete(item.id.slice(0, 8))) continue;
		for (const field of [item, ...item.parts, ...item.options]) {
			for (const text of [field.content, field.solution]) {
				if (!text) continue;
				const html = renderToStaticMarkup(createElement(Latex, { strict: true }, normalizeMath(text)));
				const visible = html.replace(/<annotation\b[^>]*>[\s\S]*?<\/annotation>|<[^>]*>/g, '');
				assert.doesNotMatch(visible, /\$|\\[a-z]+/i, item.id);
			}
		}
	}
	assert.equal(ids.size, 0);
});
