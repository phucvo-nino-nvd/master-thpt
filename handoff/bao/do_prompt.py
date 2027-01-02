"""Optional measurement in the backend environment. Only the tokenizer needs a public vocabulary."""

import argparse
from collections import defaultdict
from decimal import Decimal
import json
import os
from pathlib import Path
import sqlite3
from statistics import mean
import sys
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

import dotenv
import tiktoken

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(__file__).with_name("mau_chi_phi.json")
MESSAGE = "Em nên bắt đầu từ công thức nào?"
EXPLANATION = "Em thay số vào công thức rồi tính 3 × 4 = 7 nên chọn đáp án này."


def measure():
    # Load the vocabulary before reading the bank. No prompts can leave this process.
    encoder = tiktoken.get_encoding("o200k_base")

    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo"):
            raise RuntimeError("Outbound connection blocked")

    sys.addaudithook(offline)
    os.environ.clear()
    os.environ.update(OPENROUTER_API_KEY="dummy", DATALAB_API_KEY="dummy", TAVILY_API_KEY="dummy")
    dotenv.load_dotenv = lambda *a, **kw: False
    sys.path.insert(0, str(ROOT / "backend"))

    import main
    from common.schema import Evaluation
    from knowledge.bank.main import GENERATED_PREFIX, Item, load_items
    from knowledge.graph.query import get_prerequisites, requires
    from roles.author.main import AuthoredQuestions, build_author_prompt
    from roles.learner import main as learner
    from roles.tagger.main import BATCH_SIZE, TaggingDecision, build_prompt
    from roles.teacher import main as teacher
    from roles.teacher.rubric import answer_of, normalize_answer
    from roles.verifier.main import build_verify_prompt

    items = [Item.model_validate(r) for r in load_items()]
    documents = defaultdict(list)
    for item in items:
        if not item.source_url.startswith(GENERATED_PREFIX):
            documents[str(uuid5(NAMESPACE_URL, item.source_url))].append(item)
    papers = {key: group for key, group in documents.items() if len(group) == 22}
    tags = defaultdict(dict)
    nodes, _ = requires()
    url = (ROOT / "artifacts/learner/learner.db").as_uri() + "?mode=ro&immutable=1"
    with sqlite3.connect(url, uri=True) as db:
        for qid, kid in db.execute("SELECT question_id, knowledge_id FROM question_knowledge"):
            tags[qid][kid] = nodes[kid]["name"]
            tags[qid].update({p["id"]: p["name"] for p in get_prerequisites(kid)})

    practice = [q for q in items if q.id in tags]

    def numeric_key(q):
        return q.type == "short_answer" and isinstance(normalize_answer(answer_of(q)), Decimal)

    def mix(group):
        missing = [q for q in group if not answer_of(q)]
        return {
            "total": len(group),
            "missing": len(missing),
            "missing_short": sum(q.type == "short_answer" for q in missing),
            "verify": sum(q.type == "multiple_choice" or not q.solution for q in missing),
            "numeric_key": sum(map(numeric_key, group)),
        }

    samples = defaultdict(list)

    def count(activity, prompt, extra=None):
        if isinstance(prompt, list):
            prompt = "\n".join(content for role, content in prompt)
        if extra:
            prompt += "\n" + json.dumps(extra, ensure_ascii=False, separators=(",", ":"))
        samples[activity].append(len(encoder.encode_ordinary(prompt)))

    # Capture the actual TypeSafe request, including the first-pass verifier question.
    class Captured(Exception):
        pass

    def count_review(kind, state):
        try:
            main.learner_agent(state)
        except Captured as request:
            prompt, questions = request.args
            if ("needs_verification" in questions) != (kind == "review"):
                raise RuntimeError("Unexpected verifier question")
            count(kind, prompt, {k: v.model_dump() for k, v in questions.items()})
        else:
            raise RuntimeError("Expected one classification request")

    def capture(*, state, questions):
        raise Captured(state, questions)

    def sample(q):
        key = answer_of(q)
        answer = [not v for v in key] if isinstance(key, list) else "B" if key == "A" else "A"
        if q.type == "short_answer":
            answer = "-999"
        grade = Evaluation(score=0, correct=False, part_correct=[False] * len(q.parts), feedback="Chưa đúng.")
        if not numeric_key(q):
            count("grade", teacher.build_evaluate_prompt(q, answer), Evaluation.model_json_schema())
        if not key and (q.type == "multiple_choice" or not q.solution):
            count("verify", build_verify_prompt(q, answer, grade), Evaluation.model_json_schema())
        count("diagnosis", learner.build_diagnosis_prompt(q, answer, grade, grade),
              {k: v.model_dump() for k, v in learner.diagnosis_questions(None).items()})
        state = dict(transcript=EXPLANATION, candidates=tags[q.id],
                     prompt=learner.build_diagnosis_prompt(q, answer, None, grade, EXPLANATION))
        count_review("review", state)
        count_review("recheck", dict(state, checks=["3*4 = 12"]))
        count("hint", teacher.build_hint_prompt(q, 1, answer))
        count("solution", teacher.build_solution_prompt(q, answer, grade))
        count("chat", teacher.build_chat_prompt(q, answer) + "\n" + MESSAGE)

    with patch.object(learner, "TypeSafeClient") as fake:
        fake.return_value.system_one.side_effect = capture
        for q in items:
            sample(q)
    count("author", build_author_prompt("Khoảng cách từ điểm đến mặt phẳng", 12, 6),
          AuthoredQuestions.model_json_schema())
    for paper in papers.values():
        for start in range(0, len(paper), BATCH_SIZE):
            count("tag", build_prompt(paper[start:start + BATCH_SIZE]), TaggingDecision.model_json_schema())
    return {
        "papers": {key: mix(group) for key, group in papers.items()},
        "practice": mix(practice),
        "prompts": {k: {"samples": len(v), "tokens": round(mean(v))} for k, v in samples.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--check", action="store_true")
    options.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = measure()
    if args.check:
        if result != json.loads(OUTPUT.read_text(encoding="utf-8")):
            raise SystemExit("Kho câu hoặc lời nhắc đã thay đổi. Đo lại trước khi lập dự toán.")
        print("Đã đối chiếu cơ cấu câu và số token.")
    elif args.write:
        OUTPUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    else:
        print(json.dumps(result, indent=2))
