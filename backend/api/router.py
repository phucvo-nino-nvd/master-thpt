from __future__ import annotations

from asyncio import to_thread
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from sqlite3 import Error as SQLiteError, IntegrityError
from threading import Lock
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5
from zoneinfo import ZoneInfo
from datalab_sdk import DatalabError
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi_clerk_auth import (
    ClerkConfig,
    ClerkHTTPBearer,
    HTTPAuthorizationCredentials,
)
from typesafe_sdk import TypeSafeError

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import main
import os
import re
import stat
import time

from roles.learner import db as learner_db
from roles.learner.main import diagnose_transcripts
from roles.learner.schema import DiagnosisRequest
from roles.learner.service import GRADE, MIN_QUESTIONS, due_reviews, get_knowledge_graph, knowledge_of, learning_path, pending_of, placement_runs, questions_of, quest, quest_test, recurring_error, skip_review, stages, stocked_count
from roles.learner.voice import transcribe
from roles.parser.main import MAX_PDF_BYTES, SmartReaderNotConfigured, file_format, parse_question
from roles.teacher.main import chat, chat_model_name, explain, give_hint
from roles.teacher.rubric import answer_of, key_evaluation, maximum_score, score_on_ten
from roles.teacher.schema import CHAT_RESPONSE_LIMIT, ChatFeedback, ChatRequest, HintRequest, SolutionRequest, TTSRequest
from roles.teacher.voice import synthesize
from roles.tagger.main import node_names
from common.schema import Evaluation
from common.utils import CONFIG, normalized
from history import db as history_db
from history.main import attempted_exam_ids, delete_user_history, drop_doc, runs_of, get_answer, get_history, list_history, mistake_note, queued_docs, save_answer, save_chat_feedback, save_diagnoses, seconds_per_question, solved_question_ids, start_history, streak, wrong_feedback
from history.schema import HistoryCreated, HistoryDetail, HistoryItem, HistoryQuestion, HistoryRequest
from knowledge.bank.main import GENERATED_PREFIX, Item, bank_rows, document_to_items, items_of, load_items, unbalanced_math
from knowledge.graph.convert import node_map
from main import approve, author_practice, grade, grade_by_key, stock_practice
from .account import account_of, assignment_of, assignment_results, class_dashboard, class_grade, classes_of, create_class, invited_class, profile_of, remove_class_member, rotate_invite, save_account, save_assignment, settings_of
from .account import ERROR_PHRASES, push_public_key, remind_assignments, remove_subscription, save_subscription
from .schema import Account, AccountUpdate, AssignmentRequest, CheckRequest, ClassInvite, ClassJoin, ClassRequest, DocumentItem, GradingStatus, PracticeRequest, PracticeStatus, PracticeUpdate, PushSubscription, SubmitRequest, SubmitResponse

ROOT_DIR = Path(__file__).resolve().parents[2]
IMAGES_DIR = ROOT_DIR / "artifacts" / "data"
SECTION_ORDER = {"multiple_choice": 0, "true_false": 1, "short_answer": 2}
PRACTICE_CARD_LIMIT = CONFIG["practice"]["card_limit"]
PRACTICE_DURATION = CONFIG["practice"]["duration"]
CLERK_WEBHOOK_SECRET = os.getenv("CLERK_WEBHOOK_SECRET", "")
SECONDS_PER_QUESTION = (30, 90, 300)
graded: dict[str, GradingStatus] = {}
submitting: dict[str, SubmitRequest] = {}
submit_lock = Lock()


def document_id_of(source_url: str) -> str:
    return str(uuid5(NAMESPACE_URL, source_url))


def image_url(item: dict, image: dict) -> str:
    return f"/api/images/{item['source_title']}/{image['path']}"


def inline_image_urls(item: dict) -> str:
    content = item["content"]

    for image in item["images"]:
        content = content.replace(f"]({image['path']})", f"]({image_url(item, image)})")

    return content


def find_item(question_id: str) -> Item:
    item = next((item for item in load_items() if item["id"] == question_id), None)

    if not item:
        raise HTTPException(status_code=404, detail="Không tìm thấy câu hỏi.")

    return Item.model_validate(item)


def submission_of(question_id: str, student_answer: str | list[bool | None]) -> dict:
    return {"item": find_item(question_id), "student_answer": student_answer}


def class_work(user_id: str, exam_id: str, *, review: bool = False, preview: bool = False) -> dict:
    work = assignment_of(user_id, exam_id, review=review, preview=preview) if user_id else None
    if not work:
        raise HTTPException(404, "Không tìm thấy bài tập trong lớp của em.")
    return work


def item_for_user(question_id: str, user_id: str) -> Item:
    if not question_id.startswith("assignment:"):
        return find_item(question_id)
    work = class_work(user_id, question_id.rsplit(":", 1)[0], review=True)
    for item in work["items"]:
        if item["id"] == question_id:
            return Item.model_validate(item)
    raise HTTPException(404, "Không tìm thấy câu hỏi trong bài tập.")


def sse(events: Iterator[dict]) -> Iterator[str]:
    try:
        for event in events:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
    except Exception as error:
        logging.warning("Teacher stream interrupted: %s", type(error).__name__)
        yield 'data: {"type": "error", "content": "Phản hồi bị gián đoạn. Em thử lại nhé."}\n\n'


def list_documents(user_id: str | None = None) -> list[DocumentItem]:
    groups: dict[str, list[dict]] = {}
    for item in load_items():
        if item["source_url"].startswith(GENERATED_PREFIX):
            continue

        groups.setdefault(item["source_url"], []).append(item)

    attempted = attempted_exam_ids(user_id=user_id) if user_id else attempted_exam_ids()

    documents = []
    for source_url, group in groups.items():
        title = group[0]["source_title"]
        year_match = re.search(r"20\d{2}", title)
        document_id = document_id_of(source_url)

        documents.append(
            DocumentItem(
                id=document_id,
                title=title,
                subject="Toán",
                grade=group[0].get("grade") or 12,
                year=int(year_match.group()) if year_match else None,
                source=source_url,
                total_questions=len(group),
                duration=90,
                is_completed=document_id in attempted,
            )
        )

    return documents


