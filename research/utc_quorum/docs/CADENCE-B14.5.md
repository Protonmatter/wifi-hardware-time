# B14.5 • Offline cadence and observability study

[Design](EXPERIMENT-B14.5.md) · [Supplementary control](INTERPOLATION-B14.5.md) · [Findings](FINDINGS-B14.5.md) · [Capture phase](PHASE-B14.4B.md)

## What to run

Use a trusted checkout, Python 3.11+ and a standard account. From `research/utc_quorum` choose fresh output names in an existing private directory. The controls need only this module and the standard library. Neither mode requires an active adapter or a time server.

```powershell
python -B -W error -m unittest tests.test_cadence_station tests.test_cadence_rates tests.test_cadence_study -q
python -B -W error -m verification.cadence_study --simulate --output ./cadence-control.json
```

For historical replay, map `$S1` through `$S5` to the original five persistent session directories in any order. The full local repository supplied to `--wht` must contain the pinned historical code. The private recordings are excluded from the source distribution.

```powershell
python -B -W error -m verification.cadence_study --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./cadence-history.json
$code = $LASTEXITCODE
if ($code -in 0,3) {
    $study = Get-Content -LiteralPath ./cadence-history.json -Raw | ConvertFrom-Json
    $study.synthetic.ideal_all
    $study.historical.decision
}
```

| Exit | Interpretation |
|---|---|
| 0 | Generated controls succeeded or a historical numerical candidate exists. No physical authority follows. |
| 1 | Arithmetic or generated control disagreement. Inspect the exact inputs and implementation. |
| 2 | Invalid arguments, unsupported chronology, changed or missing evidence, unavailable local Git objects or an output error. |
| 3 | Complete historical study with no admissible numerical candidate. Expected for the five retained sessions. |

The historical mode verifies the roster, lengths and digests, temporarily extracts the pinned offline validator, rechecks serial timing and writes an exclusive aggregate. A folder used twice, a copied identity, a changed sidecar or a used destination is refused. Retain partial files privately and retry with new names. The study never executes files from a recording. Rollback is a scoped revert of the milestone and its generated indexes. No driver, service, clock, license or device state changes.

## Output map

- [cadence_study.py](../verification/cadence_study.py) owns the CLI and evidence. The `wht/cadence-study-v1` report binds the design, supplement and analysis source digests. `synthetic` always contains the public controls. `historical.sessions[].measured` contains counts, elapsed times and tests derived from the original brackets. `virtual` contains new slot times with recorded costs. `interpolation` contains generated events in two possible histories. These populations must never be pooled.
- [station_cadence.py](../clock_observer/station_cadence.py) implements the sufficient single-anchor bound, inverse thresholds, fixed-slot simulator and exact coverage union. The frozen plan used the shorter provisional name `cadence.py`. That module already analyzes Windows adjustments and remains unchanged.
- [cadence_rates.py](../clock_observer/cadence_rates.py) checks all same-segment pairs, generates controlled integer counters and compares the two possible station clocks. The interpolation control was added after the primary analysis. No interpolated label is used in a calibration, input screen or decision.
- `qualified`, `acquisition_authorized` and `change_policy` remain false. The UTC error remains null. The requested frequencies are test inputs only. This software has no acquisition mode.

## Exact phase coverage

A sufficient bound for one anchor at center distance d ns, with placement half-width p ns, is

```text
25,500 + p + r × (p + d) / 1,000,000 ns
```

The fixed 25,500 ns is the existing 25 µs phase jump allowance plus half the TSF quantization bin. Include the host counter's placement uncertainty in p. Use strictly less than 100,000 ns. The age limit is the final admissible **integer QPC tick**. No age is supported if even zero distance is too costly. The formula encloses a single anchor, so failure need not rule out a tighter multi-observation algorithm.

Generate slot k at floor(k × 10,000,000 / Hz). Rounding at each absolute slot avoids accumulated error at 15 Hz. In the ideal matrix use a one-second scoring interval with padding on both sides. A hypothetical read is available only after its placement window ends. There is no additional processing in the ideal calculation. The coverage union counts every 100 ns instant without enumerating the whole timeline.

| Field | Required support |
|---|---|
| `immediate` | An earlier tag has been delivered by the event. The center distance still fits the budget. |
| `settled` | At least one definitely earlier observation and one definitely later observation in the same epoch. The later one must arrive within 500 ms of the event, inclusive. Use the closest eligible center at that cutoff. |
| `retrospective` | The same bracket rule without a delivery deadline. Ends of a finite record remain unsupported. |

The earlier window can end at the event. The later window must start strictly after it. For each segment and event the earliest later anchor determines settlement. Its immediate predecessor or that later anchor has the closest center, including a possible overlapping tag. A delayed answer is available at its delivery cutoff. Never give immediate credit by looking at a subsequent sample.

