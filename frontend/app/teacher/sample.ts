export const topics = ['Xác suất có điều kiện', 'Công thức Bayes', 'Tính đơn điệu', 'Cực trị của hàm số', 'Giá trị lớn nhất, nhỏ nhất', 'Tiệm cận'];
export const dates = ['23/11', '30/11', '07/12', '14/12', '21/12', '28/12'];
export const categories = ['Nhầm khái niệm', 'Tính nhầm', 'Đọc nhầm đề'];
export const suggestions = [
	'Xác định nhóm đã thỏa điều kiện trước khi chọn mẫu số.',
	'Phân biệt xác suất ban đầu với xác suất sau khi có dữ kiện mới.',
	'Xét dấu đạo hàm trên từng khoảng xác định.',
	'Kiểm tra dấu đạo hàm ở hai phía mỗi nghiệm.',
	'So sánh cả giá trị tại các điểm biên của đoạn.',
	'Xét riêng giới hạn ở từng phía của điểm gián đoạn.',
];

const students: [name: string, skills: number[], marks: (number | null)[], history: number[]][] = [
	['Nguyễn Minh Quân', [23, 52, 63, 37, 74, 65], [3.7, 4.9, 5.8, 4.6, 5.8, 5.5], [33, 40, 42, 41, 45, 52]],
	['Trần Ngọc Anh', [34, 33, 49, 71, 70, 66], [4.2, 5.5, 5, 5.4, 5.2, 6.5], [35, 43, 46, 46, 51, 54]],
	['Phạm Gia Huy', [53, 57, 78, 62, 66, 67], [5.5, 5.4, 6.5, 5.5, 6.9, 6.8], [45, 54, 49, 59, 56, 64]],
	['Lê Khánh Linh', [29, 38, 64, 53, 62, 68], [4.6, 4.6, 5.8, 4.9, 4.9, 6.4], [33, 43, 39, 41, 48, 52]],
	['Vũ Minh Đức', [48, 62, 50, 44, 58, 69], [5.2, 5.3, 5.1, 4.3, 5.9, 6], [36, 47, 44, 47, 46, 55]],
	['Ngô Thanh Vy', [24, 43, 79, 35, 54, 70], [3.6, 5.3, 5.2, 4.5, 4.7, 4.9], [32, 44, 42, 46, 46, 51]],
	['Đặng Hải Nam', [43, 24, 65, 69, 50, 71], [4.2, 4.5, 6, 5.4, 5.7, 6], [35, 39, 38, 43, 44, 54]],
	['Lý Bảo Trân', [23, 48, 51, 60, 46, 72], [4.1, 4.5, 4.6, 4.1, 4.5, 4.9], [31, 36, 36, 42, 44, 50]],
	['Bùi Nhật Minh', [60, 51, 98, 73, 64, 95], [6.8, 7.3, 7.5, 7.1, 7.6, 8.1], [55, 61, 62, 69, 72, 74]],
	['Hoàng Mai Chi', [79, 75, 88, 64, 60, 96], [7.4, 8, 8.3, 6.5, 7.1, 7.7], [58, 65, 67, 66, 70, 77]],
	['Hồ Quốc Bảo', [55, 56, 74, 55, 98, 97], [5.8, 6.5, 6.9, 6.7, 7.4, 8.1], [54, 62, 65, 65, 70, 73]],
	['Đỗ Phương Thảo', [74, 80, 98, 89, 95, 98], [7.7, 8.5, 9, 8.9, 8.2, 9], [70, 79, 74, 84, 81, 89]],
	['Phan Quỳnh Anh', [50, 61, 89, 80, 91, 98], [6.9, 7.8, 8.4, 6.9, 7.8, 8.7], [59, 69, 65, 67, 74, 78]],
	['Cao Anh Tuấn', [69, 85, 75, 71, 87, 98], [7.5, 8.5, 7.7, 7.8, 8.8, 8.3], [62, 73, 70, 73, 72, 81]],
	['Lưu Ngọc Hà', [45, 66, 98, 62, 83, 98], [7.2, 6.8, 7.6, 6.3, 7.4, 8.5], [56, 68, 66, 70, 70, 75]],
	['Nguyễn Tiến Đạt', [64, 47, 90, 53, 79, 98], [5.7, 6.9, 7.8, 6.6, 7.8, 7.5], [53, 57, 56, 61, 62, 72]],
	['Tạ Đức Anh', [40, 71, 76, 87, 75, 98], [6.3, 7.6, 7.1, 7.5, 7.3, 8.6], [56, 61, 61, 67, 69, 75]],
	['Huỳnh Tú Uyên', [59, 52, 98, 78, 71, 61], [6.1, 6, 7.1, 6.1, 7.5, 7.4], [51, 57, 58, 65, 68, 70]],
	['Trương Thanh Sơn', [78, 76, 91, 69, 67, 62], [6.8, 6.8, 8, 7.1, 7.1, 8.6], [55, 62, 64, 63, 67, 74]],
	['Võ Minh Khang', [54, 57, 77, 60, 63, 63], [5.9, 6, 5.8, 5, 6.6, 6.7], [43, 51, 54, 54, 59, 62]],
	['Lê Gia Hân', [73, 81, 98, 94, 59, 64], [6.3, 8, 7.9, 7.2, 7.4, 7.6], [59, 68, 63, 73, 70, 78]],
	['Nguyễn Hải Yến', [49, 62, 92, 85, 98, 65], [6.3, 6.6, 8.1, 7.5, 7.8, 8.1], [56, 66, 62, 64, 71, 75]],
	['Đào Tuấn Kiệt', [68, 43, 78, 76, 94, 66], [6.2, 6.6, 6.7, 6.2, 6.6, 7], [52, 63, 60, 63, 62, 71]],
	['Trần Anh Khoa', [44, 67, 98, 67, 90, 67], [6.6, 7.1, 7.3, 6.9, 7.4, 7.9], [53, 65, 63, 67, 67, 72]],
	['Dương Bảo Ngọc', [63, 48, 93, 58, 86, 68], [6.6, 7.2, 7.5, 5.7, 6.3, 6.9], [50, 54, 53, 58, 59, 69]],
	['Nguyễn Khánh An', [39, 72, 79, 92, 82, 69], [5.7, 6.4, 6.8, 6.6, 7.3, 8], [53, 58, 58, 64, 66, 72]],
	['Trần Thảo Nhi', [58, 53, 98, 83, 78, 70], [6.1, 6.9, 7.4, 7.3, 6.6, 7.4], [54, 60, 61, 68, 71, 73]],
	['Phan Quang Huy', [77, 77, 94, 74, 74, 71], [null, 7.8, 8.4, 6.9, 7.8, 8.7], [59, 66, 68, 67, 71, 78]],
	['Đỗ Tuấn Anh', [53, 58, 80, 65, 70, 72], [6, null, 6.2, 6.3, 7.3, 6.8], [47, 55, 58, 58, 63, 66]],
	['Hoàng Đức Long', [72, 82, 66, 56, 66, 73], [null, 6.2, 7, 5.7, 6.8, 7.9], [50, 59, 54, 64, 61, 69]],
	['Phạm Minh Thư', [48, 63, 95, 90, 62, 74], [5.7, 6.9, null, 6.6, 7.8, 7.5], [53, 63, 59, 61, 68, 72]],
	['Lê Quỳnh Như', [74, 51, 88, 88, 65, 82], [6.3, null, 7.1, 7.5, 7.3, 8.6], [56, 67, 64, 67, 66, 75]],
	['Hà Minh Châu', [50, 75, 74, 79, 98, 83], [6.8, 6.7, 7.8, null, 8.2, 8.1], [58, 70, 68, 72, 72, 77]],
	['Nguyễn Hà My', [69, 56, 98, 70, 98, 84], [null, 7.3, 8.5, 7.6, 7.6, 9.1], [60, 64, 63, 68, 69, 79]],
	['Tô Minh Nhật', [45, 80, 89, 61, 96, 85], [7.3, 7.4, 7.2, 6.4, null, 8.1], [57, 62, 62, 68, 70, 76]],
	['Nguyễn Thanh Tâm', [64, 61, 75, 95, 92, 86], [6.4, 8.1, null, 7.3, 7.5, 7.7], [60, 66, 67, 74, 77, 79]],
	['Đặng Thanh Phong', [83, 85, 98, 86, 88, 87], [7.6, 7.9, 9.4, 8.8, 9.1, 9.4], [69, 76, 78, 77, 81, 88]],
	['Trần Hữu Phước', [59, 66, 90, 77, 84, 88], [6.8, 7.2, 7.3, 6.8, 7.2, null], [58, 66, 69, 69, 74, 77]],
	['Bùi Hoài An', [78, 90, 76, 68, 80, 89], [7.4, 7.9, 8.1, 7.7, 8.2, null], [61, 70, 65, 75, 72, 80]],
	['Phạm Văn Khôi', [54, 71, 98, 59, 76, 90], [7.2, 7.8, 8.1, 6.3, 6.9, null], [56, 66, 62, 64, 71, 75]],
];

