"""Generated finality, coverage and omission counterexamples for B14.27A."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import dependency26 as prior, finality27 as model
from verification.dependency26 import example
from verification import finality27 as study

SOURCE = frozenset(("owned-source",))


def inputs(record: prior.Record, ledger: prior.Ledger):
    issue = prior.IssueProof(record.digest, record.issue_cursor,
                             "owned-source", True, True)
    coverage = prior.Coverage(record.issue_cursor + 1, ledger.head,
                              "owned-source", True)
    return issue, coverage


def decide(record: prior.Record, ledger: prior.Ledger,
           claim: model.Assertion | None, *, tick: int | None = None,
           grant: prior.Grant | None = None):
    issue, coverage = inputs(record, ledger)
    now = record.cutoff + 1_000 if tick is None else tick
    return model.decide(record, ledger, issue, coverage, claim, SOURCE,
                        "app", "write", now, ledger.head, grant)


def notice(record: prior.Record, ordinal: int, kind: str,
           *, identity: str | None = None,
           first: int | None = None, last: int | None = None):
    return prior.Notice(
        ordinal, record.cutoff + 100 + ordinal, kind,
        record.session, record.incarnation, record.epoch,
        identity, first, last,
    )


class Finality(unittest.TestCase):
    def test_generated_driver_and_source_inventory(self):
        result = study.controls()
        self.assertEqual(result["cases"], 105)
        self.assertEqual(result["unsafe_approvals"], 0)
        self.assertGreater(result["conditional_approvals"], 0)
        for row in study.capabilities():
            for symbol in row["paths"]:
                self.assertTrue((study.ROOT / symbol.split(":", 1)[0]).is_file())
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "generated.json"
            with patch("sys.argv", ["finality27", "--simulate", "--output", str(target)]):
                self.assertEqual(study.main(), 0)
                payload = json.loads(target.read_bytes())
                self.assertEqual(payload["schema"], "wht/finality27-result-v1")
                self.assertFalse(payload["qualified"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)

    def test_two_worlds_have_identical_delivered_state(self):
        record = example()
        ledger = prior.Ledger(4)
        withheld = notice(record, 1, "break", first=record.x + 500_000,
                          last=record.x + 500_000)
        worlds = model.indistinguishable(record, ledger, withheld)
        self.assertEqual(worlds["delivered_world"], worlds["withholding_world"])
        self.assertTrue(worlds["different_truth"])
        self.assertTrue(decide(record, ledger,
                               model.assertion(record, ledger, "owned-source",
                                               record.cutoff + 100)).allowed)
        self.assertEqual(prior._notice_effect(record, withheld), "clock_break")

    def test_exact_watermark_and_dependency_membership(self):
        record = example()
        ledger = prior.Ledger(4)
        claim = model.assertion(record, ledger, "owned-source", record.cutoff + 100)
        self.assertTrue(decide(record, ledger, claim).allowed)
        self.assertEqual(decide(record, ledger, replace(
            claim, final_effective_through=record.span[1] - 1
        )).reason, "incomplete_finality")
        self.assertTrue(decide(record, ledger, replace(
            claim, final_effective_through=record.span[1]
        )).allowed)
        for kwargs in (
            dict(observation_ids=claim.observation_ids[:-1]),
            dict(continuity_ids=()),
            dict(observation_ids=claim.observation_ids[::-1]),
        ):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(decide(record, ledger, replace(claim, **kwargs)).reason,
                                 "incomplete_finality")

    def test_missing_untrusted_and_wrong_record_refuse(self):
        record = example()
        ledger = prior.Ledger(4)
        claim = model.assertion(record, ledger, "owned-source", record.cutoff + 100)
        self.assertEqual(decide(record, ledger, None).reason, "missing_finality")
        self.assertEqual(decide(record, ledger, replace(claim, issuer="unknown")).reason,
                         "untrusted_finality")
        self.assertEqual(decide(record, ledger, replace(claim, source="other-feed")).reason,
                         "wrong_source")
        self.assertEqual(decide(record, ledger, replace(claim, complete=False)).reason,
                         "untrusted_finality")
        self.assertEqual(decide(record, ledger, replace(
            claim, session="other-session"
        )).reason, "wrong_record")
        self.assertEqual(decide(record, ledger, replace(
            claim, epoch=2
        )).reason, "wrong_record")
        self.assertEqual(decide(record, ledger, replace(
            claim, record_digest="0" * 64
        )).reason, "wrong_record")
        self.assertEqual(decide(record, ledger, replace(
            claim, observed_at=record.cutoff - 1
        )).reason, "stale_finality")
        self.assertEqual(decide(record, ledger, replace(
            claim, final_effective_through=claim.observed_at + 1
        )).reason, "stale_finality")
        self.assertEqual(decide(record, ledger, claim, tick=record.expires).reason,
                         "expired_or_early_use")

    def test_signer_and_evidence_source_are_separate_inputs(self):
        record = example()
        ledger = prior.Ledger(4)
        claim = model.assertion(record, ledger, "separate-signer",
                                record.cutoff + 100, source="owned-source")
        issue, coverage = inputs(record, ledger)
        result = model.decide(
            record, ledger, issue, coverage, claim,
            frozenset(("separate-signer",)), "app", "write",
            record.cutoff + 1000, ledger.head,
        )
        self.assertTrue(result.allowed)

    def test_new_notice_stales_claim_and_relevant_one_is_breach(self):
        record = example()
        first = prior.Ledger(4)
        claim = model.assertion(record, first, "owned-source", record.cutoff + 100)
        initial = decide(record, first, claim)
        self.assertTrue(initial.allowed)
        self.assertIsNotNone(initial.grant)
        unrelated = first.append(notice(record, 1, "anchor", identity="other"))
        self.assertEqual(decide(record, unrelated, claim).reason, "stale_finality")
        renewed = model.assertion(record, unrelated, "owned-source",
                                  record.cutoff + 200)
        self.assertTrue(decide(record, unrelated, renewed).allowed)
        self.assertEqual(decide(record, unrelated, renewed, grant=initial.grant).reason,
                         "stale_grant")
        for item in (
            notice(record, 1, "anchor", identity="redundant"),
            notice(record, 1, "witness", identity="continuity"),
            notice(record, 1, "break", first=record.x + 500_000,
                   last=record.x + 500_000),
        ):
            with self.subTest(kind=item.kind):
                history = first.append(item)
                self.assertEqual(decide(record, history, claim).reason, "source_breach")
                self.assertEqual(
                    decide(record, history, replace(
                        claim, final_effective_through=record.span[1] - 1
                    )).reason,
                    "incomplete_finality",
                )
                self.assertEqual(record.low_ps, 10**12)

    def test_retention_and_original_expiry_still_apply(self):
        record = example()
        ledger = prior.Ledger(2)
        for i in range(1, 4):
            ledger = ledger.append(notice(record, i, "anchor", identity="other"))
        claim = model.assertion(record, ledger, "owned-source", record.cutoff + 500)
        self.assertEqual(decide(record, ledger, claim).reason,
                         "evicted_or_future_cursor")
        self.assertFalse(decide(record, ledger, claim).allowed)

    def test_invalid_assertion_shape(self):
        record = example()
        ledger = prior.Ledger(4)
        claim = model.assertion(record, ledger, "owned-source", record.cutoff + 100)
        for kwargs in (
            dict(observation_ids=("future", "future")),
            dict(notice_head=-1),
            dict(issuer=""),
            dict(record_digest="wrong"),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                replace(claim, **kwargs)


if __name__ == "__main__":
    unittest.main()
