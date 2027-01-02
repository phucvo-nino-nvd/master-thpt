"""Linux loopback benchmark. Run one path and one level per invocation."""

import argparse
import asyncio
from collections import Counter
from datetime import datetime
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import sys
import tempfile
import time
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

import httpx

ROOT = Path(__file__).resolve().parents[3]
HOST, PORT = "127.0.0.1", 8150
PAPER = "d2a8e56a-9522-5d62-afa7-89c40c07339a"
REPEATS = 3
# For this paper only, including the private tag for class question III.5.
PROGRESS = {"guest-key": (41, 20, 0), "class": (43, 42, 0), "signed": (41, 20, 1)}


def serve(sock, path, users, flow, pipe, held, release):
    # Never load local secrets or contact a provider, even on unexpected paths.
    import dotenv
    import uvicorn
    from fastapi import Request

    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo"):
            raise RuntimeError("Outbound connection blocked")

    sys.addaudithook(offline)
    os.environ.clear()
    os.environ.update(DATALAB_API_KEY="dummy", TAVILY_API_KEY="dummy", CLERK_JWKS_URL="https://invalid.test/")
    dotenv.load_dotenv = lambda *a, **kw: False
    sys.path.insert(0, str(ROOT / "backend"))
    import history.db as history
    import knowledge.bank.main as bank
    import roles.learner.db as learner

    bank.ITEM_BANK_PATH = Path(shutil.copy(bank.ITEM_BANK_PATH, path))
    history.DB_PATH = path / "history.db"
    source = learner.DB_PATH.as_uri() + "?mode=ro&immutable=1"
    learner.DB_PATH = path / "learner.db"
    learner.init_db()
    with sqlite3.connect(source, uri=True) as src, learner.get_connection() as dst:
        dst.executemany("INSERT INTO question_knowledge VALUES (?,?)", src.execute("SELECT * FROM question_knowledge"))

    import api.router as api
    from roles.learner.schema import ErrorDiagnosis

    def identity(request: Request):
        return SimpleNamespace(decoded={"sub": request.headers["x-student"]})

    def evaluate(item, answer):
        time.sleep(0.025)
        return api.key_evaluation(item, answer)

    # Hold one retry probe before the transaction, never a timed request.
    original = api.recorded

    def record(request, submissions, state, user_id):
        if user_id == "hold" and not release.is_set():
            held.set()
            if not release.wait(5):
                raise TimeoutError("Missing retry")
        return original(request, submissions, state, user_id)

    api.app.dependency_overrides[api.clerk_guard] = identity
    api.main.evaluate = evaluate
    api.main.diagnose_answer = lambda *a: ErrorDiagnosis(error_type="wrong_formula", confidence=1)
    api.stock_practice = lambda *a, **kw: None
    api.recorded = record

    exam = PAPER
    items = [r for r in api.load_items() if api.document_id_of(r["source_url"]) == PAPER]
    items.sort(key=lambda r: (api.SECTION_ORDER[r["type"]], int(r["number"])))
    if flow == "class":
        teacher = SimpleNamespace(decoded={"sub": "teacher"})
        api.save_account("teacher", api.AccountUpdate(role="teacher"))
        room = api.post_class(api.ClassRequest(name="12A", grade=12, teacher_name="QA"), teacher)
        for user in users:
            api.invited_class(user, room["invite_code"], user)
        # III.5 is intentionally outside the graph. This tag stays in the test worksheet.
        tags = [["BANG_THONG_KE"] if row["id"] == "15fc177c-fd87-5a6f-8794-fd289947dea0" else [] for row in items]
        assignment = api.AssignmentRequest(document_id=PAPER, tags=tags)
        exam = api.post_assignment(room["id"], assignment, teacher)["id"]
        items = api.class_work(users[0], exam)["items"]
    answers = [{"question_id": r["id"], "student_answer": api.answer_of(api.Item.model_validate(r))} for r in items]
    assert len(answers) == 22 and all(a["student_answer"] for a in answers)
    assert answers[0]["student_answer"] == "A"
    answers[0]["student_answer"] = "B"  # One incorrect choice exercises the fake grader.
    pipe.send(dict(exam_id=exam, mode="exam", answers=answers, guest=flow == "guest-key", duration_seconds=60))
    uvicorn.Server(uvicorn.Config(api.app, workers=1, log_level="warning")).run(sockets=[sock])


def attempt(user):
    return str(uuid5(NAMESPACE_URL, user))


def history_id(user):
    return str(uuid5(NAMESPACE_URL, f"attempt:{user}:{attempt(user)}"))


