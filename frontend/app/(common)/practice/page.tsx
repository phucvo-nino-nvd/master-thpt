'use client';

import Link from 'next/link';
import { useState } from 'react';
import { MINUTE_OPTIONS, useAccount } from '@/components/account-provider';
import { CamelLoading } from '@/components/camel-loading';
import page from '@/components/page.module.css';
import { ProcessingCard } from '@/components/processing-widget';
import { DailyQuests, Rail, StatPills, StreakCard } from '@/components/rail';
import { useLoad, useMounted } from '@/lib/api';
import { WEEKDAY_NAMES, calendarToday, dayKey, examHref, localDay } from '@/lib/format';
import { Exam, getHistoryList, getReview } from '@/shared/api/client';
import s from './practice.module.css';

const MIX_SHARE = 0.4;
const MIX_LABELS = [
	['câu em từng sai', '#F2542D'],
	['ôn bài đã học', '#A8DC2C'],
	['thử thách khó hơn', '#FFB21E'],
];

const mixOf = (goal: number) => {
	const share = Math.round(goal * MIX_SHARE);
	return [share, share, goal - 2 * share];
};

export default function PracticePage() {
	const { account, save } = useAccount();
	const mounted = useMounted();
	const [picked, setPicked] = useState<number | null>(null);
	const minutes = picked ?? account.settings.minutes;
	const goal = account.daily[0]?.target ?? 0;
	const { data: review, loading, error } = useLoad<Exam | null>(getReview, null);
	const { data: history } = useLoad(getHistoryList, []);
	const total = review?.questions.length ?? 0;
	const now = calendarToday(account.settings.timezone);
	const done = mounted
		? history.find((attempt) => attempt.mode === 'review' && attempt.total_questions > 0 && localDay(new Date(attempt.created_at), account.settings.timezone) === dayKey(now))
		: undefined;
	const startHref = review && total ? `${examHref(review.exam_id, 'review')}&limit=${goal}` : '/learning_path';

	const chooseMinutes = (value: number) => {
		setPicked(value);
		save({ settings: { minutes: value } }).catch(() => {});
	};

	if (loading) return <CamelLoading title="Đang soạn nhiệm vụ hôm nay…" />;

	return (
		<div className={page.withRail}>
			<main className={page.main}>
				<div className={`${page.inner} ${s.inner}`}>
					<div className={page.head}>
						<h1 className={page.title}>Nhiệm vụ</h1>
						<div className={s.goal}>
							Mục tiêu mỗi ngày
							<div className={s.segment}>
								{MINUTE_OPTIONS.map((value) => (
									<button key={value} type="button" className={minutes === value ? s.on : ''} onClick={() => chooseMinutes(value)}>
										{value} phút
									</button>
								))}
							</div>
						</div>
					</div>

					{error && <div className={page.error}>{error}</div>}

					{done ? (
						<article className={s.done}>
							<div className={s.doneBody}>
								<div className={s.doneKicker}>XONG BÀI HÔM NAY</div>
								<div className={s.doneTitle}>
									Đúng {done.correct_count}/{done.total_questions}
								</div>
								<div className={s.doneCopy}>Mai có bài mới. Em có thể tiếp tục ôn nếu muốn luyện thêm.</div>
							</div>
							<Link href={startHref} className={s.more}>
								Luyện thêm
							</Link>
						</article>
					) : (
						<article className={s.today}>
							<span className={s.blob} />
							<div className={`${s.layer} ${s.kicker}`}>
								BÀI LUYỆN HÔM NAY{mounted && ` · ${WEEKDAY_NAMES[now.getDay()]} ${now.getDate()}/${now.getMonth() + 1}`}
							</div>
							<h2 className={`${s.layer} ${s.todayTitle}`}>
								{total ? `${Math.min(goal, total)} câu trộn từ những gì em đã học` : 'Chưa có bài luyện hôm nay'}
							</h2>
							<p className={`${s.layer} ${s.todayCopy}`}>
								{!total
									? 'Qua vài trạm ở Lộ trình trước nha. Làm xong là mai có bài trộn riêng cho em.'
									: total < goal
										? `Hôm nay mới có ${total} câu đến hạn ôn, chưa đủ mục tiêu ${goal} câu.`
										: 'Bài mới mỗi ngày, không theo chặng. Câu em từng sai được đưa lại đúng lúc sắp quên.'}
							</p>
							{total > 0 && (
								<p className={`${s.layer} ${s.todayCopy}`}>Cơ cấu dự kiến cho mục tiêu {goal} câu:</p>
							)}
							{total > 0 && (
								<div className={`${s.layer} ${s.mix}`}>
									{mixOf(goal).map((count, i) => (
										<div key={MIX_LABELS[i][0]} className={s.mixTile}>
											<b>
												<i style={{ background: MIX_LABELS[i][1] }} />
												{count}
											</b>
											{MIX_LABELS[i][0]}
										</div>
									))}
								</div>
							)}
							<Link href={startHref} className={`${s.layer} ${s.start}`}>
								{total ? 'BẮT ĐẦU' : 'VÀO LỘ TRÌNH'}
							</Link>
						</article>
					)}

					<DailyQuests />
				</div>
			</main>

			<Rail>
				<StatPills />
				<StreakCard />
				<ProcessingCard />
			</Rail>
		</div>
	);
}
