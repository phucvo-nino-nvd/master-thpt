"""Check the B8 audit offline. Inputs for the calculations come from the stems."""

import csv
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from itertools import combinations, permutations, product
from math import comb, factorial, prod
from pathlib import Path

import sympy as sp

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "artifacts"
PUBLIC = ROOT / "frontend/public"
sys.path.insert(0, str(ROOT / "backend"))
from knowledge.bank.dedup import make_fingerprint
from knowledge.bank.main import Item
from roles.teacher.rubric import answer_of

TAGS = {
    "KHOANG_CACH_TU_DIEM_DEN_MAT_PHANG", "DAO_HAM", "NGUYEN_HAM",
    "XAC_SUAT_DIEU_KIEN", "PHUONG_PHAP_TIM_GIA_TRI_LON_NHAT_NHO_NHAT",
    "BANG_BIEN_THIEN", "DIEM_CUC_TRI", "MAU_SO_LIEU_GHEP_NHOM", "PHUONG_TRINH_LOGARIT",
}
PAPERS = (
    "de-chinh-thuc-ky-thi-tot-nghiep-thpt-nam-2026-mon-toan.pdf",
    "de-thi-thu-tot-nghiep-thpt-nam-2025-mon-toan-so-gddt-an-giang.pdf",
)
DEMO = "tu-soan://de-demo-chua-loi-01"
PRACTICE = "generated://cau-tu-soan-chua-loi"
ENTRANCE = "generated://moc-dau-vao-toan-12"
HOLD = ("f232ef11", "3f451620", "00493b9d", "e5538fb4")
# Keep the original 126-item audit reproducible after replacing the public guest papers.
FORMER_GUEST_ONLY = ("3ce8b501", "79878691", "7bd014e1", "544adc91", "3a81c48c", "cb59c0ba", "01746110")
Q = sp.Rational
x = sp.Symbol("x", real=True)


def fmt(value):
    if isinstance(value, list):
        return "".join("Đ" if v else "S" for v in value)
    return str(value)


def decimal(value, digits=2):
    return f"{float(value):.{digits}f}".replace(".", ",")


def choice(value, *options):
    return "ABCD"[options.index(value)]


def extrema(expr, lo, hi):
    points = [lo, hi] + [t for t in sp.solve(expr.diff(x), x) if lo < t < hi]
    values = [expr.subs(x, t) for t in points]
    return min(values), max(values)


def moments(first, width, counts):
    midpoints = [first + k * width for k in range(len(counts))]
    mean = sum(m * n for m, n in zip(midpoints, counts)) / sum(counts)
    variance = sum((m - mean)**2 * n for m, n in zip(midpoints, counts)) / sum(counts)
    return mean, variance


def distance(point, a, b, c):
    point, a, b, c = map(sp.Matrix, (point, a, b, c))
    normal = (b - a).cross(c - a)
    return sp.simplify(abs(normal.dot(point - a)) / normal.norm())


