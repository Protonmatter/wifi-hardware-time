# B14.21B • Reporting delay versus station-time uncertainty

[Plan](EXPERIMENT-B14.21.md) · [Estimator](LABELS-B14.21B.md) · [Ambiguity proof](TRANSLATION-B14.21B.md) · [All delays](DELAYS-B14.21B.md) · [Common threshold](TARGET-B14.21B.md) · [Reproduction](REPLAY-B14.21.md)

**The original station records support a useful conditional ±500 µs retrospective interval.** With a fixed 500 ms reporting delay, the intersection of rate bounds alone covered 99.840118% of the idle hour and 99.608625% of the loaded hour. Adding 25 ms for validation still cleared 99.5% on both. The original brackets never gave a guarded ±100 µs answer. A separate pair of compatible histories explains why waiting alone cannot meet that tighter guard.

These percentages measure how often the computed uncertainty meets a threshold. No independent truth was available to measure physical error. The application is dating a buffered event from the station clock. It cannot use later observations for an earlier live decision.

## B1–B2 • Reconstruct only from available evidence

Five original recordings supplied 7,906 requests, 7,902 timely pairs, four revocations, 14 unassigned groups, 194 skipped slots and 18 epochs. The denominator contains all 81,103,990,302 target ticks, including startup, gaps, unavailable confirmations and the end of each session. A label for tick x is issued at x + lag. Only observations available strictly before that issue may contribute. The target and issue must stay in the same supported epoch. There is no end flush. A normal new arrival leaves earlier verified observations eligible until their individual three-second expiry. This differs from live replacement in [A](FINDINGS-B14.21A.md).

The [integer scorer](../clock_observer/labels21.py) projects in both directions, including inside an uncertain bracket. It compares the narrowest eligible interval, intersection of all eligible rate bounds and two bounded-slew interpolation rules. The base uses ±200 ppm. The phase component may move by at most 25 µs between any two instants in scope. A one-microsecond TSF bin and a separate half-microsecond rounding guard give a strict width below 2R−1 µs for a guarded radius R. The interpolation rules additionally assume at most 800 ppm/s rate change. These are model conditions.

## B3 • Why the original ±100 µs goal fails

The [whole-epoch construction](TRANSLATION-B14.21B.md) retains the archived words, receipts and host brackets, even assuming simultaneous TSF and SoC samples. The same relative counter history can move by 198.29 µs everywhere within each epoch. With two different fixed fractional positions in each TSF bin, two continuous, uncorrected histories differ by at least 199.230342 µs. This exceeds the guarded width limit of 199 µs. It is less than 200 µs, so the fixed pair alone cannot exclude every unrounded ±100 µs estimate.

Using the full available translation separately in each epoch, 17 of 18 epochs admit more than 200 µs of separation without any phase corrections. They comprise 78,503,923,052 of 80,934,468,053 supported ticks. The remaining 243-sample epoch belongs to the loaded recording.

Under the separate pairwise phase-range hypothesis a second construction achieves at least 223.250342 µs of separation throughout all 18 epochs. Each correction vanishes at its own observation times, reaching 25 µs in magnitude over 40 µs. Because the two sets of observation times are disjoint and sufficiently separated, at least one term is saturated at every target. The clocks remain monotone, but this permits rapid correction motion. The rate and slew caps apply to the continuous base. If they instead constrain total clock motion, the second proof does not apply. Neither construction identifies a real chipset correction or an actual error. Independent absolute placement would break the common-translation premise.

## B4 • How long to wait for ±500 µs

The first two columns below use the original words and host brackets. The intersection requires the rate cap and phase limit. The capped chord additionally bounds the error of an interpolated line using the maximum rate difference and the slew bound. No extra validation time in this table.

| Fixed lag | Intersection idle / loaded | Capped chord idle / loaded |
|---|---:|---:|
| 0 | 98.731257 / 98.170305% | 98.731257 / 98.170305% |
| 203.0001 ms | 99.621871 / 99.214169% | 99.621871 / 99.216494% |
| 500 ms | 99.840118 / 99.608625% | 99.845529 / 99.618979% |
| 750 ms | 99.860189 / 99.667359% | 99.868817 / 99.677757% |
| 1 s | 99.847331 / 99.665913% | 99.855959 / 99.676311% |
| 1.25 s | 99.833450 / 99.632426% | 99.842078 / 99.642606% |
| 2 s | 99.788349 / 99.548283% | 99.791432 / 99.558676% |

