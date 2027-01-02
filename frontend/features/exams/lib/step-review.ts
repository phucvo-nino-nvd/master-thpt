import { spaceStep } from './step-review-space.ts';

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
		worked: `Viết lại f(x) = ${maximum ? '−' : ''}(x − ${h})² + ${y(h)} nên đỉnh là (${h}, ${y(h)}).`,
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

function linear(a: number, b: number) {
	return `${a === 1 ? '' : a}x ${b < 0 ? '−' : '+'} ${Math.abs(b)}`;
}

function monotonicity(i: number, increasing: boolean, calculate: boolean): Step {
	const [a, b] = [[-1.5, 2], [1, 3.5], [-4, -0.5]][i];
	const product = `(${linear(2, -2*a)})(${linear(2, -2*b)})`;
	const kind = increasing ? 'đồng biến' : 'nghịch biến';
	const sign = increasing ? 'dương' : 'âm';
	const given = `Hàm bậc ba f có f′(x) = ${increasing ? '−' : ''}${product} trên ℝ.`;
	// Finding the two roots alone cannot show whether f′ changes sign in
	// the right direction. Include a test point, sometimes outside (a, b).
	const probe = [0, 0, -2][i];
	const derivative = (increasing ? -1 : 1) * (2*probe - 2*a) * (2*probe - 2*b);
	const fields: Step['fields'] = [['Mốc trái a', a], ['Mốc phải b', b]];
	if (!calculate) fields.push([`f′(${probe})`, derivative]);
	const verification = calculate ? '' : ` Thay x = ${probe} vào đạo hàm được f′(${probe}) = ${derivative}.`;
	return {
		title: calculate ? 'Tính hai mốc trong bảng biến thiên' : `Tìm khoảng ${kind} từ dấu đạo hàm`,
		prompt: calculate
			? `${given} Hàm số ${kind} giữa hai nghiệm a < b của f′(x) = 0. Tính a, b.`
			: `${given} Tìm khoảng mở (a; b) lớn nhất mà f ${kind}. Tính thêm f′(${probe}) để kiểm tra dấu.`,
		fields,
		hint: calculate
			? 'Cho từng thừa số bằng 0. Khi chuyển hằng số sang vế phải, nhớ đổi dấu trước khi chia cho 2.'
			: `Xét dấu trên cả ba khoảng để tìm nơi f′ ${sign}. Khi thay x = ${probe}, nhớ giữ dấu trước tích.`,
		reversed: 'Hai mốc đang ngược thứ tự. Mốc trái phải nhỏ hơn mốc phải.',
		worked: `Đạo hàm bằng 0 tại ${a} và ${b}.${verification} Giữa hai mốc, hai thừa số trái dấu${increasing ? ', có thêm dấu trừ phía trước' : ''} nên f′ ${sign}. Ngoài hai mốc, f′ có dấu ngược lại. Vậy f ${kind} trên (${a}; ${b}).`,
	};
}

function motion(i: number, calculate: boolean): Step {
	const [a, b, t] = [[2, 11, 2], [3, 7, 4], [4, 5, 3]][i];
	const given = `Một vật chuyển động thẳng có tọa độ s(t) = ${a}t² − ${b}t + 5 (m), với t ≥ 0 tính bằng giây.`;
	const velocity = `v(t) = ${2*a}t − ${b}`;
	return calculate ? {
		title: 'Tính vận tốc có dấu',
		prompt: `${given} Biết ${velocity}. Tính vận tốc tại t = ${t}, theo m/s.`,
		fields: [['Vận tốc (m/s)', 2*a*t-b]],
		hint: 'Nhân hệ số của t với thời điểm đã cho rồi trừ hằng số. Vận tốc có thể âm.',
		worked: `v(${t}) = ${2*a} × ${t} − ${b} = ${2*a*t-b} m/s. Dấu của vận tốc cho biết chiều chuyển động.`,
	} : {
		title: 'Từ tọa độ đến vận tốc',
		prompt: `${given} Viết vận tốc dưới dạng v(t) = mt + n. Tìm m và n.`,
		fields: [['Hệ số m', 2*a], ['Hằng số n', -b]],
		hint: 'Vận tốc tức thời là đạo hàm của tọa độ theo thời gian. Lấy đạo hàm từng hạng tử, kể cả hằng số.',
		worked: `Từ v(t) = s′(t), đạo hàm của ${a}t² là ${2*a}t, của −${b}t là −${b} và của 5 là 0. Do đó ${velocity}.`,
	};
}

