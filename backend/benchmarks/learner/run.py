"""Run an offline, paired 2 x 2 Learner mechanism check from the backend directory."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import inspect
import json
from math import sqrt
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from unittest.mock import patch

from .scoring import ARMS, LABELS, score


@dataclass(frozen=True)
class Evidence:
    question: str
    wrong: str
    steps: str
    utterance: str

    def work(self):
        return "\n".join(filter(None, (self.steps, self.utterance)))


def evidence(row, voice):
    # Explicit allowlist. No question/case IDs, labels, keys, solutions, skills or history.
    return Evidence(row["question"], row["wrong"], row["steps"], row["utterance"] if voice else "")


def split_cases(rows, split):
    questions, ids = {}, set()
    for row in rows:
        if row["id"] in ids or row["cause"] not in LABELS or row["split"] not in {"dev", "val", "test"}:
            raise ValueError("Duplicate case ID or invalid cause/split")
        ids.add(row["id"])
        normalized = re.sub(r"\W", "", row["question"].casefold())
        for key in (("id", row["qid"]), ("text", normalized)):
            if questions.setdefault(key, row["split"]) != row["split"]:
                raise ValueError("Question crosses splits")
    dev = [row for row in rows if row["split"] == "dev"]
    held = [row for row in rows if row["split"] == split]
    if split not in {"test", "val"} or not held or {row["cause"] for row in dev} != set(LABELS):
        raise ValueError("Need a held-out split and development examples of all four classes")
    return dev, held


def _features(text):
    tokens = re.findall(r"\w+|[^\w\s]", re.sub(r"\d+", "#", text.casefold()))
    return {(t,) for t in tokens} | set(zip(tokens, tokens[1:]))


def _fields(example):
    return [_features(text) for text in (example.question + "\n" + example.wrong, example.steps, example.utterance)]


def _cosine(a, b):
    return len(a & b) / sqrt(len(a) * len(b)) if a and b else 0


REQUEST = re.compile(r"[0-9]\s*(?:[+*/×÷·−-]|cộng|trừ|nhân(?: với)?|chia(?: cho)?)\s*-?[0-9]", re.I)


def contradicted(work, checks):
    """Only compare an explicit scalar claim with the exact value returned by the app."""
    text = work.casefold().translate(str.maketrans("×÷−,·⋅", "*/-.**"))
    for word, op in (("cộng", "+"), ("trừ", "-"), ("nhân(?: với)?", "*"), ("chia(?: cho)?", "/")):
        text = re.sub(rf"\b{word}\b", op, text)
    text = re.sub(r" *([+*/^√%-]) *", r"\1", text)
    for line in checks:
        parts = line.split(" = ")
        if len(parts) < 2:
            continue
        try:
            exact = Fraction(parts[1])
        except (ValueError, ZeroDivisionError):
            continue
        claim = rf"(?<![\w.+*/^√%)-]){re.escape(parts[0])}\s*(?:=|là|ra|bằng|được)\s*"
        for match in re.finditer(claim + r"(-?[0-9]+(?:\.[0-9]+)?)(?![\w+*/^√%(-]|\.[0-9])", text):
            value = match[1]
            tolerance = Fraction(1, 2 * 10 ** len(value.split(".")[1])) if "." in value else 0
            if abs(exact - Fraction(value)) > tolerance:
                return True
    return False


class Proxy:
    """Fixed 5-neighbour vote with a dev-only estimate for explicit arithmetic mismatches."""

    def __init__(self, dev, check):
        self.training = [(_fields(evidence(row, True)), LABELS[row["cause"]]) for row in dev]
        self.precision = {}
        for voice in (False, True):
            positives = []
            for row in dev:
                work = evidence(row, voice).work()
                if REQUEST.search(work) and contradicted(work, check(work)):
                    positives.append(row["cause"] == "calculation")
            # Add-one smoothing. This is a proxy score, not an LLM probability.
            self.precision[voice] = (1 + sum(positives)) / (2 + len(positives))

    def vote(self, example):
        query = _fields(example)

        def similarity(pair):
            fields, _ = pair
            question, steps, voice = (_cosine(a, b) for a, b in zip(query, fields))
            return question / 3 + steps + voice

        nearest = sorted(self.training, key=similarity, reverse=True)[:5]
        label, votes = Counter(y for _, y in nearest).most_common(1)[0]
        return label, votes / len(nearest)


def diagnose(app, learner, proxy, example, verifier):
    from common.schema import Evaluation
    from knowledge.bank.main import Item

    item = Item(id="offline", source_url="", source_title="", number="1", type="short_answer", content=example.question)
    work = example.work()
    evaluation = Evaluation(correct=False, score=0, feedback="")
    prompt = learner.build_diagnosis_prompt(item, example.wrong, None, evaluation, transcript=work)
    initial, support = proxy.vote(example)
    requested = bool(verifier and REQUEST.search(work))
    info = {"requested": requested, "checked": False, "mismatch": False}

    def system_one(*, state, questions):
        if not state.startswith(prompt):
            raise ValueError("Unexpected Learner prompt")
        if "needs_verification" not in questions:
            # Read only the extra checks actually delivered on the second graph pass.
            info["checked"] = True
            info["mismatch"] = contradicted(work, state[len(prompt):].splitlines())
        label, confidence = initial, support
        if info["mismatch"]:
            label, confidence = "calculation_error", proxy.precision[bool(example.utterance)]
        return SimpleNamespace(
            choices={"error_type": SimpleNamespace(choice="other" if label == "ask" else label, confidence=confidence)},
            nouls={
                "identifiable": SimpleNamespace(noul=float(label != "ask")),
                "needs_verification": SimpleNamespace(noul=float(requested)),
            },
            scores={"clarity": SimpleNamespace(score=2)},
        )

    with patch.object(learner, "TypeSafeClient", return_value=SimpleNamespace(system_one=system_one)):
        result = app.diagnose_transcript({"prompt": prompt, "candidates": {}, "transcript": work})
    # The explicit 'identifiable' signal distinguishes an abstention from generic 'other'.
    abstained = initial == "ask" and not info["mismatch"]
    return {"label": "ask" if abstained else result.error_type, "confidence": result.confidence, **info}


def run(dev, held):
    from langsmith import tracing_context
    import main as app
    from roles.learner import main as learner

    with tracing_context(enabled=False):
        proxy = Proxy(dev, app.calculation_checks)
        predictions = {
            row["id"]: {
                arm: diagnose(app, learner, proxy, evidence(row, arm.startswith("voice")), arm.endswith("_verify"))
                for arm in ARMS
            }
            for row in held
        }
    result = score(held, predictions, learner.ERROR_CONFIDENCE_THRESHOLD)
    core = (
        app.diagnose_transcript, app.run, app.learner_agent, app.verifier_agent,
        learner.build_diagnosis_prompt, learner.classify, app.calculation_checks,
    )
    result["product_functions_sha256"] = hashlib.sha256(
        "\n".join(inspect.getsource(fn) for fn in core).encode()
    ).hexdigest()
    for arm in ARMS:
        for flag in ("requested", "checked", "mismatch"):
            result["metrics"][arm][flag] = sum(p[arm][flag] for p in predictions.values())
    phrases = {row["utterance"] for row in dev}
    result["repeated_dev_utterances"] = dict(Counter(row["cause"] for row in held if row["utterance"] in phrases))
    result["dev_mismatch_scores"] = {str(key): round(value, 4) for key, value in proxy.precision.items()}
    return result, predictions


def offline_only(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.gethostbyname", "sqlite3.connect"}:
        raise RuntimeError(f"Offline benchmark blocked {event}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--split", choices=("val", "test"), default="val")
    parser.add_argument("--out", type=Path, help="Optional per-case output in a new JSON file")
    args = parser.parse_args()
    if args.out and args.out.exists():
        parser.error("--out must be a new file")
    sys.addaudithook(offline_only)
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1", LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
        OPENROUTER_API_KEY="offline", TAVILY_API_KEY="offline", DATALAB_API_KEY="offline",
        ERROR_CONFIDENCE_THRESHOLD="0.65", SYMPY_DIGITS="6", SYMPY_MAX_LENGTH="200",
    )
    raw = args.cases.read_bytes()
    dev, held = split_cases(json.loads(raw), args.split)
    result, predictions = run(dev, held)
    result.update(split=args.split, sha256=hashlib.sha256(raw).hexdigest(), source="offline_proxy")
    if args.out:
        with args.out.open("x", encoding="utf-8") as out:
            json.dump({"summary": result, "predictions": predictions}, out, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
