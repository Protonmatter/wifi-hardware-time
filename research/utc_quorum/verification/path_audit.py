"""B9 offline bottleneck diagnostics. No common clock, joins, probes or campaign verdict."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable
from fractions import Fraction
import logging
import math
from pathlib import Path
import subprocess
import sys

from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.joint import load_ntp
from clock_observer.model import NS
from clock_observer.station import Station, load_station, settle_at, upstream

STEP = 15
STATION_NS = 300_000
NETWORK_NS = 400_000


def station_summary(track: Station, settle: Callable, *, offset_ms: int = 0) -> dict:
    """Use a QPC-indexed grid and retain every state. No inverse mapping."""
    if (
        track.hz <= 0
        or not track.first < track.end
        or track.end - track.first > 86400 * track.hz
    ):
        raise ValueError("invalid station session")
    phases: Counter[str] = Counter()
    widths = []
    lags = []
    if type(offset_ms) is not int or offset_ms not in (0, 500):
        raise ValueError("unsupported grid phase")
    offset, remainder = divmod(offset_ms * track.hz, 1000)
    if remainder:
        raise ValueError("shift does not fall on a counter tick")
    for tick in range(
        track.first + STEP * track.hz + offset, track.end, STEP * track.hz
    ):
        ns, off = divmod(tick * NS, track.hz)
        if off:
            phases["off_counter_grid"] += 1
            continue
        result = settle_at(track, ns, settle)
        phases[result["state"]] += 1
        if result["state"] == "settled":
            span = result["high_ns"] - result["low_ns"]
            lag = result["available_ns"] - ns
            if min(span, lag) < 0:
                raise ValueError("reversed station interval")
            widths.append((span + 1) // 2)
            lags.append(lag)
    return dict(
        evidence=sha(encode(track.digests)),
        screen=track.audit,
        seconds=(track.end - track.first) // track.hz,
        grid=sum(phases.values()),
        states=dict(phases),
        half_span_ns=stats(widths),
        delivery_ns=stats(lags),
        within_300us=sum(v <= STATION_NS for v in widths),
    )


def radius_ns(w) -> int:
    if (
        w.timescale != "qpc"
        or not w.formed
        or any(type(v) is not int for v in (w.o_ns, w.bound_lo_ns, w.bound_hi_ns))
        or w.bound_hi_ns < w.bound_lo_ns
    ):
        raise ValueError("missing QPC endpoints")
    return max(w.o_ns - w.bound_lo_ns, w.bound_hi_ns - w.o_ns)


def status(w, unknown: bool) -> str:
    if w.invalidated:
        return "invalid"
    if unknown:
        return "link_unknown"
    if not w.formed:
        return "unformed"
    if w.reacquiring:
        return "reacquiring"
    if w.acquiring:
        return "acquiring"
    return "usable"


def screen(windows: list, unknown: set[int]) -> dict:
    states: Counter[str] = Counter()
    usable = []
    acquisition = []
    for w in windows:
        state = status(w, w.index in unknown)
        states[state] += 1
        if state == "usable":
            usable.append(radius_ns(w))
        if state == "acquiring":
            acquisition.append(radius_ns(w))
    return dict(
        complete=len(windows),
        formed=sum(w.formed for w in windows),
        states=dict(states),
        acquisition_flag=sum(w.acquiring for w in windows),
        reacquisition_flag=sum(w.reacquiring for w in windows),
        radius_ns=stats(usable),
        acquisition_only_ns=stats(acquisition),
        within_400us=sum(r <= NETWORK_NS for r in usable),
        acquisition_within_400us=sum(r <= NETWORK_NS for r in acquisition),
    )


def pilot(path: Path, width: int) -> dict:
    """Decompose selected bound voters only. All width components use twice-ns."""
    from utc_quorum.clockmodel import growth_ns
    from utc_quorum.estimate import allowance_ns, selected, usable
    from utc_quorum.exchange import load_run
    from utc_quorum.windows import window_origin

    net = load_ntp(path, width)
    raw = path.read_bytes()
    if sha(raw) != net.hashes["raw"]:
        raise ValueError("QPC input changed")
    rows, warnings = load_run(path, raw)
    if warnings or not rows:
        raise ValueError("invalid pilot")
    origin = window_origin(rows)
    groups: dict[int, list] = {}
    for sample in rows:
        index = (sample.q1_ns - origin) // (width * NS)
        groups.setdefault(index, []).append(sample)
    delay = []
    allowance = []
    growth = []
    total = []
    counts: list[dict] = []
    for w in net.windows:
        first = w.x_ns - width * NS // 2
        if first != origin + w.index * width * NS or w.index != len(counts):
            raise ValueError("window and exchange grid differ")
        window = groups.get(w.index, [])
        good = Counter(s.server for s in usable(window))
        state = status(w, w.index in net.unknown)
        counts.append(
            dict(
                state=state,
                replies=sum(good.values()),
                max_per_host=max(good.values(), default=0),
                voters=w.voters,
                point_members=len(w.members),
                bound_voters=len(w.bound_voters),
                radius_ns=radius_ns(w) if state in ("usable", "acquiring") else None,
            )
        )
        if state not in ("acquiring", "usable"):
            continue
        for name in w.bound_voters:
            s = selected([s for s in window if s.server == name])
            if s is None:
                raise ValueError("selected source missing")
            d = s.q4_ns - s.q1_ns - (s.t3_ns - s.t2_ns)
            a = 2 * allowance_ns(s.root_delay_s, s.root_disp_s)
            g = growth_ns(w.x_ns - s.q4_ns) + growth_ns(w.x_ns - s.q1_ns)
            delay.append(d)
            allowance.append(a)
            growth.append(g)
            total.append(d + a + g)
    return dict(
        evidence=sha(encode(net.hashes)),
        grid_s=width,
        usable_replies=len(usable(rows)),
        outside_complete_windows=len(usable(rows)) - sum(r["replies"] for r in counts),
        **screen(net.windows, net.unknown),
        windows=counts,
        source_widths_ns=dict(
            scope="Full widths of bound voters for usable and acquisition windows",
            delay=stats(delay),
            minimum_delay=min(delay, default=None),
            root_and_quantization=stats(allowance),
            endpoint_growth=stats(growth),
            total=stats(total),
            delay_alone_over_800us=sum(x > 2 * NETWORK_NS for x in delay),
            total_over_800us=sum(x > 2 * NETWORK_NS for x in total),
        ),
    )


def legacy_hour(path: Path) -> dict:
    from utc_quorum.exchange import SCHEMA_V1, load_run
    from utc_quorum.windows import evaluate, timescale_of

    data = path.read_bytes()
    rows, warnings = load_run(path, data)
    if (
        not rows
        or warnings
        or timescale_of(rows) != "system"
        or any(s.schema != SCHEMA_V1 for s in rows)
    ):
        raise ValueError("need a legacy v1-only system-clock replay")
    windows, tail = evaluate(rows, 60)
    values = []
    for w in windows:
        if w.formed:
            if w.provable_half_width_s is None or w.provable_half_width_s < 0:
                raise ValueError("bad historical bound")
            values.append(math.ceil(Fraction(w.provable_half_width_s) * NS))
    return dict(
        evidence=sha(data),
        timescale="system",
        grid_s=60,
        complete=len(windows),
        tail_rows=len(tail),
        formed=len(values),
        radius_ns=stats(values),
        within_400us=sum(x <= NETWORK_NS for x in values),
        scope="Legacy recorded rows alone. No QPC or link qualification.",
    )


def analyze(wht: Path, folders: list[Path], network: Path, legacy: Path) -> dict:
    if len(folders) != 5:
        raise ValueError("B9 needs five distinct station sessions")
    stations = []
    shifted = []
    markers: set[str] = set()
    timings: set[str] = set()
    with upstream(wht) as api:
        for folder in folders:
            track = load_station(folder, api)
            timing = track.digests["raw-timing.jsonl"]
            if track.marker in markers or timing in timings:
                raise ValueError("need distinct station sessions and core timings")
            markers.add(track.marker)
            timings.add(timing)
            stations.append(station_summary(track, api.settle))
            if track.end - track.first >= 3600 * track.hz:
                shifted.append(station_summary(track, api.settle, offset_ms=500))
    network_data = [pilot(network, width) for width in (60, 200)]
    if network_data[0]["evidence"] != network_data[1]["evidence"]:
        raise ValueError("pilot changed between grids")
    return dict(
        schema="wht/path-audit-v1",
        step_s=STEP,
        station=sorted(stations, key=lambda s: s["evidence"]),
        exploratory=dict(
            offset_ms=500,
            minimum_s=3600,
            station=sorted(shifted, key=lambda s: s["evidence"]),
        ),
        pilot=network_data,
        legacy=legacy_hour(legacy),
        joint_bound_ns=None,
        units="Durations in ns. median2 means twice the median. Within counts apply only to available values.",
        scope="Separate historical replays. Known-QPC station offsets only. No shared-event UTC claim.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("wht", "network", "legacy", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--station", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    try:
        result = analyze(args.wht, args.station, args.network, args.legacy)
        write_once(args.output, encode(result))
        return 0
    except (*ERRORS, subprocess.SubprocessError) as exc:
        logging.error(
            "Offline B9 replay refused (%s). Check Git pin, bundles and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
