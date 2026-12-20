"""Independent PPS-to-counter maps with no QPC rate admission prior."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil
from typing import Any

from utc_quorum.estimate import operator

from .application import number, require
from .capture import encode, sha
from .model import NS
from .witness import fields, identifier, budget

SCHEMA = "wht/pps-cross-v1"
FIXED = ("source", "transfer", "calibration")
MAX_ROUTE = 100_000
MAX_SOURCE = 50_000


def charge(terms: dict, association: int, holdover: int) -> tuple[int, int]:
    fields(terms, set(FIXED))
    return budget(
        dict(
            **terms,
            association=dict(radius_ns=association, residual_bias_ns=0),
            holdover=dict(radius_ns=holdover, residual_bias_ns=0),
        )
    )


def map_ticks(
    scale: F, pulse: int, left: int, right: int, rate_ppb: int
) -> tuple[int, int, int]:
    """Translate an aperture, using hardware ticks only. Charge center rounding."""
    require(
        isinstance(scale, F)
        and scale > 0
        and all(number(v) for v in (pulse, left, right, rate_ppb))
        and pulse <= left <= right
        and rate_ppb < NS,
        "tick interval",
    )
    a, b = scale * (left - pulse), scale * (right - pulse)
    mid = round((a + b) / 2)
    aperture = ceil(max(mid - a, b - mid))
    # Tick differences have one counter-tick uncertainty. Rate growth
    # covers the entire elapsed interval including this last tick.
    extra = ceil(scale + (b + scale) * rate_ppb / NS)
    return mid, aperture, extra


def pulses(rows: Any) -> None:
    require(type(rows) is list and 2 <= len(rows) <= 4096, "pulse count")
    for i, p in enumerate(rows):
        fields(p, {"utc", "tick", "received", "lock", "step", "leap"})
        require(
            all(number(p[k]) and p[k] > 0 for k in ("utc", "tick", "received"))
            and p["utc"] % NS == 0
            and type(p["lock"]) is bool
            and type(p["step"]) is bool
            and p["leap"] in ("clear", "unknown", "insert", "delete"),
            "pulse type",
        )
        if i:
            prior = rows[i - 1]
            require(
                prior["utc"] + NS == p["utc"]
                and prior["tick"] < p["tick"]
                and prior["received"] < p["received"],
                "pulse order or missing second",
            )


def locked(p: dict) -> bool:
    return p["lock"] and not p["step"] and p["leap"] == "clear"


def rate_ok(a: dict, b: dict, scale: F, ppb: int) -> bool:
    elapsed = (b["tick"] - a["tick"]) * scale
    return abs(elapsed - NS) <= scale + (elapsed + scale) * ppb / NS


def calibrate(plan: dict, cal: dict) -> F:
    fields(
        cal,
        {
            "schema",
            "kind",
            "run",
            "boot",
            "epoch",
            "hz",
            "layer",
            "counter",
            "path",
            "source",
            "aliases",
            "source_class",
            "stratum",
            "pps",
            "transport",
            "independent",
            "pulses",
            "from_ns",
            "through_ns",
            "terms",
            "rate_ppb",
        },
    )
    require(
        cal["schema"] == SCHEMA
        and plan["kind"] == cal["kind"] in ("synthetic", "external")
        and sha(encode(cal)) == plan["calibration_sha256"]
        and all(identifier(cal[k]) for k in ("source", "counter", "run", "path"))
        and all(
            encode(cal[k]) == encode(plan[k]) for k in ("boot", "epoch", "hz", "layer")
        )
        and cal["run"].casefold() != plan["run"].casefold()
        and cal["path"].casefold() != plan["path"].casefold()
        and cal["transport"] == "Ethernet"
        and cal["independent"] is True
        and cal["source_class"] == "GNSS"
        and cal["pps"] is True
        and type(cal["stratum"]) is int
        and cal["stratum"] == 1
        and all(number(cal[k]) for k in ("from_ns", "through_ns", "rate_ppb"))
        and cal["rate_ppb"] < NS
        and cal["from_ns"] < cal["through_ns"],
        "calibration identity or path",
    )
    roles = {v.casefold() for values in plan["roles"].values() for v in values}
    roles.update(x.casefold() for x in plan["roster"].values())
    require(
        type(cal["aliases"]) is list
        and len(cal["aliases"]) <= 128
        and all(identifier(k) for k in cal["aliases"]),
        "invalid reference aliases",
    )
    identities = [cal["source"], cal["path"], cal["counter"], *cal["aliases"]]
    keys = {k.casefold() for k in identities}
    roles.add(plan["path"].casefold())
    require(
        len(keys) == len(identities)
        and keys.isdisjoint(roles)
        and {operator(k) for k in keys}.isdisjoint({operator(k) for k in roles}),
        "reference reused in estimator",
    )
    charge(cal["terms"], 0, 0)
    rows = cal["pulses"]
    pulses(rows)
    require(
        len(rows) >= 3
        and all(locked(p) for p in rows)
        and rows[-1]["utc"] < cal["from_ns"]
        and rows[-1]["received"] < plan["start"],
        "invalid calibration train",
    )
    scale = F(rows[-1]["utc"] - rows[0]["utc"], rows[-1]["tick"] - rows[0]["tick"])
    require(
        all(rate_ok(a, b, scale, cal["rate_ppb"]) for a, b in zip(rows, rows[1:])),
        "calibration outside declared hardware rate",
    )
    return scale


@dataclass(frozen=True)
class Sample:
    reason: str
    center: int = 0
    radius: int = 0
    aperture: int = 0
    growth: int = 0
    segment: int = 0

    @property
    def interval(self) -> tuple[int, int]:
        require(self.reason == "ok", "unavailable reference")
        return self.center - self.radius, self.center + self.radius


def cross(raw: Any, hz: int) -> tuple[int, int, int]:
    # Input order is SystemTimestamp1, HardwareClockTimestamp, SystemTimestamp2.
    require(
        type(raw) is list
        and len(raw) == 3
        and all(number(v) and v for v in raw)
        and raw[0] <= raw[2]
        and hz == 10_000_000,
        "invalid hardware cross timestamp",
    )
    return raw[0] * 100, raw[1], raw[2] * 100


def map_reference(
    plan: dict, cal: dict, predictions: bytes, wire: dict, events: list
) -> list[Sample]:
    scale = calibrate(plan, cal)
    fields(
        wire,
        {
            "schema",
            "kind",
            "run",
            "counter",
            "path",
            "source",
            "predictions_sha256",
            "calibration_sha256",
            "pulses",
            "rows",
        },
    )
    require(
        wire["schema"] == SCHEMA
        and wire["kind"] == plan["kind"]
        and all(wire[k] == cal[k] for k in ("counter", "source", "path"))
        and wire["run"] == plan["run"]
        and wire["predictions_sha256"] == sha(predictions)
        and wire["calibration_sha256"] == plan["calibration_sha256"]
        and type(wire["rows"]) is list
        and len(wire["rows"]) == len(events),
        "wrong witness binding",
    )
    edges = wire["pulses"]
    pulses(edges)
    tail = cal["pulses"][-1]
    require(
        all(edges[0][k] > tail[k] for k in ("utc", "tick", "received"))
        and edges[0]["utc"] == tail["utc"] + NS
        and rate_ok(tail, edges[0], scale, cal["rate_ppb"])
        and edges[0]["utc"] >= cal["from_ns"],
        "pulse reuse or discontinuity after calibration",
    )
    segments = []
    epoch = 1
    for a, b in zip(edges, edges[1:]):
        usable = locked(a) and locked(b) and rate_ok(a, b, scale, cal["rate_ppb"])
        segments.append(epoch if usable else 0)
        if not usable:
            epoch += 1
    out = []
    last_tick = last_q = 0
    for obs, row in zip(events, wire["rows"], strict=True):
        if row is None:
            out.append(Sample("missing"))
            continue
        require(obs is not None, "witness without scheduled event")
        fields(row, {"event", "pulse", "before", "after", "available"})
        e = obs["event"]
        require(
            encode(row["event"]) == encode(e)
            and number(row["pulse"])
            and row["pulse"] < len(edges) - 1
            and number(row["available"]),
            "event association",
        )
        first, h, r = cross(row["before"], plan["hz"])
        u, k, v = cross(row["after"], plan["hz"])
        i = row["pulse"]
        a, b = edges[i], edges[i + 1]
        require(
            last_q < first <= r < e["lo"] <= e["hi"] < u <= v
            and last_tick < h < k
            and a["tick"] <= h < k < b["tick"]
            and v <= row["available"]
            and u <= b["received"] <= row["available"]
            and obs["caller"]["validated"] < row["available"] <= e["hi"] + 3 * NS,
            "unbracketed or stale witness",
        )
        last_tick, last_q = k, v
        radio = obs["station"]
        if radio is not None:
            require(
                r < radio["lo"] <= radio["hi"] < u
                and radio["clock"].casefold()
                not in {
                    v.casefold()
                    for v in (
                        cal["path"],
                        cal["source"],
                        cal["counter"],
                        *cal["aliases"],
                    )
                }
                and radio["available"] < row["available"],
                "station outside independent enclosure",
            )
        if not segments[i]:
            out.append(Sample("pulse_invalid"))
            continue
        mid, aperture, growth = map_ticks(scale, a["tick"], h, k, cal["rate_ppb"])
        source, total = charge(cal["terms"], aperture, growth)
        center = a["utc"] + mid
        reason = "ok"
        if source > MAX_SOURCE:
            reason = "source_budget"
        elif total > MAX_ROUTE:
            reason = "route_budget"
        elif (
            not cal["from_ns"] <= center - total <= center + total <= cal["through_ns"]
        ):
            reason = "calibration_expired"
        out.append(Sample(reason, center, total, aperture, growth, segments[i]))
    return out
