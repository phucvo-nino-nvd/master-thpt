// Local QA only, against fake sign-in and fake providers. A silent Web Audio stream replaces the microphone.
// EXAM_BROWSER is a module whose open({ base }) returns { browser, context, page } from Playwright.
// EXAM_URL is the web app. Its test backend accepts `Bearer qa:<user>` and must never be a live server.
import assert from 'node:assert/strict';

const { open } = await import(process.env.EXAM_BROWSER);
const base = process.env.EXAM_URL ?? 'http://localhost:3140';
const run = Date.now();
const [teacher, first, second] = ['gv', 'hs1', 'hs2'].map(role => role + run + ':pro');
const { browser, page, context } = await open({ base });
page.setDefaultTimeout(8000);
const button = name => page.getByRole('button', { name, exact: true });
const storageContains = text => page.evaluate(value =>
	[localStorage, sessionStorage].some(store => Object.values(store).some(item => item.includes(value))), text);

async function api(user, path, data, method = 'POST') {
	const response = await context.request.fetch('/api/' + path, {
		method, headers: { Authorization: 'Bearer qa:' + user }, data,
	});
	assert.equal(response.status(), 200, path);
	return response.json();
}

async function setup() {
	await api(teacher, 'me', { role: 'teacher' }, 'PATCH');
	const room = await api(teacher, 'classes', { name: '12T', grade: 12, teacher_name: 'GV' });
	for (const user of [first, second]) {
		await api(user, 'classes/join', { code: room.invite_code, student_name: 'HS' });
	}
	const paper = await api(teacher, 'classes/' + room.id + '/assignments', {
		title: 'Phiếu thử', duration: 15, tags: [['DAO_HAM'], ['DAO_HAM']],
		questions: [2, 3].map(n => ({ type: 'short', text: 'Tính đạo hàm của ' + n + 'x.', answer: String(n) })),
	});
	const { questions } = await api(first, 'documents/' + paper.id, undefined, 'GET');
	const answers = questions.map(q => ({ question_id: q.id, student_answer: '8' }));
	const histories = [];
	for (const user of [first, second]) {
		const { result } = await api(user, 'exams/submit', { exam_id: paper.id, answers });
		assert.equal(result.correct_count, 0);
		histories.push('/history/' + result.history_id);
	}
	return { histories, draft: '/exams/' + encodeURIComponent(paper.id) };
}

