import type { Step } from './step-review.ts';

// A missing linear term is intentional. Its coefficient is zero.
function sphere(i: number, error: string): Step {
	const [a, b, c] = [[6, -4, 8], [-7, 0, 4], [-2, -5, -8]][i];
	const term = (n: number, variable: string) => n ? ` ${n < 0 ? '−' : '+'} ${Math.abs(n)}${variable}` : '';
	const equation = `x² + y² + z²${term(a, 'x')}${term(b, 'y')}${term(c, 'z')}`;
	const x = -a/2, y = b === 0 ? 0 : -b/2, z = -c/2;
	const center = `I(${x}; ${y}; ${z})`;
	if (error === 'wrong_condition') {
		const sum = x*x + y*y + z*z;
		const last = Math.ceil(sum) - 1;
		return {
			title: 'Kiểm tra điều kiện bán kính',
			prompt: `Tìm số nguyên m lớn nhất để ${equation} + m = 0 là phương trình mặt cầu có bán kính dương.`,
			fields: [['Giá trị m', last]],
			hint: 'Hoàn thành bình phương theo từng biến. Đặt điều kiện R² > 0 trước khi chọn số nguyên m.',
			worked: `Hoàn thành bình phương được tâm ${center} và R² = ${sum} − m. Vì m < ${sum}, số nguyên lớn nhất thỏa mãn là ${last}.`,
		};
	}
	const calculate = error === 'calculation_error';
	return {
		title: calculate ? 'Tính từng tọa độ tâm' : 'Tìm tâm từ phương trình mặt cầu',
		prompt: `Cho mặt cầu ${equation} − 7 = 0. ${calculate
			? 'Lấy từng hệ số bậc nhất chia cho −2 để tính tọa độ tâm I.'
			: 'Tìm tọa độ tâm I.'}`,
		fields: [['Hoành độ', x], ['Tung độ', y], ['Cao độ', z]],
		hint: calculate
			? 'Chia cả ba hệ số cho 2 rồi đổi dấu từng kết quả. Nếu thiếu một hạng tử, hãy dùng hệ số 0.'
			: 'Khai triển (x − u)² được hệ số của x là −2u. Làm tương tự với y và z.',
		worked: `Ba hệ số bậc nhất là (${a}; ${b}; ${c}). Chia từng số cho −2 được tâm ${center}.`,
	};
}

