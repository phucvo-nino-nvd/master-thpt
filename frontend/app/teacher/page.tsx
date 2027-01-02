'use client';

import { useClerk } from '@clerk/clerk-react';
import Link from 'next/link';
import { Fragment, useEffect, useId, useState, type CSSProperties, type FormEvent, type ReactNode } from 'react';
import { TimezoneSelect, useAccount } from '@/components/account-provider';
import { ChevronUpIcon, LogoutIcon } from '@/components/icons';
import { useLoad } from '@/lib/api';
import { deadlineText, VIETNAM_TIMEZONE } from '@/lib/format';
import { createClass, getClassDashboard, getTeacherClasses, MOCK_ACCOUNT, removeMember, renewInvite, type ClassDashboard, type ClassMember, type TeacherClass } from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';
import { Assignments, type Selection } from './assignments';
import { classroom, fold, type Student } from './sample';
import { Dialog, Face, Icon, fmt } from './ui';
import s from './teacher.module.css';

const nav = [
	['graph', 'Tổng quan', 'home'],
	['folder', 'Giao bài', 'assign'],
	['users', 'Học sinh', 'classes'],
	['book', 'Chuyên đề', 'topics'],
	['layers', 'Nhóm lỗi', 'errors'],
] as const;
const watch = [['watch', 'Cần hỗ trợ', 'care'], ['clock', 'Chưa nộp', 'absent']] as const;
const filters = { all: 'Tất cả', care: 'Cần hỗ trợ', absent: 'Chưa nộp', submitted: 'Đã nộp bài', good: 'Đang tiến bộ' };
type View = 'home' | 'classes' | 'assign' | 'score' | keyof typeof filters;
type Action = View | 'topics' | 'errors' | 'report';
const { className, avgs, cases, categories, dates, findStudents, needs, roster, suggestions, topicStudents, topics, weakOrder, weekly } = classroom;
const latest = weekly.at(-1);
const weekDate = (date: string) => date.split('-').reverse().join('/');
const percent = (value: number | null | undefined) => value == null ? '—' : value + '%';

function Trend({ values, mastery, small = false, labels = dates.slice(-values.length) }: {
	values: (number | null)[]; mastery: boolean; small?: boolean; labels?: string[];
}) {
	const id = useId();
	const points = values.filter(v => v !== null);
	if (!points.length) return <p className={s.subtitle}>Chưa có dữ liệu trong khoảng thời gian này.</p>;
	const min = small ? Math.min(...points) - 2 : Math.min(mastery ? 40 : 5, ...points);
	const max = small ? Math.max(...points) + 1 : Math.max(mastery ? 80 : 8.5, ...points);
	const dx = 100 / Math.max(1, values.length - 1);
	const y = values.map(v => v === null ? null : 100 * (max - v) / (max - min));
	const captions = values.map((v, i) => `${labels[i]} · ${v === null ? 'Chưa có dữ liệu' : mastery ? v + '%' : fmt(v)}`);
	const chart = (
		<svg className={small ? s.spark : undefined} viewBox="0 0 100 100" preserveAspectRatio="none" role="img"
			aria-label={`${mastery ? 'Mức thành thạo' : 'Điểm trung bình'} theo tuần · ${captions.join(', ')}`}>
			<defs>
				<linearGradient id={id} x2="0" y2="1">
					<stop stopColor="var(--blue)" stopOpacity=".21" />
					<stop offset="1" stopColor="var(--blue)" stopOpacity=".01" />
				</linearGradient>
			</defs>
			{y.slice(1).map((h, i) => {
				if (h === null || y[i] === null) return null;
				const path = `M${i * dx} ${y[i]} C${(i + 0.48) * dx} ${y[i]} ${(i + 0.52) * dx} ${h} ${(i + 1) * dx} ${h}`;
				return <g key={i}>
					<path d={`${path}V100H${i * dx}Z`} fill={`url(#${id})`} />
					<path d={path} fill="none" stroke="var(--blue)" strokeWidth="1.7" vectorEffect="non-scaling-stroke" />
				</g>;
			})}
		</svg>
	);
	if (small) return chart;
	return (
		<div className={s.plot}>
			{chart}
			{labels.map((date, i) => {
				const edge = i === 0 ? s.first : i === values.length - 1 ? s.last : '';
				const left = dx * i + '%';
				return (
					<Fragment key={date}>
						{y[i] !== null && <div className={`${s.point} ${edge}`} style={{ left, top: y[i] + '%' }} tabIndex={0} aria-label={captions[i]}>
							<i style={y[i - 1] == null && y[i + 1] == null ? { opacity: 1 } : undefined} /><span>{captions[i]}</span>
						</div>}
						{edge && <span className={`${s.tick} ${edge}`} style={{ left }}>{date}</span>}
					</Fragment>
				);
			})}
		</div>
	);
}

function Shortlist({ students, onOpen, rows, empty }: {
	students?: boolean; onOpen: () => void; empty?: string;
	rows: { id?: string; label: string; note?: string; value: string; fill: number; open: () => void }[];
}) {
	const [expanded, setExpanded] = useState(false);
	return (
		<section>
			<div className={s.between}>
				{students && !rows.length ? <strong>Học sinh cần hỗ trợ</strong> :
					<button className={s.link} onClick={onOpen}>{students ? 'Học sinh cần hỗ trợ' : 'Chuyên đề cần ôn'} <Icon name="right" /></button>}
				<span>{students ? 'Điểm /10' : 'Thành thạo'}</span>
			</div>
			{!rows.length && <small>{empty}</small>}
			{(expanded ? rows : rows.slice(0, 3)).map(row => (
				<button key={row.id ?? row.label} className={s.summaryRow} onClick={row.open} style={{ '--fill': row.fill } as CSSProperties}>
					<span>{row.label}{row.note && <small> · {row.note}</small>}</span><span className={s.num}>{row.value}</span>
				</button>
			))}
			{rows.length > 3 && (
				<button className={s.moreRows} aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
					{expanded ? 'Thu gọn' : `Xem thêm ${rows.length - 3} ${students ? 'học sinh' : 'chuyên đề'}`}
					<Icon name="down" />
				</button>
			)}
		</section>
	);
}

