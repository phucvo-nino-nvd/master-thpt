from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import sqlite3

import pytest
from fastapi import BackgroundTasks
from langsmith import tracing_context
from common.schema import Evaluation, QuestionPart
from history import db, main as history
from knowledge.bank.main import Item
from roles.learner import db as learner_db
from roles.learner.schema import ErrorDiagnosis
from roles.teacher import main as teacher
from roles.teacher.rubric import maximum_score, question_score, score_on_ten


@pytest.fixture(autouse=True)
def no_tracing():
    with tracing_context(enabled=False):
        yield


def item(qid, kind='multiple_choice'):
    return Item(id=qid, source_url='test://exam', source_title='Exam', number=qid,
                type=kind, content='Question', solution='Chọn A.',
                parts=[QuestionPart(label=c, content=c, solution='ĐÚNG.') for c in 'abcd'] if kind == 'true_false' else [])


@pytest.fixture
def history_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'history.db')
    monkeypatch.setattr(learner_db, 'DB_PATH', tmp_path / 'learner.db')
    db.init_db()
    learner_db.init_db()
    monkeypatch.setattr(history, 'bank_rows', lambda: [])


@pytest.mark.parametrize('count,expected', [(5, 6.0), (10, 3.0)])
def test_same_three_correct_answers_are_scaled_to_actual_test_length(history_db, count, expected):
    attempt = history.start_history('test', 'checkpoint')
    for i in range(count):
        history.save_answer(attempt.history_id, str(i), 'A',
            Evaluation(score=.25 if i < 3 else 0, correct=i < 3, feedback=''), max_score=.25)
    assert history.get_history(attempt.history_id).total_score == expected
    assert history.list_history()[0].total_score == expected


def test_mixed_rubric_retains_partial_true_false_credit(history_db):
    attempt = history.start_history('mixed', 'practice')
    items = [item('mc'), item('tf', 'true_false'), item('sa', 'short_answer')]
    verdicts = [Evaluation(score=.25, correct=True, feedback=''),
                Evaluation(score=question_score('true_false', False, [True, True, False, False]), correct=False, part_correct=[True, True, False, False], feedback=''),
                Evaluation(score=.5, correct=True, feedback='')]
    for q, verdict in zip(items, verdicts):
        history.save_answer(attempt.history_id, q.id, 'A', verdict, max_score=maximum_score(q))
    detail = history.get_history(attempt.history_id)
    assert detail.correct_count == 2
    assert detail.total_score == 5.71  # (0.25 + 0.25 + 0.5) / (0.25 + 1 + 0.5) * 10
    assert [q.evaluation.score for q in detail.questions] == [.25, .25, .5]


def test_existing_history_uses_question_rubrics_without_overwriting_raw_scores(history_db, monkeypatch):
    bank = [item(str(i)) for i in range(5)]
    monkeypatch.setattr(history, 'bank_rows', lambda: [q.model_dump() for q in bank])
    attempt = history.start_history('old', 'checkpoint')
    for i, q in enumerate(bank):
        history.save_answer(attempt.history_id, q.id, 'A', Evaluation(score=.25 if i < 3 else 0, correct=i < 3, feedback=''))
    assert history.list_history()[0].total_score == 6
    assert history.get_history(attempt.history_id).total_score == 6
    with db.get_connection() as conn:
        assert conn.execute('SELECT SUM(score) FROM history_question').fetchone()[0] == .75


def test_saved_maximum_survives_question_bank_changes(history_db, monkeypatch):
    attempt = history.start_history('old', 'checkpoint')
    history.save_answer(attempt.history_id, 'q', 'A', Evaluation(score=.25, correct=True, feedback=''), max_score=.25)
    def unavailable():
        raise AssertionError('New attempts must not need the question bank to recover the rubric')
    monkeypatch.setattr(history, 'bank_rows', unavailable)
    assert history.get_history(attempt.history_id).total_score == 10
    assert history.list_history()[0].total_score == 10


def test_empty_attempt_and_official_ten_point_rubric(history_db):
    attempt = history.start_history('empty', 'exam')
    assert history.get_history(attempt.history_id).total_score == 0
    assert score_on_ten(7.25, 12*.25 + 4*1 + 6*.5) == 7.25


