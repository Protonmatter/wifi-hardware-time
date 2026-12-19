"""B4 arithmetic, evidence controls and known independent offsets. Offline only."""

from dataclasses import replace
from unittest import TestCase
from fractions import Fraction as F

from clock_observer import cost
from clock_observer.cost_evidence import Arm, validate_waits
from clock_observer.model import NS, SCALE
from clock_observer.polling import POLICIES
from tests.test_transitions_series import synthetic as b3_series
from verification.cost_reference import compare
from verification.cost_replay import thin


def synthetic(seconds):
    series = b3_series(seconds)
    series.record.plan["seconds"] = seconds
    return series


def cell():
    return dict(
        cost=dict(cycles=50, waits=50, elapsed_twice_ns=2 * NS, missed=0),
        covered=True,
        lower_p95_runs=4,
        scores=dict(selected=dict(p95_fs=99, peak_fs=300), sparse=dict(p95_fs=100, peak_fs=300)),
    )


def matrix():
    cells = {k: {name: cell() for name in POLICIES} for k in ("idle", "loaded")}
    for g in cells.values():
        g["ms5"]["cost"].update(cycles=100, waits=100)
    return cells


class Comparisons(TestCase):
    def test_cost_boundary_and_pareto_selection(self):
        cells = matrix()
        self.assertEqual(cost.classify(cells)["selected"], "ms50")
        cells["idle"]["ms50"]["cost"]["waits"] = 51
        cells["loaded"]["ms20"]["cost"]["missed"] = 1
        cells["idle"]["ms10"]["scores"]["selected"]["peak_fs"] = 301
        self.assertEqual(cost.classify(cells)["selected"], "adaptive")
        cells["loaded"]["adaptive"]["lower_p95_runs"] = 3
        self.assertIsNone(cost.classify(cells)["selected"])
        cells["idle"]["ms50"]["covered"] = False
        self.assertFalse(cost.classify(cells)["sufficient"])

    def test_exact_cost_and_zero_reference(self):
        cells = matrix()
        # Too close to 1/2 to distinguish with a binary64 score.
        cells["idle"]["ms5"]["cost"]["cycles"] = 2**56
        cells["idle"]["ms50"]["cost"]["cycles"] = 2**55 + 1
        cells["idle"]["ms20"]["cost"]["cycles"] = 2**55
        cost.classify(cells)
        self.assertFalse(cells["idle"]["ms50"]["cost_ok"])
        self.assertTrue(cells["idle"]["ms20"]["cost_ok"])
        cells["idle"]["ms5"]["cost"]["cycles"] = 0
        d = cost.classify(cells)
        self.assertFalse(d["sufficient"])
        self.assertIsNone(d["selected"])

    def test_no_queries_is_exact_tie(self):
        rec = synthetic(2).record
        series = [[] for row in rec.rows]
        seconds, gaps = cost.score(rec, series, "base")
        self.assertTrue(all(s["bracket"] == "equal" for s in seconds))
        self.assertTrue(all(s["sparse"] == s["selected"] for s in seconds))
        self.assertEqual(gaps, [NS // 4] * 8)
        self.assertEqual(sum(s["status"] == "no_extra_change" for s in cost.changes(rec, series, "base")), 1)

    def test_changes_and_gaps(self):
        series = synthetic(2)
        r, q = series.record, series.before
        a = cost.score(r, q, "ms10")[0]
        self.assertEqual(a[0]["bracket"], "smaller")
        self.assertEqual(a[1]["bracket"], "equal")
        self.assertEqual(cost.changes(r, q, "ms10")[1]["status"], "simple")
        original = q[2].copy()
        q[2][1] = replace(q[2][1], nominal=1234567)
        self.assertEqual(cost.changes(r, q, "ms10")[1]["status"], "multiple")
        q[2] = original.copy()
        del q[2][3:6]
        self.assertEqual(cost.score(r, q, "ms10")[0][0]["reason"], "query_gap")
        self.assertEqual(cost.score(r, q, "ms10")[0][1], a[1])
        q[2] = original.copy()
        q[2][-1] = replace(q[2][-1], nominal=10**6)
        self.assertEqual(cost.score(r, q, "ms10")[0][0]["reason"], "guard_disagreement")
        q[2][-1] = replace(q[2][-1], error=5)
        self.assertEqual(cost.score(r, q, "ms10")[0][0]["reason"], "invalid_query")

    def test_asof_never_uses_future_return(self):
        series = synthetic(1)
        start, end = series.record.rows[0], series.record.rows[-1]
        past = series.before[2]
        a = cost._compare(start, end, dict(sparse=[], selected=past))
        late = replace(past[-1], begin=end.best[0] - 500, available=end.best[1] + 1, nominal=4)
        b = cost._compare(start, end, dict(sparse=[], selected=[*past, late]))
        self.assertEqual(a, b)
        self.assertEqual(a["selected"]["residual_fs"], 100 * SCALE)

    def test_thinning_is_causal_and_only_keeps_real_queries(self):
        s = synthetic(3)
        out = thin(s, "adaptive")
        self.assertEqual(thin(s, "ms5"), s.before)
        self.assertTrue(all(not part for part in thin(s, "base")))
        self.assertTrue(all(q in batch for chosen, batch in zip(out, s.before) for q in chosen))
        self.assertEqual(
            out[:7],
            thin(
                replace(s, record=replace(s.record, rows=s.record.rows[:7]), before=s.before[:7]), "adaptive"
            ),
        )

    def test_deadline_mismatch_cannot_be_credited(self):
        r = synthetic(1).record
        waits = []
        for a, b in zip(r.rows, r.rows[1:]):
            end = b.reads[0][0]
            waits.append([a.available + 500, end - 500, end - 100, end - 500])
        arm = Arm("base", r, [[] for _ in r.rows], waits, {}, {})
        validate_waits(arm)
        waits[0][1] -= 1
        with self.assertRaises(ValueError):
            validate_waits(arm)

    def test_absolute_reference_retains_epoch_bias(self):
        r = synthetic(1).record
        r.plan.update(id="one", qpc_hz=10**7)
        arm = Arm("base", r, [[] for _ in r.rows], [], {}, {})
        # Predict the local target then supply an independently offset
        # synthetic interval, including its calibration allowance.
        result = cost.score(r, arm.before, "base")[0][0]["sparse"]
        predicted = F(r.rows[-1].best[2]) - F(result["residual_fs"], SCALE)
        utc = round(predicted) - 2_000_000
        point = dict(
            recording="one", second=0, target_twice_ns=r.rows[-1].q2, lo_utc_ns=utc - 20, hi_utc_ns=utc + 20
        )
        ref = dict(
            schema="wht/cost-reference-v1",
            kind="synthetic",
            trial_sha256="1" * 64,
            provenance_sha256="2" * 64,
            same_boot=True,
            independent_path=True,
            calibration_included=True,
            qpc_hz=10**7,
            samples=[point],
        )
        info = compare([arm], "1" * 64, ref)
        self.assertEqual(info["kind"], "synthetic")
        self.assertFalse(info["campaign_pass"])
        self.assertIsNone(info["utc_accuracy_ns"])
        bounds = info["samples"][0]["selected"]
        self.assertLess(bounds["error_low_fs"], 2_000_000 * SCALE)
        self.assertGreater(bounds["error_low_fs"], 1_999_000 * SCALE)
        self.assertGreater(bounds["error_high_fs"], 2_000_000 * SCALE)
        for changed in (
            dict(independent_path=False),
            dict(same_boot=False),
            dict(calibration_included=False),
            dict(samples=[point, point]),
            dict(qpc_hz=2),
            dict(samples=[dict(point, target_twice_ns=0)]),
        ):
            with self.assertRaises(ValueError):
                compare([arm], "1" * 64, dict(ref, **changed))