def geometry():
    a, b, c, d = map(sp.Matrix, ((1, -2, 0), (2, 0, 0), (0, 0, 2), (1, -1, 1)))
    normal = (b - a).cross(c - a) / 2
    gap = distance(d, a, b, c)
    sine = abs(normal[0]) / normal.norm()
    assert (gap, sine) == (Q(1, 3), Q(2, 3))
    main = [tuple(b-a) == (1, 2, 0) and tuple(c-a) == (-1, 2, 2),
            tuple(normal) == (2, -1, 2) and normal.dot(a) == 4, gap == 3, sine == Q(1, 3)]

    # Subtract MA² from each other squared distance to obtain three linear equations.
    a, *others = map(sp.Matrix, ((0, 4, 0), (-1, 0, -3), (3, 3, 0), (2, 1, 0)))
    matrix = sp.Matrix([list(2 * (p-a)) for p in others])
    centre = matrix.inv() * sp.Matrix([p.dot(p) - a.dot(a) for p in others])
    assert len({(p-centre).norm() for p in [a, *others]}) == 1

    origin = (0, 0, 0)
    box = distance(origin, (0, 0, 6), (3, 0, 0), (0, 4, 0))
    top = sp.Matrix([0, 0, 1])
    b = sp.Matrix([1, 0, 0])
    c = sp.Matrix([Q(1, 2), sp.sqrt(3)/2, 0])
    prism = distance(origin, top, b, c)
    # The pond boundary meets AB at the roots of x(100-x)=1200.
    ends = sp.solve(x*(100-x)-1200, x)
    route = extrema(2*x - 60 + 1200/x, *ends)[0]
    # The two perpendicular feet must lie on the segments AD and DC.
    x0 = sp.sqrt(600)
    y0 = 100 - x0 - 1200/x0
    assert 0 < x0 < 60 and 0 < y0 < 40 and sp.simplify(x0 + 40 - y0 - route) == 0
    # Project the sphere centre and the external point onto y+z+4=0.
    j, h = sp.Matrix([-5, -1, -3]), sp.Matrix([1, -10, 6])
    nearest = j + sp.sqrt(22)*(h-j)/(h-j).norm()
    points = [(1, 0), (0, 2), (-1, 1), (1, 2)]
    feasible, = [(u, v) for u, v in points if u+v < 3 and u-v > -1]
    u, v, w = sp.symbols("u v w", positive=True)
    gap_box = distance(origin, (u, 0, 0), (0, v, 0), (0, 0, w))
    return {
        "8d7aca18": choice(gap_box, u*v*w/sp.sqrt(u**2*v**2 + v**2*w**2 + w**2*u**2),
                           u*v/sp.sqrt(u**2+v**2), v*w/sp.sqrt(v**2+w**2), u*w/sp.sqrt(u**2+w**2)),
        "bcd51745": main,
        "f71c7075": centre.dot(sp.Matrix([5, 50, 500])),
        "cdc67848": decimal(distance((6, 6, 6), (0, 0, 6), (3, 0, 0), (0, 6, 0))),
        "c5b870d8": [box == 72/sp.sqrt(1044), 6**2 == 3**2+4**2, 3*4*6 == 72,
                     sp.Matrix([3, 4, -6]).dot(sp.Matrix([0, 4, 0])) == 0],
        "8e7ad1c6": [b.cross(c).dot(top)/2 == sp.sqrt(3)/4, top.norm()/b.norm() == sp.tan(sp.pi/4),
                     prism == sp.sqrt(3)/2, (c-top).dot(b+top) == 0],
        "9a7b5f54": choice(distance((0, 0, 3), (0, 0, 6), 4*b, 4*c),
                           Q(3, 2), 6/sp.sqrt(13), 3, 3/sp.sqrt(13)),
        "b671e7b8": choice(distance(origin, (0, 0, sp.sqrt(2)), (1, 0, 0), (1, 1, 0)),
                           sp.sqrt(2)/6, sp.sqrt(6)/6, sp.sqrt(2)/3, sp.sqrt(6)/3),
        "ae45b199": choice(nearest.norm(), 2*sp.sqrt(6), sp.sqrt(6), 10, 5),
        "b0916c34": choice(feasible, *points),
        "50119194": decimal(sp.sqrt(Q(2, 3))),
        "b759ca80": decimal(route, 0),
    }


def counting():
    # Each triple is acute iff the largest squared side is less than the other two combined.
    acute = 0
    for vertices in combinations(product(range(2), repeat=3), 3):
        sides = [sum((x-y)**2 for x, y in zip(a, b)) for a, b in combinations(vertices, 2)]
        acute += 2*max(sides) < sum(sides)
    red = sum(len({v % 3 for v in chosen}) == 3 for chosen in combinations(range(12), 4))
    edges = {(0, 1): 10, (0, 2): 11, (0, 3): 9, (1, 2): 12, (1, 3): 11, (2, 3): 14}
    tours = [(0, *order, 0) for order in permutations((1, 2, 3))]
    costs = [sum(edges[tuple(sorted(pair))] for pair in zip(t, t[1:])) for t in tours]
    # For integer a, a<b<a+6. Both bounds divided by 6^a decrease, so stop at 10.
    def log_argument(n):
        return 1 + 2**n + 3**n

    assert log_argument(15) > 6**9 and log_argument(16) < 6**10
    count = sum(log_argument(a) < 6**a < log_argument(a+6) for a in range(1, 11))
    buy = Q(105, 200)*Q(7, 10) + Q(95, 200)*Q(3, 10)
    negative = Q(1, 10)*Q(2, 10) + Q(9, 10)*Q(91, 100)
    return {
        "3334cfd1": choice(Q(acute, 56), Q(1, 7), Q(3, 56), Q(3, 8), Q(1, 8)),
        "2789f17b": 3190 * Q(red, comb(12, 4)),
        # Each residue class occupies a forced diagonal, starting with the five multiples of 5.
        "0c76ef52": Q(prod(factorial(n) for n in range(1, 6)), 30),
        "3a81c48c": min(costs),
        "00493b9d": choice(count, sp.oo, 9, 8, 10),
        "069c89f0": [Q(9000, 10000) == Q(9, 10), Q(8900, 9000) > Q(98, 100),
                     Q(9200, 10000) == Q(9, 10), Q(8900, 9200) < Q(95, 100)],
        "8aed2a80": [Q(105, 200) == Q(21, 40), Q(7, 10) == Q(3, 10),
                     buy == Q(51, 100), decimal(70*Q(105, 200)/buy, 0) == "70"],
        "5e924a75": [Q(90, 100) == Q(9, 10), 1-Q(8, 10) == Q(2, 10),
                     negative == Q(89, 100), Q(2, 100)/negative < Q(2, 100)],
        "bbc364dc": decimal(Q(2*comb(20, 2) + comb(21, 2), 3*comb(41, 2))),
        "6942c8c5": decimal(Q(6, 6*8 + 4*7)),
        "a30a5659": decimal(Q(100*5, 100*5 + 150*4)),
        "a0288f26": [Q(3, 9) == Q(1, 3), Q(6, 9) == Q(1, 3),
                     Q(5*6+5*3+6*3, 91) == Q(9, 13), 2*comb(6, 2)+comb(5, 2) == 30],
    }