type Detail = { topicId: string } | { memberId: string };

function topicSummary(topic: ClassDashboard['topics'][number]) {
	return topic.answered ? `${Object.keys(topic.mistakes).length}/${topic.answered} em có câu sai` : 'Chưa có câu trả lời đầy đủ';
}

function ErrorGroups({ room, dashboard, onAssign, onClose }: {
	room: TeacherClass; dashboard: ClassDashboard; onAssign: (selection: Selection) => void; onClose: () => void;
}) {
	const week = dashboard.weekly.at(-1)!;
	const questions = dashboard.error_groups ?? [];
	const titles = new Map(room.assignments?.map(a => [a.id, a.title]));
	const names = new Map(dashboard.topics.map(t => [t.id, t.name]));
	const members = new Map(room.students.map(m => [m.id, m.name]));
	return <Dialog title={`Nhóm lỗi · Lớp ${room.name}`} onClose={onClose}>
		<div className={s.stack}>
			<small>Tuần từ {weekDate(week.date)}</small>
			{!questions.length && <p>{week.graded ? 'Chưa ghi nhận câu sai trong tuần này.' : 'Tuần này chưa có bài được chấm.'}</p>}
			{questions.map(({ assignment_id, number, topic_ids, groups }, index) => {
				const total = groups.reduce((sum, g) => sum + g.ids.length, 0);
				return <section className={s.topics} key={`${assignment_id}:${number}`}>
					{questions[index - 1]?.assignment_id !== assignment_id && <h3>{titles.get(assignment_id) ?? 'Phiếu đã giao'}</h3>}
					<div className={s.flex}><span className={s.tag}>Câu {number}</span><h4>{topic_ids.map(id => names.get(id)).join(' · ')}</h4></div>
					{groups.map(({ error_type, name, ids }) => (
						<details key={error_type}>
							<summary className={s.topic}>
								<span className={s.between}>{name}<span className={s.flex}>{ids.length} em <Icon name="down" /></span></span>
								<span className={s.track}><i style={{ width: 100 * ids.length / total + '%' }} /></span>
							</summary>
							{ids.map(id => <div className={s.listRow} key={id}>
								<span className={s.rowname}><Face name={members.get(id) ?? ''} />{members.get(id)}</span>
							</div>)}
							<button className={`${s.btn} ${s.primary}`} onClick={() => onAssign({ topic: topic_ids.length === 1 ? topic_ids[0] : '', ids })}>
								Giao bài cho nhóm {ids.length} học sinh <Icon name="arrow" />
							</button>
						</details>
					))}
				</section>;
			})}
		</div>
	</Dialog>;
}

function SupportDetails({ target, room, dashboard, onAssign, onClose }: {
	target: Detail; room: TeacherClass; dashboard: ClassDashboard; onAssign: (selection: Selection) => void; onClose: () => void;
}) {
	const topic = 'topicId' in target && dashboard.topics.find(t => t.id === target.topicId);
	const member = 'memberId' in target && room.students.find(m => m.id === target.memberId);
	const rows = topic ? room.students.map(m => ({ ...m, result: topic.mistakes?.[m.id] }))
		: member ? dashboard.topics.map(t => ({ id: t.id, name: t.name, result: t.mistakes?.[member.id] })) : [];
	const mistakes = rows.filter(row => row.result).sort((a, b) => b.result.wrong - a.result.wrong);
	const titles = new Map(room.assignments?.map(a => [a.id, a.title]));
	return <Dialog title={topic ? topic.name : member ? member.name : 'Chi tiết'} onClose={onClose}>
		<div className={s.stack}>
			<div className={s.tip}>
				<small>Lớp {room.name} · Tuần từ {weekDate(dashboard.weekly.at(-1)!.date)}</small>
				{topic && <h3>{topicSummary(topic)}</h3>}
				{member && <h3>Mức thành thạo {percent(dashboard.students[member.id]?.mastery)}</h3>}
			</div>
			{!!mistakes.length && <div>
				<h3>{topic ? 'Học sinh có câu sai' : 'Chuyên đề cần ôn'}</h3>
				{mistakes.map(({ id, name, result }) => (
					<div className={s.listRow} key={id}>
						<div>
							<h4>{name}</h4>
							{result.assignments.map(key => <p key={key}><small>{titles.get(key) ?? 'Phiếu đã giao'}</small></p>)}
						</div>
						<span className={s.tag}>Sai {result.wrong}/{result.total} câu</span>
					</div>
				))}
			</div>}
			{member && !mistakes.length && <p>Chưa ghi nhận câu sai theo chuyên đề trong tuần này.</p>}
			{topic && !!mistakes.length && (
				<button className={`${s.btn} ${s.primary}`} onClick={() => onAssign({ topic: topic.id, ids: mistakes.map(m => m.id) })}>
					Giao bài cho nhóm {mistakes.length} học sinh <Icon name="arrow" />
				</button>
			)}
		</div>
	</Dialog>;
}

type ClassAction = 'create' | 'invite' | ClassMember;

