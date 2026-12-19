"""Portable tests of successful and adversarial peer, reference and client logs."""

from copy import deepcopy
from dataclasses import replace
import unittest

from clock_observer import echo_evidence as e


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.c, self.p, self.hashes = e.generated()

    def audit(self):
        return e.audit(self.c, self.p, self.hashes, True)

    def test_packet(self):
        self.assertEqual(len(e.payload(bytes(range(16)), 1)), 32)
        self.assertEqual(e.sha(e.payload(bytes(range(16)), 1)), self.hashes[0])
        for n, i in [
            (bytes(16), 1),
            (b"x", 1),
            (bytes(range(16)), True),
            (bytes(range(16)), 9),
        ]:
            with self.assertRaises(ValueError):
                e.payload(n, i)

    def test_correct(self):
        s = self.audit()
        self.assertEqual(s["echoes"], 2)
        self.assertIsNone(s["source"])
        self.assertFalse(s["qualified"])
        self.assertEqual(s["rows"][0]["tx_status"], "zero")
        self.assertEqual(s["rows"][0]["changed_bytes"], 8)
        self.assertEqual(s["rows"][1]["tx_status"], "opaque")

    def test_provenance(self):
        for doc in (self.c, self.p):
            with self.subTest(doc=doc[0]["op"]), self.assertRaises(ValueError):
                doc[0]["injected"] = False
                self.audit()
            doc[0]["injected"] = True
        with self.assertRaises(ValueError):
            e.audit(self.c, self.p, self.hashes, False)

    def test_reorder_missing_or_extra(self):
        for doc in (self.c, self.p):
            saved = deepcopy(doc)
            for broken in [
                saved[:-1],
                saved + [saved[-1]],
                saved[:2] + saved[3:],
                saved[::-1],
            ]:
                with self.assertRaises(ValueError):
                    doc[:] = broken
                    self.audit()
            doc[:] = saved

    def test_mutations(self):
        for doc, op, k, v in [
            (self.p, "begin", "peer_port", 55118.0),
            (self.c, "startup", "sha256", False),
            (self.c, "rx", "control", 25),
            (self.c, "begin", "peer_port", 55555),
            (self.c, "send", "id", True),
            (self.c, "tx", "initial", 0),
            (self.c, "tx", "bytes", 7),
            (self.c, "tx", "status", "raw"),
            (self.c, "wait", "tries", 2),
            (self.c, "rx", "sha256", "0" * 64),
            (self.c, "rx", "flags", 8),
            (self.c, "rx", "bytes", 31),
            (self.c, "rx", "control", 0),
            (self.c, "end", "send_calls", 0),
            (self.p, "received", "id", 2),
            (self.p, "echoed", "sha256", "x"),
            (self.p, "echoed", "after", 0),
        ]:
            item = next(z for z in doc if z["op"] == op)
            save = item[k]
            with self.subTest(op=op, k=k), self.assertRaises(ValueError):
                item[k] = v
                self.audit()
            item[k] = save

    def test_absent_length_and_nonce(self):
        self.c[10].update(status="absent", control=1, raw=0)
        with self.assertRaises(ValueError):
            self.audit()
        self.c[10]["control"] = 0
        self.assertEqual(self.audit()["rows"][0]["rx_status"], "absent")
        h = [e.sha(e.payload(e.TEST_NONCE, i)) for i in (3, 4)]
        for doc in (self.c, self.p):
            doc[0]["injected"] = False
            for r in doc:
                if r.get("sha256"):
                    r["sha256"] = h[r["id"] - 1]
        with self.assertRaises(ValueError):
            e.audit(self.c, self.p, h, False)

    def test_wait_and_arrival(self):
        send = next(z for z in self.c if z["op"] == "send")
        rec = next(z for z in self.p if z["op"] == "received")
        rec["before"] = send["before"]
        rec["after"] = send["after"] - 2
        self.assertEqual(self.audit()["echoes"], 2)
        rec["after"] = rec["before"] = send["before"] - 1
        with self.assertRaises(ValueError):
            self.audit()

    def test_expired(self):
        t = next(z for z in self.c if z["op"] == "tx")
        t["after"] = t["deadline"]
        with self.assertRaises(ValueError):
            self.audit()

    def test_tx_poison(self):
        for err, raw, n, label in [
            (0, 0, 8, "zero"),
            (0, e.fill(1, 1), 8, "sentinel"),
            (0, e.fill(1, 2), 8, "sentinel"),
            (0, 1234, 8, "opaque"),
            (10035, 231, 8, "pending"),
        ]:
            self.assertEqual(e.classify(1, 1, err, n, raw), label)
        with self.assertRaises(ValueError):
            e.classify(1, 1, 0, 4, 0)
        self.assertEqual(e.changed(e.fill(1, 1), e.fill(1, 1) ^ 1), 1)
        self.assertEqual(e.changed(123, 123), 0)

    def test_clock_source(self):
        valid = e.comparison()
        self.assertTrue(e.eligible(valid))
        for k, x in (
            ("known_nic", False),
            ("same_path", False),
            ("mapped", False),
            ("source", "unknown"),
            ("epoch", 2),
            ("same_frame", False),
            ("expires", valid.use),
            ("epoch", True),
        ):
            self.assertFalse(e.eligible(replace(valid, **{k: x})))

    def test_lookup_time(self):
        self.assertEqual(e.chronology(100, 110, 120, 108, 1), "earlier_than_lookup")
        self.assertEqual(e.chronology(100, 110, 120, 120, 1), "late_for_peer")
        self.assertEqual(e.chronology(100, 125, 120, 119, 1), "overlap")
        self.assertEqual(e.chronology(100, 115, 150, 12, 0), "outside")