def test_migration_preserves_existing_rows(tmp_path, monkeypatch):
    path = tmp_path / 'old.db'
    monkeypatch.setattr(db, 'DB_PATH', path)
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE history_question (question_id TEXT, score REAL)')
        conn.execute("INSERT INTO history_question VALUES ('q', 0.25)")
    db.init_db()
    db.init_db()
    with db.get_connection() as conn:
        row = conn.execute('SELECT question_id, score, max_score FROM history_question').fetchone()
        assert tuple(row) == ('q', .25, None)


@pytest.mark.parametrize('mode', ['exam', 'checkpoint'])
def test_submit_response_matches_history_weighted_score(history_db, monkeypatch, mode):
    from api import router
    from api.schema import SubmitRequest, Submission
    items = {'1': item('1'), '2': item('2', 'true_false')}
    verdicts = [Evaluation(score=.25, correct=True, feedback=''), Evaluation(score=.25, correct=False, part_correct=[True,True,False,False], feedback='')]
    monkeypatch.setattr(router, 'items_of', lambda ids: [items[qid].model_dump() for qid in ids])
    monkeypatch.setattr(router, 'grade', lambda *args, **kwargs: {'final_evaluations':verdicts, 'total_score':.5})
    monkeypatch.setattr(router, 'node_map', lambda: {})
    monkeypatch.setattr(router, 'runs_of', lambda **kwargs: [])
    monkeypatch.setattr(router, 'quest', lambda *args, **kwargs: {'missing':[]})
    creds, background = SimpleNamespace(decoded={'sub':'student'}), BackgroundTasks()
    request = SubmitRequest(exam_id='test', mode=mode, answers=[Submission(question_id='1',student_answer='A'), Submission(question_id='2', student_answer=[True,True,False,False])])
    assert router.post_exam_submit(request, background, creds).exam_id == 'test'
    assert router.get_grading_status(creds).exam_id == 'test'
    assert router.get_grading_status(SimpleNamespace(decoded={'sub':'other'})).exam_id is None
    with pytest.raises(router.HTTPException) as busy:
        router.post_exam_submit(request, BackgroundTasks(), creds)
    assert busy.value.status_code == 409
    for task in background.tasks:
        task.func(*task.args, **task.kwargs)
    result = router.get_grading_status(creds).result
    assert router.get_grading_status(creds).exam_id is None
    assert result.total_score == 4.0  # 0.5 / 1.25 * 10
    assert history.get_history(result.history_id, user_id='student').total_score == result.total_score


def test_submission_uses_one_snapshot_and_keeps_answer_order(history_db, monkeypatch):
    from api import router
    from api.schema import Submission, SubmitRequest

    student = SimpleNamespace(decoded={'sub': 'student'})
    answers = [Submission(question_id=str(i), student_answer='A') for i in range(22)]
    body = SubmitRequest(exam_id='quiz', attempt_id=uuid4(), answers=answers)
    read = Mock(return_value=[item(a.question_id).model_dump() for a in reversed(answers)])
    monkeypatch.setattr(router, 'items_of', read)
    tasks = BackgroundTasks()
    read.return_value.pop()
    with pytest.raises(router.HTTPException) as failed:
        router.post_exam_submit(body, tasks, student)
    assert failed.value.status_code == 404 and not tasks.tasks
    assert not history.list_history(user_id='student') and 'student' not in router.main.grading
    read.return_value.append(item('0').model_dump())
    read.reset_mock()
    try:
        router.post_exam_submit(body, tasks, student)
        read.assert_called_once_with({a.question_id for a in answers})
        task, = tasks.tasks
        assert [entry['item'].id for entry in task.args[1]] == [a.question_id for a in answers]
    finally:
        router.release_submission('student')


