from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from contextvars import copy_context
from pathlib import Path
from sqlite3 import Connection
from threading import Lock, Thread
from typing import Any
from dotenv import load_dotenv
from langsmith import traceable
from tqdm import tqdm

import os

from roles.crawler.main import crawl
from roles.crawler.schema import CrawlerRequest
from roles.parser.main import parse_question
from roles.author.main import write_questions
from roles.teacher.main import evaluate
from roles.teacher.rubric import match_answer, settled
from roles.verifier.main import calculation_checks, verify
from roles.learner.db import attach_to as attach_learner_db, init_db as init_learner_db
from roles.learner.main import classify, diagnose_answer, restock_concept
from roles.learner.schema import ErrorDiagnosis
from roles.learner.service import MIN_QUESTIONS, apply_attempts, crawl_requests, knowledge_of, run_learner, stocked_count
from roles.tagger.main import BATCH_SIZE, node_names, save_tags, tag_with_llm
from scripts import bank_coverage
from common.schema import Document, Evaluation
from common.utils import normalized, write_json
from api.account import settings_of
from history.db import get_connection, init_db as init_history_db, user_deleted
from history.main import queue_docs, solved_question_ids, take_doc
from knowledge.bank.main import GENERATED_PREFIX, Item, build_item_bank, items_of, numbered, save_solution, source_urls


State = dict[str, Any]
Node = Callable[[State], State]


load_dotenv(override=True)

MAX_GRADING_WORKERS = int(os.getenv("MAX_GRADING_WORKERS", "8"))
ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"

def run(
    nodes: Sequence[Node],
    state: State,
    on_node: Callable[[str], None] | None = None,
) -> State:
    for node in nodes:
        if on_node is not None:
            on_node(node.__name__)

        state = {**state, **(node(state) or {})}

    return state


def mapped(fn: Callable[[Any], Any], items: Iterable[Any]) -> list[Any]:
    tasks = [(copy_context(), item) for item in items]

    with ThreadPoolExecutor(max_workers=MAX_GRADING_WORKERS) as pool:
        return list(pool.map(lambda task: task[0].run(fn, task[1]), tasks))


def graded(submission: dict) -> tuple[Evaluation, bool]:
    item, student_answer = submission["item"], submission["student_answer"]
    matched = match_answer(item, student_answer)

    if matched:
        return matched, False

    needs_review = not settled(item) and (item.type == "multiple_choice" or not item.solution)
    return evaluate(item, student_answer), needs_review


@traceable(name="Crawler", run_type="chain")
def crawler_agent(state: State) -> State:
    return {"crawled": crawl(state["request"])}


@traceable(name="Parser", run_type="chain")
def parser_agent(state: State) -> State:
    # PDF/Word URL -> Datalab OCR -> refined.json per document
    return {"refined_paths": parse_question(state["crawled"])}


