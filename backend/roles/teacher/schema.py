from __future__ import annotations

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


CHAT_PROMPT_LIMIT = 16000
CHAT_RESPONSE_LIMIT = 64000
ChatPrompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CHAT_PROMPT_LIMIT)]


class HintRequest(BaseModel):
    question_id: str
    level: int = 1
    student_answer: str | list[bool | None] = ""
    previous_hint: str = Field(default="", max_length=4000)


class SolutionRequest(BaseModel):
    history_id: str
    question_id: str


class TTSRequest(BaseModel):
    text: str = Field(pattern=r"\S", max_length=5000)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

    @model_validator(mode="after")
    def validate_content(self):
        limit = CHAT_RESPONSE_LIMIT
        if self.role == "user":
            self.content = self.content.strip()
            limit = CHAT_PROMPT_LIMIT
        if not self.content.strip() or len(self.content) > limit:
            raise ValueError(f"Tin nhắn phải có nội dung và dài tối đa {limit} ký tự.")
        return self


class ChatRequest(BaseModel):
    message: ChatPrompt
    history: list[ChatMessage] = []
    question_id: str = Field(default="", max_length=256)
    student_answer: str | list[bool | None] = ""


class ChatFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply_id: str = Field(pattern=r"^[a-f0-9]{96}$")
    question_id: str = Field(pattern=r"\S", max_length=256)
    prompt: ChatPrompt
    response: str = Field(pattern=r"\S", max_length=CHAT_RESPONSE_LIMIT)
    rating: Literal["up", "down"] | None
    reasons: list[Literal[
        "Sai hoặc thiếu thông tin", "Không làm theo yêu cầu", "Lạc đề", "Quên ngữ cảnh",
        "Phản hồi chậm hoặc bị lỗi", "Vấn đề an toàn hoặc pháp lý", "Khác",
    ]] = Field(default_factory=list, max_length=7)
    details: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_rating(self):
        self.details = self.details.strip()
        if len(set(self.reasons)) != len(self.reasons):
            raise ValueError("Lý do góp ý bị trùng.")
        if (self.rating == "down") != bool(self.reasons or self.details):
            raise ValueError('Chỉ đánh giá “Chưa hữu ích” mới cần lý do hoặc chi tiết.')
        return self
