# B14.4A • Windows persistence study and offline replay

[Frozen technical plan](EXPERIMENT-B14.4A.md) · [Measured findings](FINDINGS-B14.4A.md) · [B14.2 timing model](RESIDUAL-B14.2.md)

## Operating procedure

This file-only research tool compares Windows wall movement against QPC. It uses standard Python 3.11+ and ordinary user access to the original evidence. No adapter, remote time server, elevation, time-service change, driver, sampling process or network call is needed. Run in a trusted checkout at the tested revision under `research/utc_quorum`. Choose fresh private outputs in an existing directory. Never execute objects stored alongside recorded data.

Start with the controls. They require no recordings.

```powershell
python -B -W error -m unittest tests.test_persistence tests.test_persistence_series tests.test_persistence_study -q
python -B -W error -m verification.persistence_study --simulate --output ./persistence-controls.json
```

For historical work, set the four variables below to existing private locations. Do not substitute newer recordings or online inputs.

| Variable | Required contents |
|---|---|
| `$B1` | Parent of the original `idle` and `loaded` 40 Hz directories |
| `$Trial` | Six-period B8 trial with worker receipts |
| `$Watch` | The paired B8 passive 4 Hz observer |
| `$B9` | Original B9 consumer trial with six periods, receipt, power and binary-hash evidence |

```powershell
python -B -W error -m verification.persistence_study --develop --b1 "$B1" --trial "$Trial" --watch "$Watch" --output ./persistence-dev.json
if ($LASTEXITCODE -ne 0) { throw "Retain the development evidence and inspect the study status." }
Get-FileHash -LiteralPath ./persistence-dev.json
python -B -W error -m verification.persistence_study --validate --b1 "$B1" --trial "$Trial" --watch "$Watch" --development ./persistence-dev.json --b9 "$B9" --output ./persistence-validation.json
$code = $LASTEXITCODE
if ($code -in 0,3) {
    $report = Get-Content -LiteralPath ./persistence-validation.json -Raw | ConvertFrom-Json
    $report.selected
    $report.advance_local
    $report.gates
} else {
    throw "Historical validation failed with exit $code"
}
```

- **0** indicates successful controls or adequate historical cell counts. Read the choice and decision independently. A baseline selection is a valid outcome.
- **1** indicates a numerical or historical reconstruction disagreement. Retain evidence for diagnosis.
- **2** indicates invalid arguments, changed inputs or sources, unavailable files or a destination collision. No result should be promoted. A storage failure may leave a partial file.
- **3** indicates that the resulting historical report has insufficient support. Inspect `gates.*.unsupported`. Validation requires a complete development result.

The JSON is tagged `wht/windows-persistence-v1`. Development and validation are separate reports. Validation reproduces the entire submitted development file including its protocol and source digests before opening B9. Reformatting the JSON breaks byte agreement. A digest establishes repeatability under these inputs. It cannot certify who saw a recording first. There is no future reference in the training input. Neither a file nor a successful command can release an application timestamp.

## Inputs and causality

1. [persistence_study.py](../verification/persistence_study.py) reuses the original B1, B8 and B9 checks. It locks the three B14.2 pre-cut digests and the B9 outer receipt. The B9 loader checks the historical binary hash and reconstructs the seven-read clock through the existing reader without loading that DLL. The additional timing witness, incidental calls and intervening adjustment polls do not train a predictor. The intentionally different B9 distribution is reported per period.
2. [persistence_series.py](../clock_observer/persistence_series.py) uses the [prior segmented series](../clock_observer/residual_series.py). Preserve elapsed-time, power, worker, clock-epoch, invalid-read, adjustment-error, suspension and missing-slot breaks. For B8 require the linked status observation to have returned before the cut. For B9 obtain the last finished status strictly before the first read. Require the same reported line, a nonzero power epoch and age at most 500 ms. B9 periods never share state. The worker ledger partitions the data retrospectively.
3. A forecast for scheduled slot i ends its training at i−1. The first historical block needs an earlier rate observation. Use the retained wall reading and its counter bracket, then apply each successful rate query only at its return. Use actual QPC spans for slope and projection and nominal schedule positions to define horizons. The start and target wall values remain absent from the fit. All parameters remain fixed through each comparison.
4. The open calculation predicts wall change minus QPC elapsed time with the last known adjustment plus a residual correction. The assisted calculation integrates later reported adjustment rates as they arrive. Its target is the movement left after that integral. An ending row's subsequent query cannot influence that ending wall value. The actual instant at which a change took effect in Windows is unknown.
5. [persistence_fixture.py](../verification/persistence_fixture.py) supplies constant rates, a transition and reversal, a transient, an isolated disturbed boundary and identical visible histories followed by opposite physical rates. The generated future affects scoring only.