try {
	const { histories, draft } = await setup();
	await context.addInitScript(user => {
		if (!sessionStorage.getItem('qa-started')) {
			localStorage.setItem('qa-user', user);
			sessionStorage.setItem('qa-started', 'yes');
		}
		window.tracks = [];
		navigator.mediaDevices.getUserMedia = async () => {
			if (!window.allowMic) throw new DOMException('Denied', 'NotAllowedError');
			const audio = new AudioContext();
			const destination = audio.createMediaStreamDestination();
			const silence = audio.createConstantSource();
			silence.offset.value = 0;
			silence.connect(destination);
			silence.start();
			const track = destination.stream.getAudioTracks()[0];
			window.tracks.push(track);
			window.source = audio;
			return destination.stream;
		};
	}, first);
	let stt = 0, diagnoses = 0;
	await context.route('**/*', route => {
		const url = new URL(route.request().url());
		if (url.origin !== base) return route.abort();
		if (url.pathname === '/api/voice/stt') {
			stt++;
			return route.fulfill({ json: { transcript: 'Bản chép thử' } });
		}
		if (url.pathname === '/api/learner/diagnose') {
			diagnoses++;
			return route.abort();
		}
		return route.continue();
	});
	await page.goto(histories[0], { waitUntil: 'networkidle' });
	const record = button('Chia sẻ cách làm');
	const start = async () => {
		await record.click();
		await button('Dừng ghi âm').waitFor();
		await page.waitForFunction(() => window.tracks.at(-1).readyState === 'live' && window.source.currentTime > 0.4);
	};
	const stopped = () => page.waitForFunction(() => window.tracks.length && window.tracks.every(t => t.readyState === 'ended'));
	await record.click();
	await page.getByText('Em cho phép dùng micro để ghi âm nhé.').waitFor();
	await button('Nhập bằng chữ').click();
	await page.getByLabel('Cách làm của em').fill('Cách làm thử');
	await button('Hủy').click();
	assert.equal(await storageContains('Cách làm thử'), false);
	assert.deepEqual([stt, diagnoses], [0, 0]);
	console.log('PASS deny microphone and cancel typed explanation');

	await page.evaluate(() => { window.allowMic = true; });
	await start();
	await button('Hủy bản ghi').click();
	await stopped();
	await record.waitFor();
	assert.deepEqual([stt, diagnoses], [0, 0]);
	console.log('PASS cancel recording');

	await start();
	await button('Dừng ghi âm').click();
	await stopped();
	const transcript = page.getByLabel('Bản chép lời giải thích');
	await transcript.waitFor();
	assert.equal(await transcript.inputValue(), 'Bản chép thử');
	assert.equal(await storageContains('Bản chép thử'), false);
	await button('Hủy').click();
	await record.waitFor();
	assert.equal(await transcript.count(), 0);
	assert.deepEqual([stt, diagnoses], [1, 0]);
	console.log('PASS cancel transcript after one intercepted upload');

	await start();
	await button('02').click();
	await stopped();
	await button('01').click();
	await button('Xem bản chép').waitFor();
	await button('Hủy bản ghi').click();
	assert.deepEqual([stt, diagnoses], [1, 0]);
	console.log('PASS switch question, pending audio can be discarded');

	await start();
	await page.getByRole('link', { name: 'VỀ LỊCH SỬ', exact: true }).click();
	await page.waitForURL(base + '/history');
	await stopped();
	await page.goto(histories[0]);
	await record.waitFor();
	assert.equal(await button('Xem bản chép').count(), 0);
	assert.deepEqual([stt, diagnoses], [1, 0]);
	console.log('PASS leave review while recording');

	const prompt = 'Giải thích bước thử 938?';
	await button('Hỏi trợ lý').click();
	const chat = page.getByLabel('Hỏi thêm về câu hỏi này');
	await chat.fill(prompt);
	await button('GỬI').click();
	await button('Hữu ích').waitFor();
	await chat.fill('Nháp chat 938');
	await button('Đóng trợ lý').click();
	await button('Hỏi trợ lý').click();
	assert.equal(await chat.inputValue(), 'Nháp chat 938');
	assert.equal(await storageContains(prompt), false);
	assert.equal(await storageContains('Nháp chat 938'), false);
	await button('Đóng trợ lý').click();

	await page.goto(draft);
	const answer = page.getByPlaceholder('Điền đáp số của em…');
	await answer.fill('93871');
	await page.waitForFunction(() => Object.values(sessionStorage).some(item => item.includes('93871')));
	await page.goto('/history');
	await page.locator('details summary').first().click();
	await button('Đăng xuất').click();
	await page.waitForURL(base + '/onboarding');
	console.log('OBS answer still in session storage after sign-out:', await storageContains('93871'));
	// Simulate an unfinished guest session before a different person signs in.
	await page.evaluate(() => {
		localStorage.setItem('onboarding-answers', JSON.stringify({ role: 'student', goal: '8', time: '20', start: 'mock' }));
		localStorage.setItem('onboarding-attempt', JSON.stringify({
			mode: 'placement', exam_id: 'guest', attempt_id: crypto.randomUUID(),
			answers: [{ question_id: 'guest-question', student_answer: 'guest-marker' }],
		}));
	});
	await page.evaluate(user => localStorage.setItem('qa-user', user), second);
	await page.goto(draft);
	await answer.waitFor();
	assert.equal(await answer.inputValue(), '');
	await page.goto(histories[1]);
	await button('Hỏi trợ lý').click();
	assert.equal(await chat.inputValue(), '');
	assert.equal(await page.getByText(prompt, { exact: true }).count(), 0);
	assert.equal((await context.request.get('/api' + histories[0], {
		headers: { Authorization: 'Bearer qa:' + second },
	})).status(), 404);
	assert.deepEqual([stt, diagnoses], [1, 0]);
	console.log('PASS second account has a blank draft, blank chat and no access to first history');

	let imported = false;
	await page.route('**/api/exams/submit', route => {
		const request = route.request();
		imported = request.headers().authorization === 'Bearer qa:' + second
			&& request.postDataJSON().answers[0].student_answer === 'guest-marker';
		return route.abort();
	});
	await page.goto('/onboarding?step=done', { waitUntil: 'networkidle' });
	console.log('OBS guest submission attempted under second account:', imported);
} finally {
	await browser.close();
}
