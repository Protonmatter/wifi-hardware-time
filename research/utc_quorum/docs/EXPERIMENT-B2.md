# Experiment B2 • Native Windows adjustment cadence

**Protocol B2.1, 17 December 2026. Diagnostic research only.** Starting point [PR 19 at 5d6efc5](https://github.com/Protonmatter/wifi-hardware-time/commit/5d6efc5000607522c8df71b7695404c0f6d53a9a). This protocol is frozen before collection. Archive the plan bytes and SHA-256 with the writer and runner digests. A subsequent change to the analysis cannot redefine these rules.

## Question

B1 selected 10 Hz for follow-up by retaining points from one 40 Hz recording. Does native 10 Hz produce a repeatable improvement over native 4 Hz at a one-second horizon? How does it change capture CPU cost, scheduling loss, local read width and adjustment availability? Compare the two rates under both ordinary desktop activity and one additional CPU worker. The endpoint reads in separate runs are different. No shared-read cancellation, alignment of different boots, or pairing of individual seconds across runs is valid.

## Schedule fixed in advance

One Windows host on AC, seven precise Windows time reads per observation, default v1 continuity policy. Use the existing timer resolution and normal process priorities. Use only local time, counter, CPU and power queries. Start from an empty private destination. The foreground runner records a plan before the first reading. No live radio, network requests, elevation, synchronization calls, forced power events, services or policy changes.

Each adjacent comparison consists of two consecutive **60 s** recordings. Every condition appears in four comparisons. Both orders appear twice within each condition. Workload alternates between comparisons and the starting rate is balanced over the first and second halves.

| Pair | Workload | First | Second |
|---:|---|---:|---:|
| 1 | Desktop | 4 Hz | 10 Hz |
| 2 | One worker | 10 Hz | 4 Hz |
| 3 | Desktop | 10 Hz | 4 Hz |
| 4 | One worker | 4 Hz | 10 Hz |
| 5 | Desktop | 10 Hz | 4 Hz |
| 6 | One worker | 4 Hz | 10 Hz |
| 7 | Desktop | 4 Hz | 10 Hz |
| 8 | One worker | 10 Hz | 4 Hz |

This yields 960 scheduled one-second blocks, 240 per workload and rate. The 4 Hz arm has 241 points per recording, the 10 Hz arm 601. Budget 6,736 points and 47,152 bracketed wall reads. Allow 16 minutes of measurement plus startup and cleanup. No selective retries. A failed run stays incomplete and must use a new destination on a separate attempt.

A loaded pair uses one ordinary process hashing a 64 KiB zero buffer in batches of 512. Require readiness before the first recording. Keep the same worker for the whole pair. Check AC and parent liveness between batches. Signal completion, wait for the owned worker and retain start/end QPC, worker CPU, completed batch count and stop reason. Limit each worker to 135 s independent of its supervisor. Treat an early exit or incomplete overlap as invalid workload evidence. The desktop arm permits ordinary foreground activity. Neither condition represents a controlled empty machine or network stress.

## Collection and evidence

1. Implement `verification/native_trial.py` with explicit execution, exclusive output, fixed schedule and no default worker activation. Store design, raw v1 records, QPC brackets around each call to the existing capture function, collector process CPU durations, per-recording completion digests, and per-pair worker receipts. Capture CPU includes file writes, flushes and completion. Exclude replay and worker CPU. Windows process CPU counters can be coarse, especially in short arms. Report absolute differences before ratios.
2. Implement `clock_observer/native.py` for offline replay only. Recompute all v1 points with `capture.read`. Require the intended schema, code hashes, schedule, labels, counts, unique recordings, ordered nonoverlapping lifetimes, common QPC frequency, continuous AC evidence and verified worker overlap. Fail on changed or ambiguous evidence. Validate all completion digests and the exact runner/plan bytes. File hashes guard against accidental changes and do not authenticate a fabricated run.
3. Use the original per-interval rate rule. For each scheduled second include all native points, sharing the final endpoint with the next second. Reject seconds with missing slots, invalid probes, an epoch change, a stale or overlapping interval, or a midpoint span outside [0.95, 1.05] s. Count every exclusion. Verify the native continuity before restarting integration at each second. A missing interior sample must never disappear in a resampled series.
4. Compare wall movement minus predicted movement using the preceding available nominal/adjusted ratio and the actual elapsed QPC midpoints. Use the existing integer femtosecond integrator and read-placement intervals. Independently recompute each score using exact rational arithmetic. A stored midpoint error can differ by at most half a femtosecond per retained step from the unrounded total. Each recorded bracket must cover the exact linear extrema.
5. Store per-second scores, exclusion reasons, per-recording and per-condition metrics and input digests. Report each retained bracket's width and start-to-adjustment-availability delay as distributions, aggregate missed slots, CPU milliseconds per recording minute, and footprint of observation files. No absolute timestamps or raw identifiers in the public report.

## Decision rule

The primary measure is the nearest-rank p95 absolute one-second midpoint residual. Use rank ceil(0.95 n), without interpolation. Also report peak magnitude, the number of seconds with a sampled adjustment change and the range of each p95 allowed by read placement. For signed residual interval [L,H], use zero as the lower magnitude if it spans zero, otherwise the smaller endpoint magnitude. The upper magnitude is the larger endpoint magnitude. Rank these endpoints independently. Their percentile range conservatively encloses the sampled p95. This is a sensitivity range, not a statistical confidence interval.

Require at least 57 of 60 eligible seconds in **each** recording, all eight comparisons, no early worker loss, and all expected completion records. Otherwise report insufficient evidence. For each workload separately require

- Lower aggregate p95 at 10 Hz across that workload's eligible seconds.
- Lower p95 in at least three of the four adjacent recording pairs.
- No larger maximum midpoint error and no more missed slots at 10 Hz.

Meeting all tests in both workloads supports repeatability for this particular session. A strict advantage under all modeled read placements additionally requires the 10 Hz upper p95 to be less than the 4 Hz lower p95 in both workloads. Keep individual pair results and separate the two decisions. CPU cost and bracket width are reported trade-offs. There is no approved CPU budget or automatic setting change. A failure to meet the rule cannot demonstrate equivalence or superiority of 4 Hz.

## Verification, operation and limits

Run the nested Windows unit suite, the parent offline suite, the frozen regression suites, compilation, Ruff, mypy, generated-document checks and Git whitespace checks. Include positive, reversed-order, stale, missed-slot, malformed, tampered, incomplete-worker, sensitivity and threshold tests. Verify that the earlier writer, UTC vote, conditional bounds and pinned station reader are unchanged and check the original acquisition markers before and after. Verify the paired report from a fresh replay.

With Windows, Python 3.11+ and a private existing parent directory, operate from `research/utc_quorum`. Reading the plan or invoking help starts no measurement. The first command intentionally runs the bounded workload.

```powershell
python -B -m verification.native_trial --execute --output runs/b2-001
python -B -m clock_observer.native runs/b2-001 --output results/b2-001.json
```

Use fresh private paths. Exit 0 means the requested diagnostic completed. Exit 2 indicates an invalid input or failed operation. Exit 3 means a hold or inadequate coverage. A result may contradict the hypothesis and still be a valid diagnostic. Stop the foreground runner with Ctrl+C to abort. Keep incomplete evidence apart. No persistent configuration needs restoration. Roll code back by reverting the B2 changes and regenerating the research index.

Changing the observation rate can alter scheduling. The two windows of each pair see different Windows adjustments. Do not infer a causal treatment effect or extrapolate this single-session result to every host. Local movement is relative to QPC. The station sampler, independent network vote, access-point accuracy, hardware qualification and UTC reference remain separate. The existing private acquisition quarantine and lifecycle controls stay in force.
