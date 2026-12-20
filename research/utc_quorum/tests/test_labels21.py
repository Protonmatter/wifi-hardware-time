"""Strict integer crossings, pointwise labels and short deadline oracles."""

from fractions import Fraction as F
from itertools import pairwise
import random
from unittest import TestCase

from clock_observer import labels21 as m
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream
from verification import labels21 as replay


def reference(
    anchors: tuple[m.Anchor, ...], x: int, method: str, j: int
) -> tuple[F, F] | None:
    """Direct in seconds and µs. Never use optimized ps polynomial coefficients."""
    pairs = []
    for p in anchors:
        offsets = [
            F((2 * x - t) * rate, 20_000_000)
            for t in (p.lo, p.hi)
            for rate in (999800, 1000200)
        ]
        pairs.append((p.word - j + min(offsets), p.word + 1 + j + max(offsets)))
    if method == "single":
        return min(pairs, key=lambda p: p[1] - p[0])
    if method in ("ordinary", "capped"):
        for a, b in pairwise(anchors):
            if not a.hi <= 2 * x <= b.lo:
                continue
            weights = [
                (b.word - a.word) * F(2 * x - i, k - i)
                for i in (a.lo, a.hi)
                for k in (b.lo, b.hi)
            ]
            d = F(b.lo - a.hi, 20_000_000)
            scale = (
                400 if method == "ordinary" or d <= F(1, 2) else 400 / d - 100 / (d * d)
            )
            area = F((2 * x - a.lo) * (b.hi - 2 * x), 20_000_000**2) * scale
            pairs.append(
                (
                    a.word + min(weights) - area - j,
                    a.word + max(weights) + area + j + 1,
                )
            )
    low = max(p[0] for p in pairs)
    high = min(p[1] for p in pairs)
    return (low, high) if low <= high else None


def contains(parts: list[m.Span], t: int) -> bool:
    return any(a <= t < b for a, b in parts)


