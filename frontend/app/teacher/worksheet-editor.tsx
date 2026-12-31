import { useEffect, useRef, useState } from 'react';
import { cases, fold, papers, sameQuestion, topics, validQuestion, type Question } from './sample';
import { Dialog, Icon } from './ui';
import s from './teacher.module.css';

const types = { choice: 'Trắc nghiệm', binary: 'Đúng / Sai', short: 'Trả lời ngắn' };
const letters = ['A', 'B', 'C', 'D'];
const tabs = { exam: 'Theo đề', topic: 'Theo chuyên đề', mine: 'Câu của tôi', original: 'Bản gốc' };
type Tab = keyof typeof tabs;

export type Worksheet = {
	title: string;
	duration: number;
	count: number;
	questions?: Question[];
	file?: File;
};

type Props = {
	sheet?: Worksheet;
	worksheets: Worksheet[];
	mine: Question[];
	onStore: (question: Question) => void;
	onDirty: (dirty: boolean) => void;
	onSave: (next: Worksheet) => void;
	onClose: () => void;
	notify: (message: string) => void;
};
const formats = ['application/pdf', 'image/png', 'image/jpeg', 'image/webp'];

export function WorksheetEditor(props: Props) {
	const { sheet, onClose } = props;
	const input = useRef<HTMLInputElement>(null);
	const [source, setSource] = useState(sheet);
	const [dragging, setDragging] = useState(false);
	const [error, setError] = useState('');

	function load(file?: File) {
		if (!file) return;
		if (!file.size || !formats.includes(file.type)) {
			setError('Chọn một tệp PDF hoặc ảnh JPG, PNG, WebP có nội dung.');
			return;
		}
		setSource({ file, title: file.name.replace(/\.[^.]+$/, ''), duration: 15, count: 0, questions: [] });
	}

	function sample() {
		const questions: Question[] = cases.map(({ head, key, topic }) => ({ text: head, answer: key, type: 'binary', topic }));
		setSource({ title: 'Ôn tập xác suất và cực trị', duration: 10, count: questions.length, questions });
	}

	return (
		<main className={`${s.page} ${s.sheetEditor} ${source ? s.composer : ''}`}>
			{source ? <Review {...props} sheet={source} /> : (
				<>
					<div className={s.heading}>
						<button type="button" className={s.link} onClick={onClose}><Icon name="left" /> Giao bài</button>
						<h1>Tải đề lên</h1>
					</div>
					<section className={s.uploadBox}>
						<input type="file" hidden ref={input} accept={formats.join(',')} onChange={e => load(e.target.files?.[0])} />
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
							<small>PDF, JPG, PNG hoặc WebP</small>
							<span className={s.btn}>Chọn tệp từ máy</span>
						</button>
						{error && <p role="alert" className={s.uploadError}>{error}</p>}
						<div className={`${s.flex} ${s.sampleLine}`}>
							<small>Chưa có tệp?</small>
							<button type="button" className={s.link} onClick={sample}>Dùng đề mẫu <Icon name="right" /></button>
						</div>
						<p className={s.finePrint}>Tệp chỉ mở trên máy của bạn. Bạn có thể xem bản gốc khi soạn câu hỏi.</p>
					</section>
				</>
			)}
		</main>
	);
}

