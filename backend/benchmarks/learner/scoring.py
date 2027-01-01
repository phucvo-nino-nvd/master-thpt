"""Paired scoring, independent of provider and classifier."""

from collections import Counter, defaultdict
from random import Random


LABELS = {
    "concept": "wrong_concept",
    "calculation": "calculation_error",
    "reading": "misread_question",
    "unknown": "ask",
}
ARMS = ("steps", "steps_verify", "voice", "voice_verify")
PAIRS = {
    "voice_without_verifier": ("steps", "voice"),
    "voice_with_verifier": ("steps_verify", "voice_verify"),
    "verifier_without_voice": ("steps", "steps_verify"),
    "verifier_with_voice": ("voice", "voice_verify"),
}


def _macro_f1(expected, predicted):
    counts = Counter(zip(expected, predicted))
    totals = Counter(expected) + Counter(predicted)
    return round(sum(2 * counts[c, c] / max(totals[c], 1) for c in LABELS.values()) / len(LABELS), 4)


def _paired(rows, before, after):
    # Resample whole questions. All narratives of the same question stay together.
    deltas = defaultdict(list)
    helped, harmed = [], []
    for row, old, new in zip(rows, before, after, strict=True):
        delta = int(new) - int(old)
        deltas[row["qid"]].append(delta)
        if delta:
            (helped if delta > 0 else harmed).append(row["id"])

    clusters = [(sum(values), len(values)) for values in deltas.values()]
    rng = Random(59)
    draws = []
    for _ in range(5000):
        sample = rng.choices(clusters, k=len(clusters))
        draws.append(100 * sum(d for d, _ in sample) / sum(n for _, n in sample))
    draws.sort()
    return {
        "helped": helped,
        "harmed": harmed,
        "unchanged_correctness": len(rows) - len(helped) - len(harmed),
        "delta_pp": round(100 * (len(helped) - len(harmed)) / len(rows), 2),
        "bootstrap_95_pp": [round(draws[i], 2) for i in (125, 4874)],
    }


def score(rows, predictions, threshold):
    """Score aligned outputs. 'ask' means explicitly unidentifiable, not generic 'other'."""
    ids = [row["id"] for row in rows]
    if not ids or len(set(ids)) != len(ids) or set(ids) != set(predictions):
        raise ValueError("Need exactly one result per unique evaluation case")
    if any(set(outputs) != set(ARMS) for outputs in predictions.values()):
        raise ValueError("Need all four conditions for each case")
    expected = [LABELS[row["cause"]] for row in rows]
    metrics, correct = {}, {}
    for arm in ARMS:
        records = [predictions[key][arm] for key in ids]
        labels = [record["label"] for record in records]
        scores = [record["confidence"] for record in records]
        if any(not 0 <= value <= 1 for value in scores):
            raise ValueError("Confidence out of range")
        correct[arm] = [actual == gold for actual, gold in zip(labels, expected)]
        # A proxy for the error-type gate only. No concept IDs in this corpus.
        accepted = [label not in {"other", "ask"} and p >= threshold for label, p in zip(labels, scores)]
        metrics[arm] = {
            "correct": sum(correct[arm]),
            "known_correct": sum(right and y != "ask" for right, y in zip(correct[arm], expected)),
            "macro_f1": _macro_f1(expected, labels),
            "unknown_identified": sum(y == p == "ask" for y, p in zip(expected, labels)),
            "accepted": sum(accepted),
            "accepted_wrong": sum(ok and not right for ok, right in zip(accepted, correct[arm])),
            "accepted_on_unknown": sum(ok and y == "ask" for ok, y in zip(accepted, expected)),
            "deferred_on_known": sum(not ok and y != "ask" for ok, y in zip(accepted, expected)),
            "confident_count_080": sum(p >= 0.8 for p in scores),
            "confident_errors_080": [
                key for key, record, right in zip(ids, records, correct[arm])
                if not right and record["confidence"] >= 0.8
            ],
        }
    return {
        "cases": len(rows),
        "questions": len({row["qid"] for row in rows}),
        "reference_counts": dict(Counter(expected)),
        "threshold": threshold,
        "metrics": metrics,
        "pairs": {name: _paired(rows, correct[a], correct[b]) for name, (a, b) in PAIRS.items()},
    }
