"""Find region-but-not-formed windows and o_ns outside the bound; also shuffled-input robustness."""
import os
import random
import sys
from pathlib import Path
CODE = Path(os.environ["WHT_CODE"]) if "WHT_CODE" in os.environ else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from utc_quorum.exchange import Sample  # noqa: E402
from utc_quorum.windows import evaluate  # noqa: E402
import sim  # noqa: E402
nf, outside, formed, shuf_same, shuf_total = [], 0, 0, 0, 0
for mode in ["random", "three", "edge", "drag", "many"]:
    for seed in range(1500):
        run = sim.make_run(seed, mode)
        samples = [Sample(**r) for r in run.rows]
        res, _ = evaluate(samples, run.window_s)
        orc = sim.oracle_windows(run.rows, run.window_s)
        for r, o in zip(res, orc, strict=True):
            if o["region"] is not None and not r.formed:
                nf.append((mode, seed, r.index, r.rate, r.rate_err, len(o["reps"]), float(run.rate)))
            if r.formed:
                formed += 1
                if not (r.bound_lo_ns <= r.o_ns <= r.bound_hi_ns):
                    outside += 1
        if seed % 10 == 0:   # shuffled input: bound must not depend on row order
            rows2 = list(run.rows)
            random.Random(seed).shuffle(rows2)
            res2, _ = evaluate([Sample(**r) for r in rows2], run.window_s)
            orc2 = sim.oracle_windows(rows2, run.window_s)
            for a, b, o in zip(res, res2, orc2, strict=True):
                if a != b:
                    raise SystemExit(f"window changed after shuffling: {mode} {seed} {a.index}")
                if b.formed:
                    shuf_total += 1
                    shuf_same += (b.bound_lo_ns, b.bound_hi_ns) == o["region"]
print("formed", formed, "o_ns outside bound", outside)
print("shuffled: formed", shuf_total, "equal to oracle", shuf_same)
print("region but not formed:", nf)
if not shuf_total or shuf_total != shuf_same:
    raise SystemExit("shuffled results disagree with the oracle or no comparisons ran")
