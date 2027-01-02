'use client';

import { useAuth } from '@clerk/clerk-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { useLoad } from '@/lib/api';
import { deadlineText, examHref } from '@/lib/format';
import { readPending, writePending } from '@/lib/pending';
import { dueAssignments, pastReminders } from '@/lib/processing';
import { getClasses, MOCK_ACCOUNT } from '@/shared/api/client';
import { avatarBg, deviceReminders, initialsOf, useAccount, useStudentSignOut } from './account-provider';
import { useProcessing } from './processing-provider';
import { BellIcon, BookIcon, ChecklistIcon, ChevronUpIcon, GearIcon, HistoryIcon, LogoutIcon, RouteIcon, SunIcon, UserIcon, UsersIcon } from './icons';
import s from './sidebar.module.css';

const NAV = [
	{ href: '/today', label: 'Hôm nay', icon: <SunIcon /> },
	{ href: '/learning_path', label: 'Lộ trình', icon: <RouteIcon /> },
	{ href: '/documents', label: 'Kho đề thi', icon: <BookIcon /> },
	{ href: '/practice', label: 'Nhiệm vụ', icon: <ChecklistIcon /> },
	{ href: '/classes', label: 'Lớp học', icon: <UsersIcon /> },
	{ href: '/history', label: 'Lịch sử', icon: <HistoryIcon /> },
];

function DeadlineReminder({ userId }: { userId: string }) {
	const { account } = useAccount();
	const { snapshot, result } = useProcessing();
	const grading = snapshot?.grading.exam_id;
	const [revision, setRevision] = useState(0);
	const { data: classes, error, loading } = useLoad(getClasses, [], [revision, grading, result?.history_id]);
	const { data: times, loading: checking } = useLoad(() => deviceReminders(userId), [], [revision]);
	const seenKey = 'reminders-seen:' + userId;
	const [seen, setSeen] = useState(() => readPending<number>(seenKey) ?? 0);

	useEffect(() => {
		const refresh = () => { if (!document.hidden) setRevision(v => v + 1); };
		const onPush = (event: MessageEvent) => { if (event.data === 'assignment-due') refresh(); };
		const timer = window.setInterval(refresh, 60000);
		navigator.serviceWorker?.addEventListener('message', onPush);
		document.addEventListener('visibilitychange', refresh);
		return () => {
			window.clearInterval(timer);
			navigator.serviceWorker?.removeEventListener('message', onPush);
			document.removeEventListener('visibilitychange', refresh);
		};
	}, []);

	const due = dueAssignments(classes, Date.now(), grading).filter(work => work.id !== result?.exam_id);
	const past = pastReminders(times, due);
	const count = due.length + past.filter(time => time > seen).length;
	return (
		<details className={s.bell}
			onToggle={e => {
				if (e.currentTarget.open) setRevision(v => v + 1);
				if (times[0] > seen) {
					setSeen(times[0]);
					try { writePending(seenKey, times[0]); } catch {}
				}
			}}
			onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false; }}
			onKeyDown={e => {
				if (e.key === 'Escape') {
					e.currentTarget.open = false;
					e.currentTarget.querySelector('summary')?.focus();
				}
			}}>
			<summary aria-label="Thông báo">
				<BellIcon />
				{account.settings.remind && count > 0 && <span>{count}</span>}
			</summary>
			<div className={s.reminder}>
				<strong>Thông báo</strong>
				{loading || checking ? <p>Đang tải…</p> : error ? <p role="alert">Chưa tải được hạn nộp.</p> :
					!due.length && !past.length ? <p>Chưa có thông báo.</p> :
					due.map(work => <Link key={work.id} href={examHref(work.id)}>
						<small>Lớp {work.room} · Còn {Math.ceil(work.left / 60000)} phút</small>
						<span>{work.title}</span>
						<small>Hạn {deadlineText(work.deadline, account.settings.timezone)} →</small>
					</Link>)}
				{past.map(time => <Link key={time} href="/classes">
					<span>Nhắc hạn nộp bài</span>
					<small>{deadlineText(new Date(time).toISOString(), account.settings.timezone)}</small>
				</Link>)}
			</div>
		</details>
	);
}

export function Sidebar() {
	const pathname = usePathname();
	const signOut = useStudentSignOut();
	const { isLoaded, isSignedIn, userId } = useAuth();
	const { account, name } = useAccount();

	if (pathname.startsWith('/exams')) return null;

	return (
		<nav className={s.nav}>
			<div className={s.brand}>
				<span className={s.mark}>M</span>MASTER THPT
				{(isSignedIn || MOCK_ACCOUNT) && <DeadlineReminder key={userId} userId={userId ?? ''} />}
			</div>

			{NAV.map((item) => {
				const active = pathname.startsWith(item.href);

				return (
					<Link key={item.href} href={item.href} className={`${s.link} ${active ? s.active : ''}`} aria-current={active ? 'page' : undefined}>
						{item.icon}
						{item.label}
					</Link>
				);
			})}

			{isLoaded && !isSignedIn && !MOCK_ACCOUNT ? (
				<Link href="/sign-in" className={`${s.card} ${s.account}`}>
					<span className={s.name}>Đăng nhập</span>
				</Link>
			) : (
				<details key={pathname} className={s.account}>
					<summary className={`${s.card} ${pathname.startsWith('/profile') ? s.current : ''}`}>
						<span className={s.avatar} style={{ background: avatarBg(account.avatar) }}>
							{initialsOf(name)}
						</span>
						<span className={s.name}>{name}</span>
						<ChevronUpIcon stroke="#A7ABC0" />
					</summary>
					<div className={s.menu} onClick={(event) => {
						if ((event.target as Element).closest('a')) event.currentTarget.closest('details')?.removeAttribute('open');
					}}>
						<Link href="/profile?tab=profile" className={s.item}>
							<UserIcon stroke="#4A48E8" />
							Hồ sơ
						</Link>
						<Link href="/profile?tab=settings" className={s.item}>
							<GearIcon stroke="#4A48E8" />
							Cài đặt
						</Link>
						{MOCK_ACCOUNT && <Link href="/teacher" className={s.item}><BookIcon stroke="#4A48E8" />Giáo viên</Link>}
						<span className={s.divider} />
						<button type="button" className={`${s.item} ${s.logout}`} onClick={signOut}>
							<LogoutIcon stroke="#C23B19" />
							Đăng xuất
						</button>
					</div>
				</details>
			)}
		</nav>
	);
}