def test_submit_retry_returns_one_result_per_user_and_attempt(history_db, monkeypatch):
    from api import router
    from api.schema import Submission, SubmitRequest

    monkeypatch.setattr(router, 'graded', {})
    monkeypatch.setattr(router, 'items_of', lambda ids: [item(qid).model_dump() for qid in ids])
    calls = []

    def grade(submissions, *, user_id, mode, defer_learning):
        assert defer_learning
        calls.append(user_id)
        return {'final_evaluations': [Evaluation(score=.25, correct=True, feedback='A')]}

    monkeypatch.setattr(router, 'grade', grade)
    body = SubmitRequest(exam_id='test', attempt_id=uuid4(), answers=[Submission(question_id='1', student_answer='A')])
    student = SimpleNamespace(decoded={'sub': 'student'})
    first = BackgroundTasks()
    assert router.post_exam_submit(body, first, student).exam_id == 'test'
    assert router.get_grading_status(student, body.attempt_id).exam_id == 'test'
    retry = body.model_copy(update={'duration_seconds': 42})
    another = BackgroundTasks()
    assert router.post_exam_submit(retry, another, student).exam_id == 'test'
    assert not another.tasks
    task, = first.tasks
    task.func(*task.args, **task.kwargs)
    result = router.get_grading_status(student).result
    router.graded.clear()
    assert router.get_grading_status(student, body.attempt_id).result == result
    assert router.get_grading_status(student, uuid4()).result is None
    assert router.post_exam_submit(retry, another, student).result == result
    assert not another.tasks
    with monkeypatch.context() as busy:
        busy.setitem(router.main.grading, 'student', 'practice')
        assert router.post_exam_submit(retry, another, student).result == result
        assert router.main.grading['student'] == 'practice'
        assert not another.tasks
    changed = body.model_copy(update={'answers': [Submission(question_id='1', student_answer='B')]})
    with pytest.raises(router.HTTPException) as conflict:
        router.post_exam_submit(changed, another, student)
    assert conflict.value.status_code == 409
    for user, request in [('other', body), ('student', body.model_copy(update={'attempt_id': uuid4()}))]:
        background = BackgroundTasks()
        router.post_exam_submit(request, background, SimpleNamespace(decoded={'sub': user}))
        task, = background.tasks
        task.func(*task.args, **task.kwargs)
    assert calls == ['student', 'other', 'student']
    assert len(history.list_history(user_id='student')) == 2
    assert router.get_grading_status(student, body.attempt_id).result == result


def test_duplicate_questions_cannot_change_the_score_on_replay(history_db, monkeypatch):
    from api import router
    from api.schema import Submission, SubmitRequest

    monkeypatch.setattr(router, 'items_of', Mock(side_effect=AssertionError('Duplicates must be rejected before lookup')))
    student = SimpleNamespace(decoded={'sub': 'student'})
    answers = [Submission(question_id='q', student_answer=answer) for answer in ('A', 'B')]
    request = SubmitRequest(exam_id='test', attempt_id=uuid4(), answers=answers)
    with pytest.raises(router.HTTPException) as rejected:
        router.post_exam_submit(request, BackgroundTasks(), student)
    assert rejected.value.status_code == 422
    assert 'student' not in router.main.grading and 'student' not in router.submitting


def test_failed_record_rolls_back_partial_attempt(history_db):
    verdict = Evaluation(score=.25, correct=True, feedback='A')
    with pytest.raises(sqlite3.IntegrityError):
        history.start_history('exam', answers=[('1', 'A', verdict, .25), (None, 'A', verdict, .25)])
    assert not history.list_history()


