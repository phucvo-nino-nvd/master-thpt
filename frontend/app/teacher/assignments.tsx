import { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { isAxiosError } from 'axios';
import { MathText } from '@/features/exams/components/math-text';
import { useLoad } from '@/lib/api';
import { deadlineText, localInstant, regionText, tomorrowKey } from '@/lib/format';
import { assignWorksheet, getAssignmentResults, getDocuments, type ClassAssignment, type ClassDashboard, type TeacherClass } from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';
import { classroom, errorRecipients, fold, type Question } from './sample';
import { Dialog, Face, Icon, fmt } from './ui';
import { QuestionText, WorksheetEditor, WorksheetPreview, type Worksheet } from './worksheet-editor';
import s from './teacher.module.css';

export type Selection = { topic: string; ids: string[] };
type MissingTags = {
	code: 'missing_tags';
	tags: string[][];
	questions: { index: number; number: string; section: string | null; content: string }[];
	topics: { id: string; name: string }[];
};
type Assignment = {
	title: string;
	audience: string;
	due: string;
	results: { id: number; score: number | null }[];
};

const { className, recipients, roster, topics, wholeClass, previous } = classroom;
const sampleGroups = recipients.map(g => ({ id: g.name, name: g.name, ids: g.ids.map(String) }));
const sampleMembers = roster.map(m => ({ id: String(m.id), name: m.name }));
const audiences = ['Cả lớp', 'Theo nhóm', 'Chọn học sinh'];
const emptySheet: Worksheet = { title: '', count: 0, duration: 15, questions: [] };
const blank = { worksheet: -1, audience: audiences[0], group: '', chosen: [] as string[], search: '', deadline: undefined as string | undefined };

function TopicPicker({ label, topics, selected, disabled, onPick }: {
	label: string; topics: MissingTags['topics']; selected: string[]; disabled: boolean; onPick: (id: string) => void;
}) {
	const list = useId();
	const [search, setSearch] = useState('');
	const [active, setActive] = useState(-1);
	const open = active >= 0 && !disabled;
	const query = fold(search.trim());
	const results = open ? topics.filter(t => !selected.includes(t.id) && (!query || fold(t.name).includes(query))) : [];
	const option = results[active] && `${list}-${active}`;

	useEffect(() => {
		if (option) document.getElementById(option)?.scrollIntoView({ block: 'nearest' });
	}, [option, query]);

	function pick(id: string) {
		onPick(id);
		setSearch('');
		setActive(-1);
	}

	return <>
		<div className={s.search}>
			<Icon name="search" />
			<input type="search" role="combobox" autoComplete="off" disabled={disabled}
				placeholder={selected.length ? 'Tìm thêm chuyên đề…' : 'Tìm chuyên đề…'} aria-label={`Tìm chuyên đề ${label}`}
				aria-expanded={open} aria-controls={open ? list : undefined} aria-autocomplete="list" aria-activedescendant={option}
				value={search} onChange={e => { setSearch(e.target.value); setActive(0); }}
				onFocus={() => setActive(0)} onClick={() => setActive(0)} onBlur={() => setActive(-1)}
				onKeyDown={e => {
					if (e.nativeEvent.isComposing) return;
					if (e.key === 'Enter') {
						e.preventDefault();
						if (results[active]) pick(results[active].id);
					} else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
						e.preventDefault();
						const next = active + (e.key === 'ArrowDown' ? 1 : -1);
						setActive(Math.max(0, Math.min(next, results.length - 1)));
					} else if (e.key === 'Escape' && open) {
						e.preventDefault();
						setActive(-1);
					}
				}} />
		</div>
		{open && <div id={list} role="listbox" aria-label={`Chuyên đề ${label}`} className={s.studentChoices}>
			{results.map((t, i) => (
				<button key={t.id} id={`${list}-${i}`} type="button" role="option" aria-selected={active === i}
					className={s.studentPick} tabIndex={-1} onMouseDown={e => e.preventDefault()} onClick={() => pick(t.id)}>
					{t.name}
				</button>
			))}
			{!results.length && <p role="status">Không tìm thấy chuyên đề phù hợp.</p>}
		</div>}
	</>;
}