function tangent(i: number, calculate: boolean): Step {
	const [k, c, x] = [[6, 2, 1], [3, 4, -2], [4, 5, 3]][i];
	const y = x*x-k*x+c;
	const m = 2*x-k;
	const b = y-m*x;
	const given = `Cho f(x) = x² − ${k}x + ${c}.`;
	const intercept = `Tiếp tuyến qua M(${x}; ${y}) nên b = ${y} − (${m}) × (${x}) = ${b}.`;
	return calculate ? {
		title: 'Tính tung độ gốc của tiếp tuyến',
		prompt: `${given} Tiếp tuyến y = ax + b tại M(${x}; ${y}) có a = ${m}. Tính b.`,
		fields: [['Tung độ gốc b', b]],
		hint: 'Thay tọa độ M vào y = ax + b. Tính tích ax kèm dấu rồi lấy y trừ tích đó.',
		worked: intercept,
	} : {
		title: 'Lập phương trình tiếp tuyến',
		prompt: `${given} Tiếp tuyến của đồ thị tại điểm có hoành độ ${x} có dạng y = ax + b. Tìm a và b.`,
		fields: [['Hệ số góc a', m], ['Tung độ gốc b', b]],
		hint: 'Hệ số góc là giá trị đạo hàm tại hoành độ tiếp điểm. Tính thêm tung độ tiếp điểm để tìm b.',
		worked: `Ta có f′(x) = 2x − ${k} nên a = f′(${x}) = ${m}. ${intercept}`,
	};
}

function verticalCondition(i: number): Step {
	const [hole, pole] = [[-2, 1.5], [3, -2.5], [-4, -1]][i];
	const common = linear(1, -hole), factor = linear(2, -2*pole);
	return {
		title: 'Phân biệt điểm khuyết và tiệm cận đứng',
		prompt: `Cho f(x) = (${common}) / [(${common})(${factor})]. Tiệm cận đứng của đồ thị là x = c. Tìm c.`,
		fields: [['Hoành độ c', pole]],
		hint: 'Rút gọn nhân tử chung trên tập xác định. Ở nghiệm nào của mẫu thì hàm số có giới hạn vô cực từ một phía?',
		worked: `Trên tập xác định, f(x) = 1/(${factor}). Khi x tiến tới ${hole}, giới hạn hữu hạn. Chỉ tại ${pole} thì mẫu còn lại tiến tới 0 và tử bằng 1, nên tiệm cận đứng là x = ${pole}.`,
	};
}

function asymptote(i: number, kind: 'vertical' | 'horizontal' | 'both', calculate: boolean): Step {
	const [a, b, c, d] = [[3, 1, 2, -5], [-8, 5, 4, 3], [5, -1, 2, 6]][i];
	const num = linear(a, b), den = linear(c, d);
	const given = `Cho f(x) = (${num})/(${den}).`;
	const vertical = `Mẫu bằng 0 tại x = ${-d}/${c} = ${-d/c}. Tử khác 0 ở đó nên tiệm cận đứng là x = ${-d/c}.`;
	const horizontal = `Chia tử và mẫu cho x rồi cho x tiến tới +∞, ta được ${a}/${c} = ${a/c}. Tiệm cận ngang là y = ${a/c}.`;
	if (kind === 'vertical') {
		return {
			title: calculate ? 'Giải phương trình mẫu bằng 0' : 'Tìm tiệm cận đứng',
			prompt: `${given} ${calculate ? `Giải ${den} = 0 để tìm c` : 'Tìm c'} sao cho x = c là tiệm cận đứng của đồ thị.`,
			fields: [['Hoành độ c', -d/c]],
			hint: calculate ? 'Chuyển hằng số sang vế kia rồi chia cho hệ số của x.' : 'Tìm nghiệm của mẫu rồi kiểm tra xem tử có khác 0 tại nghiệm đó không.',
			worked: vertical,
		};
	}
	if (kind === 'horizontal') {
		return {
			title: calculate ? 'Tính tỉ số hai hệ số' : 'Tìm tiệm cận ngang',
			prompt: `${given} Tìm c để y = c là tiệm cận ngang của đồ thị.${calculate ? ' Hãy chia hệ số của x ở tử cho hệ số của x ở mẫu.' : ''}`,
			fields: [['Tung độ c', a/c]],
			hint: calculate ? 'Xác định dấu của thương rồi chia hai giá trị tuyệt đối. Nhân kết quả với mẫu để kiểm tra lại.' : 'Hai đa thức cùng bậc. Chia cả tử và mẫu cho x rồi xét giới hạn khi x tiến tới +∞.',
			worked: horizontal,
		};
	}
	return {
		title: calculate ? 'Tính hai mốc tiệm cận' : 'Phân biệt hai tiệm cận của hàm phân thức',
		prompt: `${given} Tìm p, q để hai tiệm cận là x = p và y = q.${calculate ? ' Giải phương trình mẫu bằng 0 để tìm p và chia hệ số của x ở tử cho hệ số của x ở mẫu để tìm q.' : ''}`,
		fields: [['Hoành độ p', -d/c], ['Tung độ q', a/c]],
		hint: calculate ? 'Giữ dấu của từng tử số khi chia, rồi kiểm tra bằng phép nhân.' : 'Giải phương trình mẫu bằng 0 để tìm p. Xét giới hạn khi x tiến tới +∞ để tìm q.',
		reversed: 'Hai kết quả đang đổi chỗ. Ô đầu là hoành độ của tiệm cận đứng.',
		worked: `${vertical} ${horizontal}`,
	};
}

