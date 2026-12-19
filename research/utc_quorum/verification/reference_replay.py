"""Reconstruct the B13.3 application lane before reading held-out observations."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, replace
from fractions import Fraction
from pathlib import Path

from clock_observer import application as app, stability
from clock_observer.application import number, require
from clock_observer.capture import encode, sha
from clock_observer.consumer_report import stats
from clock_observer.model import Model, NS, Observation
from clock_observer.placement_evidence import _bytes
from clock_observer.provider_report import worker
from clock_observer.qualification import Event
from clock_observer.witness import fields, identifier, canonical
from verification import application_fixture as sim, application_report as b12
from verification import native_application_trial as b13, reference_trial as t


def verify_plan(p: dict) -> None:
    fields(p, set(t.plan("a" * 32, 1, NS)))
    require(
        p["schema"] == t.VERSION
        and p["kind"] in ("local", "synthetic", "external")
        and all(identifier(p[k]) for k in ("run", "boot", "path", "layer", "label"))
        and p["layer"] == "qpc-wall-bracket"
        and number(p["hz"])
        and p["hz"] == t.HZ
        and number(p["epoch"])
        and p["epoch"] > 0
        and number(p["start"])
        and p["start"] % 100 == 0
        and number(p["slots"])
        and 4 <= p["slots"] <= 3600,
        "plan fields",
    )
    require(
        type(p["roster"]) is dict and all(identifier(k) for k in p["roster"]), "roster"
    )
    fields(p["roles"], {"voters", "rate", "tuning", "controller"})
    for names in p["roles"].values():
        require(
            type(names) is list
            and 1 <= len(names) <= 128
            and all(identifier(k) for k in names)
            and len(set(v.casefold() for v in names)) == len(names),
            "invalid roles",
        )
    require(
        set(p["roles"]["voters"]) == set(p["roster"])
        and set(p["roles"]["rate"]) == set(p["roster"]),
        "hidden inputs",
    )
    if p["kind"] == "external":
        require(
            not any(
                name.endswith((".example", ".invalid", ".test", ".localhost"))
                or name in sim.ROSTER
                for name in p["roster"]
            )
            and not set(p["roster"].values()).intersection(sim.ROSTER.values()),
            "fixture as external",
        )
    else:
        require(p["roster"] == sim.ROSTER, "changed virtual sources")


def checked_updates(
    p: dict, updates: list, end: int
) -> list[tuple[app.Snapshot, int, int]]:
    require(type(updates) is list and 1 <= len(updates) <= 4096, "update count")
    clock = app.Clock(t.domain(p), p["roster"])
    pubs: list[tuple[app.Snapshot, int, int]] = []
    generated = p["kind"] != "external"
    if generated:
        require(
            len(updates) == sim.WARM + t.SLOTS // 20 and p["slots"] == t.SLOTS,
            "changed fixture length",
        )
    for k, u in enumerate(updates):
        fields(u, {"index", "cut", "rows", "published", "visible"})
        cut = u["cut"]
        require(
            number(u["index"])
            and u["index"] == k
            and number(cut)
            and cut <= end
            and type(u["rows"]) is list
            and len(u["rows"]) <= 12,
            "cohort",
        )
        rows = tuple(app.Exchange(**raw) for raw in u["rows"])
        require(
            encode([asdict(r) for r in rows]) == encode(u["rows"]),
            "incomplete exchange",
        )
        if generated:
            j = k - sim.WARM
            require(
                cut == p["start"] + j * sim.INTERVAL
                and rows == (() if j == 6 else sim.packets(k, cut))
                and (u["published"] is None) == (j < 0),
                "fixture input or chronology",
            )
        elif len(rows) == len(sim.ROSTER):
            # Changing host and address labels must not promote our generated
            # packet population to an external recording.
            def signature(
                values: tuple[app.Exchange, ...],
            ) -> list[tuple[int, int, int, int]]:
                return sorted((e.q1, e.q4, e.t2, e.t3) for e in values)

            require(
                signature(rows) != signature(sim.packets(k, cut)),
                "generated exchange pattern",
            )
        s = clock.advance(clock.domain, k, cut, rows)
        pub, visible = u["published"], u["visible"]
        if pub is None:
            require(
                not pubs and visible is None and cut < p["start"], "missing publication"
            )
        else:
            require(
                number(pub)
                and number(visible)
                and cut <= pub <= visible <= end
                and pub % 100 == visible % 100 == 0
                and (not pubs or pubs[-1][2] < pub),
                "publication chronology",
            )
            pubs.append((s, pub, visible))
    require(bool(pubs), "unpublished recording")
    return pubs


def check_station(obs: dict, previous: dict | None) -> dict | None:
    radio = obs["station"]
    if radio is None:
        return None
    keys = {"sequence", "lo", "hi", "tsf_us", "available", "epoch"}
    fields(radio, keys | {"event", "clock"})
    require(
        all(number(radio[k]) for k in keys)
        and radio["epoch"] > 0
        and identifier(radio["clock"])
        and encode(obs["event"]) == encode(radio["event"])
        and 0 < radio["lo"] <= radio["hi"] < radio["available"]
        and radio["sequence"] > 0
        and (
            previous is None
            or (
                previous["hi"] < radio["lo"]
                and previous["clock"] == radio["clock"]
                and (
                    previous["epoch"] < radio["epoch"]
                    or (
                        previous["epoch"] == radio["epoch"]
                        and previous["sequence"] < radio["sequence"]
                        and previous["tsf_us"] < radio["tsf_us"]
                    )
                )
            )
        ),
        "station association",
    )
    return radio


def release(raw: dict, board: app.Board, row: Observation) -> Event:
    c = raw["caller"]
    lo = row.best[0]
    begin, returned, validated = (c[k] for k in ("begin", "returned", "validated"))
    require(
        all(number(q) and q % 100 == 0 for q in (begin, returned, validated))
        and row.available <= begin <= returned <= validated,
        "caller interval",
    )
    reply = board.lookup(board.domain, lo)
    status = board.validate(reply, returned)
    if (
        status == "ok"
        and reply.publication
        and validated >= reply.publication.snapshot.expiry
    ):
        status = "expired"
    expected = b13.record("python", (begin, returned, validated, status, reply))
    if encode(expected) != encode(c):
        raise ArithmeticError("application prediction or validation disagrees")
    if (
        reply.value is not None
        and reply.publication
        and board.domain.kind == "synthetic"
    ):
        anchor = reply.publication.snapshot.anchor
        value, radius, guard, valid = b12.fixture_oracle(anchor, lo - anchor)
        if not valid or (value, radius, guard) != (
            reply.value.utc,
            reply.value.radius,
            reply.value.guard,
        ):
            raise ArithmeticError("independent fixture disagreement")
    return Event(row, reply, status, raw["station"])


def replay(data: dict) -> tuple[list[Event | None], dict]:
    fields(data, {"plan", "events", "updates", "end"})
    p = data["plan"]
    verify_plan(p)
    end = data["end"]
    require(
        number(end)
        and p["start"] + p["slots"] * t.STEP
        <= end
        <= p["start"] + p["slots"] * t.STEP + 5 * NS
        and type(data["events"]) is list
        and len(data["events"]) == p["slots"],
        "schedule",
    )
    pubs = checked_updates(p, data["updates"], end)
    board = app.Board(t.domain(p))
    model = Model()
    index = 0
    last = p["start"]
    events: list[Event | None] = []
    rows = []
    labels: list[int] = []
    previous = None
    for slot, obs in enumerate(data["events"]):
        if obs is None:
            events.append(None)
            continue
        fields(obs, {"event", "windows", "station", "caller"})
        raw = obs["windows"]
        row = Observation(**{**raw, "reads": tuple(tuple(r) for r in raw["reads"])})
        row.validate()
        require(len(row.reads) == 1 and row.slot == slot, "wall slot")
        a, b, wall = row.best
        due = p["start"] + slot * t.STEP
        require(
            encode(t.event(p, slot, a, b)) == encode(obs["event"])
            and due + t.FIRST <= a < due + t.STEP
            and last <= a
            and wall > 0
            and all(q % 100 == 0 for q in (a, b, wall, row.available, row.begin)),
            "clock, epoch or bracket mismatch",
        )
        while index < len(pubs) and pubs[index][2] <= a:
            s, pub, visible = pubs[index]
            require(not events or pub >= last, "concurrent publisher")
            board.publish(s, iter((pub, visible)).__next__)
            index += 1
        current = release(obs, board, row)
        # A prior-only diagnostic. No interpolation from the current wall.
        prev = events[-1] if events else None
        if (
            prev
            and labels[-1]
            and prev.wall.available <= a < prev.q + NS
            and prev.wall.power == row.power
        ):
            forecast = prev.wall.best[2] + round(
                prev.wall.ratio * Fraction(2 * a - prev.wall.q2, 2)
            )
            current = replace(current, forecast=forecast)
        last = obs["caller"]["validated"]
        require(
            last <= end and (index == len(pubs) or pubs[index][1] > last),
            "update overlaps caller",
        )
        radio = check_station(obs, previous)
        if radio:
            previous = radio
        pt = model.push(row)
        rows.append(row)
        labels.append(pt.epoch if pt.state != "invalid" else 0)
        events.append(current)
    require(bool(rows), "missing full period")
    trace = stability.Trace(rows, labels)
    disposition = Counter(e.status if e else "missing" for e in events)
    local = dict(
        label=p["label"],
        planned=len(events),
        observed=len(rows),
        outcomes=dict(disposition),
        clock_segments=len(set(trace.segment) - {0}),
        late_returns=sum(
            obs is not None
            and obs["caller"]["validated"] >= p["start"] + (i + 1) * t.STEP
            for i, obs in enumerate(data["events"])
        ),
        adjustment_forecasts=sum(
            e is not None and e.forecast is not None for e in events
        ),
        adjustment_usable=sum(bool(k) for k in labels),
        adjustment_sufficient=sum(bool(k) for k in labels) * 100 >= 95 * p["slots"],
        on_ac=sum(r.power == "ac" for r in rows),
        wall_width_ns=stats([r.best[1] - r.best[0] for r in rows]),
        cpu_permille=stats(
            [r.cpu_permille for r in rows if r.cpu_permille is not None]
        ),
        adjustment_rates=len(
            {
                r.ratio
                for r in rows
                if r.nominal and r.adjusted and not r.error and not r.disabled
            }
        ),
        adjustment_delay_ns=stats([r.available - r.best[0] for r in rows]),
        station_observations=sum(
            e is not None and e.station is not None for e in events
        ),
        scales=[
            stability.local_scale(trace, t.STEP, p["slots"], ms)
            for ms in (1000, 5000, 10000, 30000, 60000)
        ],
    )
    return events, local


def local_report(folder: Path) -> dict:
    header = _bytes(folder / "trial.json")
    p = canonical(header)
    require(header == encode(t.design(p["run"])), "changed trial or source")
    seal = _bytes(folder / "complete.json")
    done = canonical(seal)
    fields(done, {"schema", "trial_sha256", "periods"})
    require(
        done["schema"] == t.VERSION
        and done["trial_sha256"] == sha(header)
        and len(done["periods"]) == len(t.LABELS),
        "wrong receipt",
    )
    outputs = []
    previous = 0
    for i, r in enumerate(done["periods"], 1):
        fields(r, {"worker", "sha256"})
        raw = _bytes(folder / f"period-{i}.json", 4_000_000)
        require(sha(raw) == r["sha256"], "period hash")
        data = canonical(raw)
        start = data["plan"]["start"]
        require(
            encode(data["plan"]) == encode(t.plan(p["run"], i, start)),
            "wrong local plan",
        )
        left, right = worker(
            dict(
                label="loaded" if i == 2 else "idle",
                worker=r["worker"],
                start=start,
                end=data["end"],
            )
        )
        require(previous < left < right, "period overlap")
        previous = right
        events, summary = replay(data)
        require(
            not summary["station_observations"]
            and summary["on_ac"] == summary["observed"],
            "wrong local evidence",
        )
        summary["missed_refresh"] = [
            item.status if item else "missing" for item in (events[120], events[140])
        ]
        outputs.append(summary)
    return dict(
        schema="wht/local-reference-report-v1",
        kind="local",
        application_inputs="synthetic",
        seal=sha(seal),
        periods=outputs,
        sufficient=all(
            v["observed"] * 100 >= 95 * t.SLOTS
            and v["adjustment_sufficient"]
            and not v["late_returns"]
            and v["missed_refresh"] == ["stale", "ok"]
            for v in outputs
        ),
        independent_events=0,
        utc_error_ns=None,
        calibrated_rate_ppm=None,
        campaign_pass=False,
    )
