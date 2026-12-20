"""Independent B3 check using absolute clock coordinates and all-pairs shortest paths.

Use after primary replay. It validates the signal scores, projections, wall
holdouts and decision without importing the observer or its solver. The
primary loader is responsible for native epoch and worker qualification.
"""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import hashlib
import json
import logging
import math
from pathlib import Path
import sys

SCALE = 10**6
NS = 10**9


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise AssertionError(reason)


def _rate(r: dict) -> F:
    return F(r["nominal"], r["adjusted"])


def _read(r: dict) -> list[int]:
    return min(r["reads"], key=lambda v: v[1] - v[0])


def graph(rows: list[dict], eps: int, masked: bool) -> tuple[str, dict, list[bool]]:
    """Each graph edge from a to b caps intercept_b - intercept_a."""
    changes = [k for k in range(1, len(rows)) if _rate(rows[k - 1]) != _rate(rows[k])]
    nodes = 2 + len(changes)
    dist: list[list[F | None]] = [[None] * nodes for _ in range(nodes)]
    for i in range(nodes):
        dist[i][i] = F(0)

    def limit(i: int, j: int, bound: F) -> None:
        old = dist[i][j]
        if old is None or old > bound:
            dist[i][j] = bound

    node = 1
    held = []
    for i, r in enumerate(rows):
        f = _rate(r)
        if i in changes:
            # Work at the absolute QPC origin, independently of the fitter.
            c = _rate(rows[i - 1]) - f
            a = c * rows[i - 1]["available"]
            b = c * r["reads"][0][0]
            limit(node, node + 1, max(a, b))
            limit(node + 1, node, -min(a, b))
            node += 1
        if masked and i % 4 == 2:
            held.append((node, i))
            continue
        for low, high, wall in r["reads"]:
            limit(0, node, wall + eps - f * low)
            limit(node, 0, f * high - wall + eps)
    for j in range(1, nodes):
        lo, hi = dist[j][0], dist[0][j]
        if lo is not None and hi is not None and lo + hi < 0:
            return "inconsistent_reads", {}, []
    for k in range(nodes):
        for i in range(nodes):
            a = dist[i][k]
            if a is None:
                continue
            for j in range(nodes):
                b = dist[k][j]
                if b is not None:
                    limit(i, j, a + b)
        if any((dist[i][i] or F(0)) < 0 for i in range(nodes)):
            return "inconsistent_switches", {}, []

    def path(i: int, j: int) -> F:
        bound = dist[i][j]
        if bound is None:
            raise ValueError("unanchored intercept")
        return bound

    times = {}
    for j, i in enumerate(changes, 1):
        factor = _rate(rows[i - 1]) - _rate(rows[i])
        times[i] = tuple(sorted((-path(j + 1, j) / factor, path(j, j + 1) / factor)))
    hits = []
    for j, i in held:
        f = _rate(rows[i])
        a, b = -path(j, 0), path(0, j)
        for x, y, w in rows[i]["reads"]:
            a, b = max(a, w - eps - f * y), min(b, w + eps - f * x)
        hits.append(a <= b)
    return "feasible", times, hits


def witness(left: dict, right: dict, stream: list[dict]) -> dict:
    if any(
        q["error"]
        or q["disabled"]
        or not (q["nominal"] and q["adjusted"])
        or q["available"] - q["begin"] > 5_000_000
        for q in stream
    ):
        return {"status": "invalid_query"}
    if max(y["available"] - x["available"] for x, y in zip(stream, stream[1:])) > 20_000_000:
        return {"status": "query_gap"}
    rates = [_rate(q) for q in stream]
    if (rates[0], rates[-1]) != (_rate(left), _rate(right)):
        return {"status": "guard_disagreement"}
    if rates[0] == rates[-1]:
        return {"status": "stable" if len(set(rates)) == 1 else "hidden_excursion"}
    first = rates.index(rates[-1])
    if not all(v == rates[0] for v in rates[:first]) or not all(v == rates[-1] for v in rates[first:]):
        return {"status": "multiple_changes"}
    at = right["available"]
    return dict(
        status="comparable", lag_ns=[at - stream[first]["available"], at - stream[first - 1]["begin"]]
    )


