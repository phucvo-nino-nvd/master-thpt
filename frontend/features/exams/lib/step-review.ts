/**
 * Small, ungraded checks with fresh numbers. These never carry a bank answer,
 * change the learner's history, or imply that the original error was fixed.
 */
export type Step = {
	title: string;
	prompt: string;
	fields: [label: string, expected: number][];
	hint: string;
	worked: string;
	reversed?: string;
};

type Guidance = {
	status: 'guided' | 'clarify';
	knowledge_id: string | null;
	error_type?: string;
};

export const stepCount = 3;

// The vertex can be inside or outside the interval.
function quadratic(i: number, maximum: boolean, error: string): Step {
	const [h, right, constant] = [[3, 2, 14], [2, 5, 11], [4, 3, 18]][i];
	const sign = maximum ? -1 : 1;
	const y = (x: number) => constant + sign * (x*x - 2*h*x);
	const fn = maximum ? `−x² + ${2*h}x + ${constant}` : `x² − ${2*h}x + ${constant}`;
	const intro = `Cho f(x) = ${fn}.`;
	const kind = maximum ? 'lớn nhất' : 'nhỏ nhất';
	const point = Math.min(h, right);
	if (error === 'wrong_condition') {
		return {
			title: 'Kiểm tra điểm thuộc đoạn',
			prompt: `${intro} Đỉnh parabol có hoành độ ${h}. Trên đoạn [0, ${right}], hàm số đạt giá trị ${kind} tại x bằng bao nhiêu?`,
			fields: [['Giá trị x', point]],
			hint: 'Đỉnh có thuộc đoạn đã cho không? So sánh các điểm hợp lệ và hai đầu mút.',
			worked: `${h > right ? 'Đỉnh nằm ngoài đoạn' : 'Đỉnh nằm trong đoạn'}. Với f(0) = ${y(0)} và f(${right}) = ${y(right)}, giá trị ${kind} là f(${point}) = ${y(point)}.`,
		};
	}
	if (error === 'calculation_error') {
		return {
			title: 'Tính giá trị tại một điểm',
			prompt: `${intro} Trên đoạn [0, ${right}], hàm số đạt giá trị ${kind} tại x = ${point}. Tính giá trị đó.`,
			fields: [[`f(${point})`, y(point)]],
			hint: 'Thay cùng một giá trị x vào cả hai hạng tử chứa x. Tính bình phương trước.',
			worked: `f(${point}) = ${sign*point*point} ${maximum ? '+' : '−'} ${2*h*point} + ${constant} = ${y(point)}.`,
		};
	}
	return {
		title: 'Tìm tọa độ đỉnh parabol',
		prompt: `${intro} Tìm tọa độ đỉnh của đồ thị hàm số.`,
		fields: [['Hoành độ', h], ['Tung độ', y(h)]],
		hint: 'Dùng x = −b/(2a) rồi thay hoành độ vừa tìm vào hàm số.',
		worked: `Viết lại f(x) = (x − ${h})² + ${y(h)} nên đỉnh là (${h}, ${y(h)}).`,
	};
}

function groupedMean(i: number, calculate: boolean): Step {
	const [a, left, right] = [[0, 3, 2], [10, 1, 4], [20, 2, 3]][i];
	const context = `Hai nhóm [${a}, ${a+10}) và [${a+10}, ${a+20}) có tần số lần lượt là ${left} và ${right}.`;
	const mean = ((a+5)*left + (a+15)*right) / (left+right);
	const formula = `(${a+5} × ${left} + ${a+15} × ${right}) ÷ ${left+right}`;
	const worked = `Hai trung điểm là ${a+5} và ${a+15}. Số trung bình là ${formula} = ${mean}.`;
	return calculate ? {
		title: 'Tính trung bình có trọng số',
		prompt: `${context} Tính số trung bình theo biểu thức ${formula}.`,
		fields: [['Số trung bình', mean]],
		hint: 'Tính từng tích, cộng lại rồi mới chia cho tổng tần số.',
		worked,
	} : {
		title: 'Chọn giá trị đại diện',
		prompt: `${context} Ghi giá trị đại diện của từng nhóm để tính số trung bình.`,
		fields: [['Nhóm đầu', a+5], ['Nhóm sau', a+15]],
		hint: 'Mỗi giá trị đại diện là trung điểm của khoảng tương ứng.',
		worked,
	};
}

function criticalPoint(i: number): Step {
	const [touch, turn] = [[1, 3], [5, 2], [4, 6]][i];
	return {
		title: 'Phân biệt nghiệm và điểm cực trị',
		prompt: `Biết f′(x) = (x − ${touch})²(x − ${turn}) trên ℝ. Tại hoành độ nào hàm số có cực trị?`,
		fields: [['Hoành độ', turn]],
		hint: 'Xét dấu đạo hàm ở hai phía mỗi nghiệm. Đạo hàm bằng 0 chưa đủ để kết luận.',
		worked: `Tại x = ${touch}, đạo hàm không đổi dấu. Chỉ tại x = ${turn}, đạo hàm đổi từ âm sang dương nên hàm số có cực tiểu.`,
	};
}