@contextmanager
def can_publish(user_id: str | None) -> Iterator[bool]:
    """Serialize local file writes with deletion, outside the model calls."""
    if not user_id:
        yield True
        return
    init_history_db()
    with closing(get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        yield conn.execute("SELECT 1 FROM deleted_user WHERE user_id = ?", (user_id,)).fetchone() is None


@traceable(name="Author", run_type="chain")
def author_agent(state: State) -> State:
    request = state["request"]
    user_id = state["user_id"]
    count = MIN_QUESTIONS - stocked_count(request.concept, solved_question_ids(user_id=user_id), user_id=user_id)
    if user_id and user_deleted(user_id):
        return {"refined_paths": []}

    questions = write_questions(request.concept, request.grade, count)
    if not questions:
        return {"refined_paths": []}

    # Shared source metadata must never be built from a student's free text.
    wanted = normalized(request.concept)
    code, label = next(
        ((key, name) for key, name in node_names().items() if normalized(name) == wanted),
        (f"TOAN_{request.grade}", f"Toán lớp {request.grade}"),
    )
    source_url = f"{GENERATED_PREFIX}{code}"
    document = Document(
        source_url=source_url,
        title=f"Câu tự sinh: {label}",
        grade=request.grade,
        questions=numbered(questions, source_url),
    )

    # Windows forbids colons in directory names. Keep the public title and source ID unchanged.
    folder = f"Câu tự sinh - {code}" if os.name == "nt" else f"Câu tự sinh: {code}"
    path = ARTIFACTS / "data" / folder / "refined.json"
    with can_publish(user_id) as active:
        if not active:
            return {"refined_paths": []}
        write_json(path, document.model_dump())

    return {"refined_paths": [path]}


@traceable(name="Tagger", run_type="chain")
def tagger(items: list[Item], *, preview: bool = False) -> dict[str, list[str]]:
    tags: dict[str, list[str]] = {}
    failures: list[str] = []
    seen_ids: set[str] = set()

    for item in items:
        if item.id in seen_ids:
            raise ValueError(f"Duplicate item id: {item.id}")

        seen_ids.add(item.id)

    batches = [
        items[start:start + BATCH_SIZE]
        for start in range(0, len(items), BATCH_SIZE)
    ]

    for batch in tqdm(batches, unit="batch"):
        try:
            knowledge_ids = tag_with_llm(batch, allow_empty=preview)
        except ValueError as error:
            failures.extend(f"{item.id}: {error}" for item in batch)
            continue
        except Exception:
            if not preview:
                raise
            break

        for item, item_knowledge_ids in zip(batch, knowledge_ids):
            tags[item.id] = item_knowledge_ids

    if preview:
        return tags
    save_tags(tags)

    if failures:
        raise ValueError(
            f"Tagged {len(tags)}/{len(items)} items, "
            f"{len(failures)} failed:\n" + "\n".join(failures)
        )

    return tags


@traceable(name="Teacher", run_type="chain")
def teacher_agent(state: State) -> State:
    results = mapped(graded, state["submissions"])

    return {
        "evaluations": [evaluation for evaluation, _ in results],
        "needs_review": [needs_review for _, needs_review in results],
    }


@traceable(name="Verifier", run_type="chain")
def verifier_agent(state: State) -> State:
    if "transcript" in state:
        return {"checks": calculation_checks(state["transcript"])}

    def reviewed(args: tuple[dict, Evaluation, bool]) -> Evaluation:
        submission, evaluation, needs_review = args

        if not needs_review:
            return evaluation

        evaluation = verify(submission["item"], submission["student_answer"], evaluation)
        save_solution(submission["item"], submission["student_answer"], evaluation)
        return evaluation

    pending = zip(state["submissions"], state["evaluations"], state["needs_review"])

    return {"final_evaluations": mapped(reviewed, pending)}


def graded_attempts(state: State) -> list[dict]:
    return [
        {
            "question_id": submission["item"].id,
            "class_id": submission.get("class_id"),
            "type": submission["item"].type,
            "correct": evaluation.correct,
            "diagnosis": diagnosis.model_dump() if diagnosis else None,
        }
        for submission, evaluation, diagnosis in zip(
            state.get("submissions", []),
            state.get("final_evaluations", []),
            state.get("error_diagnoses", []),
        )
    ]


@traceable(name="Learner", run_type="chain")
def learner_agent(state: State) -> State:
    if "transcript" in state:
        prompt = state["prompt"]
        if checks := state.get("checks"):
            prompt += "\n\nVerifier arithmetic checks (SymPy). Allow for rounding and assess the setup separately.\n"
            prompt += "\n".join(checks)
        return classify(prompt, state["candidates"], ask_verifier="checks" not in state)

    if not state.get("user_id"):
        error_diagnoses = [None] * len(state["submissions"])
    else:
        def classified(args: tuple[dict, Evaluation, Evaluation]) -> Any:
            submission, teacher_evaluation, final_evaluation = args

            if final_evaluation.correct:
                return None

            return diagnose_answer(
                submission["item"],
                submission["student_answer"],
                teacher_evaluation,
                final_evaluation,
            )

        error_diagnoses = mapped(
            classified,
            zip(
                state["submissions"],
                state["evaluations"],
                state["final_evaluations"],
            ),
        )

    attempts = graded_attempts({**state, "error_diagnoses": error_diagnoses})
    if state.get("defer_learning"):
        return {"error_diagnoses": error_diagnoses, "pending_attempts": attempts}

    learned = run_learner(
        knowledge_id=state.get("knowledge_id"),
        attempts=attempts,
        user_id=state.get("user_id"),
    )
    return {**learned, "error_diagnoses": error_diagnoses, **restock_graded(state, attempts, learned["knowledge_states"])}


def restock_graded(state: State, attempts: list[dict], updated_states: list[dict]) -> State:
    if state.get("mode") == "exam":
        tags = knowledge_of([a["question_id"] for a in attempts if not a["correct"]])
        knowledge_ids = {key for keys in tags.values() for key in keys}
    else:
        knowledge_ids = {updated["knowledge_id"] for updated in updated_states}

    knowledge_id, concept = restock_concept(knowledge_ids, user_id=state.get("user_id"))
    if concept and state.get("mode") != "exam":
        Thread(target=stock_practice, args=(concept, state["user_id"]), daemon=True).start()

    return {"knowledge_id": knowledge_id, "concept": concept}


@contextmanager
def grading_transaction(state: State) -> Iterator[Connection | None]:
    """Keep the grading/model work outside the short history + progress write."""
    if "pending_attempts" not in state:
        yield None
        return

    init_history_db()
    with closing(get_connection()) as conn, conn:
        attach_learner_db(conn)
        conn.execute("BEGIN IMMEDIATE")
        yield conn


def save_learning(state: State, user_id: str, connection: Connection | None) -> None:
    if connection is not None:
        state["knowledge_states"], state["error_states"] = apply_attempts(
            state["pending_attempts"], user_id=user_id, connection=connection,
        )


@traceable(name="[INGEST]: Item Bank", run_type="chain")
def item_bank(state: State) -> State:
    items = []
    user_id = state.get("user_id")

    for path in state["refined_paths"]:
        document = Document.model_validate_json(
            Path(path).read_text(encoding="utf-8")
        )

        # Deduplicates against the existing bank, so this is append-only.
        with can_publish(user_id) as active:
            if not active:
                return {}
            items.extend(build_item_bank(document))

    # A previous import may have saved questions before tagging failed.
    if user_id and user_deleted(user_id):
        return {}
    init_learner_db()
    missing = set(bank_coverage.coverage()["missing"])
    try:
        tags = tagger([Item.model_validate(row) for row in items_of(missing)])
        return {"items": items, "tags": tags}
    finally:
        bank_coverage.report()


@traceable(name="[INGEST]: Content Ingestion", run_type="chain")
def ingest(
    request: CrawlerRequest,
    user_id: str | None = None,
    on_node: Callable[[str], None] | None = None,
) -> State:
    state = run((crawler_agent,), {"request": request, "user_id": user_id}, on_node)

    if user_id and user_deleted(user_id):
        return state

    if not state["crawled"].docs:
        return state if request.year else run((author_agent, item_bank), state, on_node)

    if user_id and settings_of(user_id).manual:
        queue_docs(state["crawled"], user_id)

        return state

    return run((parser_agent, item_bank), state, on_node)


progress: State | None = None
grading: dict[str, str] = {}
ingest_lock = Lock()


@contextmanager
def practice_progress(concept: str, stage: str = "planning", step: int = 0, *, user_id: str | None = None) -> Iterator[State | None]:
    global progress

    with ingest_lock:
        if user_id and user_deleted(user_id):
            yield None
            return
        progress = {"user_id": user_id, "concept": concept, "stage": stage, "step": step, "total": step}
        try:
            yield progress
        finally:
            progress = None


@traceable(name="[INGEST]: Manual Ingest", run_type="chain")
def approve(url: str, user_id: str) -> None:
    with practice_progress("", user_id=user_id) as running:
        if running is None:
            return
        batches = take_doc(url, user_id)
        running["total"] = len(batches)
        for step, crawled in enumerate(batches, start=1):
            running.update(concept=crawled.request.concept, step=step)

            run(
                (parser_agent, item_bank),
                {"crawled": crawled, "user_id": "admin"},
                lambda stage: running.update(stage=stage),
            )


def author_practice(concept: str, grade: int, user_id: str) -> None:
    with practice_progress(concept, "author_agent", 1, user_id=user_id) as running:
        if running is None:
            return
        run(
            (author_agent, item_bank),
            {"request": CrawlerRequest(grade=grade, concept=concept), "user_id": user_id},
            lambda stage: running.update(stage=stage),
        )


@traceable(name="[INGEST]: Practice Stocking", run_type="chain")
def stock_practice(
    concept: str,
    user_id: str | None = None,
    *,
    history_id: str | None = None,
    knowledge_id: str | None = None,
) -> None:
    with practice_progress(concept, user_id=user_id) as running:
        if running is None:
            return
        if history_id and knowledge_id:
            with get_connection() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS history_stock (
                        history_id TEXT NOT NULL REFERENCES history(id) ON DELETE CASCADE,
                        knowledge_id TEXT NOT NULL,
                        PRIMARY KEY (history_id, knowledge_id)
                    )
                """)
                if not conn.execute("""
                    SELECT 1 FROM history h
                    WHERE h.id = ? AND h.user_id = ? AND h.mode = 'exam'
                      AND NOT EXISTS (
                          SELECT 1 FROM history_stock WHERE history_id = h.id AND knowledge_id = ?
                      )
                """, (history_id, user_id, knowledge_id)).fetchone():
                    return

        solved = solved_question_ids(user_id=user_id) if user_id else solved_question_ids()
        requests = (
            crawl_requests(solved, source_urls(), concept, user_id=user_id)
            if user_id
            else crawl_requests(solved, source_urls(), concept)
        )
        running["total"] = len(requests)

        for step, request in enumerate(requests, start=1):
            request.exclude_urls = source_urls()
            running["step"] = step

            if user_id:
                ingest(request, user_id, lambda stage: running.update(stage=stage))
            else:
                ingest(request, on_node=lambda stage: running.update(stage=stage))

        if history_id and knowledge_id:
            with get_connection() as conn:
                conn.execute(
                    "INSERT INTO history_stock SELECT id, ? FROM history WHERE id = ? AND user_id = ?",
                    (knowledge_id, history_id, user_id),
                )


@traceable(name="[LEARNER]: Diagnose transcript", run_type="chain")
def diagnose_transcript(state: State) -> ErrorDiagnosis:
    state = run((learner_agent,), state)
    if state["needs_verification"]:
        state = run((verifier_agent,), state)
        if state["checks"]:
            state = run((learner_agent,), state)
            state["diagnosis"].arithmetic_checks = state["checks"]
    return state["diagnosis"]


@traceable(name="[GRADING]: Submission Grading", run_type="chain")
def grade_by_key(
    submissions: Sequence[dict], evaluations: list[Evaluation], *, user_id: str, defer_learning: bool = False,
) -> State:
    state = {"submissions": list(submissions), "final_evaluations": evaluations, "error_diagnoses": [None] * len(evaluations)}
    if defer_learning:
        state["pending_attempts"] = graded_attempts(state)
    else:
        run_learner(attempts=graded_attempts(state), user_id=user_id)

    return {**state, "total_score": round(sum(evaluation.score for evaluation in evaluations), 2)}


def grade(
    submissions: Sequence[dict], *, user_id: str | None = None, mode: str = "practice", defer_learning: bool = False,
) -> State:
    state = run(
        (teacher_agent, verifier_agent, learner_agent),
        {"submissions": list(submissions), "user_id": user_id, "mode": mode, "defer_learning": defer_learning},
    )

    return {
        **state,
        "total_score": round(
            sum(evaluation.score for evaluation in state["final_evaluations"]), 2
        ),
    }