def expected_questions(body):
    # Independent rubric for the fixed answers: only I.1 is wrong.
    expected = {}
    for i, entry in enumerate(body["answers"]):
        maximum = .25 if i < 12 else 1.0 if i < 16 else .5
        parts = [True] * 4 if 12 <= i < 16 else []
        expected[entry["question_id"]] = (entry["student_answer"], i != 0, maximum if i else 0, maximum, parts)
    assert len(expected) == 22
    return expected


def check_saved(rows, users, expected):
    pending = {(history_id(u), q) for u in users for q in expected}
    scores, maxima = Counter(), Counter()
    for h, q, answer, correct, score, maximum, parts in rows:
        assert (h, q) in pending, ("Duplicate or unexpected answer", h, q)
        pending.remove((h, q))
        actual = (json.loads(answer), correct, score, maximum, json.loads(parts))
        assert actual == expected[q], ("Incorrect saved answer or grade", h, q)
        scores[h] += score
        maxima[h] += maximum
    assert not pending, ("Missing answers", len(pending))
    for u in users:
        h = history_id(u)
        assert (scores[h], maxima[h]) == (9.75, 10), ("Incorrect total", h)


def progress_counts(progress, users, flow):
    counts = []
    for rows, target in zip(progress, PROGRESS[flow], strict=True):
        per_user = Counter(row[0] for row in rows)
        assert per_user == Counter({u: target for u in users}), ("Incorrect progress counts", per_user)
        counts.append(per_user[users[0]])  # All users, including those with zero errors, were checked.
    return counts


def snapshot(path, users, body, expected, flow, reset=False):
    with sqlite3.connect(path / "history.db") as db:
        db.execute("ATTACH DATABASE ? AS learner", (str(path / "learner.db"),))
        histories = {(history_id(u), u, body["exam_id"], body["mode"]) for u in users}
        assert set(db.execute("SELECT id,user_id,exam_id,mode FROM history")) == histories
        rows = db.execute("""SELECT history_id,question_id,student_answer,correct,score,max_score,part_correct
                             FROM history_question""")
        check_saved(rows, users, expected)
        progress = [
            set(db.execute("SELECT user_id,knowledge_id,type,attempts,correct,incorrect,mastery FROM knowledge_state")),
            set(db.execute("SELECT user_id,class_id,knowledge_id,week,mastery FROM mastery_history")),
            set(db.execute("SELECT user_id,knowledge_id,type,error_type,count,recent_count FROM error_state")),
        ]
        counts = progress_counts(progress, users, flow)
        if reset:
            for table in ("history_question", "history", "knowledge_state", "mastery_history", "error_state"):
                db.execute(f"DELETE FROM {table}")
        return progress, counts


def memory():
    values = {k: int(v.split()[0]) for k, v in (s.split(":") for s in Path("/proc/meminfo").read_text().splitlines())}
    used = 100 * (1 - values["MemAvailable"] / values["MemTotal"])
    if used > 80:
        raise RuntimeError(f"Stop: RAM {used:.1f}%")
    return used


