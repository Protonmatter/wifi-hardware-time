"""Only generated controls run here. No client or peer invocation."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from verification import receive18 as rx


class ReceiveTests(TestCase):
    def test_preserve_pins(self) -> None:
        self.assertTrue(rx.old.pins().items() <= rx.pins().items())
        for name in rx.EXPECTED:
            with self.subTest(name=name), patch.dict(rx.EXPECTED, {name: "0" * 64}):
                with self.assertRaises(ValueError):
                    rx.pins()

    def test_insertion_points(self) -> None:
        original = (rx.HERE / "echo17.hpp").read_bytes()
        even = rx._trial(original, False)
        odd = rx._trial(original, True)
        self.assertEqual(even.replace(b"id % 2 == 0", b"id % 2 == 1"), odd)
        self.assertNotEqual(even, odd)
        self.assertEqual(even.count(b"io.pause(10)"), 1)
        self.assertLess(even.index(b"submit(id,payload)"), even.index(b"io.pause(10)"))
        self.assertLess(even.index(b"io.pause(10)"), even.index(b"lookup(id)"))
        self.assertLess(even.index(b"receive18::fill"), even.index(b"calls().receive"))
        self.assertLess(
            even.index(b"calls().receive"), even.index(b"receive18::record")
        )
        for bad in [
            b"",
            original * 2,
            even,
            original.replace(b"lookup(id)", b"lookup(0)"),
        ]:
            with self.assertRaises(ValueError):
                rx._trial(bad, True)

    def test_refuse_invalid_build(self) -> None:
        with (
            TemporaryDirectory() as root,
            patch.object(rx, "compiler", return_value=None) as cc,
        ):
            target = Path(root)
            with self.assertRaises(ValueError):
                rx.build(target, 1)  # type: ignore[arg-type]
            existing = target / "echo17_client.exe"
            existing.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                rx.build(target, False)
            self.assertEqual(existing.read_bytes(), b"keep")
            cc.assert_not_called()
            with self.assertRaises(OSError):
                rx.simulate(False)

    @skipUnless(rx.compiler(), "Win64 MSVC developer shell required")
    def test_injected_both_arms(self) -> None:
        for odd in (False, True):
            result = rx.simulate(odd)
            self.assertFalse(result["live"] or result["qualified"])
            self.assertEqual(result["ledger_sha256"], rx.LEDGER[odd])
            rows = result["ledger"]
            self.assertIs(rows[0]["injected"], True)
            self.assertEqual(rows[-1]["receive_calls"], 8)
            self.assertEqual(rows[-1]["exit"], 3)
            pairs = [(i, r) for i, r in enumerate(rows) if r["op"] == "prefill"]
            self.assertEqual([r["changed"] for i, r in pairs], [0, 4, 8, 0, 8, 8, 8, 8])
            for index, (i, row) in enumerate(pairs, 1):
                send, tx, wait, read = rows[i - 4 : i]
                self.assertEqual(
                    [r["op"] for r in (send, tx, wait, read)],
                    ["send", "tx", "wait", "rx"],
                )
                self.assertEqual(row["id"], index)
                self.assertEqual(read["id"], index)
                self.assertEqual(row["tries"], read["tries"])
                self.assertEqual(
                    tx["before"] - send["after"], 100 + 100000 * (index % 2 == odd)
                )
                self.assertEqual(tx["deadline"], send["deadline"])
                fields = (
                    "capacity",
                    "control",
                    "header_bytes",
                    "length",
                    "level",
                    "type",
                )
                self.assertEqual(
                    [row[k] for k in fields], [96, 24, 16, 24, 65535, 12298]
                )
                before = bytes([0x80 + index]) * 8
                self.assertEqual(row["initial"], int.from_bytes(before, "little"))
                self.assertEqual(row["raw"], read["raw"])
                after = row["raw"].to_bytes(8, "little")
                self.assertEqual(
                    sum(a != b for a, b in zip(before, after, strict=True)),
                    row["changed"],
                )
                if index in (1, 4):
                    self.assertEqual(before, after)
                if index == 2:
                    self.assertEqual(after, bytes(4) + before[4:])
                if index == 3:
                    self.assertEqual(after, bytes(8))
