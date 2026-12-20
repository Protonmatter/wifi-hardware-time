"""B14.21B. Compare exact fixed and earliest-admissible reporting times."""

from __future__ import annotations
import argparse
import logging
from pathlib import Path
import subprocess
from clock_observer import delays21 as calc, labels21 as model, station
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca, study20 as old, labels21 as prior

PLAN = "fccf876ef64d03b942414f45f5ff259f827573d6c2a747f8c8e0186d3d29cb1f"


def pins() -> dict:
    result = prior.pins()
    root = Path(__file__).parents[1]
    doc = root / "docs" / "DELAYS-B14.21B.md"
    for path in (doc, Path(__file__), Path(calc.__file__)):
        result[path.relative_to(root).as_posix()] = sha(path.read_bytes())
    require(result["docs/" + doc.name] == PLAN, "protocol drift")
    return result


def history(baseline: Path, previous: Path, folders: list[Path]) -> dict:
    streams = old.streams(baseline, previous, folders)
    hours = {name: streams[name] for name in old.HOURS}
    report = {}
    for key, model_case in [
        ("observed", model.Design()),
        ("p10", model.Design(True, 10)),
        ("p10_j5", model.Design(True, 10, 5)),
        ("p10_j0", model.Design(True, 10, 0)),
        ("p0_j0", model.Design(True, 0, 0)),
        ("p10_j5_delay", model.Design(True, 10, 5, 250000)),
        ("p10_j5_confirm", model.Design(True, 10, 5, confirm=True)),
    ]:
        pair = calc.compare(hours, model_case)
        for name, s in hours.items():
            row = pair[name]
            # Check extrema and transferred lags against direct, fixed-lag
            # clipping. Include every passing-range boundary and its neighbor.
            checks = dict(zip(model.LAGS, row["grid"], strict=True))
            checks[row["lag"]] = row["fixed"]
            checks[row["other_lag"]] = row["transfer"]
            edges = {
                k
                for a, b in row["passing"]
                for k in (a - 1, a, b - 1, b)
                if 0 <= k < row["ticks"]
            }
            cases = tuple(sorted(set(checks) | edges))
            for v in model.score(s, model_case, cases, (100,)):
                lag = v["lag_ticks"]
                scored = v["methods"]["capped"]["100"]
                match = any(a <= lag < b for a, b in row["passing"])
                if scored["target"] != match or (
                    lag in checks and scored["credited"] != checks[lag]
                ):
                    raise ArithmeticError("fixed-delay disagreement")
                if lag == row["lag"]:
                    row["gap"] = scored["longest"]
                if lag == row["other_lag"]:
                    row["transfer_gap"] = scored["longest"]
        report[key] = pair
    saved = old.prev.loaded(baseline, old.prev.BASELINE)
    require(
        sorted(sha(encode(station._hashes(ca.local(p)))) for p in folders)
        == sorted(x["session"] for x in saved["sessions"])
        and ca.digest(previous, 4000000) == old.prior.BASELINE,
        "input drift",
    )
    return dict(baseline=old.prev.BASELINE, previous=old.prior.BASELINE, cases=report)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--simulate", action="store_true")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            all(
                (x is None) == args.simulate
                for x in (args.baseline, args.previous, args.station)
            ),
            "mode",
        )
        src = pins()
        result = dict(
            schema="wht/delays21-v1",
            sources=src,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            hz=model.HZ,
            grid_lags=model.LAGS,
            controls=calc.evaluate(old.generated(False), model.Design(True, 10)),
            historical=None
            if args.simulate
            else history(args.baseline, args.previous, args.station),
        )
        require(pins() == src, "source change")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Delay control disagreement.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Delay study refused (%s). Verify evidence, mode and output path.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
