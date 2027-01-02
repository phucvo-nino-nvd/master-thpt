import { memo, useEffect, useRef, useState } from 'react';
import { MathText } from '@/features/exams/components/math-text';
import { useLoad } from '@/lib/api';
import { getDocument, getTeacherQuestions, readWorksheet } from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';
import { fold, imageNote, imageNotes, sameQuestion, toQuestion, validQuestion, type Question } from './sample';
import { Dialog, Icon } from './ui';
import s from './teacher.module.css';

const types = { choice: 'Trắc nghiệm', binary: 'Đúng / Sai', short: 'Trả lời ngắn' };
const letters = ['A', 'B', 'C', 'D'];
const tabs = { exam: 'Theo đề', topic: 'Theo chuyên đề', mine: 'Câu của tôi', original: 'Bản gốc' };
type Tab = keyof typeof tabs;

export type Worksheet = {
	documentId?: string;
	title: string;
	duration: number;
	count: number;
	questions?: Question[];
	file?: File;
	warnings?: string[];
	pagesRead?: number;
};

type Props = {
	sheet?: Worksheet;
	initialTopic?: { id: string; name: string };
	worksheets: Worksheet[];
	catalog: { loading: boolean; error: string; retry: () => void };
	mine: Question[];
	onStore: (question: Question) => void;
	onDirty: (dirty: boolean) => void;
	onSave: (next: Worksheet) => void;
	onClose: () => void;
	notify: (message: string) => void;
};
const DRAFT_REMINDER = 'Thêm câu đang sửa vào đề, lưu vào kho hoặc bấm Hủy trước khi lưu đề.';
const formats = ['application/pdf', 'image/png', 'image/jpeg', 'image/webp'];

// Brackets in OCR reminders would otherwise be typeset as maths.
function content(text: string) {
	return text.split(imageNote).map((part, i) => i % 2
		? <span key={i} className={s.ocrWarning}>{part}</span>
		: <MathText key={i} text={part.trim()} />);
}

export const QuestionText = memo(function QuestionText({ item }: { item: Question }) {
	const text = item.text.replace(/\]\(hinh-(\d+)\)/g, (match, n) => {
		const url = item.figures?.[Number(n) - 1];
		return url ? `](${url})` : match;
	});
	return <>
		{content(text)}
		{item.options?.map((value, i) => <span className={s.statement} key={i}>{letters[i]}. {content(value)}</span>)}
		{item.parts?.map((part, i) => <span className={s.statement} key={i}>{part.label}) {content(part.content)}</span>)}
	</>;
});

function Answer({ item }: { item: Question }) {
	if (item.parts) return <>{item.parts.map(part => `${part.label}) ${part.answer || 'Chưa có'}`).join(' · ')}</>;
	return item.answer ? <MathText text={item.answer} /> : <>Chưa có đáp án</>;
}

function useQuestions(kind: 'exam' | 'topic', id?: string) {
	const [result, setResult] = useState<{ key: string; questions: Question[]; error?: string }>();
	const [retry, setRetry] = useState(0);
	const key = `${kind}:${id}`;
	useEffect(() => {
		if (!id) return;
		let live = true;
		const request = kind === 'exam' ? getDocument(id) : getTeacherQuestions(id);
		request.then(data => {
			if (live) setResult({ key, questions: data.questions.map(toQuestion) });
		}).catch(error => {
			if (live) setResult({ key, questions: [], error: getApiErrorMessage(error, 'Không tải được câu hỏi.') });
		});
		return () => { live = false; };
	}, [id, kind, key, retry]);
	const current = result?.key === key ? result : undefined;
	return {
		questions: current?.questions,
		loading: !!id && !current,
		error: current?.error,
		retry: () => { setResult(undefined); setRetry(value => value + 1); },
	};
}

