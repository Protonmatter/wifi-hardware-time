# B14.15A • What a second SoC reading could establish

19 December 2026 · [Implementation plan](EXPERIMENT-B14.15A.md) · [Follow-up plan](DEADLINE-B14.15A.md) · [Evidence routes](PRODUCER-B14.15A.md) · [Math and replay](ORDERED-B14.15A.md)

**Knowing that S belongs to a physical bracket around T would materially tighten the calculation.** Receipt time and sample time still require separate tests. Five seconds by receipt gave 12,377 supported comparisons under a three-count endpoint assumption. Five seconds guaranteed by the host windows gave 12,341 supported and one inconclusive. Neither cohort establishes absolute phase. Under the present 200 ppm single-anchor budget, even giving every timely report perfect placement at the latest possible instant and zero validation delay leaves strict ±100 µs use at about 34.6% of each hour.

## A1 • What was actually recovered?

The [file-only search](PRODUCER-B14.15A.md) rechecked the exact driver and catalog digests, 96 ETL paths, 53 distinct saved files and 22,566,230 delivered events. The two repeated QTime catalog labels refer to a value and ticks, or to word halves. Three timesync matches were in registry traces outside the WLAN provider. None establishes a fresh S1,T,S2 record. The file with 425 lost events stays lossy. No supported independent event tie was established.

Separately, the exact B14.14A station replay reproduced 7,906 requests, 7,902 timely pairs, four late assignments, 14 extra groups, 194 skipped slots and 18 epochs. The same 4,634 timely pairs met the original submission-to-log class (225,275] µs with completion after logging. No additional capture. Both historical modes return 3. No device or clock policy changes.

## A2 • Which counter is inside the bracket?

If the original S is either endpoint of an ordered bracket with S2−S1 ≤3, X, the TSF sample instant, has continuous SoC coordinate in [S−3,S+4]. The difference between two such coordinates includes seven counts on either side of the observed difference. One was already present in the simultaneous model. Charging two independent four-count apertures instead loses information. The comparison uses a conditional clock increment between 1,000,037 and 1,000,039 ps per SoC count.

| Relation assumed for S | Largest absolute bound at ≤5 s by Q, µs | Undecided of 12,377 | Undecided of 25,809 at ≤10 s |
|---|---:|---:|---:|
| Simultaneous | 42.230795 | 0 | 0 |
| Always the first or always the last endpoint, d≤3 | 45.230906 | 0 | 1 |
| Either endpoint, d≤3 | 48.231017 | 0 | 7 |
| One-sided time gap ≤4.000156 µs | 46.230951 | 0 | 3 |
| Independently signed time gap ≤4.000156 µs | 50.231107 | 1 | 15 |

All values concern changes in X relative to the host midpoint, with a 50 µs relative threshold. No tested interval forced a violation. At five seconds the last d covering every comparison was 7 for one fixed endpoint, 3 for either endpoint, 6 for a one-sided time gap and 2 for signed time gaps of size (d+1)B. At the next d each had one undecided comparison. The largest observed five-second endpoint bound is 12 ps smaller than the coarse 48.231029 µs sum because the worst tail is negative and uses the lower conversion rate.

**Challenge to the horizon.** Under the either-endpoint model, 203 of the 12,377 Q pairs must be more than five physical seconds apart and one further pair might be. Their calculated relative intervals still hold under the rate premise. They cannot all be used as five-second physical examples.

The exploratory host filter checked H_j−L_i ≤5 seconds independently of the counter rate. It removed 192 surely older pairs and 26 that straddled the threshold. It added 183 previously omitted pairs. Of the resulting 12,342, one added idle comparison reached 51.282005 µs and was inconclusive. The other 12,341 satisfied the relative test. The distinction changes the hardware target.

**Derived sufficient target.** In this group the host-only interval for the change is centered at zero and extends more than 225 µs in each direction. It clips none of the three-count bounds. Reducing d from 3 to 2 for either endpoint shrinks both tails by at least 2 × 1.000037 µs, giving ≤49.281931 µs. Fixing the endpoint at d≤3 removes at least three counts, giving ≤48.281894 µs. These are design sensitivities on the recorded sample population, not observed apertures.

## A3 • Absolute phase still needs an independent tie

For selected targets, intersecting the current window with every same-epoch host window transferred from the preceding five seconds of Q gave a best full width of 204.294034 µs even under simultaneity. Allowing either endpoint at d≤3 gave 216.294490 µs. This particular calculation never attained the strict <50 µs width needed for a recentered ±25 µs placement. Other sources could do better.

