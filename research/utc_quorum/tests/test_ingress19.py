"""Generated ingress controls. No acquisition, transport or historical inputs."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import ingress19 as study


class IngressSource(unittest.TestCase):
    def test_control_derivation_and_shared_reader_preservation(self) -> None:
        original = study.readers.variant()
        before = study.variant(False)
        corrected = study.variant(True)
        self.assertEqual(study.sha(original), study.SHARED)
        self.assertEqual(study.pins()["ingress.cpp"], study.sha(corrected))
        self.assertIn(b"constexpr bool fenced = false;", before)
        self.assertIn(b"constexpr bool fenced = true;", corrected)
        self.assertIn(b"latest.compare_exchange_strong(prior, id)", corrected)
        self.assertNotIn(b"latest.compare_exchange_strong", before)
        self.assertEqual(
            corrected.count(b"std::shared_lock<std::shared_mutex> guard"), 2
        )
        for marker, end in (
            (b"struct Attempt {", b"void check_reader("),
            (b"void replay(", b"} // namespace handoff19"),
        ):
            body = original.split(marker, 1)[1].split(end, 1)[0]
            for image in (before, corrected):
                self.assertIn(marker + body, image)
        with patch.object(study.readers, "variant", return_value=original + b" "):
            with self.assertRaises(ValueError):
                study.variant(True)

    def test_generation_has_no_frame_dependency_and_commit_rechecks_under_lock(
        self,
    ) -> None:
        source = study.variant(True).decode("ascii")
        ingress = source.split("void invalidate(U id) {", 1)[1].split(
            "template<class", 1
        )[0]
        self.assertNotIn("shared_mutex", ingress)
        self.assertIn("order(writers)", ingress)
        install = source.split("bool install(", 1)[1].split("Reply lookup(", 1)[0]
        checks = [
            "guard(lock)",
            "order(writers)",
            "f.id != latest",
            "current = f;",
            "current.visible = stamp()",
        ]
        positions = [install.index(x) for x in checks]
        self.assertEqual(positions, sorted(positions))


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 compiler unavailable"
)
class NativeIngress(unittest.TestCase):
    images: dict[str, Path]

    @classmethod
    def setUpClass(cls) -> None:
        cls.images = {
            "original": cls.enterClassContext(study.build(False)),
            "ingress": cls.enterClassContext(study.build(True)),
        }

    def test_provisional_then_held_frame_then_recovery(self) -> None:
        # Both programs fail on disagreement with their mandatory expectations:
        # original finish accepts, ingress refuses, subsequent install recovers.
        # A second ingress test supersedes the blocked commit as well.
        for name, image in self.images.items():
            for attempt in range(3):
                with self.subTest(image=name, attempt=attempt):
                    result = study.native.invoke(image, study.audit.SELFTEST)
                    self.assertEqual(result, "OK\n")

    def test_generation_precedes_visibility_on_every_attempt(self) -> None:
        s = study.base.generated(32)
        for mode in (0, 1):
            raw = study.native.invoke(
                self.images["ingress"], study.audit.request(s, mode)
            )
            attempts, groups = study.audit.parse(s, raw)
            study.audit.validate(s, attempts, groups)
            for i, a in enumerate(attempts, 1):
                self.assertEqual(i, a.gen)
                self.assertLessEqual(a.marks[0], a.marks[2])

    @unittest.skipUnless(os.name == "nt", "fixed-drive ledger requires Windows")
    def test_measure_then_replay_and_refuse_transcript_substitution(self) -> None:
        streams = [study.base.generated(n) for n in (3, 5)]
        src = study.pins()
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "ledger"
            cases, pin = study.ledger(self.images, streams, directory, None, src)
            self.assertEqual(
                list(cases), ["3-active", "3-competing", "5-active", "5-competing"]
            )
            with patch.object(study.native, "invoke", side_effect=AssertionError):
                self.assertEqual(
                    study.ledger(self.images, streams, directory, pin, src),
                    (cases, pin),
                )
            with self.assertRaises(ValueError):
                study.ledger(self.images, streams, directory, "0" * 64, src)
            bad = directory / "3-active.txt"
            bad.write_bytes((directory / "5-active.txt").read_bytes())
            with self.assertRaises(ValueError):
                study.ledger(self.images, streams, directory, pin, src)