export function WorksheetPreview({ title, duration, questions, documentId, onClose }: {
	title: string; duration: number; questions?: Question[]; documentId?: string; onClose: () => void;
}) {
	const [showKeys, setShowKeys] = useState(false);
	const remote = useQuestions('exam', documentId);
	const items = questions ?? remote.questions ?? [];
	return (
		<Dialog title={title} onClose={onClose}>
			{remote.loading ? <p role="status">Đang mở đề…</p> : remote.error ? (
				<div className={s.stack}>
					<p role="alert">{remote.error}</p>
					<button className={s.btn} onClick={remote.retry}>Thử lại</button>
				</div>
			) : <>
				<div className={`${s.between} ${s.wrap}`}>
					<small>{items.length} câu · {duration} phút</small>
					<label className={`${s.flex} ${s.s}`}><input type="checkbox" checked={showKeys} onChange={e => setShowKeys(e.target.checked)} /> Hiện đáp án</label>
				</div>
				{items.map((q, i) => (
					<section className={s.paperQ} key={i}>
						<b>Câu {i + 1}.</b> <QuestionText item={q} />
						{showKeys && <div><small>Đáp án · <Answer item={q} /></small></div>}
					</section>
				))}
			</>}
		</Dialog>
	);
}

export function WorksheetEditor(props: Props) {
	const { sheet, onClose, catalog, worksheets } = props;
	const input = useRef<HTMLInputElement>(null);
	const [source, setSource] = useState(sheet);
	const [picked, setPicked] = useState('');
	const shared = worksheets.filter(item => item.documentId);
	const remote = useQuestions('exam', source?.documentId);
	const [dragging, setDragging] = useState(false);
	const [error, setError] = useState('');
	const [smartReader, setSmartReader] = useState(false);
	const provider = smartReader ? 'smartreader' : 'datalab';
	const [upload, setUpload] = useState<AbortController>();
	const [failed, setFailed] = useState<File>();

	useEffect(() => () => upload?.abort(), [upload]);

	async function load(file?: File) {
		if (!file || upload) return;
		setFailed(undefined);
		if (!file.size || !formats.includes(file.type)) {
			setError('Chọn một tệp PDF hoặc ảnh JPG, PNG, WebP có nội dung.');
			return;
		}
		if (smartReader && file.type !== 'application/pdf') {
			setError('Chọn Datalab để đọc ảnh hoặc tải lên tệp PDF.');
			return;
		}
		if (file.size > 32 * 1024 * 1024) {
			setError('Đề vượt quá giới hạn 32 MB.');
			return;
		}
		const controller = new AbortController();
		setUpload(controller);
		setError('');
		try {
			const exam = await readWorksheet(file, provider, controller.signal);
			setSource({
				file, title: exam.title, duration: exam.duration_minutes, count: exam.total_questions,
				questions: exam.questions.map(toQuestion), warnings: exam.warnings, pagesRead: exam.pages_read,
			});
		} catch (failure) {
			if (controller.signal.aborted) return;
			setFailed(file);
			setError(getApiErrorMessage(failure, 'Không đọc được đề. Hãy thử lại.'));
		} finally {
			setUpload(undefined);
		}
	}

	function sample() {
		setSource(shared.find(item => item.documentId === picked) ?? shared[0]);
	}

	return (
		<main className={`${s.page} ${s.sheetEditor} ${source ? s.composer : ''}`}>
			{upload || remote.loading ? <p className={s.bankEmpty} role="status">{upload ? 'Đang đọc và tách câu hỏi…' : 'Đang mở đề…'}</p> : remote.error ? (
				<div className={s.stack}>
					<p role="alert">{remote.error}</p>
					<button className={s.btn} onClick={remote.retry}>Thử lại</button>
				</div>
			) : source ? <Review {...props} sheet={remote.questions ? { ...source, questions: remote.questions } : source} /> : (
				<>
					<div className={s.heading}>
						<button type="button" className={s.link} onClick={onClose}><Icon name="left" /> Giao bài</button>
						<h1>Tải đề lên</h1>
					</div>
					<section className={s.uploadBox}>
						<label className={`${s.flex} ${s.sampleLine}`}>
							<small>Đọc đề bằng</small>
							<span className={s.select}>
								<select value={provider} onChange={e => { setSmartReader(e.target.value === 'smartreader'); setError(''); }}>
									<option value="datalab">Datalab</option>
									<option value="smartreader">VNPT SmartReader (PDF)</option>
								</select>
								<Icon name="down" />
							</span>
						</label>
						<input type="file" hidden ref={input} accept={smartReader ? 'application/pdf' : formats.join(',')} onChange={e => { load(e.target.files?.[0]); e.target.value = ''; }} />
						<button
							type="button"
							className={`${s.dropzone} ${dragging ? s.dragging : ''}`}
							onClick={() => input.current?.click()}
							onDragOver={e => { e.preventDefault(); setDragging(true); }}
							onDragLeave={() => setDragging(false)}
							onDrop={e => { e.preventDefault(); setDragging(false); load(e.dataTransfer.files[0]); }}
						>
							<Icon name="upload" />
							<strong>Kéo và thả đề vào đây</strong>
							<small>{smartReader ? 'PDF' : 'PDF, JPG, PNG hoặc WebP'} · Tối đa 32 MB</small>
							<span className={s.btn}>Chọn tệp từ máy</span>
						</button>
						{error && <p role="alert" className={s.uploadError}>{error}</p>}
						{failed && <div className={`${s.flex} ${s.sampleLine}`}>
							<button className={s.btn} onClick={() => load(failed)}>Đọc lại {failed.name}</button>
							<button className={s.link} onClick={() => setSource({ file: failed, title: failed.name.replace(/\.[^.]+$/, ''), duration: 15, count: 0, questions: [] })}>Soạn thủ công</button>
						</div>}
						<div className={`${s.flex} ${s.sampleLine}`}>
							{catalog.loading ? <small>Đang tải kho đề…</small> : catalog.error ?
								<button className={s.link} onClick={catalog.retry}>Không tải được kho đề. Thử lại</button> :
								shared.length ? <>
									<div className={s.select}>
										<select aria-label="Kho đề chung" value={picked || shared[0].documentId} onChange={e => setPicked(e.target.value)}>
											{shared.map(item => <option key={item.documentId} value={item.documentId}>{item.title}</option>)}
										</select>
										<Icon name="down" />
									</div>
									<button type="button" className={s.link} onClick={sample}>Dùng đề từ kho <Icon name="right" /></button>
								</> : <small>Kho đề chung chưa có đề.</small>}
						</div>
						<p className={s.finePrint}>Tệp được gửi đến công cụ đã chọn để tách câu hỏi. Đề chỉ mở trong trình soạn và chưa được thêm vào kho chung.</p>
					</section>
				</>
			)}
			{(upload || remote.loading || remote.error) && <button className={s.link} onClick={onClose}><Icon name="left" /> Giao bài</button>}
		</main>
	);
}

