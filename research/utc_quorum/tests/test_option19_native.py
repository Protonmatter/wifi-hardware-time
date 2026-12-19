"""Compile only the injected B14.19B fixtures, without a socket bridge."""

from unittest import TestCase, skipUnless
from unittest.mock import patch

from clock_observer.capture import encode
from verification import option19 as o, option_native19 as n, option_evidence19 as v

LEDGERS = {
    "off": "498e376fac84f2a4400c0e96acc9fc703ae1213e65b436fbb656a17feb8c4c3b",
    "rx": "f971e1b906f692be80b8bd69a8d89b47f7a73349a39671dbf63e0cfdbf7c9600",
    "tx": "8ae017f02630f93469c586a87c570c97cb0c3ef3aa9559ef743b595928aff7ac",
    "both": "976481861a01247b3f20e04cf040f130691e6c68986554adead7be0bcbea649f",
}


class OptionNativeTests(TestCase):
    def test_insertions(self) -> None:
        source = (n.HERE / "echo17.hpp").read_bytes()
        trial = n._trial(source)
        for bad in (
            b"",
            source * 2,
            trial,
            source.replace(b"lookup(id)", b"lookup(0)"),
        ):
            with self.assertRaises(ValueError):
                n._trial(bad)
        self.assertLess(
            trial.index(b"receive18::fill"), trial.index(b"calls().receive")
        )
        self.assertLess(
            trial.index(b"calls().receive"), trial.index(b"option19::record")
        )
        self.assertEqual(set(n.MODES), set(o.IMAGES))
        self.assertEqual(len(set(o.IMAGES.values())), 4)
        for mode in n.MODES:
            self.assertEqual(n.MODES.index(mode), v.FLAGS[mode])
            self.assertEqual(o.expected(mode)["machine"], "ARM64")

    def test_source_drift(self) -> None:
        for pins in (o.REQUIRED, n.REQUIRED):
            for name in pins:
                with (
                    self.subTest(name=name),
                    patch.dict(pins, {name: "0" * 64}),
                    self.assertRaises(ValueError),
                ):
                    o.sources()

    @skipUnless(n.compiler(), "Win64 MSVC developer shell required")
    def test_injected_sdk_calls(self) -> None:
        for mode in n.MODES:
            with self.subTest(mode=mode):
                data = n.simulate(mode)
                self.assertFalse(data["live"] or data["qualified"])
                self.assertEqual(data["ledger_sha256"], LEDGERS[mode])
                rows, peer, hashes = v.generated(mode)
                self.assertEqual(encode(data["ledger"]), encode(rows))
                self.assertEqual(
                    v.audit(mode, data["ledger"], peer, hashes, True),
                    o.simulate()["modes"][mode],
                )
