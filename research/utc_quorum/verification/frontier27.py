"""B14.27B. Independent P26 cost and queue sensitivity readback."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, deque
from dataclasses import replace
from pathlib import Path
import logging
import os

from clock_observer import frontier27 as ref, labels22, scan26 as prior
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import (
    clock_archive as ca,
    hybrid25 as old,
    ledger26,
    pace24 as inputs_ref,
    recovery26,
    scan26 as previous,
    study18,
    study20,
)

PLAN = "41634d58245ce8ea3f74dd35cf711191eb93e55d4430771954d173044f9d225d"
ROOT = Path(__file__).resolve().parents[1]


def pins() -> dict:
    plan = ROOT / "docs/EXPERIMENT-B14.27.md"
    require(sha(plan.read_bytes()) == PLAN, "B14.27 plan drift")
    paths = (
        Path(__file__), Path(ref.__file__), Path(prior.__file__),
        Path(labels22.__file__), Path(previous.__file__),
        Path(recovery26.__file__), Path(study18.__file__),
        Path(study20.__file__), Path(ca.__file__),
    )
    return dict(
        plan=PLAN,
        files={p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in paths},
        previous=previous.pins(),
        old=old.pins(),
    )


def controls() -> dict:
    cases = 0
    for margin in range(-250, 251):
        for producer in (0, 1, 10, 100, 250):
            for sink in (0, 1, 10, 100, 250):
                for tie in ("push-first", "pop-first"):
                    actual, free = ref.queue_margin(
                        10_000 + margin, 10_000, producer, sink, tie
                    )
                    expected = margin + producer - sink
                    labels22.check(
                        actual == expected
                        and free == (expected > 0 or expected == 0 and tie == "pop-first")
                        and ref.queue_margin(
                            10_000 + margin, 10_000, producer + 50,
                            sink + 50, tie
                        ) == (actual, free),
                        "queue frontier control",
                    )
                    cases += 1
    event = ref.parse_event(
        "E 1 100 100 200 1 99999 201 204 1 205 1 ok 1000 1200 "
        "2 210 211 201 1 0 ok"
    )
    labels22.check(
        (event.to_scan, event.processing, event.to_push) == (1, 3, 1)
        and ref.credit(event, "ok")
        and not ref.credit(event, "wide")
        and cases == 25_050,
        "column or deadline controls",
    )
    return dict(
        queue_cases=cases,
        column=(event.to_scan, event.processing, event.to_push),
        deadline_strict=True,
        negative_controls=True,
    )


def _sink(events: list[ref.Event]) -> int:
    """Sequence the private FIFO using parsed P26 marks."""
    operations = [(e.push_seq, e.push, "push", e) for e in events]
    operations.extend((e.pop_seq, e.pop, "pop", e) for e in events if e.pop_seq)
    waiting: deque[ref.Event] = deque()
    last_mark = last_done = peak = 0
    for sequence, (ordinal, mark, kind, event) in enumerate(
        sorted(operations, key=lambda row: row[0]), 1
    ):
        labels22.check(ordinal == sequence and last_mark <= mark,
                       "FIFO operation sequence")
        last_mark = mark
        if kind == "push":
            if len(waiting) < 4:
                labels22.check(event.pop_seq > ordinal, "missing sink release")
                waiting.append(event)
            else:
                labels22.check(event.pop_seq == 0, "output on overflow")
            labels22.check(event.depth == len(waiting), "FIFO occupancy")
            peak = max(peak, len(waiting))
        else:
            labels22.check(
                bool(waiting) and waiting.popleft() == event
                and last_done <= mark <= event.done,
                "FIFO order or service",
            )
            last_done = event.done
    labels22.check(not waiting, "undrained output")
    return peak


def _interval(t: prior.Trial, x: int, ids: list[int]) -> tuple[str, int, int]:
    points = []
    for i in ids:
        point = t.stream.events[i].p
        if point is None:
            raise ArithmeticError("missing interval member")
        points.append((point.lo, point.hi, point.tsf))
    return ref.interval(tuple(points), x, t.radius)


def _trial(t: prior.Trial, wire: str, recorded: dict) -> dict:
    """Rebuild exact eligibility and credits without scan26.audit internals."""
    lines = wire.splitlines()
    base = t.base()
    times = [e.q for e in t.stream.events]
    start = bisect_left(times, base.targets[0])
    stop = bisect_right(times, base.targets[-1] + prior.LENGTH)
    hz = 10**9 if t.real and os.name != "nt" else prior.HZ
    header = (
        f"P26 {hz} {int(t.real)} {t.first} {t.count} {start} {t.mode} "
        f"{t.radius} {t.stride} {t.extra} {t.stall_id} {t.stall_ticks} "
        f"{t.scan_lag}"
    )
    labels22.check(
        lines[0] == header
        and len(lines) == 2 + stop - start + t.count,
        "P26 independent roster",
    )
    receipts = times[:start]
    due = [q + labels22.DELAY + 1 for q in receipts]
    positive = 0
    for i in range(start, stop):
        fields = lines[1 + i - start].split(" ")
        labels22.check(len(fields) == 4 and fields[:2] == ["Q", str(i + 1)],
                       "Q identity")
        stamp, finish = map(int, fields[2:])
        p = t.stream.events[i].p
        expected = 0
        if p is not None and p.lo + labels22.TTL > times[i]:
            extra = t.extra if t.stride and positive % t.stride == 0 else 0
            expected = stamp + labels22.DELAY + extra + 1
            positive += 1
        labels22.check(stamp >= times[i] and finish == expected,
                       "validation completion")
        receipts.append(stamp)
        due.append(finish)
    epoch_start = {i: first for first, _, ids in labels22._epochs(t.stream)
                   for i in ids}
    raw = lines[1 + stop - start: -1]
    events: list[ref.Event] = []
    scored: Counter[str] = Counter()
    credited = []
    components: dict[str, list[int]] = dict(scan=[], compute=[], enqueue=[])
    fixed: Counter[str] = Counter()
    direct_gain_slack = []
    shared = []
    selected_additions = 0
    for j, line in enumerate(raw):
        row = ref.parse_event(line)
        x = base.targets[j]
        c = x + ref.CUTOFF
        labels22.check(
            row.identity == t.first + j
            and row.x == x
            and row.prefix == bisect_right(times, c),
            "event identity or represented prefix",
        )
        events.append(row)
        components["scan"].append(row.to_scan)
        components["compute"].append(row.processing)
        components["enqueue"].append(row.to_push)
        active = []
        for i in range(row.prefix - 1, -1, -1):
            p = t.stream.events[i].p
            if p is None or p.lo + labels22.TTL <= c:
                break
            active.append(i)
        active.reverse()
        if row.deadline >= t.stream.end:
            state = "tail"
        elif not active or x < epoch_start[active[-1] + 1]:
            state = "unsupported"
        else:
            state = "active"
        full = [i for i in active if times[i] + labels22.DELAY < c]
        ready = [i for i in full if due[i] <= c]
        bound = c if t.mode == prior.READY else min(row.begin, x + ref.HORIZON)
        selected = [i for i in full if due[i] <= bound]
        if state != "active":
            nominal = frozen = chosen = (state, 0, 0)
        else:
            nominal = _interval(t, x, full)
            frozen = _interval(t, x, ready)
            chosen = _interval(t, x, selected)
        mask = sum(1 << k for k, i in enumerate(active) if i in selected)
        labels22.check(
            row.mask == mask
            and (row.state, row.low, row.high) == chosen
            and row.ready == max((due[i] for i in selected), default=0),
            "independent mask or endpoint",
        )
        selected_additions += int(len(selected) > len(ready))
        hidden = nominal[0] == "contradiction" and chosen[0] != "contradiction"
        disposition = "inconsistent" if hidden else row.disposition
        scored[disposition] += 1
        if row.credited and not hidden:
            credited.append(row.identity)
        if t.mode == prior.DISPATCH:
            shared.append((row, frozen[0], chosen[0], hidden))
            if frozen[0] == chosen[0] == "ok":
                labels22.check(
                    frozen[1] <= chosen[1] <= chosen[2] <= frozen[2],
                    "non-nested refinement",
                )
                fixed["narrower" if chosen != frozen else "same_endpoints"] += 1
            elif frozen[0] != "ok" and chosen[0] == "ok":
                fixed["gained_eligibility"] += 1
            elif frozen[0] == "ok" and chosen[0] != "ok":
                fixed["lost_eligibility"] += 1
            else:
                fixed["neither_eligible"] += 1
            before = ref.credit(row, frozen[0], contradiction=hidden)
            after = ref.credit(row, chosen[0], contradiction=hidden)
            fixed["conditional_gain"] += int(after and not before)
            fixed["conditional_loss"] += int(before and not after)
            if after and not before:
                direct_gain_slack.append(row.deadline - row.done)
    peak = _sink(events)
    maximum, depth = (int(x) for x in lines[-1].split(" ")[1:])
    labels22.check(
        lines[-1].startswith("S ")
        and maximum == recorded["peak_pending"]
        and depth == peak == recorded["peak_waiting"]
        and dict(scored) == recorded["dispositions"]
        and credited == recorded["credited_ids"]
        and selected_additions == recorded["refined"],
        "independent accounting or queue",
    )
    if t.mode == prior.DISPATCH:
        labels22.check(dict(fixed) == recorded["same_receipts"],
                       "fixed-history comparison")
    return dict(
        events=events,
        components=components,
        fixed=dict(fixed),
        direct_gain_slack=direct_gain_slack,
        shared=shared,
    )


def _sealed(
    folder: Path, digest: str, report: dict,
    work: dict[str, prior.Trial],
) -> dict[str, dict]:
    manifest = folder / "manifest.json"
    doc = study18.loaded(manifest, digest)
    identity = {k: v for k, v in doc.items() if k != "transcripts"}
    hashes = doc.get("transcripts")
    require(
        doc.get("schema") == ledger26.VERSION
        and doc.get("binding") == report["binding"]
        and doc.get("order") == report["timing"]["order"] == list(work)
        and doc.get("requests")
        == {key: sha(t.request().encode("ascii")) for key, t in work.items()}
        and report["timing"]["manifest"] == digest
        and isinstance(hashes, dict)
        and hashes.keys() == work.keys()
        and ca.digest(folder / "reservation.json", 4_000_000) == sha(encode(identity))
        and {p.name for p in folder.iterdir()}
        == {"manifest.json", "reservation.json"} | {k + ".txt" for k in work},
        "P26 ledger identity",
    )
    if not isinstance(hashes, dict):
        raise ValueError("missing transcript hashes")
    results = {}
    for key, t in work.items():
        path = folder / (key + ".txt")
        require(ca.digest(path, 4_000_000) == hashes[key], "P26 trace hash")
        data = path.read_bytes()
        require(sha(data) == hashes[key], "P26 trace changed during read")
        wire = data.decode("ascii")
        checked = prior.audit(t, wire, request=t.request())
        labels22.check(checked == report["timing"]["runs"][key],
                       "P26 prior audit changed")
        results[key] = _trial(t, wire, checked)
    require(ca.digest(manifest, 4_000_000) == digest, "P26 manifest changed")
    require(ca.digest(folder / "reservation.json", 4_000_000)
            == sha(encode(identity)), "P26 reservation changed")
    for key in work:
        require(ca.digest(folder / (key + ".txt"), 4_000_000) == hashes[key],
                "P26 final trace drift")
    return results


def _frontiers(work: dict[str, prior.Trial], rows: dict[str, dict],
               report: dict) -> dict:
    components: dict[str, dict[str, list[int]]] = {
        mode: dict(scan=[], compute=[], enqueue=[])
        for mode in prior.MODES
    }
    pairwise: list[int] = []
    fixed: Counter[str] = Counter()
    shared = []
    slacks = []
    for key, t in work.items():
        mode = prior.MODES[t.mode]
        sample = rows[key]
        for part in ("scan", "compute", "enqueue"):
            components[mode][part].extend(sample["components"][part])
        if mode != "dispatch":
            continue
        ready_key = key.removesuffix("-dispatch") + "-ready"
        labels22.check(work[ready_key] == replace(t, mode=prior.READY),
                       "unmatched original target IDs")
        ready = rows[ready_key]
        pairwise.extend(
            a - b for a, b in zip(
                sample["components"]["compute"],
                ready["components"]["compute"], strict=True,
            )
        )
        fixed.update(sample["fixed"])
        shared.extend(sample["shared"])
        slacks.extend(sample["direct_gain_slack"])
    labels22.check(
        len(shared) == 4320
        and len(pairwise) == 4320
        and all(len(components[m]["compute"]) == 4320 for m in prior.MODES)
        and fixed["narrower"] == 13
        and fixed["gained_eligibility"] == fixed["conditional_gain"] == 1
        and fixed["conditional_loss"] == 0
        and len(slacks) == 1
        and slacks[0] > 0,
        "B14.26 fixed-history control",
    )
    sensitivity = []
    ready_at_dispatch = sum(
        ref.credit(event, frozen, contradiction=hidden)
        for event, frozen, _chosen, hidden in shared
    )
    original_dispatch = sum(
        ref.credit(event, selected, contradiction=hidden)
        for event, _frozen, selected, hidden in shared
    )
    all_slacks = [
        event.deadline - event.done
        for event, _frozen, selected, hidden in shared
        if ref.credit(event, selected, contradiction=hidden)
    ]
    absorbed_slacks = [
        event.deadline - event.done + event.pop - event.push
        for event, _frozen, selected, hidden in shared
        if ref.credit(event, selected, contradiction=hidden)
    ]
    labels22.check(
        original_dispatch == sum(
            report["timing"]["runs"][key]["credited"]
            for key in work if key.endswith("-dispatch")
        )
        and original_dispatch - ready_at_dispatch == 1,
        "shared-mark credit",
    )
    labels22.check(
        len(all_slacks) == len(absorbed_slacks) == original_dispatch
        and min(all_slacks) > 0
        and all(a <= b for a, b in zip(all_slacks, absorbed_slacks, strict=True)),
        "deadline margin roster",
    )
    for cost in ref.COST_US:
        tick = cost * ref.TICKS_PER_US
        credited = sum(
            ref.credit(event, selected, tick, contradiction=hidden)
            for event, _frozen, selected, hidden in shared
        )
        absorbed = sum(
            ref.credit_with_saved_queue_wait(event, selected, tick,
                                             contradiction=hidden)
            for event, _frozen, selected, hidden in shared
        )
        direct = sum(
            ref.credit(event, selected, tick, contradiction=hidden)
            and not ref.credit(event, frozen, contradiction=hidden)
            for event, frozen, selected, hidden in shared
        )
        sensitivity.append(dict(
            added_us=cost,
            ready_on_dispatch_marks=ready_at_dispatch,
            dispatch_with_added_cost=credited,
            dispatch_with_saved_queue_wait=absorbed,
            direct_gain_retained=direct,
            lost_from_zero=original_dispatch - credited,
            absorbed_lost_from_zero=original_dispatch - absorbed,
        ))
    labels22.check(sensitivity[0]["direct_gain_retained"] == 1,
                   "zero-cost direct gain")
    boundary = slacks[0]
    event, frozen, selected, hidden = next(
        (event, frozen, selected, hidden)
        for event, frozen, selected, hidden in shared
        if ref.credit(event, selected, contradiction=hidden)
        and not ref.credit(event, frozen, contradiction=hidden)
    )
    labels22.check(
        ref.credit(event, selected, boundary - 1, contradiction=hidden)
        and not ref.credit(event, selected, boundary, contradiction=hidden),
        "direct gain deadline boundary",
    )
    first_loss = min(all_slacks)
    first_absorbed_loss = min(absorbed_slacks)
    direct_wait = event.pop - event.push
    direct_absorbed_boundary = boundary + direct_wait
    labels22.check(
        sum(ref.credit(e, selected, first_loss - 1, contradiction=hidden)
            for e, _frozen, selected, hidden in shared) == original_dispatch
        and sum(ref.credit(e, selected, first_loss, contradiction=hidden)
                for e, _frozen, selected, hidden in shared) < original_dispatch,
        "first cost loss boundary",
    )
    labels22.check(
        ref.credit_with_saved_queue_wait(
            event, selected, direct_absorbed_boundary - 1,
            contradiction=hidden,
        )
        and not ref.credit_with_saved_queue_wait(
            event, selected, direct_absorbed_boundary,
            contradiction=hidden,
        )
        and sum(ref.credit_with_saved_queue_wait(
            e, selected, first_absorbed_loss - 1,
            contradiction=hidden,
        ) for e, _frozen, selected, hidden in shared) == original_dispatch
        and sum(ref.credit_with_saved_queue_wait(
            e, selected, first_absorbed_loss,
            contradiction=hidden,
        ) for e, _frozen, selected, hidden in shared) < original_dispatch,
        "saved-queue-wait boundary",
    )
    return dict(
        components={
            mode: {part: ref.quantiles(data) for part, data in values.items()}
            for mode, values in components.items()
        },
        paired_compute_difference=ref.quantiles(pairwise),
        selected_extra_positions=sum(
            report["timing"]["runs"][key]["refined"]
            for key in work if key.endswith("-dispatch")
        ),
        fixed_history=dict(fixed),
        direct_gain_slack_ticks=slacks,
        direct_gain_boundary=dict(
            last_safe_added_ticks=boundary - 1,
            first_erasing_added_ticks=boundary,
        ),
        first_any_loss_boundary=dict(
            last_safe_added_ticks=first_loss - 1,
            first_erasing_added_ticks=first_loss,
        ),
        direct_gain_absorbed_boundary=dict(
            last_safe_added_ticks=direct_absorbed_boundary - 1,
            first_erasing_added_ticks=direct_absorbed_boundary,
        ),
        first_any_loss_absorbed_boundary=dict(
            last_safe_added_ticks=first_absorbed_loss - 1,
            first_erasing_added_ticks=first_absorbed_loss,
        ),
        cost_grid=sensitivity,
        separate_ready_credited=sum(
            report["timing"]["runs"][key]["credited"]
            for key in work if key.endswith("-ready")
        ),
        separate_dispatch_credited=original_dispatch,
    )


def _queue(original: dict, current: dict) -> dict:
    cases = []
    for cohort, data in (("B14.25", original), ("B14.26", current)):
        for name, item in sorted(data.items()):
            terms = item["terms"]
            labels22.check(item["intended_history"] and terms is not None,
                           "unformed stall crossing")
            margin = terms["push_minus_pop42"]
            base = terms["slot_free_before_push53"]
            labels22.check(margin == 0 or base == (margin > 0),
                           "observed queue sign")
            grid = []
            for cost in ref.COST_US:
                ticks = cost * ref.TICKS_PER_US
                producer_margin, producer_free = ref.queue_margin(
                    max(margin, 0), max(-margin, 0),
                    ticks, 0, "push-first",
                )
                sink_margin, sink_free = ref.queue_margin(
                    max(margin, 0), max(-margin, 0),
                    0, ticks, "pop-first",
                )
                common_margin, _ = ref.queue_margin(
                    max(margin, 0), max(-margin, 0),
                    ticks, ticks, "pop-first",
                )
                labels22.check(
                    producer_margin == margin + ticks
                    and sink_margin == margin - ticks
                    and common_margin == margin,
                    "queue frontier identity",
                )
                grid.append(dict(
                    added_us=cost,
                    producer_only_free=producer_free,
                    sink_only_free=sink_free,
                    common_shift_margin=common_margin,
                ))
            cases.append(dict(
                cohort=cohort,
                scenario=name.split("-")[0],
                signed_margin_ticks=margin,
                accepted_position53=item["position53_delivered"],
                first_acceptance=item["first_acceptance_after_overflow"],
                first_timely=item["first_timely_valid_delivery"],
                tie_at_abs_margin=dict(
                    push_first=False,
                    pop_first=True,
                ),
                grid=grid,
            ))
    labels22.check(
        len(cases) == 14
        and sum(x["accepted_position53"] for x in cases) == 4
        and sum(abs(x["signed_margin_ticks"]) <= 250 for x in cases) >= 1,
        "queue population",
    )
    return dict(
        cases=cases,
        within_25_us=sum(abs(x["signed_margin_ticks"]) <= 250 for x in cases),
        positive=sum(x["signed_margin_ticks"] > 0 for x in cases),
        negative=sum(x["signed_margin_ticks"] < 0 for x in cases),
        exact_ties=sum(x["signed_margin_ticks"] == 0 for x in cases),
    )


def _report(path: Path, digest: str, schema: str) -> dict:
    doc = study18.loaded(ca.local(path), digest)
    require(doc.get("schema") == schema, "prior result schema")
    return doc


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = cli.add_mutually_exclusive_group(required=True)
    modes.add_argument("--simulate", action="store_true")
    modes.add_argument("--replay", action="store_true")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--b26-report", type=Path)
    cli.add_argument("--b26-report-digest")
    cli.add_argument("--b26-ledger", type=Path)
    cli.add_argument("--b26-manifest-digest")
    cli.add_argument("--b25-report", type=Path)
    cli.add_argument("--b25-report-digest")
    cli.add_argument("--b25-ledger", type=Path)
    cli.add_argument("--b25-manifest-digest")
    cli.add_argument("--recovery-report", type=Path)
    cli.add_argument("--recovery-digest")
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        needed = (
            a.baseline, a.previous, a.station,
            a.b26_report, a.b26_report_digest, a.b26_ledger,
            a.b26_manifest_digest, a.b25_report, a.b25_report_digest,
            a.b25_ledger, a.b25_manifest_digest,
            a.recovery_report, a.recovery_digest,
        )
        require(all(x is None for x in needed) if a.simulate
                else all(x is not None for x in needed), "frontier mode")
        source = pins()
        examples = controls()
        data = None
        if a.replay:
            if a.station is None or a.b26_ledger is None or a.b25_ledger is None:
                raise ValueError("missing replay roots")
            paths = (a.baseline, a.previous, a.station)
            roots = tuple(a.station)
            ledger26.locations(target, a.b26_ledger, a.b26_manifest_digest, roots)
            for folder in (a.b25_ledger,):
                local = ca.local(folder).resolve()
                require(not target.resolve().is_relative_to(local),
                        "output inside prior ledger")
            original_inputs = inputs_ref.prior.inputs(*paths)
            streams = study20.streams(*paths)
            work = previous.schedule(streams)
            old_work = old.schedule(streams)
            if (
                a.b26_report is None or a.b26_report_digest is None
                or a.b25_report is None or a.b25_report_digest is None
                or a.recovery_report is None or a.recovery_digest is None
                or a.b26_manifest_digest is None or a.b25_manifest_digest is None
            ):
                raise ValueError("incomplete replay input")
            current_report = _report(
                a.b26_report, a.b26_report_digest, "wht/scan26-v1"
            )
            old_report = _report(
                a.b25_report, a.b25_report_digest, "wht/hybrid25-v1"
            )
            recovery = _report(
                a.recovery_report, a.recovery_digest, "wht/recovery26-v1"
            )
            require(
                current_report["binding"]["sources"] == previous.pins()
                and old_report["binding"]["sources"] == old.pins()
                and current_report["binding"]["inputs"]
                == old_report["binding"]["inputs"] == original_inputs
                and recovery["new_report"] == a.b26_report_digest
                and recovery["old_report"] == a.b25_report_digest
                and recovery["new_manifest"] == a.b26_manifest_digest
                and recovery["old_manifest"] == a.b25_manifest_digest,
                "prior source or input identity",
            )
            for path, digest in recovery["sources"].items():
                file = ROOT / ("docs/EXPERIMENT-B14.26.md" if path == "plan" else path)
                require(sha(file.read_bytes()) == digest, "recovery source drift")
            runs = _sealed(
                a.b26_ledger, a.b26_manifest_digest, current_report, work
            )
            first = recovery26._checked(
                a.b25_ledger, a.b25_manifest_digest, old_report,
                old_work, historical=True,
            )
            second = recovery26._checked(
                a.b26_ledger, a.b26_manifest_digest, current_report,
                work, historical=False,
            )
            labels22.check(
                first == recovery["original"]
                and second == recovery["single_scan"],
                "stall readback changed",
            )
            data = dict(
                input_hashes=original_inputs,
                b26_report=a.b26_report_digest,
                b26_manifest=a.b26_manifest_digest,
                b25_report=a.b25_report_digest,
                b25_manifest=a.b25_manifest_digest,
                recovery_report=a.recovery_digest,
                frontiers=_frontiers(work, runs, current_report),
                queue=_queue(first, second),
            )
            require(
                source == pins()
                and inputs_ref.prior.inputs(*paths) == original_inputs
                and ca.digest(a.b26_report, 4_000_000) == a.b26_report_digest
                and ca.digest(a.b25_report, 4_000_000) == a.b25_report_digest
                and ca.digest(a.recovery_report, 4_000_000) == a.recovery_digest,
                "final input or code drift",
            )
        write_once(target, encode(dict(
            schema="wht/frontier27-v1",
            sources=source,
            controls=examples,
            analysis=data,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
        )))
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Frontier disagreement (%s).", exc)
        return 1
    except (*ERRORS, ImportError) as exc:
        logging.error("Frontier study refused (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
