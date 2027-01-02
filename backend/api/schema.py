from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID
from zoneinfo import available_timezones
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

import base64
import re

from common.schema import Evaluation, QuestionPart
from history.schema import Mode
from knowledge.bank.main import Item, SECTIONS


class Submission(BaseModel):
    question_id: str
    student_answer: str | list[bool | None] = ""


class CheckRequest(Submission):
    history_id: str


class SubmitRequest(BaseModel):
    exam_id: str
    attempt_id: UUID | None = None
    answers: list[Submission]
    duration_seconds: int | None = None
    mode: Mode = "exam"
    guest: bool = False


class SubmitResponse(BaseModel):
    exam_id: str
    history_id: str
    total_score: float
    correct_count: int
    per_question: dict[str, Evaluation]


class PracticeRequest(BaseModel):
    request: str = ""


class PracticeStatus(BaseModel):
    concept: str | None = None
    stage: str | None = None
    step: int = 0
    total: int = 0


class GradingStatus(BaseModel):
    exam_id: str | None = None
    result: SubmitResponse | None = None
    error: str | None = None


class DocumentItem(BaseModel):
    id: str
    title: str
    subject: str
    grade: int
    year: int | None = None
    source: str
    total_questions: int
    duration: int
    is_completed: bool


class PracticeUpdate(BaseModel):
    sets: list[DocumentItem]
    authoring: bool


class ClassRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=40)
    grade: Literal[10, 11, 12]
    teacher_name: str = Field(min_length=1, max_length=100)


