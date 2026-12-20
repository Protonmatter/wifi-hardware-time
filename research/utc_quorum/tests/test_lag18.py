"""Independent rational projection and receipt-time adversarial cases for A5."""

from dataclasses import replace
from fractions import Fraction as F
from unittest import TestCase
from unittest.mock import patch

from clock_observer import lag18 as lag
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event, windows

SECOND = 10_000_380
END = 60_000_000


def event(i: int, delta: int = 0) -> Event:
    t = i * SECOND
    return Event(t + 100, Point(t, t + 10, i * 1_000_038 + delta, i * 1_000_000))


def replay(
    events: list[Event], ready: list[int] | None = None, jump: int = 25
) -> lag._Replay:
    if ready is None:
        ready = [v.q for v in events]
    return lag._Replay(events, ready, windows(0, END, events), jump)


def oracle(a: Point, b: Point, t: int, jump: int) -> tuple[F, F]:
    # Enumerate intersections of the six boundary lines in microseconds.
    # Take extrema of BOTH projections separately before intersecting.
    ds = b.soc - a.soc
    d = [F((ds - 1) * 1000037, 10**6), F((ds + 1) * 1000039, 10**6)]
    left, right = [F(a.lo, 10), F(a.hi, 10)], [F(b.lo, 10), F(b.hi, 10)]
    vertices = [(x, y) for x in left for y in right]
    vertices += [(x, x + s) for x in left for s in d]
    vertices += [(y - s, y) for y in right for s in d]
    forward: list[F] = []
    backward: list[F] = []
    for x, y in vertices:
        if (
            left[0] <= x <= left[1]
            and right[0] <= y <= right[1]
            and d[0] <= y - x <= d[1]
        ):
            for r in [F(4999, 5000), F(5001, 5000)]:
                for edge in (-jump, 1 + jump):
                    forward.append(a.tsf + edge + r * (F(t, 10) - x))
                    backward.append(b.tsf + edge + r * (F(t, 10) - y))
    return max(min(forward), min(backward)), min(max(forward), max(backward))


