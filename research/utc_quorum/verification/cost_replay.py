"""Thin a verified B3 recording in availability order for development comparisons only."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from clock_observer.capture import encode, sha, write_once
from clock_observer.cost import score, scores
from clock_observer.polling import POLICIES, Schedule
from clock_observer.transition_evidence import Series, load_trial, post
from verification.transition_trial import Query


def thin(series: Series, policy: str) -> list[list[Query]]:
    """Keep the first query starting at/after the next deadline. Never create synthetic timestamps."""
    state = Schedule(policy)
    groups: list[list[Query]] = []
    for row, group in zip(series.record.rows, series.before, strict=True):
        kept = []
        if policy != "base":
            for q in group:
                if policy == "ms5" or q.guard is not None or (state.due is not None and q.begin >= state.due):
                    kept.append(q)
                    state.observe(q.available, q.nominal, q.adjusted, not (q.error or q.disabled))
            q = post(row)
            state.observe(q.available, q.nominal, q.adjusted, not (q.error or q.disabled))
        groups.append(kept)
    return groups


def replay(folder: Path) -> dict:
    series = load_trial(folder)
    result = {}
    for label in ("idle", "loaded"):
        arms: dict[str, list[dict]] = {p: [] for p in POLICIES}
        counts = dict.fromkeys(POLICIES, 0)
        for rec in series:
            if rec.record.plan["label"] != label:
                continue
            for name in POLICIES:
                groups = thin(rec, name)
                counts[name] += sum(map(len, groups))
                scored, _ = score(rec.record, groups, name)
                arms[name].extend(scored)
        common = [i for i in range(len(arms["base"])) if all(not arms[key][i]["reason"] for key in POLICIES)]
        summary = {}
        for name in POLICIES:
            kept = [arms[name][i] for i in common]
            if any(a["sparse"] != arms["base"][i]["sparse"] for i, a in zip(common, kept, strict=True)):
                raise ValueError("unequal sparse baseline")
            summary[name] = dict(
                common=scores(kept),
                coverage=scores(arms[name])["eligible"],
                retained_extra_queries=counts[name],
            )
        result[label] = dict(common_seconds=len(common), scheduled=len(arms["base"]), policies=summary)
    return dict(
        schema="wht/cost-development-v1",
        trial_sha256=sha((folder / "complete.json").read_bytes()),
        workloads=result,
        mode="B3 development data only",
        native_cost_measured=False,
        campaign_pass=False,
        utc_accuracy_ns=None,
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("recording", type=Path)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    try:
        result = replay(args.recording)
        write_once(args.output, encode(result))
        return 0 if all(d["common_seconds"] for d in result["workloads"].values()) else 3
    except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, ArithmeticError) as exc:
        logging.error(
            "B3 replay refused (%s). Verify the B3 sources, receipts and output path.", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
