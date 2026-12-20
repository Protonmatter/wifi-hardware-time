"""Changes must preserve conditional intervals and continuous simultaneous coverage."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from clock_observer.capture import encode
from clock_observer.joint import combine
from clock_observer.model import Model, NS
from tests.test_joint_clock import fixture, fake_settle, simulated_session


def three():
    r, n, t = fixture()
    first = n.windows[0]
    second = replace(
        first,
        index=1,
        x_ns=first.x_ns + 10 * NS,
        o_ns=first.o_ns + 3,
        bound_lo_ns=first.o_ns - 30,
        bound_hi_ns=first.o_ns + 91,
    )
    third = replace(first, index=2, x_ns=first.x_ns + 20 * NS)
    return r, replace(n, end=36 * NS, windows=[first, second, third]), t


class Changes(unittest.TestCase):
    def test_exact_asymmetric_large_offsets_and_reversed_pair(self):
        r, n, t = three()
        result = combine(r, n, t, fake_settle)
        changes = result["changes"]
        self.assertEqual(changes["schema"], "wht/qpc-changes-v1")
        self.assertEqual(changes["usable"], 2)
        a, b, c = changes["rows"]
        self.assertEqual(a["reasons"], ["first"])
        self.assertEqual((b["from_index"], b["to_index"]), (0, 1))
        self.assertEqual(b["network"], {"low_ns": -5030, "high_ns": 4091, "estimate_ns": 3})
        self.assertEqual(c["network"], {"low_ns": -4091, "high_ns": 5030, "estimate_ns": -3})
        self.assertEqual(b["station"], {"low_ns": -100_000, "high_ns": 100_000})
        self.assertEqual(b["local"]["residual_fs"], 0)
        self.assertEqual(b["elapsed_ns"], 10 * NS)
        self.assertIsNone(result["utc_accuracy_ns"])
        self.assertFalse(result["campaign_pass"])

    def test_disallowed_middle_window_blocks_both_neighbors(self):
        for mutation in (
            dict(acquiring=True),
            dict(reacquiring=True),
            dict(invalidated="step"),
            dict(formed=False),
            dict(members=["x"]),
            dict(bound_lo_ns=None),
            dict(bound_hi_ns=0),
            dict(o_ns=True),
        ):
            with self.subTest(mutation=mutation):
                r, n, t = three()
                n.windows[1] = replace(n.windows[1], **mutation)
                report = combine(r, n, t, fake_settle)
                self.assertEqual(
                    report["windows"][1]["network"]["reacquiring"], mutation.get("reacquiring", False)
                )
                self.assertEqual(report["changes"]["usable"], 0)
                for row in report["changes"]["rows"][1:]:
                    self.assertTrue(row["reasons"])
                    self.assertNotIn("network", row)

    def test_unknown_link_and_nonadjacent_grids_do_not_create_shortcuts(self):
        r, n, t = three()
        a, b, c = n.windows
        for net in (
            replace(n, unknown={1}),
            replace(n, windows=[a, c]),
            replace(n, windows=[a, replace(b, x_ns=b.x_ns + 100), c]),
            replace(n, windows=[b, a]),
        ):
            self.assertEqual(combine(r, net, t, fake_settle)["changes"]["usable"], 0)

    def test_station_gap_strictly_between_settled_midpoints(self):
        r, n, t = three()
        gap = replace(t, samples=tuple(s for s in t.samples if s.sequence != 15))
        result = combine(r, n, gap, fake_settle)
        self.assertEqual(result["joint_windows"], 3)
        self.assertEqual(result["changes"]["usable"], 1)
        self.assertIn("station_gap", result["changes"]["rows"][1]["reasons"])
        self.assertFalse(result["changes"]["rows"][2]["reasons"])

    def test_power_loss_during_a_window(self):
        r, n, t = three()
        r.rows[80] = replace(r.rows[80], power="battery")
        model = Model()
        r.points[:] = [model.push(a) for a in r.rows]
        report = combine(r, n, t, fake_settle)
        self.assertEqual(report["joint_windows"], 2)
        self.assertEqual(report["changes"]["usable"], 0)

    def test_post_acquisition_changes_never_feed_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = []
            for name, adjustment in (("baseline", 10_000_000), ("slower", 10_000_010)):
                path = Path(tmp) / name
                path.mkdir()
                reports.append(combine(*simulated_session(path, adjustment, rounds=49), fake_settle))
            a, b = reports
            self.assertEqual(a["joint_windows"], 8)
            self.assertEqual(a["post_acquisition_joint"], 3)
            self.assertEqual(a["changes"]["usable"], 2)
            for left, right in zip(a["windows"], b["windows"], strict=True):
                for field in ("station", "network"):
                    self.assertEqual(encode(left[field]), encode(right[field]))
            for first, second in zip(a["changes"]["rows"][-2:], b["changes"]["rows"][-2:], strict=True):
                self.assertEqual(first["station"], second["station"])
                self.assertEqual(first["network"], second["network"])
                self.assertEqual(first["local"]["observed_fs"], second["local"]["observed_fs"])
                self.assertNotEqual(first["local"]["predicted_fs"], second["local"]["predicted_fs"])
