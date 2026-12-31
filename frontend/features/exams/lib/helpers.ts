import type { AnswerPayload, ExamQuestion } from '@/shared/api/client';

export type AnswerValue = string | Array<boolean | null>;

const canonical = (value: string) => value.replace(/\s+/g, '').replace(',', '.').toUpperCase();

export function isCorrect(question: ExamQuestion, answer: AnswerPayload) {
	if (Array.isArray(question.answer)) return Array.isArray(answer) && question.answer.every((value, i) => answer[i] === value);
	return !!question.answer && canonical(String(answer)) === canonical(question.answer);
}

export function isAnswered(value?: AnswerValue) {
	if (value === undefined) {
		return false;
	}

	return Array.isArray(value)
		? value.some((part) => part !== null)
		: value.split(',').some((token) => token.trim().length > 0);
}

const VOICE_SECONDS = 30;
export type VoiceMeter = { seconds: number; levels: number[] };
export type Recording = VoiceMeter & { audio: Blob };

export async function recordAnswer(signal: AbortSignal, onMeter: (meter: VoiceMeter) => void): Promise<Recording | undefined> {
	if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder || !window.AudioContext || !window.OfflineAudioContext) {
		throw new Error('Trình duyệt chưa hỗ trợ ghi âm. Em thử mở bằng HTTPS trên trình duyệt khác nhé.');
	}

	const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
	let context: AudioContext | undefined;
	let tick: number | undefined;
	let limit: number | undefined;
	try {
		if (signal.aborted) return;
		context = new AudioContext();
		const analyser = context.createAnalyser();
		context.createMediaStreamSource(stream).connect(analyser);
		const samples = new Float32Array(analyser.fftSize);
		const recorder = new MediaRecorder(stream);
		const chunks: Blob[] = [];
		const stop = () => {
			if (recorder.state !== 'inactive') recorder.stop();
		};
		const started = performance.now();
		const elapsed = () => Math.min(VOICE_SECONDS, Math.floor((performance.now() - started) / 1000));
		let levels: number[] = Array(23).fill(0.14);
		const measure = () => {
			analyser.getFloatTimeDomainData(samples);
			let peak = 0;
			for (const sample of samples) peak = Math.max(peak, Math.abs(sample));
			levels = [...levels.slice(1), Math.min(1, 0.14 + 1.6 * Math.sqrt(peak))];
			onMeter({ levels, seconds: elapsed() });
		};
		await new Promise<void>((resolve, reject) => {
			recorder.ondataavailable = (event) => chunks.push(event.data);
			recorder.onstop = () => resolve();
			recorder.onerror = () => reject(new Error('Ghi âm bị gián đoạn. Em thử lại nhé.'));
			recorder.start();
			signal.addEventListener('abort', stop, { once: true });
			limit = window.setTimeout(stop, VOICE_SECONDS * 1000);
			tick = window.setInterval(measure, 100);
			measure();
		});
		const audio = new Blob(chunks, { type: recorder.mimeType });
		if (!audio.size) throw new Error('Chưa thu được âm thanh. Em ghi lại nhé.');
		return { audio, levels, seconds: elapsed() };
	} finally {
		window.clearInterval(tick);
		window.clearTimeout(limit);
		stream.getTracks().forEach((track) => track.stop());
		void context?.close();
	}
}

// The STT endpoint accepts mono 16-bit PCM, while MediaRecorder produces a browser-specific container.
export async function voiceWav(audio: Blob) {
	const rate = 16000;
	const decoded = await new OfflineAudioContext(1, 1, rate).decodeAudioData(await audio.arrayBuffer());
	const channels = Array.from({ length: decoded.numberOfChannels }, (_, i) => decoded.getChannelData(i));
	const frames = Math.min(decoded.length, VOICE_SECONDS * rate);
	if (!frames || !channels.length) throw new Error('Chưa thu được âm thanh. Em ghi lại nhé.');

	const bytes = new Uint8Array(44 + frames * 2);
	const wav = new DataView(bytes.buffer);
	const label = (offset: number, text: string) => bytes.set(new TextEncoder().encode(text), offset);
	label(0, 'RIFF');
	wav.setUint32(4, bytes.length - 8, true);
	label(8, 'WAVEfmt ');
	wav.setUint32(16, 16, true);
	wav.setUint16(20, 1, true);
	wav.setUint16(22, 1, true);
	wav.setUint32(24, rate, true);
	wav.setUint32(28, rate * 2, true);
	wav.setUint16(32, 2, true);
	wav.setUint16(34, 16, true);
	label(36, 'data');
	wav.setUint32(40, frames * 2, true);
	for (let i = 0; i < frames; i++) {
		let sum = 0;
		for (const channel of channels) sum += channel[i];
		const sample = Math.max(-1, Math.min(1, sum / channels.length));
		wav.setInt16(44 + i * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
	}
	return new Blob([bytes], { type: 'audio/wav' });
}
