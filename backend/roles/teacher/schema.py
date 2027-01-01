from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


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


class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] = []
    question_id: str = ""
    student_answer: str | list[bool | None] = ""