def exam_of(exam_id: str, title: str, grade: int, duration_minutes: int, items: list[dict]) -> dict:
    if not exam_id.startswith("assignment:"):
        items.sort(key=lambda item: (SECTION_ORDER.get(item["type"], 9), int(item["number"])))

    return {
        "exam_id": exam_id,
        "title": title,
        "subject": "Toán",
        "grade": grade,
        "duration_minutes": duration_minutes,
        "total_questions": len(items),
        "questions": [
            {
                "id": item["id"],
                "section": item["section"],
                "number": int(item["number"]),
                "type": item["type"],
                "content": inline_image_urls(item),
                "options": item["options"],
                "parts": item["parts"],
                "images": [
                    {
                        "url": image_url(item, image),
                        "alt": image.get("alt"),
                    }
                    for image in item["images"]
                ],
                "answer": answer_of(Item.model_validate(item)),
            }
            for item in items
        ],
    }


def practice_sets(user_id: str | None = None, query: str = "") -> list[DocumentItem]:
    path = learning_path(user_id) if user_id else learning_path()
    nodes = node_map()
    pending = pending_of(
        [step["knowledge_id"] for step in path],
        solved_question_ids(user_id=user_id) if user_id else solved_question_ids(),
    )
    wanted = normalized(query)

    sets: list[DocumentItem] = []

    for step in path:
        knowledge_id = step["knowledge_id"]
        question_ids = pending.get(knowledge_id, [])

        if not question_ids:
            continue

        node = nodes[knowledge_id]

        if wanted and wanted not in normalized(node["name"]):
            continue

        sets.append(
            DocumentItem(
                id=knowledge_id,
                title=node["name"],
                subject="Toán",
                grade=node["introduced_grade"] or 12,
                source=knowledge_id,
                total_questions=len(question_ids),
                duration=PRACTICE_DURATION,
                is_completed=False,
            )
        )

        if len(sets) == PRACTICE_CARD_LIMIT:
            break

    return sets


def ingest_state(user_id: str) -> dict:
    return {"manual": settings_of(user_id).manual, "batches": queued_docs(user_id)}


def practice_status(user_id: str | None) -> PracticeStatus:
    progress = main.progress
    if progress is None:
        return PracticeStatus()
    if not user_id or progress.get("user_id") != user_id:
        return PracticeStatus(stage="busy")
    return PracticeStatus(**progress)


def reject_if_busy(user_id: str) -> None:
    status = practice_status(user_id)
    if status.stage:
        topic = f' cho "{status.concept}"' if status.concept else ""
        raise HTTPException(409, f"Đang nạp đề{topic}. Xong sẽ tự cập nhật, thử lại sau.")


def practice_set_of(
    knowledge_id: str,
    user_id: str | None = None,
    items: list[dict] | None = None,
) -> dict:
    node = node_map().get(knowledge_id)

    if node is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy đề thi.")

    if items is None:
        question_ids = set(
            pending_of(
                [knowledge_id],
                solved_question_ids(user_id=user_id) if user_id else solved_question_ids(),
            ).get(knowledge_id, [])
        )

        items = items_of(question_ids)

    if not items:
        raise HTTPException(status_code=404, detail="Phần này chưa có câu luyện tập.")

    return exam_of(
        knowledge_id,
        node["name"],
        node["introduced_grade"] or 12,
        PRACTICE_DURATION,
        items,
    )


def attempt_history_id(attempt_id: UUID, user_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"attempt:{user_id}:{attempt_id}"))


def grading_history(history_id: str, user_id: str) -> HistoryDetail | None:
    try:
        return get_history(history_id, user_id=user_id)
    except SQLiteError as error:
        raise HTTPException(503, "Chưa đọc được kết quả. Em hãy thử lại.") from error


def saved_grading(saved: HistoryDetail, request: SubmitRequest | None = None) -> GradingStatus:
    if request is not None and (
        (saved.exam_id, saved.mode) != (request.exam_id, request.mode)
        or {a.question_id: a.student_answer for a in request.answers} != {q.question_id: q.student_answer for q in saved.questions}
    ):
        raise HTTPException(409, "Lượt này đã được nộp với nội dung khác.")
    return GradingStatus(result=SubmitResponse(
        history_id=saved.history_id, exam_id=saved.exam_id,
        total_score=saved.total_score, correct_count=saved.correct_count,
        per_question={q.question_id: q.evaluation for q in saved.questions},
    ))


def recorded(request: SubmitRequest, submissions: list[dict], state: dict, user_id: str) -> SubmitResponse:
    history_id = attempt_history_id(request.attempt_id, user_id) if request.attempt_id else None
    with main.grading_transaction(state) as connection:
        if history_id and connection is not None:
            saved = get_history(history_id, user_id=user_id, connection=connection)
            if saved:
                return saved_grading(saved, request).result
        if connection is not None and request.exam_id.startswith("assignment:"):
            class_id = submissions[0]["class_id"] if submissions else None
            if not connection.execute("""
                SELECT 1 FROM class_assignments a
                JOIN classes c ON c.id = a.class_id
                JOIN assignment_members m ON m.assignment_id = a.id
                WHERE a.id = ? AND a.class_id = ? AND m.student_id = ?
            """, (request.exam_id, class_id, user_id)).fetchone():
                raise HTTPException(404, "Bài tập không còn trong lớp của em.")
        created = start_history(
            request.exam_id,
            request.mode,
            request.duration_seconds,
            user_id=user_id,
            history_id=history_id,
            answers=(
                (entry["item"].id, entry["student_answer"], evaluation, maximum_score(entry["item"]))
                for entry, evaluation in zip(submissions, state["final_evaluations"], strict=True)
            ),
            diagnoses={
                entry["item"].id: diagnosis
                for entry, diagnosis in zip(submissions, state.get("error_diagnoses", []))
                if entry.get("class_id") and diagnosis
            },
            connection=connection,
        )
        main.save_learning(state, user_id, connection)
    return SubmitResponse(
        exam_id=request.exam_id,
        history_id=created.history_id,
        total_score=score_on_ten(
            sum(evaluation.score for evaluation in state["final_evaluations"]),
            sum(maximum_score(submission["item"]) for submission in submissions),
        ),
        correct_count=sum(evaluation.correct for evaluation in state["final_evaluations"]),
        per_question={
            submission["item"].id: evaluation
            for submission, evaluation in zip(submissions, state["final_evaluations"])
        },
    )


def restock(mode: str, user_id: str) -> None:
    if mode not in ("checkpoint", "obstacle"):
        return

    nodes = node_map()

    for knowledge_id in quest(runs_of(user_id=user_id), user_id=user_id)["missing"]:
        stock_practice(nodes[knowledge_id]["name"], user_id)


def require_active_account(user_id: str) -> None:
    if user_id in history_db.deleted_users:
        raise HTTPException(410, "Tài khoản đã bị xóa.")


def release_submission(user_id: str, request: SubmitRequest | None = None) -> None:
    with submit_lock:
        if request is not None and submitting.get(user_id) is not request:
            return
        submitting.pop(user_id, None)
        main.grading.pop(user_id, None)


