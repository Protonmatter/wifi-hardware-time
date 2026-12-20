# B14.6B • Replay delivery and diagnose missed timing budgets

[Design](EXPERIMENT-B14.6B.md) · [Supplementary ceiling](DELIVERY-CEILING-B14.6B.md) · [Findings](FINDINGS-B14.6B.md) · [B14.5 timing model](CADENCE-B14.5.md)

## Reproduction

Use a standard account and Python 3.11 or later in `research/utc_quorum`. Output names must be unused under an existing writable directory. The controls need only the timing module and the standard library. No device, time server, elevation or Windows tracing session is required.

```powershell
python -B -W error -m unittest tests.test_station_delivery tests.test_delivery_study -q
python -B -W error -m verification.delivery_study --simulate --output ./delivery-control.json
```

The historical mode also needs the trusted full Git history at `--wht` and exactly the five original private station directories in any order. Set `$S1` through `$S5` to these directories.

```powershell
python -B -W error -m verification.delivery_study --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./delivery-history.json
$exit = $LASTEXITCODE
if ($exit -eq 3) {
    $data = Get-Content -Raw -LiteralPath ./delivery-history.json | ConvertFrom-Json
    $data.historical.both_hours_995
    $data.historical.both_hours_no_miss
    foreach ($session in $data.historical.sessions) {
        $session.accounting.deadline
        $session.bracket_ceiling
    }
}
```

| Exit | Meaning and action |
|---|---|
| 0 | Synthetic controls succeeded. Inspect the five arithmetic cases and the overrun example. |
| 1 | An internal cross-check disagreed. Retain inputs and stop interpretation. |
| 2 | Argument, evidence, local Git or output error. Check the original five folders, pinned objects and an unused path. A partial file cannot be reused. |
| 3 | Expected historical outcome. The diagnostic completed and all physical and publication claims remain on hold. |

The CLI reads local evidence, checks hashes, extracts the pinned historical validator into a temporary directory and exclusively creates a JSON file. Reproduction never imports a module from the recordings. The earlier controls and raw files are not rewritten. Retain the report or remove only the chosen new output. A source rollback can revert B14.6B with the regenerated indexes. No driver, service, trace, power or clock rollback is required.

## What the timestamps mean

The [controller](../../acquisition/persistent_sampler.py) records K after checking the terminal request snapshot against its ready session. The polling loop has a 5 ms sleep. Time from observed completion I to K can include worker publication, polling and validation. After K the controller writes a ready control and the [campaign writer](../../acquisition/run_bound_campaign.py) records and flushes the request before marking B. The observed K to B interval covers all this work and any intervening pauses.

The [wait loop](../../acquisition/report_wait.py) requests an initial trace flush when configured, retries at intervals of at least 10 ms after the preceding call, makes at most five calls and uses a 5 ms polling sleep. [Flush brackets](../../acquisition/etw_flush.py) enclose synchronous calls. The [reader](../../acquisition/run_acquisition_campaign.py) records receipt from the observer process before adding the line to its queue. The controller later pumps, parses, writes and checks events. The wait predicate looks for a report. The loss check and complete offline group admission serve different purposes.

W is taken during construction of the schedule entry after wait processing and the live report check. P follows, still before writing and flushing the schedule entry. The two earlier schedules have inline identity metadata and the three later ones have background metadata. Both record the same interval endpoints used here. Do not label a gap between flushes as sleep, a synchronous bracket as CPU time, or an IO completion observation as the hardware sample instant.

## Reading the output

[delivery_study.py](../verification/delivery_study.py) builds `wht/delivery-study-v1`. It verifies the B14.5 manifest and validator, binds report groups by the exact scheduled report tick, cross-checks raw and live timing content and reconstructs the original costs. Each unmatched report group is counted. An unselected group cannot shift a later match. Session hashes, plan hashes, implementation digests, parameters and separate synthetic and historical sections support reproducibility.

[station_delivery.py](../clock_observer/station_delivery.py) operates in 10 MHz QPC ticks. Divide by 10,000 for milliseconds. Each session's `accounting.timings` gives nearest-rank p50, p95, p99, p99.9 and maximum. The rank is the ceiling of the requested fraction times the count. Zero-duration stages are retained. Values are durations from submission or within a named stage.

