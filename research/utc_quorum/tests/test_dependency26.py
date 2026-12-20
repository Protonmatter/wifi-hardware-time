"""B14.26A generated evidence lifetime and adversarial ordering controls."""

from dataclasses import replace
import unittest

from clock_observer import dependency26 as d
from clock_observer import labels22
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream
from verification import dependency26 as study


def sample(cursor: int = 0) -> d.Record:
    x = 1_000_000
    observations = (
        d.Observation("early", x + 100, x - 100, x + 100, 1),
        d.Observation("redundant", x + 300_000, x + 299_900, x + 300_000, 1),
        d.Observation("future", x + 900_100, x + 900_000, x + 900_100, 1),
    )
    return d.Record(
        "session-1",
        "clock-1",
        1,
        x,
        x + 4_800_000,
        cursor,
        x + 5_000_000,
        10**12,
        10**12 + 200_000_000,
        250,
        observations,
        (d.Continuity("span-witness", x - 100, x + 900_100),),
    )


def proof(record: d.Record) -> d.IssueProof:
    return d.IssueProof(record.digest, record.issue_cursor, "trusted-feed", True, True)


def coverage(ledger: d.Ledger, record: d.Record) -> d.Coverage:
    return d.Coverage(record.issue_cursor + 1, ledger.head, "trusted-feed", True)


def decision(record: d.Record, ledger: d.Ledger, tick: int | None = None) -> d.Decision:
    now = record.cutoff + 1_000 if tick is None else tick
    return d.authorize(
        record, ledger, proof(record), coverage(ledger, record), "app", "write", now,
        ledger.head,
    )


def notice(
    ordinal: int,
    kind: str,
    *,
    receipt: int = 5_800_001,
    identity: str | None = None,
    first: int | None = None,
    last: int | None = None,
    session: str | None = "session-1",
    incarnation: str | None = "clock-1",
    epoch: int | None = 1,
) -> d.Notice:
    return d.Notice(
        ordinal, receipt, kind, session, incarnation, epoch, identity, first, last
    )