export const cases = [
	{
		num: '08', topic: 0, key: 'Đúng',
		head: 'Chọn ngẫu nhiên một học sinh trong lớp 40 em. Có 24 bạn nữ, trong đó 18 bạn tham gia CLB Toán. Biết bạn được chọn là nữ, xác suất bạn ấy tham gia CLB Toán lớn hơn 70%.',
		groups: [
			{
				ids: [0, 3, 4, 7, 8, 10, 14, 19], quote: 'Em lấy 18 chia cho 40, ra 45% nên em chọn Sai.',
				tip: 'Khoanh nhóm thỏa điều kiện', guide: 'Hỏi lại “Nếu đã biết là bạn nữ thì còn bao nhiêu bạn có thể được chọn?”',
			},
			{
				ids: [2, 6, 11, 16, 22], quote: 'Em lấy 18 chia cho 24, em tính ra 0,65 nên em chọn Sai.',
				tip: 'Kiểm tra phép chia', guide: 'Rút gọn 18/24 thành 3/4 rồi đổi sang phần trăm để đối chiếu.',
			},
			{
				ids: [1, 9, 20], quote: 'Em tính được 75%, nhưng em đọc thành nhỏ hơn 70% nên chọn Sai.',
				tip: 'Đọc lại từ so sánh', guide: 'Cho các em gạch chân “lớn hơn” và viết lại điều kiện bằng ký hiệu >.',
			},
		],
	},
	{
		num: '12', topic: 3, key: 'Sai',
		head: 'Hàm số f xác định trên ℝ có đạo hàm f′(x) = x²(x − 2). Một bạn kết luận hàm số có hai điểm cực trị. Kết luận của bạn ấy đúng hay sai?',
		groups: [
			{
				ids: [3, 4, 6, 8, 18, 23], quote: 'Em giải ra hai nghiệm 0 và 2 nên em nghĩ có hai cực trị.',
				tip: 'Phân biệt nghiệm và cực trị', guide: 'Đánh dấu nghiệm bội chẵn trên bảng xét dấu, rồi so sánh dấu ở hai phía.',
			},
			{
				ids: [0, 7, 10, 16], quote: 'Em thử x bằng âm một, em tính đạo hàm ra 3 nên thấy nó đổi dấu ở 0.',
				tip: 'Kiểm tra dấu tích', guide: 'Thay x = −1 vào từng thừa số. Tích của 1 và −3 có giá trị bằng −3.',
			},
			{
				ids: [9, 11], quote: 'Em tưởng đề hỏi đạo hàm có mấy nghiệm, em thấy hai nghiệm nên chọn Đúng.',
				tip: 'Xác định yêu cầu của đề', guide: 'Đọc lại câu hỏi và phân biệt “nghiệm của đạo hàm” với “điểm cực trị”.',
			},
		],
	},
];

