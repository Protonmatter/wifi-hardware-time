"""B14.18B follow-up. All inputs injected, no client can start here."""

from copy import deepcopy
from verification.receive18 import compiler, simulate
from pathlib import Path
import unittest
from unittest.mock import patch

from verification import receive_study18 as r


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(op="rx", id=1, tries=1, raw=0, status="zero", control=24),
            dict(
                op="prefill",
                id=1,
                tries=1,
                capacity=96,
                control=24,
                header_bytes=16,
                length=24,
                level=65535,
                type=12298,
                initial=0x8181818181818181,
                raw=0,
                changed=8,
            ),
        ]

    def test_word(self):
        for value, k in [(0, 8), (0x8181818100000000, 4), (0x8181818181818181, 0)]:
            self.rows[0].update(raw=value, status="zero" if not value else "raw")
            self.rows[1].update(raw=value, changed=k)
            self.assertEqual(r.extract(self.rows)[1], [k])

    def test_negative_cases(self):
        for field, new in (
            ("raw", 12),
            ("changed", 0),
            ("length", 23),
            ("tries", False),
            ("level", 0),
            ("control", 40),
            ("type", 12),
            ("initial", 0),
            ("id", 2),
            ("capacity", 100),
            ("header_bytes", 15),
            ("extra", ""),
        ):
            bad = deepcopy(self.rows)
            bad[1][field] = new
            with self.subTest(field=field), self.assertRaises(ValueError):
                r.extract(bad)
        for seq in (
            self.rows[:1],
            self.rows[1:],
            self.rows[::-1],
            self.rows + self.rows[1:],
        ):
            with self.assertRaises(ValueError):
                r.extract(seq)

    def test_header_against_build(self):
        for odd in (False, True):
            info = r.expected(odd)
            self.assertNotEqual(
                info["client_sha256"], r.expected(not odd)["client_sha256"]
            )
            with self.assertRaises(ValueError):
                r.expected(int(odd))

    def test_no_run_with_ambiguous_arguments(self):
        with (
            patch.object(r, "acquire", side_effect=AssertionError),
            patch.object(r.ca, "output_path", return_value=Path("x")),
            self.assertLogs(level="ERROR"),
        ):
            for args in [
                ["--approved-loopback", "dir"],
                ["--replay", "f"],
                ["--simulate", "--digest", "bad"],
            ]:
                with patch("sys.argv", ["tool", *args, "--output", "out"]):
                    self.assertEqual(r.main(), 2)

    def test_completion_only_after_audit(self):
        info = dict(complete=False)
        with patch.object(r, "check", side_effect=ValueError("delay")) as audit:
            for closed in [False, True]:
                with self.assertRaises(ValueError):
                    r.complete(info, closed)
                self.assertFalse(info["complete"])
            audit.assert_called_once()
        with patch.object(r, "check", return_value={}):
            r.complete(info, True)
            self.assertTrue(info["complete"])

    @unittest.skipUnless(compiler(), "Windows injected fixture")
    def test_assignment_and_cross_record_mutations(self):
        # Injected test of the supervisor's shape checks only. No certificate
        # of origin follows from digest equality, even on a consistent ledger.
        rows = simulate(False)["ledger"]
        hashes = [r.sha(r.e.payload(bytes(range(2, 18)), k)) for k in range(1, 9)]
        rows[0]["injected"] = False
        peer = [dict(rows[0])]
        for item in rows:
            if item.get("sha256"):
                item["sha256"] = hashes[item["id"] - 1]
            if item["op"] == "send":
                i = item["id"]
                t = item["before"]
                for label, offset in (("received", 110), ("echoed", 145)):
                    peer.append(
                        r.e.peer_record(
                            label, i, t + offset, t + offset + 20, hashes[i - 1]
                        )
                    )
        peer.append(dict(op="end", received=8, echoed=8, closed=True))
        info = dict(
            schema="wht/receive-original-v1",
            odd=False,
            build=r.expected(False),
            hashes=hashes,
            peer=peer,
            complete=True,
            peer_stopped=True,
            sources=r.sources(),
            exit=3,
            peer_exit=0,
            stderr_size=0,
        )

        def check():
            return r.check(
                dict(info, client_bytes=b"".join(r.encode(v) for v in rows).hex())
            )

        self.assertTrue(check()["delay_separated"])
        info["odd"] = True
        with self.assertRaises(ValueError):
            check()
        info["build"] = r.expected(True)
        with self.assertRaises(ValueError):
            check()
        info.update(odd=False, build=r.expected(False))
        tx = next(x for x in rows if x["op"] == "tx" and x["id"] == 2)
        t = next(x["after"] for x in rows if x["op"] == "send" and x["id"] == 2)
        tx["before"] = t + 49999
        with self.assertRaises(ValueError):
            check()
        tx["before"] += 1
        self.assertTrue(check()["delay_separated"])
        info["sources"] = {}
        with self.assertRaises(ValueError):
            check()

    def test_canonical(self):
        with self.assertRaises(ValueError):
            r.replay(b"{}", "f" * 64)
        data = b'{"odd":true,"odd":true}'
        with self.assertRaises(ValueError):
            r.replay(data, r.sha(data))
