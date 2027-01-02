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

// Hand-solved examples. Neither the answers nor the supported labels come from stepFor.
const labels = ['wrong_formula', 'calculation_error', 'wrong_condition'] as const;
type Examples = Partial<Record<typeof labels[number], number[][]>>;
const sameResult = (examples: number[][]) => ({ wrong_formula: examples, calculation_error: examples });
const centers = [[-3, 2, -4], [3.5, 0, -2], [1, 2.5, 4]];
const vectors = [[2, -3, 6], [-3, -4, -12], [-3, 6, 6]];
const onLine = [[-5, 8, -9], [-5, -15, -38], [5, -3, -10]];
const parameter = [[-2], [1.5], [-0.75]];
const roots = [[-1.5, 2], [1, 3.5], [-4, -0.5]];
const checks: [string[], Examples][] = [
	[['PHUONG_TRINH_MAT_CAU'], { ...sameResult([centers[0], centers[1], [3, 9]]), wrong_condition: [[28], [16], [23]] }],
	[['TAM_MAT_CAU'], sameResult(centers)],
	[['KHOANG_CACH_TRONG_KHONG_GIAN', 'CONG_THUC_DO_DAI_VECTO_KHONG_GIAN'], sameResult([[7], [13], [9]])],
	[['VECTO_CHI_PHUONG', 'THIET_LAP_TOA_DO_VECTO_THEO_TOA_DO_HAI_DAU_MUT', 'TOA_DO_VECTO_TRONG_KG'], sameResult([vectors[0], vectors[1], [0, 0, -5]])],
	[['PHUONG_TRINH_THAM_SO_DUONG_THANG_FORMULA', 'PHUONG_TRINH_THAM_SO_DUONG_THANG', 'PHUONG_TRINH_THAM_SO_HAI_DIEM'],
		{ wrong_formula: vectors, calculation_error: onLine }],
	[['PHUONG_TRINH_CHINH_TAC_DUONG_THANG_FORMULA', 'PHUONG_TRINH_CHINH_TAC_DUONG_THANG', 'PHUONG_TRINH_CHINH_TAC_HAI_DIEM'],
		{ wrong_formula: vectors, calculation_error: onLine }],
	[['MAT_PHANG_TOA_DO_3D'], { wrong_condition: parameter }],
	[['XAC_DINH_GIAO_DIEM_CUA_DUONG_THANG_VA_MAT_PHANG'],
		{ wrong_condition: parameter, calculation_error: [[-1, -4], [5, 8], [-0.25, -6.5]] }],
	[['KHOANG_DONG_BIEN', 'DINH_LI_TINH_DON_DIEU', 'KHAO_SAT_HAM_BAC_BA'],
		{ wrong_condition: [[-1.5, 2, 12], [1, 3.5, -14], [-4, -0.5, 12]], calculation_error: roots }],
	[['KHOANG_NGHICH_BIEN'],
		{ wrong_condition: [[-1.5, 2, -12], [1, 3.5, 14], [-4, -0.5, -12]], calculation_error: roots }],
	[['PHUONG_TRINH_CHUYEN_DONG'], { wrong_formula: [[4, -11], [6, -7], [8, -5]], calculation_error: [[-3], [17], [19]] }],
	[['PHUONG_TRINH_TIEP_TUYEN_DO_THI_HAM_SO', 'VIET_PHUONG_TRINH_TIEP_TUYEN'],
		{ wrong_formula: [[-4, 1], [-7, 0], [2, -4]], calculation_error: [[1], [0], [-4]] }],
	[['DUONG_TIEM_CAN_DUNG', 'TIM_TIEM_CAN_DUNG'], {
		...sameResult([[2.5], [-0.75], [-3]]), wrong_condition: [[1.5], [-2.5], [-1]],
	}],
	[['DUONG_TIEM_CAN_NGANG', 'TIM_TIEM_CAN_NGANG'], sameResult([[1.5], [-2], [2.5]])],
	[['HAM_PHAN_THUC_HUU_TI_DON_GIAN'], sameResult([[2.5, 1.5], [-0.75, -2], [-3, 2.5]])],
	[['PHUONG_TRINH_MU', 'PHUONG_PHAP_GIAI_PHUONG_TRINH_MU'],
		{ wrong_formula: [[-1], [2.5], [7]], calculation_error: [[-1], [2.5], [-0.25]] }],
	[['CAP_SO_CONG', 'CONG_SAI', 'CONG_THUC_SO_HANG_TONG_QUAT'], sameResult([[-3, -14], [5, 17], [-2, -6]])],
	[['PHUONG_SAI_MAU_GHEP_NHOM'], sameResult([[3], [8], [24]])],
	[['PHUONG_PHAP_TINH_SO_TRUNG_BINH'], { wrong_formula: [[5, 15], [15, 25], [25, 35]], calculation_error: [[9], [23], [31]] }],
	[['TINH_CHAT_HAM_SO_BAC_HAI'], {
		wrong_formula: [[3, 23], [2, 15], [4, 34]], calculation_error: [[22], [15], [33]], wrong_condition: [[2], [2], [3]],
	}],
];

