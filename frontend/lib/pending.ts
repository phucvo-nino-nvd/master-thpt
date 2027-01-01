export const ANSWERS_KEY = 'onboarding-answers';
export const ATTEMPT_KEY = 'onboarding-attempt';

export function readPending<T>(key: string, storage: 'localStorage' | 'sessionStorage' = 'localStorage'): T | null {
	try {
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
		return true;
	} catch {
		return false;
	}
}
