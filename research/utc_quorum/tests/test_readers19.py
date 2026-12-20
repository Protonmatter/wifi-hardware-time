"""Generated controls for the B14.19A reader comparison, without station inputs."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import readers19 as study


class ReaderControls(unittest.TestCase):
    def test_transform_leaves_channel_and_timed_driver_unchanged(self) -> None:
        original = study.native.SOURCE.read_bytes()
        shared = study.variant()
        self.assertEqual(study.sha(original), study.base.SOURCE)
        self.assertEqual(study.sha(shared), study.pins()["handoff19-shared.cpp"])
        for marker, end in (
            (b"struct Attempt {", b"void check_busy("),
            (b"void replay(", b"} // namespace handoff19"),
        ):
            body = original.split(marker, 1)[1].split(end, 1)[0]
            self.assertIn(marker + body, shared)
        self.assertEqual(shared.count(b"std::shared_lock<std::shared_mutex> guard"), 2)
        self.assertEqual(shared.count(b"std::lock_guard<std::shared_mutex> guard"), 2)
        self.assertEqual(shared.count(b"std::unique_lock<std::shared_mutex> held"), 1)
        self.assertEqual(study.native.SOURCE.read_bytes(), original)
        with patch.object(Path, "read_bytes", return_value=original + b"\n"):
            with self.assertRaises(ValueError):
                study.variant()

    def test_two_adjacent_counterbalanced_blocks(self) -> None:
        a, b = study.base.generated(3), study.base.generated(5)
        jobs = study.layout([a, b])
        self.assertEqual(len({name for name, *_ in jobs}), 16)
        for i in range(0, 16, 2):
            first, second = jobs[i : i + 2]
            self.assertEqual(first[1:3], second[1:3])
            self.assertEqual((first[3], second[3]), study.ORDERS[i // 8])
            self.assertEqual(first[2], (i // 2) % 2)
        for streams in ([b, a], [a], [a, a]):
            with self.assertRaises(ValueError):
                study.layout(streams)

    def test_need_both_confirmed_coverage_and_strict_busy_improvement(self) -> None:
        def score(n: int, usable: bool) -> dict:
            return dict(
                runs=[
                    dict(
                        status={"busy": n} if n else {},
                        coverage={"confirmed": {"500": {"pass_guard": usable}}},
                    )
                ]
            )

        for n, coverage, expected in (
            (0, True, True),
            (0, False, False),
            (1, True, False),
        ):
            pair = dict(mutex=score(1, False), shared=score(n, coverage))
            self.assertEqual(study.passes(pair), expected)


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 compiler unavailable"
)
class NativeReaders(unittest.TestCase):
    shared: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.shared = cls.enterClassContext(study.shared_build())

    def test_concurrent_readers_and_exclusive_writer(self) -> None:
        # The generated self-test includes two different lock-holder probes,
        # expiry, payload mutation, cross-domain use and replacement.
        self.assertEqual(study.native.invoke(self.shared, study.audit.SELFTEST), "OK\n")
        s = study.base.generated(32)
        for mode in (0, 1):
            wire = study.native.invoke(self.shared, study.audit.request(s, mode))
            report = study.audit.evaluate(s, [wire])
            self.assertEqual(sum(report["runs"][0]["status"].values()), 32)

    @unittest.skipUnless(os.name == "nt", "local fixed-drive ledger requires Windows")
    def test_replay_uses_saved_attempts_and_detects_tampering(self) -> None:
        streams = [study.base.generated(i) for i in (3, 5)]
        sources = study.pins()
        with study.native.build() as mutex, TemporaryDirectory() as tmp:
            folder = Path(tmp) / "ledger"
            images = dict(mutex=mutex, shared=self.shared)
            result, digest = study.ledger(images, streams, folder, None, sources)
            self.assertEqual(len(result), 16)
            with patch.object(study.native, "invoke", side_effect=AssertionError):
                self.assertEqual(
                    study.ledger(images, streams, folder, digest, sources),
                    (result, digest),
                )
            with self.assertRaises(ValueError):
                study.ledger(images, streams, folder, digest, dict(sources, drift="x"))
            with self.assertRaises(ValueError):
                study.ledger(images, streams, folder, None, sources)
            path = folder / "b2-competing-5-shared.txt"
            path.write_bytes(path.read_bytes() + b"\n")
            with self.assertRaises(ValueError):
                study.ledger(images, streams, folder, digest, sources)
