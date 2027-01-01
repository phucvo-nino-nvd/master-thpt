const SYMBOLS = '∫∑∏√∮∂∇≤≥≠≈≡±∓∞∈∉⊂⊃∪∩→←↔⇒⇔αβγδθλμπσφω';

const DOLLAR = /\$\$[\s\S]*?\$\$|\$[^$]*\$/g;
const STRONG = new RegExp(`[\\\\^_{}\\[\\]${SYMBOLS}]`);
const ALLOWED = /^[-+/=<>0-9().,;:a-zA-Z]+$/;
const OPERATOR = /[-+/=<>0-9()]/;
const TRAILING = /[.,;:]+$/;

export function solutionBlocks(text: string) {
	return text.split(/(\$\$[\s\S]*?\$\$|(?<!\\)\\\[[\s\S]*?\\\]|^[ \t]*#{1,6}[ \t]+[^\r\n]+|^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*\r?$)/gm)
		.map(part => part.trim())
		.filter(Boolean)
		.map(part => {
			const heading = part.match(/^#{1,6}[ \t]+(.+)$/);
			if (heading) return { type: 'heading', text: heading[1] };
			if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(part)) return { type: 'divider', text: '' };
			if (part.startsWith('$$') || part.startsWith('\\[')) return { type: 'formula', text: part };
			return { type: 'text', text: part };
		});
}

const REPAIRS: [RegExp, string][] = [
	[/\\\\(?=[a-zA-Z,;:!])/g, '\\'],
	[/\$\\\(([\s\S]*?)\$\)/g, '$$$1$$'],
	[/(?<!\\)\\\[([\s\S]+?)\\\]/g, '$$$$$1$$$$'],
	[/(?<!\\)\\\(([\s\S]+?)\\\)/g, '$$$1$$'],
	[/(?<!\\)\\\[([^\n]*)\]/g, '$$$$$1$$$$'],
	[/(?<!\\)\\\(([^\n]*)\)/g, '$$$1$$'],
];

function joins(token: string): boolean {
	const core = token.replace(TRAILING, '');

	return (
		STRONG.test(core) ||
		(ALLOWED.test(core) && (OPERATOR.test(core) || core.length <= 2))
	);
}

function wrapBare(chunk: string): string {
	const parts = chunk.split(/([ \t]+)/);
	const out: string[] = [];
	let run: string[] = [];

	const flush = () => {
		const joined = run.join('');
		const tail = joined.match(TRAILING)?.[0] ?? '';

		out.push(
			run.some((part) => STRONG.test(part))
				? `$${joined.slice(0, joined.length - tail.length)}$${tail}`
				: joined,
		);
		run = [];
	};

	for (const part of parts) {
		if (run.length && /^[ \t]+$/.test(part)) {
			run.push(part);
			continue;
		}

		if (joins(part)) {
			run.push(part);
			continue;
		}

		if (run.length) {
			if (/^[ \t]+$/.test(run[run.length - 1])) {
				const separator = run.pop() as string;
				flush();
				out.push(separator);
			} else {
				flush();
			}
		}

		out.push(part);
	}

	if (run.length) {
		flush();
	}

	return out.join('');
}

function unwrapNestedMath(math: string): string {
	const dollars: number[] = [];
	let depth = 0;

	for (let index = 0; index < math.length; index++) {
		const char = math[index];
		if (char === '\\') {
			index++;
		} else if (char === '{') {
			depth++;
		} else if (char === '}') {
			depth--;
		} else if (char === '$' && depth === 0) {
			dollars.push(index);
		}
	}

	// Array cells are already in math mode. Keep escaped dollars and text groups.
	const delimiters = new Set(dollars.slice(0, dollars.length - dollars.length % 2));
	return math.split('').filter((_, index) => !delimiters.has(index)).join('');
}

// KaTeX keeps a list such as {0; 1; 2} on one line. \allowbreak is only valid outside text groups and \verb.
function breakLists(math: string): string {
	let depth = 0;
	return math.replace(/\\verb\*?([^a-zA-Z\s]).*?\1|\\[\s\S]|[{}]|[;,]\s+/g, token => {
		if (token === '{') depth++;
		else if (token === '}') depth--;
		else if (depth === 0 && !token.startsWith('\\')) return `${token[0]}\\allowbreak `;
		return token;
	});
}

export function normalizeMath(text: string): string {
	const repaired = REPAIRS.reduce(
		(current, [pattern, replacement]) => current.replace(pattern, replacement),
		text,
	).replace(/\$\$([\s\S]*?)\$\$(?!\$)/g, (_, math: string) => `$$${unwrapNestedMath(math)}$$`);

	const out: string[] = [];
	let last = 0;

	for (const match of repaired.matchAll(DOLLAR)) {
		out.push(wrapBare(repaired.slice(last, match.index)), match[0].startsWith('$$') ? match[0] : breakLists(match[0]));
		last = match.index + match[0].length;
	}

	out.push(wrapBare(repaired.slice(last)));

	const value = out.join('');
	if (!value.includes('<')) return value;
	return value.replace(/\$\$[\s\S]*?\$\$|\$[^$]*\$|</g, token => token === '<' ? '&lt;' : token.replaceAll('<', '\\lt '));
}