def calculus():
    f = x**3/3 - 5*x**2 + 9*x + 8
    derivative = f.diff(x)
    energy = sp.integrate(-3*x**2/10 + 18*x/5, x)
    first = energy.subs(x, 4)-energy.subs(x, 1)
    second = energy.subs(x, 7)-energy.subs(x, 1)
    visits = sp.integrate(4*x**3 - 72*x**2 + 288*x, x)
    visits += 400 - visits.subs(x, 2)
    speed = 2*x
    before = sp.integrate(speed, (x, 0, 12))
    braking = speed.subs(x, 12) - 8*x
    stop, = sp.solve(braking, x)
    quartic = x**4-2*x**2
    cubic = x**3-3*x**2+1
    return {
        "af9e8010": [derivative == x**2-10*x+9, sp.solve(derivative, x) == [1, 9],
                     derivative.subs(x, 5) < 0, f.subs(x, 9) == Q(37, 3)],
        "53cd221d": [energy == -x**3/10+9*x**2/5, energy.diff(x) == -3*x**2/10+18*x/5,
                     first < Q(206, 10), second == 2*first],
        "cfe00025": [visits == x**4-24*x**3+144*x**2, visits.diff(x).subs(x, 6) >= visits.diff(x).subs(x, 1),
                     extrema(visits, 0, 12)[1] == 1096, visits.subs(x, 4) == 1024],
        "be833760": [before == 144, speed.subs(x, 12) == 24, stop == 3,
                     before+sp.integrate(braking, (x, 0, stop)) == 180],
        "734d7b1d": [len(sp.solve(quartic.diff(x), x)) == 2, quartic.diff(x, 2).subs(x, 0) < 0,
                     quartic.diff(x, 2).subs(x, 1) > 0, quartic.diff(x, 2).subs(x, -1) > 0],
        "b54f976e": [cubic.diff(x, 2).subs(x, 0) < 0, cubic.diff(x, 2).subs(x, 2) > 0,
                     cubic.diff(x, 2).subs(x, 2) < 0, not sp.solve(cubic.diff(x), x)],
        "00f89dcb": choice((4*x**3).diff(x), 3*x**2, 12*x**2, x**4, 4*x**4),
        "795d28e9": choice((sp.exp(2*x)+sp.sin(x)).diff(x),
                           2*x*sp.exp(2*x-1)+sp.cos(x), 2*sp.exp(2*x)+sp.cos(x),
                           sp.exp(x)/2-sp.cos(x), sp.exp(2*x)/2-sp.cos(x)),
    }