The generated opposite-edge test bounds a later event without estimating how long each path took. A 30/170 µs forward/return split and a 170/30 µs split reproduce identical observations while moving the true phase by 140 µs. A raw round-trip residual of 200 µs gives a 201.000337 µs projected width in the example after bins and rate. Agreement on repeated exchanges cannot exclude a common bias.

A three-count ordered bracket permits at most 4.000156 µs between the two S readings. It would rule out each of the four [69–98 µs sequential-read examples](FINDINGS-B14.14A.md) for a matching anomaly if the original S truly belonged to that bracket. It cannot retrospectively select a cause, prove atomicity or identify a QPC phase.

## A4 • When would a calibration still help?

The scenarios give an independent hypothetical ±5 µs tie to the T event at the first eligible observation and the next eligible Q at least four or five seconds later. They assume d≤3, either endpoint, and 1 ms of separate validation. Calibration expires at five seconds from anchor submission. The target observation still expires after three seconds, at its successor, or earlier on revocation. The full sampler lifetime is retained, including gaps. The sample column is time with a recent usable past observation. The two current columns separately apply jump, bin and elapsed drift costs to a projected station clock.

| Cohort across five sessions | Refresh by Q | Ties | Supported positions | Sample <25 µs | Current <100 µs | Current <250 µs |
|---|---:|---:|---:|---:|---:|---:|
| Selected | 5 s | 1,268 | 4,244 / 4,634 | 53.0045% | 14.9567% | 51.8714% |
| Selected | 4 s | 1,515 | 4,634 / 4,634 | 58.2478% | 16.5026% | 56.9601% |
| All timely | 5 s | 1,451 | 7,151 / 7,902 | 88.7112% | 24.7426% | 87.1167% |
| All timely | 4 s | 1,759 | 7,902 / 7,902 | 98.9408% | 27.6528% | 97.0407% |

At five seconds in the selected population 390 targets expired. Of these 69 also exceeded the upper physical elapsed gate. They are counted once. The calibration deadline shortened another 768 intervals. Raising tie uncertainty to ±15 or ±20 µs left 3,152 or 1,268 positions below ±25 µs respectively.

### Exploratory constant validation cutoff

For the all-timely four-second scenario, the largest constant validation delay meeting 99.5% sample opportunity differed considerably by hour. Each search retained the original Q schedule and tested the next 100 ns tick. None of the three short sessions reached 99.5% even at zero added delay.

| Hour | Sample at zero delay | Sample at 1 ms | Last constant delay passing | Current <100 µs at 1 ms | Ideal <100 µs from H | Ideal <250 µs from H |
|---|---:|---:|---:|---:|---:|---:|
| Idle | 99.625621% | 99.526012% | 1.2611 ms | 28.351798% | 34.599949% | 99.660162% |
| Loaded | 99.557654% | 99.458266% | 0.5800 ms | 28.368171% | 34.603329% | 99.465374% |

The idle 1 ms losses split into 3.0709070 s without a timely observation, 10.4145539 s from calibration availability and 3.588 s of validation. Loaded losses were 6.9598394, 8.9825475 and 3.582 s. These are retrospective constant-delay design thresholds. They do not predict a future workload or validate a p95 delay target. The ideal columns grant perfect placement and immediate validation at Q while retaining the other budget terms and recorded interruptions.

## A5 • What the checks caught

Three constructed contradictions survived initial local checks. Adjacent records alone could hide a full-history timing contradiction. The first packet's own receipt and the two ends of the target bracket constrained an otherwise apparently feasible event. A budget calculation could credit incompatible host windows. The final code checks all prior constraints within each epoch, requires both endpoint times to fit, and refuses an inconsistent history before awarding time. Tests cover the original counterexamples, a valid shorter prefix, independent endpoint enumeration, changing spread, delayed validation, loss, stale events with fresh echoes, counter identity and one-tick boundaries.

**Decision.** Seek an independently documented dual-read or equivalent physical edge, its counter mapping and a separately bounded placement reference. For current time under 100 µs, also address the age term. The retained cadence cannot support that continuous goal with this budget even with perfect placement. Test rate and jumps against individually identified, independently timed events before narrowing them. Keep both acquisition holds, the controller ceiling and all publication policies unchanged.