class ClassInvite(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    code: str = Field(pattern="^[a-zA-Z0-9]{6}$")


class ClassJoin(ClassInvite):
    student_name: str = Field(min_length=1, max_length=100)


class AssignmentPart(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    label: Literal["a", "b", "c", "d"]
    content: str = Field(min_length=1)
    answer: Literal["Đúng", "Sai"]


class AssignmentQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    text: str = Field(min_length=1)
    type: Literal["choice", "binary", "short"]
    answer: str
    options: list[str] = Field(default_factory=list, max_length=4)
    parts: list[AssignmentPart] = Field(default_factory=list, max_length=4)
    figures: list[str] = Field(default_factory=list)
    sourceTitle: str | None = None
    section: str | None = None
    number: int | None = None
    topic: int | None = None

    @model_validator(mode="after")
    def validate_question(self):
        if self.type == "choice":
            valid = len(self.options) == 4 and all(self.options) and self.answer in ("A", "B", "C", "D") and not self.parts
        elif self.type == "binary":
            valid = [p.label for p in self.parts] == list("abcd"[:len(self.parts)]) if self.parts else self.answer in ("Đúng", "Sai")
            valid = valid and not self.options
        else:
            valid = self.answer.rstrip(".") and not self.parts and not self.options
        if not valid:
            raise ValueError("Kiểm tra nội dung và đáp án của câu hỏi.")
        for text in (self.text, *self.options, *(p.content for p in self.parts)):
            for url in re.findall(r"!\[[^\]\n]*\]\(([^)\n]+)\)", text):
                if not url.startswith("/api/images/") and not re.fullmatch(r"hinh-[1-9]\d*", url):
                    raise ValueError("Ảnh phải lấy từ kho đề hoặc tệp đã tải lên.")
        if self.figures or "](hinh-" in self.text:
            from roles.parser.main import MAX_PDF_BYTES, file_format

            for url in self.figures:
                header, _, encoded = url.partition(",")
                kind = file_format(base64.b64decode(encoded, validate=True))
                if kind not in ("png", "jpeg", "webp") or header != f"data:image/{kind};base64":
                    raise ValueError("Dữ liệu ảnh không hợp lệ.")
            indices = [int(n) - 1 for n in re.findall(r"\]\(hinh-(\d+)\)", self.text)]
            if any(i < 0 or i >= len(self.figures) for i in indices):
                raise ValueError("Thiếu ảnh trong câu hỏi.")
            if sum(len(self.figures[i]) for i in indices) > MAX_PDF_BYTES:
                raise ValueError("Ảnh trong câu hỏi vượt quá giới hạn.")
        return self


class AssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    document_id: str | None = Field(default=None, min_length=1)
    title: str | None = Field(default=None, min_length=1)
    duration: int | None = Field(default=None, ge=1)
    questions: list[AssignmentQuestion] | None = Field(default=None, min_length=1)
    tags: list[list[str]] | None = None
    member_ids: list[str] | None = None
    deadline: str | None = None

    @field_validator("deadline")
    @classmethod
    def validate_deadline(cls, value):
        try:
            deadline = datetime.fromisoformat(value or "")
            if deadline.tzinfo is None or deadline <= datetime.now(timezone.utc):
                raise ValueError
            return deadline.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        except (ValueError, OverflowError):
            raise ValueError("Chọn hạn nộp có múi giờ và sau thời điểm hiện tại.") from None

    @model_validator(mode="after")
    def validate_source(self):
        if "member_ids" in self.model_fields_set and not self.member_ids:
            raise ValueError("Chọn ít nhất một học sinh.")
        if self.document_id and self.model_fields_set - {"tags", "member_ids", "deadline"} == {"document_id"}:
            return self
        if "document_id" not in self.model_fields_set and self.title and self.duration and self.questions:
            return self
        raise ValueError("Chọn một đề trong kho hoặc gửi đề đã soạn.")

    def items_of(self, assignment_id: str) -> list[dict]:
        items = []
        for i, q in enumerate(self.questions or [], 1):
            kind = {"choice": "multiple_choice", "binary": "true_false", "short": "short_answer"}[q.type]
            text = re.sub(r"\]\(hinh-(\d+)\)", lambda m: f"]({q.figures[int(m[1]) - 1]})", q.text)
            item = Item(
                id=f"{assignment_id}:{i}", number=str(i), type=kind, section=SECTIONS[kind], content=text,
                source_url=assignment_id, source_title=self.title,
                options=[{"label": label, "content": value} for label, value in zip("ABCD", q.options)],
                parts=[{"label": p.label, "content": p.content, "solution": f"{p.answer}."} for p in q.parts],
            )
            if q.type == "choice":
                item.solution = f"Chọn {q.answer}."
            elif q.type == "short":
                item.solution = f"Kết quả: {q.answer}"
            elif not q.parts:
                item.content = "Xác định tính đúng sai của mệnh đề sau."
                item.parts = [QuestionPart(label="a", content=text, solution=f"{q.answer}.")]
            items.append(item.model_dump())
        return items


TIMEZONES = available_timezones()


class PushSubscription(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    endpoint: str = Field(max_length=2048, pattern=(
        r"^https://((fcm\.googleapis\.com|jmt17\.google\.com)/fcm/send|fcm\.googleapis\.com/wp"
        r"|updates\.push\.services\.mozilla\.com/wpush"
        r"|web\.push\.apple\.com|[a-z0-9-]+\.notify\.windows\.com/w)/[a-zA-Z0-9_~:%?=&.+/-]+$"
    ))

    @field_validator("endpoint")
    @classmethod
    def validate_path(cls, value: str) -> str:
        path = value.partition("?")[0]
        if re.search(r"/(?:\.|%2e){1,2}(?:/|$)", path, re.I):
            raise ValueError("Địa chỉ nhận thông báo không hợp lệ.")
        return value


class AccountSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    remind: bool = True
    sound: bool = True
    minutes: Literal[10, 20, 30, 45] = 20
    manual: bool = True
    timezone: str = "Asia/Ho_Chi_Minh"

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if value not in TIMEZONES:
            raise ValueError("Múi giờ không hợp lệ.")
        return value

    @model_validator(mode="before")
    @classmethod
    def drop_legacy_settings(cls, data):
        if not isinstance(data, dict):
            return data
        return {key: value for key, value in data.items() if key not in {"daily_goal", "stt"}}


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    role: Literal["student", "teacher"] = "student"
    name: str = Field(default="", max_length=100)
    grade: Literal[10, 11, 12] | None = None
    goal: int | None = Field(default=None, ge=1, le=10)
    avatar: int = Field(default=0, ge=0, le=5)
    saved_exam_ids: list[str] = Field(default_factory=list, max_length=1000)
    settings: AccountSettings = Field(default_factory=AccountSettings)


class ActivityDay(BaseModel):
    date: str
    count: int


class DailyTask(BaseModel):
    id: str
    title: str
    current: int
    target: int


class Account(AccountUpdate):
    plan: Literal["free", "pro"] = "free"
    joined_at: str | None = None
    xp: int = 0
    streak: int = 0
    kept_today: bool = False
    week: list[bool] = Field(default_factory=lambda: [False] * 7)
    daily: list[DailyTask] = Field(default_factory=list)
    gains: list[dict] = Field(default_factory=list)
    activity: list[ActivityDay] = Field(default_factory=list)
