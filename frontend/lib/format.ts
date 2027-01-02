import type { HistoryMode, KnowledgeNode } from '@/shared/api/client';

export type DocKind = 'official' | 'ref' | 'mock';

const REF_RE = /tham khảo|minh ho[ạa]/i;
const MOCK_RE = /thi thử/i;

export const XP_PER_CORRECT = 4;
export const VIETNAM_TIMEZONE = 'Asia/Ho_Chi_Minh';

export const REGIONS: Record<string, string> = {
	[VIETNAM_TIMEZONE]: 'Việt Nam',
	'Asia/Bangkok': 'Bangkok',
	'Asia/Singapore': 'Singapore',
	'Asia/Taipei': 'Đài Bắc',
	'Asia/Shanghai': 'Thượng Hải',
	'Asia/Seoul': 'Seoul',
	'Asia/Tokyo': 'Tokyo',
	'Asia/Kolkata': 'Kolkata',
	'Asia/Dubai': 'Dubai',
	'Australia/Sydney': 'Sydney',
	'Pacific/Auckland': 'Auckland',
	'Europe/London': 'London',
	'Europe/Paris': 'Paris',
	'Europe/Berlin': 'Berlin',
	'America/New_York': 'New York',
	'America/Chicago': 'Chicago',
	'America/Los_Angeles': 'Los Angeles',
	'America/Toronto': 'Toronto',
	'America/Sao_Paulo': 'São Paulo',
	'UTC': 'UTC',
};

export const STREAK_MILESTONES = [1, 7, 14, 30, 100, 365];

const STREAK_HUES = [0, -15, -28, -42, -110, -180];

export const WEAK_LIMIT = 3;

export const WEEKDAYS = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];

export const WEEKDAY_NAMES = ['CHỦ NHẬT', 'THỨ HAI', 'THỨ BA', 'THỨ TƯ', 'THỨ NĂM', 'THỨ SÁU', 'THỨ BẢY'];

export const docKind = (title: string): DocKind => (REF_RE.test(title) ? 'ref' : MOCK_RE.test(title) ? 'mock' : 'official');

export const examHref = (id: string, mode?: HistoryMode) =>
	`/exams/${encodeURIComponent(id)}${mode ? `?mode=${mode}` : ''}`;

export const weakest = (nodes: KnowledgeNode[]) =>
	nodes
		.filter((node) => node.score !== null)
		.sort((a, b) => (a.score ?? 0) - (b.score ?? 0))
		.slice(0, WEAK_LIMIT);

export const weekdayIndex = (date = new Date()) => (date.getDay() + 6) % 7;

export const starSeq = (correct: number, total: number) => {
	const stars = total ? Math.round((3 * correct) / total) : 0;
	return stars ? `switch|${stars}|650` : undefined;
};

export const score = (value: number) => value.toFixed(1).replace('.', ',');

export function regionText(timeZone: string, date?: Date) {
	const name = REGIONS[timeZone] ?? timeZone;
	const offset = new Intl.DateTimeFormat('vi-VN', { timeZone, timeZoneName: 'shortOffset' })
		.formatToParts(date).find(part => part.type === 'timeZoneName')?.value;
	return `${name} (${offset})`;
}

export const localDay = (date: Date, timeZone = VIETNAM_TIMEZONE) => date.toLocaleDateString('sv-SE', { timeZone });

export const calendarToday = (timeZone: string) => new Date(localDay(new Date(), timeZone) + 'T12:00');

export function localInstant(value: string, timeZone = VIETNAM_TIMEZONE) {
	const base = Date.parse(value + 'Z');
	if (!Number.isFinite(base)) return new Date(NaN);
	const clock = new Intl.DateTimeFormat('sv-SE', {
		timeZone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
	});
	const wallTime = (ms: number) => Date.parse(clock.format(ms).replace(' ', 'T') + 'Z');
	for (const sample of [base - 86400000, base + 86400000]) {
		const instant = base - (wallTime(sample) - sample);
		if (wallTime(instant) === base) return new Date(instant);
	}
	return new Date(NaN);
}

export function tomorrowKey(timeZone: string) {
	const tomorrow = calendarToday(timeZone);
	tomorrow.setDate(tomorrow.getDate() + 1);
	return dayKey(tomorrow);
}

export function hoursLeftToday(timeZone: string) {
	const midnight = localInstant(tomorrowKey(timeZone) + 'T00:00', timeZone);
	return Math.ceil((midnight.getTime() - Date.now()) / 3600000);
}

export const dayKey = (date: Date) =>
	`${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;

export const deadlineText = (value: string, timeZone = VIETNAM_TIMEZONE) => new Date(value).toLocaleString('vi-VN', {
	timeZone, hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit', year: 'numeric',
});

export const streakSeenKey = (streak: number) => `streak-milestone-${streak}`;

export const streakHue = (streak: number) => `hue-rotate(${STREAK_HUES[Math.max(0, STREAK_MILESTONES.findLastIndex((value) => value <= streak))]}deg)`;
