import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import Latex from 'react-latex-next';

import { normalizeMath } from './math-normalize.ts';

const items = readFileSync(new URL('../../../../artifacts/item_bank.jsonl', import.meta.url), 'utf8')
	.trim().split('\n').map(line => JSON.parse(line));

test('the bank renders the inequality brace, excluded zero and every row of the small tables', () => {
	function render(id: string, field = 'content') {
		const item = items.find(q => q.id.startsWith(id));
		return renderToStaticMarkup(createElement(Latex, { strict: true }, normalizeMath(item[field])));
	}
	const cases = render('b0916c34');
	assert.match(cases, /<mo fence="true">\{<\/mo>/);
	assert.equal(cases.match(/<mtr>/g)?.length, 2);
	const critical = render('df393b45');
	assert.match(critical.replace(/<[^>]*>/g, ''), /R∖\{0\}/);
	assert.equal(critical.match(/<mtr>/g)?.length, 3);
	assert.equal(render('08e296bd').match(/<mtr>/g)?.length, 3);
	const solution = render('736efe4a', 'solution');
	assert.equal(solution.match(/<mtable\b/g)?.length, 2);
	assert.equal(solution.match(/<mtr>/g)?.length, 6);
});

test('the six repaired questions and the complex-number solution render without raw TeX', () => {
	const ids = new Set(['a7cb2d05', '37f93af6', '8aed2a80', '225c9c80', '5e924a75', 'dcc8287a', '578c0e59']);
	for (const item of items) {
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