## Integrated correction

[persistence.py](../clock_observer/persistence.py) implements an initial correction f, a persistent component s and a time constant T. The initial correction approaches s exponentially. For elapsed D greater than or equal to zero,

```text
r(t) = s + (f − s) exp(−t/T)
K    = T (1 − exp(−D/T))
C    = sD + (f − s)K
```

Constant rates use the exact linear projection. Divide rate products by 10¹² when f and s are in parts per trillion. C is accumulated movement. Multiplying the final instantaneous rate by the entire elapsed time would give a different answer.

The fixed 50-digit Decimal context computes the exponential at a decimal-exact argument for T of 1, 5 or 20 s. Adjacent Decimal values surrounding the rounded exponential enclose its true value. Check that both transformed limits lie within one femtosecond of the chosen integer K. A rate product remains in femtoseconds times 10¹² until output. Femtoseconds are arithmetic units only.

For a B14.2 error span with zero-correction uncertainty U and QPC placement P, use the following additional charge at pre-cut adjustment rate b. The assisted lane has b = 0 since it has already charged integral perturbations.

```text
radius = U + max(|b+s|, |b+f|) × P / 10¹² + |f−s| × 1 fs / 10¹²
```

The instantaneous derivative stays between the two extreme rates. The final term covers integral rounding. Charge the entire interval before taking the outward whole-ns upper magnitude. Report signed observed-minus-predicted point errors by nearest-even rounding. Compare the full error interval with a separate ±2 ppm diagnostic.

## Models and evaluation

| Identifier | Correction |
|---|---|
| `baseline` | No residual correction |
| `rolling`, `adaptive` | Original 30 s slope and the B14.2 five-second switch |
| `decay5` | B14.2 selected rate fading toward zero over a five-second time constant |
| `robust` | Theil–Sen median of 21 slopes through the seven five-second boundaries |
| `two_state` | Last five-second rate fading toward the robust slope |
| `confirmed` | Last five-second rate fading toward zero only if both recent full rate intervals exclude zero with the same sign. Otherwise fall back to baseline. |
| `decay1`, `decay20` | Sensitivity checks excluded from selection |

- Each complete scheduled grid retains no-end, no-ready-fit, cross-boundary and scored counts. The same pairs enter all models. Point and upper summaries report `n`, twice the signed median, nearest-rank absolute p95 and maximum absolute value. Paired wins and losses compare absolute errors before point rounding.
- The persistence table distinguishes an unresolved past sign, an unresolved future after a resolved past, a continuation and a reversal. These concern residual movement intervals. The confirmation rule instead tests two completed **rate** intervals, including timing uncertainty in each denominator.
- The predeclared gates require at least 20 pairs per recording at both 5 and 60 s. An eligible method must beat baseline point p95 and win more comparisons than it loses with no increase in upper p95 or point maximum in every cell. Break ties among qualifying models by lowest worst p95 then name. A failed gate preserves baseline. The reserved matrix describes all methods, but only the fixed choice can advance. This design does not estimate independent-trial probabilities from overlapping starts.

## Conditional age and recovery

Measure an empirical E around s using the largest interval-adjusted discrepancy on the six completed blocks and at least 2 ppm. If the next residual stays within E of s, the extra integrated transient cannot exceed |f−s| × min(t,T). With t and T in ns and rates in ppt, charge

```text
growth(t) = ceil((E × t + |f−s| × min(t,T)) / 10¹²)
```

Use the illustrative B12 start of 127,026 ns and a 400,000 ns cap. Solve the two linear pieces at T for the last admissible integer age. Equality is allowed. The next nanosecond is invalid. `within_cap` counts capacity, `within_growth` counts measured interval containment and `both` requires both. Applying an assisted residual allowance to an open prediction is a stress test because unseen adjustment changes remain possible. This formula has no authority over the live reader.

Preserve earlier evidence and private identities. To repeat, choose new output filenames. To reverse the software change, revert the scoped revision and regenerate shared indexes, preserving later work. Restore only affected handbook files after checking for intervening edits. There is no service, clock, adapter or system state to undo.
