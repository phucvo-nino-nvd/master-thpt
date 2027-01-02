'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { useAccount } from '@/components/account-provider';
import { CamelLoading } from '@/components/camel-loading';
import { ChecklistIcon, ChevronLeftIcon, SchoolIcon } from '@/components/icons';
import page from '@/components/page.module.css';
import { useProcessing } from '@/components/processing-provider';
import { useLoad } from '@/lib/api';
import { deadlineText, examHref } from '@/lib/format';
import { Classroom, getClasses, joinClass, leaveClass, previewClass } from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';

type Action = 'invite' | { room: Classroom; code?: string; joined?: boolean };

function inviteCode(value: string) {
	const text = value.trim();
	if (/^[a-z0-9]{6}$/i.test(text)) return text.toUpperCase();
	try {
		const url = new URL(text, window.location.origin);
		const code = /^\/classes\/?$/.test(url.pathname) ? url.searchParams.get('code') : url.pathname.match(/^\/join\/([a-z0-9]{6})\/?$/i)?.[1];
		return code && /^[a-z0-9]{6}$/i.test(code) ? code.toUpperCase() : '';
	} catch {
		return '';
	}
}

function ClassInfo({ room }: { room: Classroom }) {
	return (
		<div className={page.classInfo}>
			<SchoolIcon size={26} />
			<div><h3>Lớp {room.name}</h3><p>Toán {room.grade} · {room.teacher_name}</p></div>
		</div>
	);
}

