'use client';

import type { ReactNode } from 'react';
import { useMounted } from '@/lib/api';
import { WEEKDAYS, calendarToday, hoursLeftToday, streakHue, weekdayIndex } from '@/lib/format';
import { useAccount } from './account-provider';
import { BoltIcon, CheckIcon, TrophyIcon } from './icons';
import { Rive } from './rive';
import s from './rail.module.css';

export function Rail({ children }: { children: ReactNode }) {
	return <aside className={s.rail}>{children}</aside>;
}

export function StatPills() {
	const { account } = useAccount();

	return (
		<div className={s.pills}>
			<div className={`${s.pill} ${s.xp}`}>
				<BoltIcon />
				{account.xp.toLocaleString('vi-VN')} XP
			</div>
		</div>
	);
}

export function StreakCard() {
	const { account } = useAccount();
	const today = useMounted() ? weekdayIndex(calendarToday(account.settings.timezone)) : -1;
	const copy = account.kept_today
		? 'Giữ lửa xong cho hôm nay. Mai quay lại nha.'
		: account.streak
			? 'Chưa giữ lửa hôm nay. Qua 1 trạm là được.'
			: 'Làm 1 bài hôm nay là nhóm lửa ngày đầu tiên.';

	return (
		<div className={`${s.streak} ${account.kept_today ? '' : s.cold}`}>
			<div className={s.streakHead}>
				<div className={s.streakArt}>
					<Rive src="streak" autobind vm={`streak=${account.streak}`} style={{ filter: streakHue(account.streak) }} />
				</div>
				<div>
					<div className={s.streakDays}>{account.streak} ngày liền</div>
					<div className={s.streakCopy}>{copy}</div>
				</div>
			</div>
			<div className={s.week}>
				{WEEKDAYS.map((label, i) => (
					<div key={label} className={s.day}>
						{label}
						<span className={`${s.dot} ${account.week[i] ? s.done : i === today ? s.today : ''}`}>
							{account.week[i] && <CheckIcon />}
						</span>
					</div>
				))}
			</div>
		</div>
	);
}

export function DailyQuests() {
	const { account } = useAccount();
	const mounted = useMounted();

	if (!account.daily.length) return null;

	return (
		<div className={s.card}>
			<div className={s.cardHead}>
				Nhiệm vụ hằng ngày
				{mounted && <span className={s.badge}>Còn {hoursLeftToday(account.settings.timezone)} tiếng</span>}
			</div>
			{account.daily.map((task, i) => (
				<div key={task.id} className={`${s.task} ${i % 2 ? s.indigo : ''}`}>
					<span className={s.taskIcon}>{i % 2 ? <TrophyIcon size={30} /> : <BoltIcon size={34} />}</span>
					<div className={s.taskBody}>
						<div className={s.taskTitle}>{task.title}</div>
						<div className={s.bar}>
							<span className={s.track}>
								<span className={s.fill} style={{ width: `${(100 * task.current) / task.target}%` }} />
							</span>
							<span className={s.num}>
								{task.current} / {task.target}
							</span>
						</div>
					</div>
				</div>
			))}
		</div>
	);
}
