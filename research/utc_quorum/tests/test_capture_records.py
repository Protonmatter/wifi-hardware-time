"""Diagnostic transport, source semantics, counter collisions and ownership."""

from copy import deepcopy
from dataclasses import replace
import unittest

from clock_observer import capture_records as cr


def triple(t, soc=8, tsf=55):
    return [
        dict(
            kind="report",
            raw_timestamp=t,
            vdev=0,
            tsf_low=tsf & 0xFFFFFFFF,
            tsf_high=tsf >> 32,
            tsf_raw=tsf,
        ),
        dict(kind="soc_timer", raw_timestamp=t + 1, g_tsf_raw=0, soc_timer_raw=soc),
        dict(
            kind="delay",
            raw_timestamp=t + 2,
            vdev=0,
            tsf_delay_raw=(tsf - soc) & 0xFFFFFFFF,
        ),
    ]


def copies(raw):
    return [dict(r, received_qpc=r["raw_timestamp"] + 20) for r in raw]


def sample():
    return cr.Claim(
        profile="solicited",
        identity="epoch-1",
        timer=0,
        valid=True,
        schema=True,
        kind="station-counter",
        mapping=True,
        owned=True,
        continuous=True,
        new_capture=True,
        token=44,
        echo=44,
        exclusive=False,
        frame=None,
        tsf=(1001, 1005),
        soc=(1002, 1006),
        request=1000,
        ready=1010,
        same_event=True,
        calibrated=True,
    )


class Records(unittest.TestCase):
    def test_unscheduled_against_nearest_assigned_neighbors(self):
        raw = (
            triple(10, 100, 100)
            + triple(20, 1_000_100, 1_040_100)
            + triple(30, 1_500_100, 1_500_100)
            + triple(40, 2_000_100, 2_000_100)
        )
        groups = cr.parse(raw, copies(raw))[1]
        counts = cr.contexts(groups, {10, 40})
        self.assertEqual(counts["high_then_low"], 1)
        self.assertEqual(counts["compatible"], 1)
        self.assertEqual(counts["scheduled_neighbors_inconsistent"], 0)
        self.assertEqual(cr.contexts(groups, {20, 30})["unbracketed"], 2)

    def test_cross_copy_substitution_with_identical_low_bits(self):
        raw = triple(10)
        spoof = triple(10, soc=8 + 2**32)
        with self.assertRaises(ValueError):
            cr.parse(raw, copies(spoof))

    def test_both_copies_are_required_and_byte_agreement_is_typed(self):
        raw = [dict(kind="command", raw_timestamp=12, vdev=0, action=4), *triple(15)]
        commands, groups = cr.parse(raw, copies(raw))
        self.assertEqual(len(commands), 1)
        self.assertEqual(groups[0].tsf, 55)
        self.assertEqual(groups[0].received, 35)
        for i, key, value in (
            (1, "tsf_high", 1),
            (2, "soc_timer_raw", 9),
            (3, "vdev", 1),
            (0, "action", 3),
            (0, "raw_timestamp", True),
            (2, "raw_timestamp", 14),
            (3, "tsf_delay_raw", False),
            (2, "g_tsf_raw", False),
        ):
            bad = deepcopy(raw)
            bad[i][key] = value
            with self.assertRaises(ValueError):
                cr.parse(bad, copies(bad))
        for i, key, value in (
            (1, "tsf_low", 52),
            (1, "vdev", False),
            (3, "received_qpc", 16),
        ):
            live = copies(raw)
            live[i][key] = value
            with self.assertRaises(ValueError):
                cr.parse(raw, live)

    def test_partial_reordered_and_duplicate_groups(self):
        a = triple(100)
        for bad in (a[:-1], a[1:], a + a, [a[0], a[2], a[1]]):
            with self.assertRaises(ValueError):
                cr.parse(bad, copies(bad))

    def test_modulo_is_not_a_pair_identifier(self):
        a = triple(30)
        b = triple(70, soc=8 + 2**32, tsf=55)
        self.assertEqual(a[2]["tsf_delay_raw"], b[2]["tsf_delay_raw"])
        self.assertNotEqual(
            cr.parse(a, copies(a))[1][0].soc, cr.parse(b, copies(b))[1][0].soc
        )

    def test_clock_id_zero_only_with_validity(self):
        v = sample()
        self.assertEqual(cr.missing(v), [])
        for key in (
            "valid",
            "schema",
            "mapping",
            "new_capture",
            "owned",
            "continuous",
            "same_event",
            "calibrated",
        ):
            for invalid in (False, 1, None):
                self.assertTrue(
                    cr.missing(replace(v, **{key: invalid})), (key, invalid)
                )
        for name, val in (
            ("timer", False),
            ("identity", ""),
            ("kind", "beacon"),
            ("profile", "other"),
            ("echo", 43),
            ("tsf", (1000, 1004)),
            ("soc", (999, 1001)),
            ("ready", 1006),
            ("tsf", (1002, 1003, 1004)),
            ("soc", (True, 1002)),
        ):
            self.assertTrue(cr.missing(replace(v, **{name: val})), (name, val))

    def test_autonomous_event_is_not_a_reply(self):
        v = replace(
            sample(),
            profile="autonomous",
            request=None,
            frame="edge-42",
            token=None,
            echo=None,
        )
        self.assertEqual(cr.missing(v), [])
        self.assertTrue(cr.missing(replace(v, frame=None)))
        self.assertTrue(cr.missing(replace(v, request=1000)))
        self.assertTrue(cr.missing(replace(v, echo=3)))
        x = replace(sample(), token=None, echo=None, exclusive=True)
        self.assertEqual(cr.missing(x), [])
        self.assertTrue(cr.missing(replace(x, echo=55)))