function exponential(i: number, calculate: boolean): Step {
	if (i === 2 && !calculate) {
		return {
			title: 'Viết nghiệm bằng logarit',
			prompt: 'Cho 5^(x + 1) = 35. Viết nghiệm dưới dạng x = log₅(m). Tìm m.',
			fields: [['Giá trị m', 7]],
			hint: 'Tách 5^(x + 1) thành 5 × 5^x. Cần chia cả hai vế cho số nào để còn 5^x?',
			worked: '5 × 5^x = 35 nên 5^x = 7. Do đó x = log₅(7), tức m = 7.',
		};
	}
	const [base, a, b, power] = [[2, 2, 5, 3], [3, 2, -3, 2], [5, 4, 4, 3]][i];
	const exponent = linear(a, b);
	const rhs = base**power;
	const equation = `${base}^(${exponent}) = ${rhs}`;
	const x = (power-b)/a;
	return {
		title: calculate ? 'Giải phương trình sau khi so sánh số mũ' : 'Đưa hai vế về cùng cơ số',
		prompt: calculate
			? `Phương trình ${equation} đã đưa về ${exponent} = ${power}. Tính x.`
			: `Giải phương trình mũ ${equation} trên ℝ.`,
		fields: [['Nghiệm x', x]],
		hint: calculate
			? 'Chuyển hằng số sang vế phải rồi chia cho hệ số của x. Nghiệm có thể âm hoặc là số thập phân.'
			: `Viết vế phải thành một lũy thừa của ${base}. Hai lũy thừa cùng cơ số lớn hơn 1 bằng nhau khi số mũ bằng nhau.`,
		worked: `Vì ${rhs} = ${base}${powers[power]} nên ${exponent} = ${power}. Suy ra x = (${power} − (${b}))/${a} = ${x}.`,
	};
}

function progression(i: number, calculate: boolean): Step {
	const [first, second, n] = [[4, 1, 7], [-3, 2, 5], [8, 6, 8]][i];
	const d = second-first;
	const term = first + (n-1)*d;
	const given = `Cho cấp số cộng có u₁ = ${first}, u₂ = ${second}.`;
	const nth = 'u' + '₀₁₂₃₄₅₆₇₈₉'[n];
	return {
		title: calculate ? 'Tính công sai và số hạng có dấu' : 'Đếm số lần cộng công sai',
		prompt: `${given} Tìm công sai d và ${nth}.${calculate ? ` Dùng d = u₂ − u₁ và ${nth} = u₁ + (${n} − 1)d.` : ''}`,
		fields: [['Công sai d', d], [nth, term]],
		hint: calculate
			? 'Đặt số âm trong ngoặc khi trừ. Tính tích với d trước khi cộng số hạng đầu.'
			: 'Lấy số hạng sau trừ số hạng ngay trước để tìm d. Từ số hạng đầu đến số hạng thứ n có n − 1 bước.',
		worked: `Ta có d = ${second} − (${first}) = ${d}. Sau ${n-1} bước, ${nth} = ${first} + ${n-1} × (${d}) = ${term}.`,
	};
}

