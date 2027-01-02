import assert from 'node:assert/strict';
import test from 'node:test';
import type { ExamQuestion } from '@/shared/api/client';
import { deadlineText, localDay, localInstant } from '../../lib/format.ts';
import { classData, classroom, errorRecipients, fold, imageNotes, sameQuestion, sampleClass, toQuestion, validQuestion } from './sample.ts';

test('a deadline stays at the same instant across teacher and student time zones', () => {
	const due = localInstant('2027-01-03T21:00', 'America/New_York');
	assert.equal(due.toISOString(), '2027-01-04T02:00:00.000Z');
	assert.equal(localDay(due, 'America/Los_Angeles'), '2027-01-03');
	assert.equal(localDay(due, 'Asia/Ho_Chi_Minh'), '2027-01-04');
	assert.match(deadlineText(due.toISOString(), 'Asia/Ho_Chi_Minh'), /09:00/);
	assert.equal(localInstant('2027-01-04T07:30', 'Asia/Kolkata').getTime(), due.getTime());
});

test('deadline input rejects missing hours and uses the first occurrence of a repeated hour', () => {
	assert.ok(Number.isNaN(localInstant('2027-03-14T02:30', 'America/New_York').getTime()));
	assert.equal(localInstant('2027-11-07T01:30', 'America/New_York').toISOString(), '2027-11-07T05:30:00.000Z');
});

test('the teacher dashboard starts without a sample class or assignments', () => {
	assert.equal(classroom.className, '');
	for (const list of [classroom.roster, classroom.weekly, classroom.topics, classroom.cases, classroom.recipients, classroom.wholeClass.ids, classroom.previous]) {
		assert.deepEqual(list, []);
	}
});

const { cases, categories, needs, recipients, roster, weekly, previous } = classData(sampleClass());

test('12A1 excludes missing submissions from the average', () => {
	const latest = weekly.at(-1)!;
	assert.equal(roster.length, 40);
	assert.equal(latest.submitted, 37);
	assert.equal(latest.score.toFixed(1), '7.5');
	assert.equal(latest.mastery, 71);
	assert.equal(needs.length, 7);
	assert.equal(previous.length, 2);
	assert.equal(previous[0].audience, 'Cả lớp 12A1');
});

test('error groups count each student once across questions and keep the original groups', () => {
	const groups = recipients.filter(group => categories.includes(group.name));
	assert.deepEqual(groups.map(group => group.ids.length), [11, 8, 4]);
	assert.deepEqual(cases[0].groups[0].ids, [0, 3, 4, 7, 8, 10, 14, 19]);
	for (const { ids } of groups) assert.equal(new Set(ids).size, ids.length);
});

test('weekly error recipients deduplicate within each type across assignments', () => {
	const calculation = { error_type: 'calculation_error', name: 'Tính nhầm', ids: ['a', 'b'] };
	const reading = { error_type: 'misread_question', name: 'Đọc nhầm đề', ids: ['b'] };
	assert.deepEqual(errorRecipients([
		{ assignment_id: 'first', number: 1, topic_ids: ['T1', 'T2'], groups: [calculation] },
		{ assignment_id: 'second', number: 1, topic_ids: ['T1'], groups: [{ ...calculation, ids: ['a', 'c'] }, reading] },
	]), [
		{ id: 'error:calculation_error', name: 'Tính nhầm', ids: ['a', 'b', 'c'] },
		{ id: 'error:misread_question', name: 'Đọc nhầm đề', ids: ['b'] },
	]);
	assert.deepEqual(calculation.ids, ['a', 'b']);
	assert.deepEqual(errorRecipients([]), []);
});

const choice: ExamQuestion = {
	id: 'q1', section: 'I', number: 2, type: 'multiple_choice', content: 'Đạo hàm của $x^2$ là gì?',
	options: [{ label: 'B', content: '$2x$' }, { label: 'A', content: '1' }, { label: 'D', content: '2' }, { label: 'C', content: 'x' }],
	parts: [], images: [], answer: 'B',
};