@pytest.mark.parametrize('flow,class_id', [
    ('key', None), ('background', None), ('practice', None),
    ('key', '12A'), ('background', '12A'),
])
@pytest.mark.parametrize('failure', ['history', 'learner'])
def test_retry_applies_progress_once_after_a_failed_write(history_db, monkeypatch, flow, class_id, failure):
    from api import router
    from api.schema import CheckRequest, Submission, SubmitRequest

    learner_db.init_db()
    with learner_db.get_connection() as conn:
        conn.execute("INSERT INTO question_knowledge VALUES ('q', 'topic')")
    monkeypatch.setattr(router, 'graded', {})
    monkeypatch.setattr(router, 'find_item', item)
    monkeypatch.setattr(router, 'items_of', lambda ids: [item(qid).model_dump() for qid in ids])
    verdict = Evaluation(score=0, correct=False, feedback='Sai.')
    monkeypatch.setattr(router.main, 'graded', lambda _: (verdict, False))
    monkeypatch.setattr(router.main, 'diagnose_answer', lambda *args: ErrorDiagnosis(error_type='wrong_setup', confidence=.9))
    monkeypatch.setattr(router.main, 'restock_concept', Mock(return_value=(None, None)))
    student = SimpleNamespace(decoded={'sub': 'student'})
    answer = Submission(question_id='q', student_answer='B')
    if class_id:
        from api import account
        from api.schema import AccountUpdate, ClassRequest
        account.save_account('teacher', AccountUpdate(role='teacher'))
        room = account.create_class('teacher', ClassRequest(name=class_id, grade=12, teacher_name='QA'))
        class_id = room['id']
        account.invited_class('student', room['invite_code'], 'QA')
        account.save_assignment('teacher', class_id, 'assignment:quiz', 'Quiz', 10, [item('q').model_dump()], {})
        if flow == 'background':
            monkeypatch.setattr(router, 'key_evaluation', lambda *args: None)
    body = SubmitRequest(exam_id='assignment:quiz' if class_id else 'quiz', attempt_id=uuid4(),
                         answers=[answer], guest=flow == 'key' and class_id is None)
    history_id = router.attempt_history_id(body.attempt_id, 'student')
    if flow == 'practice':
        history.start_history('quiz', user_id='student', history_id=history_id)
        stale = history.get_history(history_id, user_id='student')
        check = CheckRequest(history_id=history_id, **answer.model_dump())

    def submit():
        if flow == 'practice':
            return router.post_practice_check(check, student)
        background = BackgroundTasks()
        status = router.post_exam_submit(body, background, student)
        if not status.result:
            task, = background.tasks
            task.func(*task.args, **task.kwargs)
            status = router.get_grading_status(student, body.attempt_id)
        return status.result

    with monkeypatch.context() as down:
        if failure == 'history':
            # Fail after the history row was inserted, before its answers were saved.
            target = router if flow == 'practice' else history
            down.setattr(target, 'save_answer', Mock(side_effect=sqlite3.OperationalError('disk full')))
        else:
            # Abort halfway through writing progress, after the error and overall mastery.
            with learner_db.get_connection() as conn:
                conn.execute("""CREATE TRIGGER fail_progress BEFORE INSERT ON knowledge_state
                                WHEN NEW.type != 'overall' BEGIN SELECT RAISE(ABORT, 'disk full'); END""")
        if flow == 'background':
            assert submit() is None
        else:
            with pytest.raises(router.HTTPException) as failed:
                submit()
            assert failed.value.status_code == 503
        assert 'student' not in router.main.grading and 'student' not in router.submitting
        assert not history.get_answer(history_id, 'q', user_id='student')
        assert len(history.list_history(user_id='student')) == int(flow == 'practice')
        with learner_db.get_connection() as conn:
            assert not conn.execute('SELECT * FROM knowledge_state').fetchall()
            assert not conn.execute('SELECT * FROM mastery_history').fetchall()
            assert not conn.execute('SELECT * FROM error_state').fetchall()
            conn.execute('DROP TRIGGER IF EXISTS fail_progress')
        router.main.restock_concept.assert_not_called()

    result = submit()
    assert result is not None and submit() == result
    if flow == 'practice':
        # Simulate another worker that checked the attempt before the first commit.
        monkeypatch.setattr(router, 'get_history', lambda *args, **kwargs: stale)
        assert submit() == result
    if flow == 'key':
        router.main.restock_concept.assert_not_called()
    else:
        router.main.restock_concept.assert_called_once_with({'topic'}, user_id='student')
    assert len(history.list_history(user_id='student')) == 1
    assert history.get_answer(history_id, 'q', user_id='student').student_answer == 'B'
    with learner_db.get_connection() as conn:
        rows = conn.execute('SELECT type, attempts, incorrect FROM knowledge_state').fetchall()
        assert {tuple(row) for row in rows} == {('overall', 1, 1), ('multiple_choice', 1, 1)}
        snapshots = conn.execute('SELECT class_id FROM mastery_history WHERE user_id = ? AND knowledge_id = ?',
                                 ('student', 'topic')).fetchall()
        assert sorted(row['class_id'] for row in snapshots) == (['', class_id] if class_id else [''])
        errors = conn.execute('SELECT error_type, count, recent_count FROM error_state').fetchall()
        assert [tuple(row) for row in errors] == ([] if flow == 'key' else [('wrong_setup', 1, 1)])