export default function ClassesPage() {
	const router = useRouter();
	const requested = useSearchParams().get('code');
	const { account, name } = useAccount();
	const { snapshot, result } = useProcessing();
	const grading = snapshot?.grading.exam_id;
	const [displayName, setDisplayName] = useState('');
	const needsName = !name.trim() || name.trim() === 'bạn';
	const student = (needsName ? displayName : name).trim().slice(0, 100);
	const [revision, setRevision] = useState(0);
	const { data: classes, setData, loading, error } = useLoad<Classroom[]>(getClasses, [], [revision, grading, result?.history_id]);
	const [now, setNow] = useState(Date.now);
	const [invite, setInvite] = useState('');
	const [checking, setChecking] = useState('');
	const [action, setAction] = useState<Action | null>(null);
	const [saving, setSaving] = useState(false);
	const [failure, setFailure] = useState('');
	const [notice, setNotice] = useState('');
	const dialog = useRef<HTMLDialogElement>(null);

	useEffect(() => {
		const deadlines = classes.flatMap(room => room.assignments?.map(work => Date.parse(work.deadline ?? '')) ?? []);
		const next = Math.min(...deadlines.filter(time => time > now));
		if (!Number.isFinite(next)) return;
		const timer = window.setTimeout(() => setNow(Date.now()), Math.min(next - Date.now(), 2_147_483_647));
		return () => window.clearTimeout(timer);
	}, [classes, now]);

	useEffect(() => {
		if (loading || action || invite || checking || requested !== null) return;
		const refresh = () => {
			if (!document.hidden) setRevision(v => v + 1);
		};
		document.addEventListener('visibilitychange', refresh);
		return () => document.removeEventListener('visibilitychange', refresh);
	}, [loading, action, invite, checking, requested]);

	function preview(value: string) {
		const code = inviteCode(value);
		setNotice('');
		setFailure(code ? '' : 'Mã lớp gồm 6 ký tự chữ và số. Em cũng có thể dán liên kết mời của thầy cô.');
		setChecking(code);
	}

	useEffect(() => {
		if (requested === null || loading || error) return;
		setAction('invite');
		setInvite(requested);
		preview(requested);
	}, [requested, loading, error]);

	useEffect(() => {
		if (!checking) return;
		let live = true;
		previewClass(checking).then(room => {
			if (!live) return;
			setAction({ room, code: checking, joined: room.joined });
			if (room.joined && !classes.some(c => c.id === room.id)) setRevision(v => v + 1);
			setChecking('');
		}, err => {
			if (!live) return;
			setFailure(getApiErrorMessage(err, 'Chưa kiểm tra được mã lớp. Em thử lại nhé.'));
			setChecking('');
		});
		return () => { live = false; };
	}, [checking]);

	useEffect(() => {
		if (!action) dialog.current?.close();
		else if (!dialog.current?.open) dialog.current?.showModal();
	}, [action]);

	function close() {
		setChecking('');
		setAction(null);
		setFailure('');
		setInvite('');
		if (requested !== null) router.replace('/classes', { scroll: false });
	}

	async function confirm() {
		if (!action || action === 'invite' || action.joined || saving || (action.code && !student)) return;
		setSaving(true);
		setFailure('');
		try {
			if (action.code) {
				const room = await joinClass(action.code, student);
				setData([room, ...classes.filter(c => c.id !== room.id)]);
				setNotice(`Đã tham gia lớp ${room.name}.`);
			} else {
				await leaveClass(action.room.id);
				setData(classes.filter(c => c.id !== action.room.id));
				setNotice(`Đã rời lớp ${action.room.name}.`);
			}
			setRevision(v => v + 1);
			close();
		} catch (err) {
			setFailure(getApiErrorMessage(err, 'Chưa cập nhật được lớp học. Em thử lại nhé.'));
		} finally {
			setSaving(false);
		}
	}

	if (loading) return <CamelLoading title="Đang tải lớp học…" />;
	const joining = !!action && action !== 'invite' && !!action.code;
	const message = failure && <p className={page.error} role="alert">{failure}</p>;
	const form = (
		<form className={page.classForm} onSubmit={e => { e.preventDefault(); preview(invite); }}>
			<label htmlFor="class-invite">Mã lớp hoặc liên kết mời</label>
			<div>
				<input id="class-invite" required autoComplete="off" maxLength={500} spellCheck={false} autoCapitalize="characters" placeholder="Nhập mã lớp hoặc dán liên kết"
					value={invite} disabled={!!checking} onChange={e => { setInvite(e.target.value); setFailure(''); }} />
				<button className={`${page.chip} ${page.join}`} disabled={!!checking}>{checking ? 'Đang kiểm tra…' : 'Tiếp tục →'}</button>
			</div>
			{message}
		</form>
	);

	return (
		<main className={`${page.main} ${page.classes}`}>
			<div className={page.inner}>
				<Link className={page.mobileClassLink} href="/today"><ChevronLeftIcon size={18} /> Hôm nay</Link>
				<div className={page.head}>
					<h1 className={page.title}>Lớp học</h1>
					{!!classes.length && <button className={`${page.chip} ${page.join}`} onClick={() => { setNotice(''); setAction('invite'); }}>＋ Tham gia lớp</button>}
				</div>
				{notice && <p role="status">{notice}</p>}
				{error ? <>
					<div className={page.error} role="alert">{error}</div>
					<button className={page.chip} onClick={() => setRevision(v => v + 1)}>Thử lại</button>
				</> : classes.length ? classes.map(room => (
					<article key={room.id} className={page.classPanel}>
						<div className={page.head}>
							<ClassInfo room={room} />
							<button className={page.leave} aria-label={`Rời lớp ${room.name}`} onClick={() => { setNotice(''); setAction({ room }); }}>Rời lớp</button>
						</div>
						{room.assignments?.length ? room.assignments.map(work => {
							const details = <>
								<ChecklistIcon size={18} />
								<span>{work.title}<small>{work.count} câu · {work.duration} phút</small>
									{work.deadline && <small>Hạn nộp {deadlineText(work.deadline, account.settings.timezone)}</small>}
								</span>
							</>;
							const expired = work.deadline && Date.parse(work.deadline) <= now;
							if (work.id === grading) return <div key={work.id} className={page.assignment}>{details}Đang chấm</div>;
							if (work.submitted) return (
								<div key={work.id} className={page.assignment}>
									<Link className={page.assignmentReview} href={work.history_id ? `/history/${encodeURIComponent(work.history_id)}` : '/history'} aria-label={`Xem lại ${work.title} đã nộp`}>
										{details}Đã nộp
									</Link>
									{!expired && <Link href={examHref(work.id)} aria-label={`Làm lại ${work.title}`}>Làm lại →</Link>}
								</div>
							);
							return expired
								? <div key={work.id} className={page.assignment}>{details}Đã hết hạn</div>
								: <Link key={work.id} className={page.assignment} href={examHref(work.id)}>{details}Làm bài →</Link>;
						}) : <p className={page.assignment}><ChecklistIcon size={18} /> Chưa có bài tập được giao.</p>}
					</article>
				)) : (
					<section className={`${page.classPanel} ${page.firstClass}`}>
						<SchoolArt />
						<h2>Tham gia lớp học đầu tiên</h2>
						<p>Dùng mã lớp hoặc liên kết mời của thầy cô để vào lớp.</p>
						{!action && form}
					</section>
				)}
			</div>
			<dialog ref={dialog} className={page.classDialog} aria-labelledby="class-title" onCancel={e => { e.preventDefault(); if (!saving) close(); }}>
				{action && <>
					<div className={page.head}>
						<h2 id="class-title">{action === 'invite' ? 'Tham gia lớp' : action.joined ? 'Em đã tham gia lớp này' : joining ? 'Xác nhận tham gia lớp' : 'Rời lớp học?'}</h2>
						<button className={page.chip} aria-label="Đóng" disabled={saving} onClick={close}>✕</button>
					</div>
					{action === 'invite' ? form : (
						<form onSubmit={e => { e.preventDefault(); void confirm(); }}>
							<ClassInfo room={action.room} />
							{joining && !action.joined && (needsName ?
								<label className={page.classForm}>Tên hiển thị trong lớp
									<input required maxLength={100} autoComplete="name" value={displayName} onChange={e => setDisplayName(e.target.value)} disabled={saving} />
								</label> : <p>Em sẽ tham gia với tên <strong>{student}</strong>. Thầy cô sẽ thấy tên này trong danh sách lớp.</p>)}
							{!joining && <p>Để tham gia lại, em cần mã lớp còn hiệu lực.</p>}
							{message}
							<div className={page.classActions}>
								<button type="button" className={page.chip} disabled={saving} onClick={close}>{action.joined ? 'Đã hiểu' : joining ? 'Hủy' : 'Ở lại'}</button>
								{!action.joined && <button className={`${page.chip} ${joining ? page.join : page.danger}`} disabled={saving || (joining && !student)}>
									{saving ? 'Đang lưu…' : joining ? 'Tham gia lớp' : 'Rời lớp'}
								</button>}
							</div>
						</form>
					)}
				</>}
			</dialog>
		</main>
	);
}