test('choices keep source details and label order, leaving missing fields for the teacher', () => {
	const q = toQuestion({ ...choice, source_title: 'Đề ôn tập' });
	assert.deepEqual([q.section, q.number, fold(q.sourceTitle!)], ['I', 2, 'de on tap']);
	assert.deepEqual(q.options, ['1', '$2x$', 'x', '2']);
	assert.equal(q.answer, 'B');
	assert.ok(validQuestion(q));
	const missing = toQuestion({ ...choice, options: choice.options.slice(0, 3), answer: '' });
	assert.deepEqual(missing.options, ['1', '$2x$', '', '2']);
	assert.equal(missing.answer, '');
	assert.ok(!validQuestion({ ...missing, answer: 'A' }));
	assert.ok(!validQuestion({ ...q, answer: 'E' }));
	assert.ok(!validQuestion({ ...q, options: ['1', '2', '3'] }));
});

test('duplicates ignore topic and outer whitespace but preserve answer and option order', () => {
	const q = toQuestion(choice);
	assert.ok(sameQuestion(q, { ...q, topic: 4, text: ' ' + q.text, answer: q.answer + ' ', options: q.options?.map(x => x + ' ') }));
	assert.ok(!sameQuestion(q, { ...q, answer: 'A' }));
	assert.ok(!sameQuestion(q, { ...q, options: q.options?.slice().reverse() }));
	assert.ok(!sameQuestion(q, { ...q, type: 'short' }));
});

const binary: ExamQuestion = {
	...choice, section: 'II', type: 'true_false', content: 'Cho $f(x)=x^2$.', options: [], answer: [false, true],
	parts: [{ label: 'a', content: '$f(1)=0$' }, { label: 'b', content: '$f(2)=4$' }],
};

test('true/false statements stay grouped and missing answers stay distinct from false', () => {
	const q = toQuestion(binary);
	assert.equal(q.answer, '');
	assert.deepEqual(q.parts?.map(p => p.answer), ['Sai', 'Đúng']);
	assert.ok(validQuestion(q));
	const partial = toQuestion({ ...binary, answer: [false] });
	assert.deepEqual(partial.parts?.map(p => p.answer), ['Sai', '']);
	assert.ok(!validQuestion({ ...partial, answer: 'Đúng' }));
	assert.ok(!sameQuestion(q, partial));
	const copy = toQuestion(binary);
	assert.ok(sameQuestion(q, copy));
	copy.parts![0].content = ' ';
	assert.ok(!sameQuestion(q, copy));
	assert.ok(!validQuestion(copy));
	assert.equal(binary.parts[0].content, '$f(1)=0$');
});

test('single true/false questions permit manual completion', () => {
	const q = toQuestion({ ...binary, parts: [], answer: [] });
	assert.equal(q.answer, '');
	assert.ok(!validQuestion(q));
	assert.ok(validQuestion({ ...q, answer: 'Sai' }));
	assert.ok(!validQuestion({ ...q, answer: 'A' }));
});

test('short answers preserve formatting and images appear once', () => {
	const q = toQuestion({
		...choice, type: 'short_answer', section: 'III', options: [], answer: '$-4,6$',
		content: 'Tìm giá trị nhỏ nhất.\n![Đồ thị](/api/images/a.png)',
		images: [{ url: '/api/images/a.png' }, { url: '/api/images/b.png', alt: 'Bảng' }],
	});
	assert.equal(q.text, 'Tìm giá trị nhỏ nhất.\n![Đồ thị](/api/images/a.png)\n\n![Bảng](/api/images/b.png)');
	assert.equal(q.answer, '$-4,6$');
	assert.ok(validQuestion(q));
	assert.ok(!validQuestion({ ...q, text: ' ' }));
	assert.ok(!validQuestion({ ...q, answer: ' ' }));
});

test('missing figures stay with the question and its options until the reminders are replaced', () => {
	const figure = '[Xem hình ở trang 1 trong bản gốc]';
	const chart = '[Xem biểu đồ ở trang 2 trong bản gốc]';
	const q = toQuestion({
		...choice, content: 'So sánh hai hình.\n' + figure,
		options: [{ label: 'A', content: chart }],
	});
	assert.deepEqual(imageNotes({ ...q, answer: 'A' }), [figure, chart]);
	assert.deepEqual(imageNotes({ ...q, text: 'So sánh hai hình vuông.' }), [chart]);
	assert.deepEqual(imageNotes(toQuestion(choice)), []);
	assert.deepEqual(imageNotes({ ...q, text: '[Xem hình trong bản gốc]', options: [] }), ['[Xem hình trong bản gốc]']);
});