class LabelTests(TestCase):
    def test_exact_vertex_and_affine(self) -> None:
        for a in (-5, -1, 0):
            for b in range(-8, 9):
                for c in (-8, -1, 0, 1, 7, 13):
                    for limit in (0, 1, 3):
                        spans = list(m._below((a, b, c, 3), limit, 0, 20))
                        actual = [x for lo, hi in spans for x in range(lo, hi)]
                        self.assertEqual(
                            actual,
                            [x for x in range(20) if a * x * x + b * x + c < 3 * limit],
                        )

    def test_direct_crossings(self) -> None:
        rng = random.Random(21)
        for i in range(18):
            base = 2**54 + i
            gap = rng.choice(
                (9_999_999, 10_000_000, 10_000_401, 20_000_000, 21_000_001)
            )
            targets = (base, base + gap, base + gap + 20_000_000)
            anchors = tuple(
                m.Anchor(
                    t - 201, t + 199, 2**54 + (t - base) // 20 + rng.randrange(500)
                )
                for t in targets
            )
            phase = (0, 5, 25)[i % 3]
            start, stop = base // 2 - 1000, targets[-1] // 2 + 1000
            runs = m.runs(anchors, start, stop, phase, m.LIMITS)
            for method, limits in runs.items():
                checks = {start, stop - 1, (start + stop) // 2}
                for a in anchors:
                    checks.update((a.lo // 2, a.hi // 2, (a.hi + 1) // 2))
                for parts in limits.values():
                    for lo, hi in parts:
                        checks.update((lo - 1, lo, hi - 1, hi))
                for x in sorted(checks):
                    if not start <= x < stop:
                        continue
                    p = reference(anchors, x, method, phase)
                    self.assertEqual(m.interval(anchors, x, method, phase), p)
                    self.assertEqual(contains(limits[0], x), p is None)
                    for r in m.LIMITS:
                        self.assertEqual(
                            contains(limits[r], x),
                            p is not None and p[1] - p[0] < 2 * r - 1,
                        )

    def test_short_reverse(self) -> None:
        # At 2 us spacing a minus 3 us displacement can reverse the word.
        anchors = (m.Anchor(0, 10, 8), m.Anchor(40, 50, 7))
        for x in range(5, 21):
            self.assertEqual(
                m.interval(anchors, x, "capped", 3), reference(anchors, x, "capped", 3)
            )

    def test_paths(self) -> None:
        # Triangular/trapezoidal residual, ±200 ppm cap, ±800 ppm/s slope.
        # QPC placement at the center, ±10 µs reported uncertainty, one
        # independent positive phase excursion permitted between anchors.
        for half in (F(1, 8), F(1, 4), F(1, 2)):
            end = int(half * 40_000_000)
            rows = (m.Anchor(0, 400, 0), m.Anchor(end, end + 400, end // 20))
            for i in range(21):
                t = i * half / 10
                d = min(t, 2 * half - t)
                h = min(half, F(1, 4))
                area = 800 * (d * h - d * d / 2 if d < h else h * h / 2)
                if half > h:
                    area = 200 * d - 400 * max(F(0), d - (half - h)) ** 2
                for sign in (-1, 1):
                    y = (
                        t * 1_000_000
                        + F(1, 2)
                        + sign * area
                        + int(0 < t < 2 * half) * 25
                    )
                    for method in m.METHODS:
                        label = m.interval(rows, 100 + int(t * m.HZ), method, 25)
                        assert label is not None
                        self.assertTrue(label[0] <= y <= label[1])

    def test_ties_conflicts_and_refusals(self) -> None:
        row = m.Anchor(0, 400, 0)
        at = 3_200_100
        spans = m.runs((row,), at - 4, at + 5, 25, (100,))
        for method in m.METHODS:
            self.assertEqual(spans[method][100], [(at - 4, at)])
            self.assertIsNone(m.interval((), at, method))
            self.assertIsNone(m.interval((row,), at, method, None))
        opposite = m.Anchor(10000, 10001, 5000)
        self.assertIsNone(m.interval((row, opposite), 500, "capped"))
        for method, data in m.runs((row, opposite), 0, 1000, 25, (100,)).items():
            if method != "single":
                self.assertEqual(data[0], [(0, 1000)])
                self.assertEqual(data[100], [])
        with self.assertRaises(ValueError):
            m.interval((row, row), 0, "single")
        with self.assertRaises(ValueError):
            m.Design(placement=10)
        with self.assertRaises(ValueError):
            m.Anchor(True, 3, 5)
        with self.assertRaises(ValueError):
            m.interval((row,), 0, "unknown")

    def test_short_schedule(self) -> None:
        stream = Stream(
            0,
            170,
            (
                Event(15, Point(3, 10, 0, 1)),
                Event(50, Point(27, 39, 3, 2)),
                Event(60, None),
                Event(84, Point(68, 71, 100, 5)),
                Event(122, Point(99, 118, 104, 7)),
            ),
        )
        for confirm in (False, True):
            for delay in (0, 7):
                for score in m.score(
                    stream,
                    m.Design(phase=0, delay=delay, confirm=confirm),
                    (0, 1, 15, 60, 169, 170, 171),
                    (2, 100),
                ):
                    lag = score["lag_ticks"]
                    ok = []
                    for x in range(170):
                        issue = x + lag
                        visible = []
                        for begin, end, records in (
                            (10, 60, ((15, 50, 6, 20, 0), (50, None, 54, 78, 3))),
                            (
                                71,
                                170,
                                ((84, 122, 136, 142, 100), (122, None, 198, 236, 104)),
                            ),
                        ):
                            if begin <= x and issue < end:
                                for q, nxt, lo, hi, word in records:
                                    done = nxt if confirm else q
                                    if done is not None and done + delay < issue:
                                        visible.append(m.Anchor(lo, hi, word))
                        ok.append(tuple(visible))
                    self.assertEqual(score["exposed"], sum(bool(a) for a in ok))
                    for method, thresholds in score["methods"].items():
                        points = [
                            reference(rows, t, method, 0) if rows else None
                            for t, rows in enumerate(ok)
                        ]
                        for radius, values in thresholds.items():
                            wins = [
                                t
                                for t, p in enumerate(points)
                                if p and p[1] - p[0] < 2 * int(radius) - 1
                            ]
                            self.assertEqual(values["credited"], len(wins))
                            self.assertEqual(
                                values["longest"],
                                max(b - a - 1 for a, b in pairwise([-1, *wins, 170])),
                            )

    def test_ttl_and_supersession(self) -> None:
        s = Stream(0, m.TTL + 6, (Event(11, Point(1, 8, 0, 1)),))
        score = m.score(s, lags=(0,))[0]
        self.assertEqual(score["exposed"], m.TTL + 1 - 12)
        self.assertEqual(score["unsupported"], 8 + 5)
        self.assertEqual(score["unverified"], 4)
        self.assertEqual(m.score(s, m.Design(confirm=True), lags=(0,))[0]["exposed"], 0)
        with self.assertRaises(ValueError):
            m.score(s, m.Design(True, 10))
        with self.assertRaises(ValueError):
            m.score(s, lags=(1, 1))
        with self.assertRaises(ValueError):
            m.score(s, limits=(0,))

    def test_generated(self) -> None:
        self.assertIn("steady", replay.controls())
        self.assertIn("docs/EXPERIMENT-B14.21.md", replay.pins())