def test_parallel_workers_record_one_result_and_one_mastery_change(history_db):
    from concurrent.futures import ThreadPoolExecutor
    from api import router
    from api.schema import Submission, SubmitRequest

    learner_db.init_db()
    with learner_db.get_connection() as conn:
        conn.execute("INSERT INTO question_knowledge VALUES ('q', 'topic')")
    body = SubmitRequest(exam_id='quiz', attempt_id=uuid4(), answers=[Submission(question_id='q', student_answer='A')])
    submissions = [{'item': item('q'), 'student_answer': 'A'}]
    verdict = Evaluation(score=.25, correct=True, feedback='A')
    states = [router.grade_by_key(submissions, [verdict], user_id='student', defer_learning=True) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        writes = [pool.submit(router.recorded, body, submissions, state, 'student') for state in states]
        assert writes[0].result(timeout=10) == writes[1].result(timeout=10)
    assert len(history.list_history(user_id='student')) == 1
    with learner_db.get_connection() as conn:
        assert conn.execute("SELECT attempts FROM knowledge_state WHERE type='overall'").fetchone()[0] == 1


@pytest.mark.parametrize('flow', ['submit', 'status', 'practice'])
def test_history_read_failure_can_be_retried_without_blocking_other_students(history_db, monkeypatch, flow):
    from api import router
    from api.schema import CheckRequest, SubmitRequest

    actor = SimpleNamespace(decoded={'sub': 'student'})
    attempt = uuid4()

    def busy(*args, **kwargs):
        assert not router.submit_lock.locked()
        raise sqlite3.OperationalError('database is locked')

    monkeypatch.setattr(router, 'get_history', busy)
    with pytest.raises(router.HTTPException) as exc:
        if flow == 'submit':
            request = SubmitRequest(exam_id='quiz', attempt_id=attempt, answers=[])
            router.post_exam_submit(request, BackgroundTasks(), actor)
        elif flow == 'status':
            router.get_grading_status(actor, attempt)
        else:
            check = CheckRequest(history_id='h', question_id='q', student_answer='A')
            router.post_practice_check(check, actor)
    assert exc.value.status_code == 503
    assert 'student' not in router.main.grading and 'student' not in router.submitting


def test_completed_attempt_is_rechecked_even_with_no_answers(history_db):
    from api import router
    from api.schema import SubmitRequest

    body = SubmitRequest(exam_id='quiz', attempt_id=uuid4(), answers=[])

    def record():
        state = router.grade_by_key([], [], user_id='student', defer_learning=True)
        return router.recorded(body, [], state, 'student')

    assert record() == record()
    assert len(history.list_history(user_id='student')) == 1


def test_conflicting_worker_cannot_replace_saved_answer_or_progress(history_db):
    from api import router
    from api.schema import Submission, SubmitRequest

    learner_db.init_db()
    with learner_db.get_connection() as conn:
        conn.execute("INSERT INTO question_knowledge VALUES ('q', 'topic')")
    attempt = uuid4()

    def record(answer):
        body = SubmitRequest(exam_id='quiz', attempt_id=attempt, answers=[Submission(question_id='q', student_answer=answer)])
        entries = [{'item': item('q'), 'student_answer': answer}]
        verdict = Evaluation(score=.25 if answer == 'A' else 0, correct=answer == 'A', feedback='A')
        state = router.grade_by_key(entries, [verdict], user_id='student', defer_learning=True)
        return router.recorded(body, entries, state, 'student')

    first = record('A')
    with pytest.raises(router.HTTPException) as exc:
        record('B')
    assert exc.value.status_code == 409
    saved = history.get_history(first.history_id, user_id='student')
    assert saved.questions[0].student_answer == 'A'
    with learner_db.get_connection() as conn:
        row = conn.execute("SELECT attempts, incorrect FROM knowledge_state WHERE type='overall'").fetchone()
        assert tuple(row) == (1, 0)


@pytest.mark.parametrize('failure', ['pool', 'verifier'])
def test_failed_exam_releases_grading_and_accepts_the_same_attempt(history_db, monkeypatch, failure):
    from api import router
    from api.schema import Submission, SubmitRequest

    student = SimpleNamespace(decoded={'sub': 'student'})
    question = item('q').model_copy(update={'solution': ''})
    answer = Submission(question_id='q', student_answer='C')
    body = SubmitRequest(exam_id='quiz', attempt_id=uuid4(), answers=[answer])
    verdict = Evaluation(score=.25, correct=True, feedback='Đã kiểm lại.')
    monkeypatch.setattr(router, 'graded', {})
    monkeypatch.setattr(router, 'items_of', lambda ids: [question.model_dump()])
    monkeypatch.setattr(router.main, 'evaluate', Mock(return_value=verdict))
    monkeypatch.setattr(router.main, 'verify', Mock(return_value=verdict))
    monkeypatch.setattr(router.main, 'learner_agent', Mock(return_value={}))
    monkeypatch.setattr(router.main, 'save_solution', Mock())

    def submit():
        background = BackgroundTasks()
        assert router.post_exam_submit(body, background, student).exam_id == 'quiz'
        task, = background.tasks
        task.func(*task.args, **task.kwargs)
        assert 'student' not in router.main.grading and 'student' not in router.submitting
        return router.get_grading_status(student, body.attempt_id)

    with monkeypatch.context() as down:
        offline = Mock(side_effect=RuntimeError('offline'))
        if failure == 'pool':
            down.setattr(router, 'ThreadPoolExecutor', offline)
        else:
            down.setattr(router.main, 'verify', offline)
        assert 'Nộp lại' in submit().error
        offline.assert_called_once()
        router.main.learner_agent.assert_not_called()
        assert not history.list_history(user_id='student')
    assert submit().result.per_question['q'] == verdict
    assert len(history.list_history(user_id='student')) == 1
    router.main.learner_agent.assert_called_once()


def test_solution_opens_stream_before_model_and_emits_each_chunk(monkeypatch):
    seen = []
    class Model:
        def stream(self, prompt):
            seen.append(prompt)
            for token in ['Bước 1.', ' Bước 2.']:
                seen.append(token)
                yield SimpleNamespace(content=token)
    monkeypatch.setattr(teacher, 'chat_model', lambda model: Model())
    events = teacher.explain(item('1'), 'B', Evaluation(score=0, correct=False, feedback='Chưa đúng.'))
    assert next(events)['type'] == 'model'
    assert seen == []
    assert next(events) == {'type':'content','content':'Bước 1.'}
    assert len(seen) == 2  # second token has not been generated yet
    prompt = seen[0]
    assert [role for role, content in prompt] == ['system','user']
    assert 'structured schema' not in prompt[0][1]
    assert 'Reference solution:' in prompt[1][1]
    assert 'Chưa đúng.' in prompt[1][1]
    assert list(events) == [{'type':'content','content':' Bước 2.'}]


def test_concurrent_initialization_migrates_old_database_once(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    path = tmp_path / "concurrent.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE history_question (question_id TEXT, score REAL)")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: db.init_db(), range(4)))
    with db.get_connection() as conn:
        assert [row["name"] for row in conn.execute("PRAGMA table_info(history_question)")].count("max_score") == 1


