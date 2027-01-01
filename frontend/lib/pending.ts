export const ANSWERS_KEY = 'onboarding-answers';
export const ATTEMPT_KEY = 'onboarding-attempt';

// Keep failed writes available during client-side navigation in this tab.
const unsaved = new Map<string, unknown>();

export function readPending<T>(key: string, storage: 'localStorage' | 'sessionStorage' = 'localStorage'): T | null {
	try {
		if (storage === 'sessionStorage' && unsaved.has(key)) return unsaved.get(key) as T | null;
		const source = storage === 'sessionStorage' ? sessionStorage : localStorage;
		return JSON.parse(source.getItem(key) ?? 'null');
	} catch {
		return null;
	}
}

export const writePending = (key: string, value: unknown) => localStorage.setItem(key, JSON.stringify(value));

export function saveSession(key: string, value: unknown) {
	try {
		if (value === null) sessionStorage.removeItem(key);
		else sessionStorage.setItem(key, JSON.stringify(value));
		unsaved.delete(key);
		return true;
	} catch {
		unsaved.set(key, value);
		return false;
	}
}

export function clearAttempt(key: string, attemptId: string) {
	if (readPending<{ attemptId: string }>(key, 'sessionStorage')?.attemptId === attemptId) saveSession(key, null);
}
