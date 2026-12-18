"""B8 budget boundaries. Appraisal may never qualify a synthetic or unreviewed path."""

import unittest
from fractions import Fraction as F
from clock_observer.capture import sha
from clock_observer.timing_budget import allocation, resolution, assess, BASE


class BudgetTests(unittest.TestCase):
    def fixture(self):
        files = {k: (k + " synthetic").encode() for k in BASE}
        context = dict(boot="B", epoch="E", event="T")
        components = {
            k: dict(
                **context,
                bias_ns=0,
                half_width_ns=n,
                reviewed=True,
                source_sha256=sha(files[k]),
            )
            for k, n in BASE.items()
        }
        return dict(
            schema="wht/timing-budget-v1",
            kind="synthetic",
            route="station_application",
            **context,
            independent_reference=True,
            components=components,
        ), files

    def test_unavailable_never_zero(self):
        self.assertIsNone(allocation()["bound_ns"])
        a, f = self.fixture()
        del a["components"]["station"]
        report = assess(a, f)
        self.assertIsNone(report["within_allocations"])
        self.assertIsNone(report["bound_ns"])
        self.assertEqual(report["missing"], ["station"])

    def test_absent_reference_preserves_a_negative_declaration(self):
        a, f = self.fixture()
        a["independent_reference"] = False
        with self.assertRaises(ValueError):
            assess(a, f)
        a["components"]["reference"] = None
        r = assess(a, f)
        self.assertIsNone(r["within_allocations"])
        self.assertEqual(r["missing"], ["reference"])
        a["independent_reference"] = 0
        with self.assertRaises(ValueError):
            assess(a, f)

    def test_exact_margin_no_bias_cancellation(self):
        a, f = self.fixture()
        r = assess(a, f)
        self.assertTrue(r["within_allocations"])
        self.assertEqual(r["bound_ns"], 850000)
        self.assertEqual(r["headroom_ns"], 150000)
        self.assertFalse(r["campaign_pass"])
        self.assertIsNone(r["utc_accuracy_ns"])
        a["components"]["station"]["bias_ns"] = 1
        a["components"]["network"]["bias_ns"] = -1
        r = assess(a, f)
        self.assertFalse(r["within_allocations"])
        self.assertEqual(r["bound_ns"], 850002)

    def test_route_double_count_and_provenance(self):
        a, f = self.fixture()
        a["route"] = "station_qpc"
        with self.assertRaises(ValueError):
            assess(a, f)
        del a["components"]["windows"]
        self.assertEqual(assess(a, f)["bound_ns"], 800000)
        for change in (
            dict(epoch="elsewhere"),
            dict(boot="other"),
            dict(event="earlier"),
            dict(reviewed=1),
            dict(bias_ns=True),
            dict(half_width_ns=-1),
            dict(source_sha256="wrong"),
        ):
            a, f = self.fixture()
            a["components"]["station"].update(change)
            with self.assertRaises(ValueError):
                assess(a, f)
        a, f = self.fixture()
        f["network"] = b"changed"
        with self.assertRaises(ValueError):
            assess(a, f)

    def test_strict_tie_and_just_over(self):
        r = resolution([F(0), F(20), F(20000001, 1000000), F(50)])
        self.assertEqual(r["separable"]["10"], 2)
        self.assertEqual(r["separable"]["25"], 0)
        self.assertEqual(r["separable"]["0"], 3)
        self.assertEqual(r["separable"]["1"], 3)