// Keep zero components out of symmetric denominators. Separately check
// a vector parallel to the z-axis, where the two zero components matter.
function line(i: number, kind: 'vector' | 'distance' | 'parametric' | 'symmetric', calculate: boolean): Step {
	if (kind === 'vector' && i === 2) {
		return {
			title: calculate ? 'Trừ hai tọa độ âm' : 'Xác định hướng dọc theo trục Oz',
			prompt: calculate
				? 'Trong Oxyz, cho A(2; −3; 4) và B(2; −3; −1). Tính vectơ AB bằng cách lấy từng tọa độ của B trừ tọa độ tương ứng của A.'
				: 'Trong Oxyz, cho A(2; −3; 4) và B(2; −3; −1). Tìm đúng vectơ AB, chưa rút gọn.',
			fields: [['Theo x', 0], ['Theo y', 0], ['Theo z', -5]],
			hint: calculate
				? 'Hai tọa độ bằng nhau có hiệu bằng 0. Khi trừ theo trục z, nhớ giữ dấu âm của tọa độ điểm B.'
				: 'Tọa độ nào không thay đổi khi đi từ A đến B? Lấy tọa độ điểm cuối trừ điểm đầu trên từng trục.',
			worked: 'AB = (2 − 2; −3 − (−3); −1 − 4) = (0; 0; −5). Vectơ này song song và ngược chiều dương của Oz.',
		};
	}
	const [x, y, z, u, v, w, t] = [
		[-1, 2, 3, 2, -3, 6, -2],
		[4, -3, -2, -3, -4, -12, 3],
		[2, 3, -4, -3, 6, 6, -1],
	][i];
	const points = `Trong Oxyz, cho A(${x}; ${y}; ${z}) và B(${x+u}; ${y+v}; ${z+w}).`;
	const vector = `(${u}; ${v}; ${w})`;
	const difference = `Lấy tọa độ B trừ tọa độ A theo từng trục được vectơ AB = ${vector}.`;
	if (kind === 'distance') {
		const squares = `${u*u} + ${v*v} + ${w*w}`;
		const sum = u*u + v*v + w*w;
		return {
			title: calculate ? 'Tính độ dài sau khi thay số' : 'Tìm độ dài vectơ AB',
			prompt: calculate
				? `${points} Biết AB = √((${u})² + (${v})² + (${w})²). Tính AB.`
				: `${points} Tính khoảng cách AB.`,
			fields: [['Độ dài AB', Math.sqrt(sum)]],
			hint: calculate
				? 'Bình phương cả dấu âm trong ngoặc. Cộng ba bình phương trước khi lấy căn.'
				: 'Lấy hiệu tọa độ trên từng trục rồi lấy căn bậc hai của tổng ba bình phương.',
			worked: `${difference} Vậy AB = √(${squares}) = √${sum} = ${Math.sqrt(sum)}.`,
		};
	}
	if (kind === 'vector') {
		return {
			title: calculate ? 'Trừ tọa độ có dấu' : 'Chọn vectơ chỉ phương từ A đến B',
			prompt: `${points} ${calculate
				? 'Tính tọa độ vectơ chỉ phương AB bằng cách lấy tọa độ B trừ tọa độ A.'
				: 'Dùng đúng vectơ AB làm vectơ chỉ phương của đường thẳng AB. Tìm tọa độ vectơ đó.'}`,
			fields: [['Theo x', u], ['Theo y', v], ['Theo z', w]],
			hint: calculate ? 'Viết số trừ trong ngoặc. Trừ một số âm tương đương cộng số đối của nó.' : 'Vectơ đi từ A đến B nên lấy điểm cuối trừ điểm đầu, giữ nguyên độ dài.',
			worked: `Từng hiệu là ${x+u} − (${x}), ${y+v} − (${y}) và ${z+w} − (${z}). Vậy vectơ AB = ${vector}.`,
		};
	}
	const symmetric = kind === 'symmetric';
	if (calculate) {
		const equation = symmetric
			? `(x − (${x}))/(${u}) = (y − (${y}))/(${v}) = (z − (${z}))/(${w}) = t`
			: `M(t) = (${x}; ${y}; ${z}) + t${vector}`;
		const a = x+t*u, b = y+t*v, c = z+t*w;
		return {
			title: symmetric ? 'Tính tọa độ từ dạng chính tắc' : 'Thay tham số vào đường thẳng',
			prompt: `${points} Đường thẳng AB có dạng ${equation}. Tìm tọa độ điểm M ứng với t = ${t}.`,
			fields: [['Hoành độ', a], ['Tung độ', b], ['Cao độ', c]],
			hint: symmetric
				? 'Nhân t với từng mẫu số rồi cộng tọa độ điểm gốc tương ứng. Chú ý mẫu số âm.'
				: 'Nhân cả ba thành phần của vectơ chỉ phương với t trước khi cộng từng tọa độ.',
			worked: `Với t = ${t}, độ dời là (${t*u}; ${t*v}; ${t*w}). Cộng với (${x}; ${y}; ${z}) được M(${a}; ${b}; ${c}).`,
		};
	}
	const equation = symmetric
		? `(x − (${x}))/a = (y − (${y}))/b = (z − (${z}))/c`
		: `x = ${x} + at, y = ${y} + bt, z = ${z} + ct`;
	return {
		title: symmetric ? 'Chọn mẫu số trong phương trình chính tắc' : 'Tìm hệ số của tham số',
		prompt: `${points} Viết đường thẳng AB dưới dạng ${equation}. Dùng đúng vectơ AB làm vectơ chỉ phương. Tìm a, b, c.`,
		fields: [['Hệ số a', u], ['Hệ số b', v], ['Hệ số c', w]],
		hint: symmetric
			? 'Mỗi mẫu số là một thành phần của vectơ AB, theo đúng thứ tự x, y, z. Giữ nguyên dấu.'
			: 'Khi t tăng từ 0 lên 1, điểm đang xét đi từ A đến B. Mỗi hệ số là một độ thay đổi tọa độ.',
		worked: `${difference} Vì ${symmetric ? 'ba mẫu số' : 'ba hệ số của t'} là các thành phần của vectơ này nên (a; b; c) = ${vector}.`,
	};
}

