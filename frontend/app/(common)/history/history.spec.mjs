import assert from 'node:assert/strict';

// Playwright page on a fresh two-question review, in the Asia/Ho_Chi_Minh timezone.
const range = page => page.getByRole('button', { name: /ngày gần nhất/ });
const filter = (page, name) => page.getByRole('main').getByRole('button', { name });
const reviews = page => page.getByRole('link', { name: /^Xem lại/ });

export async function historyFilters(page) {
	await page.route('**/api/history', async route => {
		const [attempt] = await (await route.fetch()).json();
		const row = (exam_id, mode, hours) => ({
			...attempt, exam_id, mode,
			created_at: new Date(Date.now() - hours * 3600000).toISOString().slice(0, 19).replace('T', ' '),
		});
		await route.fulfill({ json: [
			{ ...attempt, mode: 'exam' },
			row('practice', 'practice', 24),
			row('recent', 'exam', 165),
			row('old', 'exam', 169),
		] });
	});
	await page.goto('/history');
	await range(page).click();
	await filter(page, /^Đề thi/).click();
	for (const action of ['return', 'back', 'reload']) {
		if (action === 'reload') await page.reload();
		else {
			await reviews(page).first().click();
			await page.getByRole('button', { name: 'Hỏi trợ lý' }).waitFor();
			if (action === 'back') await page.goBack();
			else {
				await page.getByRole('button', { name: /Câu tiếp/ }).click();
				await page.getByRole('button', { name: /Về lịch sử/i }).first().click();
			}
		}
		assert.match(await range(page).innerText(), /^7 ngày/);
		assert.equal(await reviews(page).count(), 2);
		assert.match(await reviews(page).last().getAttribute('aria-label'), /recent/);
	}
}