def _test_span(rows: list[dict], span: dict, extra: list[dict], guards: dict[int, int]) -> int:
    checked = 0
    observed = {}
    for index in range(1, len(rows)):
        a, b = rows[index - 1 : index + 1]
        observed[index] = witness(a, b, extra[guards[a["slot"]] : guards[b["slot"]] + 1])
    require(span["witness"] == dict(Counter(x["status"] for x in observed.values())), "query classification")
    require(len(span["fits"]) == 2, "missing tolerance")
    for eps, case in zip((0, 100), span["fits"], strict=True):
        status, edges, _ = graph(rows, eps, False)
        masked, _, checks = graph(rows, eps, True)
        require(case["epsilon_ns"] == eps and case["status"] == status, "constraint feasibility differs")
        require(case["masked_status"] == masked and case["held_out"] == checks, "held-out walls differ")
        require(len(edges) == len(case["changes"]), "edge count")
        for i, edge in zip(edges, case["changes"], strict=True):
            require(observed[i] == edge["witness"], "fast window differs")
            lo, hi = edges[i]
            low = rows[i]["available"] - hi
            high = rows[i]["available"] - lo
            require(
                edge["group"] == i and edge["lag_ns"] == [math.floor(low), math.ceil(high)],
                "switch projection",
            )
            gap = rows[i]["reads"][0][0] - rows[i - 1]["available"]
            require(edge["width_ns"] == math.ceil(hi - lo) and edge["narrowed"] == (hi - lo < gap), "width")
            expected = None
            if edge["witness"]["status"] == "comparable":
                start, end = edge["witness"]["lag_ns"]
                expected = low <= end and start <= high
            require(edge["overlap"] == expected, "witness test")
            checked += 1
    return checked


