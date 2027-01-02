import { useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { initialsOf } from '@/components/account-provider';
import { BookIcon, CheckIcon, ChecklistIcon, ChevronLeftIcon, PencilIcon, SearchIcon } from '@/components/icons';
import { score } from '@/lib/format';
import s from './teacher.module.css';

export const fmt = (value: number | null) => value === null ? '—' : score(value);

const icons = {
	book: BookIcon,
	folder: ChecklistIcon,
	left: ChevronLeftIcon,
	search: SearchIcon,
	check: CheckIcon,
	pencil: PencilIcon,
	plus: 'M12 5v14M5 12h14',
	school: 'M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6M12 4V2m-9 9 9-7 9 7M13.5 10a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
	chevrons: 'm7 9 5-5 5 5m-10 6 5 5 5-5',
	invite: 'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 20v-1c0-6 14-6 14 0v1m3-13v6m-3-3h6',
	refresh: 'M20 10a8 8 0 0 0-13.7-4L3 9m0-6v6h6m-5 5a8 8 0 0 0 13.7 4l3.3-3m0 6v-6h-6',
	more: 'M5 12h.1M12 12h.1M19 12h.1',
	eye: 'M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
	copy: 'M10 8h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2v-9q0-2 2-2ZM16 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v10a1 1 0 0 0 1 1h1',
	bin: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
	graph: 'M4 3v17h17M7 13l4-4 4 3 6-7m-5 0h5v5',
	users: 'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21v-2c0-6 14-6 14 0v2M16 4q6 3 0 7m2 4q4 1 4 6',
	layers: 'm2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
	clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2',
	watch: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v6m0 4v-1',
	right: 'm9 6 6 6-6 6',
	down: 'm6 9 6 6 6-6',
	arrow: 'M3 12h18m-6-6 6 6-6 6',
	close: 'm6 6 12 12M6 18 18 6',
	upload: 'M12 15V3m-5 5 5-5 5 5M4 14v4a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-4',
};

export function Icon({ name, className = '' }: { name: keyof typeof icons; className?: string }) {
	const style = `${s.ic} ${className}`;
	const Glyph = icons[name];
	if (typeof Glyph !== 'string') return <Glyph className={style} />;
	return <svg className={style} viewBox="0 0 24 24" aria-hidden="true"><path d={Glyph} /></svg>;
}

export function Face({ name, large = false }: { name: string; large?: boolean }) {
	return <span aria-hidden="true" className={large ? `${s.face} ${s.lg}` : s.face}>{initialsOf(name)}</span>;
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
	const ref = useRef<HTMLDialogElement>(null);
	const id = useId();
	// Close before React removes the element, so focus returns to the opener.
	useLayoutEffect(() => {
		const dialog = ref.current!;
		dialog.showModal();
		return () => dialog.close();
	}, []);

	return (
		<dialog ref={ref} aria-labelledby={id} className={s.dialog} onCancel={event => { event.preventDefault(); onClose(); }}
			onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
			<div className={s.dialogHead}>
				<h2 id={id}>{title}</h2>
				<button className={s.iconbtn} type="button" aria-label="Đóng" onClick={onClose}><Icon name="close" /></button>
			</div>
			<div className={s.content}>{children}</div>
		</dialog>
	);
}
