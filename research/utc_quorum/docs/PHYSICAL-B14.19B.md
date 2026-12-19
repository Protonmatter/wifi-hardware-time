# B14.19B • What a fresh physical event would buy

[Protocol](EXPERIMENT-B14.19.md) · [Interval derivation](EVENT-B14.18B.md) · [Source contract](VERIFICATION-B14.8A.md) · [Offline implementation](../clock_observer/physical19.py) · [Tests](../tests/test_physical19.py)

**At 2 Hz, a calibrated ±25 µs placement would still miss 99.5% guarded coverage under the current single-event rule.** With J = 25 µs and the most favorable exact starting rate, the maximum is 98.990% even with no delivery charge beyond waiting for the bracket to close. A measured rate of exactly nominal would yield 73.995%. The archived observations do not have either independent measurement.

## B4 • What must be observed

A host issues a one-use challenge. A candidate is a uniquely identified physical transmission with an independent timed pickup. The covered event is the station TX at a declared plane. Its actual hardware record must bind that challenge to the original word. Require the same frame, direction, transmission attempt, link, TSF bank, device epoch and hardware sequence in the independent identification. A retry needs its own association. Retain the original evidence, timestamps and loss accounting. An application echo or send-return time cannot supply that binding.

The generated ledger uses positive integer IDs, a resolved attempt, one independent record and strictly increasing event sequence and TSF word within a generation. It refuses wrap, reused challenges, generation regression and bank or link changes within a generation. A reset needs a new generation. These are explicit fixture conventions. A supported hardware implementation would need its own documented validity, wrap, clock and reset rules. An injected record cannot prove how its fields were obtained. A producer capable of relabeling a different advancing word consistently in every field could defeat the intake test.

Let the pickup read r in calibrated host time. Its mapping and readout uncertainty is ±a and its separate fixed bias is bounded by ±b. The pickup follows the TX plane by a delay in [d₀,d₁]. The admitted interval in host time is

~~~text
[max(L, r − a − b − d₁), min(H, r + a + b − d₀)].
~~~

Include drift, quantization, aperture and calibration residual in a or the path limits exactly once. The bias does not average away. For the generated 220 µs reading with a = 3 µs, b = 4 µs and 10–30 µs path, [100,300] µs becomes [183,217] µs. With an exact 20 µs path and only the same ±4 µs bias, each of three one-second-spaced readings permits station events 8 µs apart across the two histories. Both histories have identical increments.

Reject an empty intersection. The calibration must cover the event and pickup. The device record, independent record and mapping must all have arrived by use. Use must precede both calibration expiry and the three-second challenge deadline. The example rejects 15 negative ledgers including fresh echoes on old words, ambiguous attempts, stale generations, self-derived references, wrong planes and late mappings. Passing this conditional checklist grants no hardware or UTC qualification.

## B5 • Score the time available

Use 10 MHz host ticks and integer picoseconds for event positions. For a bracket center c, half-width P µs and query age t seconds from c, put p = P/10⁶. Only score t ≥ p. With initial rate error [u,v] ppm and base rate bounded by ±200 ppm, the maximum excess travel in µs and full width are

~~~text
I(r,s) = integral from 0 to s of min(200, r + 800x) dx
W(t) = 2P + 1 + 2J + I(v,t+p) + I(−u,t−p).
~~~

A strict ±100 µs exact midpoint requires W < 200 µs. The separate sufficient 0.5 µs rounding guard uses W < 199 µs. Failure of the guard alone leaves open whether a particular integer estimate could fit. The width never decreases. The two extreme trajectories begin ordered in rate and separate or saturate as time advances. The code finds the first failing integer picosecond, checks its predecessor and rounds the **absolute** crossing upward to the first failing host tick. The two different edge ages matter even for the sign of a precise rate reading.

### Ideal 2 Hz and one skipped event

Score one interval from receipt to the next receipt. The earliest possible receipt is c + max(p,D) in seconds for a total center-relative delivery and validation floor D. Even with D = 0, using an observation before the late edge would grant information too soon. A missing event adds one full period with no new receipt or revocation. These are steady-state cases with no startup penalty. Percentages use all 5,000,000 or 10,000,000 ticks. All rows below charge J = 25 µs and the rounding guard.

| P | Initial rate | First failing age, ms | D = 0 | D = 23 ms | D = 23 ms, one miss |
|---:|---|---:|---:|---:|---:|
| 0 µs | ±200 ppm | 370 | 74% | 69.4% | 34.7% |
| 0 µs | Exact nominal | 495 | 99% | 94.4% | 47.2% |
| 0 µs | Exact −200 or +200 ppm | 620 | 100% | 100% | 59.7% |
| 25 µs | ±200 ppm | 245 | 48.995% | 44.4% | 22.2% |
| 25 µs | Exact nominal | 370 | 73.995% | 69.4% | 34.7% |
| 25 µs | Exact −200 ppm | 494.975 | 98.990% | 94.395% | 47.1975% |
| 25 µs | Exact +200 ppm | 494.974492373 | 98.9899% | 94.3949% | 47.19745% |

For an exact rate r, each integral is concave in r because it integrates a minimum of affine functions. Their sum is minimized at a cap. Assigning −200 ppm to the longer, earlier edge minimizes the sum, since the excess at +200 minus that at −200 grows with age. Any interval containing r permits at least its width. At −200 ppm and t+p ≤ 0.5 s, the guarded radius is 26 + P − 200p + 200(t+p)² µs. For P = 25 the first failure is at 494.975 ms. Subtract 25 µs to get 4,949,500 usable ticks. This is a maximum for the declared full-width single-event rule. A better independent bracket, an intersection with other evidence or a stronger clock law changes the question.