function distance(i: number, calculate: boolean): Step {
	const [a, b, c, x, y, z, k] = [
		[3, 4, 0, 1, 2, 4, -1],
		[2, 3, 6, 1, 2, 1, -35],
		[4, 0, 3, 2, 1, 3, 3],
	][i];
	const plane = ['3x + 4y − 1', '2x + 3y + 6z − 35', '4x + 3z + 3'][i];
	const top = Math.abs(a*x + b*y + c*z + k);
	const bottom = Math.sqrt(a*a + b*b + c*c);
	const sub = ['3 × 1 + 4 × 2 − 1', '2 × 1 + 3 × 2 + 6 × 1 − 35', '4 × 2 + 3 × 3 + 3'][i];
	const start = `Cho B(${x}, ${y}, ${z}) và mặt phẳng ${plane} = 0.`;
	const worked = `|${sub}| = ${top}. Độ dài vectơ pháp tuyến là √(${a}² + ${b}² + ${c}²) = ${bottom}. Khoảng cách bằng ${top} ÷ ${bottom} = ${top/bottom}.`;
	return calculate ? {
		title: 'Kiểm tra phép chia',
		prompt: `${start} Hãy tính khoảng cách d = |${sub}| ÷ ${bottom}.`,
		fields: [['Khoảng cách', top/bottom]],
		hint: 'Tính trong dấu giá trị tuyệt đối trước. Nhân kết quả với số chia để kiểm tra lại.',
		worked,
	} : {
		title: 'Kiểm tra tử số và mẫu số',
		prompt: `${start} Viết hai giá trị trong công thức khoảng cách từ B đến mặt phẳng, trước khi rút gọn.`,
		fields: [['Tử số', top], ['Mẫu số', bottom]],
		hint: 'Tính riêng giá trị tuyệt đối sau khi thay tọa độ B và độ dài vectơ pháp tuyến.',
		reversed: 'Hai giá trị đang đổi chỗ. Độ dài vectơ pháp tuyến nằm ở mẫu số.',
		worked,
	};
}

const powers = ['⁰', '¹', '²', '³', '⁴', '⁵'];
function powerRule(i: number, integrate: boolean, calculate: boolean): Step {
	const [a, n, x] = [[6, 2, 2], [12, 3, 2], [5, 4, 2]][i];
	const exponent = integrate ? n+1 : n-1;
	const coefficient = integrate ? a/exponent : a*n;
	const rule = integrate ? 'nguyên hàm' : 'đạo hàm';
	const expression = `${a}x${powers[n]}`;
	const simplest = `${coefficient}x${exponent === 1 ? '' : powers[exponent]}`;
	const expanded = integrate ? `(${a} ÷ ${n+1})x${powers[n+1]}` : `${a} × ${n} × x${powers[n-1]}`;
	if (calculate) {
		const value = coefficient*x**exponent;
		const given = integrate ? `F là một nguyên hàm của ${expression}, F(0) = 0.` : `f(x) = ${expression}.`;
		const symbol = integrate ? 'F' : 'f′';
		return {
			title: `Tính giá trị ${rule}`,
			prompt: `${given} Biết ${symbol}(x) = ${expanded}. Tính ${symbol}(${x}).`,
			fields: [[`${symbol}(${x})`, value]],
			hint: 'Thay x vào biểu thức. Tính lũy thừa trước rồi nhân với hệ số.',
			worked: `${symbol}(x) = ${simplest}. Thay x = ${x} được ${coefficient} × ${x}${powers[exponent]} = ${value}.`,
		};
	}
	return {
		title: `Áp dụng quy tắc ${rule}`,
		prompt: `Viết ${rule} của ${expression} dưới dạng axᵇ${integrate ? ' + C' : ''}. Tìm a và b.`,
		fields: [['Hệ số a', coefficient], ['Số mũ b', exponent]],
		hint: integrate ? 'Tăng số mũ lên một rồi chia hệ số cho số mũ mới.' : 'Nhân hệ số với số mũ hiện tại rồi giảm số mũ đi một.',
		worked: `Ta có ${expanded} = ${simplest}${integrate ? '. Khi viết họ nguyên hàm, thêm hằng số C' : ''}.`,
	};
}

