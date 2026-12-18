"""Same-event witness review. Arithmetic and declarations cannot attest hardware."""

from __future__ import annotations

from collections import Counter
import json
import re
from typing import Any

from .application import NS, CAP, number, require
from .capture import encode, sha
from .consumer_report import stats

VERSION = "wht/wired-witness-v1"
TERMS = ("source", "transfer", "calibration", "association", "holdover")
KEYS = {"run", "boot", "epoch", "hz", "layer", "id", "lo", "hi"}
FILES = ("plan", "predictions", "calibration", "mapping", "witness")
MAX_EVENTS = 10_000


def fields(obj: Any, names: set[str]) -> None:
    require(type(obj) is dict and set(obj) == names, "wrong witness fields")


def identifier(x: Any) -> bool:
    return (
        type(x) is str
        and not x.endswith(".")
        and bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", x))
    )


def digest(x: Any) -> bool:
    return type(x) is str and bool(re.fullmatch("[a-f0-9]{64}", x))


def canonical(raw: bytes) -> dict:
    require(
        type(raw) is bytes and 0 < len(raw) <= 16_000_000, "empty or oversized input"
    )
    obj = json.loads(raw)
    require(type(obj) is dict and encode(obj) == raw, "canonical object required")
    return obj


def exact_event(event: dict, plan: dict) -> None:
    fields(event, KEYS)
    require(
        all(
            event[k] == plan[k] and type(event[k]) is type(plan[k])
            for k in ("run", "boot", "epoch", "hz", "layer")
        )
        and identifier(event["id"])
        and number(event["lo"])
        and number(event["hi"])
        and 0 < event["lo"] <= event["hi"] <= event["lo"] + 1_000_000,
        "event association",
    )


def verify_plan(p: dict) -> None:
    fields(
        p,
        {
            "schema",
            "kind",
            "run",
            "boot",
            "epoch",
            "hz",
            "layer",
            "path",
            "roles",
            "schedule",
        },
    )
    require(
        p["schema"] == VERSION
        and p["kind"] in ("external", "synthetic")
        and all(identifier(p[k]) for k in ("run", "boot", "layer", "path"))
        and number(p["hz"])
        and p["hz"] >= 1100000
        and number(p["epoch"])
        and p["epoch"] > 0
        and type(p["schedule"]) is list
        and 0 < len(p["schedule"]) <= MAX_EVENTS,
        "plan identity",
    )
    fields(p["roles"], {"voters", "rate", "tuning", "controller"})
    for names in p["roles"].values():
        require(
            type(names) is list
            and 0 < len(names) <= 128
            and all(identifier(n) for n in names)
            and len(set(s.casefold() for s in names)) == len(names),
            "source use roster",
        )
    require(len(p["roles"]["voters"]) >= 3, "short roster")
    last = 0
    ids = set()
    for e in p["schedule"]:
        exact_event(e, p)
        require(
            e["id"] not in ids and e["lo"] > last,
            "duplicate or overlapping scheduled event",
        )
        last = e["hi"]
        ids.add(e["id"])


def frozen(plan: dict, rows: list[dict]) -> dict:
    """Create a point-in-time estimate record without any reference arguments."""
    return dict(plan_sha256=sha(encode(plan)), rows=rows)


def seal(parts: dict[str, bytes]) -> bytes:
    return encode(dict(schema=VERSION, hashes={k: sha(v) for k, v in parts.items()}))


def budget(terms: dict) -> tuple[int, int]:
    fields(terms, set(TERMS))
    total = source = 0
    for name in TERMS:
        item = terms[name]
        fields(item, {"residual_bias_ns", "radius_ns"})
        b, r = item["residual_bias_ns"], item["radius_ns"]
        require(
            type(b) is int and abs(b) < 2**63 and number(r), "signed bias or radius"
        )
        charge = abs(b) + r
        if name == "source":
            source = charge
        total += charge
    return source, total


def envelope(stamp: int, lo: int, hi: int) -> dict:
    require(all(number(v) for v in (stamp, lo, hi)) and hi >= lo, "invalid interval")
    return dict(
        signed_low=stamp - hi,
        signed_high=stamp - lo,
        absolute_low=max(0, lo - stamp, stamp - hi),
        absolute_high=max(abs(stamp - hi), abs(stamp - lo)),
    )


def rank(a: int, b: int, lo: int, hi: int) -> str:
    """The absolute-error difference is monotone between the two points."""
    if a == b:
        return "tie"
    left = abs(a - lo) - abs(b - lo)
    right = abs(a - hi) - abs(b - hi)
    if max(left, right) < 0:
        return "application"
    if min(left, right) > 0:
        return "comparison"
    return "unresolved"


