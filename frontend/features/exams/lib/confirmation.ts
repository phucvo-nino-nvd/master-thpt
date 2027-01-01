type Activation = { detail: number; clientX: number; clientY: number; timeStamp: number };

// The second click can land on a different button, so its detail may reset to 1.
// Keyboard and assistive-technology activations (detail 0) work immediately.
export function repeatsOpener(opened: Activation | null, event: Activation) {
	if (!opened?.detail || !event.detail) return false;
	const elapsed = event.timeStamp - opened.timeStamp;
	return elapsed >= 0 && elapsed < 650 &&
		Math.hypot(event.clientX - opened.clientX, event.clientY - opened.clientY) <= 16;
}
