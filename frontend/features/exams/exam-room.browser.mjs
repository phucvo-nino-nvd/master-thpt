// Run with node --test against a local QA server. EXAM_BROWSER exports open({ base, user })
// returning a Playwright page and browser with a fresh test account.
import assert from 'node:assert/strict';
import test from 'node:test';

const { open } = await import(process.env.EXAM_BROWSER);
const paper = '/exams/d2a8e56a-9522-5d62-afa7-89c40c07339a';
const check = '**/api/practice/check-question';
const solution = '**/api/solutions';

async function room(t, mode = 'practice') {
	const { browser, page } = await open({ base: process.env.EXAM_URL, user: crypto.randomUUID() + ':pro' });
	t.after(() => browser.close());
	page.setDefaultTimeout(9000);
	await page.goto(paper + '?mode=' + mode);
	const button = name => page.getByRole('button', { name, exact: true });
	const option = label => page.locator('article button[aria-pressed]').filter({ hasText: new RegExp('^' + label) });
	return { page, button, option, alert: page.locator('main [role="alert"]') };
}

test('check and solution failures stay with their question until a successful retry', async t => {
	const { page, button, option, alert } = await room(t);
	await option('A').click();
	await button('KIỂM TRA').click();
	await button('Xem lời giải').waitFor();
	await button('02').click();
	await option('C').click();

	for (const [url, action] of [[check, 'KIỂM TRA'], [solution, 'Xem lời giải']]) {
		await page.route(url, route => route.abort(), { times: 1 });
		await button(action).click();
		await alert.waitFor();
		await button('01').click();
		assert.equal(await alert.count(), 0);
		assert.equal(await option('A').getAttribute('aria-pressed'), 'true');
		await button('02').click();
		assert.equal(await alert.count(), 1);

		const request = page.waitForRequest(url);
		const { promise, resolve } = Promise.withResolvers();
		await page.route(url, async route => { await promise; await route.continue(); }, { times: 1 });
		await button(action).click();
		await request;
		await button('01').click();
		const response = page.waitForResponse(url);
		resolve();
		assert.ok((await response).ok());
		await page.locator('article button:enabled').filter({ hasText: 'Xem lời giải' }).waitFor();
		assert.equal(await alert.count(), 0);
		assert.equal(await option('A').getAttribute('aria-pressed'), 'true');
		await button('02').click();
		if (url === check) await button('Xem lời giải').waitFor();
		else await page.locator('article [class*="solution"] .exam-math-text').waitFor();
		assert.equal(await alert.count(), 0);
	}
});

test('a lost check response recovers the answer and verdict saved by the server', async t => {
	const { page, button, option } = await room(t);
	await button('02').click();
	await option('C').click();
	const { promise, resolve } = Promise.withResolvers();
	await page.route(check, async route => {
		assert.equal(route.request().postDataJSON().student_answer, 'C');
		await promise;
		assert.equal((await route.fetch()).status(), 200);
		await route.abort();
	}, { times: 1 });
	await button('KIỂM TRA').click();
	assert.ok(await option('A').isDisabled());
	await button('01').click();
	assert.ok(await option('A').isEnabled());
	resolve();
	await button('02').click();
	await button('Xem lời giải').waitFor({ timeout: 8000 });
	assert.equal(await option('C').getAttribute('aria-pressed'), 'true');
	assert.ok(await option('A').isDisabled());
});

