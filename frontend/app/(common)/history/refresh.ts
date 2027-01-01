export function historyLoader<T>(load: () => Promise<T>) {
	let current: Promise<T> | undefined;
	let queued: Promise<T> | undefined;

	function start() {
		queued = undefined;
		current = load().finally(() => { current = undefined; });
		return current;
	}

	return {
		get pending() { return !!current; },
		read() {
			if (!current) return start();
			// One fresh read covers every return to the tab while the old one is in flight.
			queued ??= current.then(start, start);
			return queued;
		},
	};
}
