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

export async function questionDrafts(page) {
	const text = '  Nháp câu 1\nCông sai âm?  ';
	const chat = '**/api/teacher/chat';
	await input(page).fill(text);
	await page.route(chat, async route => {
		await button(page, 'Đóng trợ lý').click();
		await route.abort();
	}, { times: 1 });
	await input(page).press('Enter');
	await input(page).waitFor({ state: 'hidden' });
	await button(page, 'Hỏi trợ lý').click();
	assert.equal(await input(page).inputValue(), text);
	await button(page, 'Lý thuyết').click();
	await button(page, 'Hữu ích').waitFor();
	assert.equal(await input(page).inputValue(), text);
	await page.route(chat, async route => {
		await input(page).fill('Nháp mới');
		await route.abort();
	}, { times: 1 });
	await input(page).press('Enter');
	await page.locator('dialog [role=alert]').waitFor();
	assert.equal(await input(page).inputValue(), 'Nháp mới');
	await ask(page, text);
	assert.equal(await input(page).inputValue(), '');
}

export async function chatLimits(page) {
	const prompt = '🎓'.repeat(15998) + 'e\u0301';
	const chat = '**/api/teacher/chat';
	await ask(page, '  ' + prompt + '  ');
	await button(page, 'Hữu ích').click();
	await page.locator('[aria-label="Hữu ích"][aria-pressed=true]').waitFor();
	const error = page.locator('dialog [role=alert]');
	await input(page).fill(prompt + 'x');
	await input(page).press('Enter');
	assert.match(await error.innerText(), /16\.000/);
	await page.route(chat, route => route.fulfill({
		contentType: 'text/event-stream',
		body: 'data: ' + JSON.stringify({ type: 'content', content: '🎓'.repeat(64001) }) +
			'\n\ndata: {"type":"done","reply_id":"invalid"}\n\n',
	}), { times: 1 });
	await input(page).fill('Tiếp tục');
	await input(page).press('Enter');
	await error.filter({ hasText: '64.000' }).waitFor();
	assert.equal(await input(page).inputValue(), 'Tiếp tục');
	assert.equal(await button(page, 'Chưa hữu ích').count(), 0);
}

export async function interruptedChat(page) {
	const question = 'Giải thích công sai âm?';
	await page.route('**/api/teacher/chat', route => route.fulfill({
		contentType: 'text/event-stream',
		body: 'data: {"type":"content","content":"Đang tính…"}\n\n',
	}), { times: 1 });
	await input(page).fill(question);
	await input(page).press('Enter');
	assert.match(await page.locator('dialog [role=alert]').innerText(), /kiểm tra mạng/);
	assert.equal(await input(page).inputValue(), question);
	assert.equal(await button(page, 'Hữu ích').count(), 0);
	await input(page).press('Enter');
	await button(page, 'Hữu ích').waitFor();
	assert.equal(await input(page).inputValue(), '');
}
