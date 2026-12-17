"""Compare contamination between two labelled runs: python compare.py a.jsonl b.jsonl

One line per shared endpoint and interface label. Blank labels mean endpoint-only matching.
An interface label is not proof of egress. The final line is
`overall`. The overall line's rates are the raw pooled figures, shown as a description only:
they move when the mix of servers does. Its `separated` comes from the matched comparison (each
path against itself, common weights), printed as `matched_difference` and `matched_ci`, and
needs `--min-n` valid exchanges an arm on the paths that comparison used (`matched_n_a`,
`matched_n_b`); what was left out is printed as `unmatched_a`, `unmatched_b`, `excluded_strata`
and `endpoint_changes`. A difference between two runs taken at
different times is an association with the label, not yet its effect.

Exit code: 0 compared; 2 either run has defects (they are printed; nothing is compared).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from utc_quorum.compare import compare_runs, label_warning
from utc_quorum.exchange import defects, load_run


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_a", type=Path)
    ap.add_argument("run_b", type=Path)
    ap.add_argument("--min-n", type=int, default=300)
    args = ap.parse_args(argv)
    arms, bad = [], False
    for path in (args.run_a, args.run_b):
        samples, warnings = load_run(path)
        found = defects(warnings)
        for w in warnings:
            print(f"{path.name}: {w}" if w in found else f"warning: {w}", file=sys.stderr)
        if found:
            bad = True
        warning = label_warning(path.name, samples)
        if warning:
            print(f"warning: {warning}", file=sys.stderr)
        arms.append(samples)
    if bad:
        print("error: a run has defects; nothing is compared", file=sys.stderr)
        return 2
    for name, result in compare_runs(arms[0], arms[1], min_n=args.min_n):
        print(name, result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