function probability(i: number, calculate: boolean): Step {
	const [n, chess, music, both] = [[30, 12, 9, 3], [36, 15, 10, 6], [40, 20, 12, 4]][i];
	const context = `Lớp có ${n} bạn, ${chess} bạn chơi cờ, ${music} bạn chơi đàn và ${both} bạn làm cả hai.`;
	const percent = both*100/chess;
	const worked = `Trong ${chess} bạn chơi cờ có ${both} bạn chơi đàn. Xác suất bằng ${both}/${chess} = ${percent}%.`;
	return calculate ? {
		title: 'Đổi tỉ lệ sang phần trăm',
		prompt: `${context} Xác suất chơi đàn khi đã biết bạn đó chơi cờ là ${both}/${chess}. Tính tỉ lệ phần trăm.`,
		fields: [['Tỉ lệ (%)', percent]],
		hint: 'Nhân tỉ số với 100 và chỉ nhập phần số.',
		worked,
	} : {
		title: 'Xác định nhóm đã biết',
		prompt: `${context} Chọn ngẫu nhiên một bạn trong lớp. Biết bạn đó chơi cờ, tính xác suất bạn đó chơi đàn. Dùng số người thực tế trước khi rút gọn.`,
		fields: [['Số bạn thuận lợi', both], ['Số bạn xét đến', chess]],
		hint: 'Giữ lại đúng những bạn thỏa điều kiện đã biết, rồi đếm số bạn thỏa cả hai.',
		worked,
	};
}

export function stepFor(guidance: Guidance, variant = 0): Step | null {
	const { status, knowledge_id: topic, error_type: error } = guidance;
	if (status !== 'guided' || !topic || !Number.isInteger(variant) || variant < 0 || variant >= stepCount) return null;
	const calculate = error === 'calculation_error';
	const formula = error === 'wrong_formula';
	switch (topic) {
		case 'DO_THI_HAM_SO':
		case 'HAM_SO_BAC_HAI':
			return formula || calculate || error === 'wrong_condition' ? quadratic(variant, false, error) : null;
		case 'GIA_TRI_LON_NHAT':
		case 'GIA_TRI_NHO_NHAT':
		case 'PHUONG_PHAP_TIM_GIA_TRI_LON_NHAT_NHO_NHAT':
			return calculate || error === 'wrong_condition' ? quadratic(variant, topic !== 'GIA_TRI_NHO_NHAT', error) : null;
		case 'MAU_SO_LIEU_GHEP_NHOM':
			return calculate || formula ? groupedMean(variant, calculate) : null;
		case 'DIEM_CUC_TRI':
		case 'BANG_BIEN_THIEN':
			return error === 'wrong_condition' || error === 'wrong_concept' ? criticalPoint(variant) : null;
		case 'KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG':
			return calculate || formula ? distance(variant, calculate) : null;
		case 'DAO_HAM':
		case 'DAO_HAM_TAI_MOT_DIEM':
		case 'DAO_HAM_CUA_HAM_SO_X_N':
			return calculate || formula ? powerRule(variant, false, calculate) : null;
		case 'NGUYEN_HAM':
		case 'HO_NGUYEN_HAM':
		case 'NGUYEN_HAM_HAM_SO_LUY_THUA':
			return calculate || formula ? powerRule(variant, true, calculate) : null;
		case 'XAC_SUAT_DIEU_KIEN':
			return calculate || formula || error === 'wrong_setup' ? probability(variant, calculate) : null;
		case 'PHUONG_TRINH_LOGARIT':
		case 'HAM_LOGARIT':
		case 'LOGARIT':
			if (error === 'wrong_condition') {
				const k = [3, 7, 12][variant];
				return {
					title: 'Kiểm tra điều kiện của logarit',
					prompt: `Số nguyên x nhỏ nhất để log₂(x − ${k}) xác định là bao nhiêu?`,
					fields: [['Giá trị x', k + 1]],
					hint: 'Biểu thức bên trong logarit phải dương. Số 0 có thỏa điều kiện đó không?',
					worked: `x − ${k} > 0 nên x > ${k}. Số nguyên nhỏ nhất thỏa mãn là ${k+1}.`,
				};
			}
	}
	return null;
}

export function checkStep(step: Step, answers: string[]) {
	const values = answers.map(raw => raw.trim().replace('−', '-'));
	if (values.length !== step.fields.length || values.some(v => !/^[+-]?\d{1,8}(?:[,.]\d{1,6})?$/.test(v))) {
		return { correct: false, message: 'Mỗi ô cần một số. Em có thể dùng dấu phẩy hoặc dấu chấm thập phân.' };
	}
	const numbers = values.map(v => Number(v.replace(',', '.')));
	if (step.fields.every(([, expected], n) => numbers[n] === expected)) {
		return { correct: true, message: step.worked };
	}
	if (step.reversed && numbers[0] === step.fields[1][1] && numbers[1] === step.fields[0][1]) {
		return { correct: false, message: step.reversed };
	}
	return { correct: false, message: step.hint };
}
