'use client';

import { useClerk } from '@clerk/clerk-react';
import Link from 'next/link';
import { Fragment, useId, useState, type CSSProperties, type ReactNode } from 'react';
import { useAccount } from '@/components/account-provider';
import { ChevronUpIcon, LogoutIcon } from '@/components/icons';
import { MOCK_ACCOUNT } from '@/shared/api/client';
import { Assignments, type Selection } from './assignments';
import { classroom, type Student } from './sample';
import { Dialog, Face, Icon, fmt } from './ui';
import s from './teacher.module.css';

const nav = [
	['graph', 'Tổng quan', 'home'],
	['folder', 'Giao bài', 'assign'],
	['users', 'Học sinh', 'all'],
	['book', 'Chuyên đề', 'topics'],
	['layers', 'Nhóm lỗi', 'errors'],
] as const;
const watch = [['watch', 'Cần hỗ trợ', 'care'], ['clock', 'Chưa nộp', 'absent']] as const;
const filters = { all: 'Tất cả', care: 'Cần hỗ trợ', absent: 'Chưa nộp', submitted: 'Đã nộp bài', good: 'Đang tiến bộ' };
type View = 'home' | 'assign' | 'score' | keyof typeof filters;
type Action = View | 'topics' | 'errors' | 'report';
const { className, avgs, cases, categories, dates, findStudents, needs, roster, suggestions, topicStudents, topics, weakOrder, weekly } = classroom;
const latest = weekly.at(-1);

function Trend({ values, mastery, small = false }: { values: number[]; mastery: boolean; small?: boolean }) {
	const id = useId();
	const min = small ? Math.min(...values) - 2 : mastery ? 40 : 5;
	const max = small ? Math.max(...values) + 1 : mastery ? 80 : 8.5;
	const dx = 100 / (values.length - 1);
	const y = values.map(v => 100 * (max - v) / (max - min));
	const path = y.slice(1).reduce((line, h, i) =>
		`${line} C${(i + 0.48) * dx} ${y[i]} ${(i + 0.52) * dx} ${h} ${(i + 1) * dx} ${h}`, `M0 ${y[0]}`);
	const labels = values.map(v => mastery ? v + '%' : fmt(v));
	const chart = (
		<svg className={small ? s.spark : undefined} viewBox="0 0 100 100" preserveAspectRatio="none" role="img"
			aria-label={`${mastery ? 'Mức thành thạo' : 'Điểm trung bình'} theo tuần · ${labels.join(', ')}`}>
			<defs>
				<linearGradient id={id} x2="0" y2="1">
					<stop stopColor="var(--blue)" stopOpacity=".21" />
					<stop offset="1" stopColor="var(--blue)" stopOpacity=".01" />
				</linearGradient>
			</defs>
			<path d={`${path}V100H0Z`} fill={`url(#${id})`} />
			<path d={path} fill="none" stroke="var(--blue)" strokeWidth="1.7" vectorEffect="non-scaling-stroke" />
		</svg>
	);
	if (small) return chart;
	return (
		<div className={s.plot}>
			{chart}
			{labels.map((value, i) => {
				const date = dates[dates.length - values.length + i];
				const edge = i === 0 ? s.first : i === values.length - 1 ? s.last : '';
				const left = dx * i + '%';
				return (
					<Fragment key={date}>
						<div className={`${s.point} ${edge}`} style={{ left, top: y[i] + '%' }} tabIndex={0} aria-label={`${date} · ${value}`}>
							<i /><span>{date} · {value}</span>
						</div>
						{edge && <span className={`${s.tick} ${edge}`} style={{ left }}>{date}</span>}
					</Fragment>
				);
			})}
		</div>
	);
}

