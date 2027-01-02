'use client';

import { useAuth } from '@clerk/clerk-react';
import { isAxiosError } from 'axios';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { useLoad } from '@/lib/api';
import { deadlineText, examHref } from '@/lib/format';
import { dueAssignments } from '@/lib/processing';
import { getClasses, MOCK_ACCOUNT } from '@/shared/api/client';
import { avatarBg, deviceSubscription, disablePush, enablePush, initialsOf, useAccount, useStudentSignOut } from './account-provider';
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

function DeadlineReminder() {
	const { userId } = useAuth();
	const { account } = useAccount();
	const { snapshot, result } = useProcessing();
	const grading = snapshot?.grading.exam_id;
	const [revision, setRevision] = useState(0);
	const { data: classes, error, loading } = useLoad(getClasses, [], [revision, grading, result?.history_id]);
	const [subscribed, setSubscribed] = useState(false);
	const [busy, setBusy] = useState(false);
	const [notice, setNotice] = useState('');
	const supported = !MOCK_ACCOUNT && typeof window !== 'undefined' && 'Notification' in window && 'serviceWorker' in navigator && 'PushManager' in window;

	useEffect(() => {
		const refresh = () => { if (!document.hidden) setRevision(v => v + 1); };
		const timer = window.setInterval(refresh, 60000);
		document.addEventListener('visibilitychange', refresh);
		return () => {
			window.clearInterval(timer);
			document.removeEventListener('visibilitychange', refresh);
		};
	}, []);

	useEffect(() => {
		if (supported) void deviceSubscription().then(sub => setSubscribed(!!sub)).catch(() => {});
	}, [supported, userId]);

	async function togglePush() {
		if (!userId || busy) return;
		setBusy(true);
		setNotice('');
		try {
			if (subscribed) {
				await disablePush();
				setSubscribed(false);
			} else if (await enablePush(userId)) {
				setSubscribed(true);
			} else {
				setNotice('Cho phép thông báo trong cài đặt trình duyệt để nhận nhắc hạn.');
			}
		} catch (error) {
			const detail = isAxiosError(error) && error.response?.status === 422 ? error.response.data?.detail : null;
			const endpoint = Array.isArray(detail) && detail.find(item => item.loc?.at(-1) === 'endpoint')?.input;
			const provider = typeof endpoint === 'string' && URL.canParse?.(endpoint) ? new URL(endpoint).hostname : '';
			setNotice(provider ? `Chưa đăng ký được thông báo qua ${provider}. Em thử trình duyệt khác nhé.` :
				typeof detail === 'string' ? detail : 'Chưa cập nhật được thông báo trên thiết bị. Em thử lại nhé.');
		} finally {
			setBusy(false);
		}
	}

	const due = dueAssignments(classes, Date.now(), grading).filter(work => work.id !== result?.exam_id);
	return (
		<details className={s.bell} onToggle={e => { if (e.currentTarget.open) setRevision(v => v + 1); }}
			onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget) && !busy) e.currentTarget.open = false; }}
			onKeyDown={e => {
				if (e.key === 'Escape') {
					e.currentTarget.open = false;
					e.currentTarget.querySelector('summary')?.focus();
				}
			}}>
			<summary aria-label="Thông báo" title="Thông báo">
				<BellIcon />
				{account.settings.remind && due.length > 0 && <span>{due.length}</span>}
			</summary>
			<div className={s.reminder}>
				<strong>Thông báo</strong>
				{loading ? <p>Đang tải…</p> : error ? <p role="alert">Chưa tải được hạn nộp.</p> :
					!due.length ? <p>Không có bài nào sắp hết hạn.</p> :
					due.map(work => <Link key={work.id} href={examHref(work.id)}>
						<small>Lớp {work.room} · Còn {Math.ceil(work.left / 60000)} phút</small>
						<span>{work.title}</span>
						<small>Hạn {deadlineText(work.deadline, account.settings.timezone)} →</small>
					</Link>)}
				<div className={s.push}>
					{!account.settings.remind ? <Link href="/profile?tab=settings">Bật nhắc hạn trong Cài đặt →</Link>
						: !supported ? <p>Trình duyệt này chưa hỗ trợ thông báo khi đóng web.</p>
						: <button type="button" aria-disabled={busy} onClick={togglePush}>
							{busy ? 'Đang cập nhật…' : subscribed ? 'Tắt thông báo trên thiết bị này' : 'Nhận thông báo khi đóng web'}
						</button>}
					{notice && <p role="status">{notice}</p>}
				</div>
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
				{(isSignedIn || MOCK_ACCOUNT) && <DeadlineReminder key={userId} />}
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