const resultLabels = { total: 'Sĩ số', submitted: 'Đã nộp', grading: 'Đang chấm', graded: 'Đã có điểm', missing: 'Chưa nộp' };
type ResultFilter = keyof typeof resultLabels;

function WorkResults({ room, work, close }: { room: TeacherClass; work: ClassAssignment; close: () => void }) {
	const [filter, setFilter] = useState<ResultFilter>('total');
	const [version, setVersion] = useState(0);
	const { data, loading, refreshing, error } = useLoad(() => getAssignmentResults(room.id, work.id), null, [room.id, work.id, version]);

	useEffect(() => {
		const refresh = () => setVersion(v => v + 1);
		window.addEventListener('focus', refresh);
		const timer = data?.grading && !error && !refreshing ? window.setTimeout(refresh, 4000) : undefined;
		return () => {
			window.removeEventListener('focus', refresh);
			window.clearTimeout(timer);
		};
	}, [data, error, refreshing]);

	const students = data?.students.filter(s => filter === 'total' || (filter === 'submitted' ? s.status !== 'missing' : s.status === filter));
	return (
		<Dialog title={work.title} onClose={close}>
			<div className={s.between}>
				<strong>Lớp {room.name}</strong>
				<button className={s.link} disabled={loading || refreshing} onClick={() => setVersion(v => v + 1)}>
					<Icon name="refresh" />{refreshing && !loading ? 'Đang cập nhật…' : error ? 'Thử lại' : 'Làm mới'}
				</button>
			</div>
			{loading ? <p role="status">Đang tải kết quả…</p> : error ? <p role="alert">{error}</p> : data && <>
				<div className={s.workMeta}>
					<p aria-live="polite">{data.average === null ? 'Chưa có bài được chấm điểm.' :
						<>Điểm trung bình <strong>{fmt(data.average)}/10</strong> trên {data.graded} bài có điểm.</>}</p>
					<div className={`${s.group} ${s.wrap}`} role="group" aria-label="Lọc học sinh theo trạng thái">
						{(Object.keys(resultLabels) as ResultFilter[]).map(key => (
							<button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>
								{key === 'total' && work.member_ids ? 'Được giao' : resultLabels[key]} <strong>{data[key]}{key === 'submitted' && `/${data.total}`}</strong>
							</button>
						))}
					</div>
				</div>
				{students?.map(student => (
					<div className={s.workStatus} key={student.id}>
						<span>{student.name}</span>
						<small>{resultLabels[student.status]}</small>
						<span className={s.num}>{fmt(student.score)}</span>
					</div>
				))}
				{!students?.length && <p role="status">{data.total ? 'Không có học sinh ở trạng thái này.' :
					work.member_ids ? 'Không còn học sinh nhận phiếu trong lớp.' : 'Lớp chưa có học sinh.'}</p>}
			</>}
		</Dialog>
	);
}

function WorkStatus({ work, close }: { work: Assignment; close: () => void }) {
	const pending = work.results.filter(r => r.score === null);
	const submitted = work.results.filter(r => r.score !== null);

	return (
		<Dialog title={work.title} onClose={close}>
			<div className={s.workMeta}>
				<strong>{work.audience}</strong>
				<p>Hạn nộp {work.due}</p>
				<div className={s.between}>
					<span>{submitted.length}/{work.results.length} đã nộp</span>
					<span>{pending.length} chưa nộp</span>
				</div>
			</div>
			{[...pending, ...submitted].map(({ id, score }) => (
				<div className={s.workStatus} key={id}>
					<span>{roster[id].name}</span>
					<small>{score === null ? 'Chưa nộp' : 'Đã nộp'}</small>
					<span className={s.num}>{fmt(score)}</span>
				</div>
			))}
		</Dialog>
	);
}

function startDraft(selection?: Selection) {
	return {
		...blank,
		audience: selection ? 'Chọn học sinh' : 'Cả lớp',
		group: selection?.topic ?? '',
		chosen: selection?.ids ?? [],
	};
}