function groupedVariance(i: number, calculate: boolean): Step {
	const [start, width, p, q] = [[0, 4, 1, 3], [10, 6, 2, 4], [20, 10, 3, 2]][i];
	const x = start+width/2, y = x+width;
	const mean = (x*p+y*q)/(p+q);
	const variance = (p*(x-mean)**2 + q*(y-mean)**2)/(p+q);
	const formula = `[${p} × (${x} − ${mean})² + ${q} × (${y} − ${mean})²]/${p+q}`;
	const given = `Hai nhóm [${start}; ${start+width}) và [${start+width}; ${start+2*width}) có tần số lần lượt là ${p} và ${q}. Số trung bình là ${mean}.`;
	return {
		title: calculate ? 'Tính tổng bình phương có trọng số' : 'Chọn công thức phương sai ghép nhóm',
		prompt: `${given} Tính phương sai không hiệu chỉnh s²${calculate ? ` = ${formula}` : ' của mẫu ghép nhóm'}.`,
		fields: [['Phương sai s²', variance]],
		hint: calculate
			? 'Tính từng hiệu trong ngoặc, bình phương rồi nhân với tần số tương ứng. Chia sau khi cộng cả hai tích.'
			: 'Dùng trung điểm mỗi nhóm. Nhân bình phương độ lệch so với số trung bình với tần số, cộng lại rồi chia cho tổng tần số.',
		worked: `Hai trung điểm là ${x} và ${y}, tổng tần số là ${p+q}. Vậy s² = ${formula} = ${variance}.`,
	};
}

export function stepFor(guidance: Guidance, variant = 0): Step | null {
	const { status, knowledge_id: topic, error_type: error } = guidance;
	if (status !== 'guided' || !topic || !Number.isInteger(variant) || variant < 0 || variant >= stepCount) return null;
	const calculate = error === 'calculation_error';
	const formula = error === 'wrong_formula';
	const condition = error === 'wrong_condition';
	switch (topic) {
		case 'DO_THI_HAM_SO':
		case 'HAM_SO_BAC_HAI':
			return formula || calculate || condition ? quadratic(variant, false, error) : null;
		case 'TINH_CHAT_HAM_SO_BAC_HAI':
			return formula || calculate || condition ? quadratic(variant, true, error) : null;
		case 'KHOANG_DONG_BIEN':
		case 'KHOANG_NGHICH_BIEN':
		case 'DINH_LI_TINH_DON_DIEU':
		case 'KHAO_SAT_HAM_BAC_BA':
			return condition || calculate ? monotonicity(variant, topic !== 'KHOANG_NGHICH_BIEN', calculate) : null;
		case 'PHUONG_TRINH_CHUYEN_DONG':
			return formula || calculate ? motion(variant, calculate) : null;
		case 'PHUONG_TRINH_TIEP_TUYEN_DO_THI_HAM_SO':
		case 'VIET_PHUONG_TRINH_TIEP_TUYEN':
			return formula || calculate ? tangent(variant, calculate) : null;
		case 'TIM_TIEM_CAN_DUNG':
		case 'DUONG_TIEM_CAN_DUNG':
			if (condition) return verticalCondition(variant);
			return formula || calculate ? asymptote(variant, 'vertical', calculate) : null;
		case 'TIM_TIEM_CAN_NGANG':
		case 'DUONG_TIEM_CAN_NGANG':
			return formula || calculate ? asymptote(variant, 'horizontal', calculate) : null;
		case 'HAM_PHAN_THUC_HUU_TI_DON_GIAN':
			return formula || calculate ? asymptote(variant, 'both', calculate) : null;
		case 'PHUONG_TRINH_MU':
		case 'PHUONG_PHAP_GIAI_PHUONG_TRINH_MU':
			return formula || calculate ? exponential(variant, calculate) : null;
		case 'CAP_SO_CONG':
		case 'CONG_SAI':
		case 'CONG_THUC_SO_HANG_TONG_QUAT':
			return formula || calculate ? progression(variant, calculate) : null;
		case 'PHUONG_SAI_MAU_GHEP_NHOM':
			return formula || calculate ? groupedVariance(variant, calculate) : null;
		case 'GIA_TRI_LON_NHAT':
		case 'GIA_TRI_NHO_NHAT':
		case 'PHUONG_PHAP_TIM_GIA_TRI_LON_NHAT_NHO_NHAT':
			return calculate || condition ? quadratic(variant, topic !== 'GIA_TRI_NHO_NHAT', error) : null;
		case 'MAU_SO_LIEU_GHEP_NHOM':
		case 'PHUONG_PHAP_TINH_SO_TRUNG_BINH':
			return calculate || formula ? groupedMean(variant, calculate) : null;
		case 'DIEM_CUC_TRI':
		case 'BANG_BIEN_THIEN':
			return condition || error === 'wrong_concept' ? criticalPoint(variant) : null;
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
			if (condition) {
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
	return error ? spaceStep(topic, error, variant) : null;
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