for (const [topics, examples] of checks) {
	test(`three worked variants and error-specific prompts for ${topics.join(', ')}`, () => {
		assert.equal(stepCount, 3);
		for (const topic of topics) {
			const prompts = new Set<string>();
			for (const error of labels) {
				const input = guided(topic, error);
				assert.equal(stepFor({ ...input, status: 'clarify' }), null);
				const variants = examples[error];
				if (!variants) {
					assert.equal(stepFor(input), null);
					continue;
				}
				assert.equal(variants.length, stepCount);
				variants.forEach((expected, i) => {
					const step = stepFor(input, i)!;
					assert.ok(step, `${topic} ${error} #${i}`);
					assert.ok(!prompts.has(step.prompt), step.prompt);
					prompts.add(step.prompt);
					assert.equal(step.fields.length, expected.length);
					assert.ok(step.hint && step.worked && !step.prompt.includes(step.worked));
					const answers = expected.map(n => String(n).replace('.', ',').replace('-', '−'));
					assert.deepEqual(checkStep(step, answers), { correct: true, message: step.worked }, step.prompt);
					for (let j = 0; j < expected.length; j++) {
						const wrong = answers.slice();
						wrong[j] = String(expected[j] + 1);
						assert.deepEqual(checkStep(step, wrong), { correct: false, message: step.hint }, step.prompt);
					}
				});
			}
			for (const error of ['wrong_concept', 'misread_question', 'other', 'wrong_setup', '']) {
				assert.equal(stepFor(guided(topic, error)), null);
			}
		}
	});
}

test('rejects malformed values without truncating or discarding fields, accepts zero and signed decimals', () => {
	const center = stepFor(guided('TAM_MAT_CAU', 'calculation_error'), 1)!;
	for (const answers of [['3,5', '0', '−2'], ['+3.50', ' 0,0 ', ' -2.00 ']]) {
		assert.equal(checkStep(center, answers).correct, true);
	}
	for (const value of [' ', '\n\t', '', 'NaN', 'Infinity', '-Infinity', '0x0', '0e2', '0 0', '0,0.0', '0a', '−-0', '0,0000001', '000000000']) {
		assert.equal(checkStep(center, ['3,5', value, '-2']).correct, false, value);
	}
	for (const answers of [[], ['3.5', '0'], ['3.5', '0', '-2', '0'], ['3.5', '0', '−2/1']]) {
		assert.equal(checkStep(center, answers).correct, false);
	}
});

test('rejects a zero-radius sphere, removable holes, unsigned velocity and a reversed interval', () => {
	const radius = stepFor(guided('PHUONG_TRINH_MAT_CAU', 'wrong_condition'))!;
	for (const invalid of ['29', '30', '28,5', '-1']) assert.equal(checkStep(radius, [invalid]).correct, false);
	['-2', '3', '-4'].forEach((hole, i) => {
		const vertical = stepFor(guided('DUONG_TIEM_CAN_DUNG', 'wrong_condition'), i)!;
		assert.equal(checkStep(vertical, [hole]).correct, false);
	});
	const velocity = stepFor(guided('PHUONG_TRINH_CHUYEN_DONG', 'calculation_error'))!;
	assert.equal(checkStep(velocity, ['3']).correct, false);
	const rising = stepFor(guided('KHOANG_DONG_BIEN', 'wrong_condition'))!;
	const falling = stepFor(guided('KHOANG_NGHICH_BIEN', 'wrong_condition'))!;
	assert.match(rising.prompt, /−\(2x.*đồng biến/);
	assert.match(falling.prompt, /= \(2x.*nghịch biến/);
	assert.deepEqual(checkStep(rising, ['2', '-1,5', '12']), { correct: false, message: rising.reversed });
	assert.equal(checkStep(rising, ['-1,5', '2']).correct, false);
	assert.equal(checkStep(rising, ['-1,5', '2', '-12']).correct, false);
	assert.equal(checkStep(falling, ['-1,5', '2', '-12']).correct, true);
});
