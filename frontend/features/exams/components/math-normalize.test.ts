import assert from 'node:assert/strict';
import test from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import Latex from 'react-latex-next';

import { normalizeMath, solutionBlocks } from './math-normalize.ts';

test('keeps the LaTeX row spacing in aligned solutions with either display delimiter', () => {
	const aligned = String.raw`\begin{aligned}
y_{\max}&=y(2)=\frac{2+1}{2-1}=3,\\[4pt]
y_{\min}&=y(4)=\frac{4+1}{4-1}=\frac{5}{3}.
\end{aligned}`;
	const expected = '$$\n' + aligned + '\n$$';
	for (const text of [expected, '\\[\n' + aligned + '\n\\]']) {
		const [block] = solutionBlocks(text);
		assert.equal(normalizeMath(block.text), expected);
		const html = renderToStaticMarkup(createElement(Latex, { strict: true }, normalizeMath(block.text)));
		assert.equal(html.match(/<mtr>/g)?.length, 2);
	}
});

test('does not treat a row break as the start of the next formula', () => {
	const rows = String.raw`$$\begin{aligned}x&=1\\[-.5em](x+1)&=2\\(x+2)&=3\end{aligned}$$`;
	assert.equal(normalizeMath(rows + ' và \\[z=4\\] rồi \\(t=5\\)'), rows + ' và $$z=4$$ rồi $t=5$');
});

test('separates worked solution headings and rules without blank lines around display math', () => {
	const formula = '\\[\n\\begin{aligned}\nQ(t)&=t^4-24t^3+144t^2+C\\\\\n&=400+C\n\\end{aligned}\n\\]';
	const text = 'Tích phân\n\n' + formula + '\n\n---\n\n### a) Xét $Q(t)$\n\nMệnh đề **đúng**.';
	assert.deepEqual(solutionBlocks(text), [
		{ type: 'text', text: 'Tích phân' },
		{ type: 'formula', text: formula },
		{ type: 'divider', text: '' },
		{ type: 'heading', text: 'a) Xét $Q(t)$' },
		{ type: 'text', text: 'Mệnh đề **đúng**.' },
	]);
	const html = renderToStaticMarkup(createElement(Latex, { strict: true }, normalizeMath(formula)));
	assert.match(html, /class="katex-display"/);
	assert.match(html, /<mtable/);
});

test('keeps pipe tables, formulas and inline punctuation intact in solutions', () => {
	const table = '| x | y |\n| --- | --- |\n| 1 | 2 |';
	const formula = '$$\n|x| = 2\n$$';
	assert.deepEqual(solutionBlocks(table + '\n\n' + formula + '\n\nXét a---b và #1.'), [
		{ type: 'text', text: table },
		{ type: 'formula', text: formula },
		{ type: 'text', text: 'Xét a---b và #1.' },
	]);
});

test('keeps edited text literal while rendering inequalities as math', () => {
	const normalized = normalizeMath('<b>Chọn</b> $x<y$');
	const html = renderToStaticMarkup(createElement(Latex, { strict: true }, normalized));
	assert.match(html, /&lt;b>Chọn&lt;\/b>/);
	assert.match(html, /<mo>&lt;<\/mo>/);
});

test('closes a \\( the model forgot to escape', () => {
	assert.equal(
		normalizeMath('Tích phân \\(\\int_0^2 (f(x)-1)dx = 4 - 2 = 2), đáp án D.'),
		'Tích phân $\\int_0^2 (f(x)-1)dx = 4 - 2 = 2$, đáp án D.',
	);
});

test('keeps a well formed \\( \\) pair', () => {
	assert.equal(normalizeMath('Ta có \\(x^2\\) nhé.'), 'Ta có $x^2$ nhé.');
});

test('wraps bare latex that has no delimiter at all', () => {
	assert.equal(
		normalizeMath('bằng ∫ _a^b f(t) dt theo định nghĩa.'),
		'bằng $∫ _a^b f(t) dt$ theo định nghĩa.',
	);
});

