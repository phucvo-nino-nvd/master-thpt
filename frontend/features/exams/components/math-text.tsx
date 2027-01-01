import Latex from 'react-latex-next';

import { normalizeMath, solutionBlocks } from '@/features/exams/components/math-normalize';

const IMAGE_RE = /^!\[([\s\S]*)\]\(([^)]+)\)$/;
const CELL_RE = /<(td|th)([^>]*)>([\s\S]*?)<\/\1>/g;
const BOLD_RE = /\*\*([\s\S]+?)\*\*/g;
const PIPE_RULE_RE = /^\|?(\s*:?-{3,}:?\s*\|)+\s*(:?-{3,}:?\s*)?$/;
const PIPE_RE = /\|(?=(?:[^$]*\$[^$]*\$)*[^$]*$)/;

type Cell = { tag: 'td' | 'th'; text: string; rowSpan?: number; colSpan?: number };
type Block = { table: Cell[][] } | { image: { src: string; alt: string } } | { text: string[] };

function span(attrs: string, name: string) {
	const match = attrs.match(new RegExp(`${name}="(\\d+)"`));
	return match ? Number(match[1]) : undefined;
}

function parseRow(line: string): Cell[] {
	return Array.from(line.matchAll(CELL_RE)).map(([, tag, attrs, text]) => ({
		tag: tag as 'td' | 'th',
		text,
		rowSpan: span(attrs, 'rowspan'),
		colSpan: span(attrs, 'colspan'),
	}));
}

export function MathInline({ text }: { text: string }) {
	return (
		<>
			{normalizeMath(text).split(BOLD_RE).map((part, index) =>
				!part ? null : index % 2 ? (
					<strong key={index}>
						<Latex>{part}</Latex>
					</strong>
				) : (
					<Latex key={index}>{part}</Latex>
				),
			)}
		</>
	);
}

export function SolutionText({ text }: { text: string }) {
	return solutionBlocks(text).map((block, index) => {
		if (block.type === 'divider') return <hr key={index} />;
		if (block.type === 'heading') return <h3 key={index}><MathInline text={block.text} /></h3>;
		if (block.type === 'formula') return <span key={index} className="exam-math-text"><MathInline text={block.text} /></span>;
		return <MathText key={index} text={block.text} />;
	});
}

export function MathText({ text }: { text: string }) {
	const blocks: Block[] = [];
	let piped = false;

	for (const line of text.split('\n')) {
		const trimmed = line.trim();
		const last = blocks[blocks.length - 1];
		const image = trimmed.match(IMAGE_RE);
		const wasPiped = piped;
		piped = trimmed.startsWith('|');

		if (piped) {
			if (PIPE_RULE_RE.test(trimmed)) continue;
			const cells = trimmed.replace(/^\||\|$/g, '').split(PIPE_RE).map((cell) => cell.trim());
			if (wasPiped && last && 'table' in last) last.table.push(cells.map((cell) => ({ tag: 'td', text: cell })));
			else blocks.push({ table: [cells.map((cell) => ({ tag: 'th', text: cell }))] });
			continue;
		}

		if (image) {
			blocks.push({ image: { alt: image[1], src: image[2] } });
			continue;
		}

		if (trimmed.startsWith('<table')) {
			blocks.push({ table: [] });
			continue;
		}

		if (trimmed.startsWith('<tr') && last && 'table' in last) {
			last.table.push(parseRow(trimmed));
			continue;
		}

		if (trimmed.startsWith('</table')) {
			continue;
		}

		if (last && 'text' in last) {
			last.text.push(line);
		} else {
			blocks.push({ text: [line] });
		}
	}

	return (
		<span className="exam-math-text">
			{blocks.map((block, index) => {
				if ('image' in block) {
					return (
						<span key={index} className="exam-image-inline">
							<img src={block.image.src} alt={block.image.alt} />
						</span>
					);
				}

				if ('table' in block) {
					return (
						<span key={index} className="exam-table-scroll">
							<table className="exam-table">
								<tbody>
									{block.table.map((row, rowIndex) => (
										<tr key={rowIndex}>
											{row.map(({ tag: Tag, text, rowSpan, colSpan }, cellIndex) => (
												<Tag key={cellIndex} rowSpan={rowSpan} colSpan={colSpan}>
													<MathInline text={text} />
												</Tag>
											))}
										</tr>
									))}
								</tbody>
							</table>
						</span>
					);
				}

				return <MathInline key={index} text={block.text.join('\n')} />;
			})}
		</span>
	);
}