| Field | Definition |
|---|---|
| `raw_floor` or G | Later of observed I/O completion, final raw delay log and one tick past the report log. Optimistically removes all remaining delivery and controller work. |
| `pair` or Q | Later of controller receipt, reader receipt of the last companion and one tick past the report log. The reader may still have unprocessed data. |
| `flushed` or J | Later of Q, listen start and the last synchronous flush return. Retains even a flush that ended after the group arrived. |
| `analysis` or A | Later of Q and the processing mark. This reproduces the B14.5 demand estimate. Actual end-to-end delivery can be later. |

The seven `controller_*` durations split [L,A) exactly. The `observer_*` durations independently span the same interval. Summing the two paths would double count wall time. `before_flush`, `between_flushes` and `after_flush` partition non-call wait time. If no flush occurred, the entire wait falls in the last field. `worst_analysis` and `worst_floor` retain values from the same respective row, with earliest request winning a tie. These can be different requests. A condition grouped by flush count describes an association only.

In `deadline` and `cap`, `crossings` assigns each miss to the stage occupying the first excess tick. `excess` assigns every excess tick to the stage it fell in. Neither measure identifies the cause of a delay. `rejected_misses` is a subset of `misses`. `margin` keys are hypothetical extra validation times after Q in ticks. `fit` counts all requests meeting the service budget, while `accepted_fit` also requires the offline screen. Neither implies successful live admission.

## Coverage and limits

Keep the B14.5 hypothetical 25 µs placement, 200 ppm rate, 25 µs jump and half-bin quantization. Immediate support permits distance through 2,474,749 ticks. At a 2,000,000 tick period a return at 474,750 ticks covers the next instant immediately after the previous limit. One tick later leaves an unsupported instant. Serial service through 1,237,375 ticks admits some fixed period under the same full-coverage geometry if losses and startup are excluded.

Each `schedules` entry simulates the recorded order at 5 Hz. The first tick is slot zero and the last is immediately before the slot following the last attempt. A busy or skipped slot revokes the preceding epoch. A rejected request never contributes a new anchor. A hypothetical floor must still wait for the placement window to close.

- `serial_packed` and `serial_holes` use the selected cost for the whole request, including the rejection decision, matching B14.5 for Q and A.
- `fixed_packed` and `fixed_holes` retain A for slot occupancy and rejection timing. The selected earlier mark can supply hypothetical data for an accepted request. The first missed slot still revokes it. Previous evidence may remain usable until a rejection becomes known. A later decision can therefore increase apparent support. No rejection becomes valid.
- Packed schedules omit recorded skip markers. Holes schedules restore them. A busy slot already inherited counts once. All four schedules preserve service order. Fixed does not mean the archived one-second times are replayed in real time.
- Immediate support requires an eligible anchor at the event. Settled support requires a true earlier and later bracket delivered within 500 ms. Retrospective coverage omits that deadline. `both_hours_995` requires the two timed lanes to reach 99.5% in each hour separately.
- `bracket_ceiling` applies to the two hour-derived schedules. It computes the best settled coverage at the same valid positions, then the optimal increase if a specified number of missing slots instead contained genuine observations. Read `minimum_skips_only` for the version preserving rejected slots. A null minimum means the target is unreachable under that restriction. No replacements enter any timed replay. The [proof and limits](DELIVERY-CEILING-B14.6B.md) are separate from the primary experiment.

## Safe separation of work

The following is a measurement proposal, without a live path in this change.

1. Timestamp completion notification, worker result publication, ready-session validation and control acknowledgment separately. Bracket the request log write, flush and any forced persistence. Stamp entry and return of each observer pump and wakeup. Relate them to the same operation, clock domain, sequence and continuity epoch.
2. Measure enqueue, dequeue, full triplet decode, acceptance, immutable handoff and application consumption. A reader stamp alone certifies none of the later events. Retain native request ownership through terminal completion and all existing permit, deadline, cancellation, drain and quarantine rules.
3. Require a fresh, identifiable, fully received and validated group, bounded placement, valid identity, current link and health, no loss, required durable records, unchanged epoch and publication generation, and valid uncertainty and expiry at return. Missing provenance or capacity must stop publication. Preserve a single outstanding operation and reject stale evidence.
4. Consider moving only derived statistics, charts or secondary reporting behind an immutable checked copy. Any future queue must be bounded with explicit overflow invalidation and no silent overwrite. Treat persistence, identity, health and ordering checks as required until separately demonstrated safe. No shortened path in this report is authorized to serve a timestamp.
