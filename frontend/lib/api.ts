'use client';

import { useAuth } from '@clerk/clerk-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { setClerkToken } from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';

export function useSyncClerkToken() {
	const { getToken } = useAuth();

	useEffect(() => {
		setClerkToken(getToken);

		return () => {
			setClerkToken(null);
		};
	}, [getToken]);
}

export function useMounted() {
	const [mounted, setMounted] = useState(false);

	useEffect(() => setMounted(true), []);

	return mounted;
}

export function useLoad<T>(load: () => Promise<T>, initial: T, deps: unknown[] = []) {
	const { isLoaded, userId } = useAuth();
	const key = useMemo(() => Symbol(), [isLoaded, userId, ...deps]);
	const [state, setState] = useState({ data: initial, loading: true, error: '', key });
	const active = useRef({ userId, key, live: false });

	useEffect(() => {
		if (!isLoaded) return;

		if (active.current.userId !== userId) {
			setState({ data: initial, loading: true, error: '', key });
		}

		const request = { userId, key, live: true };
		active.current = request;
		load().then(
			(data) => request.live && setState({ data, loading: false, error: '', key }),
			(error) => request.live && setState(prev => ({ ...prev, loading: false, error: getApiErrorMessage(error, 'Không tải được dữ liệu.'), key })),
		);

		return () => {
			request.live = false;
		};
	}, [key]);

	const refreshing = state.key !== key;
	const changedUser = active.current.userId !== userId;
	return {
		data: changedUser ? initial : state.data,
		loading: state.loading || changedUser || (refreshing && !!state.error),
		refreshing,
		error: refreshing ? '' : state.error,
		setData: (data: T) => {
			if (active.current.userId !== userId) return;
			active.current.live = false;
			setState({ data, loading: false, error: '', key: active.current.key });
		},
	};
}
