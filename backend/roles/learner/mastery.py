from __future__ import annotations

from common.utils import CONFIG


INITIAL_MASTERY = CONFIG["mastery"]["initial"]
CORRECT_RATE = CONFIG["mastery"]["correct_rate"]
INCORRECT_RATE = CONFIG["mastery"]["incorrect_rate"]


def update_mastery(
    mastery: float | None,
    *,
    correct: bool,
) -> float:
    current = INITIAL_MASTERY if mastery is None else mastery

    if correct:
        return current + CORRECT_RATE * (1.0 - current)

    return current - INCORRECT_RATE * current
