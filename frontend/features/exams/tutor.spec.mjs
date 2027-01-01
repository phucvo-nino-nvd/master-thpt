import assert from 'node:assert/strict';

// Playwright page on a fresh Pro review with the tutor open and a scripted reply.
const button = (page, name) => page.getByRole('button', { name, exact: true });
const input = page => page.getByLabel('Hỏi thêm về câu hỏi này');
const details = page => page.getByLabel('Chi tiết góp ý');

async function ask(page, text) {
	const actions = page.getByRole('group', { name: 'Thao tác với câu trả lời' });
	const index = await actions.count();
	await input(page).fill(text);
	await input(page).press('Enter');
	await actions.nth(index).waitFor();
}

export async function feedbackKeyboard(page) {
	await ask(page, 'Vì sao?');
	const trigger = button(page, 'Chưa hữu ích');
	const focused = locator => locator.evaluate(el => el === document.activeElement);
	for (const [label, text] of [['Gửi góp ý', 'Thiếu bước'], ['Cập nhật', 'Thiếu công thức']]) {
		await trigger.press('Enter');
		await details(page).fill(text);
		await details(page).press('Tab');
		assert.ok(await focused(button(page, label)));
		await page.keyboard.press('Enter');
		await details(page).waitFor({ state: 'hidden' });
		assert.ok(await focused(trigger));
	}
	await trigger.press('Enter');
	assert.equal(await details(page).inputValue(), 'Thiếu công thức');
	await details(page).fill('');
	await details(page).press('Tab');
	assert.ok(await focused(button(page, 'Cập nhật')));
	await page.keyboard.press('Tab');
	assert.ok(await focused(button(page, 'Xóa góp ý')));
	page.once('dialog', dialog => dialog.dismiss());
	await page.keyboard.press('Enter');
	assert.ok(await focused(button(page, 'Xóa góp ý')));
	page.once('dialog', dialog => dialog.accept());
	await page.keyboard.press('Enter');
	await details(page).waitFor({ state: 'hidden' });
	assert.ok(await focused(trigger));
	assert.equal(await trigger.getAttribute('aria-pressed'), 'false');
}

export async function feedbackDrafts(page) {
	await ask(page, 'Câu thứ nhất');
	await ask(page, 'Câu thứ hai');
	const triggers = button(page, 'Chưa hữu ích');
	const reason = page.getByRole('button', { name: /Lạc đề/ });
	await triggers.first().click();
	await reason.click();
	await details(page).fill('Nháp');
	await page.route('**/api/teacher/feedback', route => route.abort(), { times: 1 });
	await button(page, 'Gửi góp ý').click();
	await page.getByRole('dialog', { name: 'Chia sẻ góp ý' }).getByRole('alert').waitFor();
	await details(page).fill('  Nháp mới  ');
	await page.keyboard.press('Escape');
	await triggers.last().click();
	assert.equal(await details(page).inputValue(), '');
	await details(page).fill('Lượt khác');
	await button(page, 'Đóng góp ý').click();
	await button(page, 'Đóng trợ lý').click();
	await button(page, 'Hỏi trợ lý').click();
	await triggers.first().click();
	assert.equal(await details(page).inputValue(), '  Nháp mới  ');
	assert.equal(await reason.getAttribute('aria-pressed'), 'true');
	await button(page, 'Gửi góp ý').click();
	await details(page).waitFor({ state: 'hidden' });
	await triggers.last().click();
	assert.equal(await details(page).inputValue(), 'Lượt khác');
}