function Shortlist({ students, onOpen, rows }: {
	students?: boolean; onOpen: () => void;
	rows: { label: string; value: string; fill: number; open: () => void }[];
}) {
	const [expanded, setExpanded] = useState(false);
	return (
		<section>
			<div className={s.between}>
				<button className={s.link} onClick={onOpen}>{students ? 'Học sinh cần hỗ trợ' : 'Chuyên đề cần ôn'} <Icon name="right" /></button>
				<span>{students ? 'Điểm /10' : 'Thành thạo'}</span>
			</div>
			{(expanded ? rows : rows.slice(0, 3)).map(row => (
				<button key={row.label} className={s.summaryRow} onClick={row.open} style={{ '--fill': row.fill } as CSSProperties}>
					<span>{row.label}</span><span className={s.num}>{row.value}</span>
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

function Students({ view, onOpen, onFilter }: {
	view: Exclude<View, 'home' | 'assign'>; onOpen: (student: Student) => void; onFilter: (filter: keyof typeof filters) => void;
}) {
	const filter = view === 'score' ? 'all' : view;
	const [query, setQuery] = useState('');
	const [index, setPage] = useState(0);
	const list = findStudents(query).filter(student =>
		filter === 'all' || filter === student.flag || (filter === 'submitted' && student.score !== null));
	if (view === 'score') list.sort((a, b) => (a.score ?? 11) - (b.score ?? 11));
	const size = 6;
	const pages = Math.max(1, Math.ceil(list.length / size));
	const page = Math.min(index, pages - 1);
	const start = page * size;
	const shown = list.slice(start, start + size);

	return (
		<main className={s.page}>
			<section className={s.tableCard}>
				<div className={s.panelhead}>
					<div className={s.flex}><h1>Học sinh{className && ` lớp ${className}`}</h1><span className={s.tag}>{list.length}</span></div>
					<div className={`${s.flex} ${s.inputs}`}>
						<label className={s.search}>
							<Icon name="search" />
							<input type="search" placeholder="Tìm học sinh" aria-label="Tìm học sinh" value={query} onChange={e => { setQuery(e.target.value); setPage(0); }} />
						</label>
						<div className={s.select}>
							<select value={filter} aria-label="Lọc học sinh" onChange={e => { onFilter(e.target.value as keyof typeof filters); setPage(0); }}>
								{Object.entries(filters).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
							</select>
							<Icon name="down" />
						</div>
					</div>
				</div>
				<div className={`${s.scroll} ${s.studentTable}`}>
					<table aria-label="Kết quả từng học sinh">
						<thead><tr>
							<th>Họ và tên</th><th>Điểm<span className={s.miniLabel}> gần nhất</span></th><th>Thành thạo</th>
							<th className={s.optional}>Cần ôn nhất</th><th className={s.narrowHide}>Trạng thái</th><th aria-label="Chi tiết" />
						</tr></thead>
						<tbody>
							{shown.map(student => (
								<tr key={student.id}>
									<td><button className={s.rowname} onClick={() => onOpen(student)}><Face name={student.name} />{student.name}</button></td>
									<td className={s.num}>{fmt(student.score)}</td>
									<td><div className={s.flex}>{student.mastery}%<div className={`${s.track} ${s.miniTrack}`}><i style={{ width: student.mastery + '%' }} /></div></div></td>
									<td className={s.optional}>{topics[student.weak]}</td>
									<td className={s.narrowHide}><span className={s.tag}>{filters[student.flag]}</span></td>
									<td><button className={s.fwd} onClick={() => onOpen(student)} aria-label={`Chi tiết ${student.name}`}><Icon name="right" /></button></td>
								</tr>
							))}
							{!shown.length && <tr><td className={s.empty} colSpan={6}>{roster.length ? 'Không tìm thấy học sinh phù hợp.' : 'Chưa có học sinh.'}</td></tr>}
						</tbody>
					</table>
				</div>
				<div className={`${s.pag} ${s.between}`}>
					<span>{shown.length ? start + 1 : 0}–{start + shown.length} trong {list.length} học sinh</span>
					<div className={s.flex}>
						<button disabled={!page} className={s.iconbtn} onClick={() => setPage(page - 1)} aria-label="Trang trước"><Icon name="left" /></button>
						{page + 1} / {pages}
						<button disabled={page + 1 >= pages} className={s.iconbtn} onClick={() => setPage(page + 1)} aria-label="Trang sau"><Icon name="right" /></button>
					</div>
				</div>
			</section>
		</main>
	);
}

export default function TeacherPage() {
	const { signOut } = useClerk();
	const { name: teacher } = useAccount();
	const [page, setPage] = useState<{ view: View; selection?: Selection }>({ view: 'home' });
	const { view } = page;
	const [unsaved, setUnsaved] = useState(false);
	const [weeks, setWeeks] = useState(6);
	const [mastery, setMastery] = useState(false);
	const [dialog, setDialog] = useState<{ title: string; body: ReactNode } | null>(null);
	const period = weekly.slice(-weeks);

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
			<button className={`${s.btn} ${s.primary}`} onClick={() => navigate('assign', { topic: q.topic, ids })}>
				Giao bài cho nhóm {ids.length} học sinh <Icon name="arrow" />
			</button>
		</div>);
	}

	function navigate(action: Action, selection?: Selection) {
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
					<tbody>{period.map(w => <tr key={w.date}><td>{w.date}</td><td>{w.submitted}/{roster.length}</td><td>{fmt(w.score)}</td><td>{w.mastery}%</td></tr>)}</tbody>
				</table>
				<button className={s.link} onClick={() => topic(weakOrder[0])}>Cần ôn nhất · {topics[weakOrder[0]]} <Icon name="right" /></button>
			</div>);
		}
		if (unsaved && !window.confirm('Rời trình soạn đề và bỏ thay đổi chưa lưu?')) return;
		setDialog(null);
		setPage({ view: action, selection });
		window.scrollTo(0, 0);
	}

	function menu(title: string, items: typeof nav | typeof watch) {
		return (
			<nav className={s.navlist} aria-label={title}>
				<div className={s.navtitle}>{title}</div>
				{items.map(([icon, label, action]) => {
					const active = view === action || (action === 'all' && ['score', 'submitted', 'good'].includes(view));
					return <button key={action} aria-label={label} title={label} aria-current={active ? 'page' : undefined}
						disabled={!latest && (action === 'topics' || action === 'errors')}
						className={`${s.navbtn} ${active ? s.active : ''}`} onClick={() => navigate(action)}>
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
								{MOCK_ACCOUNT ? <Link href="/today" className={s.btn}><Icon name="left" /> Về trang học</Link> :
									<button type="button" className={s.btn} onClick={() => signOut({ redirectUrl: '/onboarding' })}>
										<LogoutIcon size={16} /> Đăng xuất
									</button>}
							</div>
						</details>
					</aside>
					{view === 'home' && !latest && (
						<main className={s.page}>
							<div className={s.heading}>
								<div><h1>Tổng quan</h1><p className={s.subtitle}>Chưa có dữ liệu lớp học. Bạn vẫn có thể soạn đề hoặc tải đề lên.</p></div>
								<button className={`${s.btn} ${s.primary}`} onClick={() => navigate('assign')}>Chuẩn bị đề <Icon name="arrow" /></button>
							</div>
						</main>
					)}
					{view === 'home' && latest && (
						<main className={s.page}>
							<div className={s.heading}>
								<div><h1>Tổng quan lớp {className}</h1><p className={s.subtitle}>Toán · Bài gần nhất ngày {latest.date}</p></div>
								<div className={s.select}>
									<select aria-label="Thời gian hiển thị" value={weeks} onChange={e => setWeeks(Number(e.target.value))}>
										<option value="6">6 tuần qua</option><option value="4">4 tuần qua</option>
									</select>
									<Icon name="down" />
								</div>
							</div>
							<div className={s.tabline}>
								<div className={s.group}>
									<button aria-pressed={!mastery} onClick={() => setMastery(false)}>Điểm số</button>
									<button aria-pressed={mastery} onClick={() => setMastery(true)}>Thành thạo</button>
								</div>
								<button className={s.btn} onClick={() => navigate('report')}>Xem báo cáo <Icon name="right" /></button>
							</div>
							<div className={s.stats}>
								<button className={s.reading} onClick={() => navigate(mastery ? 'topics' : 'score')}>
									<span className={s.metricLabel}>{mastery ? 'Thành thạo' : 'Điểm trung bình'}</span>
									<span className={s.num}>{mastery ? latest.mastery : fmt(latest.score)}<small>{mastery ? '%' : '/10'}</small></span>
								</button>
								<button className={s.reading} onClick={() => navigate('submitted')}>
									<span className={s.metricLabel}>Đã nộp bài</span><span className={s.num}>{latest.submitted}<small>/{roster.length}</small></span>
								</button>
								<button className={s.reading} onClick={() => navigate('care')}>
									<span className={s.metricLabel}>Cần hỗ trợ</span><span className={s.num}>{needs.length}<small> em</small></span>
								</button>
							</div>
							<Trend values={period.map(w => mastery ? w.mastery : w.score)} mastery={mastery} />
							<div className={s.shortlists}>
								<Shortlist onOpen={() => navigate('topics')}
									rows={weakOrder.map(t => ({ label: topics[t], value: avgs[t] + '%', fill: avgs[t] / 100, open: () => topic(t) }))} />
								<Shortlist students onOpen={() => navigate('care')}
									rows={needs.map(student => ({ label: student.name, value: fmt(student.score), fill: student.score! / 10, open: () => profile(student) }))} />
							</div>
						</main>
					)}
					{view !== 'home' && view !== 'assign' && <Students view={view} onFilter={view => setPage({ view })} onOpen={profile} />}
					<Assignments request={view === 'assign' ? page : undefined} onDirty={setUnsaved} />
				</div>
			</div>
			{dialog && <Dialog key={dialog.title} title={dialog.title} onClose={() => setDialog(null)}>{dialog.body}</Dialog>}
		</div>
	);
}