function ClassDialog({ action, room, onSave, onClose }: {
	action: ClassAction; room?: TeacherClass; onSave: (updated: TeacherClass) => void; onClose: () => void;
}) {
	const { name: teacher } = useAccount();
	const [confirm, setConfirm] = useState(false);
	const [busy, setBusy] = useState(false);
	const [error, setError] = useState('');
	const [notice, setNotice] = useState('');
	const member = typeof action === 'object' ? action : null;
	const title = action === 'create' ? 'Tạo lớp mới' : member ? (confirm ? 'Xóa học sinh khỏi lớp?' : 'Hồ sơ học sinh')
		: confirm ? 'Tạo lại mã lớp?' : `Mời học sinh vào lớp ${room?.name}`;
	const link = room ? `${window.location.origin}/classes?code=${room.invite_code}` : '';

	async function submit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		if (busy || (action !== 'create' && !confirm)) return;
		const data = new FormData(event.currentTarget);
		setBusy(true);
		setError('');
		try {
			if (action === 'create') {
				const name = String(data.get('name')).trim().replace(/^lớp\s+/i, '');
				const display = String(data.get('teacher') ?? teacher).trim().slice(0, 100);
				if (!name || !display) throw new Error('Vui lòng điền đủ thông tin lớp.');
				onSave(await createClass(name, Number(data.get('grade')), display));
			} else if (room && member) {
				await removeMember(room.id, member.id);
				onSave({ ...room, students: room.students.filter(student => student.id !== member.id) });
			} else if (room) {
				onSave({ ...room, ...await renewInvite(room.id) });
				setConfirm(false);
				setNotice('Đã tạo mã lớp và liên kết mới.');
			}
		} catch (err) {
			setError(getApiErrorMessage(err, 'Chưa cập nhật được lớp. Bạn thử lại nhé.'));
		} finally {
			setBusy(false);
		}
	}

	async function copy(value: string) {
		try {
			await navigator.clipboard.writeText(value);
			setNotice(value === link ? 'Đã sao chép liên kết mời.' : 'Đã sao chép mã lớp.');
		} catch {
			setNotice('Hãy chọn và sao chép thủ công mã lớp hoặc liên kết.');
		}
	}

	return (
		<Dialog title={title} onClose={() => { if (!busy) onClose(); }}>
			<form className={`${s.stack} ${s.classForm}`} onSubmit={submit}>
				{action === 'create' ? <>
					<label className={s.formLabel}>Tên lớp<input name="name" placeholder="Ví dụ 12A3" maxLength={40} autoFocus required /></label>
					<label className={s.formLabel}>Khối<select name="grade" defaultValue={12}>
						{[10, 11, 12].map(grade => <option key={grade} value={grade}>Khối {grade}</option>)}
					</select></label>
					{teacher === 'bạn' && <label className={s.formLabel}>Tên giáo viên<input name="teacher" maxLength={100} required /></label>}
					<p>Sau khi tạo lớp, bạn sẽ nhận được mã lớp và liên kết để mời học sinh.</p>
				</> : member ? <>
					<div className={s.flex}><Face name={member.name} large /><div><h3>{member.name}</h3><small>Lớp {room?.name}</small></div></div>
					{confirm ? <p>Học sinh sẽ rời danh sách lớp. Lịch sử làm bài của em vẫn được giữ lại.</p> :
						<button className={`${s.link} ${s.danger}`} type="button" onClick={() => setConfirm(true)}><Icon name="bin" /> Xóa khỏi lớp</button>}
				</> : confirm ? (
					<p>Mã <b>{room?.invite_code}</b> và liên kết mời hiện tại sẽ hết hiệu lực. Các học sinh đã tham gia vẫn ở trong lớp.</p>
				) : room && <>
					<p>Gửi mã lớp hoặc liên kết mời cho học sinh. Các em có thể tự tham gia sau khi đăng nhập.</p>
					<div className={`${s.between} ${s.inviteCode}`}>
						<div>Mã lớp<strong>{room.invite_code}</strong></div>
						<button className={s.btn} type="button" onClick={() => copy(room.invite_code)}><Icon name="copy" /> Sao chép</button>
					</div>
					<div className={s.formLabel}>Liên kết mời
						<div className={s.flex}>
							<input aria-label="Liên kết mời" readOnly value={link} onFocus={e => e.target.select()} />
							<button type="button" aria-label="Sao chép liên kết mời" className={s.iconbtn} onClick={() => copy(link)}><Icon name="copy" /></button>
						</div>
					</div>
					<button className={s.link} type="button" onClick={() => { setConfirm(true); setNotice(''); }}><Icon name="refresh" /> Tạo lại mã lớp</button>
				</>}
				{notice && <small role="status">{notice}</small>}
				{error && <span role="alert" className={s.err}>{error}</span>}
				{(action === 'create' || confirm) && <div className={s.editActions}>
					<button type="button" disabled={busy} className={s.btn} onClick={() => { setError(''); if (confirm) setConfirm(false); else onClose(); }}>Hủy</button>
					<button type="submit" disabled={busy} className={`${s.btn} ${member ? s.deleteMember : s.primary}`}>
						{busy ? 'Đang lưu…' : member ? 'Xóa khỏi lớp' : confirm ? 'Tạo mã mới' : 'Tạo lớp'}
					</button>
				</div>}
			</form>
		</Dialog>
	);
}

function ClassEmpty({ first, onClick }: { first: boolean; onClick: () => void }) {
	return <section className={s.classEmpty}>
		<svg width="162" height="106" viewBox="0 0 162 106" fill="none" aria-hidden="true">
			<ellipse cx="81" cy="94" rx="69" ry="7" fill="#edf3f9" />
			<g transform="rotate(-10 59 50)"><rect x="16" y="21" width="79" height="64" rx="8" fill="#e9f4ff" stroke="#c2ddf7" strokeWidth="1.5" /><path d="M26 37h51m-51 13h41m-41 10h33" stroke="#b2d7fc" strokeWidth="5" strokeLinecap="round" /></g>
			<g transform="rotate(6 85 52)"><rect x="48" y="17" width="83" height="71" rx="9" fill="#fff" stroke="#9ecaf3" strokeWidth="1.5" /><circle cx="89" cy="42" r="12" fill="#83bbf4" /><path d="M67 72a22 16 0 0 1 44 0" fill="#83bbf4" /></g>
			<circle cx="125" cy="74" r="18" fill="#0788ef" stroke="white" strokeWidth="3" /><path d="M125 67v14m-7-7h14" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" /><path d="M137 7v11m-5.5-5.5h11M32 8v8m-4-4h8" stroke="#7ab9f4" strokeWidth="2" strokeLinecap="round" />
		</svg>
		<h2>{first ? 'Tạo lớp học đầu tiên' : 'Lớp chưa có học sinh'}</h2>
		<p>{first ? 'Tạo lớp để mời học sinh và quản lý danh sách lớp.' : 'Chia sẻ mã lớp hoặc liên kết mời để học sinh tham gia lớp của bạn.'}</p>
		<button className={`${s.btn} ${s.primary}`} onClick={onClick}><Icon name={first ? 'plus' : 'invite'} />{first ? 'Tạo lớp mới' : 'Mời học sinh'}</button>
	</section>;
}