function intersection(i: number, calculate: boolean): Step {
	const [x, y, z, a, b, c] = [[3, 2, 4, 2, 3, 2], [-1, 5, -3, 4, 2, 2], [2, -5, 3, 3, 2, 4]][i];
	const t = -z/c;
	const line = `Cho đường thẳng d có x = ${x} + ${a}t, y = ${y} + ${b}t, z = ${z} + ${c}t.`;
	const worked = `Trên (Oxy), z = 0 nên ${z} + ${c}t = 0, suy ra t = ${t}. Thay vào x, y được giao điểm (${x+a*t}; ${y+b*t}; 0).`;
	return calculate ? {
		title: 'Thay tham số tại giao điểm',
		prompt: `${line} Biết d cắt (Oxy) tại t = ${t}. Tính hoành độ và tung độ giao điểm.`,
		fields: [['Hoành độ', x+a*t], ['Tung độ', y+b*t]],
		hint: 'Thay cùng một giá trị t vào x và y. Nhân hệ số với t trước khi cộng.',
		worked,
	} : {
		title: 'Đặt điều kiện thuộc mặt phẳng tọa độ',
		prompt: `${line} Tìm t để điểm trên d thuộc mặt phẳng (Oxy).`,
		fields: [['Tham số t', t]],
		hint: 'Tọa độ theo trục vuông góc với (Oxy) phải bằng 0. Tham số của đường thẳng có thể âm.',
		worked,
	};
}

export function spaceStep(topic: string, error: string, i: number): Step | null {
	const calculate = error === 'calculation_error';
	const numeric = calculate || error === 'wrong_formula';
	switch (topic) {
		case 'PHUONG_TRINH_MAT_CAU':
			if (i === 2 && numeric) {
				return {
					title: calculate ? 'Tính bán kính và bình phương bán kính' : 'Tìm bán kính từ điều kiện tiếp xúc',
					prompt: (calculate
						? 'Mặt cầu tâm I(1; −2; 3) có bán kính R = |2 + 2 + 6 − 1| / √(4 + 1 + 4). '
						: 'Mặt cầu tâm I(1; −2; 3) tiếp xúc với mặt phẳng 2x − y + 2z − 1 = 0. ') +
						'Phương trình là (x − 1)² + (y + 2)² + (z − 3)² = k. Tính bán kính R và k.',
					fields: [['Bán kính R', 3], ['Hằng số k', 9]],
					hint: calculate
						? 'Tính trong dấu giá trị tuyệt đối, lấy căn ở mẫu rồi chia. Bình phương bán kính để tìm k.'
						: 'R là khoảng cách từ tâm đến mặt phẳng tiếp xúc. Vế phải phương trình mặt cầu là bán kính hay bình phương bán kính?',
					worked: 'R = |2 + 2 + 6 − 1| / √(4 + 1 + 4) = 9/3 = 3. Vậy k = R² = 9.',
				};
			}
			return numeric || error === 'wrong_condition' ? sphere(i, error) : null;
		case 'TAM_MAT_CAU':
			return numeric ? sphere(i, error) : null;
		case 'KHOANG_CACH_TRONG_KHONG_GIAN':
		case 'CONG_THUC_DO_DAI_VECTO_KHONG_GIAN':
			return numeric ? line(i, 'distance', calculate) : null;
		case 'VECTO_CHI_PHUONG':
		case 'THIET_LAP_TOA_DO_VECTO_THEO_TOA_DO_HAI_DAU_MUT':
		case 'TOA_DO_VECTO_TRONG_KG':
			return numeric ? line(i, 'vector', calculate) : null;
		case 'PHUONG_TRINH_THAM_SO_DUONG_THANG_FORMULA':
		case 'PHUONG_TRINH_THAM_SO_DUONG_THANG':
		case 'PHUONG_TRINH_THAM_SO_HAI_DIEM':
			return numeric ? line(i, 'parametric', calculate) : null;
		case 'PHUONG_TRINH_CHINH_TAC_DUONG_THANG_FORMULA':
		case 'PHUONG_TRINH_CHINH_TAC_DUONG_THANG':
		case 'PHUONG_TRINH_CHINH_TAC_HAI_DIEM':
			return numeric ? line(i, 'symmetric', calculate) : null;
		case 'MAT_PHANG_TOA_DO_3D':
			return error === 'wrong_condition' ? intersection(i, false) : null;
		case 'XAC_DINH_GIAO_DIEM_CUA_DUONG_THANG_VA_MAT_PHANG':
			return calculate || error === 'wrong_condition' ? intersection(i, calculate) : null;
	}
	return null;
}
