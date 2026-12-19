# B14.2 • Replaying residual frequency and holdover

[Plan](EXPERIMENT-B14.2.md) · [Findings](FINDINGS-B14.2.md) · [Independent hardware requirements](HARDWARE-B14.1.md) · [B13.2 stability](FINDINGS-B13.2.md)

## When to use this study

Use this offline study to compare relative clock predictions, inspect where an adaptive choice hurts, and test the consequences of aging a proposed guard. The target of each experiment matters.

| Report field | Target | What can enter the estimate |
|---|---|---|
| Windows `open` | Elapsed Windows wall time minus elapsed QPC time | History available before the first read of the starting event |
| Windows `assisted` | The same movement after subtracting the adjustment integral | A frozen residual estimate plus adjustment changes observed as their queries return |
| Station `open` | Station TSF elapsed time minus QPC elapsed time | Previously delivered, screened station evidence in that recording |
| `synthetic` | Known generated trajectories, including invisible changes | Visible training spans only. Future truth is reserved for scoring. |

There is no synchronized external reference in the historical cohort. Windows values cannot be used as independent UTC labels. Keep station recordings separate from the Windows runs. The upstream TSF association and freshness screen is an offline condition on the data. A successful prediction on that subset does not qualify the hardware clock.

## Reproduce

Run from `research/utc_quorum` on a trusted full-history checkout. Use Python 3.11 or later, standard privileges and new private output paths under existing parents. The simulator and targeted tests require no private inputs. The historical command reads original private evidence and a pinned offline validator from the local Git object database. It neither starts an observer nor loads an image from the recordings.

```powershell
python -B -W error -m unittest tests.test_residual tests.test_residual_series tests.test_residual_study -q
python -B -W error -m verification.residual_study --simulate --output ./residual-example.json
```

The historical command requires all of the following. Supply your own private paths for the PowerShell variables.

| Argument | Input |
|---|---|
| `--b1` | B1 parent with original idle and loaded subdirectories |
| `--trial`, `--watch` | Linked B8 six-period trial and passive monitor directories |
| `--local` | The original B13.3 local folder with trial, receipt and three periods |
| `--wht` | Full repository root. Must contain the pinned Git objects used by the station reader. |
| `--station` | Exactly five original persistent station folders as separate arguments, in any order |
| `--output` | New path for the versioned JSON report |

```powershell
python -B -W error -m verification.residual_study --b1 "$B1" --trial "$B8" --watch "$Watch" --local "$Local" --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./residual-history.json
$code = $LASTEXITCODE
if ($code -in 0,3) {
    $report = Get-Content -Raw -LiteralPath ./residual-history.json | ConvertFrom-Json
    $report.history.unsupported
    $report.history.decision
} else {
    throw "Residual study failed with exit $code"
}
```

- **0** means the requested simulator or historical coverage checks completed. Inspect the model decisions independently.
- **1** indicates a numerical or reconstructed release disagreement.
- **2** indicates invalid arguments, missing or changed evidence, an unavailable dependency or storage failure. Keep the original input intact and choose a new output name. Never reuse a partial report.
- **3** means the study wrote a diagnostic with insufficient support. Require a scored pair at every horizon in each primary recording and at the first lag in every secondary recording. The preserved historical cohort returns **3** because the 146-request station recording lacks a continuous training span. Do not shorten warm-up or bridge gaps to force success.

An unsupported subset does not erase the other diagnostics. The JSON fields `campaign_pass` and `change_guard` remain false. The fields `calibrated_rate_ppm` and `utc_error_ns` remain null. No action here changes Windows, a service, a driver, a live clock or the acquired files. To undo the software change, revert the milestone and regenerated indexes together. Restore only the touched handbook files from their snapshot after checking for intervening changes.

## Implementation and evidence

- [residual.py](../clock_observer/residual.py) implements span arithmetic, fitting, signed scoring, pairwise comparisons and guard aging. The rate fit has no target argument.
- [residual_series.py](../clock_observer/residual_series.py) builds segmented series, prepares all choices before scoring, checks receipt order and counts every grid position. Each decision records the selected rate, alternative slopes, empirical allowance, last available adjustment, trailing wall rate and observed lead. Only an aggregate digest and statistics are published.
- [residual_study.py](../verification/residual_study.py) enforces the cohort, source pins and exclusive output. The B1 and B8 identities come from [stability_study.py](../verification/stability_study.py). It verifies the original B13.3 outer digest, reconstructs the generated publications through [reference_replay.py](../verification/reference_replay.py) and binds the second read of each period to the same receipt. The five distinct station manifests and their private contents are checked by [station.py](../clock_observer/station.py). The aggregate order is deterministic.
- [residual_fixture.py](../verification/residual_fixture.py) constructs training spans, separates them from future labels and injects a known adjustment change. No simulation can be supplied as historical evidence through the CLI.

`wht/residual-study-v1` records SHA-256 fingerprints of the plan, principal implementation files and each prepared forecast sequence. These aid reproducibility. They do not authenticate hardware provenance. The B8 worker ledger and power status partition the evidence for offline comparison. Use the later of adjustment and required status availability. A worker label cannot alter a rate except by resetting the segment.

### Estimator and cut