def cpu(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().split()
    return sum(map(int, fields[13:15])) / os.sysconf("SC_CLK_TCK")


def stats(samples):
    ordered = sorted(samples)
    return [round(1000 * ordered[math.ceil(p * len(ordered)) - 1], 1) for p in (.5, .95, 1)]


async def run(client, pid, path, body, flow, batches, held, release, poll_seconds):
    expected = expected_questions(body)

    def check_result(user, result):
        assert result["history_id"] == history_id(user) and result["exam_id"] == body["exam_id"]
        assert result["correct_count"] == 21 and result["total_score"] == 9.75
        assert result["per_question"].keys() == expected.keys()
        for q, evaluation in result["per_question"].items():
            _, correct, score, _, parts = expected[q]
            assert (evaluation["correct"], evaluation["score"], evaluation["part_correct"]) == (correct, score, parts)

    async def submit(user, retry=False, wait=poll_seconds, pair=False):
        headers = {"x-student": user}
        payload = dict(body, attempt_id=attempt(user))
        start = time.perf_counter()
        response = await client.post("/api/exams/submit", headers=headers, json=payload)
        receipt = time.perf_counter() - start
        status = response.raise_for_status().json()
        if retry:
            return status
        if not pair:
            assert bool(status["result"]) == (flow != "signed")
        while not status["result"]:
            assert not status["error"] and status["exam_id"] == body["exam_id"]
            await asyncio.sleep(wait)
            response = await client.get("/api/exams/grading-status", headers=headers, params={"attempt_id": attempt(user)})
            status = response.raise_for_status().json()
        elapsed = time.perf_counter() - start if flow == "signed" else receipt
        check_result(user, status["result"])
        return receipt, elapsed

    await submit("warm")
    first = asyncio.create_task(submit("hold"))
    assert await asyncio.to_thread(held.wait, 5)
    pending = await submit("hold", retry=True)
    assert pending["exam_id"] == body["exam_id"] and not pending["result"] and not pending["error"]
    release.set()
    await first
    await asyncio.gather(submit("pair", pair=True), submit("pair", pair=True))

    users = ["warm", "hold", "pair"]
    samples, rounds = [], []
    for batch in batches:
        load = os.getloadavg()
        print("load", load, flush=True)
        if load[0] >= os.cpu_count():
            raise RuntimeError("Busy machine")
        before, start = cpu(pid), time.perf_counter()
        results = await asyncio.gather(*(submit(u) for u in batch))
        duration = time.perf_counter() - start
        rounds.append({
            "load": [round(a, 2) for a in load], "wall_s": round(duration, 3),
            "cpu_pct": round(100 * (cpu(pid) - before) / duration, 1),
            "result_ms": stats([t for _, t in results]),
            "samples_ms": [[round(r * 1000, 1), round(t * 1000, 1)] for r, t in results],
        })
        samples.extend(results)
        users.extend(batch)
        snapshot(path, users, body, expected, flow)

    for user in ("pair", "hold"):
        result = (await submit(user, retry=True))["result"]
        check_result(user, result)
    parallel, counts = snapshot(path, users, body, expected, flow, reset=True)
    for user in users:
        await submit(user, wait=.01)  # The serial control is untimed.
    serial, _ = snapshot(path, users, body, expected, flow)
    assert parallel == serial, "Progress differs from serial replay"
    return dict(flow=flow, n=len(batches[0]), rounds=rounds, receipt_ms=stats([r for r, _ in samples]),
                result_ms=stats([t for _, t in samples]), saved=len(samples), answers=22 * len(samples),
                poll_seconds=poll_seconds if flow == "signed" else None,
                progress_per_user=counts, errors=0, retries="ok")


async def benchmark(flow, n, poll_seconds):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    batches = [[f"r{i}-{j}" for j in range(n)] for i in range(REPEATS)]
    users = ["warm", "hold", "pair"] + [user for batch in batches for user in batch]
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp, socket.socket() as sock:
        path = Path(tmp)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, PORT))
        sock.listen()
        ctx = mp.get_context("spawn")
        reader, writer = ctx.Pipe(False)
        held, release = ctx.Event(), ctx.Event()
        server = ctx.Process(target=serve, args=(sock, path, users, flow, writer, held, release))
        server.start()
        writer.close()
        try:
            assert reader.poll(20), "Server startup timeout"
            body = reader.recv()
            async with httpx.AsyncClient(base_url=f"http://{HOST}:{PORT}", trust_env=False, timeout=15) as client:
                work = asyncio.create_task(run(client, server.pid, path, body, flow, batches, held, release, poll_seconds))
                ram, rss = 0, 0
                while not work.done():
                    ram = max(ram, memory())
                    pages = int(Path(f"/proc/{server.pid}/statm").read_text().split()[1])
                    rss = max(rss, pages * os.sysconf("SC_PAGE_SIZE"))
                    await asyncio.wait([work], timeout=.025)
                report = await work
                report.update(started=started, ram_pct=round(ram, 1), rss_mib=round(rss / 2**20, 1))
                print(json.dumps(report))
        finally:
            release.set()
            server.terminate()
            server.join(5)
            if server.is_alive():
                server.kill()
                server.join()


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("flow", choices=list(PROGRESS), type=lambda name: "guest-key" if name == "guest" else name,
                        help="guest-key tests the guest flag on a keyed exam")
    parser.add_argument("n", type=int, choices=[10, 40, 80])
    parser.add_argument("--poll-seconds", type=float, default=2.0,
                        help="Delay before each timed grading-status request (default: 2, like the UI)")
    args = parser.parse_args(argv)
    if not math.isfinite(args.poll_seconds) or args.poll_seconds <= 0:
        parser.error("--poll-seconds must be finite and positive")
    if not __debug__:
        parser.error("Run without -O to keep data checks enabled")
    return args


if __name__ == "__main__":
    args = arguments()
    print("start", os.getloadavg(), memory(), flush=True)
    timeout = 55 + (REPEATS + 3) * args.poll_seconds
    asyncio.run(asyncio.wait_for(benchmark(args.flow, args.n, args.poll_seconds), timeout=timeout))
