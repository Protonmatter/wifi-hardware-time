"""B13.3 local-only evidence controls. No device or workload calls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import reference_inventory as inventory, reference_trial as trial
from clock_observer.model import Observation, NS


class Fake:
    hz = 10**7

    def __init__(self):
        self.q = 500 * NS

    def now(self):
        self.q += 100
        return self.q

    def power(self):
        return "ac"

    def sleep(self, d):
        self.q += d

    def sample(self, i, n):
        self.assert_one = n
        q = self.now()
        self.q += 500
        return Observation(
            i,
            ((q, q + 100, 10**18 + q),),
            q + 200,
            q + 300,
            10**7,
            10**7,
            False,
            "ac",
            q,
            0,
            0,
        )


class Local(unittest.TestCase):
    def test_no_route_and_hint_only(self):
        p = dict(
            ethernet=0,
            up_ethernet=0,
            up_wifi=1,
            ports=0,
            receiver_hints=0,
            w32time="Running",
        )
        r = inventory.assess(p, 10**7, "ac")
        self.assertFalse(r["ethernet_candidate"])
        self.assertIsNone(r["utc_error_ns"])
        r = inventory.assess(
            dict(p, ethernet=1, up_ethernet=1, receiver_hints=1), 10**7, "ac"
        )
        self.assertTrue(r["ethernet_candidate"])
        self.assertFalse(r["physically_verified"])
        for a in (dict(p, up_ethernet=1), dict(p, ports=True)):
            with self.assertRaises(ValueError):
                inventory.assess(a, 10**7, "ac")

    def test_single_event_and_scheduled_miss(self):
        fake = Fake()
        packet = trial.period(fake, "f" * 32, 1)
        self.assertEqual(len(packet["events"]), 260)
        self.assertEqual(fake.assert_one, 1)
        self.assertEqual(len(packet["updates"]), 45)
        self.assertFalse(packet["updates"][38]["rows"])
        self.assertEqual(packet["events"][120]["caller"]["check"], "stale")
        self.assertEqual(packet["events"][140]["caller"]["check"], "ok")
        self.assertEqual(
            packet["events"][0]["event"]["lo"],
            packet["events"][0]["windows"]["reads"][0][0],
        )
        self.assertEqual(packet["plan"]["kind"], "local")

    def test_refuse_unavailable_ac_and_reuse(self):
        with TemporaryDirectory() as d:
            with patch.object(trial, "Windows") as w:
                w.return_value.power.return_value = "unknown"
                target = Path(d) / "local"
                with self.assertRaises(trial.Hold):
                    trial.collect(target)
                self.assertFalse(target.exists())
                w.return_value.power.return_value = "ac"
                with self.assertRaises(FileExistsError):
                    trial.collect(Path(d))