def _score(rows: list[dict], events: list[dict], block: dict) -> None:
    """Superpose slope changes over the remaining horizon instead of stepping a state."""
    best = [_read(r) for r in rows]
    mid = [F(a + b, 2) for a, b, _ in best]
    wall = best[-1][2] - best[0][2]
    f0 = _rate(rows[0])
    expected = (wall - (mid[-1] - mid[0])) * SCALE
    for i, row in enumerate(rows[:-1]):
        expected -= round((_rate(row) - 1) * (mid[i + 1] - mid[i]) * SCALE)
    require(expected == block["reference_fs"], "v1 midpoint score")
    for lane, stream in (("sparse", rows[1:]), ("fast", events)):
        prediction = f0 * (mid[-1] - mid[0])
        prev = f0
        for r in stream:
            t = r["available"]
            if rows[0]["available"] < t <= mid[-1]:
                f = _rate(r)
                prediction += (f - prev) * (mid[-1] - t)
                prev = f
        error = (wall - prediction) * SCALE
        width = (f0 * (best[0][1] - best[0][0]) + prev * (best[-1][1] - best[-1][0])) * (SCALE // 2)
        require(
            block[lane]
            == dict(
                residual_fs=round(error), low_fs=math.floor(error - width), high_fs=math.ceil(error + width)
            ),
            "as-of estimate differs",
        )


def _p95(values: list[int]) -> int | None:
    return sorted(values)[-1 - len(values) // 20] if values else None


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def check(root: Path, report: dict) -> dict:
    require(
        report["schema"] == "wht/transition-comparison-v1"
        and report["campaign_pass"] is False
        and report["utc_accuracy_ns"] is None
        and report["default_changed"] is False,
        "wrong report",
    )
    complete = (root / "complete.json").read_bytes()
    require(digest(complete) == report["trial_sha256"], "wrong recording")
    seals = json.loads(complete)["receipts"]
    require(len(seals) == len(report["runs"]) == 8, "unexpected trial size")
    total = spans = projected = 0
    enough = True
    decisions = []
    samples: dict[str, list[tuple[list[int], list[int]]]] = {"idle": [], "loaded": []}
    for n, run in enumerate(report["runs"], 1):
        path = root / f"run-{n:02}"
        receipt = (path / "receipt.json").read_bytes()
        raw = (path / "local" / "observations.jsonl").read_bytes()
        queries = (path / "queries.jsonl").read_bytes()
        done = (path / "local" / "complete.json").read_bytes()
        require(
            digest(receipt) == seals[n - 1]
            and digest(done) == json.loads(receipt)["native_sha256"]
            and digest(raw) == json.loads(done)["observations_sha256"]
            and digest(queries) == json.loads(receipt)["query_sha256"],
            "trial inputs differ",
        )
        obs = [json.loads(line)["observation"] for line in raw.splitlines()]
        by_slot = {r["slot"]: r for r in obs}
        require(len(run["blocks"]) == 60 and len(run["spans"]) == 6 and n == run["index"], "grid mismatch")
        require(run["label"] == ("idle" if n % 2 else "loaded"), "workload mismatch")
        extra = [json.loads(line) for line in queries.splitlines()]
        guards = {q["guard"]: i for i, q in enumerate(extra) if q["guard"] is not None}
        events = sorted([*obs, *extra], key=lambda x: x["available"])
        cursor = 0
        sparse: list[int] = []
        fast: list[int] = []
        for j, block in enumerate(run["blocks"]):
            require(j == block["second"], "wrong second")
            if block["reason"]:
                require("fast" not in block and "sparse" not in block, "scored declined interval")
                continue
            rows = [by_slot[k] for k in range(4 * j, 4 * j + 5)]
            start = cursor
            while cursor < len(events) and events[cursor]["available"] <= rows[-1]["available"]:
                cursor += 1
            _score(rows, events[start:cursor], block)
            sparse.append(abs(block["sparse"]["residual_fs"]))
            fast.append(abs(block["fast"]["residual_fs"]))
        require(run["summary"]["eligible"] == len(fast), "coverage mismatch")
        for lane, values in (("sparse", sparse), ("fast", fast)):
            summary = run["summary"][lane]
            require(
                _p95(values) == summary["p95_fs"] and max(values, default=None) == summary["peak_fs"], "rank"
            )
        samples[run["label"]].append((sparse, fast))
        total += len(fast)
        enough = enough and len(fast) >= 57
        for j, span in enumerate(run["spans"]):
            require(j == span["span"], "span order")
            if not span["reason"]:
                projected += _test_span([by_slot[k] for k in range(40 * j, 40 * j + 41)], span, extra, guards)
                spans += 1
    for label, pairs in samples.items():
        a = [v for x, _ in pairs for v in x]
        b = [v for _, y in pairs for v in y]
        wins = sum(bool(x) and sorted(y)[-1 - len(y) // 20] < sorted(x)[-1 - len(x) // 20] for x, y in pairs)
        sufficient = all(len(x) >= 57 for x, _ in pairs)
        p, q = _p95(a), _p95(b)
        met = sufficient and wins >= 3 and p is not None and q is not None and q < p and max(b) <= max(a)
        d = report["workloads"][label]
        require(d["lower_p95_runs"] == wins and d["sufficient"] == sufficient and d["met"] == met, "decision")
        require(d["pooled"]["sparse"]["p95_fs"] == p and d["pooled"]["fast"]["p95_fs"] == q, "pooled p95")
        decisions.append(met)
    require(report["sufficient"] == enough and report["met"] == all(decisions), "overall decision")
    return dict(
        verified_seconds=total,
        verified_spans=spans,
        graph_solves=4 * spans,
        checked_switch_ranges=projected,
        sufficient=enough,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        stats = check(args.trial, json.loads(args.report.read_bytes()))
        sys.stdout.write(json.dumps(stats, sort_keys=True) + "\n")
        return 0 if stats["sufficient"] else 3
    except AssertionError as exc:
        logging.error("B3 independent mismatch (%s)", exc)
        return 1
    except (ValueError, KeyError, ArithmeticError, OSError, TypeError, IndexError, AttributeError) as exc:
        logging.error("Cannot read trial or report (%s)", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
