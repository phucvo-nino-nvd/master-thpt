import type { AnswerPayload, ExamQuestion } from '@/shared/api/client';

export type AnswerValue = string | Array<boolean | null>;

// The verifier can return both an exact value and a rounded decimal.
export function formatArithmetic(check: string) {
	const [expression, exact, decimal] = check.split(' = ');
	if (!exact) return check;
	const left = expression.replaceAll('*', ' × ').replaceAll('/', ' ÷ ');
	const approx = decimal && decimal !== exact ? ` ≈ ${decimal}` : '';
	return `${left} = ${exact}${approx}`.replaceAll('.', ',');
}

function canonical(value: string, grouped = false) {
	let input = value.trim().replace(/^\$([\s\S]*)\$$/, '$1').trim().replaceAll('−', '-').replaceAll('{,}', ',');
	// A single dot can mean either decimal or thousands, but 0.043 never means 43.
	if (grouped || input.includes(',') || input.indexOf('.') !== input.lastIndexOf('.')) {
		if (/^[+-]?[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?$/.test(input)) input = input.replaceAll('.', '');
	}
	const number = /^[+-]?\s*(?:(?:\d+|\d{1,3}(?:\s+\d{3})+)(?:\s*[.,]\s*\d*)?|[.,]\s*\d+)$/;
	const compact = input.replace(/\s/g, '');
	if (!number.test(input)) return 'text:' + compact.toUpperCase().replace(/\.+$/, '');
	const text = compact.replace(',', '.');
	const [integer, decimal = ''] = text.replace(/^[+-]/, '').split('.');
	const whole = integer.replace(/^0+/, '') || '0';
	const fraction = decimal.replace(/0+$/, '');
	const sign = text.startsWith('-') && (whole !== '0' || fraction) ? '-' : '';
	return sign + whole + (fraction ? '.' + fraction : '');
}

export function isCorrect(question: Pick<ExamQuestion, 'answer'>, answer: AnswerPayload) {
	if (Array.isArray(question.answer)) return Array.isArray(answer) && question.answer.every((value, i) => answer[i] === value);
	if (Array.isArray(answer) || !question.answer) return false;
	const expected = canonical(question.answer);
	return canonical(answer) === expected || (answer.includes('.') && canonical(answer, true) === expected);
}

export function isAnswered(value?: AnswerValue, parts?: number) {
	if (Array.isArray(value)) return value.length > 0 && (parts === undefined || value.length === parts) && value.every(part => typeof part === 'boolean');
	return !parts && !!value?.split(',').some(token => token.trim().length > 0);
}

export function feedbackDetails(text: string) {
	const details = text.trim();
	// The API counts Unicode code points. A textarea's maxLength counts UTF-16 units.
	const count = Array.from(details).length;
	return { details, count, tooLong: count > 2000 };
}

const VOICE_SECONDS = 5 * 60;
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

function quietFrame(pcm: DataView, target: number, rate: number) {
	const windowFrames = rate / 20;
	let split = target;
	let quietest = Infinity;
	for (let pos = target - rate; pos < target; pos += windowFrames) {
		let volume = 0;
		for (let j = pos; j < pos + windowFrames; j++) volume += Math.abs(pcm.getInt16(j * 2, true));
		if (volume < quietest) {
			quietest = volume;
			split = pos + windowFrames / 2;
		}
	}
	return split;
}

// The STT endpoint accepts mono 16-bit PCM, while MediaRecorder produces a browser-specific container.
export async function voiceWav(audio: Blob) {
	const rate = 16000;
	const decoded = await new OfflineAudioContext(1, 1, rate).decodeAudioData(await audio.arrayBuffer());
	const channels = Array.from({ length: decoded.numberOfChannels }, (_, i) => decoded.getChannelData(i));
	const frames = Math.min(decoded.length, VOICE_SECONDS * rate);
	if (!frames || !channels.length) throw new Error('Chưa thu được âm thanh. Em ghi lại nhé.');

	const header = new Uint8Array(44);
	const wav = new DataView(header.buffer);
	const label = (offset: number, text: string) => header.set(new TextEncoder().encode(text), offset);
	label(0, 'RIFF');
	label(8, 'WAVEfmt ');
	wav.setUint32(16, 16, true);
	wav.setUint16(20, 1, true);
	wav.setUint16(22, 1, true);
	wav.setUint32(24, rate, true);
	wav.setUint32(28, rate * 2, true);
	wav.setUint16(32, 2, true);
	wav.setUint16(34, 16, true);
	label(36, 'data');
	const pcm = new DataView(new ArrayBuffer(frames * 2));
	for (let i = 0; i < frames; i++) {
		let sum = 0;
		for (const channel of channels) sum += channel[i];
		const sample = Math.max(-1, Math.min(1, sum / channels.length));
		pcm.setInt16(i * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
	}

	const parts: Blob[] = [];
	const count = Math.ceil(frames / (120 * rate));
	let start = 0;
	for (let i = 1; i <= count; i++) {
		const target = Math.round(frames * i / count);
		const end = i === count ? frames : quietFrame(pcm, target, rate);
		const bytes = new Uint8Array(pcm.buffer, start * 2, (end - start) * 2);
		wav.setUint32(4, 36 + bytes.length, true);
		wav.setUint32(40, bytes.length, true);
		parts.push(new Blob([header, bytes], { type: 'audio/wav' }));
		start = end;
	}
	return parts;
}