def test_restore_latex_recovers_unescaped_json_backslashes():
    broken = '$\x0crac{1}{2} \times 3 \neq x$, \x08eta \rightarrow\nĐúng.\r\nHết'
    assert teacher.restore_latex(broken) == '$\\frac{1}{2} \\times 3 \\neq x$, \\beta \\rightarrow\nĐúng.\r\nHết'


@pytest.mark.parametrize('mode, outcome', [('placement', 'station-6'), ('checkpoint', 'passed'), ('exam', None)])
def test_submitted_run_keeps_its_outcome(history_db, monkeypatch, mode, outcome):
    from api import router
    from api.schema import Submission, SubmitRequest

    monkeypatch.setattr(router, 'outcome_of', lambda kind, answers: outcome if (kind, answers) == (mode, [{'question_id': '1', 'correct': True}]) else 'wrong')
    body = SubmitRequest(exam_id='paper', mode=mode, answers=[Submission(question_id='1', student_answer='A')])
    evaluation = Evaluation(score=.25, correct=True, feedback='A')
    router.recorded(body, [{'item': item('1'), 'student_answer': 'A'}], {'final_evaluations': [evaluation]}, 'student')
    run, = history.runs_of(user_id='student')
    assert (run['mode'], run['outcome'], len(run['answers'])) == (mode, outcome, 1)
