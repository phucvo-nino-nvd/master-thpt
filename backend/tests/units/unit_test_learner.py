from __future__ import annotations

import pytest

from roles.learner import db, service
from roles.learner.schema import ErrorDiagnosis
from roles.learner.service import run_learner
from roles.learner.service import (
    MIN_QUESTIONS,
    crawl_requests,
    matching_nodes,
    get_knowledge_graph,
    learning_path,
    process_attempt,
    recommend,
    status,
)

USER_ID = "student-1"


@pytest.fixture
def learner_db(tmp_path, monkeypatch):
    learner_db = tmp_path / "learner" / "learner.db"

    monkeypatch.setattr(db, "DB_PATH", learner_db)

    db.init_db()

    return learner_db


def add_mapping(
    question_id: str,
    knowledge_id: str,
) -> None:
    with db.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO question_knowledge (
                question_id,
                knowledge_id
            )
            VALUES (?, ?)
            """,
            (question_id, knowledge_id),
        )


def test_status_thresholds():
    assert status(None) == "untouched"
    assert status(0.0) == "weak"
    assert status(0.49) == "weak"
    assert status(0.50) == "learning"
    assert status(0.79) == "learning"
    assert status(0.80) == "mastered"
    assert status(1.0) == "mastered"


def test_knowledge_graph_overlays_mastery(learner_db):
    add_mapping("Q001", "DAO_HAM")

    process_attempt(
        "Q001",
        correct=False,
        user_id=USER_ID,
    )

    knowledge_graph = get_knowledge_graph(USER_ID)

    nodes = {node["id"]: node for node in knowledge_graph["nodes"]}

    # Attempted: mastery 0.375 -> weak.
    assert nodes["DAO_HAM"]["status"] == "weak"
    assert nodes["DAO_HAM"]["score"] == 38
    assert nodes["DAO_HAM"]["label"] == "Đạo hàm"

    # Never attempted nodes stay grey, not weak.
    untouched = [
        node
        for node in knowledge_graph["nodes"]
        if node["id"] != "DAO_HAM"
    ]

    assert untouched
    assert all(node["status"] == "untouched" for node in untouched)
    assert all(node["score"] is None for node in untouched)

    assert knowledge_graph["edges"]

    node_ids = set(nodes)

    assert all(
        edge["source"] in node_ids and edge["target"] in node_ids
        for edge in knowledge_graph["edges"]
    )


def test_learning_path_puts_weak_node_before_untouched(learner_db):
    add_mapping("Q001", "DAO_HAM")

    process_attempt(
        "Q001",
        correct=False,
        user_id=USER_ID,
    )

    path = learning_path(USER_ID)
    knowledge_ids = [step["knowledge_id"] for step in path]

    assert knowledge_ids.index("DAO_HAM") < knowledge_ids.index("GIOI_HAN_HAM_SO")

    steps = {step["knowledge_id"]: step["action"] for step in path}

    assert steps["DAO_HAM"] == "practice"
    assert steps["GIOI_HAN_HAM_SO"] == "diagnose"


def test_learning_path_without_history_covers_every_untouched_node(learner_db):
    path = learning_path()

    assert path
    assert all(step["action"] == "diagnose" for step in path)

    assert "DAO_HAM" in {step["knowledge_id"] for step in path}


def test_question_without_mapping_updates_nothing(learner_db):
    assert process_attempt("Q_UNKNOWN", correct=False, user_id=USER_ID) == []


def test_weekly_mastery_keeps_classes_separate_at_vietnam_midnight(learner_db, monkeypatch):
    from datetime import datetime, timezone

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz)

    monkeypatch.setattr(service, "datetime", Clock)
    instant = datetime(2027, 1, 3, 16, 59, tzinfo=timezone.utc)
    add_mapping("Q001", "DAO_HAM")
    run_learner(
        user_id=USER_ID,
        attempts=[
            {"question_id": "Q001", "correct": ok, "type": "short_answer", "class_id": "A"}
            for ok in (False, True)
        ],
    )
    process_attempt("Q001", correct=False, user_id=USER_ID)
    process_attempt("Q001", correct=True, user_id=USER_ID, class_id="B")
    instant = instant.replace(hour=17, minute=0)
    process_attempt("Q001", correct=False, user_id=USER_ID, class_id="B")

    with db.get_connection() as conn:
        rows = conn.execute("SELECT class_id, week, mastery FROM mastery_history").fetchall()
        assert {(r["class_id"], r["week"]): r["mastery"] for r in rows} == pytest.approx({
            ("", "2026-W53"): 0.5,
            ("A", "2026-W53"): 0.5,
            ("B", "2026-W53"): 0.6,
            ("", "2027-W01"): 0.375,
            ("B", "2027-W01"): 0.45,
        })
        assert service.get_mastery("DAO_HAM", user_id=USER_ID) == pytest.approx(0.375)
        service.delete_user_knowledge(USER_ID)
        assert conn.execute("SELECT COUNT(*) FROM mastery_history").fetchone()[0] == 0


def test_private_assignment_can_update_mastery_without_entering_practice(learner_db):
    private = "assignment:abc:1"
    add_mapping(private, "DAO_HAM")
    add_mapping("Q001", "DAO_HAM")
    assert service.knowledge_of([private]) == {private: ["DAO_HAM"]}
    assert service.questions_of(["DAO_HAM"]) == {"DAO_HAM": ["Q001"]}


def test_first_wrong_attempt_creates_state(learner_db):
    add_mapping("Q001", "DAO_HAM")

    states = process_attempt(
        "Q001",
        correct=False,
        user_id=USER_ID,
    )

    assert len(states) == 1

    state = states[0]

    assert state["knowledge_id"] == "DAO_HAM"
    assert state["old_mastery"] is None
    assert state["mastery"] == pytest.approx(0.375)

    assert state["attempts"] == 1
    assert state["correct"] == 0
    assert state["incorrect"] == 1

    with db.get_connection() as conn:
        stored_state = conn.execute(
            """
            SELECT *
            FROM knowledge_state
            WHERE knowledge_id = ?
            """,
            ("DAO_HAM",),
        ).fetchone()

    assert stored_state["mastery"] == pytest.approx(0.375)
    assert stored_state["attempts"] == 1
    assert stored_state["incorrect"] == 1


def test_next_correct_attempt_updates_existing_state(learner_db):
    add_mapping("Q001", "DAO_HAM")

    process_attempt(
        "Q001",
        correct=False,
        user_id=USER_ID,
    )

    states = process_attempt(
        "Q001",
        correct=True,
        user_id=USER_ID,
    )

    state = states[0]

    # First wrong:
    # 0.5 -> 0.375
    #
    # Then correct:
    # 0.375 + 0.2 * (1 - 0.375)
    # = 0.5
    assert state["old_mastery"] == pytest.approx(0.375)
    assert state["mastery"] == pytest.approx(0.5)

    assert state["attempts"] == 2
    assert state["correct"] == 1
    assert state["incorrect"] == 1

    with db.get_connection() as conn:
        stored_state = conn.execute(
            """
            SELECT *
            FROM knowledge_state
            WHERE knowledge_id = ?
            """,
            ("DAO_HAM",),
        ).fetchone()

    assert stored_state["mastery"] == pytest.approx(0.5)
    assert stored_state["attempts"] == 2
    assert stored_state["correct"] == 1
    assert stored_state["incorrect"] == 1


def test_incorrect_typed_attempt_records_mastery_and_error(learner_db, monkeypatch):
    add_mapping("Q001", "DAO_HAM")
    monkeypatch.setattr(
        service,
        "recommend",
        lambda knowledge_id, *, user_id: {"knowledge_id": knowledge_id},
    )

    result = run_learner(
        user_id=USER_ID,
        attempts=[
            {
                "question_id": "Q001",
                "type": "short_answer",
                "correct": False,
                "diagnosis": ErrorDiagnosis(
                    error_type="wrong_setup",
                    confidence=0.9,
                ).model_dump(),
            }
        ],
    )

    assert {state["type"] for state in result["knowledge_states"]} == {
        "overall",
        "short_answer",
    }
    assert len(result["error_states"]) == 1
    error = result["error_states"][0]
    assert error["knowledge_id"] == "DAO_HAM"
    assert error["type"] == "short_answer"
    assert error["error_type"] == "wrong_setup"
    assert error["count"] == 1
    assert error["recent_count"] == 1
    assert error["last_seen"]


def test_recommend_prioritizes_weak_prerequisite(learner_db, monkeypatch):
    add_mapping("Q001", "DAO_HAM")
    process_attempt("Q001", correct=False, user_id=USER_ID)

    monkeypatch.setattr(
        service,
        "get_prerequisites",
        lambda knowledge_id: [{"id": "GIOI_HAN_HAM_SO"}],
    )

    assert recommend("DAO_HAM", user_id=USER_ID) == {
        "action": "diagnose",
        "knowledge_id": "GIOI_HAN_HAM_SO",
    }


def test_recommend_targets_confirmed_error(learner_db, monkeypatch):
    add_mapping("Q001", "DAO_HAM")
    monkeypatch.setattr(service, "get_prerequisites", lambda knowledge_id: [])

    run_learner(
        user_id=USER_ID,
        attempts=[
            {
                "question_id": "Q001",
                "type": "short_answer",
                "correct": False,
                "diagnosis": ErrorDiagnosis(
                    error_type="wrong_setup",
                    confidence=0.9,
                ).model_dump(),
            }
        ],
    )

    assert recommend("DAO_HAM", user_id=USER_ID) == {
        "action": "remediate",
        "knowledge_id": "DAO_HAM",
        "type": "short_answer",
        "error_type": "wrong_setup",
    }


def test_recommend_transfers_to_weaker_question_type(learner_db, monkeypatch):
    add_mapping("Q001", "DAO_HAM")
    add_mapping("Q002", "DAO_HAM")
    monkeypatch.setattr(service, "get_prerequisites", lambda knowledge_id: [])

    for _ in range(3):
        process_attempt(
            "Q001",
            correct=True,
            question_type="multiple_choice",
            user_id=USER_ID,
        )

    process_attempt(
        "Q002",
        correct=False,
        question_type="short_answer",
        user_id=USER_ID,
    )

    assert recommend("DAO_HAM", user_id=USER_ID) == {
        "action": "transfer",
        "knowledge_id": "DAO_HAM",
        "type": "short_answer",
    }

def test_search_skips_crawl_when_concept_already_stocked(learner_db, monkeypatch):
    for number in range(MIN_QUESTIONS):
        add_mapping(f"Q{number:03d}", "DAO_HAM")
    last_year = service.datetime.now().year - 1
    monkeypatch.setattr(service, "source_years", lambda: {f"Q{number:03d}": last_year for number in range(MIN_QUESTIONS)})

    assert crawl_requests(set(), [], "đạo hàm") == []

    solved = {f"Q{number:03d}" for number in range(2)}

    requests = crawl_requests(solved, [], "đạo hàm")

    assert [request.concept for request in requests] == ["đạo hàm"]


def test_crawl_uses_concept_grade_inside_focus(learner_db, monkeypatch):
    monkeypatch.setattr(service, "node_map", lambda: {
        "LOG": {"name": "Logarit", "introduced_grade": 11},
        "CAP": {"name": "Cấp số cộng", "introduced_grade": 9},
    })
    monkeypatch.setattr(service, "CRAWL_GRADES", [10, 11, 12])
    monkeypatch.setattr(service, "matching_nodes", lambda concept, user_id=None: [])

    assert [request.grade for request in crawl_requests(set(), [], "logarit")] == [11]
    assert crawl_requests(set(), [], "cấp số cộng") == []
    assert [request.grade for request in crawl_requests(set(), [], "chủ đề lạ")] == [12]


def test_matching_nodes_ignores_nodes_outside_learning_path(learner_db, monkeypatch):
    monkeypatch.setattr(
        service,
        "learning_path",
        lambda: [{"knowledge_id": "DAO_HAM_CAP_HAI"}],
    )

    assert matching_nodes("đạo hàm") == ["DAO_HAM_CAP_HAI"]


def test_stages_follow_chapter_number_and_first_lesson(monkeypatch):
    from knowledge.graph.chunk import MarkdownChunk

    chunks = [
        MarkdownChunk("toan-10-tap-2:0001", 10, "CHƯƠNG VI. A", "a", "x"),
        MarkdownChunk("toan-10-tap-2:0002", 10, "CHƯƠNG IX. C", "c", "x"),
        MarkdownChunk("toan-10-tap-2:0003", 10, "CHƯƠNG VII. B", "b", "x"),
    ]
    nodes = [{"id": "N", "source_chunks": ["toan-10-tap-2:0003", "toan-10-tap-2:0002"]}]
    monkeypatch.setattr(service, "load_chunks", lambda: chunks)
    monkeypatch.setattr(service, "load_graph", lambda: (nodes, []))

    result = service.stages()

    assert [stage["id"] for stage in result] == ["toan-10-tap-2:6", "toan-10-tap-2:7", "toan-10-tap-2:9"]
    assert result[1]["stations"][0]["knowledge_ids"] == ["N"]
    assert result[2]["stations"][0]["knowledge_ids"] == []


def test_due_reviews_only_wrong_concepts_and_spaces_out_after_correct(learner_db):
    from datetime import datetime, timezone

    with db.get_connection() as conn:
        conn.executemany(
            "INSERT INTO question_knowledge (question_id, knowledge_id) VALUES (?, ?)",
            [("q1", "WRONG"), ("q2", "WRONG"), ("q3", "FIXED"), ("q4", "FIXED"), ("q5", "NEVER_WRONG")],
        )

    attempts = [
        {"question_id": "q1", "correct": 0, "answered_at": "2026-09-01 08:00:00"},
        {"question_id": "q3", "correct": 0, "answered_at": "2026-09-01 08:00:00"},
        {"question_id": "q4", "correct": 1, "answered_at": "2026-09-02 08:00:00"},
        {"question_id": "q4", "correct": 1, "answered_at": "2026-09-05 08:00:00"},
        {"question_id": "q5", "correct": 1, "answered_at": "2026-09-01 08:00:00"},
    ]

    reviews = service.due_reviews(attempts, now=datetime(2026, 9, 6, tzinfo=timezone.utc))

    assert [review["knowledge_id"] for review in reviews] == ["WRONG"]
    assert reviews[0]["question_id"] == "q2"


def answers_of(*results):
    return [
        {"question_id": question_id, "correct": int(correct), "answered_at": "2026-09-01 08:00:00"}
        for question_id, correct in results
    ]


def test_passed_needs_rate_and_every_concept_right_once():
    knowledge = {"a1": ["A"], "a2": ["A"], "b1": ["B"], "c1": ["C"], "c2": ["C"], "c3": ["C"]}

    assert service.passed(answers_of(("a1", 1), ("a2", 0), ("b1", 1), ("c1", 1), ("c2", 1), ("c3", 1)), knowledge)
    assert not service.passed(answers_of(("a1", 1), ("a2", 1), ("b1", 0), ("c1", 1), ("c2", 1), ("c3", 1)), knowledge)
    assert not service.passed(answers_of(("a1", 1), ("a2", 0), ("b1", 1), ("c1", 0), ("c2", 1), ("c3", 1)), knowledge)
    assert not service.passed([], knowledge)


@pytest.fixture
def quest_book(learner_db, monkeypatch):
    def station(name, grade):
        return {"id": f"s-{name}", "name": name, "grade": grade, "knowledge_ids": [name]}

    path = [
        {"id": "g11", "name": "Lớp 11", "stations": [station("S", 11)]},
        {"id": "g12", "name": "Lớp 12", "stations": [station(name, 12) for name in "ABCDEF"]},
        {"id": "h12", "name": "Lớp 12 tiếp", "stations": [station("H", 12)]},
    ]
    monkeypatch.setattr(service, "stages", lambda: path)
    monkeypatch.setattr(service, "keyed_questions", lambda: {f"{name}{number}" for name in "SABCDEH" for number in (1, 2)})

    with db.get_connection() as conn:
        conn.executemany(
            "INSERT INTO question_knowledge (question_id, knowledge_id) VALUES (?, ?)",
            [(f"{name}{number}", name) for name in "SABCDEH" for number in (1, 2)],
        )


def placement_run(grade, **results):
    return {
        "mode": "placement",
        "exam_id": f"placement:{grade}",
        "answers": answers_of(*((f"{name}1", correct) for name, correct in results.items())),
    }


def test_placement_asks_one_question_per_station_in_path_order(quest_book, monkeypatch):
    assert service.quest([])["placement"]["probe"] == "placement:12"

    test = service.quest_test("placement:12", [])
    assert test["question_ids"] == ["A1", "B1", "C1", "D1", "E1", "H1"]

    monkeypatch.setattr(service, "PLACEMENT_QUESTIONS", 3)
    assert service.quest_test("placement:12", [])["question_ids"] == ["A1", "B1", "C1"]
    assert service.quest([placement_run(12, A=1, B=1, C=1)])["placement"]["start"] == "s-D"


def test_quest_test_skips_questions_without_an_answer_key(quest_book, monkeypatch):
    monkeypatch.setattr(service, "keyed_questions", lambda: {"A2", "B1", "B2", "D1"})

    assert service.quest_test("placement:12", [])["question_ids"] == ["A2", "B1", "D1"]


def test_placement_skips_stations_it_cannot_test(quest_book, monkeypatch):
    monkeypatch.setattr(service, "keyed_questions", lambda: {"A1", "D1"})
    assert service.quest_test("placement:12", [])["question_ids"] == ["A1", "D1"]
    perfect = service.quest([placement_run(12, A=1, D=1)])
    assert perfect["placement"]["start"] is None and perfect["current"] is None
    assert service.quest([placement_run(12, A=1, D=0)])["current"] == "s-D"
    assert perfect["stages"][0]["stations"][1]["total_questions"] == 2


def test_placement_starts_at_first_failed_station(quest_book):
    state = service.quest([placement_run(12, A=1, B=1, C=1, D=0, E=1)])
    statuses = {
        item["id"]: item["status"]
        for stage in state["stages"]
        for item in [stage, *stage["stations"]]
    }

    assert state["placement"] == {"done": True, "grade": 12, "probe": None, "start": "s-D"}
    assert state["current"] == "s-D"
    assert statuses == {
        "s-A": "passed", "s-B": "passed", "s-C": "passed", "s-D": "current",
        "s-E": "locked", "s-F": "locked", "g12": "locked", "s-H": "locked", "h12": "locked",
    }


def test_failed_first_station_opens_first_station(quest_book):
    runs = [placement_run(12, A=0, B=1, C=1, D=1, E=1)]
    state = service.quest(runs)

    assert state["placement"] == {"done": True, "grade": 12, "probe": None, "start": "s-A"}
    assert sorted(service.quest_test("s-A", runs)["question_ids"]) == ["A1", "A2"]


def test_placement_uses_latest_completed_attempt(quest_book):
    runs = [placement_run(12, A=1, B=1, C=1, D=1, E=1), placement_run(12, A=0)]
    assert service.quest(runs)["current"] == "s-A"

    runs.append(placement_run(12, A=1, B=1, C=0))
    assert service.quest(runs)["current"] == "s-C"


def test_empty_placement_history_does_not_complete_test(quest_book):
    runs = [{"mode": "placement", "exam_id": "placement:12", "answers": []}]
    assert service.quest(runs)["placement"]["done"] is False


def test_placement_reset_forgets_probes_and_grade(quest_book):
    runs = [placement_run(12, A=1, B=1, C=1, D=1, E=0)]
    runs.append({"mode": "placement", "exam_id": "reset", "answers": []})

    assert service.quest(runs)["placement"] == {"done": False, "grade": 12, "probe": "placement:12", "start": None}

    runs.append(placement_run(12, A=0))
    assert service.quest(runs)["placement"]["done"] is True
    assert service.quest(runs)["current"] == "s-A"


def test_failed_station_chains_obstacles_down_prerequisites(quest_book, monkeypatch):
    prerequisite = {"E": "D", "D": "C", "C": "C"}
    monkeypatch.setattr(
        service, "recommend",
        lambda knowledge_id, user_id: {"action": "review", "knowledge_id": prerequisite[knowledge_id]},
    )
    placed = [placement_run(12, A=1, B=1, C=1, D=1, E=0)]

    def run(mode, exam_id, name):
        return {"mode": mode, "exam_id": exam_id, "answers": answers_of((f"{name}1", 0), (f"{name}2", 1))}

    runs = [*placed, run("checkpoint", "s-E", "E")]
    state = service.quest(runs)

    assert state["obstacle"] == {"id": "obstacle:s-E", "depth": 1, "knowledge_ids": ["D"], "total_questions": 2}
    assert state["current"] == "s-E"
    assert service.quest_test("s-E", runs) is None
    assert sorted(service.quest_test("obstacle:s-E", runs)["question_ids"]) == ["D1", "D2"]

    runs.append(run("obstacle", "obstacle:s-E", "D"))
    assert service.quest(runs)["obstacle"]["knowledge_ids"] == ["C"]

    runs.append(run("obstacle", "obstacle:s-E", "C"))
    assert service.quest(runs)["obstacle"] is None

    cleared = [*placed, run("checkpoint", "s-E", "E"), {
        "mode": "obstacle", "exam_id": "obstacle:s-E", "answers": answers_of(("D1", 1), ("D2", 1)),
    }]
    assert service.quest(cleared)["obstacle"] is None
    assert sorted(service.quest_test("s-E", cleared)["question_ids"]) == ["E1", "E2"]

    prerequisite["E"] = "F"
    state = service.quest(runs[:2])
    assert (state["obstacle"], state["missing"], state["current"]) == (None, ["F"], "s-E")


def test_obstacle_puts_weak_question_type_first(quest_book, monkeypatch):
    monkeypatch.setattr(
        service, "recommend",
        lambda knowledge_id, user_id: {"action": "remediate", "knowledge_id": "D", "type": "true_false"},
    )
    monkeypatch.setattr(service, "question_types", lambda: {"D1": "multiple_choice", "D2": "true_false"})
    runs = [
        placement_run(12, A=1, B=1, C=1, D=1, E=0),
        {"mode": "checkpoint", "exam_id": "s-E", "answers": answers_of(("E1", 0), ("E2", 1))},
    ]

    assert service.quest_test("obstacle:s-E", runs)["question_ids"] == ["D2", "D1"]


def test_skip_covers_every_concept_and_failure_needs_review(quest_book):
    runs = [placement_run(12, A=0)]
    test = service.quest_test("skip:h12", runs)

    assert service.quest(runs)["current"] == "s-A"
    assert sorted(question[0] for question in test["question_ids"]) == list("ABCDEH")

    failed = [*runs, {"mode": "skip", "exam_id": "skip:h12", "answers": answers_of(
        ("H1", 0), ("A1", 1), ("B1", 1), ("C1", 1), ("D1", 1), ("E1", 1),
    )}]
    state = service.quest(failed)

    assert (state["obstacle"], state["current"], state["skip_review"]) == (None, "s-A", ["H"])
    assert service.quest_test("skip:h12", failed) is None

    reviewed = [*failed, {"mode": "review", "exam_id": "review", "answers": answers_of(("H2", 1))}]
    assert service.quest(reviewed)["skip_review"] == []
    assert service.quest_test("skip:h12", reviewed) is not None

    won = [*runs, {"mode": "skip", "exam_id": "skip:h12", "answers": answers_of(
        *((f"{name}1", 1) for name in "ABCDEH"),
    )}]
    state = service.quest(won)

    assert state["current"] is None
    assert [stage["id"] for stage in state["stages"]] == ["g12", "h12"]
    assert {stage["status"] for stage in state["stages"]} == {"passed"}


def test_quest_test_only_opens_current_and_auto_passes_empty_station(quest_book):
    runs = [placement_run(12, A=1, B=1, C=1, D=1, E=0)]

    assert service.quest_test("s-F", runs) is None
    assert sorted(service.quest_test("s-E", runs)["question_ids"]) == ["E1", "E2"]

    runs.append({"mode": "checkpoint", "exam_id": "s-E", "answers": answers_of(("E1", 1), ("E2", 1))})
    state = service.quest(runs)

    assert state["current"] == "g12"
    assert sorted(service.quest_test("g12", runs)["question_ids"]) == sorted(
        f"{name}{number}" for name in "ABCDE" for number in (1, 2)
    )


def test_stocked_concept_still_crawls_last_year_exams(learner_db, monkeypatch):
    for number in range(MIN_QUESTIONS):
        add_mapping(f"Q{number:03d}", "DAO_HAM")
    last_year = service.datetime.now().year - 1
    monkeypatch.setattr(service, "source_years", lambda: {"Q000": last_year, "Q001": last_year - 1})

    requests = crawl_requests(set(), [], "đạo hàm")

    assert [(request.concept, request.year) for request in requests] == [("đạo hàm", last_year)]


def test_lacking_concept_crawls_any_year(learner_db):
    add_mapping("Q000", "DAO_HAM")

    assert [request.year for request in crawl_requests(set(), [], "đạo hàm")] == [None]


# The guest paper of b6a5004, answered before placement results were saved.
EARLIER_PAPER = [
    "00493b9d-35e2-57c4-8df8-8b827516dc9f",
    "578c0e59-3d0a-526d-ba9d-a32bdc3e4137",
    "65eb1c1b-4a4e-5549-b31d-d46f599775f1",
    "3b8dc3e6-da38-54eb-b698-a62ed12cd71e",
    "fec6c129-8b45-5fb8-be29-57e11e7d683c",
    "f0736a66-c3a2-586d-a298-0bc322e971ba",
    "00f89dcb-c836-59b2-9efc-7db7ff4d18a1",
    "3f451620-6248-509e-85ea-a8c97311659a",
    "7bd014e1-c047-5742-a4fb-38dcc392bc61",
    "025e2f87-3925-5df9-8ac7-b2a22fe80d87",
    "fae8a909-68c1-55d8-8a34-4a2fd2cb79f8",
]


def paper_run(question_ids, wrong=()):
    return {
        "mode": "placement", "exam_id": "placement:12",
        "answers": [{"question_id": qid, "correct": qid not in wrong, "answered_at": "2026-12-01 08:00:00"} for qid in question_ids],
    }


def test_earlier_placement_keeps_its_station_after_the_bank_changed():
    assert service.quest([paper_run(EARLIER_PAPER)])["current"] == "toan-12-tap-1:0006"
    assert service.quest([paper_run(EARLIER_PAPER, EARLIER_PAPER[2:3])])["current"] == "toan-12-tap-1:0003"


def test_earlier_runs_keep_their_result_after_links_changed():
    question, concepts = next((q, k) for q, k in service.earlier_path()["links"].items() if k and not set(k) <= set(service.knowledge_of([q]).get(q, [])))
    others = [q for q, links in service.earlier_path()["links"].items() if not set(links) & set(concepts)][:6]
    answers = [{"question_id": question, "correct": 0}, *({"question_id": q, "correct": 1} for q in others)]
    now = service.knowledge_of([question, *others])
    earlier = {"mode": "skip", "exam_id": "skip:x", "answers": answers}
    assert not service.run_passed(earlier, now)
    assert service.run_passed({**earlier, "outcome": "passed"}, now)
    assert not service.run_passed({**earlier, "outcome": "failed"}, {})


def test_outcome_is_saved_from_the_paper_the_student_answered():
    assert service.outcome_of("placement", paper_run(EARLIER_PAPER)["answers"]) == "toan-12-tap-1:0006"
    paper = paper_run(service.quest_test("placement:12", [])["question_ids"])
    assert service.outcome_of("placement", paper["answers"]) == ""
    assert service.outcome_of("practice", paper["answers"]) is None
    assert service.quest([{**paper, "outcome": "toan-12-tap-1:0004"}])["current"] == "toan-12-tap-1:0004"
    assert service.quest([{**paper, "outcome": ""}])["current"] is None


def path_run(mode, exam_id, *wrong, pool=None, **extra):
    earlier = service.earlier_path()
    ids = pool or earlier["stations"][exam_id.removeprefix("skip:")][:6]
    return {"mode": mode, "exam_id": exam_id, "answers": [
        {"question_id": qid, "correct": qid[:8] not in wrong, "answered_at": "2026-12-01 08:00:00"} for qid in ids
    ], **extra}


def test_questions_added_to_an_empty_station_do_not_send_students_back():
    stations = service.earlier_path()["stations"]
    chapter = sorted({*stations["toan-12-tap-1:0006"], *stations["toan-12-tap-1:0007"]})
    runs = [paper_run(EARLIER_PAPER), path_run("checkpoint", "toan-12-tap-1:0006"), path_run("checkpoint", "toan-12-tap-1:0007")]
    assert service.quest(runs)["current"] == "toan-12-tap-1:2"
    runs.append(path_run("checkpoint", "toan-12-tap-1:2", pool=chapter))
    assert service.quest(runs)["current"] == "toan-12-tap-1:0009"
    # A reset starts over, and a new student still gets station 8.
    assert service.quest([*runs, {"mode": "placement", "exam_id": "path:12", "answers": []}])["current"] == "toan-12-tap-1:0001"
    retaken = {**paper_run(EARLIER_PAPER), "outcome": "toan-12-tap-1:0006"}
    assert service.quest([*runs, {"mode": "placement", "exam_id": "reset", "answers": []}, retaken])["current"] == "toan-12-tap-1:0009"
    new = [{**run, "outcome": outcome} for run, outcome in zip(runs, ["toan-12-tap-1:0006", "passed", "passed"])]
    assert service.quest(new)["current"] == "toan-12-tap-1:0008"


def test_correcting_the_missed_question_reopens_the_skip_test():
    links = service.earlier_path()["links"]
    missed = next(qid for qid in links if qid.startswith("79878691"))
    pool = [missed, *service.earlier_path()["stations"]["toan-12-tap-1:0001"][:9]]
    failed = path_run("skip", "skip:toan-12-tap-1:1", "79878691", pool=pool)
    runs = [paper_run(EARLIER_PAPER), failed]
    knowledge = service.knowledge_of(sorted({answer["question_id"] for run in runs for answer in run["answers"]}))
    assert not service.run_passed(failed, knowledge)
    practised = path_run("practice", "x", pool=[missed])
    assert service.skip_review([*runs, practised], knowledge) == []
    # Whatever still keeps it closed comes up in the daily review.
    left = service.skip_review(runs, knowledge)
    answers = [answer for run in runs for answer in run["answers"]]
    assert left and set(left) <= {review["knowledge_id"] for review in service.due_reviews(answers, forced=left) if review["question_id"]}


@pytest.mark.parametrize("station, missed, concept", [
    ("toan-12-tap-2:0002", "85abde4c", "TICH_PHAN"),  # its earlier concept has no question left
    ("toan-12-tap-1:0007", "38df8ac3", "TOA_DO_CUA_DIEM"),  # it has no concept today
])
def test_missed_question_keeps_an_exercise_after_its_links_changed(station, missed, concept):
    links = service.earlier_path()["links"]
    missed_id = next(qid for qid in links if qid.startswith(missed))
    others = [qid for qid in service.earlier_path()["stations"][station] if not {*links[qid]} & {*links[missed_id]}]
    pool = [missed_id, *others[:5]]
    run = path_run("checkpoint", station, missed, pool=pool)
    knowledge = service.knowledge_of(pool)
    assert not service.run_passed(run, knowledge)
    obstacle, _ = service.obstacle_of(station, [run], knowledge, None)
    assert obstacle["knowledge_ids"] == [concept]


def rows(*prefixes):
    return [next(item["id"] for item in service.load_items() if item["id"].startswith(prefix)) for prefix in prefixes]


def test_new_keys_preserve_first_papers_and_previous_placement_results(monkeypatch):
    added = set(rows("8d7aca18", "d74b1c54", "a0b16663", "7610f1cf", "94ce32e9", "4950f276", "7e6b56c3", "df393b45"))
    keyed = service.keyed_questions()
    assert added <= keyed

    def snapshot():
        start = [{"mode": "placement", "exam_id": "path:12", "answers": []}]
        placement = service.quest_test("placement:12", [])["question_ids"]
        checkpoint = service.quest_test("toan-12-tap-1:0001", start)["question_ids"]
        results = []
        for ids in service.earlier_path()["papers"]:
            for wrong in ([], ids, ids[:1]):
                run = paper_run(ids, wrong)
                outcome = service.outcome_of("placement", run["answers"])
                saved = {**run, "outcome": outcome}
                results.append((outcome, service.quest([run])["current"], service.quest([saved])["current"]))
        return placement, checkpoint, results

    current = snapshot()
    monkeypatch.setattr(service, "keyed_questions", lambda: keyed - added)
    assert snapshot() == current


def test_review_finished_before_the_links_changed_keeps_the_skip_test_open():
    quiz = rows("1521f11c", "7695d5a5", "810a57f4", "a0b16663", "24b32060", "dc3d9323", "58480465", "38df8ac3",
                "85abde4c", "22de7ecf", "00493b9d", "79878691", "8bf79e9e", "225c9c80", "94f9b005")
    failed = path_run("skip", "skip:toan-12-tap-2:4", "94f9b005", pool=quiz)
    review = [path_run("practice", "x", pool=[qid]) for qid in rows("b38fcfd2", "5459e396", "a98d3543")]
    knowledge = service.knowledge_of(sorted({answer["question_id"] for run in [failed, *review] for answer in run["answers"]}))
    assert service.skip_review([failed], knowledge)
    assert service.skip_review([failed, *review], knowledge) == []
    # A run on today's links needs today's concepts.
    assert service.skip_review([{**failed, "outcome": "failed"}, *review], knowledge)


def test_late_station_run_does_not_pass_the_stations_before_it():
    blank = {**paper_run(EARLIER_PAPER, EARLIER_PAPER), "outcome": "toan-12-tap-1:0001"}
    late = path_run("checkpoint", "toan-12-tap-1:0005", *[qid[:8] for qid in service.earlier_path()["stations"]["toan-12-tap-1:0005"]])
    state = service.quest([paper_run(EARLIER_PAPER), {"mode": "placement", "exam_id": "reset", "answers": []}, blank, late])
    assert state["current"] == "toan-12-tap-1:0001" and state["obstacle"] is None


def test_retake_opened_before_the_bank_changed_uses_its_own_stations():
    paper = rows("875907c6", "0d1ed552", "f0736a66", "f5538e57", "65eb1c1b", "2f787d7d", "fae8a909",
                 "578c0e59", "79878691", "d40b1a88", "8aed2a80", "225c9c80", "5e924a75")
    assert service.outcome_of("placement", paper_run(paper)["answers"]) == "toan-12-tap-1:0006"
