"""Same comparison but rows go through JSON lines and exchange.load_run."""
import os
import json
import sys
import tempfile
from pathlib import Path
WORK = Path(__file__).resolve().parent
CODE = Path(os.environ["WHT_CODE"]) if "WHT_CODE" in os.environ else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(WORK))
from utc_quorum.exchange import Sample, load_run, defects  # noqa: E402
from utc_quorum.windows import evaluate  # noqa: E402
import sim  # noqa: E402


def main():
    wins = exact = conditional = contained = 0
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "run.jsonl"
        for mode in ("random", "edge", "drag"):
            for seed in range(300):
                run = sim.make_run(seed, mode)
                p.write_text("".join(json.dumps(dict(r, schema="wht/ntp-exchange-v2")) + "\n"
                                     for r in run.rows), encoding="utf-8")
                samples, warns = load_run(p)
                if defects(warns):
                    raise SystemExit(f"loader defects: {mode} {seed} {defects(warns)[:2]}")
                res, _ = evaluate(samples, run.window_s)
                original, _ = evaluate([Sample(**r) for r in run.rows], run.window_s)
                if res != original:
                    raise SystemExit(f"round trip changed a window: {mode} {seed}")
                orc = sim.oracle_windows(run.rows, run.window_s)
                for r, o in zip(res, orc, strict=True):
                    if not r.formed:
                        continue
                    wins += 1
                    exact += (r.bound_lo_ns, r.bound_hi_ns) == o["region"]
                    honest = sum(run.honest_ex[(name, row["round"])] for _, _, name, row in o["reps"])
                    if 2 * honest > len(o["reps"]):
                        conditional += 1
                        contained += r.bound_lo_ns <= run.truth(r.x_ns) <= r.bound_hi_ns
    print("formed", wins, "exact", exact, "defect runs", 0, "conditional", conditional, "contained", contained)
    if not conditional or exact != wins or conditional != contained:
        raise SystemExit("loader verification failed")


if __name__ == "__main__":
    main()
