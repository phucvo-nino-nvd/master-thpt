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

export function getApiErrorMessage(error: unknown, fallback: string) {
	if ((error instanceof TypeError && /fetch|network|load failed/i.test(error.message)) || (isAxiosError(error) && error.code === 'ERR_NETWORK')) {
		return 'Không kết nối được. Em kiểm tra mạng rồi thử lại nhé.';
	}
	if (error instanceof TypeError) return fallback;

	if (typeof error === 'object' && error !== null && 'response' in error) {
		const { data, status } = (error as ApiErrorResponse).response ?? {};
		const raw = data?.message ?? data?.detail;
		const message = Array.isArray(raw) ? raw[0] : raw;
		if (status === 422 && typeof message === 'object' && message) {
			const field = message.loc?.[1];
			if (field === 'history') return 'Lịch sử trò chuyện không hợp lệ. Em hãy tách nhánh từ một lượt trước rồi thử lại.';
			if (message.type === 'string_too_long') {
				if (field === 'message' || field === 'prompt') return PROMPT_TOO_LONG;
				if (field === 'response') return RESPONSE_TOO_LONG;
			}
			return 'Nội dung chưa hợp lệ. Em kiểm tra lại rồi gửi nhé.';
		}
		if (typeof message === 'string' && message.trim()) return message;
	}

	if (error instanceof Error && !isAxiosError(error) && error.message.trim()) {
		return error.message;
	}

	return fallback;
}