At 500 ms delay, single-anchor coverage was 99.764268% idle and 99.548957% loaded. In the capped calculation the longest missed target intervals remained **2.0555356 s and 3.9956698 s**. High time coverage does not imply uninterrupted service. At the three shorter recordings' best sampled delays, capped ±500 µs coverage reached only 93.452126%, 98.048049% and 99.114969%. Do not extrapolate the two-hour result to all sessions.

### Minimum common delay and radius

After the initial sweep, the [inverse calculation](../verification/target21.py) tested every integer lag through exact piecewise-linear counts. It intersected the two hours' passing sets, then searched whole-microsecond radii. For each fixed rule these are fitted limits on these two recordings. A closing parenthesis excludes the upper endpoint.

| Method | Radius | Common passing delay interval, ms | Loaded surplus above required ticks at first delay | Loaded deficit one tick earlier |
|---|---:|---:|---:|---:|
| Rate intersection | ±500 µs | [360.2851, 2307.8063) | 34 | 11 |
| Capped chord | ±500 µs | [354.7866, 2321.9466) | 0 | 48 |
| Rate intersection, smallest whole radius | ±470 µs | [752.8648, 858.6228) | 1 | 1 |
| Capped chord, smallest whole radius | ±467 µs | [764.8214, 908.2112) | 0 | 3 |

The loaded denominator is 36,040,572,023 ticks. The integer requirement is 35,860,369,163 ticks. Comparing rounded percentages would hide these boundaries. The 5.4985 ms improvement in earliest ±500 µs availability costs an additional slew assumption. An extra 25 ms of validation fails the loaded criterion at all four fitted lower endpoints.

With the **500 ms** reporting delay and **25 ms** validation, the rate intersection still served 99.832557% idle and 99.591798% loaded. If each anchor must wait for independent confirmation via its next same-epoch receipt, at that same lag and zero added validation the figures fall to 94.452883% and 92.983271%. A new receipt is a timing control here. It does not itself verify physical phase or freshness.

## B5 • Could better placement or variable delay deliver ±100 µs?

The following comparison uses a synthetic nominal station trajectory at the original bracket centers. It keeps actual receipt times, gaps, expiry and session ends. It does not force recorded words onto unverified calibrated positions. P is placement half-width, J is the separate phase-range bound. The fixed column fits each recording separately. The earliest release policy may return targets out of order, waiting only until the first admissible issue. The waits are weighted by target ticks. Unserved ticks remain in coverage denominators. Neither policy pays processing time beyond the declared delay.

| Assumptions | Best fixed idle / loaded | Earliest release idle / loaded | Loaded p95 wait, served targets |
|---|---:|---:|---:|
| P=10 µs, J=25 µs | 63.744115 / 63.578056% | 63.744115 / 63.578056% | 312.5255 ms |
| P=10 µs, J=5 µs | 99.522756 / 99.224948% | 99.526276 / 99.235143% | 554.3027 ms |
| P=10 µs, J=0 | 99.571908 / 99.309119% | 99.575428 / 99.320915% | 529.6579 ms |
| P=0, J=0 | 99.602446 / 99.361045% | 99.605966 / 99.373922% | 479.8671 ms |
| P=10 µs, J=5 µs, next confirmation | 99.410127 / 99.027851% | 99.431219 / 99.088478% | 1,557.6572 ms |

At P=10 and J=5, the best fixed lags are 738.0106 ms idle and 724.5593 ms loaded. Transferring the idle choice to loaded gives 99.224292%. Transferring the loaded choice to idle gives 99.522382%. At 750 ms, the loaded single-anchor, intersection and ordinary chord cases each return 83.42803%. The tighter capped chord reaches 99.22383%. This improvement comes from an assumed bound on base clock motion.

Even perfect generated placements and no phase uncertainty leave the loaded earliest-release calculation **45,439,407 ticks or 4.5439407 s short of 99.5%**. That is additional time needed to reach the target, distinct from all missed time. It limits this rule, on these schedules, with this retention and availability contract. It cannot exclude a different estimator, additional measurements or a stricter justified physical model.

## Decision

For an untouched schedule, predeclare the rate intersection, ±500 µs, fixed 500 ms delay, up to 25 ms validation, full denominator and separate per-hour threshold. Test gaps and held-out externally referenced events as well as interval widths. Require the assumed phase coverage, identities and mapped events independently. If next-observation confirmation is necessary, reassess the delay before using the result. Keep that trial separate from any live-action architecture.

For ±100 µs, first establish an independent placement reference and limits on cumulative phase behavior. Then evaluate whether the missing and widely separated observations can be covered under the permitted acquisition policy. No new capture, setting, AP or UTC qualification follows from this offline study.