Omitting only the rounding guard still leaves the most favorable rate short. For P = J = 25 µs at D = 0 the exact midpoint covers 4,974,689 of 5,000,000 ticks (99.49378%). The deficit is 311 ticks, or 31.1 µs per period.

Removing J while retaining P = 25 moves the guarded nominal first failing age to 495 ms and coverage to 98.995% at D = 0. Removing both J and P raises it to 620 ms. The full 64 cases include exact midpoint counts, both phase laws, delivery floors and missing-event tests. Exact rate at the event does not assert constant rate afterwards.

### The recorded schedule and the two possible histories

The historical inputs are the previously joined five sessions with 7,902 timely observations in 18 epochs. Keep the actual Q receipts, revocations, three-second lifetimes from L, successor cuts and session ends. The denominator is all 81,103,990,302 ticks, including startup, skipped slots, outages and tail. For each epoch construct the [simultaneous center history](EVENT-B14.18B.md) and its largest rigid translation less 1 ps. Place the hypothetical reference centers halfway along that translation, rounding down to integer ps. The smallest available translation is 198.299999 µs. Every ±25 µs interval fits the original bracket and precedes Q. This construction uses hindsight to choose a feasible set of synthetic outcomes. It cannot produce a calibration for a live reader.

Assume an independent calibrated reference and validation available by max(Q, c + D, c + p), rounded up to a host tick, valid through the original window. D = 23 ms is a floor on total delay. It is not added twice. No new processing measurements enter this comparison. Cut at the earliest original stop even when the next answer is pending. The table uses D = 0, J = 25 µs, the guard and the two full hours.

| Hypothetical placement and initial rate | Idle | Loaded |
|---|---:|---:|
| ±25 µs, ±200 ppm | 21.8864498% | 21.9186246% |
| ±25 µs, exact nominal | 34.3375568% | 34.3421233% |
| Exact placement, ±200 ppm | 34.3375568% | 34.3421233% |
| Exact placement, exact nominal | 46.7886638% | 46.7656220% |
| ±25 µs, exact −200 ppm sensitivity | 46.7861736% | 46.7631373% |
| Exact placement, exact −200 ppm sensitivity | 59.2397708% | 59.1891207% |

**Can past information rescue the nominal case?** Fix any prefix through the last available event. Move all its physical instants together to the early or late edges of the new brackets. Both histories retain every SoC increment, TSF increment, host bracket and hypothetical reference reading. Opposite constant biases of the independent reference suffice. Use the top TSF bin edge throughout the earlier history and the bottom throughout the later one. The checked piecewise linear base rates integrate to the observed increments, end at nominal at every event and stay within the rate and slew limits. Neither past path spends any phase allowance. After the last event use opposite saturated ramps and opposite allowed phase steps. At a positive query age after both edges these histories attain W for a nominal reading. They need not fit observations delivered later. Once W ≥ 200 µs, no causal estimate can be strictly within 100 µs of both under this information model. That claim uses the exact midpoint threshold. It does not require a single adversarial future to realize every refusal simultaneously.

The unknown-rate and cap-centered rows apply the single-event formula. No joint history with those extreme event rates was established for the archive. The cap sensitivities describe an optimistic design envelope, not measured performance. Counter identity, physical simultaneity, source calibration and future phase behavior remain open.

### Would a lower slew limit rescue the nominal design?

Under the extra premise of zero base-rate error at **both** ends of a measured interval d seconds, the integral magnitude is bounded by Kd²/4 µs. The triangle bound remains necessary if the cap cuts off its peak. Allow a count for each difference measurement, J = 25 µs, and the earlier SoC conversion range. With the TSF difference in µs, minimize 4 max(0, |10⁶d − ΔT| − 26)/d² over the allowed d. If the two intervals overlap the lower bound is zero. Otherwise the minimum is at an endpoint because any interior stationary point is a maximum. Take the largest such lower bound without crossing epochs.

The loaded interval ending at timely observation 3,180 has ΔS = 995,793 and ΔT = 995,689. The shortest possible duration is 995,828.844304 µs, leaving 113.844304 µs after all allowances. Thus K ≥ 459.200016 ppm/s. The idle bound is 347.540187 ppm/s at 2,217.

For the P = J = 25 µs guarded nominal rule to cover 99.5% at 2 Hz the last required age is 497.5249 ms with zero added floor, or 520.4999 ms with 23 ms. At the critical K both ramps are unsaturated, so K must be strictly below 98/(t²+p²), respectively 395.909964 or 361.730204 ppm/s. The loaded necessary bound excludes both choices under the stated extra premise. The result does not bound a general clock with unknown historical endpoint rates.

### Reproduction

Run from `research/utc_quorum` with Python 3.11+.

~~~powershell
python -B -W error -m unittest tests.test_physical19 tests.test_event_evidence18 tests.test_slew_limits tests.test_recent_anchors -q
ruff check clock_observer/physical19.py tests/test_physical19.py
mypy --explicit-package-bases clock_observer/physical19.py tests/test_physical19.py
~~~

`controls()` generates the intake, periodic and slew comparisons. `session(rows,start,end)` takes verified historical windows from the shared study, retaining all ticks. Each coverage record gives exact midpoint and guarded counts, the longest guarded refusal and denominator. A separate private check rebuilt the groups, Q marks, epochs and translations and compared both counts and the longest gap for all 160 historical cells using integer integration by subtracting the overshoot past saturation. The focused tests include an independent polynomial check at each periodic crossing and brute-force 100 ns checks around an off-grid crossing. No clock, network, device or policy operation is required by this module.