function Review({ sheet, worksheets, mine, onStore, onDirty, onSave, onClose, notify }: Props & { sheet: Worksheet }) {
	const [title, setTitle] = useState(sheet.title);
	const [duration, setDuration] = useState(String(sheet.duration));
	const [questions, setQuestions] = useState(sheet.questions ?? []);
	const [active, setActive] = useState(0);
	const [draft, setDraft] = useState<{ original: Question; item: Question } | null>(null);
	const [tab, setTab] = useState<Tab>(sheet.file ? 'original' : 'exam');
	const [showBank, setShowBank] = useState(false);
	const [preview, setPreview] = useState(false);
	const [showKeys, setShowKeys] = useState(false);
	const answers = useRef<Partial<Record<Question['type'], Question>>>({});
	const paneSwitch = useRef<HTMLDivElement>(null);
	const questionText = useRef<HTMLTextAreaElement>(null);
	const question = draft?.item ?? questions[active];
	const dirty = !!draft || questions !== sheet.questions || title !== sheet.title || duration !== String(sheet.duration);

	useEffect(() => {
		window.scrollTo(0, 0);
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

	function canLeaveDraft() {
		if (!draft || draft.item === draft.original) return true;
		pane(false);
		notify('Thêm câu đang sửa vào đề, lưu vào kho hoặc bấm Hủy.');
		return false;
	}

	function select(index: number, copy?: Question) {
		answers.current = {};
		setDraft(copy ? { original: copy, item: copy } : null);
		setActive(index);
		pane(false);
	}

	function edit(patch: Partial<Question>) {
		const item = { ...question, ...patch };
		if (draft) setDraft({ ...draft, item });
		else setQuestions(questions.map((q, i) => i === active ? item : q));
	}

	function changeType(type: Question['type']) {
		answers.current[question.type] = question;
		const saved = answers.current[type];
		edit({ type, answer: saved?.answer ?? '', options: type === 'choice' ? saved?.options ?? ['', '', '', ''] : undefined });
	}

	function add(items: Question[], fromDraft = false) {
		if (!fromDraft && !canLeaveDraft()) return;
		const next = [...questions];
		for (const item of items) {
			if (!next.some(q => sameQuestion(q, item))) next.push(item);
		}
		const count = next.length - questions.length;
		if (!count) return notify('Câu hỏi đã có trong đề.');
		if (fromDraft) select(questions.length);
		else if (draft) setDraft(null);
		setQuestions(next);
		notify(`Đã thêm ${count} câu vào đề.`);
	}

	function storeQuestion() {
		if (!validQuestion(question)) return notify('Nhập đủ nội dung, phương án và đáp án trước khi lưu.');
		if (mine.some(q => sameQuestion(q, question))) return notify('Câu này đã có trong Câu của tôi.');
		onStore(question);
		if (draft) select(active);
		setTab('mine');
		notify('Đã lưu vào Câu của tôi.');
	}

	function submit(previewOnly: boolean) {
		pane(false);
		if (draft) return notify('Thêm câu đang sửa vào đề, lưu vào kho hoặc bấm Hủy.');
		if (!title.trim()) return notify('Nhập tên đề.');
		if (!Number.isInteger(Number(duration)) || Number(duration) < 1) return notify('Nhập thời gian theo số phút nguyên dương.');
		if (!questions.length) return notify('Thêm ít nhất một câu vào đề.');
		const invalid = questions.findIndex(q => !validQuestion(q));
		if (invalid >= 0) {
			select(invalid);
			return notify(`Kiểm tra nội dung và đáp án câu ${invalid + 1}.`);
		}
		if (previewOnly) {
			setShowKeys(false);
			setPreview(true);
		} else {
			onSave({ title: title.trim(), file: sheet.file, questions, count: questions.length, duration: Number(duration) });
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
								<button key={i} title={q.text} aria-label={`Câu ${i + 1}`} aria-pressed={!draft && active === i}
									onClick={() => canLeaveDraft() && select(i)}>{i + 1}</button>
							))}
						</div>
					</div>
					{!question ? <p className={s.bankEmpty}>Chọn câu trong kho hoặc bấm <b>Viết câu mới</b> để bắt đầu.</p> : (
						<div className={s.questionForm}>
							<div className={`${s.between} ${s.wrap}`}>
								<h2>{draft ? (draft.original.text ? 'Sửa bản sao' : 'Câu mới') : `Câu ${active + 1}`}</h2>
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
							<label>Nội dung câu hỏi
								<textarea ref={questionText} name="question" rows={4} value={question.text} onChange={e => edit({ text: e.target.value })} placeholder="Nhập câu hỏi…" required />
							</label>
							<div className={s.formLabel}>
								{question.type === 'choice' ? 'Các phương án · Chọn đáp án đúng' : 'Đáp án đúng'}
								{question.type === 'short' ? (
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
							<div className={`${s.between} ${s.bottomEdit}`}>
								<button className={s.btn} onClick={storeQuestion}><Icon name="book" /> Lưu vào kho</button>
								{draft && <button className={`${s.btn} ${s.primary}`} onClick={() => {
									if (!validQuestion(question)) return notify('Nhập đủ nội dung, phương án và đáp án trước khi thêm.');
									add([question], true);
								}}><Icon name="plus" /> Thêm vào đề</button>}
							</div>
						</div>
					)}
				</section>
				<QuestionBank tab={tab} setTab={setTab} file={sheet.file} worksheets={worksheets} questions={questions} mine={mine}
					onAdd={add} onOpen={i => canLeaveDraft() && select(i)} onCopy={q => canLeaveDraft() && select(active, q)} />
			</div>
			{preview && (
				<Dialog title={title} onClose={() => setPreview(false)}>
					<div className={`${s.between} ${s.wrap}`}>
						<small>{questions.length} câu · {duration} phút</small>
						<label className={`${s.flex} ${s.s}`}><input type="checkbox" checked={showKeys} onChange={e => setShowKeys(e.target.checked)} /> Hiện đáp án</label>
					</div>
					{questions.map((q, i) => (
						<section className={s.paperQ} key={i}>
							<b>Câu {i + 1}.</b> {q.text}
							{q.options?.map((value, j) => <div key={j}>{letters[j]}. {value}</div>)}
							{showKeys && <div><small>Đáp án đúng <b>{q.answer}</b></small></div>}
						</section>
					))}
				</Dialog>
			)}
		</>
	);
}

function QuestionBank({ tab, setTab, file, worksheets, mine, questions, onAdd, onOpen, onCopy }: {
	tab: Tab;
	setTab: (tab: Tab) => void;
	file?: File;
	worksheets: Worksheet[];
	mine: Question[];
	questions: Question[];
	onAdd: (items: Question[]) => void;
	onOpen: (index: number) => void;
	onCopy: (item: Question) => void;
}) {
	const [exam, setExam] = useState(0);
	const [topic, setTopic] = useState(0);
	const [search, setSearch] = useState('');
	const [revealed, setRevealed] = useState<Question | null>(null);
	const [url, setUrl] = useState('');
	const sources = [...papers, ...worksheets];
	const byExam = tab === 'exam';
	const source = byExam ? sources[exam].questions ?? [] : tab === 'mine' ? mine :
		papers.flatMap(paper => paper.questions.filter(q => q.topic === topic));
	const query = fold(search.trim());
	const topicName = (q: Question) => q.topic === undefined ? '' : topics[q.topic];
	const found = source.filter(q => fold([q.text, ...(q.options ?? []), topicName(q)].join(' ')).includes(query));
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
			<div className={s.between}><h2>Kho câu hỏi</h2><small>Toán 12</small></div>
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
					<small>Tệp chỉ hiển thị trên máy. Nhập câu hỏi bên trái hoặc chọn từ kho để ghép đề.</small>
				</div>
			) : (
				<>
					<div className={s.bankFilters}>
						{tab !== 'mine' && (
							<div className={`${s.select} ${s.withIcon}`}>
								<Icon name={byExam ? 'book' : 'layers'} className={s.lead} />
								<select aria-label={byExam ? 'Chọn đề nguồn' : 'Chọn chuyên đề'} value={byExam ? exam : topic}
									onChange={e => (byExam ? setExam : setTopic)(Number(e.target.value))}>
									{(byExam ? sources.map(item => item.title) : topics).map((label, i) => <option key={i} value={i}>{label}</option>)}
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
						<small aria-live="polite">{found.length} câu hỏi</small>
						{byExam && !query && <button className={`${s.link} ${s.textBlue} ${s.bulkAdd}`} disabled={found.every(q => position(q) >= 0)}
							onClick={() => onAdd(found)}><Icon name="plus" /> Thêm cả đề</button>}
					</div>
					<div className={s.bankList} key={`${tab}-${exam}-${topic}-${query}`}>
						{found.map(q => {
							const index = position(q);
							const info = tab === 'topic' ? papers.find(paper => paper.questions.includes(q))?.title : topicName(q);
							const number = source.indexOf(q) + 1;
							return (
								<article key={number} className={s.bankRow}>
									<div className={s.qmeta}>
										<b>Câu {String(number).padStart(2, '0')}</b> · {types[q.type]}{info && ` · ${info}`}
									</div>
									<button className={s.bankText} onClick={() => onCopy(q)} title="Bấm để sửa bản sao">
										{q.text}
										{q.options && <small>{q.options.map((option, i) => letters[i] + '. ' + option).join('　')}</small>}
									</button>
									{revealed === q && <div className={s.answerHint}>Đáp án đúng <b>{q.answer}</b></div>}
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
						{!found.length && <p className={s.bankEmpty}>{query ? 'Không tìm thấy câu phù hợp.' : 'Chọn “Lưu vào kho” ở câu đang soạn để dùng lại tại đây.'}</p>}
					</div>
				</>
			)}
		</section>
	);
}
