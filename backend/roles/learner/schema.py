from typing import Literal

from pydantic import BaseModel, Field


ErrorType = Literal[
    "wrong_concept",
    "wrong_formula",
    "wrong_condition",
    "wrong_setup",
    "algebra_error",
    "calculation_error",
    "misread_question",
    "reasoning_error",
    "final_value_error",
    "format_error",
    "other",
]


class ErrorDiagnosis(BaseModel):
    error_type: ErrorType
    knowledge_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    # Only the opt-in review panel receives the verifier's actual calculations.
    arithmetic_checks: list[str] = Field(default_factory=list, exclude=True)


class Transcript(BaseModel):
    question_id: str
    transcript: str = Field(pattern=r"\S", max_length=12000)


class DiagnosisRequest(BaseModel):
    history_id: str
    transcripts: list[Transcript] = Field(max_length=3)
    include_feedback: bool = False
