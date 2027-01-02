import type { Classroom, IngestState, ProcessingSnapshot } from '../shared/api/client';

export function dueAssignments(classes: Classroom[], now: number, grading?: string | null) {
	return classes.flatMap(room => (room.assignments ?? []).flatMap(work => {
		if (!work.deadline || work.submitted || work.id === grading) return [];
		const left = Date.parse(work.deadline) - now;
		return left > 0 && left <= 3600000
			? [{ id: work.id, title: work.title, room: room.name, deadline: work.deadline, left }] : [];
	})).sort((a, b) => a.left - b.left);
}

export function sourceHref(value: string) {
	try {
		const url = new URL(value);
		return ['https:', 'http:'].includes(url.protocol) ? url.href : null;
	} catch {
		return null;
	}
}

export function pendingSources(ingest: IngestState) {
	return [...new Map(ingest.batches.flatMap((batch) => batch.docs).map((source) => [source.url, source])).values()];
}

export function processingPhase(snapshot: ProcessingSnapshot | null, submitting: boolean) {
	if (submitting || snapshot?.grading.exam_id) return 'grading';
	const stage = snapshot?.practice.stage;
	// Another student's task: the server only says that it is running.
	if (stage === 'busy') return 'busy';
	if (stage === 'parser_agent') return 'parsing';
	if (stage === 'author_agent') return 'authoring';
	if (stage === 'item_bank') return 'indexing';
	if (stage) return 'finding';
	if (snapshot?.ingest.batches.some((batch) => batch.docs.length)) return 'approval';
	return 'idle';
}