test('partial true/false answers show what is missing even when every other question is complete', async t => {
	const { page, button, option } = await room(t, 'exam');
	const cell = page.locator('aside button').filter({ hasText: /^15/ });
	await button('15').click();
	const no = button('Sai');
	await no.first().click();
	assert.match(await cell.textContent(), /còn 3 ý/);
	await button('21').click();
	await page.locator('article input').fill('   ');
	await page.getByText('0 / 22 câu', { exact: true }).waitFor();

	for (let i = 1; i <= 22; i++) {
		if (i === 15) continue;
		await button(String(i).padStart(2, '0')).click();
		if (i <= 12) await option('A').click();
		else if (i <= 16) for (const part of await no.all()) await part.click();
		else await page.locator('article input').fill('0');
	}
	await button('NỘP BÀI & CHẤM NGAY').click();
	assert.match(await page.getByRole('dialog').innerText(), /1 câu chưa hoàn tất.*3 ý/);
	await button('Làm tiếp').click();
	await cell.click();
	await no.nth(1).click();
	await no.nth(2).click();
	assert.match(await cell.textContent(), /còn 1 ý/);
	await no.last().click();
	assert.equal(await cell.textContent(), '15');
	await page.getByText('22 / 22 câu', { exact: true }).waitFor();
});

test('reloading during a hint preserves the draft and offers the same level again', async t => {
	const { page, button, option } = await room(t);
	await option('A').click();
	await button('KIỂM TRA').click();
	await button('Xem lời giải').waitFor();
	await button('02').click();
	await option('B').click();
	await button('Đánh dấu câu').click();
	await button('Gợi ý (0/3)').click();
	await button('Gợi ý (1/3)').waitFor();
	const path = '**/api/hints';
	const request = page.waitForRequest(path);
	await page.route(path, () => {}, { times: 1 });
	await button('Gợi ý (1/3)').click();
	assert.equal((await request).postDataJSON().level, 2);
	await page.reload();
	await button('Bỏ đánh dấu').waitFor();
	assert.equal(await option('B').getAttribute('aria-pressed'), 'true');
	const retry = page.waitForRequest(path);
	await button('Thử lại').click();
	assert.equal((await retry).postDataJSON().level, 2);
	await button('Gợi ý (2/3)').waitFor();
	await button('01').click();
	assert.ok(await option('A').isDisabled());
	await page.getByText('2 / 22 câu', { exact: true }).waitFor();
});

const submit = '**/api/exams/submit';

test('retries preserve the same submission whether the request or receipt was lost', async t => {
	const { page, button, option } = await room(t, 'exam');
	const bodies = [];
	page.on('request', request => {
		if (request.url().endsWith('/api/exams/submit')) bodies.push(request.postDataJSON());
	});
	await option('A').click();
	await page.route(submit, route => route.abort(), { times: 1 });
	await button('NỘP BÀI & CHẤM NGAY').click();
	await button('Nộp bài').click();
	await button('Nộp lại').waitFor();
	const timer = page.locator('aside [class*="timerValue"]');
	const remaining = await timer.innerText();
	await page.reload();
	await button('Nộp lại').waitFor();
	assert.equal(await option('A').getAttribute('aria-pressed'), 'true');
	assert.equal(await timer.innerText(), remaining);
	await page.route(submit, async route => {
		await route.fetch();
		await route.abort();
	}, { times: 1 });
	await button('Nộp lại').click();
	await button('Nộp lại').click();
	await page.waitForURL('**/history');
	assert.ok(bodies[0].attempt_id);
	assert.deepEqual(bodies, Array(3).fill(bodies[0]));
	await page.getByText('Đã chấm bài', { exact: true }).first().waitFor({ state: 'attached' });
	await page.goBack();
	await page.getByText('0 / 22 câu', { exact: true }).waitFor();
});

test('reloading an accepted attempt resumes grading without posting again', async t => {
	const { page, button, option } = await room(t, 'exam');
	let posts = 0;
	await page.route(submit, route => { posts++; return route.continue(); });
	await option('A').click();
	await button('NỘP BÀI & CHẤM NGAY').click();
	await button('Nộp bài').click();
	await page.waitForURL('**/history');
	await page.goBack();
	await button('01').waitFor();
	await page.reload();
	await page.getByText('Bài của em đã được chấm.', { exact: false }).first().waitFor();
	assert.equal(posts, 1);
	assert.equal(await option('A').getAttribute('aria-pressed'), 'true');
	assert.equal(await button('Nộp lại').count(), 0);
});