test('leaves prose and plain numbers alone', () => {
	const prose = 'Em đã tính sai, đáp án đúng là B.';

	assert.equal(normalizeMath(prose), prose);
	assert.equal(normalizeMath('Kết quả 2 - 3 = -1 nhé.'), 'Kết quả 2 - 3 = -1 nhé.');
});

test('never touches text already inside $...$', () => {
	const done = 'Ta có $\\int_0^2 f(x)dx = 4$ và $g(1) = 2$.';

	assert.equal(normalizeMath(done), done);
});

test('collapses a double-escaped command but keeps a real row break', () => {
	assert.equal(
		normalizeMath('$F(t) = \\\\int f(t) \\\\, dt = 1$'),
		'$F(t) = \\int f(t) \\, dt = 1$',
	);
	assert.equal(
		normalizeMath('$\\begin{array}{c} 1 \\\\ 2 \\end{array}$'),
		'$\\begin{array}{c} 1 \\\\ 2 \\end{array}$',
	);
});

test('repairs a $ and \\( mixed together', () => {
	assert.equal(
		normalizeMath('Tích phân $\\(\\int_0^2 f(x)dx = 2$), đáp án D.'),
		'Tích phân $\\int_0^2 f(x)dx = 2$, đáp án D.',
	);
});

test('display math survives', () => {
	assert.equal(normalizeMath('\\[x^2 + 1\\]'), '$$x^2 + 1$$');
});

test('renders the variation table from the review question with nested math delimiters', () => {
	const table = String.raw`\begin{array}{c|cccccc} x & -\infty & & -1 & & 1 & +\infty \\ \hline $f'(x)$ & & + & 0 & - & 0 & + \\ \hline $f(x)$ & -\infty & \nearrow & 2 & \searrow & -3 & \nearrow & +\infty \end{array}`;
	const expected = `$$${table.replace(/\$/g, '')}$$`;

	for (const source of [`\\[${table}\\]`, `$$${table}$$`]) {
		const normalized = normalizeMath(source);
		assert.equal(normalized, expected);
		assert.equal(normalizeMath(normalized), normalized);
		const html = renderToStaticMarkup(createElement(Latex, { strict: true }, normalized));
		assert.match(html, /class="katex-display"/);
		assert.match(html, /<mtable/);
	}
});

test('repairs multiline tables without changing adjacent inline formulas', () => {
	const source = String.raw`Cho hàm số $y = f(x)$:
\[
\begin{array}{c|cc}
x & -1 & 1 \\
$f(x)$ & 2 & -3
\end{array}
\]
Tính $f(1)$.`;
	assert.equal(normalizeMath(source), source.replace('\\[', () => '$$').replace('\\]', () => '$$').replace('$f(x)$', 'f(x)'));
	assert.doesNotThrow(() => renderToStaticMarkup(createElement(Latex, { strict: true }, normalizeMath(source))));
});

test('keeps escaped dollars and math inside text groups in display math', () => {
	const source = String.raw`\[\text{Giá \$5 và $x^2$} + $y^2$\]`;
	assert.equal(normalizeMath(source), String.raw`$$\text{Giá \$5 và $x^2$} + y^2$$`);
});

test('lets long inline lists wrap without touching groups, decimals or spacing commands', () => {
	const bases = (source: string) => renderToStaticMarkup(createElement(Latex, { strict: true }, normalizeMath(source))).match(/class="base"/g)?.length;
	assert.equal(bases(String.raw`$\{0; 1; 2; 3\}$`), 4);
	assert.equal(bases('$A(3;1;0), B(3;6;6)$'), 2);
	for (const source of [String.raw`$\text{khi x, y}$`, String.raw`$2{,}5\, m$`, '$0,5$', String.raw`$$\{0; 1; 2\}$$`, String.raw`$\verb|a, b|$`]) assert.equal(normalizeMath(source), source);
	assert.doesNotThrow(() => bases(String.raw`$f(x)=\begin{cases} x, & x>0, \\ 0, & x \leq 0 \end{cases}$`));
});