function SchoolArt() {
	return (
		<svg viewBox="0 0 240 154" width="218" height="140" aria-hidden="true" fill="none">
			<path d="M25 129C7 106 19 80 49 74 69 70 73 31 118 32c39 0 55 45 75 47s41 20 24 50Z" fill="#f0f1ff"/>
			<circle cx="184" cy="43" r="15" fill="#ffdc76"/>
			<ellipse cx="119" cy="133" rx="104" ry="6" fill="#e4e5f8"/>
			<g stroke="#17183a" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round">
			  <path d="M53 128V78h132v50" fill="#ceceff"/>
			  <path d="M51 71h136l8 11H43Z" fill="#8175fa"/>
			  <path d="M120 50V12" /><path d="M120 13c11-6 18 7 29 1v15c-11 5-17-8-29-1Z" fill="#a8dc2c"/>
			  <path d="M84 131V73l36-25 36 25v58Z" fill="white"/>
			  <path d="M76 72 120 40l44 32-6 8-38-27-38 27Z" fill="#4a48e8"/>
			  <path d="M103 131v-23a17 17 0 0 1 34 0v23" fill="#4a48e8"/>
			  <path d="M120 93v37" stroke="#17183a"/>
			  <circle cx="120" cy="74" r="11" fill="#ffe08a"/><path d="M120 68v6l4 2"/>
			  <path d="M62 91h12v13H62zM166 91h12v13h-12zM62 112h12v13H62zM166 112h12v13h-12z" fill="white"/>
			  <path d="M34 131c-15-1-16-23 0-24-1-18 22-19 23 0 16 0 14 24-1 24ZM178 131c-13-2-14-18 1-20 0-17 20-21 24-5 21-3 25 24 5 25Z" fill="#a8dc2c"/>
			  <path d="M23 131h194M50 40v12m-6-6h12M201 70v10m-5-5h10" />
			  <path d="M74 24q5-2 9 4 3-7 10-5M154 47q4-2 6 2 3-5 7-4" stroke="#4a48e8"/>
			</g>
			<circle cx="65" cy="54" r="3.5" fill="#ff8054"/><circle cx="220" cy="87" r="3.5" fill="#4a48e8"/>
		</svg>
	);
}
