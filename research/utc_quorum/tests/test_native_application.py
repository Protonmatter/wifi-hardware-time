"""Differential tests for the opt-in CPython reader. No host timing or device calls."""

from dataclasses import replace
from fractions import Fraction as F
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from threading import Event, Thread
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import patch

from clock_observer import application as app
from tests.test_application import DOMAIN, X, trained
from verification import native_application as native


class Build(unittest.TestCase):
    @unittest.skipUnless(
        os.name == "nt" and os.getenv("WIFI_TIME_NATIVE_CC"), "MSVC required"
    )
    def test_in_fresh_interpreter(self):
        # A loaded .pyd stays mapped until process exit. Clean up in the parent.
        with TemporaryDirectory() as d:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-W",
                    "error",
                    "-m",
                    "tests.test_native_application",
                    d,
                ],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
            self.assertIn(b"OK", proc.stderr)


def suite(directory: Path) -> type[unittest.TestCase]:
    lib, build = native.build(directory / "build")

    class Reader(unittest.TestCase):
        module: ModuleType = lib

        def setUp(self):
            self.engine = trained()
            self.base = self.engine.current
            self.board = app.Board(DOMAIN)
            self.reader = native.Reader(self.board, self.module)

        def compare(self, at, key=DOMAIN):
            want = self.board.lookup(key, at)
            got = self.reader.lookup(key, at)
            self.assertEqual(got, want)
            self.assertIs(got.publication, want.publication)
            for now in (at, at - 1, self.base.expiry, True, app.U64 + 1):
                self.assertEqual(
                    self.reader.validate(got, now), self.board.validate(want, now)
                )
            return got

        def test_build_identity_and_collision(self):
            self.assertEqual(build["source_sha256"], native.digest())
            self.assertEqual(
                build["binary_sha256"],
                native.sha((directory / "build" / native.IMAGE).read_bytes()),
            )
            with self.assertRaises(FileExistsError):
                native.build(directory / "build")

        def test_lifecycle(self):
            self.compare(X)
            times = iter([X + 1, X + 100])
            self.board.publish(self.base, lambda: next(times))
            self.compare(X + 99)
            self.compare(X + 100, replace(DOMAIN, epoch=9))
            good = self.compare(X + 100, replace(DOMAIN))
            self.compare(self.base.expiry - 1)
            self.compare(self.base.expiry)
            with self.board.lock:
                self.compare(X + 100)
                self.assertEqual(self.reader.validate(good, X + 100), "busy")
            for j in (33, 34):
                s = self.engine.advance(DOMAIN, j, X + (j - 32) * 1000, ())
            self.board.publish(s, lambda: s.cut)
            self.assertEqual(self.reader.validate(good, s.cut), "replaced")
            hold = self.compare(s.cut)
            self.assertEqual(hold.status, "holdover")
            self.assertEqual(self.reader.validate(hold, self.base.expiry), "expired")
            self.board.revoke()
            self.assertEqual(self.reader.validate(hold, s.cut), "revoked")
            self.compare(s.cut)
            for invalid in (-1, True, 3.0, app.U64 + 1, None):
                with self.assertRaises(ValueError):
                    self.reader.lookup(DOMAIN, invalid)

        def test_nonserving_states_and_failed_publication(self):
            for name in ("stale", "acquiring", "invalid"):
                b = app.Board(DOMAIN)
                b.publish(app.Snapshot(DOMAIN, 1, name, X), lambda: X)
                reader = native.Reader(b, lib)
                self.assertEqual(reader.lookup(DOMAIN, X), b.lookup(DOMAIN, X))
            self.board.publish(self.base, lambda: X)
            r = self.compare(X)
            with self.assertRaises(ValueError):
                self.board.publish(self.base, lambda: X)
            self.assertEqual(self.reader.validate(r, X), "revoked")

        def test_no_python_fallback(self):
            self.board.publish(self.base, lambda: X)
            want = self.board.lookup(DOMAIN, X)
            with (
                patch.object(app, "project", side_effect=AssertionError),
                patch.object(app.Board, "validate", side_effect=AssertionError),
                patch.object(app.Board, "lookup", side_effect=AssertionError),
            ):
                actual = self.reader.lookup(DOMAIN, X)
                self.assertEqual(actual, want)
                self.assertEqual(self.reader.validate(actual, X), "ok")

        def test_exact_vectors(self):
            rng = Random(1301)
            rates = [
                F(0),
                F(1, 10000),
                F(-1, 10000),
                F(1, 50000),
                F(-1, 50000),
                F(13**70, 13**70 * 16007 + 19),
            ]
            for i in range(4096):
                den = rng.randint(10000, 10**32)
                r = (
                    rates[i % len(rates)]
                    if i < 60
                    else F(rng.randrange(-(den // 10000), den // 10000 + 1), den)
                )
                radius = 400000 if i == 60 else rng.randrange(20, 400000)
                center = rng.choice([-1000000, 1_800_000_000 * 10**9, 2**63 + 1])
                pieces = (
                    (center - radius, center - 9),
                    (center + 3, center + radius - 1),
                )
                end = X + app.lifetime(radius, r)
                state = replace(
                    self.base,
                    rate=r,
                    offset=center,
                    radius=radius,
                    pieces=pieces,
                    expiry=end,
                )
                board = app.Board(DOMAIN)
                board.publish(state, lambda: X)
                reader = native.Reader(board, lib)
                age = (i // 6 * 10000 + 5000) if i < 60 else rng.randrange(end - X)
                for e in (min(X + age, end - 1), end - 1, end):
                    a = reader.lookup(DOMAIN, e)
                    b = board.lookup(DOMAIN, e)
                    self.assertEqual(a, b)
                    self.assertEqual(reader.validate(a, e), board.validate(b, e))

        def test_expiry_past_last_counter_coordinate(self):
            # An allowed QPC value and UTC output can coexist with a computed
            # deadline outside u64. The deadline is never passed to a timer.
            cut = app.U64 - 4096
            base = self.base
            point = -1_000_000_000
            state = replace(
                base,
                cut=cut,
                anchor=cut,
                latest_support=cut,
                first_endpoint=cut - 1000,
                offset=point,
                pieces=((point - base.radius, point + base.radius),),
                expiry=cut + app.lifetime(base.radius, base.rate),
            )
            self.assertGreater(state.expiry, app.U64)
            self.board.publish(state, lambda: cut)
            for event in (cut + 1, app.U64):
                expected = self.board.lookup(DOMAIN, event)
                self.assertEqual(self.board.validate(expected, app.U64), "ok")
                self.assertEqual(self.reader.validate(expected, app.U64), "ok")
                self.compare(event)

        def test_failed_read_releases_lock(self):
            self.board.publish(self.base, lambda: X)
            del self.board.visible
            with self.assertRaises(AttributeError):
                self.reader.lookup(DOMAIN, X)
            self.assertFalse(self.board.lock.locked())

        def test_reader_during_post_install_mark(self):
            self.board.publish(self.base, lambda: X)
            old = self.reader.lookup(DOMAIN, X)
            state = self.engine.advance(DOMAIN, 33, X + 100, ())
            entered, finish = Event(), Event()

            def stamp():
                if self.board.current.snapshot is state:
                    entered.set()
                    if not finish.wait(5):
                        raise TimeoutError("test writer did not resume")
                    return X + 300
                return X + 100

            writer = Thread(target=self.board.publish, args=(state, stamp))
            writer.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.reader.lookup(DOMAIN, X + 200).status, "busy")
                self.assertEqual(self.reader.validate(old, X + 200), "busy")
            finally:
                finish.set()
                writer.join(5)
            self.assertFalse(writer.is_alive())
            self.assertEqual(self.reader.validate(old, X + 300), "replaced")
            self.assertEqual(self.compare(X + 200).status, "unpublished")
            self.assertEqual(self.compare(X + 300).status, "holdover")

        def test_single_interval_and_wide_products(self):
            rng = Random(1310)
            for i in range(2048):
                # Include points outside the overlap, signed-word boundaries
                # and rates whose product overflows an unsigned machine word.
                base = rng.choice([-X + 1, 10**18, 2**63 - 1, app.U64 - X - 10**10])
                r = rng.choice(
                    [
                        F(1, 10000),
                        F(-1, 10000),
                        F(0),
                        F(10**14 + 9, 10**19 + 59),
                        F(-(10**13) - 3, 10**18 + 1),
                    ]
                )
                x, y = sorted(rng.sample(range(-399999, 400000), 2))
                radius = max(abs(x), abs(y))
                end = X + app.lifetime(radius, r)
                s = replace(
                    self.base,
                    pieces=((base + x, base + y),),
                    offset=base,
                    radius=radius,
                    rate=r,
                    expiry=end,
                )
                b = app.Board(DOMAIN)
                b.publish(s, lambda: X)
                reader = native.Reader(b, lib)
                for e in (X, rng.randrange(X, end), end - 1, end):
                    self.assertEqual(reader.lookup(DOMAIN, e), b.lookup(DOMAIN, e))

        def test_utc_range(self):
            for total in (0, 1, app.U64, app.U64 + 1):
                y = total - X
                s = replace(
                    self.base,
                    offset=y,
                    pieces=((y - self.base.radius, y + self.base.radius),),
                )
                board = app.Board(DOMAIN)
                board.publish(s, lambda: X)
                reader = native.Reader(board, lib)
                if total in (0, app.U64 + 1):
                    for path in (board, reader):
                        with self.assertRaises(ValueError):
                            path.lookup(DOMAIN, X)
                else:
                    self.assertEqual(board.lookup(DOMAIN, X), reader.lookup(DOMAIN, X))

    return Reader


if __name__ == "__main__":
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(suite(Path(sys.argv[1])))
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful())