class EvidenceLifetime(unittest.TestCase):
    def test_causal_ready_prefix_and_reset_at_cutoff(self):
        x = 500_000
        c = x + 4_800_000
        base = Event(100, Point(1, 2, 100, 1))

        def at(stream: Stream):
            starts = {i: first for first, _, ids in labels22._epochs(stream)
                      for i in ids}
            return study._at(stream, x, starts, [e.q for e in stream.events])

        future = Event(c + 2, Point(c, c + 1, 200, 2))
        original = Stream(0, 10_000_000, (base, future))
        changed = Stream(0, 10_000_000,
                         (base, Event(c + 2, Point(c, c + 1, 2**64 - 1, 2))))
        self.assertEqual(at(original), at(changed))
        self.assertEqual(at(original)[1], (1,))
        self.assertEqual(at(Stream(0, 10_000_000, (base, Event(c, None))))[0],
                         "unsupported")
        self.assertEqual(at(Stream(0, 10_000_000, (base, Event(c + 1, None))))[0],
                         "ok")

    def test_later_anchor_expands_the_dependency_span(self):
        record = sample()
        self.assertEqual(record.span, (999_900, 1_900_100))
        self.assertTrue(decision(record, d.Ledger(3)).allowed)
        for tick in (record.span[0], record.span[1], record.x + 500_000):
            with self.subTest(tick=tick):
                ledger = d.Ledger(3).append(notice(1, "break", first=tick, last=tick))
                self.assertEqual(decision(record, ledger).reason, "clock_break")
        for tick in (record.span[0] - 1, record.span[1] + 1):
            with self.subTest(tick=tick):
                ledger = d.Ledger(3).append(notice(1, "break", first=tick, last=tick))
                self.assertTrue(decision(record, ledger).allowed)

    def test_retraction_covers_redundant_anchors_and_continuity(self):
        record = sample()
        for kind, identity in (
            ("anchor", "early"),
            ("anchor", "redundant"),
            ("anchor", "future"),
            ("witness", "span-witness"),
        ):
            with self.subTest(identity=identity):
                ledger = d.Ledger(3).append(notice(1, kind, identity=identity))
                self.assertEqual(decision(record, ledger).reason, "retracted")
        for kind in ("anchor", "witness"):
            ledger = d.Ledger(3).append(notice(1, kind, identity="unrelated"))
            self.assertTrue(decision(record, ledger).allowed)

    def test_uncertain_scope_or_loss_refuses(self):
        record = sample()
        cases = (
            notice(1, "anchor"),
            notice(1, "break"),
            notice(1, "unknown"),
            notice(1, "loss"),
            notice(1, "anchor", identity="unrelated", epoch=None),
            notice(1, "break", first=0, last=0, incarnation=None),
        )
        for item in cases:
            with self.subTest(item=item):
                self.assertFalse(decision(record, d.Ledger(3).append(item)).allowed)
        other = notice(1, "break", first=0, last=2**20, session="session-other")
        self.assertTrue(decision(record, d.Ledger(3).append(other)).allowed)

    def test_complete_prefix_and_bounded_suffix(self):
        record = sample()
        ledger = d.Ledger(3)
        for i in range(1, 5):
            ledger = ledger.append(notice(i, "anchor", receipt=record.cutoff + i,
                                          identity="unrelated"))
        self.assertEqual((ledger.floor, ledger.head), (2, 4))
        self.assertEqual(decision(record, ledger).reason, "evicted_or_future_cursor")
        last_retained = sample(1)
        self.assertTrue(decision(last_retained, ledger).allowed)
        with self.assertRaises(ValueError):
            ledger.append(notice(6, "anchor", identity="unrelated"))
        with self.assertRaises(ValueError):
            ledger.append(notice(5, "anchor", receipt=1, identity="unrelated"))
        broken = replace(coverage(ledger, last_retained), complete=False)
        self.assertEqual(
            d.authorize(last_retained, ledger, proof(last_retained), broken,
                        "app", "write", last_retained.cutoff + 100, ledger.head).reason,
            "coverage_unproven",
        )
        wrong = replace(proof(last_retained), record_digest="0" * 64)
        self.assertEqual(
            d.authorize(last_retained, ledger, wrong, coverage(ledger, last_retained),
                        "app", "write", last_retained.cutoff + 100, ledger.head).reason,
            "issue_unproven",
        )
        incomplete_prefix = replace(proof(last_retained), from_ordinal=2)
        self.assertEqual(
            d.authorize(last_retained, ledger, incomplete_prefix,
                        coverage(ledger, last_retained), "app", "write",
                        last_retained.cutoff + 100, ledger.head).reason,
            "issue_unproven",
        )

    def test_new_notice_stales_grant_even_when_unrelated(self):
        record = sample()
        ledger = d.Ledger(3)
        accepted = decision(record, ledger)
        self.assertIsNotNone(accepted.grant)
        assert accepted.grant is not None
        next_ledger = ledger.append(notice(1, "anchor", identity="unrelated"))
        result = d.redeem(
            accepted.grant, record, next_ledger, proof(record),
            coverage(next_ledger, record), "app", "write", record.cutoff + 1_000,
            next_ledger.head,
        )
        self.assertEqual(result.reason, "stale_grant")
        self.assertTrue(decision(record, next_ledger).allowed)
        invalidated = ledger.append(notice(1, "break", first=record.x + 500_000,
                                          last=record.x + 500_000))
        self.assertEqual(decision(record, invalidated).reason, "clock_break")
        self.assertEqual(
            d.redeem(accepted.grant, record, invalidated, proof(record),
                     coverage(invalidated, record), "app", "write",
                     record.cutoff + 1_000, invalidated.head).reason,
            "stale_grant",
        )
        self.assertEqual(record.low_ps, 10**12)
        for owner, operation in (("elsewhere", "write"), ("app", "delete")):
            self.assertEqual(
                d.redeem(
                    accepted.grant, record, ledger, proof(record),
                    coverage(ledger, record), owner, operation,
                    record.cutoff + 1_000, ledger.head,
                ).reason,
                "stale_grant",
            )
        self.assertEqual(decision(record, ledger, record.expires).reason,
                         "expired_or_early_use")
        self.assertTrue(decision(record, ledger, record.expires - 1).allowed)

    def test_receipt_order_and_immutable_record(self):
        record = sample()
        ledger = d.Ledger(3).append(
            notice(1, "break", receipt=record.cutoff + 1,
                   first=record.x + 950_000, last=record.x + 950_000)
        )
        ledger = ledger.append(
            notice(2, "break", receipt=record.cutoff + 1,
                   first=record.x + 50_000, last=record.x + 50_000)
        )
        self.assertEqual(decision(record, ledger).reason, "clock_break")
        self.assertEqual(record.span, (999_900, 1_900_100))
        with self.assertRaises(ValueError):
            replace(record, observations=())
        with self.assertRaises(ValueError):
            replace(record, observations=(*record.observations[:-1],
                   replace(record.observations[-1],
                           q=record.cutoff - d.NOMINAL_DELAY_TICKS)))
        with self.assertRaises(ValueError):
            replace(record, continuity=(d.Continuity("short", record.x,
                                                    record.x + 900_100),))


if __name__ == "__main__":
    unittest.main()
