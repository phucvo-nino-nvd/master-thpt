"""Live verifier check. Run: .venv/bin/python tests/test_verifier.py"""

from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from common.schema import Evaluation, Option
from knowledge.bank.main import Item
from roles.verifier.main import verify


item = Item(
    id="live-verifier-choice",
    source_url="live://verifier",
    source_title="Live verifier test",
    number="1",
    grade=12,
    type="multiple_choice",
    content="Giá trị của $\\int_0^1 2x\\,dx$ là:",
    options=[
        Option(label="A", content="$1$"),
        Option(label="B", content="$2$"),
        Option(label="C", content="$0$"),
        Option(label="D", content="$-1$"),
    ],
    solution="Chọn A.",
)
student_answer = "B"
teacher_evaluation = Evaluation(
    score=0.25,
    correct=True,
    feedback="Em chọn đúng.",
)
final_evaluation = verify(item, student_answer, teacher_evaluation)

print(final_evaluation.model_dump_json(indent=2))
