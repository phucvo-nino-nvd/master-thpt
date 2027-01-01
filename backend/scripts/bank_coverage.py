"""Run from backend with python -m scripts.bank_coverage."""

import json
import sqlite3

from knowledge.bank.main import bank_rows, title_only
from roles.learner import db
from roles.tagger.main import node_names


# Reviewed standalone questions whose main topic has no corresponding graph node.
OUTSIDE = {
    "15fc177c-fd87-5a6f-8794-fd289947dea0": "Hệ phương trình bậc nhất ba ẩn",
    "9ef7e10d-8a24-5177-9d28-947af8a87268": "Số phức",
    "56189422-37cc-5fce-92e6-45f501e58b59": "Số phức",
    "38df8ac3-54de-555c-aed8-618c767b9a3f": "Số phức",
    "057e641e-e78c-52e3-818c-53e09721271e": "Diện tích xung quanh hình trụ",
    "451f728e-f68f-5d95-9b13-ea01c9f8c4c6": "Số phức",
    "a7cb2d05-bae5-5888-92ee-1d9ce7f58ea8": "Số phức",
    "37f93af6-110f-5988-bf9c-124181e809b8": "Số phức",
    "33170d53-6f91-5d1e-8c1f-f075621d2765": "Số phức",
    "f624b707-be33-5329-8c7b-183972d31f35": "Số phức",
    "21bafad4-5178-59fd-8ff1-2dfddd017f4e": "Số phức",
    "9aa791cd-fec9-58bc-88a3-a82384e87e92": "Số phức",
    "b38fcfd2-1d96-51f5-a8e0-06e5d1fa5197": "Diện tích mặt cầu",
    "765999ca-a203-563f-9067-39a5a315944a": "Số phức",
    "578c0e59-3d0a-526d-ba9d-a32bdc3e4137": "Số phức",
    "79acb0ae-b85b-513f-bd72-22af0c2c7769": "Lãi đơn",
}


def coverage() -> dict:
    items = bank_rows()
    ids = {item["id"] for item in items}
    incomplete = {
        item["id"] for item in items
        if title_only(item["source_url"], item["source_title"], item["content"])
    }
    outside = {qid: OUTSIDE[qid] for qid in sorted(ids & OUTSIDE.keys())}
    eligible = ids - incomplete - outside.keys()
    nodes = node_names()
    linked = set()
    invalid = []
    if db.DB_PATH.exists():
        with sqlite3.connect(db.DB_PATH.as_uri() + "?mode=ro", uri=True) as conn:
            for qid, kid in conn.execute("SELECT question_id, knowledge_id FROM question_knowledge"):
                if qid in eligible and kid in nodes:
                    linked.add(qid)
                else:
                    invalid.append((qid, kid))

    return {
        "total": len(ids),
        "eligible": len(eligible),
        "linked": len(linked),
        "outside": outside,
        "incomplete": sorted(incomplete),
        "missing": sorted(eligible - linked),
        "invalid_links": sorted(invalid),
    }


def report() -> None:
    print(json.dumps({"bank_coverage": coverage()}, ensure_ascii=False))


if __name__ == "__main__":
    report()