function Review({ sheet, initialTopic, worksheets, catalog, mine, onStore, onDirty, onSave, onClose, notify }: Props & { sheet: Worksheet }) {
	const [title, setTitle] = useState(sheet.title);
	const [duration, setDuration] = useState(String(sheet.duration));
	const [questions, setQuestions] = useState(sheet.questions ?? []);
	const [warnings, setWarnings] = useState(sheet.warnings);
	const [active, setActive] = useState(0);
	const [draft, setDraft] = useState<{ original: Question; item: Question } | null>(null);
	const [tab, setTab] = useState<Tab>(sheet.file ? 'original' : initialTopic ? 'topic' : 'exam');
	const [showBank, setShowBank] = useState(false);
	const [preview, setPreview] = useState(false);
	const [reminder, setReminder] = useState({ text: '', shown: 0 });
	const answers = useRef<Partial<Record<Question['type'], Question>>>({});
	const paneSwitch = useRef<HTMLDivElement>(null);
	const questionText = useRef<HTMLTextAreaElement>(null);
	const draftActions = useRef<HTMLDivElement>(null);
	const question = draft?.item ?? questions[active];
	const notes = question ? imageNotes(question) : [];
	const dirty = !!draft || warnings !== sheet.warnings || questions !== sheet.questions || title !== sheet.title || duration !== String(sheet.duration);

	useEffect(() => {
		window.scrollTo(0, 0);
		notify('');
	}, []);

	useEffect(() => {
		onDirty(dirty);
		return () => onDirty(false);
	}, [dirty, onDirty]);

	useEffect(() => {
		if (draft) questionText.current?.focus();
	}, [draft?.original]);

	function pane(bank: boolean) {
		setShowBank(bank);
		if (paneSwitch.current?.offsetHeight) window.scrollTo(0, 0);
	}

	// Shown beside the question being edited: a toast would cover its buttons on a phone.
	function remind(text = DRAFT_REMINDER) {
		pane(false);
		notify('');
		setReminder(({ shown }) => ({ text, shown: shown + 1 }));
	}

	const clearReminder = () => setReminder(({ shown }) => ({ text: '', shown }));

	useEffect(() => {
		if (reminder.text) draftActions.current?.scrollIntoView({ block: 'nearest' });
	}, [reminder]);

	function canLeaveDraft() {
		if (!draft || draft.item === draft.original) return true;
		remind();
		return false;
	}

	function select(index: number, copy?: Question) {
		answers.current = {};
		clearReminder();
		notify('');
		setDraft(copy ? { original: copy, item: copy } : null);
		setActive(index);
		pane(false);
	}

	function edit(patch: Partial<Question>) {
		const item = { ...question, ...patch };
		clearReminder();
		if (draft) setDraft({ ...draft, item });
		else setQuestions(questions.map((q, i) => i === active ? item : q));
	}

	function changeType(type: Question['type']) {
		answers.current[question.type] = question;
		const saved = answers.current[type];
		edit({ type, answer: saved?.answer ?? '', parts: saved?.parts, options: type === 'choice' ? saved?.options ?? ['', '', '', ''] : undefined });
	}

	function add(items: Question[], fromDraft = false) {
		if (!fromDraft && !canLeaveDraft()) return;
		const next = [...questions];
		for (const item of items) {
			if (!next.some(q => sameQuestion(q, item))) next.push(item);
		}
		const count = next.length - questions.length;
		if (!count) return fromDraft ? remind('Câu hỏi đã có trong đề.') : notify('Câu hỏi đã có trong đề.');
		if (fromDraft) select(questions.length);
		else if (draft) {
			setDraft(null);
			clearReminder();
		}
		setQuestions(next);
		notify(`Đã thêm ${count} câu vào đề.`);
	}

	function storeQuestion() {
		if (!validQuestion(question)) return remind('Nhập đủ nội dung, phương án và đáp án trước khi lưu.');
		if (mine.some(q => sameQuestion(q, question))) return remind('Câu này đã có trong Câu của tôi.');
		onStore(question);
		if (draft) select(active);
		setTab('mine');
		notify('Đã lưu vào Câu của tôi.');
	}

	function submit(previewOnly: boolean) {
		pane(false);
		if (draft) return remind();
		if (!title.trim()) return notify('Nhập tên đề.');
		if (!Number.isInteger(Number(duration)) || Number(duration) < 1) return notify('Nhập thời gian theo số phút nguyên dương.');
		if (!questions.length) return notify('Thêm ít nhất một câu vào đề.');
		const invalid = questions.findIndex(q => !validQuestion(q));
		if (!previewOnly && invalid >= 0) {
			select(invalid);
			return notify(`Kiểm tra nội dung và đáp án câu ${invalid + 1}.`);
		}
		if (previewOnly) {
			setPreview(true);
		} else {
			onSave({
				title: title.trim(), file: sheet.file, questions, count: questions.length,
				duration: Number(duration), warnings, pagesRead: sheet.pagesRead,
			});
		}
	}

	return (
		<>
			<div className={s.heading}>
				<div className={`${s.flex} ${s.crumb}`}>
					<button className={s.link} onClick={() => { if (!dirty || window.confirm('Quay lại và bỏ thay đổi chưa lưu?')) onClose(); }}>
						<Icon name="left" /> Giao bài
					</button>
					<span>/</span><h1>Soạn đề</h1>
				</div>
				<div className={s.editActions}>
					<button className={s.btn} onClick={() => submit(true)}><Icon name="eye" /> Xem trước</button>
					<button className={`${s.btn} ${s.primary}`} onClick={() => submit(false)}>Lưu và chọn đề <Icon name="arrow" /></button>
				</div>
			</div>
			{!!warnings?.length && (
				<div className={s.ocrWarning} role="alert">
					<strong>Đề có {questions.length} câu{sheet.pagesRead ? `. OCR đã đọc ${sheet.pagesRead} trang` : ''}. Hãy đối chiếu với bản gốc trước khi lưu.</strong>
					{warnings.map(warning => <p key={warning}>{warning}</p>)}
					<button className={s.link} onClick={() => setWarnings([])}>Đã đối chiếu bản gốc</button>
				</div>
			)}
			<div className={`${s.group} ${s.paneSwitch}`} ref={paneSwitch}>
				<button aria-pressed={!showBank} onClick={() => pane(false)}>Đề đang soạn</button>
				<button aria-pressed={showBank} onClick={() => pane(true)}>Kho câu hỏi</button>
			</div>
			<div className={`${s.workbench} ${showBank ? s.showBank : ''}`}>
				<section className={s.sheetEdit} aria-label="Đề đang soạn">
					<div className={s.metadata}>
						<label>Tên đề<input name="title" value={title} onChange={e => setTitle(e.target.value)} required maxLength={140} placeholder="Nhập tên đề" /></label>
						<label>Thời gian (phút)<input name="duration" type="number" min={1} required value={duration} onChange={e => setDuration(e.target.value)} /></label>
					</div>
					<div>
						<div className={`${s.between} ${s.wrap}`}>
							<h3>Câu trong đề <span className={s.tag}>{questions.length}</span></h3>
							<button className={`${s.link} ${s.textBlue}`} onClick={() => canLeaveDraft() && select(active, { type: 'short', text: '', answer: '' })}>
								<Icon name="plus" /> Viết câu mới
							</button>
						</div>
						<div className={`${s.flex} ${s.numStrip}`}>
							{questions.map((q, i) => (
								<button key={i} title={q.text} aria-label={`Câu ${i + 1}${validQuestion(q) ? '' : ', cần bổ sung'}`}
									aria-pressed={!draft && active === i} data-incomplete={!validQuestion(q)}
									onClick={() => canLeaveDraft() && select(i)}>{i + 1}</button>
							))}
						</div>
					</div>
					{!question ? <p className={s.bankEmpty}>Chọn câu trong kho hoặc bấm <b>Viết câu mới</b> để bắt đầu.</p> : (
						<div className={s.questionForm}>
							<div className={`${s.between} ${s.wrap}`}>
								<h2>{draft ? (draft.original.text ? 'Sửa bản sao' : 'Câu mới') : `Câu ${active + 1}`}</h2>
								{!validQuestion(question) && <small className={s.incomplete}>Cần bổ sung nội dung hoặc đáp án</small>}
								<div className={s.qactions}>
									<div className={s.select}>
										<select aria-label="Dạng câu hỏi" value={question.type} onChange={e => changeType(e.target.value as Question['type'])}>
											{Object.entries(types).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
										</select>
										<Icon name="down" />
									</div>
									{draft ? <button className={s.btn} onClick={() => select(active)}>Hủy</button> : (
										<>
											<button className={s.iconbtn} title="Nhân đôi câu" aria-label="Nhân đôi câu" onClick={() => select(active, question)}><Icon name="copy" /></button>
											<button className={`${s.iconbtn} ${s.removeQ}`} title="Xóa câu" aria-label="Xóa câu" onClick={() => {
												setQuestions(questions.filter((_, i) => i !== active));
												select(Math.max(0, Math.min(active, questions.length - 2)));
											}}><Icon name="bin" /></button>
										</>
									)}
								</div>
							</div>
							{!!notes.length && <div role="alert" className={s.ocrWarning}>
								<strong>Thay lời nhắc trong câu hỏi bằng hình hoặc mô tả tương ứng.</strong>
								{notes.map((note, i) => <p key={i}>{note}</p>)}
							</div>}
							<label>Nội dung câu hỏi
								<textarea ref={questionText} name="question" rows={4} value={question.text} onChange={e => edit({ text: e.target.value })} placeholder="Nhập câu hỏi…" required />
							</label>
							<div className={s.formLabel}>
								{question.parts ? 'Các mệnh đề và đáp án' : question.type === 'choice' ? 'Các phương án · Chọn đáp án đúng' : 'Đáp án đúng'}
								{question.parts ? question.parts.map((part, i) => {
									const update = (patch: Partial<typeof part>) => edit({ parts: question.parts?.map((p, j) => j === i ? { ...p, ...patch } : p) });
									return (
										<div className={s.part} key={i}>
											<label>Mệnh đề {part.label}
												<textarea rows={2} required value={part.content} onChange={e => update({ content: e.target.value })} />
											</label>
											<div className={`${s.flex} ${s.binary}`}>
												{['Đúng', 'Sai'].map(key => (
													<div key={key} className={s.answerOption}>
														<label><input type="radio" name={`part-${i}`} checked={part.answer === key}
															aria-label={`Mệnh đề ${part.label} · ${key}`} onChange={() => update({ answer: key })} />{key}</label>
													</div>
												))}
											</div>
										</div>
									);
								}) : question.type === 'short' ? (
									<input name="answer" aria-label="Đáp án đúng" required value={question.answer} placeholder="Nhập đáp án" onChange={e => edit({ answer: e.target.value })} />
								) : (
									<div className={question.options ? s.ansGrid : `${s.flex} ${s.binary}`}>
										{(question.options ? letters : ['Đúng', 'Sai']).map((key, i) => (
											<div key={key} className={s.answerOption}>
												<label>
													<input type="radio" aria-label={`Chọn ${key}`} name="key" value={key} checked={question.answer === key} onChange={() => edit({ answer: key })} />
													{key}
												</label>
												{question.options && <input aria-label={`Phương án ${key}`} value={question.options[i]} required
													onChange={e => edit({ options: question.options?.map((v, j) => j === i ? e.target.value : v) })} />}
											</div>
										))}
									</div>
								)}
							</div>
							<div className={`${s.between} ${s.bottomEdit}`} ref={draftActions}>
								{reminder.text ? <small key={reminder.shown} role="alert" className={s.incomplete}>{reminder.text}</small> : draft && <small>{DRAFT_REMINDER}</small>}
								<button className={s.btn} onClick={storeQuestion}><Icon name="book" /> Lưu vào kho</button>
								{draft && <button className={`${s.btn} ${s.primary}`} onClick={() => {
									if (!validQuestion(question)) return remind('Nhập đủ nội dung, phương án và đáp án trước khi thêm.');
									add([question], true);
								}}><Icon name="plus" /> Thêm vào đề</button>}
							</div>
						</div>
					)}
				</section>
				<QuestionBank tab={tab} setTab={setTab} initialTopic={initialTopic} sheet={sheet} catalog={catalog} worksheets={worksheets} questions={questions} mine={mine}
					onAdd={add} onOpen={i => canLeaveDraft() && select(i)} onCopy={q => canLeaveDraft() && select(active, q)} />
			</div>
			{preview && <WorksheetPreview title={title} duration={Number(duration)} questions={questions} onClose={() => setPreview(false)} />}
		</>
	);
}

function QuestionBank({ tab, setTab, initialTopic, sheet, catalog, worksheets, mine, questions, onAdd, onOpen, onCopy }: {
	tab: Tab;
	initialTopic?: Props['initialTopic'];
	setTab: (tab: Tab) => void;
	sheet: Worksheet;
	catalog: Props['catalog'];
	worksheets: Worksheet[];
	mine: Question[];
	questions: Question[];
	onAdd: (items: Question[]) => void;
	onOpen: (index: number) => void;
	onCopy: (item: Question) => void;
}) {
	const { file } = sheet;
	const [exam, setExam] = useState('');
	const [topic, setTopic] = useState(initialTopic?.id ?? '');
	const [retry, setRetry] = useState(0);
	const topicList = useLoad(async () => (await getTeacherQuestions()).topics, [], [retry]);
	const topics = initialTopic && !topicList.data.some(t => t.id === initialTopic.id)
		? [{ ...initialTopic, count: 0 }, ...topicList.data] : topicList.data;
	const [search, setSearch] = useState('');
	const [revealed, setRevealed] = useState<Question | null>(null);
	const [url, setUrl] = useState('');
	const sources = worksheets.map((item, i) => ({ ...item, key: item.documentId ?? `local-${i}` }));
	const byExam = tab === 'exam';
	const selected = sources.find(item => item.key === (exam || sheet.documentId)) ?? sources.find(item => item.documentId) ?? sources[0];
	const topicId = topic || topics[0]?.id;
	const original = sheet.documentId && selected?.documentId === sheet.documentId;
	const local = original ? sheet.questions : selected?.questions;
	const documentId = byExam && !local ? selected?.documentId : undefined;
	const remote = useQuestions(byExam ? 'exam' : 'topic', tab === 'topic' ? topicId : documentId);
	const source = tab === 'mine' ? mine : (byExam ? local : undefined) ?? remote.questions ?? [];
	const list = byExam ? catalog : tab === 'topic' ? topicList : null;
	const error = remote.error || list?.error;
	const loading = remote.loading || list?.loading;
	const query = fold(search.trim());
	const found = query ? source.filter(q => fold([q.text, ...(q.options ?? []), ...(q.parts ?? []).map(p => p.content), q.sourceTitle].join(' ')).includes(query)) : source;
	const position = (q: Question) => questions.findIndex(item => sameQuestion(item, q));

	useEffect(() => {
		if (!file) return;
		const link = URL.createObjectURL(file);
		setUrl(link);
		return () => URL.revokeObjectURL(link);
	}, [file]);

	useEffect(() => setSearch(''), [tab, exam, topic, mine]);

	return (
		<section className={s.bank} aria-label="Kho câu hỏi">
			<div className={s.between}><h2>Kho câu hỏi</h2><small>Toán THPT</small></div>
			<div className={s.bankTabs}>
				{(Object.keys(tabs) as Tab[]).map(key => (key !== 'original' || file) && (
					<button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{tabs[key]}</button>
				))}
			</div>
			{file && tab === 'original' ? (
				<div className={s.original}>
					<div className={`${s.between} ${s.sourceHeading}`}>
						<span>{file.name}</span>
						{url && <a href={url} target="_blank" rel="noopener noreferrer">Mở bản gốc ↗</a>}
					</div>
					<div className={s.sheetPreview}>
						{url && (file.type === 'application/pdf' ? <iframe title="Đề gốc PDF" src={url} /> : <img alt="Ảnh đề gốc" src={url} />)}
					</div>
					<small>Đối chiếu câu hỏi và đáp án với bản gốc trước khi lưu.</small>
				</div>
			) : (
				<>
					<div className={s.bankFilters}>
						{tab !== 'mine' && (
							<div className={`${s.select} ${s.withIcon}`}>
								<Icon name={byExam ? 'book' : 'layers'} className={s.lead} />
								<select aria-label={byExam ? 'Chọn đề nguồn' : 'Chọn chuyên đề'} value={(byExam ? selected?.key : topicId) ?? ''}
									onChange={e => (byExam ? setExam : setTopic)(e.target.value)}>
									{byExam ? sources.map(item => <option key={item.key} value={item.key}>{item.title}{!item.documentId && ' · Đã soạn'}</option>) :
										topics.map(item => <option key={item.id} value={item.id}>{item.name} · {item.count} câu</option>)}
								</select>
								<Icon name="down" />
							</div>
						)}
						<label className={s.search}>
							<Icon name="search" />
							<input type="search" placeholder="Tìm nội dung câu hỏi…" aria-label="Tìm nội dung câu hỏi" value={search} onChange={e => setSearch(e.target.value)} />
						</label>
					</div>
					<div className={`${s.between} ${s.bankInfo}`}>
						<small aria-live="polite">{loading ? 'Đang tải…' : `${found.length} câu hỏi`}</small>
						{byExam && !query && <button className={`${s.link} ${s.textBlue} ${s.bulkAdd}`} disabled={found.every(q => position(q) >= 0)}
							onClick={() => onAdd(found)}><Icon name="plus" /> Thêm cả đề</button>}
					</div>
					<div className={s.bankList} key={`${tab}-${exam}-${topic}-${query}`}>
						{found.map(q => {
							const index = position(q);
							const number = q.number ?? source.indexOf(q) + 1;
							return (
								<article key={source.indexOf(q)} className={s.bankRow}>
									<div className={s.qmeta}>
										<b>{q.section && ['I', 'II', 'III'].includes(q.section) && `${q.section} · `}Câu {String(number).padStart(2, '0')}</b> · {types[q.type]}
										{q.sourceTitle && <span>{q.sourceTitle}</span>}
										{!validQuestion(q) && <span className={s.incomplete}>Cần bổ sung</span>}
									</div>
									<button className={s.bankText} onClick={() => onCopy(q)} title="Bấm để sửa bản sao">
										<QuestionText item={q} />
									</button>
									{revealed === q && <div className={s.answerHint}><Answer item={q} /></div>}
									<div className={`${s.between} ${s.wrap}`}>
										<div className={`${s.flex} ${s.gap}`}>
											<button className={s.link} aria-expanded={revealed === q} onClick={() => setRevealed(revealed === q ? null : q)}>
												<Icon name="eye" /> Đáp án
											</button>
											<button className={s.link} onClick={() => onCopy(q)}><Icon name="pencil" /> Sửa bản sao</button>
										</div>
										{index < 0 ? (
											<button className={s.btn} onClick={() => onAdd([q])}><Icon name="plus" /> Thêm</button>
										) : (
											<button className={`${s.btn} ${s.inSheet}`} onClick={() => onOpen(index)}><Icon name="check" /> Câu {index + 1}</button>
										)}
									</div>
								</article>
							);
						})}
						{error && <div className={s.bankEmpty} role="alert">{error}
							<button className={s.btn} onClick={remote.error ? remote.retry : byExam ? catalog.retry : () => setRetry(v => v + 1)}>Thử lại</button>
						</div>}
						{!loading && !error && !found.length && <p className={s.bankEmpty}>{query ? 'Không tìm thấy câu phù hợp.' : tab === 'mine' ?
							'Chọn “Lưu vào kho” ở câu đang soạn để dùng lại tại đây.' : 'Chưa có câu hỏi.'}</p>}
					</div>
				</>
			)}
		</section>
	);
}
