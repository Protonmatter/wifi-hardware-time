"""B8 fixed batch, native limits, conversion and call roles."""

import ctypes as ct
import os
from pathlib import Path
import tempfile
import unittest

from verification import burst


class NativeBatch(unittest.TestCase):
    def test_fixed_arms_and_numeric_conversion(self):
        self.assertEqual(len(burst.VARIANTS), 8)
        self.assertEqual(burst.ticks(3, 7), 428571428)
        self.assertEqual(burst.wall(116444736000000001), 100)
        for v in ("unknown", -1, None):
            with self.assertRaises(ValueError):
                burst.resolve(v)

    def test_equivalent_python_counts(self):
        for key in burst.VARIANTS:
            now = iter(range(1000))

            def q():
                return next(now)

            def w():
                return q() + 10**12

            sleeps: list[int] = []
            pre, reads = burst.python_batch(key, q, w, sleeps.append)
            self.assertEqual(sleeps, [int(key[-1])] if key[-1].isdigit() else [])
            self.assertEqual(len(reads), 7)
            self.assertEqual(len(pre), burst.resolve(key)[0])
            if key.startswith("qpc"):
                self.assertTrue(pre[0][0] <= pre[0][2] <= pre[0][1])
            else:
                self.assertTrue(all(x[2] > 10**11 for x in pre))

    @unittest.skipUnless(
        os.name == "nt" and os.environ.get("WIFI_TIME_NATIVE_CC"),
        "MSVC environment required",
    )
    def test_compiled_windows_abi(self):
        with tempfile.TemporaryDirectory() as d:
            lib, info = burst.build(Path(d) / "build")
            self.assertEqual(len(info["binary_sha256"]), 64)
            buf = (ct.c_uint64 * 27)()
            for arm, n in ((8, 27), (200, 27), (1, 26), (0, 28)):
                self.assertEqual(lib.function(arm, buf, n), 0)
            self.assertEqual(lib.function(0, None, 27), 0)
            for key in burst.VARIANTS:
                pre, reads = lib.batch(key, lib.hz)
                self.assertEqual(len(reads), 7)
                self.assertEqual(len(pre), burst.resolve(key)[0])
                self.assertTrue(all(a <= b for a, b, _ in pre + reads))
                self.assertTrue(all(w > 10**18 for _, _, w in reads))
            with self.assertRaises(FileExistsError):
                burst.build(Path(d) / "build")
            lib.close()
