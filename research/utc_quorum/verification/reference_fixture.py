"""Deterministic B13.3 hardware and clock rehearsal. No system clock calls."""

from __future__ import annotations

from fractions import Fraction as F

from clock_observer import reference
from clock_observer.capture import encode, sha
from clock_observer.model import Observation, NS
from verification import application_fixture as sim, reference_trial as trial

BASE = 1_800_000_000 * NS


class Synthetic:
    hz = trial.HZ

    def __init__(self) -> None:
        self.q = 500 * NS

    def power(self) -> str:
        return "ac"

    def now(self) -> int:
        self.q += 100
        return self.q

    def sleep(self, delay: int) -> None:
        self.q += delay

    def sample(self, slot: int, count: int) -> Observation:
        a = self.now()
        self.q += 2000
        wall = 100 * round(F(sim.truth(a + 200) + 80_000, 100))
        return Observation(
            slot,
            ((a, a + 400, wall),),
            a + 500,
            a + 1100,
            10**7,
            10_000_200,
            False,
            "ac",
            a,
            0,
            50,
        )


def edge(utc: int, received: int) -> dict:
    return dict(
        utc=utc, tick=utc - BASE, received=received, lock=True, step=False, leap="clear"
    )


def frozen() -> tuple[bytes, bytes]:
    # The forecast producer has no parameter for the future reference trajectory.
    data = trial.period(Synthetic(), "test-series", 1)  # type: ignore[arg-type]
    p = data["plan"]
    p.update(kind="synthetic", boot="test-boot", path="wifi-example")
    anchor = p["start"]
    origin = sim.truth(anchor) // NS * NS
    cal = dict(
        schema=reference.SCHEMA,
        kind="synthetic",
        run="training",
        boot=p["boot"],
        epoch=p["epoch"],
        hz=p["hz"],
        layer=p["layer"],
        counter="latch-example",
        path="ethernet-example",
        source="independent-gnss",
        aliases=["spare-reference-name"],
        source_class="GNSS",
        stratum=1,
        pps=True,
        transport="Ethernet",
        independent=True,
        pulses=[edge(origin - j * NS, anchor - j * NS) for j in range(5, 0, -1)],
        from_ns=origin,
        through_ns=origin + 80 * NS,
        rate_ppb=1000,
        terms={
            k: dict(residual_bias_ns=0, radius_ns=cost)
            for k, cost in zip(reference.FIXED, (20000, 15000, 5000), strict=True)
        },
    )
    p["calibration_sha256"] = sha(encode(cal))
    for slot, obs in enumerate(data["events"]):
        e = obs["event"]
        e["boot"] = p["boot"]
        stamp = e["lo"] + 200
        obs["station"] = dict(
            event=e,
            clock="test-radio",
            epoch=1,
            sequence=slot + 1,
            lo=stamp - 100,
            hi=stamp + 100,
            tsf_us=round(F(stamp * 999957, 10**9)),
            available=stamp + 50000,
        )
    return encode(cal), encode(data)


def attach(predictions: bytes, ppm: int = 20, shift: int = 0) -> bytes:
    import json

    d = json.loads(predictions)
    p = d["plan"]
    if p["kind"] != "synthetic":
        raise ValueError("synthetic rehearsal only")
    anchor = p["start"]
    start = sim.truth(anchor) + shift

    def truth(q: int) -> int:
        return start + (q - anchor) + round(F((q - anchor) * ppm, 10**6))

    origin = start // NS * NS
    edges = []
    for i in range(68):
        value = origin + i * NS
        received = anchor + round(F((value - start) * 10**6, 10**6 + ppm)) + 500_000
        edges.append(edge(value, received))
    rows = []
    for obs in d["events"]:
        e = obs["event"]
        a, b = e["lo"] - 10_000, e["hi"] + 10_000
        i = (truth(a) - origin) // NS
        rows.append(
            dict(
                event=e,
                pulse=i,
                before=[a // 100 - 1, truth(a) - BASE, a // 100 + 1],
                after=[b // 100 - 1, truth(b) - BASE, b // 100 + 1],
                available=edges[i + 1]["received"] + 500000,
            )
        )
    return encode(
        dict(
            schema=reference.SCHEMA,
            kind="synthetic",
            run=p["run"],
            counter="latch-example",
            path="ethernet-example",
            source="independent-gnss",
            predictions_sha256=sha(predictions),
            calibration_sha256=p["calibration_sha256"],
            pulses=edges,
            rows=rows,
        )
    )
