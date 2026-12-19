"""Compare windows.evaluate against the oracle and check containment. Usage: run_compare.py N [mode...]"""
import os
import sys
from fractions import Fraction as F
from pathlib import Path

CODE = Path(os.environ["WHT_CODE"]) if "WHT_CODE" in os.environ else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from utc_quorum.exchange import Sample          # noqa: E402  (data container only)
from utc_quorum.windows import evaluate        # noqa: E402
import sim                                     # noqa: E402


def check(seed, mode, stats, problems):
    run = sim.make_run(seed, mode)
    rows = run.rows
    samples = [Sample(**r) for r in rows]
    results, _ = evaluate(samples, run.window_s)
    orc = sim.oracle_windows(rows, run.window_s)
    for r, o in zip(results, orc, strict=True):
        stats["windows"] += 1
        if (r.index, r.x_ns) != (o["index"], o["x_ns"]):
            problems.append(("window grid mismatch", seed, mode, r.index))
        if o["region"] is not None:
            stats["oracle_region"] += 1
        if not r.formed:
            if o["region"] is not None:
                stats["region_but_not_formed"] += 1
            continue
        stats["formed"] += 1
        if o["region"] is None:
            problems.append(("formed without oracle region", seed, mode, r.index))
            continue
        lo, hi = o["region"]
        same = (r.bound_lo_ns == lo and r.bound_hi_ns == hi)
        if same:
            stats["exact"] += 1
        else:
            problems.append(("bound mismatch", seed, mode, r.index, (lo, hi), (r.bound_lo_ns, r.bound_hi_ns)))
        if r.bound_pieces != o["pieces"]:
            problems.append(("pieces mismatch", seed, mode, r.index, o["pieces"], r.bound_pieces))
        if sorted(s for _, _, s, _ in o["reps"]) != r.bound_voters:
            problems.append(("bound_voters mismatch", seed, mode, r.index))
        # containment
        truth = run.truth(r.x_ns)
        reps = o["reps"]
        n = len(reps)
        good = sum(run.honest_ex[(s, row["round"])] for _, _, s, row in reps)
        # stronger: every voting host of the operator honest at its selected exchange
        cond = good >= n // 2 + 1
        stats["cond_met"] += cond
        # each honest representative interval must contain truth (rule-level soundness)
        for lower, upper, s, row in reps:
            if run.honest_ex[(s, row["round"])]:
                stats["honest_intervals"] += 1
                margin = min(truth - lower, upper - truth)
                stats["min_margin"] = min(stats["min_margin"], margin)
                if not (lower <= truth <= upper):
                    problems.append(("honest interval misses truth", seed, mode, r.index, s,
                                     float(truth - lower), float(upper - truth)))
        inside = r.bound_lo_ns <= truth <= r.bound_hi_ns
        rad_ok = F(r.provable_half_width_s) * 10**9 >= abs(truth - r.o_ns)
        rad_exact = F(r.provable_half_width_s) * 10**9 >= max(r.o_ns - r.bound_lo_ns, r.bound_hi_ns - r.o_ns)
        if not rad_exact:
            problems.append(("radius below exact max distance", seed, mode, r.index))
        if cond:
            if not inside:
                problems.append(("CONTAINMENT VIOLATION", seed, mode, r.index, float(truth - r.bound_lo_ns), float(r.bound_hi_ns - truth)))
            if not rad_ok:
                problems.append(("RADIUS VIOLATION", seed, mode, r.index))
            stats["cond_inside"] += inside
        else:
            stats["nocond_outside"] += not inside


def main():
    n = int(sys.argv[1])
    modes = sys.argv[2:] or ["random"]
    stats = dict(windows=0, formed=0, exact=0, oracle_region=0, region_but_not_formed=0, cond_met=0,
                 cond_inside=0, nocond_outside=0, honest_intervals=0, min_margin=F(10**18), runs=0)
    problems = []
    for mode in modes:
        for seed in range(n):
            stats["runs"] += 1
            check(seed, mode, stats, problems)
    if not stats["formed"] or not stats["cond_met"]:
        problems.append(("no formed windows with a correct majority",))
    stats["min_margin"] = float(stats["min_margin"])
    print(stats)
    print("problems:", len(problems))
    for p in problems[:40]:
        print(p)
    if problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
