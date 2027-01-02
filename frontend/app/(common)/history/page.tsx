'use client';

import { useAuth } from '@clerk/clerk-react';
import Link from 'next/link';
import { useEffect, useMemo, useState } from 'react';
import { useAccount } from '@/components/account-provider';
import { CamelLoading } from '@/components/camel-loading';
import page from '@/components/page.module.css';
import card from '@/components/exam-card.module.css';
import { useProcessing } from '@/components/processing-provider';
import { ProcessingCard } from '@/components/processing-widget';
import { Rail } from '@/components/rail';
import { useLoad, useMounted } from '@/lib/api';
import { STREAK_MILESTONES, VIETNAM_TIMEZONE, WEEKDAYS, calendarToday, dayKey, score, weekdayIndex } from '@/lib/format';
import { historyTitle } from '@/lib/history';
import { readPending, saveSession } from '@/lib/pending';
import { HistoryMode, KnowledgeGraph, Quest, getClasses, getDocuments, getHistoryList, getKnowledgeGraph, getQuest } from '@/shared/api/client';
import { historyLoader } from './refresh';
import s from './history.module.css';

type Kind = 'quest' | 'exam' | 'self';

const KIND_OF: Record<HistoryMode, Kind> = {
	exam: 'exam',
	practice: 'self',
	review: 'self',
	checkpoint: 'quest',
	obstacle: 'quest',
	placement: 'quest',
	skip: 'quest',
};
const LABELS: Record<Kind, string> = {
	quest: 'Lộ trình',
	exam: 'Đề thi',
	self: 'Tự luyện',
};
const FILTERS: (Kind | 'all')[] = ['all', 'quest', 'exam', 'self'];
const RANGES: [number, string][] = [
	[30, '30 ngày gần nhất'],
	[7, '7 ngày gần nhất'],
	[0, 'Tất cả'],
];
const HIGH_SCORE = 8;
const LOW_SCORE = 7;

const toneOf = (value: number) => (value >= HIGH_SCORE ? s.hi : value < LOW_SCORE ? s.lo : '');

function Month({ learned, today }: { learned: Set<string>; today: Date }) {
	const year = today.getFullYear();
	const month = today.getMonth();
	const length = new Date(year, month + 1, 0).getDate();
	const lead = weekdayIndex(new Date(year, month, 1));
	const isLearned = (day: number) => learned.has(dayKey(new Date(year, month, day)));
	const done = Array.from({ length: today.getDate() }, (_, i) => i + 1).filter(isLearned).length;

	return (
		<div className={s.month}>
			<div className={s.monthHead}>
				Tháng {month + 1} · {year}
				<span>
					{done}/{today.getDate()} ngày
				</span>
			</div>
			<div className={s.calendar}>
				{WEEKDAYS.map((label) => (
					<span key={label} className={s.weekday}>
						{label}
					</span>
				))}
				{Array.from({ length: lead }, (_, i) => (
					<span key={`lead-${i}`} />
				))}
				{Array.from({ length }, (_, i) => {
					const day = i + 1;
					const on = isLearned(day);
					const state = on ? s.learned : day === today.getDate() ? s.today : day > today.getDate() ? s.future : s.missed;
					const link = on && (lead + i) % 7 < 6 && day < length && isLearned(day + 1);

					return (
						<div key={day} className={`${s.cell} ${state} ${link ? s.link : ''}`}>
							{day}
						</div>
					);
				})}
			</div>
			<div className={s.legend}>
				<span>
					<i />
					Có học
				</span>
				<span>
					<i className={s.dashed} />
					Hôm nay
				</span>
			</div>
		</div>
	);
}