For a start at scheduled slot i, take history through i−1 only. Require all relevant returns strictly before the first read at i. A late receipt withholds that cut. Preserve the initially frozen slope until a real segment reset. The start reading and its adjustment are excluded from the fit. The ending reading defines the score. Its subsequent adjustment is excluded even in assisted mode. The actual elapsed duration scales the preselected rate during evaluation.

Each training set has six consecutive blocks of five seconds, or five request positions for TSF. Rate estimates use the measured durations. The six endpoints and the beginning of the first block define 30 units of history. Windows needs an additional previous sample to establish the rate active at the first training midpoint. No borrowing at a reset. The grid is one second on B1 and B8, every 250 ms on B13.3 and every requested position on the station path.

- **Baseline** uses zero residual correction. In open Windows mode this freezes the most recent adjustment. In assisted mode it integrates the reported changes at availability.
- **Frozen** retains the first eligible 30-unit residual fit in a segment. The last known Windows adjustment is still taken afresh at each open cut.
- **Rolling** fits a single residual slope between the ends of the preceding 30-unit span.
- **Adaptive** uses the rolling slope unless the final five-unit rate interval is disjoint from the preceding 25-unit rate interval. Only then does it switch to the short fit. Touching intervals keep the long fit.
- **Raw rolling** extrapolates the preceding 30 s of measured Windows wall movement without using the adjustment integral. This additional comparator applies only to open Windows forecasts.

The nominal component is one unit of elapsed time per QPC unit. The slow residual and adaptive departure are identifiable relative to the selected observation channel. They may include read placement, actuation latency and reference motion. They cannot isolate quartz frequency bias. The selector's uncertainty test describes past incompatibility. It says nothing about persistence of that change.

### Exact calculations

Use integer femtoseconds as a calculation unit and parts per trillion for rates. One ppm equals 1,000,000 ppt. Let D be the measured QPC duration and P its timing uncertainty. Windows raw movement O is wall change less D. For assisted scoring the residual Y is O less the piecewise integral of nominal divided by adjusted frequency minus one. Split at actual query returns. Use the same [B13.2 integral and perturbation assumptions](EXPERIMENT-B13.2.md). A model epoch supplies validity. Its whole-step prediction is not substituted for this integral.

With rate r expressed as a dimensionless fraction and U the residual uncertainty at zero correction, the forecast error has center Y − rD and radius U + |r|P. Compare the full interval before rounding a point result. Estimate the rate by rounding Y/D to nearest-even ppt. The training radius about that rate is the upward-rounded sum of absolute center error and interval radius divided by D − P. Reject D ≤ P. For Windows, P includes both read half-widths and 200 ns. The assisted charge also includes the initial ratio, total rate variation, return timing and integration rounding. The adjustment's physical effective instant is unverified.

For station data, use the raw QPC brackets and a tick of difference uncertainty, plus 1 µs of relative TSF quantization. The interval formula conservatively treats the nominal duration and correction placement contributions separately. Require contiguous sequence, increasing ticks, causal receipt and a maximum three seconds between adjacent request starts. A wider elapsed gap breaks the segment even if the sequence is consecutive. The earlier screening already applies a 100 ppm relative freshness prior. The displayed lags are request counts, including where cadence differs from one second.

### Aging, comparison and safety

The empirical allowance E is the largest possible magnitude of the rate discrepancy between the selected slope and any of the six completed blocks under their stated perturbations, floored at 2 ppm. No target enters E. With E in ppt and age t in ns, compute

```text
aged guard        = g + ceil(t × E / 10^12)
last valid age    = floor((400000 − g) × 10^12 / E)
first invalid age = last valid age + 1
```

This is a hypothetical **total** residual-growth rule. The active clock still charges 100 ppm plus absolute fitted motion using separate ceilings. The experiment cannot renew a publication. The illustrative guard is 127,026 ns. B13.3 separately uses each simulated released guard and the actual application event coordinates. A later successful lookup may use a newer publication.

- `cuts` counts grid readiness. Per horizon, `disposition` counts a missing scheduled end first, then an unavailable fit, an unsupported target or a scored pair. Unavailable fields in sparse counters have count zero. Empty summary statistics are null or an empty methods map.
- `error_ns` describes signed truth-minus-prediction points. `upper_ns` describes the outward upper magnitude. `median2` is twice the signed median. The absolute p95 uses nearest rank. `adaptive_vs` counts paired absolute-error wins, ties and losses before rounding.
- `at_2ppm` compares the entire interval with the whole-ns tolerance at actual duration. Covered means fully inside, violated means wholly outside and unresolved means overlap without containment. `empirical_movement` uses E on the residual or station channel. `empirical_open_control` is an additional negative control applying the assisted allowance to the open prediction. It did not enter the advancement rule.
- `illustrative_budget` separates capacity alone from both capacity and movement containment. `synthetic_releases` distinguishes withheld starts, endpoint statuses and original publication expiry. `by_worker` displays both lanes even for a stratum with zero support.
- For each Windows lane, advance only if adaptive p95 point and p95 upper magnitude beat every competing method and the maximum point magnitude is no worse, at both 5 and 60 s on all three primary recordings. No retrospective threshold tuning. This is a local model-selection rule. No comparison qualifies a physical rate or clock.
