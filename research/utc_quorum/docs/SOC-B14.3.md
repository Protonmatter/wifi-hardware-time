# B14.3 • Reproduce a SoC-assisted station clock

[Technical plan](EXPERIMENT-B14.3.md) · [Results](FINDINGS-B14.3.md) · [Clock assumptions](../../../docs/clock-models/tsf-mathematics.md) · [Original experiment](../../../docs/acquisition/sub-millisecond-qualification-2026-10-10.md)

## Purpose and limits

The Qualcomm timing report contains a station TSF and a SoC timer. B14.3 asks whether the second tag helps place the first on the Windows performance counter (QPC). It uses the existing five October campaigns, with the full-recording screen and its 100 ppm freshness prior. No other recording may be substituted. Full-history access is needed only for the historical study. The public controls run with Python 3.11+ and the standard library.

Run from `research/utc_quorum` as a standard user. Choose a new private output under an existing parent. These commands do not start a sampler, query an adapter, contact a time server or change any clock.

```powershell
python -B -W error -m unittest tests.test_soc_clock tests.test_soc_predict tests.test_soc_study -q
python -B -W error -m verification.soc_study --simulate --output ./soc-control.json
```

For historical replay set `$S1` through `$S5` to the five original persistent-session directories, each once, in any order. The trusted full repository at `--wht` must have the pinned validator Git objects locally. Use the same unmodified archived bytes, including the schedule, session, receipts, observer records and any workload sidecar.

```powershell
python -B -W error -m verification.soc_study --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./soc-history.json
$code = $LASTEXITCODE
if ($code -in 0,3) {
    $report = Get-Content -LiteralPath ./soc-history.json -Raw | ConvertFrom-Json
    $report.historical.sessions | ForEach-Object {
        [pscustomobject]@{
            Requests = $_.requests
            Settled = $_.grids.reset.aligned.settled
            MedianNs = $_.grids.reset.aligned.median_ns
            ShiftedMedianNs = $_.grids.reset.shifted.median_ns
            Within100Us = $_.grids.reset.aligned.under_100
        }
    }
}
```

| Exit | Interpretation |
|---|---|
| 0 | Controls passed or all historical numerical gates passed with no submission-window counterexample found. Physical qualification stays false. |
| 1 | A mathematical control or original baseline disagreed. Inspect the code and source identity. |
| 2 | Invalid evidence, unsupported clock relationship, missing Git object, invalid arguments or storage failure. Inspect inputs and use a new output name. |
| 3 | Completed historical diagnostic with a held decision. This is the expected result for the original five recordings. |

The historical path extracts digest-checked validator code into a temporary directory, reads the original sessions and creates one exclusive JSON file. Never execute a file supplied in a recording. Interrupted output is unqualified. No Windows rollback is required. Revert the milestone together with the generated indexes to withdraw the analysis.

## What each module does

- [soc_study.py](../verification/soc_study.py) checks lengths and the five known source identities, runs the [pinned reader](../clock_observer/station.py) and rebinds the raw group to its screened TSF, host bracket and availability. Both the action-4 command and report belong to the same virtual interface. The lower 32 bits of TSF minus SoC must reproduce the delay field. Structural matching still lacks a firmware transaction identifier. The source digest, plan digest, recording digests, condition labels and original baseline checks travel with the report.
- [soc_clock.py](../clock_observer/soc_clock.py) maintains a convex set of compatible rates and phases with rational arithmetic. In units of QPC ticks, tag S stands for [S,S+1] and the host bracket for [L,U+1]. For positive rate a, each point imposes `L − a(S+1) ≤ b ≤ U+1 − aS`. The first two disjoint windows bound a. Subsequent intersections clip the polygon, including zero-area edges and single vertices. Projection evaluates both counter-bin endpoints across all vertices, intersects the observation bracket and rounds outward. An empty intersection rejects the model. The nominal gap is reported in ticks. The slope limits are outward signed parts per trillion relative to ten ticks per SoC unit. A larger positive value indicates more QPC ticks per raw unit.
- [soc_predict.py](../clock_observer/soc_predict.py) compares five estimates of motion in each domain. Each prediction uses the most recent reported phase and the later SoC tag. The target TSF stays withheld. For QPC the starting anchor is the chosen bracket center. The nearest possible error can be zero for a wide bracket. The farthest possible error charges the entire distance to the farther endpoint. Neither establishes the real sampling instant. The Kalman and recursive regressions use 40 decimal digits. Rates are rounded to integer parts per trillion before extrapolation. Only point diagnostics use these estimates.
- [soc_replay.py](../clock_observer/soc_replay.py) converts the windows to station intervals on the original QPC grid and the same grid shifted by 500 ms. This cohort has serial delivery before the next submission. Reject a violation of this premise. Use the earliest complete bracket and eligible neighbors within ten seconds, as in [settlement v3](../../clock_models/settle.py). Event coordinates and reported availability remain fixed. A successful settlement may need a later observation. There is no live release path.