def cache_grading(user_id: str, request: SubmitRequest, status: GradingStatus) -> bool:
    if user_id in history_db.deleted_users:
        return False
    with submit_lock:
        if submitting.get(user_id) is not request:
            return False
        graded[user_id] = status
        return True


def restock_after_grade(state: dict) -> None:
    if state.get("pending_attempts") and "knowledge_states" in state:
        try:
            state.update(main.restock_graded(state, state["pending_attempts"], state["knowledge_states"]))
        except Exception:
            logging.exception("Could not plan practice after grading")


def diagnose_assignment(user_id: str, submissions: list[dict], result: SubmitResponse) -> None:
    for entry in submissions:
        if user_id in history_db.deleted_users:
            return
        item, answer = entry["item"], entry["student_answer"]
        evaluation = result.per_question[item.id]
        if evaluation.correct:
            continue
        if isinstance(answer, str):
            if evaluation.part_correct or not answer.strip(" ,\t\r\n"):
                continue
        elif not answer or len(answer) != len(evaluation.part_correct) or None in answer:
            continue

        try:
            diagnosis = main.diagnose_answer(item, answer, None, evaluation)
            if diagnosis:
                with history_db.get_connection() as conn:
                    save_diagnoses(conn, result.history_id, {item.id: diagnosis}, overwrite=False)
        except Exception as exc:
            logging.warning("Assignment diagnosis failed (%s)", type(exc).__name__)


def finish_grading(request: SubmitRequest, submissions: list[dict], user_id: str) -> None:
    if submitting.get(user_id) is not request:
        return

    def grade_if_active():
        if user_id in history_db.deleted_users or submitting.get(user_id) is not request:
            return None
        return grade(submissions, user_id=user_id, mode=request.mode, defer_learning=True)

    pool = None
    try:
        pool = ThreadPoolExecutor(max_workers=1)
        state = pool.submit(grade_if_active).result(timeout=300)
        if state is None:
            return
        result = recorded(request, submissions, state, user_id)
        if not cache_grading(user_id, request, GradingStatus(result=result)):
            return
    except Exception:
        if cache_grading(user_id, request, GradingStatus(error="Chưa chấm xong bài. Bấm Nộp lại để chấm tiếp.")):
            logging.exception("Exam grading failed")
        return
    finally:
        release_submission(user_id, request)
        if pool is not None:
            pool.shutdown(wait=False)

    restock_after_grade(state)
    if request.mode == "exam" and not request.guest and state.get("concept"):
        stock_practice(state["concept"], user_id, history_id=result.history_id, knowledge_id=state["knowledge_id"])
    restock(request.mode, user_id)