def prediction(raw: dict, event: dict, app: bool) -> None:
    fields(
        raw,
        {"status", "ns", "radius_ns", "available", "validated", "generation", "expiry"},
    )
    require(
        raw["status"]
        in ("tracking", "holdover", "acquiring", "stale", "invalid", "missing")
        and number(raw["available"])
        and number(raw["validated"])
        and number(raw["generation"])
        and raw["generation"] > 0
        and number(raw["expiry"])
        and raw["available"] <= event["lo"] <= event["hi"] <= raw["validated"],
        "prediction availability",
    )
    if raw["status"] in ("tracking", "holdover"):
        require(
            number(raw["ns"])
            and raw["ns"] > 0
            and number(raw["radius_ns"])
            and raw["ns"] > raw["radius_ns"]
            and raw["validated"] < raw["expiry"]
            and (not app or raw["radius_ns"] <= CAP),
            "bad released prediction",
        )
    else:
        require(raw["ns"] is None and raw["radius_ns"] is None, "stale result served")


def describe(rows: list[dict]) -> dict:
    output = {}
    for k in ("signed_low", "signed_high", "absolute_low", "absolute_high"):
        values = sorted(x[k] for x in rows)
        output[k] = dict(
            **stats(values),
            p99=values[(99 * len(values) - 1) // 100] if values else None,
        )
    return output


def review(parts: dict[str, bytes], receipt: bytes) -> dict:
    fields(parts, set(FILES))
    require(
        receipt == seal(parts) and len({sha(v) for v in parts.values()}) == len(FILES),
        "missing, changed or duplicate stream",
    )
    p = canonical(parts["plan"])
    verify_plan(p)
    predictions = canonical(parts["predictions"])
    fields(predictions, {"plan_sha256", "rows"})
    require(
        predictions["plan_sha256"] == sha(parts["plan"])
        and type(predictions["rows"]) is list
        and len(predictions["rows"]) == len(p["schedule"]),
        "frozen predictions or denominator",
    )
    index = {}
    for event, r in zip(p["schedule"], predictions["rows"], strict=True):
        fields(r, {"event", "application", "comparison"})
        require(encode(event) == encode(r["event"]), "prediction event changed")
        for k in ("application", "comparison"):
            prediction(r[k], event, k == "application")
        index[event["id"]] = r

    # Witness inputs are opened only after the estimate population is frozen.
    cal = canonical(parts["calibration"])
    fields(
        cal,
        {
            "kind",
            "source",
            "run",
            "source_class",
            "stratum",
            "pps",
            "from_ns",
            "through_ns",
            "raw_sha256",
            "terms",
            "used_pulses",
        },
    )
    require(
        cal["kind"] == p["kind"]
        and identifier(cal["source"])
        and identifier(cal["run"])
        and cal["run"].casefold() != p["run"].casefold()
        and cal["source_class"] == "GNSS"
        and type(cal["stratum"]) is int
        and cal["stratum"] == 1
        and cal["pps"] is True
        and digest(cal["raw_sha256"])
        and number(cal["from_ns"])
        and number(cal["through_ns"])
        and 0 < cal["from_ns"] < cal["through_ns"]
        and type(cal["used_pulses"]) is list
        and 0 < len(cal["used_pulses"]) <= MAX_EVENTS
        and all(
            number(q) and q > 0 and q % NS == 0 and q < cal["from_ns"]
            for q in cal["used_pulses"]
        )
        and len(set(cal["used_pulses"])) == len(cal["used_pulses"]),
        "unusable calibration",
    )
    require(
        cal["source"].casefold()
        not in {n.casefold() for values in p["roles"].values() for n in values},
        "witness participated in estimation",
    )
    source, total = budget(cal["terms"])
    mapping = canonical(parts["mapping"])
    fields(
        mapping,
        {
            "plan_sha256",
            "calibration_sha256",
            "source",
            "path",
            "transport",
            "independent",
            "layer",
            "raw_sha256",
            "utc_label",
            "association",
        },
    )
    require(
        mapping["plan_sha256"] == sha(parts["plan"])
        and mapping["calibration_sha256"] == sha(parts["calibration"])
        and mapping["source"] == cal["source"]
        and mapping["transport"] == "Ethernet"
        and identifier(mapping["path"])
        and mapping["path"].casefold() != p["path"].casefold()
        and mapping["independent"] is True
        and mapping["layer"] == p["layer"]
        and mapping["association"] == "same-event"
        and mapping["utc_label"] == "UTC"
        and digest(mapping["raw_sha256"])
        and mapping["raw_sha256"] != cal["raw_sha256"],
        "unsupported transfer",
    )
    w = canonical(parts["witness"])
    fields(
        w,
        {
            "mapping_sha256",
            "predictions_sha256",
            "capture_sha256",
            "run",
            "source",
            "rows",
        },
    )
    require(
        w["run"] == p["run"]
        and w["source"] == cal["source"]
        and w["mapping_sha256"] == sha(parts["mapping"])
        and w["predictions_sha256"] == sha(parts["predictions"])
        and digest(w["capture_sha256"])
        and w["capture_sha256"] not in (mapping["raw_sha256"], cal["raw_sha256"])
        and type(w["rows"]) is list
        and len(w["rows"]) <= len(index),
        "unbound witness",
    )
    seen = set()
    raw_ids = {cal["raw_sha256"], mapping["raw_sha256"], w["capture_sha256"]}
    last = 0
    counts: Counter[str] = Counter()
    paired = 0
    previous_q = 0
    corridor: tuple[int, int] | None = None
    errors: dict[str, list[dict]] = {"application": [], "comparison": []}
    coverage: Counter[str] = Counter()
    suitable = source <= 50_000 and total <= 100_000
    for value in w["rows"]:
        fields(
            value,
            {
                "event",
                "pulse_utc_ns",
                "since_pulse_ns",
                "lock",
                "leap",
                "step",
                "available",
                "raw_sha256",
            },
        )
        event = value["event"]
        exact_event(event, p)
        identity = event["id"]
        require(
            identity in index
            and identity not in seen
            and encode(event) == encode(index[identity]["event"])
            and digest(value["raw_sha256"])
            and value["raw_sha256"] not in raw_ids,
            "duplicate association",
        )
        seen.add(identity)
        raw_ids.add(value["raw_sha256"])
        pulse, elapsed = value["pulse_utc_ns"], value["since_pulse_ns"]
        require(
            number(pulse)
            and pulse > 0
            and pulse % NS == 0
            and pulse not in cal["used_pulses"]
            and number(elapsed)
            and elapsed < NS
            and value["lock"] is True
            and value["leap"] == "clear"
            and value["step"] is False
            and number(value["available"])
            and event["hi"] <= value["available"] <= event["hi"] + 3 * NS
            and all(
                index[identity][k]["validated"] < value["available"]
                for k in ("application", "comparison")
            )
            and last < pulse + elapsed
            and event["lo"] > previous_q
            and cal["from_ns"] <= pulse + elapsed - total
            and pulse + elapsed + total <= cal["through_ns"],
            "stale or ambiguous UTC label",
        )
        last = pulse + elapsed
        # Propagate UTC at successive bracket ends in exact 1/10,000 ns.
        # A monotone trajectory must enter the label band by the right
        # endpoint and may not have passed it before the left endpoint.
        width = event["hi"] - event["lo"]
        band_lo, band_hi = (last - total) * 10000, (last + total) * 10000
        if corridor is not None:
            gap = event["lo"] - previous_q
            lo = corridor[0] + 9999 * gap
            hi = min(band_hi, corridor[1] + 10001 * gap)
            require(lo <= hi, "witness timing contradiction")
        else:
            lo, hi = band_lo - 10001 * width, band_hi
        lo, hi = max(band_lo, lo + 9999 * width), hi + 10001 * width
        require(lo <= hi, "witness timing contradiction")
        corridor = lo, hi
        previous_q = event["hi"]
        require(
            event["hi"] - event["lo"] <= 2 * cal["terms"]["association"]["radius_ns"],
            "unfunded pairing width",
        )
        if not suitable:
            counts["over_budget"] += 1
            continue
        low, high = last - total, last + total
        app, other = (index[identity][k] for k in ("application", "comparison"))
        for k in errors:
            estimate = index[identity][k]
            stamp, radius = estimate["ns"], estimate["radius_ns"]
            if stamp is None:
                continue
            errors[k].append(envelope(stamp, low, high))
            outcome = (
                "full"
                if stamp - radius <= low and high <= stamp + radius
                else "disjoint"
                if stamp + radius < low or stamp - radius > high
                else "partial"
            )
            coverage[k + "_" + outcome] += 1
        if app["ns"] is None or other["ns"] is None:
            counts["abstained"] += 1
            continue
        paired += 1
        counts[rank(app["ns"], other["ns"], low, high)] += 1
    counts["missing_witness"] = len(index) - len(seen)
    return dict(
        schema=VERSION,
        kind=p["kind"],
        parsed=True,
        declared_independent=True,
        physically_authenticated=False,
        source_ns=source,
        route_ns=total,
        within_allocations=suitable,
        scheduled=len(index),
        observed=len(seen),
        paired=paired,
        per_lane={k: len(v) for k, v in errors.items()},
        release_replayed=False,
        outcomes=dict(counts),
        interval_coverage=dict(coverage),
        conditional_errors_ns={k: describe(v) for k, v in errors.items()},
        campaign_pass=False,
        utc_accuracy_ns=None,
        controller_verdict=None,
        limits="Recorded point ranking only. Hashes and field declarations cannot authenticate hardware.",
    )
