"""Independent fixed-event arithmetic, selection, power and block-decision check."""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import logging
from pathlib import Path
import sys

from clock_observer.capture import encode
from clock_observer.consumer_report import ERRORS
from clock_observer.lookup_report import Series, load, report
from clock_observer.placement_evidence import _bytes
from verification.verify_consumer import metric, oracle
from verification.verify_provider import witnessed


def confirm(ok: bool) -> None:
    if not ok:
        raise ValueError("B11 discrepancy")


def audit(data: Series, result: dict) -> dict:
    groups: dict[tuple[str, str], list[tuple[int, int, int, int]]] = {}
    extras: dict[tuple[str, str], list[tuple]] = {}
    counts: dict[tuple[str, str], Counter] = {}
    outputs = updates = events = 0
    block = 0
    for r in data.runs:
        for item in r.updates.values():
            confirm(item["choice"] == oracle(item["raw"], None))
            updates += 1
        for slot, receipt in r.calls.items():
            w = receipt["witness"]
            confirm(w["result"] == oracle(w["raw"], w["begin"]))
            for read in receipt["pair"]:
                if read["state"] != "ok":
                    confirm(read["wall_fs"] is None)
                    continue
                sample = r.updates[slot]
                _, _, a, b, y = oracle(sample["raw"], None)
                event = receipt["event"]
                wall = F(y) + F(sample["nominal"], sample["adjusted"]) * (
                    event - F(a + b, 2)
                )
                if read["path"] == "native":
                    confirm(
                        max(sample["nominal"], sample["adjusted"]) <= 10**9
                        and 0 <= round((wall - y) * 1_000_000) < 2**64
                    )
                confirm(
                    read["wall_fs"] == round(wall * 1_000_000)
                    and sample["published"] <= event
                    and read["ready"] < a + 1_000_000_000
                    and read["generation"] == slot + 1
                )
                outputs += 1
            events += 1
        for j, path in enumerate(r.item["order"]):
            key = r.item["label"], path
            rows = groups.setdefault(key, [])
            other = extras.setdefault(key, [])
            states = counts.setdefault(key, Counter())
            deltas = []
            for slot in range(8 + j * 20, 28 + j * 20):
                f, t = r.updates.get(slot), r.calls.get(slot)
                stop = (
                    (
                        t["outer"][1]["validated"]
                        if data.external
                        else t["witness"]["begin"]
                    )
                    if t
                    else 0
                )
                if not t:
                    reason = "missing_call"
                elif not f:
                    reason = "missing_update"
                elif any(d["wall_fs"] is None for d in t["pair"]):
                    reason = "not_served"
                elif data.external and not all(d["state"] == "ok" for d in t["outer"]):
                    reason = "caller_rejected"
                elif stop >= f["choice"][2] + 1_000_000_000:
                    reason = "return_expired"
                elif any(
                    k > slot and n["published"] <= stop for k, n in r.updates.items()
                ):
                    reason = "overlap"
                elif not witnessed(data.samples, f["entry"], t["witness"]["audit"]):
                    reason = "power"
                else:
                    reason = "eligible"
                    inside = {d["path"]: d["ready"] - d["start"] for d in t["pair"]}
                    first, second = t["pair"]
                    upper = {
                        first["path"]: second["start"] - t["event"],
                        second["path"]: t["witness"]["begin"] - first["ready"],
                    }
                    times = inside
                    post = {}
                    if data.external:
                        times = {
                            d["path"]: o["returned"] - o["begin"]
                            for d, o in zip(t["pair"], t["outer"], strict=True)
                        }
                        post = {
                            d["path"]: o["validated"] - o["returned"]
                            for d, o in zip(t["pair"], t["outer"], strict=True)
                        }
                    _, _, q1, q2, wall0 = oracle(f["raw"], None)
                    _, _, q3, q4, wall1 = oracle(t["witness"]["raw"], None)
                    gap = F(q3 + q4 - q1 - q2, 2)
                    movement = abs(
                        round(
                            ((wall1 - wall0) - gap * F(f["nominal"], f["adjusted"]))
                            * 1_000_000
                        )
                    )
                    other.append((inside, upper, post, movement))
                    confirm(t["pair"][0]["path"] == path)
                    rows.append(
                        (
                            times["python"],
                            times["native"],
                            t["event"] - f["published"],
                            t["witness"]["ready"] - t["witness"]["begin"],
                        )
                    )
                    deltas.append(times["native"] - times["python"])
                states[reason] += 1
                confirm(r.reasons[slot] == reason)
            confirm(
                result["blocks"][block]
                == dict(
                    period=r.item["index"],
                    block=j,
                    first=path,
                    matched=len(deltas),
                    wins=sum(d < 0 for d in deltas),
                    delta_median2=metric(deltas)["median2"],
                )
            )
            block += 1
    verdicts = []
    for (label, path), rows in groups.items():
        n = len(rows)
        g = result["workloads"][label][path]
        gauges = extras[label, path]
        for k in ("python", "native"):
            confirm(g["internal_ns"][k] == metric([v[0][k] for v in gauges]))
            confirm(
                g["upper_ns"][k]
                == metric([] if data.external else [v[1][k] for v in gauges])
            )
            confirm(
                g["validation_ns"][k]
                == metric([v[2][k] for v in gauges] if data.external else [])
            )
        confirm(g["witness_abs_fs"] == metric([v[3] for v in gauges]))
        confirm(
            g["outcomes"] == counts[label, path]
            and g["matched"] == n
            and g["planned"] == 640
        )
        for i, k in enumerate(
            ("python_ns", "native_ns", "publication_age_ns", "direct_consumer_ns")
        ):
            confirm(metric([x[i] for x in rows]) == g[k])
        delta = [x[1] - x[0] for x in rows]
        wins = sum(d < 0 for d in delta)
        confirm(
            g["paired_delta_ns"] == metric(delta)
            and g["wins"] == wins
            and g["ties"] == delta.count(0)
        )
        a, b = g["python_ns"], g["native_ns"]
        checks = dict(
            coverage=n >= 608,
            median=bool(a["median2"]) and F(b["median2"], a["median2"]) <= F(9, 10),
            tail=bool(n) and b["p95"] <= min(50000, a["p95"]),
            wins=bool(n) and F(wins, n) >= F(3, 5),
        )
        confirm(checks == g["checks"] and all(checks.values()) == g["passed"])
        verdicts.append(all(checks.values()))
    enough = all(len(rows) >= 608 for rows in groups.values())
    confirm(
        block == 128
        and len(groups) == 4
        and (data.external and all(verdicts)) == result["candidate"]
        and enough == result["sufficient"]
    )
    return dict(
        updates=updates,
        events=events,
        outputs=outputs,
        verified=True,
        matched=sum(len(g) for g in groups.values()),
        candidate=data.external and all(verdicts),
        sufficient=enough,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = load(args.trial)
        result = report(data)
        if _bytes(args.report, 1_000_000) != encode(result):
            logging.error("B11 report differs")
            return 1
        try:
            checked = audit(data, result)
        except ValueError:
            logging.error("B11 arithmetic or decision mismatch")
            return 1
        sys.stdout.write(encode(checked).decode())
        return 0 if checked["sufficient"] else 3
    except ERRORS as exc:
        logging.error(
            "B11 audit refused (%s). Check source and records.", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
