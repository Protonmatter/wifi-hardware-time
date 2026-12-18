# B14.4B • Replay Qualcomm capture timing and latency

[Design](EXPERIMENT-B14.4B.md) · [Additional derivation](PHASE-BOUND-B14.4B.md) · [Findings](FINDINGS-B14.4B.md) · [Counter pairing](SOC-B14.3.md)

## What can be learned

A timestamp's physical location inside a Windows call is hidden. An earlier or later report can expose a change in that location. We test how well those **changes** can be explained, how far the whole trajectory can move without changing any observable, and what the current sampling schedule would allow if capture placement were known. No model exports a clock or changes a B14.3 interval. The terminal result is a versioned aggregate with `phase_identified=false`, `physical_bound_proven=false` and `utc_error_ns=null`.

## Run offline

Use Python 3.11+ from `research/utc_quorum` as a standard user. No extra runtime dependency, administrator privilege, instrument or device access is required. Use a fresh output filename under an existing private directory. The public commands are self-contained.

```powershell
python -B -W error -m unittest tests.test_capture_phase tests.test_phase_windows tests.test_phase_study -q
python -B -W error -m verification.phase_study --simulate --output ./phase-demo.json
```

The simulated data have a known one-quarter relationship between width change and pre-capture delay change. The zero-error translation and two admissible absolute timings are deliberate positive and negative controls. They carry no empirical calibration.

Historical mode also requires the local Git objects for the pinned verifier, a trusted full-history checkout and all five original station directories. Set `$S1` through `$S5` to those private paths. Their order has no effect.

```powershell
python -B -W error -m verification.phase_study --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./phase-history.json
$code = $LASTEXITCODE
if ($code -in 0,3) {
    $study = Get-Content -LiteralPath ./phase-history.json -Raw | ConvertFrom-Json
    $study.historical.sessions | ForEach-Object {
        $g = $_.geometry.coupled_oracle.shifted
        [pscustomobject]@{
            Requests = $_.requests
            Accepted = $_.accepted
            DelayChangeP95Ns = $_.local.methods.all.upper.p95_ns
            ConditionalFloorAtLeast100Us = $g.at_least_100
            Eligible = $g.eligible
        }
    }
}
```

| Exit | Interpretation |
|---|---|
| 0 | Controls succeeded, or the historical diagnostic passed its numerical conditions. No physical qualification follows. |
| 1 | Arithmetic or synthetic control disagreement. Inspect implementation and source hashes. |
| 2 | Refused inputs, invalid ordering, unsupported calibration, missing Git object or storage failure. Use original session files and a new output. |
| 3 | A completed study with insufficient evidence to advance. Expected on the historical cohort. |

The command reads local evidence and Git objects, extracts the digest-checked upstream validator temporarily and creates a single exclusive output. An interruption can leave partial output. Keep it separate and use a new path. No active radio query, packet transmission, clock adjustment or service operation occurs. Roll back the scoped B14.4B commit including its indexes if necessary. No endpoint rollback is required.

## Recorded times

[phase_study.py](../verification/phase_study.py) binds the B14.3 accepted reports to the requests, schedule, live event stream and beacon cache by their original digests. The verifier requires unique sessions, unchanged sidecars and raw counter arithmetic. Keep all requests in coverage and scope delay distributions to accepted reports. The original whole-session filter remains an offline condition. Missing or reordered records cannot be silently filled. Controller and scheduler timing follow [the persistent sampler](../../acquisition/persistent_sampler.py) and [the campaign writer](../../acquisition/run_bound_campaign.py).

| Mark | Meaning |
|---|---|
| L | QPC before actual submission |
| C | Driver action-4 command log |
| R | Driver report log, the original capture upper edge |
| I and K | Completion observed by the native caller, then controller receipt |
| E and D | Reader receipt of the report, then of its associated delay record |
| P | Recorded schedule processing mark |
| X | Physical instant when hardware sampled the counter, unobserved |

[capture_phase.py](../clock_observer/capture_phase.py) checks L ≤ C ≤ R ≤ E ≤ D and L ≤ I ≤ K ≤ P, with E ≤ P. No D versus P or R versus I order is assumed. A pair is available at max(K,D,R+1 tick). The diagnostic also waits for P. Each accepted observation must be complete before the next accepted submission. Only L→C→R→E→D is an additive chain here. Never add independently computed percentiles. All events use the same 10 MHz QPC. The final delay field is derived from the counter difference and supplies no independent event timestamp.