export type Question = {
	text: string;
	type: 'choice' | 'binary' | 'short';
	answer: string;
	options?: string[];
	topic?: number;
};

export const papers: { title: string; questions: Question[] }[] = [
	{
		title: 'Đề ôn tập học kỳ II · Mã 101',
		questions: [
			{ topic: 0, type: 'choice', text: 'Lớp có 30 học sinh, trong đó có 18 bạn nữ và 6 bạn nữ đeo kính. Chọn ngẫu nhiên một bạn. Biết bạn được chọn là nữ, xác suất bạn ấy đeo kính bằng bao nhiêu?', answer: 'B', options: ['1/5', '1/3', '1/2', '2/3'] },
			{ topic: 1, type: 'binary', text: 'Hai máy A và B sản xuất lần lượt 60% và 40% số sản phẩm, với tỉ lệ lỗi tương ứng là 2% và 3%. Nếu một sản phẩm chọn ngẫu nhiên bị lỗi thì xác suất nó do máy A sản xuất là 0,6.', answer: 'Sai' },
			{ topic: 2, type: 'choice', text: 'Hàm số y = x³ − 3x nghịch biến trên khoảng nào sau đây?', answer: 'C', options: ['(−∞; −1)', '(1; +∞)', '(−1; 1)', '(0; 2)'] },
			{ topic: 3, type: 'short', text: 'Đồ thị hàm số y = x⁴ − 4x² có bao nhiêu điểm cực trị?', answer: '3' },
			{ topic: 4, type: 'binary', text: 'Giá trị nhỏ nhất của f(x) = x² − 6x + 5 trên đoạn [0; 2] bằng −3.', answer: 'Đúng' },
			{ topic: 5, type: 'choice', text: 'Đường thẳng nào là tiệm cận ngang của đồ thị hàm số y = (2x + 1)/(x − 3)?', answer: 'A', options: ['y = 2', 'x = 3', 'y = 3', 'y = −1/3'] },
		],
	},
	{
		title: 'Đề thi thử THPT · Mã 102',
		questions: [
			{ topic: 0, type: 'short', text: 'Hộp có 5 viên bi đỏ và 4 viên bi xanh. Rút ngẫu nhiên lần lượt hai viên, không hoàn lại. Biết viên đầu màu đỏ, xác suất viên thứ hai cũng màu đỏ bằng bao nhiêu?', answer: '0,5' },
			{ topic: 1, type: 'choice', text: 'Ở một quán, 60% khách gọi cà phê, số còn lại gọi trà. Có 30% khách gọi cà phê và 20% khách gọi trà mua thêm bánh. Chọn ngẫu nhiên một khách đã mua bánh. Xác suất người đó gọi cà phê bằng bao nhiêu?', answer: 'D', options: ['3/5', '2/5', '4/13', '9/13'] },
			{ topic: 2, type: 'binary', text: 'Hàm số y = (x − 1)/(x + 2) đồng biến trên khoảng (−∞; −2).', answer: 'Đúng' },
			{ topic: 3, type: 'choice', text: 'Cho hàm số f có đạo hàm f′(x) = (x + 1)²(x − 2)(x − 4) trên ℝ. Hàm số đạt cực đại tại điểm nào?', answer: 'A', options: ['x = 2', 'x = −1', 'x = 4', 'x = 0'] },
			{ topic: 4, type: 'short', text: 'Tìm giá trị lớn nhất của f(x) = x³ − 3x² + 2 trên đoạn [−1; 4].', answer: '18' },
			{ topic: 5, type: 'binary', text: 'Đồ thị hàm số y = (x² − 4)/(x − 2) có tiệm cận đứng là đường thẳng x = 2.', answer: 'Sai' },
		],
	},
	{
		title: 'Đề luyện tập tổng hợp · Mã 103',
		questions: [
			{ topic: 0, type: 'binary', text: 'Gieo độc lập hai con xúc xắc cân đối. Biết tổng số chấm bằng 8, xác suất có ít nhất một con xuất hiện mặt 3 chấm là 0,4.', answer: 'Đúng' },
			{ topic: 1, type: 'short', text: 'Hai hộp I và II có tỉ lệ bi đỏ lần lượt là 80% và 20%. Chọn một trong hai hộp với xác suất như nhau rồi lấy ngẫu nhiên một viên bi. Biết viên bi màu đỏ, xác suất đã chọn hộp I bằng bao nhiêu?', answer: '0,8' },
			{ topic: 2, type: 'choice', text: 'Có bao nhiêu giá trị nguyên của m thuộc đoạn [−3; 4] để hàm số y = x³ − 3x² + 3mx đồng biến trên ℝ?', answer: 'B', options: ['3', '4', '5', '8'] },
			{ topic: 3, type: 'short', text: 'Tìm giá trị cực tiểu của hàm số y = x³ − 3x² − 9x + 2.', answer: '-25' },
			{ topic: 4, type: 'binary', text: 'Trên đoạn [1; 5], hàm số f(x) = x + 4/x đạt giá trị nhỏ nhất tại x = 1.', answer: 'Sai' },
			{ topic: 5, type: 'choice', text: 'Đường thẳng nào là tiệm cận xiên của đồ thị hàm số y = (x² + 3x + 1)/(x + 1)?', answer: 'C', options: ['y = x + 3', 'y = x − 2', 'y = x + 2', 'y = 2x + 1'] },
		],
	},
];

