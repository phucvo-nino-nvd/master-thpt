'use client';

import { usePathname, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { CamelLoading } from '@/components/camel-loading';
import page from '@/components/page.module.css';
import { ExamRoom, QUEST_MODES } from '@/features/exams/exam-room';
import { useLoad } from '@/lib/api';
import { Exam, HistoryMode, getDocument, getQuestTest, getReview } from '@/shared/api/client';

export default function ExamPage() {
	const id = decodeURIComponent(usePathname().split('/')[2]);
	const searchParams = Object.fromEntries(useSearchParams());
	const mode = (searchParams.mode ?? 'exam') as HistoryMode;
	const limit = Number(searchParams.limit) || undefined;
	const questionId = mode === 'practice' && id !== 'guest' && !id.startsWith('assignment:') ? searchParams.question : undefined;
	// Remount before fetching so a previous exercise never flashes under a new URL.
	return <ExamLoader key={JSON.stringify([id, mode, limit, questionId, searchParams.retake])}
		id={id} mode={mode} limit={limit} questionId={questionId} retake={!!searchParams.retake} />;
}

function ExamLoader({ id, mode, limit, questionId, retake }: {
	id: string; mode: HistoryMode; limit?: number; questionId?: string; retake: boolean;
}) {
	const guestExam = () =>
		fetch(`/guest/12-${mode}.json`).then((res) => (res.ok ? (res.json() as Promise<Exam>) : Promise.reject(res)));
	const load = () =>
		id === 'guest' ? guestExam() : mode === 'review' ? getReview() : QUEST_MODES.includes(mode) ? getQuestTest(id) : getDocument(id);
	const { data: exam, loading, error } = useLoad<Exam | null>(load, null, [id, mode, limit]);

	if (loading) return <CamelLoading title="Đang mở phòng thi…" />;

	if (questionId) {
		const question = exam?.questions.find(entry => entry.id === questionId);
		if (exam && question) {
			return <ExamRoom exam={{ ...exam, questions: [question], total_questions: 1 }} mode="practice" focusedPractice />;
		}
		// The learner may have finished it in a second tab. Do not silently substitute another question.
		return (
			<main className={page.main}>
				<div className={page.inner}>
					<p className={page.empty} role="status">{error || 'Câu này không còn trong danh sách cần luyện.'}</p>
					<Link href="/history">Xem bài đã làm</Link> · <Link href="/practice">Chọn bài khác</Link>
				</div>
			</main>
		);
	}

	if (!exam?.questions.length) {
		return (
			<main className={page.main}>
				<div className={page.inner}>
					{error ? <div className={page.error}>{error}</div> : <div className={page.empty}>Bài này chưa có câu hỏi.</div>}
				</div>
			</main>
		);
	}

	return <ExamRoom exam={limit ? { ...exam, questions: exam.questions.slice(0, limit) } : exam}
		mode={mode} limit={limit} retake={retake} />;
}
