from __future__ import annotations

from functools import lru_cache
from langchain_core.messages import BaseMessage, HumanMessage
from langsmith import traceable

import os
import re

from roles.teacher.main import answer_text, question_block, reference_solution
from roles.teacher.rubric import apply_rubric
from common.schema import Evaluation
from common.utils import chat_model
from knowledge.bank.main import Item
from .context import VERIFY_CONTEXT
from .tools import SYMPY_MAX_LENGTH, TOOLS, calculate, tool_messages


VERIFIER_MODEL = os.getenv("OPENROUTER_VERIFIER_MODEL")
VERIFIER_OPTIONS = {"max_tokens": 4096, "ignore_providers": ("river",)}
TOOL_TURNS = int(os.getenv("VERIFIER_TOOL_TURNS", "2"))


@lru_cache(maxsize=1)
def verifier():
    return chat_model(VERIFIER_MODEL, **VERIFIER_OPTIONS).bind_tools(TOOLS).with_structured_output(
        Evaluation,
        method="json_schema",
        strict=True,
        include_raw=True,
    )


@lru_cache(maxsize=1)
def calculator():
    return chat_model(VERIFIER_MODEL, **VERIFIER_OPTIONS).bind_tools(TOOLS, tool_choice="any")


def answered(messages: list[BaseMessage], reply: BaseMessage) -> bool:
    results = tool_messages(reply)

    if not results:
        return False

    messages.append(reply)
    messages.extend(results)

    return True


def calculation_checks(transcript: str) -> list[str]:
    text = " ".join(transcript.lower().split()).translate(str.maketrans("×·⋅÷−", "***/-"))
    for word, sign in (("cộng", "+"), ("trừ", "-"), ("nhân(?: với)?", "*"), ("chia(?: cho)?", "/")):
        text = re.sub(rf"\b{word}\b", sign, text)
    # Unsupported operators still bind their operands. Never present the tail of
    # e.g. 3² · 5 / 3 or √ 25 + 2 as a standalone calculation to the learner.
    text = re.sub(r" *([+*/^√%⁰¹²³⁴⁵⁶⁷⁸⁹-]) *", r"\1", text)
    number = r"-?[0-9]+(?:[.,][0-9]+)?"
    pattern = rf"(?<![\w.,+*/^√%-]){number}(?:[+*/-]{number})+(?![\w+*/^√%-]|[.,][0-9])"
    expressions = dict.fromkeys(re.findall(pattern, text))
    checks = []
    for expression in list(expressions)[:3]:
        if len(expression) > SYMPY_MAX_LENGTH:
            continue
        expression = expression.replace(",", ".")
        value = calculate.invoke({"expression": expression})
        if re.fullmatch(r"[0-9.eE/ =+-]+", value):
            checks.append(f"{expression} = {value}")
    return checks


def build_verify_prompt(item: Item, student_answer: str | list[bool | None], evaluation: Evaluation) -> str:
    sections = [
        VERIFY_CONTEXT,
        question_block(item),
        reference_solution(item),
    ]

    if item.parts:
        sections.append(f"Return exactly {len(item.parts)} booleans in part_correct.")

    sections.append(f"Student answer:\n{answer_text(item, student_answer) or '(empty)'}")

    sections.append(
        "Decision under review:\n"
        f"correct: {evaluation.correct}\n"
        f"part_correct: {evaluation.part_correct}\n"
        f"score: {evaluation.score}\n"
        f"feedback: {evaluation.feedback}"
    )

    return "\n\n".join(section for section in sections if section)


@traceable(name="[VERIFIER]: Verify evaluation")
def verify(item: Item, student_answer: str | list[bool | None], evaluation: Evaluation) -> Evaluation:
    messages: list[BaseMessage] = [
        HumanMessage(build_verify_prompt(item, student_answer, evaluation))
    ]

    answered(messages, calculator().invoke(messages))

    reviewed = None

    for _ in range(TOOL_TURNS + 2):
        result = verifier().invoke(messages)

        if answered(messages, result["raw"]):
            continue

        if result["parsed"] is None:
            continue

        reviewed = Evaluation.model_validate(result["parsed"])

        if len(reviewed.part_correct) == len(item.parts):
            return apply_rubric(item, student_answer, reviewed)

    raise ValueError(
        f"Verifier judged {len(reviewed.part_correct) if reviewed else 0} sub-statements "
        f"for item {item.id} which has {len(item.parts)}"
    )