def calculations():
    minimum, _ = extrema(x**3 - 24*x, 2, 19)
    mean, var = moments(sp.Integer(75), 50, [5, 10, 9, 4, 2])
    prices = sp.Matrix([[19, 14, 10], [20, 12, 8], [25, 12, 7]]).inv() * sp.Matrix([600, 540, 570])
    radius_sq = Q(24, 25) - 4*x**2/9
    left, right = sp.solve(radius_sq, x)
    f = x**3 - 6*x**2 + 9*x - 2
    critical = sp.solve(f * f.diff(x), x)
    # The origin and a pair of points for each critical value above m-5.
    total = sum(m for m in range(1, int(max(critical)+5)+1) if sum(1 for t in critical if t > m-5) >= 3)
    return {
        **geometry(), **counting(), **calculus(),
        # With t = log base 3 of x, t² + 3t + m has two distinct negative roots iff 0 < m < 9/4.
        "3258703d": choice(sp.ceiling(Q(9, 4))-1, 0, 2, 1, 3),
        "ca0cf5e2": choice(minimum, -32*sp.sqrt(2), -40, -45, 32*sp.sqrt(2)),
        "b1ea8601": choice(total, 8, 6, 21, 23),
        "e916bcec": decimal(sp.pi*sp.integrate(radius_sq, (x, left, right))),
        "15fc177c": prices.dot(sp.Matrix([50, 25, 20])),
        "fec6c129": extrema(30*x - x**3/1000 - 10, 1, 200)[1],
        "545463ca": max(range(1, 501), key=lambda n: n*(n-1000)**2),
        "4950f276": (x**3 - 3*x**2 + 2*x).diff(x).subs(x, 2),
        "7e6b56c3": choice((2*x**3 - 3*x**2 + 4*x+1).diff(x).subs(x, 1), 4, 5, 6, 7),
        "63b31fff": choice(extrema(x**3-3*x**2-9*x+10, -2, 2)[1], 15, -12, 10, -2),
        "e0f0c41e": choice(moments(Q(285, 100), Q(3, 10), [3, 6, 5, 4, 2])[1],
                           Q("0.36"), Q("11.62"), Q("3.39"), Q("0.1314")),
        "cb59c0ba": [300-50 == 250, mean == 145, decimal(150+50*Q(15, 18)-Q(225, 2)) == "79,17",
                     decimal(sp.sqrt(var)) == "55,68"],
        "1b7d8146": decimal(12 + Q(2, 7) - 9, 1),
        "757ea670": decimal(moments(Q(3, 2), 1, [8, 10, 12, 9, 3])[1]),
        "15a60170": -max(sp.solve((-x**3+12*x**2).diff(x), x))**2,
        "edae74c5": choice(extrema(x-3+9/(x+2), -1, 3)[0], 0, 5, 1, Q(9, 5)),
        "ce68cb6e": decimal(sp.integrate((x+1)*(4-x)/4, (x, -1, 4))),
        "79acb0ae": 200*(1+Q(11, 100)*Q(6, 12)),
        "5cb66829": decimal(sp.pi*sp.integrate((40-x**2/250)**2, (x, -50, 50))/1000, 0),
        "e8f2f317": sp.sqrt(Q(90*300000, 60*125)),
    }


def scope(bank):
    graph = json.loads((DATA / "knowledge_graph/knowledge_graph.json").read_text(encoding="utf-8"))
    assert TAGS <= {node["id"] for node in graph["nodes"]}
    db = DATA / "learner/learner.db"
    groups = defaultdict(set)
    with closing(sqlite3.connect(f"{db.as_uri()}?mode=ro&immutable=1", uri=True)) as conn:
        for qid, tag in conn.execute("SELECT question_id, knowledge_id FROM question_knowledge"):
            if tag in TAGS and qid in bank:
                groups[qid].add(tag)
    guests = {}
    for name, size in (("12-checkpoint", 6), ("12-placement", 16)):
        paper = json.loads((PUBLIC / f"guest/{name}.json").read_text(encoding="utf-8"))
        assert len(paper["questions"]) == size
        for i, question in enumerate(paper["questions"], 1):
            label = f"{name} ô {i}"
            guests[label] = question
            groups[question["id"]].add(label)
    for filename in PAPERS:
        ids = [i for i, item in bank.items() if item["source_url"].endswith("/" + filename)]
        assert len(ids) == 22, filename
        for i in ids:
            groups.setdefault(i, set())
    for source, size in ((DEMO, 4), (PRACTICE, 11), (ENTRANCE, 10)):
        ids = [i for i, item in bank.items() if item["source_url"] == source]
        assert len(ids) == size, source
        for i in ids:
            groups.setdefault(i, set())
    for prefix in (*HOLD, "ca0cf5e2", *FORMER_GUEST_ONLY):
        qid, = [i for i in bank if i.startswith(prefix)]
        groups.setdefault(qid, set())
    return groups, guests


def check_guest(item, question, label):
    for field in ("type", "section", "parts", "options"):
        assert item[field] == question[field], (label, field)
    assert int(item["number"]) == question["number"], label
    content = item["content"]
    for original, copy in zip(item["images"], question["images"], strict=True):
        source = DATA / "data" / item["source_title"] / original["path"]
        assert source.read_bytes() == (PUBLIC / copy["url"].lstrip("/")).read_bytes(), label
        assert original["alt"] == copy["alt"], label
        content = content.replace(original["path"], copy["url"])
    assert content == question["content"], label
    assert answer_of(Item.model_validate(item)) == question["answer"], label


