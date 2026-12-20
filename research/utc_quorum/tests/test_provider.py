"""Causal B10 provider controls. Live checks use only the optional Windows toolchain."""

from dataclasses import replace
from fractions import Fraction
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clock_observer.model import NS, SCALE, Model
from clock_observer import provider as p
from tests.test_clock_observer import row
from verification import compact as c


class Local(unittest.TestCase):
    def test_forecast_is_a_wall_coordinate(self):
        s = p.State()
        self.assertIsNone(s.predict(0, 100))
        a = row(0, adjusted=10_000_003)
        s.push(a)
        self.assertIsNone(s.predict(1, NS + 500))
        s.returned(NS + 500)
        self.assertIsNone(s.predict(1, NS + 499))
        e = NS + 200_000_000
        exact = Fraction(a.best[2]) * SCALE + a.ratio * 200_000_000 * SCALE
        self.assertEqual(s.predict(1, e), round(exact))
        self.assertIsNone(s.predict(2, e))
        self.assertIsNone(s.predict(1, a.best[0] + NS))
        self.assertIsNotNone(s.predict(1, a.best[0] + NS - 1))

    def test_target_rate_does_not_predict_itself(self):
        a = row(0, adjusted=10_001_003)
        b = row(1, -25000)
        result = p.residual(a, b)
        self.assertEqual(result, p.residual(a, replace(b, adjusted=9_999_000)))
        delta = (b.best[2] - a.best[2]) - a.ratio * 250_000_000
        self.assertEqual(result["center_fs"], round(delta * SCALE))
        self.assertLessEqual(result["low_fs"], (delta - a.ratio * 200) * SCALE)
        self.assertGreaterEqual(
            result["padded_high_fs"], (delta + a.ratio * 400 + 200) * SCALE
        )

    def test_disabled_and_stalled_not_reused(self):
        for a in (
            row(0, disabled=True),
            row(0, error=5),
            row(0, nominal=0),
            row(0, available=NS + 5_000_300),
        ):
            s = p.State()
            s.push(a)
            s.returned(a.available + 100)
            self.assertIsNone(s.predict(1, NS + 100_000_000))

    def test_selection_and_boundary(self):
        a = row(0)
        b = row(1)
        selected = p.view(b, (1, a.available, *b.best))
        model = Model()
        model.push(a)
        self.assertEqual(model.push(selected).reason, "availability_overlap")
        for bad in ((7, 0, *b.best), (False, 0, *b.best), (0, b.best[0] + 1, *b.best)):
            with self.assertRaises(ValueError):
                p.view(b, bad)

    @unittest.skipUnless(
        os.name == "nt" and os.environ.get("WIFI_TIME_NATIVE_CC"),
        "matching Windows MSVC required",
    )
    def test_integrated_provider(self):
        with TemporaryDirectory() as tmp:
            native, _ = c.build(Path(tmp) / "native")
            try:
                for path in p.PATHS:
                    live = p.Live(path, native)
                    model = Model()
                    for i in range(2):
                        start = live.clock.now()
                        update = live.read(i, start)
                        ready = live.clock.now()
                        live.state.returned(ready)
                        saved = live.audit(update, ready)
                        raw = p.restore(saved)
                        self.assertEqual(model.push(raw), update.point)
                        self.assertEqual(i == 0, update.forecast_fs is None)
                        self.assertLessEqual(saved["available"], ready)
                        self.assertLessEqual(ready, saved["audit"])
            finally:
                native.close()