function Students({ view, onOpen, onFilter, room, dashboard, support, onManage, onBack, timeZone, children }: {
	view: Exclude<View, 'home' | 'classes' | 'assign'>; onOpen: (student: Student | ClassMember) => void; onFilter: (filter: keyof typeof filters) => void;
	room?: TeacherClass; dashboard?: ClassDashboard; onManage: (action: ClassAction) => void;
	support: ClassMember[]; onBack: () => void; timeZone: string; children: ReactNode;
}) {
	const filter = view === 'score' ? 'all' : view;
	const [query, setQuery] = useState('');
	const [index, setPage] = useState(0);
	const results = findStudents(query).filter(student => filter === 'all' || filter === student.flag || (filter === 'submitted' && student.score !== null));
	if (view === 'score') results.sort((a, b) => (a.score ?? 11) - (b.score ?? 11));
	const missing = room && view === 'absent' ? dashboard?.missing_assignments ?? {} : null;
	const members = missing ? room?.students.filter(m => missing[m.id]?.length)
		: room && view === 'care' ? support : room?.students;
	const tracking = room && (view === 'care' || view === 'absent');
	const waiting = tracking && !dashboard;
	const list = members ? members.filter(student => fold(student.name).includes(fold(query.trim()))) : results;
	const size = 6;
	const pages = Math.max(1, Math.ceil(list.length / size));
	const page = Math.min(index, pages - 1);
	const start = page * size;
	const shown = list.slice(start, start + size);

	return (
		<main className={s.page}>
			<section className={s.tableCard}>
				{room && <button className={`${s.link} ${s.classBack}`} onClick={onBack}><Icon name="left" /> Danh sách lớp</button>}
				{children}
				{dashboard && !missing && <small>Tuần từ {weekDate(dashboard.weekly.at(-1)!.date)}{view === 'care' && ' · Mức thành thạo dưới 60%'}</small>}
				<div className={s.panelhead}>
					<div className={s.flex}>
						<h1>{tracking ? `${filters[view]} · Lớp` : 'Học sinh lớp'} {room?.name ?? className}</h1>
						{!waiting && <span className={s.tag}>{members?.length ?? list.length}</span>}
					</div>
					{room && !!room.students.length && <button className={`${s.btn} ${s.primary}`} onClick={() => onManage('invite')}><Icon name="invite" />Mời học sinh</button>}
				</div>
				{room && !room.students.length ? <ClassEmpty first={false} onClick={() => onManage('invite')} /> : !waiting && <>
					<div className={`${s.flex} ${s.inputs}`}>
						<label className={s.search}>
							<Icon name="search" />
							<input type="search" placeholder="Tìm học sinh" aria-label="Tìm học sinh" value={query} onChange={e => { setQuery(e.target.value); setPage(0); }} />
						</label>
						{!room && <div className={s.select}>
							<select value={filter} aria-label="Lọc học sinh" onChange={e => { onFilter(e.target.value as keyof typeof filters); setPage(0); }}>
								{Object.entries(filters).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
							</select>
							<Icon name="down" />
						</div>}
					</div>
				{missing && room ? <div className={s.classList}>
					{shown.map(student => (
						<details key={student.id}>
							<summary className={s.listRow}>
								<span className={s.rowname}><Face name={student.name} />{student.name}</span>
								<span className={s.tag}>{missing[student.id].length} phiếu</span><Icon name="down" />
							</summary>
							{room.assignments?.filter(work => missing[student.id].includes(work.id)).map(work => (
								<div className={s.listRow} key={work.id}>
									<strong>{work.title}</strong>
									<small>{work.deadline ? `${Date.parse(work.deadline) <= Date.now() ? 'Quá hạn' : 'Hạn nộp'} ${deadlineText(work.deadline, timeZone)}` : 'Không có hạn nộp'}</small>
								</div>
							))}
						</details>
					))}
					{!shown.length && <p className={s.empty}>{query.trim() ? 'Không tìm thấy học sinh phù hợp.'
						: room.assignments?.length ? 'Không có học sinh nào còn thiếu bài.' : 'Lớp chưa được giao bài.'}</p>}
				</div> : <div className={`${s.scroll} ${s.studentTable}`}>
					<table aria-label="Kết quả từng học sinh">
						<thead><tr>
							<th>Họ và tên</th><th>Điểm<span className={s.miniLabel}>{room ? ' TB tuần' : ' gần nhất'}</span></th><th>Thành thạo</th>
							<th className={s.optional}>Cần ôn nhất</th><th className={s.narrowHide}>Trạng thái</th><th aria-label="Chi tiết" />
						</tr></thead>
						<tbody>
							{shown.map(student => 'score' in student ? (
								<tr key={student.id}>
									<td><button className={s.rowname} onClick={() => onOpen(student)}><Face name={student.name} />{student.name}</button></td>
									<td className={s.num}>{fmt(student.score)}</td>
									<td><div className={s.flex}>{student.mastery}%<div className={`${s.track} ${s.miniTrack}`}><i style={{ width: student.mastery + '%' }} /></div></div></td>
									<td className={s.optional}>{topics[student.weak]}</td>
									<td className={s.narrowHide}><span className={s.tag}>{filters[student.flag]}</span></td>
									<td><button className={s.fwd} onClick={() => onOpen(student)} aria-label={`Chi tiết ${student.name}`}><Icon name="right" /></button></td>
								</tr>
							) : (
								<tr key={student.id}>
									<td><button className={s.rowname} disabled={!dashboard} onClick={() => onOpen(student)}><Face name={student.name} />{student.name}</button></td>
									<td className={s.num}>{fmt(dashboard?.students[student.id]?.score ?? null)}</td>
									<td>{percent(dashboard?.students[student.id]?.mastery)}</td><td className={s.optional}>—</td>
									<td className={s.narrowHide}><span className={s.tag}>Đã tham gia</span></td>
									<td><button className={s.fwd} onClick={() => onManage(student)} aria-label={`Quản lý ${student.name}`}><Icon name="more" /></button></td>
								</tr>
							))}
							{!shown.length && <tr><td className={s.empty} colSpan={6}>{view === 'care' && !query.trim()
								? 'Tuần này chưa ghi nhận học sinh cần hỗ trợ.' : 'Không tìm thấy học sinh phù hợp.'}</td></tr>}
						</tbody>
					</table>
				</div>}
				<div className={`${s.pag} ${s.between}`}>
					<span>{shown.length ? start + 1 : 0}–{start + shown.length} trong {list.length} học sinh</span>
					<div className={s.flex}>
						<button disabled={!page} className={s.iconbtn} onClick={() => setPage(page - 1)} aria-label="Trang trước"><Icon name="left" /></button>
						{page + 1} / {pages}
						<button disabled={page + 1 >= pages} className={s.iconbtn} onClick={() => setPage(page + 1)} aria-label="Trang sau"><Icon name="right" /></button>
					</div>
				</div>
				</>}
			</section>
		</main>
	);
}

export default function TeacherPage() {
	const { signOut } = useClerk();
	const { name: teacher, account } = useAccount();
	const timeZone = account.settings.timezone ?? VIETNAM_TIMEZONE;
	const [page, setPage] = useState<{ view: View; selection?: Selection; chooseClass?: boolean }>({ view: latest ? 'home' : 'classes' });
	const { view } = page;
	const tracking = view === 'care' || view === 'absent';
	const showClasses = view === 'classes' || page.chooseClass;
	const [version, setVersion] = useState(0);
	const { data: classes, setData: setClasses, loading, refreshing, error } = useLoad(getTeacherClasses, [], [version]);
	const [classId, setClassId] = useState('');
	const room = classes.find(c => c.id === classId) ?? classes[0];
	const [action, setAction] = useState<ClassAction | null>(null);
	const [unsaved, setUnsaved] = useState(false);
	const [weeks, setWeeks] = useState(6);
	const [week, setWeek] = useState('');
	const [mastery, setMastery] = useState(false);
	const [dialog, setDialog] = useState<{ title: string; body: ReactNode } | Detail | 'topics' | 'errors' | 'report' | null>(null);
	const emptyRoom = room && !room.students.length;
	const roomId = !MOCK_ACCOUNT && !emptyRoom ? room?.id : undefined;
	const report = useLoad(async () => roomId ? { week, timeZone, data: await getClassDashboard(roomId, week || undefined) } : null,
		null, [roomId, week, timeZone, version]);
	const dashboard = !report.loading && !report.error && report.data?.week === week
		&& report.data.timeZone === timeZone && report.data.data.class_id === roomId
		? report.data.data : undefined;
	const summary = dashboard?.weekly.at(-1);
	const current = room ? summary : latest;
	const period = (dashboard?.weekly ?? weekly).slice(-weeks);
	const classTopics = dashboard?.topics ?? [];
	const reviewTopics = classTopics.filter(t => t.answered && Object.keys(t.mistakes).length);
	const support = dashboard ? room.students.filter(student => {
		const level = dashboard.students[student.id]?.mastery;
		return level != null && level < 60;
	}).sort((a, b) => (dashboard.students[a.id].score ?? 11) - (dashboard.students[b.id].score ?? 11)) : [];
	const retry = (message: string) => <div className={`${s.between} ${s.loadError}`}>
		<p role="alert">{message}</p><button type="button" className={s.btn} onClick={() => setVersion(v => v + 1)}>Thử lại</button>
	</div>;
	const classStatus = loading ? <p role="status">Đang tải danh sách lớp…</p> : error
		? retry(room ? 'Chưa cập nhật được danh sách lớp. Đang hiển thị danh sách đã tải trước đó.' : 'Không tải được danh sách lớp.')
		: null;
	const reportStatus = roomId && !dashboard && (report.error ? retry(`Không tải được kết quả lớp ${room.name}.`) :
		<p role="status">Đang tải kết quả lớp…</p>);

	useEffect(() => {
		if (room && !classId) setClassId(room.id);
	}, [room, classId]);

	useEffect(() => {
		if (action || unsaved) return;
		const reload = () => setVersion(v => v + 1);
		window.addEventListener('focus', reload);
		return () => window.removeEventListener('focus', reload);
	}, [action, unsaved]);

	function selectClass(id: string) {
		setClassId(id);
		setPage({ view: (view === 'home' || tracking) && !action ? view : 'all' });
		if (tracking) setVersion(v => v + 1);
		setDialog(null);
	}

	function saveClass(updated: TeacherClass) {
		if (action === 'create') {
			setClasses([updated, ...classes]);
			selectClass(updated.id);
			setAction('invite');
		} else {
			setClasses(classes.map(c => c.id === updated.id ? updated : c));
			if (typeof action === 'object') setVersion(v => v + 1);
			if (action !== 'invite') setAction(null);
		}
	}

	const picker = (
		<div className={`${s.flex} ${s.classPicker}`}>
			{room && <details key={room.id}
				onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false; }}
				onKeyDown={e => {
					if (e.key === 'Escape') {
						e.currentTarget.open = false;
						e.currentTarget.querySelector('summary')?.focus();
					}
				}}>
				<summary className={s.flex}><Icon name="school" /><span>Lớp {room.name}</span><Icon name="chevrons" /></summary>
				<div className={s.classMenu} onClick={e => { e.currentTarget.closest('details')?.removeAttribute('open'); }}>
					<small>Lớp của bạn</small>
					{classes.map(c => <button key={c.id} className={s.flex} aria-pressed={room.id === c.id}
						disabled={unsaved} onClick={() => view === 'assign' ? setClassId(c.id) : selectClass(c.id)}>
						{room.id === c.id && <Icon name="check" />}<span>{c.name}</span><small>{c.students.length} học sinh</small>
					</button>)}
					<button className={s.flex} disabled={unsaved} onClick={() => setAction('create')}><Icon name="plus" /> Tạo lớp mới</button>
				</div>
			</details>}
			<button title="Tạo lớp mới" aria-label="Tạo lớp mới" className={room ? s.iconbtn : s.btn}
				disabled={unsaved || loading} onClick={() => setAction('create')}><Icon name="plus" />{!room && 'Tạo lớp mới'}</button>
		</div>
	);

	function open(title: string, body: ReactNode) {
		setDialog({ title, body });
	}

	function history(student: Student) {
		open('Lịch sử làm bài', <div className={s.stack}>
			<div className={s.flex}><Face name={student.name} /><h3>{student.name}</h3></div>
			<table>
				<thead><tr><th>Bài ôn tập</th><th>Điểm</th><th>Thành thạo</th></tr></thead>
				<tbody>{dates.map((date, i) => (
					<tr key={date}><td>{date}</td><td>{student.marks[i] == null ? 'Chưa nộp' : fmt(student.marks[i])}</td><td>{student.history[i]}%</td></tr>
				)).reverse()}</tbody>
			</table>
		</div>);
	}

	function topicBars(values: number[], order: number[]) {
		return <div className={s.topics}>{order.map(t => (
			<button key={t} className={s.topic} onClick={() => topic(t)}>
				<span className={s.between}>{topics[t]}<span className={s.num}>{values[t]}%</span></span>
				<span className={s.track}><i style={{ width: values[t] + '%' }} /></span>
			</button>
		))}</div>;
	}

	function profile(student: Student) {
		const { name, mastery, score, weak, skills, marks } = student;
		open('Hồ sơ học sinh', <div className={s.stack}>
			<div className={s.personBanner}>
				<Face name={name} large /><h2>{name}</h2><small>Lớp {className} · {marks.filter(v => v !== null).length}/{dates.length} bài đã nộp</small>
			</div>
			<div className={s.duo}>
				<div><small>Điểm gần nhất</small><div className={s.num}>{fmt(score)}<small>/10</small></div></div>
				<div><small>Thành thạo</small><div className={s.num}>{mastery}%</div></div>
			</div>
			<section>
				<div className={s.progressHead}><h4>Tiến bộ sau 6 tuần</h4><span className={s.tag}>+{mastery - student.history[0]} điểm phần trăm</span></div>
				<Trend values={student.history} mastery small />
				<div className={s.between}><small>{dates[0]} · {student.history[0]}%</small><small>{latest?.date} · {mastery}%</small></div>
			</section>
			<div className={s.tip}>
				<div className={s.between}><small>Cần ôn nhất</small><b>{skills[weak]}%</b></div>
				<h3>{topics[weak]}</h3><p>{suggestions[weak]}</p>
			</div>
			<button className={s.btn} onClick={() => history(student)}><Icon name="clock" /> Xem lịch sử làm bài <Icon name="right" /></button>
			<h3>Mức thành thạo</h3>
			{topicBars(skills, topics.map((_, i) => i))}
		</div>);
	}

	function students(list: Student[], t: number) {
		return <div>{list.map(student => (
			<button className={s.listRow} key={student.id} onClick={() => profile(student)}>
				<span className={s.rowname}><Face name={student.name} />{student.name}</span>
				<span className={s.tag}>{student.skills[t]}%</span><Icon name="right" />
			</button>
		))}</div>;
	}

	function topic(t: number) {
		const list = topicStudents(t);
		open(topics[t], <div className={s.stack}>
			<div className={s.tip}>
				<div className={s.between}><b>Trung bình lớp</b><span>{avgs[t]}%</span></div>
				<div className={s.track}><i style={{ width: avgs[t] + '%' }} /></div>
				<p>{suggestions[t]}</p>
			</div>
			<h3>{list.length} học sinh dưới 65%</h3>
			{students(list, t)}
		</div>);
	}

	function group(q: typeof cases[number], index: number) {
		const { ids, quote, tip, guide } = q.groups[index];
		open(`${categories[index]} · ${ids.length} học sinh`, <div className={s.stack}>
			<div className={s.tip}><small>Câu {q.num} · {topics[q.topic]}</small><h3>{tip}</h3><p>{guide}</p></div>
			<div><h4>Lời kể của {roster[ids[0]].name}</h4><blockquote>“{quote}”</blockquote></div>
			{students(ids.map(id => roster[id]), q.topic)}
			<small>% thể hiện mức thành thạo chuyên đề của từng em.</small>
			<button className={`${s.btn} ${s.primary}`} onClick={() => navigate('assign', { topic: topics[q.topic], ids: ids.map(String) })}>
				Giao bài cho nhóm {ids.length} học sinh <Icon name="arrow" />
			</button>
		</div>);
	}

	function navigate(action: Action, selection?: Selection, chooseClass = false) {
		if (dashboard && (action === 'topics' || action === 'errors' || action === 'report')) return setDialog(action);
		if (action === 'topics') return open('Mức thành thạo theo chuyên đề', topicBars(avgs, weakOrder));
		if (action === 'errors') {
			if (!latest) return;
			return open(`Nhóm lỗi · Bài ngày ${latest.date}`, <div className={s.stack}>{cases.map(q => {
				const total = q.groups.reduce((sum, g) => sum + g.ids.length, 0);
				return (
					<section className={s.grid} key={q.num}>
						<div className={s.flex}><span className={s.tag}>Câu {q.num}</span><h3>{topics[q.topic]}</h3></div>
						{q.groups.map(({ ids }, i) => (
							<button key={i} className={s.topic} onClick={() => group(q, i)}>
								<span className={s.between}>{categories[i]}<span>{ids.length} em</span></span>
								<span className={s.track}><i style={{ width: 100 * ids.length / total + '%' }} /></span>
							</button>
						))}
					</section>
				);
			})}</div>);
		}
		if (action === 'report') {
			if (!latest) return;
			return open(`Báo cáo lớp ${className}`, <div className={s.stack}>
				<div className={s.tip}>
					<h3>Toán 12 · {weeks} tuần gần nhất</h3>
					<p>Điểm trung bình tăng từ {fmt(period[0].score)} lên {fmt(latest.score)}. Có {needs.length} em đã nộp bài nhưng mức thành thạo dưới 60%.</p>
				</div>
				<table>
					<thead><tr><th>Ngày</th><th>Đã nộp</th><th>Điểm</th><th>Thành thạo</th></tr></thead>
					<tbody>{weekly.slice(-weeks).map(w => <tr key={w.date}><td>{w.date}</td><td>{w.submitted}/{roster.length}</td><td>{fmt(w.score)}</td><td>{w.mastery}%</td></tr>)}</tbody>
				</table>
				<button className={s.link} onClick={() => topic(weakOrder[0])}>Cần ôn nhất · {topics[weakOrder[0]]} <Icon name="right" /></button>
			</div>);
		}
		if (unsaved && !window.confirm('Rời trình soạn đề và bỏ thay đổi chưa lưu?')) return;
		if (chooseClass || action === 'classes' || action === 'all' || action === 'home' || action === 'assign') setVersion(v => v + 1);
		setDialog(null);
		setPage({ view: action === 'classes' && latest && !room ? 'all' : action, selection, chooseClass });
		window.scrollTo(0, 0);
	}

	function menu(title: string, items: typeof nav | typeof watch) {
		return (
			<nav className={s.navlist} aria-label={title}>
				{items === nav && !className ? picker : <div className={s.navtitle}>{title}</div>}
				{items.map(([icon, label, action]) => {
					const active = view === action || (action === 'classes' && ['all', 'score', 'submitted', 'good'].includes(view));
					return <button key={action} aria-label={label} title={label} aria-current={active ? 'page' : undefined}
						disabled={!latest && (action === 'topics' || action === 'errors') && !dashboard}
						className={`${s.navbtn} ${active ? s.active : ''}`} onClick={() => navigate(action, undefined, items === watch && !latest)}>
						<Icon name={icon} /><span>{label}</span>
					</button>;
				})}
			</nav>
		);
	}

	return (
		<div className={s.root}>
			<header className={`${s.between} ${s.tools}`}>
				<div className={s.flex}><img src="/favicon.svg" width="27" height="27" alt="" /><strong>MASTER THPT</strong>{className && <span className={s.tag}>Lớp mẫu</span>}</div>
				{!className && picker}
			</header>
			<div className={s.frame}>
				<div className={s.shell}>
					<aside>
						{menu(className ? `Lớp ${className}` : 'Lớp học', nav)}
						{menu('Theo dõi', watch)}
						<details key={view} className={s.teacher}
							onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false; }}
							onKeyDown={e => {
								if (e.key === 'Escape') {
									e.currentTarget.open = false;
									e.currentTarget.querySelector('summary')?.focus();
								}
							}}>
							<summary className={s.flex} aria-label={`Tài khoản ${teacher}`}>
								<Face name={teacher} />
								<span><strong>{teacher}</strong><small>Giáo viên</small></span>
								<ChevronUpIcon />
							</summary>
							<div className={s.accountMenu}>
								<label htmlFor="timezone">Khu vực và múi giờ</label>
								<div className={s.select}>
									<TimezoneSelect />
									<Icon name="down" />
								</div>
								{MOCK_ACCOUNT ? <Link href="/today" className={s.btn}><Icon name="left" /> Về trang học</Link> :
									<button type="button" className={s.btn} onClick={() => signOut({ redirectUrl: '/onboarding' })}>
										<LogoutIcon size={16} /> Đăng xuất
									</button>}
							</div>
						</details>
					</aside>
					{view !== 'assign' && !latest && !room && (
						<main className={s.page}>
							{classStatus || <ClassEmpty first onClick={() => setAction('create')} />}
						</main>
					)}
					{showClasses && !!classes.length && (
						<main className={s.page}>
							<div className={s.heading}>
								<h1>{tracking ? filters[view] : 'Danh sách lớp'}</h1>
								<button className={`${s.btn} ${s.primary}`} onClick={() => setAction('create')}><Icon name="plus" /> Tạo lớp mới</button>
							</div>
							{classStatus || (refreshing && <small role="status">Đang cập nhật danh sách lớp…</small>)}
							<section className={s.classList} aria-label="Chọn lớp để xem học sinh">
								{classes.map(c => (
									<button key={c.id} className={s.workItem} onClick={() => selectClass(c.id)}>
										<strong className={s.flex}><Icon name="school" />Lớp {c.name}</strong>
										<span>Khối {c.grade}</span>
										<span>{tracking && 'Sĩ số '}{c.students.length} học sinh</span>
										<Icon name="right" />
									</button>
								))}
							</section>
						</main>
					)}
					{view === 'home' && (room || latest) && (
						<main className={s.page}>
							<div className={s.heading}>
								<div>
									<h1>Tổng quan lớp {room?.name ?? className}</h1>
									<p className={s.subtitle}>{room ? `Toán ${room.grade} · ${room.students.length} học sinh` : `Toán · Bài gần nhất ngày ${latest?.date}`}
										{summary && ` · Tuần từ ${weekDate(summary.date)}`}</p>
								</div>
								<div className={`${s.flex} ${s.wrap}`}>
									{week && <button className={s.link} onClick={() => setWeek('')}>Tuần này</button>}
									<div className={s.select}>
										<select aria-label="Thời gian hiển thị" value={weeks} onChange={e => setWeeks(Number(e.target.value))}>
											<option value="6">6 tuần qua</option><option value="4">4 tuần qua</option>
										</select>
										<Icon name="down" />
									</div>
									{room && !emptyRoom && <button className={`${s.btn} ${s.primary}`} onClick={() => setAction('invite')}><Icon name="invite" />Mời học sinh</button>}
								</div>
							</div>
							{classStatus || reportStatus}
							{emptyRoom && <ClassEmpty first={false} onClick={() => setAction('invite')} />}
							{current && <>
								<div className={s.tabline}>
									<div className={s.group}>
										<button aria-pressed={!mastery} onClick={() => setMastery(false)}>Điểm số</button>
										<button aria-pressed={mastery} onClick={() => setMastery(true)}>Thành thạo</button>
									</div>
									<button className={s.btn} onClick={() => navigate('report')}>Xem báo cáo <Icon name="right" /></button>
								</div>
								<div className={s.stats}>
									<button className={s.reading} onClick={() => navigate(mastery ? 'topics' : room ? 'all' : 'score')}>
										<span className={s.metricLabel}>{mastery ? 'Thành thạo' : 'Điểm trung bình'}</span>
										<span className={s.num}>{mastery ? percent(current.mastery) : fmt(current.score)}{!mastery && current.score !== null && <small>/10</small>}</span>
									</button>
									{'graded' in current ? <button className={s.reading} onClick={() => navigate('report')}>
										<span className={s.metricLabel}>Bài có điểm</span><span className={s.num}>{current.graded || '—'}</span>
									</button> : <button className={s.reading} onClick={() => navigate('submitted')}>
										<span className={s.metricLabel}>Đã nộp bài</span><span className={s.num}>{current.submitted}<small>/{roster.length}</small></span>
									</button>}
									<button className={s.reading} onClick={() => navigate('care')} disabled={!!room && !support.length}>
										<span className={s.metricLabel}>Cần hỗ trợ</span><span className={s.num}>{current.mastery === null ? '—' : room ? support.length : needs.length}</span>
									</button>
								</div>
								<Trend values={period.map(w => mastery ? w.mastery : w.score)} mastery={mastery}
									labels={period.map(w => dashboard ? weekDate(w.date).slice(0, 5) : w.date)} />
								{dashboard ? <div className={s.shortlists} key={room.id + week}>
									<Shortlist onOpen={() => navigate('topics')}
										empty={classTopics.some(t => t.answered) ? 'Không có câu sai trong các câu đã trả lời đủ.' : 'Chưa đủ dữ liệu để gợi ý chuyên đề tuần này.'}
										rows={reviewTopics.map(t => ({
											id: t.id, label: t.name, note: topicSummary(t), value: percent(t.mastery), fill: (t.mastery ?? 0) / 100,
											open: () => setDialog({ topicId: t.id }),
										}))} />
									<Shortlist students onOpen={() => navigate('care')}
										empty={current.mastery === null ? 'Chưa có dữ liệu thành thạo tuần này.' : 'Không có học sinh dưới 60% thành thạo.'}
										rows={support.map(student => {
											const mark = dashboard.students[student.id].score;
											return { id: student.id, label: student.name, value: fmt(mark), fill: (mark ?? 0) / 10,
												open: () => setDialog({ memberId: student.id }) };
										})} />
								</div> : <div className={s.shortlists}>
									<Shortlist onOpen={() => navigate('topics')}
										rows={weakOrder.map(t => ({ label: topics[t], value: avgs[t] + '%', fill: avgs[t] / 100, open: () => topic(t) }))} />
									<Shortlist students onOpen={() => navigate('care')}
										rows={needs.map(student => ({ label: student.name, value: fmt(student.score), fill: student.score! / 10, open: () => profile(student) }))} />
								</div>}
							</>}
							{room && <button className={s.link} onClick={() => navigate('all')}>Danh sách học sinh <Icon name="arrow" /></button>}
						</main>
					)}
					{!showClasses && view !== 'home' && view !== 'assign' && (room || latest) &&
						<Students key={room ? room.id + view : undefined} view={view} onFilter={view => setPage({ view })} room={room}
							onOpen={student => 'score' in student ? profile(student) : setDialog({ memberId: student.id })}
							dashboard={dashboard} support={support} onManage={setAction} timeZone={timeZone}
							onBack={() => navigate(tracking ? view : 'classes', undefined, tracking)}>{classStatus || reportStatus}</Students>}
					<Assignments request={view === 'assign' ? page : undefined} onDirty={setUnsaved} classes={classes} timeZone={timeZone}
						classStatus={classStatus} groupStatus={reportStatus} week={summary && weekDate(summary.date)} errorGroups={dashboard?.error_groups ?? []}
						groups={dashboard ? [
							{ id: 'care', name: 'Cần hỗ trợ', ids: support.map(m => m.id) },
							...reviewTopics.map(t => ({ id: t.id, name: t.name, ids: Object.keys(t.mistakes) })),
						] : []}
						room={room} onRoomChange={setClassId} onAssigned={(id, work) => setClasses(classes.map(c =>
							c.id === id ? { ...c, assignments: [work, ...(c.assignments ?? [])] } : c))} />
				</div>
			</div>
			{action && <ClassDialog key={typeof action === 'string' ? action : action.id} action={action} room={room} onSave={saveClass}
				onClose={() => { if (action === 'invite') setVersion(v => v + 1); setAction(null); }} />}
			{dialog === 'errors' && dashboard && <ErrorGroups room={room} dashboard={dashboard}
				onAssign={selection => navigate('assign', selection)} onClose={() => setDialog(null)} />}
			{dialog === 'topics' && dashboard && <Dialog title="Mức thành thạo theo chuyên đề" onClose={() => setDialog(null)}>
				<div className={s.topics}>
					{classTopics.map(t => <button key={t.id} className={s.topic} onClick={() => setDialog({ topicId: t.id })}>
						<span className={s.between}>{t.name}<span className={s.num}>{percent(t.mastery)}</span></span>
						{t.mastery !== null && <span className={s.track}><i style={{ width: t.mastery + '%' }} /></span>}
						<small>{topicSummary(t)}</small>
					</button>)}
					{!classTopics.length && <p>Chưa có dữ liệu chuyên đề trong tuần này.</p>}
				</div>
			</Dialog>}
			{dialog === 'report' && dashboard && <Dialog title={`Báo cáo lớp ${room.name}`} onClose={() => setDialog(null)}>
				<div className={s.stack}>
					<small>Chọn ngày đầu tuần để xem chi tiết. Mỗi học sinh được tính một lần cho mỗi phiếu theo lượt chấm gần nhất trong tuần.</small>
					<table>
						<thead><tr><th>Tuần từ</th><th>Bài có điểm</th><th>Điểm TB</th><th>Thành thạo</th></tr></thead>
						<tbody>{dashboard.weekly.slice(-weeks).map(w => <tr key={w.week}>
							<td><button className={s.link} onClick={() => { setWeek(w.week); setDialog(null); }}>{weekDate(w.date)}</button></td>
							<td>{w.graded || '—'}</td><td>{fmt(w.score)}</td><td>{percent(w.mastery)}</td>
						</tr>)}</tbody>
					</table>
				</div>
			</Dialog>}
			{dialog && typeof dialog === 'object' && ('title' in dialog
				? <Dialog key={dialog.title} title={dialog.title} onClose={() => setDialog(null)}>{dialog.body}</Dialog>
				: dashboard && <SupportDetails target={dialog} room={room} dashboard={dashboard}
					onAssign={selection => navigate('assign', selection)} onClose={() => setDialog(null)} />)}
		</div>
	);
}
