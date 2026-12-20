"""B14.24B. Adversarial checks of the paired validation audit and evidence ledger."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import pace24 as ref
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.pace23 import GRID
from clock_observer.pace24 import LENGTH, READY, WAIT, Trial, audit
from clock_observer.validation18 import Stream
from verification import pace24 as cli, pace_native24 as native, study20


class ArchivePlacement(unittest.TestCase):
    def test_output_cannot_modify_station_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            station = root / "station"
            station.mkdir()
            for ledger, target in (
                (root / "ledger", station / "workload.json"),
                (station / "new", root / "out.json"),
            ):
                argv = [
                    "test",
                    "--measure",
                    str(ledger),
                    "--output",
                    str(target),
                    "--baseline",
                    d,
                    "--previous",
                    d,
                    "--station",
                    *[str(station)] * 5,
                ]
                with (
                    patch("sys.argv", argv),
                    patch.object(cli.ca, "local", side_effect=lambda p: p),
                    patch.object(cli, "pins", side_effect=AssertionError),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(cli.main(), 2)
                self.assertFalse(target.exists() or ledger.exists())


class Design(unittest.TestCase):
    def test_old_recording_pins_are_not_a_general_replay_mode(self):
        current = cli.pins()
        files = dict(current["files"])
        binding = dict(sources=current, image="image", controls="controls")
        original = cli.recorded(binding, cli.FIRST)
        self.assertEqual(current["files"], files)
        self.assertEqual(
            {p for p in files if files[p] != original["sources"]["files"][p]},
            {"clock_observer/pace24.py", "verification/pace24.py"},
        )
        self.assertEqual(original["image"], binding["image"])
        self.assertIs(cli.recorded(binding, "0" * 64), binding)
        self.assertIs(cli.recorded(binding, None), binding)

    def test_reservation(self) -> None:
        n = 72042
        middle = n // 2 * GRID
        hour = Stream(0, n * GRID, (Event(middle + 10, Point(middle, middle, 0, 1)),))
        streams = {name: hour for name in study20.HOURS}
        start = 100 * GRID + LENGTH
        streams["short"] = Stream(
            0, 200 * GRID, tuple(Event(start + i, None) for i in range(4))
        )
        work = cli.schedule(streams)
        self.assertEqual(
            [t.policy for t in work.values()], [WAIT, READY, READY, WAIT] * 8
        )
        self.assertEqual(sum(t.count for t in work.values()), 7200)
        self.assertEqual(
            list(work)[4:12],
            [
                "long1-idle-3589-wait",
                "long1-idle-3589-ready",
                "long1-load-3585-ready",
                "long1-load-3585-wait",
                "long2-load-3585-wait",
                "long2-load-3585-ready",
                "long2-idle-3589-ready",
                "long2-idle-3589-wait",
            ],
        )
        self.assertEqual(work["long1-idle-3589-ready"].first + 21, 54053)
        self.assertEqual(work["extra-idle-3589-ready"].extra_id, 1)
        self.assertEqual(work["reset1-short-ready"].targets[30] + LENGTH, start)
        self.assertEqual(work["reset2-short-ready"].targets[30] + LENGTH, start + GRID)
        with self.assertRaises(ValueError):
            cli.schedule({name: hour for name in study20.HOURS})

    def test_invalid_injection_and_mode(self) -> None:
        base = cli.examples()["reset-equal"]
        for args in (
            dict(policy=True),
            dict(policy=2),
            dict(count=1201),
            dict(margin=0),
            dict(extra_id=2, extra_ticks=1),
            dict(extra_id=1, extra_ticks=1),
            dict(extra_ticks=1),
            dict(stall_ticks=1),
            dict(real=1),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                replace(base, **args)
        with self.assertRaises(ValueError):
            replace(cli.examples()["stale"], extra_id=2, extra_ticks=1)

    def test_signed_width_guard(self) -> None:
        for age, state in ((261, "wide"), (260, "ok")):
            # 51,000,000 + 100020*9478 + 40*261 = 999,000,000.
            x = 10_000_000
            p = Point(x - age - 9478, x - age, 0, 1)
            trial = Trial(Stream(0, 20_000_000, (Event(x, p),)), first=21, count=1)
            a, b = ref._decisions(trial, x, 1, [x], {1: x - age})
            self.assertEqual(a, b)
            self.assertEqual(a.state, state)


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class Integration(unittest.TestCase):
    def test_reset_prevents_delay_injection(self):
        # Bracket precedes both targets. Only the reset can remove support.
        point = Event(4500000, Point(400000, 400100, 40000, 1))
        with native.build() as exe:
            for policy in (WAIT, READY):
                for reset in (False, True):
                    events = (point, Event(4600000, None)) if reset else (point,)
                    trial = Trial(
                        Stream(0, 10000000, events),
                        first=2,
                        count=2,
                        extra_id=1,
                        extra_ticks=1,
                        policy=policy,
                    )
                    item = audit(trial, native.invoke(exe, trial.request()))
                    self.assertEqual(
                        item["injection_first_nominal_id"], None if reset else 2
                    )
                    self.assertEqual(
                        item["injection_next_credit"], None if reset else 3
                    )
                    self.assertEqual(
                        item["ticks"]["post_injection_frontier_lateness"]["n"],
                        0 if reset else 1,
                    )

    def test_reference_and_corruption(self) -> None:
        with native.build() as exe:
            cases = cli.controls(exe)
            self.assertEqual(cases["conflict-equal"]["ready"]["credited"], 0)
            self.assertEqual(cases["backlog"]["wait"]["late_ok"], [3, 4, 5, 6, 7])
            self.assertEqual(cases["pressure"]["ready"]["recovery_id"], 53)
            t = replace(cli.examples()["hole"], policy=READY)
            wire = native.invoke(exe, t.request())
            lines = wire.splitlines()
            self.assertEqual(lines[-2].split()[18], "5")
            for index in (
                1,
                2,
                3,
                4,
                5,
                6,
                7,
                8,
                9,
                10,
                11,
                13,
                14,
                15,
                16,
                17,
                18,
                19,
            ):
                tokens = lines[-2].split()
                tokens[index] = str(int(tokens[index]) + 1)
                changed = lines.copy()
                changed[-2] = " ".join(tokens)
                with self.subTest(index=index), self.assertRaises(ArithmeticError):
                    audit(t, "\n".join(changed) + "\n")
            for bad in (
                wire.replace("Q 2 ", "Q 1 "),
                wire.replace("Q 2 ", "Q 2 0"),
                wire.replace("P24 ", "P23 "),
                wire[:-1],
                wire + wire,
                wire.replace("S 1 1", "S 1 2"),
            ):
                with self.assertRaises(ArithmeticError):
                    audit(t, bad)
            with self.assertRaises(ArithmeticError):
                audit(replace(t, policy=WAIT), wire)

    @unittest.skipUnless(
        os.name == "nt", "private ledger requires a local Windows drive"
    )
    def test_ledger(self) -> None:
        base = cli.examples()["hole"]
        work = {"one-wait": base, "one-ready": replace(base, policy=READY)}
        with tempfile.TemporaryDirectory() as tmp, native.build() as exe:
            folder = Path(tmp) / "ledger"

            def run(digest: str | None, roster: dict[str, Trial] = work) -> dict:
                return cli.ledger(exe, folder, digest, {}, roster, lambda: None)

            report = run(None)
            self.assertEqual(report["pairs"]["one"]["gained"], [2])
            digest = report["manifest"]
            with patch.object(native, "invoke", side_effect=AssertionError):
                self.assertEqual(run(digest), report)
                with self.assertRaises(ValueError):
                    run(None)
                with self.assertRaises(ValueError):
                    run("0" * 64)
                with self.assertRaises(ValueError):
                    run(digest, dict(reversed(list(work.items()))))
                (folder / "one-wait.txt").write_bytes(b"drift")
                with self.assertRaises(ValueError):
                    run(digest)
