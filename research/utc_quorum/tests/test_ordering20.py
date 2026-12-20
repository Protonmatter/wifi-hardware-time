"""Keep QPC ties out of the decision even with a successful generation check."""

from dataclasses import replace
import unittest
from verification.ordering20 import rescore
from tests.test_stream20 import small, sample, run_wire
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream


def aligned() -> list[str]:
    body = sample()
    for i in (2, 3):
        row = body[i].split(" ")
        for j in range(4, 10):
            row[j] = str(int(row[j]) // 100 * 100 + 100)
        body[i] = " ".join(row)
    return body


class Tests(unittest.TestCase):
    def test_current_and_adjacent_tick(self):
        for visible, total in [(60000, 2), (59900, 2), (59800, 3)]:
            b = aligned()
            b[0] = b[0].replace("53000 54000", f"{visible} 60000")
            data = run_wire(b)
            self.assertEqual(data["credited"], 3)
            strict = rescore(small(), "\n".join(b) + "\n", data)
            self.assertEqual(strict["credited"], total)
            self.assertEqual(strict["withheld"], 3 - total)

    def test_grid_and_digest(self):
        raw = "\n".join(sample()) + "\n"
        obj = run_wire(sample())
        for data in (obj, {**obj, "digest": "wrong"}):
            with self.assertRaises(ValueError):
                rescore(small(), raw, data)

    def test_invalidation_one_tick_after_use(self):
        # 100 ns grid. At 1x a generation due just one tick later than the
        # after-mark is already obsolete under the nominal +1 tick guard.
        b = aligned()
        b.insert(1, "P 2 60500 60500 60500 60600 60700 60800 0 revoked")
        for k in (3, 4):
            b[k] = b[k].partition(" ok ")[0] + " revoked 0 0 0 0 0 0"
        j = small()
        j = replace(
            j, stream=Stream(0, j.stream.end, j.stream.events + (Event(605, None),))
        )
        data = run_wire(b, j)
        self.assertEqual(data["nominal_obsolete"], 1)
        self.assertEqual(rescore(j, "\n".join(b) + "\n", data)["credited"], 0)
