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
		await (await response).finished();
		assert.equal(await alert.count(), 0);
		assert.equal(await option('A').getAttribute('aria-pressed'), 'true');
		await button('02').click();
		if (url === check) await button('Xem lời giải').waitFor();
		else await page.locator('article [class*="solution"] .exam-math-text').waitFor();
		assert.equal(await alert.count(), 0);
	}
});
