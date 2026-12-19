"""B9 selector conformance and read-only smoke on a matching MSVC host."""

import ctypes as ct
import os
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

from verification import compact as c


def vector(n: int = 7) -> list[list[int]]:
    return [[10 + 2 * i, 10 + 2 * i, c.EPOCH + i] for i in range(n)]


class Contract(unittest.TestCase):
    def test_tie_and_equal_ticks(self):
        data = vector(8)
        values = c.expand(data, 1)
        result = c.choose(values[1:])
        self.assertEqual(result, (0, 1200, 1200, 1200, 100))
        self.assertEqual(c.consume(1000, result), (*result, 2400, -200, 400))
        self.assertEqual(c.recover(values), data)

    def test_nonwinner_and_lattice(self):
        for pos, bad in [(0, -1), (1, 0), (2, c.EPOCH - 1), (2, 2**64), (0, True)]:
            data = vector()
            data[-1][pos] = bad
            with self.assertRaises(ValueError):
                c.expand(data, 0)
        for raw in [vector(6), vector(8), vector() + [[]]]:
            with self.assertRaises(ValueError):
                c.expand(raw, 0)
        with self.assertRaises(ValueError):
            c.recover([(1, 100, 100)])
        for hz in (0, 3, 3_125_000, 10_000_000.0, 10_000_001):
            with self.assertRaises(ValueError):
                c.check_hz(hz)


@unittest.skipUnless(
    os.name == "nt" and os.environ.get("WIFI_TIME_NATIVE_CC"),
    "matching Windows MSVC required",
)
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.native, cls.details = c.build(Path(tmp.name) / "native")
        cls.addClassCleanup(cls.native.close)

    def test_conformance(self):
        rng = random.Random(20261217)
        out = (ct.c_uint64 * 5)()
        for k in range(2048):
            n = k % 2
            tick = rng.randrange(10**14)
            data = []
            for j in range(n + 7):
                end = tick + rng.randrange(4)
                data.append([tick, end, c.EPOCH + rng.randrange(10**15)])
                tick = end
            words = (ct.c_uint64 * 27)(*sum(data, []))
            self.assertEqual(self.native.select(n, words, 27, out, 5, c.HZ), 1)
            ns = [(a * 100, b * 100, (w - c.EPOCH) * 100) for a, b, w in data[n:]]
            i = min(range(7), key=lambda j: ns[j][1] - ns[j][0])
            self.assertEqual(tuple(out), (i, ns[0][0], *ns[i]))

    def test_declines_invalid_abi_and_bad_final_read(self):
        out = (ct.c_uint64 * 5)()
        words = (ct.c_uint64 * 27)(*sum(vector(), []))
        select = self.native.select
        for bad in [
            (2, words, 27, out, 5, c.HZ),
            (0, None, 27, out, 5, c.HZ),
            (0, words, 26, out, 5, c.HZ),
            (0, words, 27, None, 5, c.HZ),
            (0, words, 27, out, 4, c.HZ),
            (0, words, 27, out, 5, 3_125_000),
        ]:
            self.assertEqual(select(*bad), 0)
        self.assertFalse(self.native.loop(1, words, 27, out, 5, c.HZ, 32))
        self.assertFalse(self.native.loop(0, words, 27, out, 5, c.HZ, 0))
        for pos, bad in [(18, 0), (19, 2**64 - 1), (20, c.EPOCH - 1), (20, 2**64 - 1)]:
            old, words[pos] = words[pos], bad
            self.assertEqual(select(0, words, 27, out, 5, c.HZ), 0)
            words[pos] = old

    def test_all_paths(self):
        from utc_quorum.exchange import qpc_ns, wall_ns

        for path in c.PATHS:
            for key in c.VARIANTS:
                saved, triples = c.transaction(self.native, path, key, qpc_ns, wall_ns)
                self.assertEqual(len(triples), 7)
                self.assertEqual(saved["result"][:5], list(c.choose(triples)))
                self.assertLessEqual(saved["ready"], saved["audit"])
        for key in c.VARIANTS:
            rows = c.batch(self.native, key, qpc_ns)
            self.assertEqual(len(rows["raw"]), 32)
            self.assertEqual(len(rows["selected"]), 32)
