"""Do not expose held questions or consume the remedial set in public guest papers."""

import csv
import json

import pytest

from scripts import guest_exams as guest


def test_guest_papers_are_reproducible_and_complete():
    with (guest.ROOT / "artifacts/practice_pairs.csv").open(encoding="utf-8", newline="") as links:
        remedial = {row["practice_id"] for row in csv.DictReader(links)}
    referenced = set()
    for name, ids in guest.selections(guest.AUDIT).items():
        assert not remedial.intersection(ids)
        actual = json.loads((guest.OUT_DIR / f"{name}.json").read_text(encoding="utf-8"))
        assert actual == guest.build_paper(name, ids)
        assert actual["total_questions"] == len(actual["questions"]) == guest.PAPERS[name][2]
        assert [q["id"] for q in actual["questions"]] == ids
        referenced.update(img["url"].lstrip("/") for q in actual["questions"] for img in q["images"])
    bundled = {p.relative_to(guest.OUT_DIR.parent).as_posix()
               for p in (guest.OUT_DIR / "images").glob("*") if p.is_file()}
    assert bundled == referenced


@pytest.mark.parametrize("fault", ["hold", "missing", "duplicate", "same_question", "extra_column"])
def test_guest_build_rejects_incomplete_or_unapproved_audits(tmp_path, fault):
    with guest.AUDIT.open(encoding="utf-8", newline="") as source:
        rows = list(csv.reader(source))
    first, second = [row for row in rows[1:] if "12-checkpoint ô " in row[1]][:2]
    if fault == "hold":
        first[rows[0].index("verdict")] = "tam_loai"
    elif fault == "missing":
        rows.remove(first)
    elif fault == "duplicate":
        rows.append(first)
    elif fault == "same_question":
        first[0] = second[0]
    elif fault == "extra_column":
        first.append("dư")
    audit = tmp_path / "audit.csv"
    with audit.open("w", encoding="utf-8", newline="") as output:
        csv.writer(output).writerows(rows)
    with pytest.raises(ValueError):
        guest.selections(audit)


@pytest.mark.parametrize("source", ["published", "generated://cau-tu-soan-chua-loi"])
def test_guest_build_rechecks_bank_even_when_audit_allows_item(monkeypatch, source):
    ids = guest.selections(guest.AUDIT)["12-checkpoint"]
    items = guest.items_of(set(ids))
    items[0] = {**items[0], "source_url": source}
    monkeypatch.setattr(guest, "items_of", lambda _: items)
    with pytest.raises(ValueError, match="câu ngoài"):
        guest.build_paper("12-checkpoint", ids)


def test_guest_placement_reaches_each_supported_station(tmp_path, monkeypatch):
    import shutil

    from roles.learner import db, service

    db_copy = tmp_path / "placement.db"
    shutil.copyfile(guest.ROOT / "artifacts/learner/learner.db", db_copy)
    monkeypatch.setattr(db, "DB_PATH", db_copy)
    ids = guest.selections(guest.AUDIT)["12-placement"]
    path, groups = service.quest_groups()
    keyed = service.keyed_questions()
    stations = [
        station["id"] for chapter in path for station in chapter["stations"]
        if service.keyed_only(groups[station["id"]], keyed)
    ]
    assert len(stations) == len(ids) == 16
    for station, qid in zip(stations, ids, strict=True):
        assert qid in service.station_questions(groups[station])
    assert service.outcome_of("placement", [{"question_id": qid, "correct": True} for qid in ids]) == ""
    assert service.outcome_of("placement", [{"question_id": qid, "correct": False} for qid in ids]) == stations[0]


def test_tag_update_is_additive_and_repeatable():
    import sqlite3
    from contextlib import closing

    seed = guest.ROOT / "artifacts/learner/learner.db"
    script = (guest.AUDIT.parent / "nhan_goi_y.sql").read_text(encoding="utf-8")
    with closing(sqlite3.connect(f"{seed.as_uri()}?immutable=1", uri=True)) as source:
        expected = set(source.execute("SELECT question_id, knowledge_id FROM question_knowledge"))
    with closing(sqlite3.connect(":memory:")) as dest:
        dest.executescript("""
            CREATE TABLE question_knowledge (
                question_id TEXT NOT NULL, knowledge_id TEXT NOT NULL,
                PRIMARY KEY (question_id, knowledge_id)
            );
            INSERT INTO question_knowledge VALUES ('local', 'own');
        """)
        dest.executescript(script)
        dest.executescript(script)
        rows = set(dest.execute("SELECT question_id, knowledge_id FROM question_knowledge"))
        assert ("local", "own") in rows
        patch = rows - {("local", "own")}
        assert len(patch) == 27 and patch <= expected
        assert len({qid for qid, _ in patch}) == 25