class LagTests(TestCase):
    def test_rational_vertices(self) -> None:
        for left, right in [(0, 999), (1000, 3), (601, 1077), (0, 0)]:
            for offset in [-100, 0, 11, 144]:
                base = 2**63
                a = Point(base - left, base + left, base, base)
                b = Point(
                    base + SECOND - right,
                    base + SECOND + right,
                    base + 1_000_038 + offset,
                    base + 1_000_000,
                )
                for t in (a.hi, base + SECOND // 2, b.lo):
                    for jump in (0, 25):
                        low, high = oracle(a, b, t, jump)
                        self.assertEqual(
                            lag._interval(a, b, t, jump), (low * 10**12, high * 10**12)
                        )

    def test_no_extrapolation_or_empty_intersection(self) -> None:
        a = Point(0, 10, 0, 0)
        b = Point(SECOND, SECOND + 1, 1_000_038, 1_000_000)
        for t in (9, SECOND + 1):
            self.assertIsNone(lag._interval(a, b, t, 25))
        for invalid in (replace(b, soc=1), replace(b, tsf=1)):
            self.assertIsNone(lag._interval(a, invalid, 50, 25))

    def test_suffix_and_pending(self) -> None:
        a, b, c = event(0), event(1), event(2)
        t = SECOND // 2
        expected = replay([a, b]).query(t, b.q)
        self.assertIsInstance(expected, int)
        for suffix in [event(2, 150), event(2, 900), Event(c.q, None)]:
            model = replay([a, b, suffix], [a.q, b.q + 1, c.q + 1])
            self.assertEqual(model.query(t, b.q), "pending")
            self.assertEqual(model.query(t, b.q + 1), expected)
            self.assertEqual(model.query(t, c.q - 1), expected)
            if suffix.p is None:
                self.assertEqual(model.query(t, c.q), "revoked")
            else:
                self.assertEqual(model.query(t, c.q), "pending")
                self.assertEqual(
                    model.query(t, c.q + 1),
                    expected if suffix == event(2, 150) else "contradiction",
                )

    def test_revocation_during_validation(self) -> None:
        a, b = event(0), event(1)
        done = b.q + 100
        prefix = replay([a, b], [a.q, done])
        extended = replay([a, b, Event(done, None)], [a.q, done, done + 10])
        t = SECOND // 2
        self.assertEqual(prefix.query(t, done - 1), "pending")
        self.assertEqual(extended.query(t, done - 1), "pending")
        self.assertEqual(extended.query(t, done), "revoked")
        self.assertIsInstance(prefix.query(t, done), int)

    def test_expiry_and_epoch(self) -> None:
        a, b, c = event(0), event(1), event(2)
        t = SECOND // 2
        model = replay([a, b, c])
        self.assertIsInstance(model.query(t, 29_999_999), int)
        self.assertEqual(model.query(t, 30_000_000), "expired")
        self.assertEqual(model.query(t, 3 * SECOND + 1), "expired")
        reset = replay([a, b, Event(b.q + 1, None), c])
        self.assertEqual(reset.query(t, c.q), "epoch")
        self.assertEqual(reset.query(SECOND + t, c.q), "epoch")
        self.assertEqual(replay([a, event(3)]).query(t, event(3).q), "epoch")
        self.assertEqual(
            replay([replace(a, q=30_000_000)]).query(t, 30_000_000), "expired"
        )

    def test_discarded_rows_never_bridge_or_poison(self) -> None:
        a, b, c, d = event(0), event(1, 800), event(2), event(3)
        model = replay([a, b, c, d], [a.q, c.q, c.q + 1, d.q])
        for t in (SECOND // 2, SECOND + SECOND // 2):
            self.assertEqual(model.query(t, c.q + 1), "discarded")
        self.assertIsInstance(model.query(2 * SECOND + 100, d.q), int)
        self.assertEqual(
            replay([a, b, c, d]).query(2 * SECOND + 100, d.q), "contradiction"
        )
        self.assertIsInstance(
            replay([a, b, Event(b.q + 1, None), c, d]).query(2 * SECOND + 100, d.q), int
        )

    def test_phase_budget_only_once(self) -> None:
        t = SECOND // 2
        a, b = event(0), event(1, 203)
        self.assertIsInstance(replay([a, event(1, 202)], jump=0).query(t, b.q), int)
        self.assertEqual(replay([a, b], jump=0).query(t, b.q), "contradiction")
        self.assertIsInstance(replay([a, b]).query(t, b.q), int)
        # Two independently expanded projections overlap, but the pair itself
        # needs more than one phase allowance. The prefix must reject it.
        self.assertEqual(replay([a, event(1, 230)]).query(t, b.q), "contradiction")

    def test_whole_schedule(self) -> None:
        a, b = event(0), event(1)
        result = lag.run(0, 20_000_001, [a, b], [a.q, b.q])
        self.assertEqual(len(result), 20)
        for row in result:
            n = 80 if row["shift_ticks"] else 81
            self.assertEqual(row["total"], n)
            self.assertEqual(row["exposed"] + sum(row["reasons"].values()), n)
            self.assertEqual(row["reasons"].get("tail", 0), row["lag_ms"] // 25)
            if row["lag_ms"] == 0:
                self.assertEqual(row["exposed"], 0)
                self.assertEqual(row["thresholds"]["500"]["longest_guard_miss"], n)
            if row["lag_ms"] == 500 and row["shift_ticks"] == 0:
                self.assertEqual(row["exposed"], 20)
                self.assertEqual(row["thresholds"]["500"]["guard"], 20)
                self.assertEqual(row["thresholds"]["500"]["longest_guard_miss"], 40)
        for r in lag.run(700, 701, [], []):
            self.assertEqual(r["unavailable"], int(r["shift_ticks"] == 0))
            self.assertEqual(r["exposed"], 0)

    def test_strict_limits(self) -> None:
        for limit in (100, 250, 500):
            cap = 2 * limit * 10**12
            # Exact guard boundary passes only the midpoint test.
            with patch.object(
                lag._Replay,
                "query",
                side_effect=[
                    cap,
                    cap - 1,
                    cap - 10**12,
                    cap - 10**12 - 1,
                    "pending",
                ],
            ):
                row = lag._score(replay([]), 0, 5 * lag.STEP, 0, 0)
                self.assertEqual(
                    row["thresholds"][str(limit)],
                    dict(midpoint=3, guard=1, longest_guard_miss=3),
                )

    def test_invalid_stream(self) -> None:
        a, b = event(0), event(1)
        for marks in ([a.q], [a.q - 1, b.q], [b.q + 1, b.q], [True, b.q]):
            with self.assertRaises(ValueError):
                lag.run(0, END, [a, b], marks)
        with self.assertRaises(ValueError):
            lag.run(0, END, [b, a], [b.q, b.q + 1])