Coverage fields include `ticks`, supported and unsupported ticks, longest unsupported gap, `all` and `meets_995`. The last flag compares integer counts with 99.5% before rounding. An empty interval contributes no support and cannot divide a continuous outage. The inverse table reports whole-ns placement or whole-ppm rate maxima, with −1 for no admissible value under that deadline. Quoting a rounded 100% without checking `all` can hide misses.

## Generated motion and recorded delays

The control samples two signed 43 ppm trajectories, quantizes them to integer TSF and predicts nominal elapsed time from the bin center. The error magnitude minus the candidate radius is convex within each gap. Testing both endpoints therefore detects any violation on the discrete interval. The intentionally wrong 2 ppm envelope may still cover a short interval because the jump allowance dominates. That does not validate the rate.

Separate synthetic stress traces use 60 seconds of **attempted** slots with minimum read delay, 30 ms service, one 150 ms stall or isolated and three consecutive rejected reads. The fixed-slot simulation consumes costs in order and never runs concurrent operations. Busy slots can extend the virtual timeline.

For the archive, the original service to pair availability runs from L to max(K,D,R+1 tick), with K the controller receipt, D the final timing record receipt and R the report log. Full analysis also waits for the processing mark P. See the [timing definitions](PHASE-B14.4B.md). Charge each measured cost from a new virtual center. All 7,906 requests consume a slot, including the four rejected reports.

- `pair_packed` and `analysis_packed` omit historical skipped-slot markers. Preserve the original service order and rejections. A submission waits until the first nominal slot at or after the preceding service completes.
- `pair_holes` and `analysis_holes` also place each historical skip count ahead of its corresponding request. If a slot is both a historical hole and busy, count it once as inherited. This deliberately stresses continuity. A gap seen at one cadence need not repeat at another.
- At a missed nominal slot revoke the old segment. A rejected operation becomes known at its return, or the earlier missed-slot boundary. A return at or after revocation cannot repopulate that segment. Reacquire from a new tag. Count from slot zero to the nominal end of the last attempted slot. There is no hidden startup padding, tail extension or catch-up.
- The durations and numbers of attempts differ between runs. For example, replaying 3,589 costs at 5 Hz without missed slots spans 717.8 seconds. It is not a newly observed hour. The test assumes each cost can be transferred to a new schedule. It excludes device feedback, new contention and changed workload.

The primary screen uses 25,000 ns placement and 200 ppm. Require full ideal support in the immediate and deadline-settled lanes, at least 99.5% in both hours for both delivery definitions and both slot treatments, nominal host consistency at 200 ppm and an expressible spacing. Retrospective coverage is descriptive. A numerical pass could justify further investigation only.

## Rate tests and limitations

For every distinct earlier and later sample in one segment, [the design](EXPERIMENT-B14.5.md) gives a compatible interval for a signed fixed rate departure. A nominal ±r envelope can be rejected if any pair interval lies wholly outside it. Compare integer products directly. The most restrictive lower and upper endpoints bound the necessary envelope. The smallest possible symmetric half-range around any single fitted center is at least half their positive separation. Also report the largest necessary per-segment half-range when each segment can choose its own center. Display necessary minima rounded up to integer parts per trillion. One ppm is 1,000,000 ppt.

The host-only calculation uses [submission, report+1 tick]. A second sensitivity assumes simultaneous capture with the SoC timer, +37 through +39 ppm relative to ten host ticks per unit and an additional counter bin. Never substitute that assumption for physical proof. A contradiction can arise from wrong counter identity, skew, a larger jump, an outlier or a too-small rate envelope. Screened, heavily overlapping pairs are not statistical trials. The original screen already uses a relative rate prior.

## Acquisition readiness

Review the [controller](../../acquisition/persistent_sampler.py), [campaign parser and report loop](../../acquisition/run_bound_campaign.py), [sampler state machine](../../tsf/tsf_sampler.py), [worker](../../tsf/sampler_worker.py) and [lifecycle contract](../../../docs/acquisition/persistent-tsf-sampler.md). The persistent controller accepts requested spacings of 0.5–60 s, uses fixed monotonic slots and allows 10% submission jitter. Its normal spacing is one second. The only expressible study rates are 1 and 2 Hz. A shorter gap occasionally caused by jitter does not enable a sustained 4–40 Hz configuration.

The current implementation retains one operation and a unique sequential permit. Its two-second initial deadline, cancellation, indefinite drain of unresolved I/O, report wait, identity gates, event-loss tracking and durable quarantine all remain in force. The simulator has perfect knowledge of nominal slot boundaries and does not reproduce Windows scheduler jitter, the five-second report wait on a lost response, worker IPC, identity checks or controller recovery beyond the recorded service costs. It cannot establish that a higher request rate is safe.

Before considering a new physical study, require a supported fresh common-event capture with units, clock identity, transaction identity, known hardware pairing, return-time and loss evidence, bounded skew, wrap, roam and reset handling. Require an independently justified frequency envelope and the longest acceptable gap including delivery. Reassess firmware pacing and lifecycle evidence separately before changing any controller. No change to the 0.5 s floor or either acquisition hold is part of this study.