## How to interpret the delay models

Within each recording, separate the first floor(n/2) accepted rows from the second half before constructing consecutive triples. A missing index or interval above three seconds breaks support. No triple crosses the split. Freeze every weight before scoring. For the two hour-long sessions repeat with the weights from the other recording. Reusing test targets in the comparison does not produce more independent trials.

Let W = R − C and Y = X − C. Calculations convert QPC ticks to 100,000 ps each. Under an assumed simultaneous reading and the +37 to +39 ppm SoC-to-QPC conversion range, use

```text
Z = 1,000,038 × ΔS − 100,000 × ΔC
allowance = ΔS + 1,000,039 + 100,000 ps
point = |Z − model prediction of ΔY|
upper = point + allowance
```

The allowance covers the conversion range plus one raw SoC bin and one QPC tick. These are conditional discrepancies against a proxy. The current command participates in both the proxy and the width predictor. A coefficient is a predictive association. It cannot establish a hardware split. An additive phase shift cancels in every change.

- `command`, `midpoint`, `report` predict 0, 0.5 or 1 times ΔW. `fraction` estimates a coefficient by zero-intercept least squares on the training half, clipped to [0,1]. `necessary_fraction` intersects [0,1] with all fractions allowed by the individual test intervals. An empty intersection rules out a constant split under the assumptions.
- `ridge_width` and `ridge_submit` fit the changing width alone or with changing submission overhead. `all` adds changes in R→D delivery and L→I completion, the preceding width change, the previous TSF-minus-SoC increment, a prior SoC-to-command rate discrepancy scaled to one second and a signed circular proxy from the preceding TSF versus the last beacon read completed before that request. The hypothetical modulus is 102,400 µs. There is no verified physical beacon phase. Without a preceding cache entry the proxy contributes zero. `cached` counts available inputs.
- `omit_*` removes one predictor at a time. The solver scales columns by their training norm through an equivalent diagonal penalty of 1% of squared norm, excludes zero columns and uses rational coefficients. Reported millionths of coefficients are for inspection. Comparisons use unrounded values. `long` means the current command-to-report width exceeded the smaller of its previous two by more than 100 µs. It is a descriptive split only.
- A candidate must reduce upper p95 by at least 10% and keep the maximum no worse than the same test cell's strongest fixed reference. Select that reference by upper p95, maximum and name in that order. Require all four hour and transfer cells. Winning the change test alone cannot supply X.

## How to interpret the physical alternatives

[phase_windows.py](../clock_observer/phase_windows.py) constructs the two [B14.3 histories](SOC-B14.3.md#ambiguity-test) under identical logged inputs. It compares the same QPC grid and tests both at the returned times of in-range cached beacons. The one-sided check asks whether the advertised AP time exceeds the interpolated station time. It assumes a common clock for that check only. An old cache entry can easily satisfy it.

For each lower boundary, subtract a 5 µs margin from the report time and add a 5 µs margin at the start. The earliest feasible path maximizes slack to the upper edges. The minimum slack along that path is the largest constant forward translation preserving **every increment**. Moving one picosecond further must violate a constraint. This diagnostic assumes one continuous trajectory across accepted tags. Separately the prior-only interval replay restarts after each gap, widens changes by a full counter unit, uses no favorable 5 µs margins and never changes the 200 ppm station allowance or ±25 µs jump rule.

- `oracle` intersects individual v3 envelopes over every possible capture placement using all observations of a continuous segment. Empty overlap gives an inconclusive zero lower bound. No exact placement is observed.
- `coupled_oracle` adds the shared capture and SoC rate assumptions. The [supplemental derivation](PHASE-BOUND-B14.4B.md) gives a computable lower bound on the width **the original v3 algorithm would report** even with exact capture instants. The additional assumptions are used to bound possible placements. They would not constrain a redesigned estimator that also used those assumptions in place of the v3 rate and jump model.
- The original and +500 ms grids are the planned comparisons. The 20 offsets in `exploratory_shift_ms` include both and are a subsequent sensitivity check. They reuse the same recordings. Exclude brackets across a gap, retain the denominator and count the threshold on exact values. Lower radii round down to ns. Error magnitudes round up.
- `cadence` is a sufficient single-anchor budget, independent of the regression. Its observed-delay variant subtracts the worst measured L-to-analysis delay from the allowable age, conservatively treating that elapsed time as a delivery cost. A zero means no positive budget at that observed delay. It is neither a forecast of future scheduling nor a polling recommendation.