def tables(text):
    for body in re.findall(r"\\begin\{array\}\{[^}]+\}(.*?)\\end\{array\}", text or "", re.S):
        rows = [[cell.strip() for cell in line.split("&")] for line in body.split(r"\\")]
        assert len({len(row) for row in rows}) == 1, body
        yield rows


def table_answers(bank):
    result = {}
    for i, item in bank.items():
        prefix = i[:8]
        if prefix not in {"7610f1cf", "94ce32e9", "df393b45", "a0b16663", "d74b1c54"}:
            continue
        (points, derivative, values), = tables(item["content"])
        signs = derivative[2::2]
        if prefix == "a0b16663":
            quantities = list(map(int, points[1::2]))
            profits = list(map(int, values[1::2]))
            result[prefix] = choice(quantities[profits.index(max(profits))], 2, 3, 5, 8)
        elif prefix == "d74b1c54":
            left = signs.index("+") * 2 + 1
            interval = (int(points[left]), int(points[left+2]))
            result[prefix] = choice(interval, (0, 2), (-1, 1), (1, sp.oo), (-sp.oo, 0))
        elif prefix == "df393b45":
            assert r"\setminus\{0\}" in item["content"] and derivative[5] == r"\parallel"
            result[prefix] = derivative.count("0")
        else:
            result[prefix] = sum(a != b for a, b in zip(signs, signs[1:]))
    return result


def main():
    if not __debug__:
        raise SystemExit("Chạy Python không có tùy chọn -O để bật các phép kiểm tra.")
    with (HERE / "cau_demo.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert all(None not in row and None not in row.values() for row in rows), "Sai số cột CSV"
    by_id = {r["question_id"]: r for r in rows}
    assert len(rows) == len(by_id) == len({i[:8] for i in by_id}) == 136
    solved = {i[:8]: r["answer_solved"] for i, r in by_id.items()}
    with (DATA / "item_bank.jsonl").open(encoding="utf-8") as f:
        items = [json.loads(line) for line in f if line.strip()]
    bank = {item["id"]: item for item in items}
    assert len(items) == len(bank)
    groups, guests = scope(bank)
    assert by_id.keys() == groups.keys(), by_id.keys() ^ groups.keys()
    computed = {**calculations(), **table_answers(bank)}
    for prefix, result in computed.items():
        assert solved[prefix] == fmt(result), (prefix, result, solved[prefix])
    for label, q in guests.items():
        assert by_id[q["id"]]["verdict"] == "dung_duoc", label
        assert bank[q["id"]]["source_url"] != PRACTICE, label
        check_guest(bank[q["id"]], q, label)

    missing = []
    table_count = 0
    for i, row in by_id.items():
        item = bank[i]
        assert set(row["set"].split(" | ")[1:]) == groups[i], i
        assert row["type"] == item["type"] and item["source_url"] in row["rights"], i
        assert row["number"] == ".".join(filter(None, [item["section"], item["number"]])), i
        assert bool(item["solution"]) == (row["solution_ok"] != "không có"), i
        table_count += sum(1 for field in ("content", "solution") for _ in tables(item[field]))
        question = Item.model_validate(item)
        assert question.fingerprint == make_fingerprint(question), i
        key = fmt(answer_of(question))
        assert key == row["key_in_app"], (i, key, row["key_in_app"])
        if key:
            assert key == row["answer_solved"], (i, key, row["answer_solved"])
        else:
            missing.append(i)
            assert row["verdict"] == "loai", i
        assert row["verdict"] in {"dung_duoc", "tam_loai", "loai"} and row["reason"], i
        if i.startswith(HOLD):
            assert row["verdict"] == "tam_loai", i
        if i.startswith(("f71c7075", "b759ca80")):
            assert not key and row["verdict"] == "loai", i
        own = item["source_url"].startswith("generated://") or item["source_url"] == DEMO
        assert (row["verdict"] == "dung_duoc") == own, i
        if own:
            assert row["solution_ok"] == "có" and row["display_ok"].startswith("có"), i

    print(f"{len(rows)} câu, {len(guests)} lượt khách khớp kho, {len(computed)} câu tính lại bằng mã.")
    print(f"{len(rows)-len(missing)} khóa khớp lời giải độc lập, {len(missing)} khóa trống.")
    print(f"{table_count} bảng LaTeX có số cột khớp giữa các hàng.")
    print(dict(Counter(r["verdict"] for r in rows)))


if __name__ == "__main__":
    main()
