"""Check the exploratory trial order without running a timer."""

import unittest
from clock_observer.joint_replay import Event
from clock_observer.pace23 import GRID
from clock_observer.validation18 import Stream
from verification import interior23 as extension, study20


class InteriorTests(unittest.TestCase):
    def test_quartiles_no_selecting_for_a_label(self):
        n = 2003
        stream = Stream(13, 13 + (n - 1) * GRID + 1, (Event(13, None),))
        cases = extension.schedule(dict.fromkeys(study20.HOURS, stream))
        self.assertEqual(len(cases), 8)
        self.assertEqual(next(iter(cases)), "q1-idle-3589")
        self.assertEqual(
            [t.first for t in cases.values()],
            [501, 501, 1002, 1002, 1503, 1503, 1002, 1002],
        )
        for name in study20.HOURS:
            stall, ref = cases["stall-" + name], cases["q2-" + name]
            self.assertEqual(stall.targets, ref.targets)
            self.assertEqual(
                (stall.stall_id, stall.stall_ticks, ref.stall_id), (41, 6000000, 0)
            )
            self.assertEqual(len(stall.targets), 120)

    def test_short_stream_refused(self):
        with self.assertRaises(ValueError):
            extension.schedule(
                dict.fromkeys(study20.HOURS, Stream(0, 6 * GRID, (Event(5, None),)))
            )