## Interpreting the JSON

Each `historical.sessions` entry holds a recording. Read the row's `planned`, `training`, `boundary`, `inconsistent` and `settled` counts before comparing distributions. Widths and point magnitudes are nearest ranks rounded up to integer ns. Strict sub-100 counts use unrounded values. The median ambiguity floor rounds down. The original publication rounded to nearest, so an outward summary can differ by one ns. Width convergence counts 60 consecutive supported grid events satisfying the median and tail limits as a block. A segment change clears the block even when it occurs between grid points. Convergence time includes the final report's availability, rounded up to a second from initial submission.

| Grid name | Information used |
|---|---|
| `original` | Original screened windows, unchanged 200 ppm rate and 25 µs jump allowance |
| `full` | One affine SoC set fitted on the entire recording. Optimistic retrospective diagnostic only. |
| `held_out`, `held_out_raw` | Freeze after the first half of accepted reports. Score only events whose entire neighborhood is in the second half. The raw comparator uses the same exclusion rule. |
| `prefix` | Fit through the preceding tag. Intersect the new SoC projection with its observed host window, then update for the next tag. Assume continuity through missed requests. |
| **`reset`** | **Primary test.** As above, starting over at a missing index or submission gap above three seconds. No bracket crosses a reset. The first two tags per segment keep their original windows. |
| `reset_full` | Retrospective separate fits within the same uninterrupted segments |
| `skew_10us` | Expand each full-fit projection by 10 µs before intersecting the original window, under the assumption that the SoC read is itself in that window. |
| `wander_5us` | Allow 5 µs departure from one straight line during both calibration and projection. |

`aligned` and `shifted` summarize station half-widths. `capture` summarizes the host placement half-widths at reports. `meets_thresholds` describes that grid only. Both phases of `reset` in both hours must pass for `historical.numeric_pass`. A model's clean fit cannot remove the independent ambiguity test.

For each segment the rates use a common 30-increment warm-up. Frozen keeps the first slope, rolling uses the most recent 30 increments, and piecewise may substitute a recent five-increment slope under the [plan's rule](EXPERIMENT-B14.3.md). Recursive least squares updates exponentially weighted intercept and slope normal equations. Kalman propagates phase by elapsed SoC time times rate, adds rate variance proportional to elapsed time, and updates both using measured phase. The two statistical models contribute rate only to the comparison. Relative TSF translation errors use raw reported integer differences. The target's SoC reading arrives in that report. No result forecasts a future tag from Windows alone.

## Ambiguity test

Take both counter-bin centers as simultaneous and assume no TSF jumps. Place each event at least 5 µs inside its permitted host interval. For the `command_hypothesis` variant also move the left edge to the matched driver command. That edge remains hypothetical. In integer picoseconds the admissible separation of consecutive events is the intersection of

```text
[1,000,037 × ΔS, 1,000,039 × ΔS]
[ceil(10^12 × ΔT / 1,000,200), floor(10^12 × ΔT / 999,800)]
```

Propagate the earliest and latest permitted instants forward, then back from the last sample. Verify both complete paths against all edges and windows. Interpolate the station counter along each trajectory at the same original QPC grid instant. If two answers differ by more than 200 µs, any one point estimate must be more than 100 µs away in at least one of these possible histories. These paths are witnesses under a declared rate range, not observations of an actual oscillator. If no such pair can be built, the test has not demonstrated accuracy either.

No absolute coordinates, individual device identifiers or private records are required in the public results. Keep the firmware co-capture assumption and the independent AP and UTC reference requirements open.
