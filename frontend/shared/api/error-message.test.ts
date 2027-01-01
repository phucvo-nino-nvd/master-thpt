import assert from 'node:assert/strict';
import test from 'node:test';
import { AxiosError } from 'axios';
import { getApiErrorMessage } from './error-message.ts';

test('translates FastAPI validation lists without stringifying objects or echoing input', () => {
	const invalid = (field: string) => getApiErrorMessage({ response: { status: 422, data: {
		detail: [{ loc: ['body', field], type: 'string_too_long', input: 'private' }],
	} } }, 'Lỗi mạng');
	assert.match(invalid('message'), /16\.000/);
	assert.equal(invalid('prompt'), invalid('message'));
	assert.match(invalid('response'), /64\.000/);
	assert.match(invalid('history'), /Lịch sử/);
	assert.match(invalid('details'), /kiểm tra lại/);
});

test('reads API messages and safely falls back for malformed responses', () => {
	const fallback = 'Không tải được dữ liệu.';
	for (const [data, expected] of [
		[{ message: 'Lỗi', detail: 'Chi tiết' }, 'Lỗi'],
		[{ detail: 'Chi tiết' }, 'Chi tiết'],
		[{ message: ['Lỗi đầu', 'Lỗi sau'] }, 'Lỗi đầu'],
		[{ detail: ['Chi tiết'] }, 'Chi tiết'],
		[{ detail: [{ msg: 'Invalid input' }] }, fallback],
		[{ message: [] }, fallback],
		[{ message: '  ' }, fallback],
		[{ message: 400 }, fallback],
		[null, fallback],
	] as const) {
		assert.equal(getApiErrorMessage({ response: { data } }, fallback), expected);
	}
	assert.equal(getApiErrorMessage(new Error('Thử lại'), fallback), 'Thử lại');
	assert.equal(getApiErrorMessage(new AxiosError('Network Error'), fallback), fallback);
	for (const offline of [new TypeError('Failed to fetch'), new AxiosError('Network Error', 'ERR_NETWORK')]) {
		assert.match(getApiErrorMessage(offline, fallback), /kiểm tra mạng/);
	}
	for (const value of [null, undefined, 400, 'error', {}, new Error(' '), new TypeError('Invalid audio format')]) {
		assert.equal(getApiErrorMessage(value, fallback), fallback);
	}
});

test('explains authentication, outages and timeouts without exposing technical errors', () => {
	const fallback = 'Em thử lại nhé.';
	const http = (status: number, detail: string) => getApiErrorMessage({ response: { status, data: { detail } } }, fallback);
	assert.match(http(401, 'Unauthorized'), /đăng nhập/);
	assert.match(http(402, 'Payment Required'), /Pro.*kiểm tra/);
	assert.match(http(403, 'Not authenticated'), /đăng nhập/);
	assert.match(http(503, 'Bad Gateway'), /thử lại/);
	assert.match(http(503, 'Chưa cấu hình SmartReader. Hãy chọn Datalab.'), /Datalab/);
	for (const error of [new DOMException('Timeout', 'TimeoutError'), new AxiosError('timeout', 'ECONNABORTED')]) {
		assert.match(getApiErrorMessage(error, fallback), /quá lâu.*thử lại/);
	}
	for (const error of [new Error('Internal Server Error'), new SyntaxError('Unexpected token'), new DOMException('Failed')]) {
		assert.equal(getApiErrorMessage(error, fallback), fallback);
	}
});