export default function HistoryPage() {
	const { userId } = useAuth();
	const { account } = useAccount();
	const { result, snapshot } = useProcessing();
	const mounted = useMounted();
	const [revision, setRevision] = useState(0);
	const loader = useMemo(() => historyLoader(getHistoryList), [userId]);
	const { data: history, loading, error } = useLoad(loader.read, [], [revision, result?.history_id, snapshot?.grading.result?.history_id]);
	const { data: documents } = useLoad(getDocuments, []);
	const hasClassWork = history.some(attempt => attempt.exam_id.startsWith('assignment:'));
	const { data: classes } = useLoad(() => hasClassWork ? getClasses() : Promise.resolve([]), [], [hasClassWork, result?.history_id]);
	const { data: quest } = useLoad<Quest | null>(getQuest, null);
	const { data: graph } = useLoad<KnowledgeGraph | null>(getKnowledgeGraph, null);
	const filterKey = `history:${userId ?? 'guest'}`;
	const [filters] = useState(() => readPending<{ kind: Kind | 'all'; range: number }>(filterKey, 'sessionStorage'));
	const [kind, setKind] = useState(filters && FILTERS.includes(filters.kind) ? filters.kind : 'all');
	const [range, setRange] = useState(filters && Number.isInteger(filters.range) && RANGES[filters.range] ? filters.range : 0);
	const [days, rangeLabel] = RANGES[range];

	useEffect(() => { saveSession(filterKey, { kind, range }); }, [filterKey, kind, range]);

	useEffect(() => {
		let timer: ReturnType<typeof setTimeout>;
		let left = false;
		const leave = () => {
			clearTimeout(timer);
			left = true;
		};
		const refresh = () => {
			if (document.hidden) return leave();
			clearTimeout(timer);
			if (loader.pending && !left) return;
			timer = setTimeout(() => {
				left = false;
				setRevision(value => value + 1);
			}, 100);
		};
		document.addEventListener('visibilitychange', refresh);
		window.addEventListener('focus', refresh);
		window.addEventListener('blur', leave);
		return () => {
			clearTimeout(timer);
			document.removeEventListener('visibilitychange', refresh);
			window.removeEventListener('focus', refresh);
			window.removeEventListener('blur', leave);
		};
	}, [loader]);

	const titles = new Map([...(graph?.nodes ?? []).map((node): [string, string] => [node.id, node.label]), ...documents.map((doc): [string, string] => [doc.id, doc.title])]);

	for (const room of classes) for (const work of room.assignments ?? []) titles.set(work.id, work.title);
	const titleOf = (examId: string) => historyTitle(examId, titles, quest, examId.startsWith('assignment:') ? 'Bài tập trên lớp' : examId);

	const timeZone = account.settings.timezone ?? VIETNAM_TIMEZONE;
	const today = calendarToday(timeZone);
	const calendar = new Intl.DateTimeFormat('sv-SE', { timeZone });
	const firstDay = dayKey(new Date(today.getFullYear(), today.getMonth(), today.getDate() - days + 1));
	const completed = history.filter(attempt => attempt.total_questions > 0);
	const recent = days ? completed.filter(attempt => calendar.format(new Date(attempt.created_at)) >= firstDay) : completed;
	const list = recent.filter((attempt) => kind === 'all' || KIND_OF[attempt.mode] === kind);
	const scores = list.map((attempt) => attempt.total_score);
	const groups = [...Map.groupBy(list, (attempt) => attempt.exam_id).values()];
	const clock = new Intl.DateTimeFormat('en-GB', { timeZone, day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
	const stamp = (iso: string) => clock.format(new Date(iso)).replace(', ', ' · ');
	const learned = new Set(completed.map(attempt => calendar.format(new Date(attempt.created_at))));
	account.activity.forEach(day => learned.add(day.date));
	const milestone = STREAK_MILESTONES.find((value) => value > account.streak) ?? account.streak;

	if (loading) return <CamelLoading title="Đang tải lịch sử…" />;

	return (
		<div className={page.withRail}>
			<main className={page.main}>
				<div className={page.inner}>
					<div className={page.head}>
						<div>
							<h1 className={page.title}>Lịch sử làm bài</h1>
						</div>
						<button type="button" className={page.chip} onClick={() => setRange((range + 1) % RANGES.length)}>
							{rangeLabel} ▾
						</button>
					</div>

					<div className={s.stats}>
						<div className={`${s.stat} ${s.avg}`}>
							<b>
								{scores.length ? score(scores.reduce((a, b) => a + b, 0) / scores.length) : '–'}
								<small>/10</small>
							</b>
							điểm trung bình
						</div>
						<div className={s.stat}>
							<b>{groups.length}</b>
							bài đã làm
						</div>
						<div className={`${s.stat} ${s.best}`}>
							<b>{scores.length ? score(Math.max(...scores)) : '–'}</b>
							điểm cao nhất
						</div>
					</div>

					<div className={page.chips}>
						{FILTERS.map((key) => (
							<button key={key} type="button" className={`${page.chip} ${kind === key ? `${page.on} ${s.on}` : ''}`} onClick={() => setKind(key)}>
								{key === 'all' ? 'Tất cả' : LABELS[key]}
								<span className={s.count}>{new Set(recent.filter((attempt) => key === 'all' || KIND_OF[attempt.mode] === key).map((attempt) => attempt.exam_id)).size}</span>
							</button>
						))}
					</div>

					{error && (
						<div className={page.error} role="alert">
							{history.length > 0 && 'Lịch sử có thể chưa cập nhật. '}{error}{' '}
							<button type="button" className={s.retry} onClick={() => !loader.pending && setRevision(value => value + 1)}>Tải lại</button>
						</div>
					)}

					<div className={s.list}>
						{groups.map(([attempt, ...older]) => {
							const type = KIND_OF[attempt.mode];
							const tone = toneOf(attempt.total_score);

							return (
								<article key={attempt.exam_id} className={`${card.card} ${s[type]}`}>
									<div className={s.itemBody}>
										<div className={s.meta}>
											<span className={s.badge}>{LABELS[type]}</span>
											{stamp(attempt.created_at)}
										</div>
										<h3 className={s.itemTitle}>{titleOf(attempt.exam_id)}</h3>
										<div className={s.itemMeta}>
											<span className={`${s.score} ${tone}`}>
												Điểm <b>{score(attempt.total_score)}</b><span className={s.scoreScale}>/10</span>
											</span>
											<span className={s.detail}>{attempt.correct_count}/{attempt.total_questions} câu đúng</span>
											{attempt.duration_seconds ? <span className={s.detail}>{Math.max(1, Math.round(attempt.duration_seconds / 60))} phút</span> : null}
											<span className={s.detail}>{older.length + 1} lần làm</span>
										</div>
										{older.length > 0 && (
											<div className={s.older}>
												Lượt trước
												{older.map((past) => (
													<Link key={past.history_id} href={`/history/${past.history_id}`} className={`${s.score} ${toneOf(past.total_score)}`} title={stamp(past.created_at)}>
														<b>{score(past.total_score)}</b>
													</Link>
												))}
											</div>
										)}
									</div>
									<Link href={`/history/${attempt.history_id}`} className={`${card.action} ${s.review}`} aria-label={`Xem lại ${titleOf(attempt.exam_id)}`}>
										XEM LẠI
									</Link>
								</article>
							);
						})}

						{!error && list.length === 0 && <div className={page.empty}>Chưa có bài nào ở đây. Làm xong bài đầu tiên là lịch sử hiện ngay.</div>}
					</div>
				</div>
			</main>

			<Rail>
				{mounted && <Month learned={learned} today={today} />}
				<div className={s.milestone}>
					<span className={s.milestoneBadge}>{milestone}</span>
					<div className={s.milestoneBody}>
						Còn {milestone - account.streak} ngày tới mốc {milestone}
						<div className={s.milestoneBar}>
							<span style={{ width: `${(100 * account.streak) / milestone}%` }} />
						</div>
					</div>
				</div>
				<ProcessingCard />
			</Rail>
		</div>
	);
}
