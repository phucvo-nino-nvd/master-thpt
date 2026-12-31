import { useEffect, useRef, useState, type FormEvent } from 'react';
import { cases } from './sample';
import { Icon } from './ui';
import s from './teacher.module.css';

type Question = { question: string; answer: string };

export type Worksheet = {
	title: string;
	duration: number;
	count: number;
	questions?: Question[];
	file?: File;
};

type Props = { sheet?: Worksheet; onSave: (next: Worksheet) => void; onClose: () => void };
const formats = ['application/pdf', 'image/png', 'image/jpeg', 'image/webp'];

export function WorksheetEditor({ sheet, onSave, onClose }: Props) {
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
		setSource({ file, title: file.name.replace(/\.[^.]+$/, ''), duration: 15, count: 1 });
	}

	function sample() {
		const questions = cases.map(({ head, key }) => ({ question: head, answer: key }));
		setSource({ title: 'Ôn tập xác suất và cực trị', duration: 10, count: questions.length, questions });
	}

	return (
		<main className={`${s.page} ${s.sheetEditor}`}>
			{source ? <Review sheet={source} onSave={onSave} onClose={onClose} /> : (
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
						<p className={s.finePrint}>Tệp chỉ mở trên máy của bạn. Dùng đề mẫu để thử sửa kết quả OCR minh họa.</p>
					</section>
				</>
			)}
		</main>
	);
}

function Review({ sheet, onSave, onClose }: Props & { sheet: Worksheet }) {
	const { file, title, duration } = sheet;
	const [url, setUrl] = useState('');
	const [rows, setRows] = useState(() => (sheet.questions ?? [{ question: '', answer: '' }]).map((item, id) => ({ ...item, id })));
	const nextId = useRef(rows.length);

	useEffect(() => {
		if (!file) return;
		const link = URL.createObjectURL(file);
		setUrl(link);
		return () => URL.revokeObjectURL(link);
	}, [file]);

	function submit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		const form = event.currentTarget;
		for (const field of form.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>('input, textarea')) {
			field.value = field.value.trim();
		}
		if (!form.reportValidity()) return;
		const data = new FormData(form);
		const answers = data.getAll('answer');
		const questions = data.getAll('question').map((question, i) => ({ question: String(question), answer: String(answers[i]) }));
		onSave({ file, title: String(data.get('title')), duration: Number(data.get('duration')), count: questions.length, questions });
	}

	const save = <button className={`${s.btn} ${s.primary}`} type="submit" form="editExam">Lưu và chọn đề</button>;
	return (
		<>
			<div className={s.heading}>
				<h1>Chỉnh sửa đề</h1>
				<div className={s.editActions}><button type="button" className={s.btn} onClick={onClose}>Hủy</button>{save}</div>
			</div>
			<div className={s.reviewSheet}>
				<section className={s.sheetSource}>
					<div className={`${s.between} ${s.sourceHeading}`}>
						<span>{file?.name ?? 'Đề mẫu · Bản gốc'}</span>
						{url && <a href={url} target="_blank" rel="noopener noreferrer">Mở bản gốc ↗</a>}
					</div>
					<div className={s.sheetPreview}>
						{!file ? (
							<div className={s.examPaper}>
								<header><strong>PHIẾU ÔN TẬP TOÁN 12</strong><br />Trắc nghiệm đúng sai</header>
								{cases.map((item, i) => <p key={i}><strong>Câu {i + 1}.</strong> {item.head}</p>)}
							</div>
						) : url && (file.type === 'application/pdf' ? <iframe title="Đề gốc PDF" src={url} /> : <img alt="Ảnh đề gốc" src={url} />)}
					</div>
				</section>
				<form className={s.sheetEdit} id="editExam" onSubmit={submit}>
					<div className={s.metadata}>
						<label>Tên đề<input name="title" defaultValue={title} required maxLength={140} /></label>
						<label>Thời gian (phút)<input name="duration" defaultValue={duration} type="number" min={1} required /></label>
					</div>
					<p className={s.finePrint}>{file ? 'Bản mẫu chưa chạy OCR cho tệp riêng. Nhập nội dung và đáp án theo bản gốc bên cạnh.' : 'Kết quả OCR minh họa. Bạn có thể sửa nội dung và đáp án trước khi lưu.'}</p>
					<div>
						{rows.map(({ id, question, answer }, i) => (
							<section key={id} className={s.itemEditor}>
								<div className={s.between}>
									<h3>Câu {i + 1}</h3>
									{rows.length > 1 && <button type="button" className={s.link} onClick={() => setRows(rows.filter(item => item.id !== id))}>Xóa câu</button>}
								</div>
								<label>Nội dung câu hỏi<textarea name="question" rows={4} defaultValue={question} autoFocus={id >= sheet.count} required placeholder="Nhập câu hỏi và các phương án nếu có" /></label>
								<label>Đáp án<input name="answer" defaultValue={answer} required placeholder="Ví dụ A, Đúng hoặc 0,75" /></label>
							</section>
						))}
						<button type="button" className={`${s.btn} ${s.addItem}`} onClick={() => setRows([...rows, { id: nextId.current++, question: '', answer: '' }])}>+ Thêm câu hỏi</button>
					</div>
					<div className={s.saveBar}>{save}</div>
				</form>
			</div>
		</>
	);
}
