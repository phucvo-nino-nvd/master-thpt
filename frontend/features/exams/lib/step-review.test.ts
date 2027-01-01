import assert from 'node:assert/strict';
import test from 'node:test';
import { checkStep, stepCount, stepFor } from './step-review.ts';

const plane = 'KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG';
const guided = (knowledge_id: string, error_type: string) => ({ status: 'guided' as const, knowledge_id, error_type });

test('a suspected inversion is tested by recording both quantities, not the quotient or a lucky guess', () => {
	const step = stepFor(guided(plane, 'wrong_formula'))!;
	assert.equal(checkStep(step, ['10', '5']).correct, true);
	assert.match(checkStep(step, ['5', '10']).message, /đổi chỗ/);
	for (const answers of [['2'], ['2', '1'], ['10', '0'], ['5', '5'], ['1', '0.5']]) {
		assert.equal(checkStep(step, answers).correct, false);
	}
	const arithmetic = stepFor(guided(plane, 'calculation_error'))!;
	assert.notEqual(arithmetic.prompt, step.prompt);
	assert.equal(checkStep(arithmetic, ['2,0']).correct, true);
	for (const wrong of ['0,5', '0.5']) {
		const response = checkStep(arithmetic, [wrong]);
		assert.equal(response.correct, false);
		assert.match(response.message, /Nhân kết quả/);
	}
});

test('independently worked variants of each supported step', () => {
	const checks: [string, string, number[][]][] = [
		[plane, 'wrong_formula', [[10,5], [21,7], [20,5]]],
		[plane, 'calculation_error', [[2], [3], [4]]],
		['DAO_HAM', 'wrong_formula', [[12,1], [36,2], [20,3]]],
		['DAO_HAM_TAI_MOT_DIEM', 'calculation_error', [[24], [144], [160]]],
		['NGUYEN_HAM', 'wrong_formula', [[2,3], [3,4], [1,5]]],
		['NGUYEN_HAM', 'calculation_error', [[16], [48], [32]]],
		['XAC_SUAT_DIEU_KIEN', 'wrong_setup', [[3,12], [6,15], [4,20]]],
		['XAC_SUAT_DIEU_KIEN', 'calculation_error', [[25], [40], [20]]],
		['LOGARIT', 'wrong_condition', [[4], [8], [13]]],
		['DO_THI_HAM_SO', 'wrong_formula', [[3,5], [2,7], [4,2]]],
		['HAM_SO_BAC_HAI', 'calculation_error', [[6], [7], [3]]],
		['GIA_TRI_LON_NHAT', 'wrong_condition', [[2], [2], [3]]],
		['GIA_TRI_NHO_NHAT', 'wrong_condition', [[2], [2], [3]]],
		['GIA_TRI_LON_NHAT', 'calculation_error', [[22], [15], [33]]],
		['MAU_SO_LIEU_GHEP_NHOM', 'wrong_formula', [[5,15], [15,25], [25,35]]],
		['MAU_SO_LIEU_GHEP_NHOM', 'calculation_error', [[9], [23], [31]]],
		['DIEM_CUC_TRI', 'wrong_condition', [[3], [2], [6]]],
	];
	for (const [topic, error, examples] of checks) {
		assert.equal(examples.length, stepCount);
		const prompts = new Set<string>();
		examples.forEach((numbers, n) => {
			const step = stepFor(guided(topic, error), n)!;
			prompts.add(step.prompt);
			assert.equal(checkStep(step, numbers.map(String)).correct, true, step.prompt);
			for (let field = 0; field < numbers.length; field++) {
				const wrong = numbers.map((x,i) => String(x + (i === field ? 1 : 0)));
				assert.equal(checkStep(step, wrong).correct, false);
			}
		});
		assert.equal(prompts.size, stepCount);
	}
});

test('ambiguous or unsupported topics, labels and variant numbers defer to existing guidance', () => {
	const input = guided(plane, 'wrong_formula');
	assert.equal(stepFor({ ...input, status: 'clarify' }), null);
	assert.equal(stepFor({ ...input, knowledge_id: null }), null);
	assert.equal(stepFor({ ...input, error_type: undefined }), null);
	for (const n of [0.5, -1, NaN, stepCount]) assert.equal(stepFor(input,n), null);
	for (const topic of ['', 'DAO_HAM_CUA_TICH_THUONG', 'made_up', 'toString']) assert.equal(stepFor(guided(topic, 'wrong_formula')), null);
	for (const label of ['other', 'misread_question', '', 'wrong_condition']) assert.equal(stepFor(guided(plane, label)), null);
});

test('integer checks handle Vietnamese decimals and reject blank, truncated or non-numeric answers', () => {
	const step = stepFor(guided('LOGARIT', 'wrong_condition'))!;
	for (const value of ['4', '+4', ' 4 ', '4,00', '4.000']) assert.equal(checkStep(step, [value]).correct, true);
	for (const value of ['', ' ', '4.1', '4,2', '4 / 1', '4abc', '4e0', '4.0.0', '0x04', 'Infinity', 'NaN', '−4']) {
		assert.equal(checkStep(step, [value]).correct, false, value);
	}
});