def signed_by_clerk(headers: dict, body: bytes) -> bool:
    message_id, timestamp = headers.get("svix-id", ""), headers.get("svix-timestamp", "")

    if not CLERK_WEBHOOK_SECRET.startswith("whsec_") or not message_id or not timestamp.isdigit() or abs(time.time() - int(timestamp)) > 300:
        return False

    key = base64.b64decode(CLERK_WEBHOOK_SECRET.removeprefix("whsec_"))
    expected = base64.b64encode(hmac.new(key, f"{message_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()).decode()

    return any(hmac.compare_digest(expected, signature.partition(",")[2]) for signature in headers.get("svix-signature", "").split())


async def reminder_loop():
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(remind_assignments, main.grading)
        except Exception as exc:
            logging.warning("Assignment reminder failed (%s)", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    history_db.init_db()
    learner_db.init_db()
    task = asyncio.create_task(reminder_loop())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=lifespan)


clerk_bearer = ClerkHTTPBearer(
    ClerkConfig(jwks_url=os.getenv("CLERK_JWKS_URL"))
)


def clerk_guard(
    creds: HTTPAuthorizationCredentials = Depends(clerk_bearer),
) -> HTTPAuthorizationCredentials:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(401, "Em cần đăng nhập lại.")
    return creds


def credential_user_id(creds: HTTPAuthorizationCredentials) -> str | None:
    decoded = getattr(creds, "decoded", None)

    return decoded.get("sub") if isinstance(decoded, dict) else None


def pro_guard(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> HTTPAuthorizationCredentials:
    if creds.decoded.get("pla") != "u:pro":
        raise HTTPException(status_code=402, detail="Tính năng này dành cho gói Pro.")

    return creds


@app.exception_handler(IntegrityError)
async def rejected_write(request: Request, error: IntegrityError) -> JSONResponse:
    if str(error) != history_db.DELETED_ACCOUNT:
        raise error
    return JSONResponse({"detail": "Tài khoản đã bị xóa."}, status_code=410)


class ExamImages(StaticFiles):
    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        image = Path(path)
        kind = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}.get(image.suffix.lower())
        if not kind or len(image.parts) != 3 or image.parent.name != "images":
            return "", None

        full_path, info = super().lookup_path(path)
        if not info or not stat.S_ISREG(info.st_mode) or Path(full_path) != Path(self.directory).resolve() / image:
            return "", None
        with open(full_path, "rb") as source:
            if file_format(source.read(12)) != kind:
                return "", None
        return full_path, info


if IMAGES_DIR.exists():
    app.mount("/api/images", ExamImages(directory=IMAGES_DIR), name="images")


def focus_of(reviews: list[dict], user_id: str | None) -> dict:
    floor, default, ceiling = SECONDS_PER_QUESTION
    seconds = min(ceiling, max(floor, seconds_per_question(user_id=user_id) or default))
    picked = [review["knowledge_id"] for review in reviews if review["question_id"]]

    if not picked:
        return {"knowledge": None, "reason": None, "seconds_per_question": seconds}

    knowledge_id = Counter(picked).most_common(1)[0][0]
    name = node_map().get(knowledge_id, {}).get("name") or "bài đã học"
    error = recurring_error(knowledge_id, user_id=user_id) if user_id else None
    phrase = ERROR_PHRASES.get(error["error_type"]) if error else None
    reason = (
        mistake_note(wrong_feedback(questions_of([knowledge_id]).get(knowledge_id, []), user_id=user_id))
        or (phrase and f"Vì em hay {phrase} ở phần {name}.")
        or f"Vì có vài câu phần {name} em làm chưa đúng."
    )

    return {"knowledge": name, "reason": reason, "seconds_per_question": seconds}


@app.get("/api/me", response_model=Account)
def get_me(creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> Account:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(status_code=401, detail="Cần đăng nhập để xem hồ sơ.")
    return account_of(user_id, "pro" if creds.decoded.get("pla") == "u:pro" else "free")


@app.patch("/api/me", response_model=Account)
def patch_me(
    request: AccountUpdate,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> Account:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(status_code=401, detail="Cần đăng nhập để sửa hồ sơ.")
    try:
        save_account(user_id, request)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return get_me(creds)


def class_user(creds: HTTPAuthorizationCredentials, role: str | None = None) -> tuple[str, AccountUpdate]:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(401, "Cần đăng nhập để sử dụng lớp học.")
    profile = profile_of(user_id)
    if role and profile.role != role:
        raise HTTPException(403, "Tài khoản không có quyền thực hiện thao tác này.")
    return user_id, profile


@app.get("/api/push/sw.js", include_in_schema=False)
def notification_worker() -> Response:
    return Response("""
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('push', event => {
    event.waitUntil(self.registration.showNotification('MASTER THPT', {
        body: 'Có bài tập chưa nộp sắp hết hạn. Mở Lớp học để xem.',
        icon: '/favicon.svg', tag: 'assignment-due', renotify: true
    }));
    event.waitUntil(recordReminder(Date.now()));
});
async function recordReminder(time) {
    try {
        const subscription = await self.registration.pushManager.getSubscription();
        const device = subscription?.toJSON().keys?.p256dh;
        if (!device) return;
        const cache = await caches.open('deadline-reminders');
        const path = '/api/push/sw.js?device=' + device;
        const previous = await cache.match(path);
        const times = previous ? await previous.json() : [];
        await cache.put(path, Response.json([time, ...times].slice(0, 20)));
    } finally {
        const tabs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
        for (const tab of tabs) tab.postMessage('assignment-due');
    }
}
self.addEventListener('notificationclick', event => {
    event.notification.close();
    event.waitUntil(self.clients.openWindow('/classes'));
});
""", media_type="application/javascript", headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-store"})


@app.get("/api/push/key")
def notification_key(creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> dict:
    class_user(creds, "student")
    return {"public_key": push_public_key()}


@app.put("/api/push/subscription", status_code=204)
def enable_notifications(request: PushSubscription, creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> None:
    user_id, _ = class_user(creds, "student")
    try:
        save_subscription(user_id, request.endpoint)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.delete("/api/push/subscription", status_code=204)
def disable_notifications(request: PushSubscription, creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> None:
    user_id, _ = class_user(creds, "student")
    remove_subscription(user_id, request.endpoint)


@app.get("/api/classes")
def get_classes(creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> list[dict]:
    user_id, profile = class_user(creds)
    return classes_of(user_id, profile)


@app.get("/api/classes/{class_id}/dashboard")
def get_class_dashboard(
    class_id: str, week: str | None = None, creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id, profile = class_user(creds, "teacher")
    try:
        monday = date.fromisoformat(week) if week is not None else None
        if monday and (monday.strftime("%G-W%V") != week or monday.year in (1, 9999)):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Tuần không hợp lệ.") from None
    dashboard = class_dashboard(user_id, class_id, monday, ZoneInfo(profile.settings.timezone), grading=main.grading.copy())
    if dashboard is None:
        raise HTTPException(404, "Không tìm thấy lớp.")
    return dashboard


@app.post("/api/classes")
def post_class(request: ClassRequest, creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> dict:
    user_id, profile = class_user(creds, "teacher")
    request.teacher_name = profile.name or request.teacher_name
    try:
        return create_class(user_id, request)
    except IntegrityError:
        raise HTTPException(409, "Tên lớp này đã có trong khối. Vui lòng chọn tên khác.") from None


@app.post("/api/classes/preview")
def preview_class(request: ClassInvite, creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> dict:
    user_id, _ = class_user(creds, "student")
    classroom = invited_class(user_id, request.code)
    if not classroom:
        raise HTTPException(404, "Không tìm thấy lớp. Em kiểm tra lại mã hoặc xin thầy cô lời mời mới nhé.")
    return classroom


@app.post("/api/classes/join")
def join_class(request: ClassJoin, creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> dict:
    user_id, profile = class_user(creds, "student")
    classroom = invited_class(user_id, request.code, profile.name or request.student_name)
    if not classroom:
        raise HTTPException(404, "Lời mời không còn hiệu lực. Em xin thầy cô mã lớp mới nhé.")
    return classroom


@app.post("/api/classes/{class_id}/invite")
def renew_class_invite(class_id: str, creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> dict:
    user_id, _ = class_user(creds, "teacher")
    code = rotate_invite(user_id, class_id)
    if not code:
        raise HTTPException(404, "Không tìm thấy lớp.")
    return {"invite_code": code}


def assignment_question_key(item: dict) -> tuple:
    text = inline_image_urls(item)
    for image in item["images"]:
        url = image_url(item, image)
        if f"]({url})" not in text:
            text += f"\n\n![{image.get('alt') or ''}]({url})"
    return (
        item["type"], text.strip(),
        tuple(sorted((o["label"], o["content"].strip()) for o in item["options"])),
        tuple((p["label"], p["content"].strip()) for p in item["parts"]),
    )


def tag_worksheet(items: list[dict], request: AssignmentRequest, exam_id: str, grade: int) -> dict[str, list[str]]:
    if request.document_id:
        originals = [q["id"] for q in items]
    else:
        sources = {
            assignment_question_key(item): item["id"] for item in load_items()
            if not item["source_url"].startswith(GENERATED_PREFIX)
        }
        originals = [sources.get(assignment_question_key(q), "") for q in items]

    known = knowledge_of([qid for qid in originals if qid])
    names = node_names()
    tags = [[k for k in known.get(qid, []) if k in names] for qid in originals]
    if request.tags is not None:
        if len(request.tags) != len(items) or any(k not in names for row in request.tags for k in row):
            raise HTTPException(422, "Chuyên đề không hợp lệ hoặc không khớp với đề bài.")
        tags = [existing or list(dict.fromkeys(row)) for existing, row in zip(tags, request.tags)]
    else:
        pending = []
        for i, q in enumerate(items):
            if tags[i]:
                continue
            item = Item.model_validate({**q, "grade": grade})
            if request.questions:
                source = request.questions[i]
                item.content = source.text
                if not source.parts:
                    item.parts = []
            pending.append(item)
        if pending:
            suggested = main.tagger(pending, preview=True)
            tags = [row or suggested.get(q["id"], []) for q, row in zip(items, tags)]

    missing = [
        {"index": i, "number": q["number"], "section": q["section"],
         "content": request.questions[i].text if request.questions else inline_image_urls(q)}
        for i, q in enumerate(items) if not tags[i]
    ]
    if missing:
        raise HTTPException(422, {
            "code": "missing_tags", "questions": missing, "tags": tags,
            "topics": [{"id": k, "name": names[k]} for k in sorted(names, key=names.get)],
        })

    private = {}
    for i, q in enumerate(items):
        if known.get(q["id"]) != tags[i]:
            q["id"] = f"{exam_id}:{i + 1}"
            private[q["id"]] = tags[i]
    return private


@app.post("/api/classes/{class_id}/assignments")
def post_assignment(
    class_id: str, request: AssignmentRequest, creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id, _ = class_user(creds, "teacher")
    try:
        grade = class_grade(user_id, class_id, request.member_ids)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if grade is None:
        raise HTTPException(404, "Không tìm thấy lớp của bạn.")
    exam_id = f"assignment:{uuid4()}"
    if request.document_id:
        items = [
            item for item in load_items()
            if not item["source_url"].startswith(GENERATED_PREFIX) and document_id_of(item["source_url"]) == request.document_id
        ]
        if not items:
            raise HTTPException(404, "Không tìm thấy đề trong kho đề chung.")
        items.sort(key=lambda item: (SECTION_ORDER.get(item["type"], 9), int(item["number"])))
        title, duration = items[0]["source_title"], 90
    else:
        items = request.items_of(exam_id)
        title, duration = request.title, request.duration
    tags = tag_worksheet(items, request, exam_id, grade)
    work = save_assignment(user_id, class_id, exam_id, title, duration, items, tags, request.member_ids, request.deadline)
    if not work:
        raise HTTPException(422, "Hãy kiểm tra lại lớp, danh sách học sinh và hạn nộp.")
    return work


@app.get("/api/classes/{class_id}/assignments/{assignment_id}/results")
def get_assignment_results(
    class_id: str, assignment_id: str, creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id, _ = class_user(creds, "teacher")
    grading = {student for student, exam in main.grading.copy().items() if exam == assignment_id}
    results = assignment_results(user_id, class_id, assignment_id, grading)
    if results is None:
        raise HTTPException(404, "Không tìm thấy phiếu trong lớp.")
    return results


@app.delete("/api/classes/{class_id}/members/{member_id}", status_code=204)
def delete_class_member(
    class_id: str, member_id: str, creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> None:
    user_id, _ = class_user(creds, "student" if member_id == "me" else "teacher")
    if not remove_class_member(user_id, class_id, member_id):
        raise HTTPException(404, "Không tìm thấy thành viên trong lớp.")


@app.get("/api/documents")
def get_documents(creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> list[DocumentItem]:
    return list_documents(creds.decoded["sub"])


@app.get("/api/documents/{document_id}")
def get_document(
    document_id: str,
    history_id: str = "",
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    if document_id.startswith("assignment:"):
        work = class_work(user_id, document_id, review=bool(history_id), preview=not history_id)
        exam = exam_of(document_id, work["title"], work["grade"], work["duration"], work["items"])
        if work["deadline"]:
            exam["deadline"] = work["deadline"]
        if history_id:
            reviewed = get_history(history_id, user_id=user_id)
            if not reviewed or reviewed.exam_id != document_id or not reviewed.questions:
                raise HTTPException(404, "Không tìm thấy bài đã nộp.")
        elif not work["owner"]:
            for question in exam["questions"]:
                question["answer"] = ""
                for part in question["parts"]:
                    part.pop("solution", None)
        return exam
    if history_id:
        reviewed = get_history_detail(history_id, creds)
        if reviewed.exam_id != document_id:
            raise HTTPException(status_code=404, detail="Không tìm thấy lượt làm bài.")

        ids = {answer.question_id for answer in reviewed.questions}
        items = [item for item in bank_rows() if item["id"] in ids]
        if not items or document_id_of(items[0]["source_url"]) != document_id:
            if document_id in node_map():
                return practice_set_of(document_id, user_id, items)
            name = next((item["name"] for stage in stages() for item in [*stage["stations"], stage] if item["id"] == document_id), document_id)
            return exam_of(document_id, name, GRADE, PRACTICE_DURATION, items)
    else:
        items = [item for item in load_items() if document_id_of(item["source_url"]) == document_id]
        if not items:
            return practice_set_of(document_id, user_id)

    return exam_of(
        document_id,
        items[0]["source_title"],
        items[0].get("grade") or 12,
        90,
        items,
    )


@app.get("/api/ingest")
def get_ingest(creds: HTTPAuthorizationCredentials = Depends(clerk_guard)) -> dict:
    return ingest_state(creds.decoded["sub"])


@app.post("/api/ingest/mode")
def post_ingest_mode(
    manual: bool,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = creds.decoded["sub"]
    save_account(user_id, AccountUpdate.model_validate({"settings": {"manual": manual}}))

    return ingest_state(user_id)


@app.delete("/api/ingest")
def delete_ingest(
    url: str,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = creds.decoded["sub"]
    drop_doc(url, user_id)

    return ingest_state(user_id)


@app.post("/api/ingest/approve")
def post_ingest_approve(
    background: BackgroundTasks,
    url: str | None = None,
    file: UploadFile | None = None,
    provider: Literal["datalab", "smartreader"] | None = None,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(401, "Cần đăng nhập để xử lý đề.")
    if file is None:
        if not url:
            raise HTTPException(422, "Cần tệp hoặc đường dẫn đề.")
        reject_if_busy(user_id)
        background.add_task(approve, url, user_id)
        return ingest_state(user_id)

    if url is not None:
        raise HTTPException(422, "Chỉ gửi tệp hoặc đường dẫn đề.")
    if profile_of(user_id).role != "teacher":
        raise HTTPException(403, "Chỉ giáo viên được tải đề lên.")
    if file.size is not None and file.size > MAX_PDF_BYTES:
        raise HTTPException(413, "Đề vượt quá giới hạn 32 MB.")
    data = file.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(413, "Đề vượt quá giới hạn 32 MB.")
    fmt = file_format(data)
    if not fmt:
        raise HTTPException(415, "Chọn tệp PDF hoặc ảnh JPG, PNG, WebP.")
    if provider == "smartreader" and fmt != "pdf":
        raise HTTPException(415, "SmartReader chỉ nhận PDF. Hãy chọn Datalab để đọc ảnh.")
    try:
        title = Path(file.filename or "Đề tải lên").stem
        document = parse_question(data, provider=provider, title=title, grade=GRADE)
    except SmartReaderNotConfigured as error:
        raise HTTPException(503, f"{error} Hãy chọn Datalab để đọc đề.") from None
    except (DatalabError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(502, "Không đọc được đề. Hãy thử lại hoặc chọn công cụ OCR khác.") from None
    for question in document.questions:
        if question.type in {"unknown", "free_response"}:
            question.type = "short_answer"
    items = [item.model_dump() for item in document_to_items(document, notices=document.warnings)]
    if not items:
        raise HTTPException(422, "Không nhận diện được câu hỏi trong tệp.")
    exam = exam_of(document_id_of(document.source_url), document.title, GRADE, 15, items)
    return {**exam, "pages_read": document.pages_read, "warnings": document.warnings}


@app.get("/api/review")
def get_review(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    zone = ZoneInfo(settings_of(user_id).timezone)
    runs = runs_of(user_id=user_id)
    answers = [answer for run in runs for answer in run["answers"]]
    knowledge_by_question = knowledge_of(sorted({answer["question_id"] for answer in answers}))
    reviews = due_reviews(answers, forced=skip_review(runs, knowledge_by_question))

    return {
        **exam_of(
            f"review:{datetime.now(zone).date()}",
            "Luyện tập hôm nay",
            12,
            PRACTICE_DURATION,
            items_of({review["question_id"] for review in reviews if review["question_id"]}),
        ),
        "focus": focus_of(reviews, user_id),
    }


@app.get("/api/quest")
def get_quest(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    runs = runs_of(user_id=user_id)
    state = quest(runs, user_id)
    placement = state["placement"]

    if placement["done"] and not placement_runs(runs):
        start_history(placement["start"], "placement", user_id=user_id)

    return state


@app.post("/api/quest/reset")
def post_quest_reset(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    start_history("reset", "placement", user_id=user_id)

    return quest(runs_of(user_id=user_id), user_id=user_id)


@app.post("/api/quest/start")
def post_quest_start(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    start_history(f"path:{GRADE}", "placement", user_id=user_id)

    return quest(runs_of(user_id=user_id), user_id=user_id)


@app.get("/api/quest/{item_id}")
def get_quest_test(
    item_id: str,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    test = quest_test(item_id, runs_of(user_id=user_id), user_id)

    if test is None:
        raise HTTPException(status_code=403, detail="Trạm này chưa mở.")

    return exam_of(
        test["id"],
        test["name"],
        test["grade"],
        PRACTICE_DURATION,
        items_of(set(test["question_ids"])),
    )


@app.get("/api/practice/status")
def get_practice_status(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> PracticeStatus:
    return practice_status(credential_user_id(creds))


@app.post("/api/practice/update")
def post_practice_update(
    request: PracticeRequest,
    background: BackgroundTasks,
    creds: HTTPAuthorizationCredentials = Depends(pro_guard),
) -> PracticeUpdate:
    query = request.request.strip()
    user_id = creds.decoded["sub"]
    require_active_account(user_id)

    if not query:
        raise HTTPException(status_code=422, detail="Nhập chủ đề cần tạo đề.")

    authoring = stocked_count(query, solved_question_ids(user_id=user_id), user_id=user_id) < MIN_QUESTIONS

    if authoring:
        reject_if_busy(user_id)
        wanted = normalized(query)
        grade = max((node["introduced_grade"] for node in node_map().values() if node["introduced_grade"] and wanted in normalized(node["name"])), default=GRADE)
        background.add_task(author_practice, query, grade, user_id)

    return PracticeUpdate(sets=practice_sets(user_id, query), authoring=authoring)


@app.get("/api/practice/sets")
def get_practice_sets(
    query: str,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> list[DocumentItem]:
    return practice_sets(creds.decoded["sub"], query.strip())


@app.post("/api/hints")
def post_hint(
    request: HintRequest,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> StreamingResponse:
    item = item_for_user(request.question_id, credential_user_id(creds))

    def events() -> Iterator[dict]:
        complete = False
        for event in give_hint(item, request.level, request.student_answer, request.previous_hint):
            yield event
            if event["type"] == "error":
                return
            if event["type"] == "content" and event["content"].strip():
                complete = True
        if complete:
            yield {"type": "done", "content": ""}

    return StreamingResponse(sse(events()), media_type="text/event-stream")


@app.get("/api/teacher/questions")
def get_teacher_questions(
    knowledge_id: str | None = None,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(status_code=401, detail="Cần đăng nhập để xem kho câu hỏi.")
    if profile_of(user_id).role != "teacher":
        raise HTTPException(status_code=403, detail="Kho câu hỏi chỉ dành cho giáo viên.")

    nodes = node_map()
    if knowledge_id is None:
        shared = {item["id"] for item in load_items() if not item["source_url"].startswith(GENERATED_PREFIX)}
        topics = []
        for key, ids in questions_of(list(nodes)).items():
            count = len(shared.intersection(ids))
            if count:
                topics.append({"id": key, "name": nodes[key]["name"], "count": count})
        topics.sort(key=lambda topic: topic["name"])
        return {"topics": topics, "questions": []}

    node = nodes.get(knowledge_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy chuyên đề.")

    ids = set(questions_of([knowledge_id]).get(knowledge_id, []))
    items = [item for item in items_of(ids) if not item["source_url"].startswith(GENERATED_PREFIX)]
    titles = {item["id"]: item["source_title"] for item in items}
    questions = exam_of(knowledge_id, node["name"], node["introduced_grade"] or GRADE, PRACTICE_DURATION, items)["questions"]
    for question in questions:
        question["source_title"] = titles[question["id"]]
    return {"topics": [], "questions": questions}


def reply_id_of(user_id: str, question_id: str, prompt: str, response: str, nonce: str) -> str:
    payload = json.dumps([nonce, user_id, question_id, prompt, response, chat_model_name()]).encode()
    return nonce + hmac.digest(history_db.feedback_key(), payload, "sha256").hex()


@app.post("/api/teacher/chat")
def post_teacher_chat(
    request: ChatRequest,
    creds: HTTPAuthorizationCredentials = Depends(pro_guard),
) -> StreamingResponse:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(401, "Em cần đăng nhập lại.")
    item = item_for_user(request.question_id, user_id) if request.question_id else None

    def events() -> Iterator[dict]:
        chunks = []
        pending = ""
        length = 0
        for event in chat(request.message, request.history, item, request.student_answer):
            if event["type"] == "content":
                length += len(event["content"])
                if length > CHAT_RESPONSE_LIMIT:
                    yield {"type": "error", "code": "response_too_long", "content": "Câu trả lời vượt quá 64.000 ký tự. Em hãy hỏi ngắn gọn hơn nhé."}
                    return
                pending += event["content"]
                if pending.endswith("\\") or unbalanced_math(pending):
                    continue
                chunks.append(pending)
                event = {"type": "content", "content": pending}
                pending = ""
            yield event
        if pending:
            raise ValueError("Incomplete chat formula")
        response = "".join(chunks)
        if item and response.strip():
            reply_id = reply_id_of(user_id, item.id, request.message, response, os.urandom(16).hex())
            yield {"type": "done", "content": "", "reply_id": reply_id}

    return StreamingResponse(sse(events()), media_type="text/event-stream")


@app.post("/api/teacher/feedback")
def post_teacher_feedback(
    request: ChatFeedback,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    if not isinstance(user_id, str) or not user_id.strip():
        raise HTTPException(401, "Em cần đăng nhập lại.")
    if request.rating is not None:
        expected = reply_id_of(user_id, request.question_id, request.prompt, request.response, request.reply_id[:32])
        if not hmac.compare_digest(request.reply_id, expected):
            raise HTTPException(403, "Không xác nhận được câu trả lời. Em thử hỏi lại nhé.")
    save_chat_feedback(user_id, request, chat_model_name())
    return {"ok": True}


@app.post("/api/voice/stt")
def post_voice_stt(
    audio: UploadFile,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict[str, str]:
    if not credential_user_id(creds):
        raise HTTPException(401, "Em cần đăng nhập lại.")

    return {"transcript": transcribe(audio)}


@app.post("/api/voice/tts")
def post_voice_tts(
    request: TTSRequest,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict[str, str]:
    if not credential_user_id(creds):
        raise HTTPException(401, "Em cần đăng nhập lại.")

    return {"audio_url": synthesize(request.text)}


@app.post("/api/learner/diagnose")
def post_learner_diagnose(
    request: DiagnosisRequest,
    background: BackgroundTasks,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = credential_user_id(creds)
    if not user_id:
        raise HTTPException(401, "Em cần đăng nhập lại.")

    history = get_history_detail(request.history_id, creds)
    answers = {answer.question_id: answer for answer in history.questions}
    transcripts = {entry.question_id: entry.transcript.strip() for entry in request.transcripts}
    if len(transcripts) != len(request.transcripts):
        raise HTTPException(422, "Mỗi câu chỉ nhận một lời giải thích.")
    for question_id in transcripts:
        if question_id not in answers:
            raise HTTPException(404, "Không tìm thấy câu hỏi trong lượt làm bài.")
        if answers[question_id].evaluation.correct:
            raise HTTPException(422, "Chỉ phân tích các câu trả lời sai.")

    source = class_work(user_id, history.exam_id, review=True)["items"] if history.exam_id.startswith("assignment:") else items_of(set(transcripts))
    items = {item["id"]: Item.model_validate(item) for item in source if item["id"] in transcripts}
    if items.keys() != transcripts.keys():
        raise HTTPException(404, "Không tìm thấy câu hỏi trong kho đề.")

    try:
        result = diagnose_transcripts(answers, items, transcripts, user_id=user_id, diagnose=main.diagnose_transcript)
    except (TypeSafeError, KeyError, ValueError):
        raise HTTPException(502, "Chưa phân tích được lời giải thích. Em thử lại nhé.") from None

    if history.exam_id.startswith("assignment:") and result["diagnoses"]:
        with history_db.get_connection() as conn:
            save_diagnoses(conn, history.history_id, result["diagnoses"])

    if (
        history.mode == "exam"
        and result["concept"]
        and any(d and d.knowledge_id for d in result["diagnoses"].values())
    ):
        background.add_task(
            stock_practice, result["concept"], user_id,
            history_id=request.history_id, knowledge_id=result["knowledge_id"],
        )

    return result


@app.post("/api/solutions")
def post_solution(
    request: SolutionRequest,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> StreamingResponse:
    answered = get_answer(
        request.history_id,
        request.question_id,
        user_id=creds.decoded["sub"],
    )

    if not answered:
        raise HTTPException(status_code=404, detail="Câu này chưa được chấm.")

    return StreamingResponse(
        sse(explain(item_for_user(request.question_id, creds.decoded["sub"]), answered.student_answer, answered.evaluation)),
        media_type="text/event-stream",
    )


@app.post("/api/history")
def post_history(
    request: HistoryRequest,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
    attempt_id: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> HistoryCreated:
    if request.exam_id.startswith("assignment:"):
        raise HTTPException(422, "Hãy nộp bài tập qua phòng thi.")
    user_id = creds.decoded["sub"]
    attempt_id = attempt_id or getattr(request, "attempt_id", None)
    if attempt_id and request.mode not in ("practice", "review"):
        raise HTTPException(422, "Chỉ dùng mã lượt làm bài khi tự luyện hoặc ôn tập.")
    history_id = attempt_history_id(attempt_id, user_id) if attempt_id else None
    try:
        return start_history(
            request.exam_id, request.mode, request.duration_seconds,
            user_id=user_id, history_id=history_id,
        )
    except IntegrityError:
        saved = grading_history(history_id, user_id) if history_id else None
        if not saved:
            raise
        if (saved.exam_id, saved.mode) != (request.exam_id, request.mode):
            raise HTTPException(409, "Mã lượt này đã được dùng cho bài khác.")
        return HistoryCreated(history_id=saved.history_id)


@app.get("/api/history")
def get_history_list(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> list[HistoryItem]:
    return list_history(user_id=creds.decoded["sub"])


@app.get("/api/history/{history_id}")
def get_history_detail(
    history_id: str,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> HistoryDetail:
    detail = get_history(history_id, user_id=creds.decoded["sub"])

    if not detail:
        raise HTTPException(status_code=404, detail="Không tìm thấy lượt làm bài.")

    return detail


@app.get("/api/exams/grading-status")
def get_grading_status(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
    attempt_id: UUID | None = None,
) -> GradingStatus:
    user_id = creds.decoded["sub"]
    if attempt_id:
        active = submitting.get(user_id)
        if active and active.attempt_id == attempt_id:
            return GradingStatus(exam_id=active.exam_id)
        saved = grading_history(attempt_history_id(attempt_id, user_id), user_id)
        if saved:
            return saved_grading(saved)
        return GradingStatus(error="Chưa chấm xong bài. Bấm Nộp lại để chấm tiếp.")
    exam_id = main.grading.get(user_id)

    return GradingStatus(exam_id=exam_id) if exam_id else graded.get(user_id, GradingStatus())


@app.post("/api/exams/submit")
def post_exam_submit(
    request: SubmitRequest,
    background: BackgroundTasks,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> GradingStatus:
    user_id = creds.decoded["sub"]
    require_active_account(user_id)
    answers = {a.question_id: a.student_answer for a in request.answers}
    if len(answers) != len(request.answers):
        raise HTTPException(422, "Bài nộp có câu hỏi bị lặp. Em hãy kiểm tra lại.")

    if request.attempt_id:
        saved = grading_history(attempt_history_id(request.attempt_id, user_id), user_id)
        if saved:
            return saved_grading(saved, request)
    with submit_lock:
        active = submitting.get(user_id)
        if active and request.attempt_id and active.attempt_id == request.attempt_id:
            if (active.exam_id, active.mode) != (request.exam_id, request.mode) or answers != {a.question_id: a.student_answer for a in active.answers}:
                raise HTTPException(409, "Lượt này đã được nộp với nội dung khác.")
            return GradingStatus(exam_id=request.exam_id)
        if user_id in main.grading:
            raise HTTPException(409, "Em đang có bài đang chấm. Hãy thử lại sau.")
        submitting[user_id] = request
        main.grading[user_id] = request.exam_id

    try:
        require_active_account(user_id)
        assignment = request.exam_id.startswith("assignment:")
        class_id = None
        if assignment:
            work = class_work(user_id, request.exam_id)
            class_id = work["class_id"]
            if work["deadline"] and datetime.fromisoformat(work["deadline"]) <= datetime.now(timezone.utc):
                raise HTTPException(403, "Đã hết hạn nộp bài.")
            items = {item["id"]: item for item in work["items"]}
            if (request.mode != "exam" or request.guest or len(request.answers) != len(items)
                    or {a.question_id for a in request.answers} != items.keys()):
                raise HTTPException(422, "Bài nộp không khớp với đề được giao.")
        else:
            items = {}
            for row in items_of(set(answers)):
                items.setdefault(row["id"], row)
            if items.keys() != answers.keys():
                raise HTTPException(404, "Không tìm thấy câu hỏi.")
        submissions = [
            {"item": Item.model_validate(items[a.question_id]), "student_answer": a.student_answer, "class_id": class_id}
            for a in request.answers
        ]
        if submitting.get(user_id) is not request:
            raise HTTPException(410, "Tài khoản đã bị xóa.")
        graded.pop(user_id, None)
        if request.guest or assignment:
            keyed = [key_evaluation(s["item"], s["student_answer"]) for s in submissions]
            if all(keyed):
                state = grade_by_key(submissions, keyed, user_id=user_id, defer_learning=True)
                result = recorded(request, submissions, state, user_id)
                status = GradingStatus(result=result)
                if not cache_grading(user_id, request, status):
                    raise HTTPException(410, "Tài khoản đã bị xóa.")
                if not assignment:
                    background.add_task(restock, request.mode, user_id)
                elif "knowledge_states" in state and result.correct_count < len(submissions):
                    background.add_task(diagnose_assignment, user_id, submissions, result)
                release_submission(user_id, request)
                return status
        background.add_task(finish_grading, request, submissions, user_id)
        return GradingStatus(exam_id=request.exam_id)
    except Exception as error:
        release_submission(user_id, request)
        if isinstance(error, IntegrityError) and str(error) == history_db.DELETED_ACCOUNT:
            raise HTTPException(410, "Tài khoản đã bị xóa.") from error
        if isinstance(error, SQLiteError):
            raise HTTPException(503, "Chưa lưu được bài. Em hãy nộp lại.") from error
        raise


def checked_answer(request: CheckRequest, previous: HistoryQuestion) -> Evaluation:
    if previous.student_answer != request.student_answer:
        raise HTTPException(409, "Câu này đã được chấm với câu trả lời khác. Em hãy xem lại lịch sử.")
    return previous.evaluation


@app.post("/api/practice/check-question")
def post_practice_check(
    request: CheckRequest,
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> Evaluation:
    user_id = credential_user_id(creds)
    if not user_id:
        raise HTTPException(401, "Em cần đăng nhập lại.")
    reviewed = grading_history(request.history_id, user_id)
    if not reviewed or reviewed.mode not in ("practice", "review"):
        raise HTTPException(404, "Không tìm thấy lượt luyện tập.")
    previous = next((q for q in reviewed.questions if q.question_id == request.question_id), None)
    if previous:
        return checked_answer(request, previous)
    with submit_lock:
        if user_id in main.grading:
            raise HTTPException(409, "Em đang có bài đang chấm. Hãy thử lại sau.")
        main.grading[user_id] = reviewed.exam_id

    try:
        submission = submission_of(request.question_id, request.student_answer)
        require_active_account(user_id)
        try:
            state = grade([submission], user_id=user_id, defer_learning=True)
        except Exception as error:
            raise HTTPException(503, "Chưa chấm được câu này. Em hãy thử kiểm tra lại.") from error
        evaluation = (state.get("final_evaluations") or state["evaluations"])[0]
        with main.grading_transaction(state) as connection:
            if connection is not None:
                previous = get_answer(request.history_id, request.question_id, user_id=user_id, connection=connection)
                if previous:
                    return checked_answer(request, previous)
            save_answer(
                request.history_id, request.question_id, request.student_answer, evaluation,
                max_score=maximum_score(submission["item"]), connection=connection,
            )
            main.save_learning(state, user_id, connection)
    except SQLiteError as error:
        if getattr(error, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_FOREIGNKEY":
            raise HTTPException(404, "Không tìm thấy lượt làm bài.") from error
        raise HTTPException(503, "Chưa lưu được kết quả. Em hãy thử kiểm tra lại.") from error
    finally:
        release_submission(user_id)

    restock_after_grade(state)
    return evaluation


@app.get("/api/knowledge_graph")
def get_graph(
    creds: HTTPAuthorizationCredentials = Depends(clerk_guard),
) -> dict:
    user_id = creds.decoded["sub"]
    zone = ZoneInfo(settings_of(user_id).timezone)
    return {**get_knowledge_graph(user_id), "streak": streak(user_id=user_id, zone=zone)}


def delete_account(user_id: str) -> None:
    delete_user_history(user_id)
    with submit_lock:
        submitting.pop(user_id, None)
        main.grading.pop(user_id, None)
        graded.pop(user_id, None)
        progress = main.progress
        if progress and progress.get("user_id") == user_id:
            progress.update(user_id=None, concept=None)


@app.post("/api/clerk/webhook")
async def post_clerk_webhook(request: Request) -> dict:
    body = await request.body()

    if not signed_by_clerk(request.headers, body):
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")

    event = json.loads(body)
    user_id = event.get("data", {}).get("id")

    if event.get("type") == "user.deleted" and user_id:
        await to_thread(delete_account, user_id)

    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.router:app", host="0.0.0.0", port=8000, reload=True)
