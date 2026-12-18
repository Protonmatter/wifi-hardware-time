"""Counterexample controls for late phases, forged contention and sealed data."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clock_observer.capture import encode, sha
from clock_observer.model import NS
from clock_observer.power import epochs
from tests.test_power_watch import power
from verification import (
    application_report as r,
    application_trial as t,
    application_fixture as sim,
)


def fake_period(path, change=None):
    item = t.design("1" * 32)["runs"][0]
    start = 400 * NS
    updates = []
    calls = []
    for k in range(t.CYCLES):
        cut = start + k * t.STEP
        updates.append(
            dict(
                index=k,
                generation=sim.WARM + k + 1,
                start=cut,
                published=cut + 100,
                visible=cut + 200,
                after=cut + 300,
                status="tracking",
                expiry=cut + 2274780001,
            )
        )
        for phase in t.PHASES:
            event = cut + phase * 10**6
            first = t.first(1, k, phase)
            begin = event + 500
            a = event + 100 if first == "windows" else begin + 2000
            utc, radius, guard, ok = r.fixture_oracle(cut, event - cut)
            state = "tracking" if ok else "stale"
            d = dict(
                event=event,
                first=first,
                begin=begin,
                returned=begin + 1000,
                validated=begin + 1500,
                state=state,
                check="ok" if ok else "stale",
                windows=[a, NS, a + 100],
                generation=sim.WARM + k + 1,
                utc=utc if ok else None,
                radius=radius if ok else None,
                guard=guard if ok else None,
            )
            calls.append(dict(cycle=k, phase=phase, observation=d))
    if change:
        change(calls, updates)

    def save(name, rows):
        raw = b"".join(encode(x) for x in rows)
        (path / name).write_bytes(raw)
        return sha(raw)

    receipt = dict(
        **item,
        start=start,
        end=start + t.CYCLES * t.STEP,
        worker=None,
        updates=save("updates.jsonl", updates),
        calls=save("calls.jsonl", calls),
    )
    samples = [power(k, start - NS) for k in range(500)]
    return r.validate_period(path, item, receipt, samples, epochs(samples))


class Service(unittest.TestCase):
    def test_later_writer_cannot_explain_lookup_contention(self):
        def fail_first(calls, updates):
            d = calls[0]["observation"]
            d.update(
                state="busy",
                check="busy",
                generation=None,
                utc=None,
                radius=None,
                guard=None,
            )
            d["validated"] = updates[1]["start"]
            d["windows"] = [d["event"], NS, d["event"]]
            d["first"] = "windows"

        from unittest.mock import patch

        with (
            TemporaryDirectory() as tmp,
            patch.object(t, "first", return_value="windows"),
        ):
            with self.assertRaisesRegex(ValueError, "contention"):
                fake_period(Path(tmp), fail_first)

    def test_control_and_denominators(self):
        with TemporaryDirectory() as tmp:
            rows = fake_period(Path(tmp))
            out = r.group(rows)
            self.assertEqual(
                (out["planned"], out["covered"], out["accepted"]), (192, 192, 120)
            )
            self.assertEqual(out["outcomes"], {"ok": 120, "stale": 72})
            self.assertTrue(out["cost"])
            self.assertTrue(out["coverage"])

    def test_negative(self):
        changes = [
            lambda c, u: c[0]["observation"].update(utc=1),
            lambda c, u: c[0]["observation"].update(
                state="busy",
                check="busy",
                generation=None,
                utc=None,
                radius=None,
                guard=None,
            ),
            lambda c, u: c[0]["observation"].update(generation=False),
            lambda c, u: c[0]["observation"].update(first="other"),
            lambda c, u: c[0]["observation"].update(validated=1),
            lambda c, u: u[3].update(expiry=u[3]["expiry"] + 1),
            lambda c, u: u[2].update(visible=u[2]["start"] - 100),
            lambda c, u: c.pop(),
        ]
        for i, fn in enumerate(changes):
            with (
                self.subTest(i=i),
                TemporaryDirectory() as tmp,
                self.assertRaises(ValueError),
            ):
                fake_period(Path(tmp), fn)

    def test_late_is_visible_and_uncovered(self):
        def late(calls, updates):
            d = calls[0]["observation"]
            delay = 225_000_000
            for k in ("event", "begin", "returned", "validated"):
                d[k] += delay
            d["windows"][0] += delay
            d["windows"][2] += delay
            d["utc"], d["radius"], d["guard"], _ = r.fixture_oracle(
                updates[0]["start"], 250_000_000
            )
            calls[1]["observation"] = None

        with TemporaryDirectory() as tmp:
            out = r.group(fake_period(Path(tmp), late))
            self.assertEqual(out["late_entry"], 1)
            self.assertEqual(out["covered"], 190)
            self.assertEqual(out["all_returns"]["n"], 119)
            self.assertEqual(out["accepted"], 118)