export function sameQuestion(a: Question, b: Question): boolean {
	const left = a.options ?? [], right = b.options ?? [];
	return a.type === b.type && a.text.trim() === b.text.trim() && a.answer.trim() === b.answer.trim()
		&& left.length === right.length && left.every((value, i) => value.trim() === right[i].trim());
}

export function validQuestion(q: Question): boolean {
	if (!q.text.trim() || !q.answer.trim()) return false;
	if (q.type === 'choice') return q.options?.length === 4 && q.options.every(option => option.trim()) && /^[A-D]$/.test(q.answer);
	if (q.type === 'binary') return q.answer === 'Đúng' || q.answer === 'Sai';
	return true;
}

const average = (values: number[]) => values.reduce((sum, v) => sum + v, 0) / values.length;
export const roster = students.map(([name, skills, marks, history], id) => {
	const mastery = history[history.length - 1];
	const score = marks[marks.length - 1];
	return {
		id, name, skills, marks, history, mastery, score,
		weak: skills.indexOf(Math.min(...skills)),
		flag: score === null ? 'absent' : mastery < 60 ? 'care' : 'good',
	} as const;
});
export type Student = typeof roster[number];

export const fold = (text: string) => text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd');
export function findStudents(query: string) {
	const name = fold(query.trim());
	return roster.filter(student => fold(student.name).includes(name));
}

export const weekly = dates.map((date, i) => {
	const marks = roster.map((s) => s.marks[i]).filter((n): n is number => n !== null);
	return { date, submitted: marks.length, score: average(marks), mastery: Math.round(average(roster.map((s) => s.history[i]))) };
});
export const avgs = topics.map((_, t) => Math.round(average(roster.map((s) => s.skills[t]))));
export const weakOrder = topics.map((_, t) => t).sort((a, b) => avgs[a] - avgs[b]);
export const needs = roster.filter((s) => s.flag === 'care').sort((a, b) => a.score! - b.score! || a.mastery - b.mastery);
export const topicStudents = (t: number) => roster.filter((s) => s.skills[t] < 65).sort((a, b) => a.skills[t] - b.skills[t]);

export const recipients = [
	{ name: 'Cần hỗ trợ', ids: needs.map((s) => s.id) },
	...weakOrder.map((t) => ({ name: topics[t], ids: topicStudents(t).map((s) => s.id) })),
	...categories.map((name, i) => ({ name, ids: [...new Set(cases.flatMap((q) => q.groups[i].ids))] })),
];
