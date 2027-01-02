import { isAxiosError } from 'axios';

type ApiErrorResponse = {
	response?: {
		status?: number;
		data?: {
			message?: string | string[];
			detail?: string | (string | { loc?: unknown[]; type?: string })[];
		};
	};
};

export const PROMPT_TOO_LONG = 'Câu hỏi dài quá 16.000 ký tự. Em hãy chia thành nhiều câu ngắn hơn nhé.';
export const RESPONSE_TOO_LONG = 'Câu trả lời vượt quá 64.000 ký tự. Em hãy hỏi ngắn gọn hơn nhé.';

const localized = (text: unknown): text is string => typeof text === 'string' && /[đ\p{M}]/iu.test(text.normalize('NFD'));

export function getApiErrorMessage(error: unknown, fallback: string) {
	if (error instanceof Error && 'code' in error && error.code === 'response_too_long') return RESPONSE_TOO_LONG;
	if ((error instanceof Error && error.name === 'TimeoutError') || (isAxiosError(error) && (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT'))) {
		return 'Đã chờ quá lâu. Em kiểm tra mạng rồi thử lại nhé.';
	}
	if ((error instanceof TypeError && /fetch|network|load failed|terminated/i.test(error.message)) || (isAxiosError(error) && error.code === 'ERR_NETWORK')) {
		return 'Không kết nối được. Em kiểm tra mạng rồi thử lại nhé.';
	}
	if (error instanceof TypeError || error instanceof SyntaxError) return fallback;

	if (typeof error === 'object' && error !== null && 'response' in error) {
		const { data, status } = (error as ApiErrorResponse).response ?? {};
		const raw = data?.message ?? data?.detail;
		const message = Array.isArray(raw) ? raw[0] : raw;
		if (status === 401 || (status === 403 && !localized(message))) return 'Em đăng nhập lại rồi thử lại nhé.';
		if (status === 402) return 'Tính năng này dành cho gói Pro. Em kiểm tra gói đang dùng nhé.';
		if (status === 422 && typeof message === 'object' && message) {
			const field = message.loc?.[1];
			if (field === 'history') return 'Lịch sử trò chuyện không hợp lệ. Em hãy tách nhánh từ một lượt trước rồi thử lại.';
			if (message.type === 'string_too_long') {
				if (field === 'message' || field === 'prompt') return PROMPT_TOO_LONG;
				if (field === 'response') return RESPONSE_TOO_LONG;
			}
			return 'Nội dung chưa hợp lệ. Em kiểm tra lại rồi gửi nhé.';
		}
		if (localized(message)) return message;
		if (status && status >= 500) return 'Máy chủ đang gặp sự cố. Em thử lại sau ít phút nhé.';
	}

	if (error instanceof Error && !isAxiosError(error) && error.name === 'Error' && localized(error.message)) {
		return error.message;
	}

	return fallback;
}