export function Assignments({ request, onDirty, classes, room, groups, errorGroups, classStatus, groupStatus, week, timeZone, onRoomChange, onAssigned }: {
	request?: { selection?: Selection }; onDirty: (dirty: boolean) => void; timeZone: string;
	errorGroups: ClassDashboard['error_groups'];
	groups: { id: string; name: string; ids: string[] }[]; classStatus?: ReactNode; groupStatus?: ReactNode; week?: string;
	classes: TeacherClass[]; room?: TeacherClass; onRoomChange: (id: string) => void;
	onAssigned: (id: string, assignment: ClassAssignment) => void;
}) {
	const [worksheets, setWorksheets] = useState<Worksheet[]>([]);
	const [retry, setRetry] = useState(0);
	const { data: documents, loading, error } = useLoad(getDocuments, [], [retry]);
	const [mine, setMine] = useState<Question[]>([]);
	const [assignments, setAssignments] = useState(previous);
	const [sent, setSent] = useState(false);
	const [preview, setPreview] = useState<string>();
	const [status, setStatus] = useState<Assignment | string | null>(null);
	const [editing, setEditing] = useState<number | 'new' | 'upload' | null>(null);
	const [draft, setDraft] = useState(blank);
	const [notice, setNotice] = useState('');
	const [sending, setSending] = useState(false);
	const [sendError, setSendError] = useState('');
	const [missing, setMissing] = useState<MissingTags>();
	const pending = useRef<symbol>();

	useLayoutEffect(() => {
		setPreview(undefined);
		setStatus(null);
		setNotice('');
		setDraft(d => ({ ...d, group: '', chosen: [], search: '' }));
	}, [room?.id]);
	useLayoutEffect(() => {
		setEditing(null);
		if (!request) return;
		setDraft(startDraft(request.selection));
		setPreview(undefined);
		setSent(false);
		setStatus(null);
		setNotice('');
	}, [request]);
	useLayoutEffect(() => {
		pending.current = undefined;
		setSending(false);
		setSendError('');
		setMissing(undefined);
	}, [request, room?.id, draft.worksheet]);

	useEffect(() => {
		if (!notice) return;
		const timer = window.setTimeout(() => setNotice(''), 3000);
		return () => window.clearTimeout(timer);
	}, [notice]);

	if (!request) return null;

	const { worksheet, audience, group, chosen, search, deadline = tomorrowKey(timeZone) + 'T21:00' } = draft;
	const shared = documents.map(doc => ({ documentId: doc.id, title: doc.title, count: doc.total_questions, duration: doc.duration }));
	const sources: Worksheet[] = [...worksheets, ...shared];
	const sheet = sources[worksheet];
	const members = room?.students ?? sampleMembers;
	const firstError = room ? groups.length : 1 + topics.length;
	const choices = room ? [...groups, ...errorRecipients(errorGroups)] : sampleGroups;
	const groupIndex = choices.findIndex(g => g.id === group);
	const selectedGroup = choices[groupIndex];
	const whole = audience === 'Cả lớp';
	const byGroup = audience === 'Theo nhóm';
	const topic = !whole && groupIndex > 0 && (!room || groupIndex < firstError) ? selectedGroup : undefined;
	const target = whole ? members : members.filter(m => chosen.includes(m.id));
	const groupChanged = byGroup && !!group && (chosen.length !== selectedGroup?.ids.length || chosen.some(id => !selectedGroup.ids.includes(id)));
	const waiting = !!classStatus || (byGroup && !!groupStatus);
	const changed = !waiting && (groupChanged || (!whole && target.length !== chosen.length));
	const due = localInstant(deadline, timeZone);
	const future = due.getTime() > Date.now();
	const query = fold(search.trim());
	const matches = query ? members.filter(m => fold(m.name).includes(query)) : members;
	const canSend = !!sheet && !sending && future && !waiting && !changed && (whole || !!target.length);

	const sentCount = room ? room.assignments?.length ?? 0 : assignments.length;
	const selected = room?.assignments?.find(work => work.id === status);
	const paper = room?.assignments?.find(work => work.id === preview);
	const incomplete = missing?.tags.some(tags => !tags.length);

	function pickGroup(id: string) {
		const next = choices.find(g => g.id === id);
		setDraft({ ...draft, audience: 'Theo nhóm', group: id, chosen: next?.ids ?? [] });
	}

	function toggleTopic(index: number, id: string) {
		if (!missing || !id) return;
		const tags = [...missing.tags];
		const selected = tags[index];
		tags[index] = selected.includes(id) ? selected.filter(t => t !== id) : [...selected, id];
		setMissing({ ...missing, tags });
	}

	async function assign(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		if (!canSend || pending.current || incomplete) return;
		if (due.getTime() <= Date.now()) {
			setSendError('Chọn hạn nộp sau thời điểm hiện tại.');
			return;
		}
		if (room) {
			const token = Symbol();
			pending.current = token;
			setSending(true);
			setSendError('');
			try {
				const body = sheet.documentId ? { document_id: sheet.documentId } :
					{ title: sheet.title, duration: sheet.duration, questions: sheet.questions ?? [] };
				const work = await assignWorksheet(room.id, {
					...body, tags: missing?.tags, member_ids: whole ? undefined : chosen, deadline: due.toISOString(),
				});
				if (pending.current !== token) return;
				setMissing(undefined);
				onAssigned(room.id, work);
				setNotice(`Đã giao “${work.title}” cho ${whole ? '' : target.length + ' học sinh '}lớp ${room.name}.`);
				setSent(true);
				setDraft(startDraft());
			} catch (err) {
				if (pending.current !== token) return;
				if (isAxiosError<{ detail: MissingTags }>(err) && err.response?.status === 422 && err.response.data?.detail?.code === 'missing_tags') {
					setMissing(err.response.data.detail);
					return;
				}
				setSendError(getApiErrorMessage(err, 'Chưa giao được đề. Hãy kiểm tra lại các câu và đáp án.'));
			} finally {
				if (pending.current === token) {
					pending.current = undefined;
					setSending(false);
				}
			}
			return;
		}
		if (!target.length) return;
		setAssignments([{
			title: sheet.title,
			audience: whole ? wholeClass.name : byGroup ? selectedGroup!.name : target.length === 1 ? target[0].name : 'Học sinh đã chọn',
			due: deadlineText(due.toISOString(), timeZone),
			results: target.map(m => ({ id: Number(m.id), score: null })),
		}, ...assignments]);
		setNotice(`Đã giao bài mẫu cho ${target.length} học sinh.`);
		setSent(true);
		setDraft(startDraft());
	}

	const toast = notice && <div role="status" className={s.toast}>{notice}</div>;
	if (editing !== null) {
		const index = typeof editing === 'number' && editing < worksheets.length ? editing : worksheets.length;
		return (
			<>
				<WorksheetEditor
					initialTopic={editing === 'new' && room ? topic : undefined}
					sheet={editing === 'new' ? emptySheet : editing === 'upload' ? undefined : sources[editing]}
					worksheets={sources}
					catalog={{ loading, error, retry: () => setRetry(v => v + 1) }}
					mine={mine}
					onStore={question => setMine([question, ...mine])}
					notify={setNotice}
					onDirty={onDirty}
					onClose={() => setEditing(null)}
					onSave={next => {
						const updated = [...worksheets];
						updated[index] = next;
						setWorksheets(updated);
						setDraft({ ...draft, worksheet: index });
						setEditing(null);
						setNotice(room ? 'Đã chọn đề. Kiểm tra người nhận trước khi giao.' : 'Đã chọn đề cho phiên này.');
					}}
				/>
				{toast}
			</>
		);
	}

	const options = choices.map(({ id, name, ids }) => (
		<option key={id} value={id}>{name} · {ids.length} em</option>
	));

	return (
		<main className={`${s.page} ${s.assign}`} onKeyDown={e => { if (missing && sending && e.key === 'Escape') e.preventDefault(); }}>
			<div className={s.heading}>
				<div><h1>Giao bài</h1><p className={s.subtitle}>
					{room ? `Lớp ${room.name} · ${room.students.length} học sinh` :
						className ? `Toán ${className} · ${roster.length} học sinh` : !classStatus && 'Chưa có lớp để giao bài. Đề bạn soạn chỉ được giữ trong phiên này.'}
				</p></div>
			</div>
			{classStatus}
			<div className={s.tabline}>
				<div className={s.group}>
					<button aria-pressed={!sent} onClick={() => setSent(false)}>Giao bài mới</button>
					<button aria-pressed={sent} disabled={sending} onClick={() => setSent(true)}>Đã giao ({sentCount})</button>
				</div>
				{sent && room && classes.length > 1 && <div className={s.select}>
					<select aria-label="Xem bài đã giao theo lớp" value={room.id} onChange={e => onRoomChange(e.target.value)}>
						{classes.map(c => <option key={c.id} value={c.id}>Lớp {c.name} ({c.assignments?.length ?? 0})</option>)}
					</select>
					<Icon name="down" />
				</div>}
			</div>
			{sent ? (
				<section className={s.assignmentList}>
					{!classStatus && !sentCount && <p className={s.subtitle}>{room ? `Chưa có bài nào được giao cho lớp ${room.name}.` : 'Chưa có bài nào được giao.'}</p>}
					{room ? room.assignments?.map(work => (
						<div key={work.id} className={s.workItem}>
							<button className={s.workPreview} aria-haspopup="dialog" onClick={() => setPreview(work.id)}>
								<strong>{work.title}</strong><small>Lớp {room.name}{work.member_ids && ` · ${work.member_ids.length} học sinh`}</small>
							</button>
							<span className={s.due}>{work.count} câu · {work.duration} phút{work.deadline && <small>Hạn nộp {deadlineText(work.deadline, timeZone)}</small>}</span>
							<button className={s.link} aria-haspopup="dialog" onClick={() => setStatus(work.id)}>Xem kết quả <Icon name="right" /></button>
						</div>
					)) : assignments.map((work, index) => {
						const count = work.results.filter(r => r.score !== null).length;
						return (
							<button key={index} className={s.workItem} onClick={() => setStatus(work)}>
								<span><strong>{work.title}</strong><small>{work.audience} · {work.results.length} học sinh</small></span>
								<span className={s.due}><small>Hạn nộp </small>{work.due}</span>
								<span>
									{count}/{work.results.length} đã nộp
									<span className={s.track}><i style={{ width: `${100 * count / work.results.length}%` }} /></span>
								</span>
								<Icon name="right" />
							</button>
						);
					})}
				</section>
			) : (
				<form onSubmit={assign}>
					<div className={s.assignRow}>
						<label htmlFor="worksheet">Đề bài</label>
						<div className={s.field}>
							<div className={s.sheetPicker}>
								<div className={`${s.select} ${s.withIcon}`}>
									<Icon name="book" className={s.lead} />
									<select id="worksheet" disabled={sending} className={s.assignGroup} value={worksheet} onChange={e => setDraft({ ...draft, worksheet: Number(e.target.value) })}>
										<option value={-1} disabled>{topic ? `Chọn đề · ${topic.name}` : 'Chọn đề bài'}</option>
										{!!worksheets.length && <optgroup label="Đề đã soạn">{worksheets.map((item, i) => <option key={i} value={i}>{item.title}</option>)}</optgroup>}
										{!!shared.length && <optgroup label="Kho đề chung">{shared.map((item, i) => <option key={item.documentId} value={worksheets.length + i}>{item.title}</option>)}</optgroup>}
									</select>
									<Icon name="down" />
								</div>
								<button type="button" disabled={sending} className={s.btn} onClick={() => setEditing('new')}><Icon name="plus" /> Soạn đề mới</button>
								<button type="button" disabled={sending} className={s.btn} onClick={() => setEditing('upload')}><Icon name="upload" /> Tải đề lên</button>
							</div>
							{loading && <small role="status">Đang tải kho đề…</small>}
							{error && <button type="button" className={s.link} onClick={() => setRetry(v => v + 1)}>Không tải được kho đề. Thử lại</button>}
							{!loading && !error && !shared.length && <small>Kho đề chung chưa có đề.</small>}
							{sheet && <div className={s.between}>
								<small>{sheet.count} câu · {sheet.duration} phút</small>
								<button type="button" disabled={sending} className={`${s.link} ${s.reviseSheet}`} onClick={() => setEditing(worksheet)}>{sheet.documentId ? 'Sửa bản sao' : 'Sửa đề'}</button>
							</div>}
						</div>
					</div>
					{room && (
						<div className={s.assignRow}>
							<label htmlFor="target-class">Giao cho lớp</label>
							<div className={`${s.select} ${s.withIcon}`}>
								<Icon name="school" className={s.lead} />
								<select id="target-class" className={s.assignGroup} value={room.id} disabled={sending} onChange={e => onRoomChange(e.target.value)}>
									{classes.map(c => <option key={c.id} value={c.id}>Lớp {c.name} · {c.students.length} học sinh</option>)}
								</select>
								<Icon name="down" />
							</div>
						</div>
					)}
					{(room || !!roster.length) && <>
						<div className={s.assignRow}>
							<strong id="whoLabel">Giao cho</strong>
							<div className={s.field}>
								<div className={s.targets} role="radiogroup" aria-labelledby="whoLabel">
									{audiences.map(label => (
										<label key={label}><input type="radio" name="audience" disabled={sending} checked={audience === label}
											onChange={() => label === 'Theo nhóm' ? pickGroup(selectedGroup?.id ?? choices[0]?.id ?? '') : setDraft({ ...draft, audience: label })} />{label}</label>
									))}
								</div>
								{byGroup && !classStatus && (groupStatus || (
									<div className={`${s.field} ${s.byGroup}`}>
										<div className={s.select}>
											<Icon name="users" className={s.lead} />
											<select className={s.assignGroup} aria-label="Nhóm nhận bài" disabled={sending} value={selectedGroup?.id ?? ''} onChange={e => pickGroup(e.target.value)}>
												{!selectedGroup && <option value="" disabled>Chọn nhóm học sinh</option>}
												{options[0]}
												{firstError > 1 && <optgroup label="Theo chuyên đề">{options.slice(1, firstError)}</optgroup>}
												{options.length > firstError && <optgroup label="Theo loại lỗi">{options.slice(firstError)}</optgroup>}
											</select>
											<Icon name="down" />
										</div>
										{week && <small>Tuần từ {week}{options.length === 1 && !choices[0].ids.length && ' · Chưa có nhóm cần hỗ trợ.'}</small>}
										{!!target.length && <details>
											<summary>Xem danh sách nhóm <Icon name="down" /></summary>
											<ul className={s.groupNames}>
												{target.map(m => <li key={m.id} className={s.flex}><Face name={m.name} />{m.name}</li>)}
											</ul>
										</details>}
									</div>
								))}
								{audience === 'Chọn học sinh' && (
									<div className={s.field}>
										<label className={s.search}>
											<Icon name="search" />
											<input type="search" autoComplete="off" aria-label="Tìm học sinh nhận bài" placeholder="Tìm theo tên học sinh"
												value={search} onChange={e => setDraft({ ...draft, search: e.target.value })} onKeyDown={e => { if (e.key === 'Enter') e.preventDefault(); }} />
										</label>
										<div className={s.studentChoices}>
											{matches.map(({ id, name }) => (
												<label className={s.studentPick} key={id}>
													<input type="checkbox" disabled={sending} checked={chosen.includes(id)} onChange={e => setDraft({
														...draft, chosen: e.target.checked ? [...chosen, id] : chosen.filter(item => item !== id),
													})} />
													<Face name={name} />{name}
												</label>
											))}
											{!matches.length && <div className={s.empty}>Không tìm thấy học sinh.</div>}
										</div>
									</div>
								)}
								{changed && <p role="alert" className={s.err}>Danh sách đã thay đổi. <button type="button" className={s.link}
									onClick={() => byGroup ? pickGroup(selectedGroup?.id ?? '') : setDraft({ ...draft, chosen: target.map(m => m.id) })}>Cập nhật người nhận</button></p>}
							</div>
						</div>
						<div className={s.assignRow}>
							<label htmlFor="deadline">Hạn nộp</label>
							<div className={s.field}>
								<input id="deadline" type="datetime-local" aria-describedby="deadline-zone" disabled={sending} value={deadline}
									onChange={e => { setDraft({ ...draft, deadline: e.target.value }); setSendError(''); }} required />
								<small id="deadline-zone">Giờ {regionText(timeZone, future ? due : undefined)}</small>
								{!future && <p role="alert" className={s.err}>{deadline && Number.isNaN(due.getTime())
									? 'Giờ này không tồn tại ở múi giờ đã chọn.' : 'Chọn hạn nộp sau thời điểm hiện tại.'}</p>}
							</div>
						</div>
						{!missing && sendError && <p className={s.err} role="alert">{sendError}</p>}
						<div className={`${s.between} ${s.assignFoot}`}>
							<div>
								{!waiting && <strong className={s.s} aria-live="polite">{target.length ? `Giao cho ${target.length} học sinh` :
									whole ? 'Lớp chưa có học sinh. Các em sẽ thấy đề khi tham gia.' : 'Chọn ít nhất một học sinh'}</strong>}
								{!room && <small>Chỉ mô phỏng, không gửi thông báo thật.</small>}
							</div>
							<button type="submit" className={`${s.btn} ${s.primary}`} disabled={!canSend}>
								{sending ? 'Đang giao…' : 'Giao bài'} <Icon name="arrow" />
							</button>
						</div>
					</>}
				</form>
			)}
			{paper && <WorksheetPreview title={paper.title} duration={paper.duration} documentId={paper.id} onClose={() => setPreview(undefined)} />}
			{selected && room && <WorkResults key={selected.id} room={room} work={selected} close={() => setStatus(null)} />}
			{status && typeof status !== 'string' && <WorkStatus work={status} close={() => setStatus(null)} />}
			{room && sheet && missing && <Dialog title="Bổ sung chuyên đề" onClose={() => { if (!pending.current) setMissing(undefined); }}>
				<form className={s.classForm} onSubmit={assign}>
					<p>Chọn ít nhất một chuyên đề cho mỗi câu dưới đây trước khi giao cho {whole ? '' : `${target.length} học sinh `}lớp {room.name}.</p>
					{missing.questions.map(({ index, section, number, content }) => {
						const label = (section ? `Phần ${section} · ` : '') + `Câu ${number}`;
						const selected = missing.tags[index];
						const question = sheet.questions?.[index];
						return <section className={s.paperQ} key={index}>
							<strong>{label}.</strong> {question ? <QuestionText item={question} /> : <MathText text={content} />}
							<div className={`${s.flex} ${s.wrap}`}>
								{missing.topics.filter(t => selected.includes(t.id)).map(({ id, name }) => (
									<button type="button" key={id} className={s.tag} aria-label={`Bỏ ${name}`} disabled={sending}
										onClick={() => toggleTopic(index, id)}>{name}<Icon name="close" /></button>
								))}
							</div>
							<TopicPicker label={label} topics={missing.topics} selected={selected} disabled={sending} onPick={id => toggleTopic(index, id)} />
						</section>;
					})}
					{sendError && <p className={s.err} role="alert">{sendError}</p>}
					{(waiting || changed || !future) && <p role="alert" className={s.err}>Quay lại kiểm tra người nhận và hạn nộp.</p>}
					<div className={s.editActions}>
						<button type="button" className={s.btn} disabled={sending} onClick={() => setMissing(undefined)}>Hủy</button>
						<button type="submit" className={`${s.btn} ${s.primary}`} disabled={!canSend || incomplete}>{sending ? 'Đang giao…' : 'Giao bài'}</button>
					</div>
				</form>
			</Dialog>}
			{toast}
		</main>
	);
}
