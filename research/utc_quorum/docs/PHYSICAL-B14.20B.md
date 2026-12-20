# B14.20B • What the physical observations can guarantee

[Plan](EXPERIMENT-B14.20.md) · [Prior derivation](PHYSICAL-B14.19B.md) · [Model](../clock_observer/physical20.py) · [Replay](../verification/design20.py) · [Tests](../tests/test_design20.py)

**Two histories fit the same 7,902 observations while their instantaneous rates differ by 142 ppm at every event.** This holds even if an observer learns the exact event times in the constructed realization. An independent rate measurement could distinguish them. The archive supplies neither that measurement nor a calibrated absolute latch.

## B3 • A shared counter still needs an independent time mapping

Let the physical event have a host bracket [L,H]. The shared latch reads x after conversion to host time. Its true time minus event time lies in [s₀,s₁]. Negative skew means the latch came first. Include each uncertainty once. For differential drift ρ ppm over at most a seconds, the mapping error in µs is

~~~text
u = quantization + fixed bias + mapping residual + ρa
event = [max(L, x − u − s₁), min(H, x + u − s₀)].
~~~

The age limit and drift must bound extrapolation over the applicable interval. A shared uncalibrated offset persists even across many observations. The five-session construction still permits a rigid translation of at least 198.299999 µs in each epoch without changing counter increments. Two histories displaced that far cannot both meet ±10 µs for one common estimate.

The generated test uses a 202 µs mapped latch, [−2,+6] µs skew, 1 µs quantization, 1 µs bias, 3 µs calibration residual and a conservative 1 µs drift allowance. Intersection with [100,300] gives [190,210] µs. Equality passes. One additional picosecond of bias fails. The bracket is closed, with fractional picoseconds retained.

Require a unique original TX attempt, challenge, frame, link, bank, epoch and sequence on both records, an independent mapping source, and validity over both physical instants through the action. All three readiness marks must precede the decision. This single-event design check assumes the [prior fresh-record ledger](PHYSICAL-B14.19B.md) and an independently established calibration and age limit. It cannot attest those fields or detect a consistent relabeling across all sources.

## B4 • A rate counterexample across all five sessions

Rebuild the B14.18 simultaneous realization separately in each epoch. The shared event positions fit all original host brackets before receipt. Consecutive durations fit [1,000,037,1,000,039] ps per SoC count with one fixed position in each count bin. Use the same fixed TSF bin position throughout, no phase changes, ±200 ppm rate bounds and 800 ppm/s maximum rate change. No interval bridges a revocation or expired epoch. These are conditional clock assumptions.

For duration d seconds and TSF increment ΔT in µs, the required excess integral is v = ΔT − 10⁶d µs. Start the first history at +r ppm, the second at −r, and reverse both signs at every sample. For initial rate z equal to either sign and elapsed time x, define

~~~text
high(x) = min(200, z + 800x, −z + 800(d−x))
low(x)  = max(−200, z − 800x, −z − 800(d−x)).
~~~

Reaching either cap and returning to −z takes 0.5 s. Every gap passed that duration check. For either sign the two areas are ±A, where

~~~text
A = 200d − (200² + r²)/800.
~~~

Each area follows by subtracting the two triangular deficits at the endpoints from the capped rectangle. When |v| ≤ A, interpolate low and high with high weight (v + A)/(2A). If A = 0 only zero excess works. The interpolation keeps the same cap, slew bound and endpoint rates. The implementation builds the union of the ramp knots, checks each slope and endpoint, integrates the linear segments as trapezoids with exact rational arithmetic and passes the final rate into the next gap.

| Session by attempts | Timely | Epochs | Gaps | ±72 ppm failures |
|---|---:|---:|---:|---:|
| 146 idle | 146 | 9 | 137 | 0 |
| 289 idle | 289 | 2 | 287 | 0 |
| 297 idle | 297 | 1 | 296 | 0 |
| 3,585 loaded | 3,582 | 4 | 3,578 | 1 |
| 3,589 idle | 3,588 | 2 | 3,586 | 0 |
| **7,906** | **7,902** | **18** | **7,884** | **1** |

The minimum 200d − |v| was 56.3374977736 µs at loaded timely observation 3,180. The ±71 ppm construction requires 56.30125 µs, leaving **0.0362477736 µs**. For ±72 ppm it needs 56.48 µs, a **0.1425022264 µs deficit**. That failure concerns this alternating pattern on this realization. It does not bound all possible rates. At ±71 ppm the entire pair works. Identical observations force any timestamp-only point estimator to err by at least 71 ppm in one history at each event, even with future timestamps. The worse history may differ from one event to the next. The archive does not identify either path as the actual clock.

### A separate instrument with a finite observation window

Let h be the indicated gate duration, δ its absolute error, and y the reported change after known corrections. Use the same units for all three. Combine differential quantization, calibration and remaining cumulative correction uncertainty in E. With h > δ and y ≥ E, enclose the actual mean rate error in ppm by

~~~text
[10⁶(y−E)/(h+δ) − 10⁶, 10⁶(y+E)/(h−δ) − 10⁶].
~~~

Take the larger distance from the indicated mean 10⁶y/h − 10⁶. To cover the instantaneous event rate, add K(h+δ)/2 for a trailing gate or K(h+δ)/4 for a centered gate, plus K times the uncertainty in event alignment with the true endpoint or midpoint. Use seconds for these slew terms. The factors follow by integrating distance to the endpoint or midpoint. A fixed common bias cancels only if independently shown to be shared. Account for frequency calibration over the actual duration in E.

At K = 800 ppm/s, with perfect elapsed duration and alignment, a 12.5 ms trailing gate with 62.5 ns total differential error just meets ±10 ppm. A 25 ms centered gate allows 125 ns but closes 12.5 ms after the event. Add alignment uncertainty and readout latency for availability. A 1 ps increase in differential uncertainty or elapsed uncertainty fails either boundary design at the tested nominal reading. A 1 µs bin alone gives 85 ppm for the specified trailing gate. Adding 1 µs of possible correction to the centered design gives 50 ppm. These are sufficient error budgets for this instrument model.

## B5 • Coverage at action time

Use an independent correction bound through the sampled action. Add residual uncertainty on confirmed changes to a bound on cumulative unreported change between the trusted coverage watermark and action. A log with only a short gap still allows a hidden ±25 µs step under the prior model. If even that cumulative bound is unavailable, refuse the estimate. The ±5 µs case assumes a separate guarantee, illustrated by 2 µs known residual plus 3 µs cumulative unseen allowance. The calculation does not establish that guarantee.

For a single event with half-placement P µs, phase allowance J µs and rate half-width e ppm, the worst guarded radius near the crossing in µs is

~~~text
R(t) = P + J + 1 + 200t − (200 − e)²/1600.
~~~

Age t in seconds runs from bracket center. The 1 µs covers a half count and the separate half-count rounding guard. As in [B14.19](PHYSICAL-B14.19B.md), the two edge ages are t ± P/10⁶. It suffices for both ramps at rate center zero to saturate before the crossing. For any other center, the two integrated upper envelopes are concave functions of center, including clipping at the outward caps. Their derivatives cancel at zero once both symmetric ramps saturate. Thus zero maximizes width even when some off-center ramps have yet to saturate. Width never decreases with age. The calculation checks saturation at the preceding tick and rounds the exact equality age upward to the first failing tick. The evaluated domain is 0–25 µs for P and J and 0–25 ppm for e.

Score two 500 ms source periods, starting at first receipt and ending just before the third nominal receipt, on the 10 MHz grid. Denominator 10,000,000 lookup ticks. For each visible record, credit starts at receipt plus fit time. It ends before the earlier of the first failing age and the next invalidation, shifted earlier by the lookup-to-action delay. The same record must survive through action. A retry delays the second receipt for the original event, preserving the old record until invalidation or expiry. An omission has no invalidation. A revocation invalidates on time and installs nothing. These scores use an ideal schedule, separate from both the historical sessions and the native reader study.

| Variant from P = 10 µs, e = 10 ppm, J = 5 µs, D = 23 ms | Guarded fraction | Longest gap, ms |
|---|---:|---:|
| No additional latency | 100% | 0 |
| J = 25 µs | 81.9625% | 90.1875 |
| P = 15 µs | 96.9625% | 15.1875 |
| e = 20 ppm | 99.65% | 1.75 |
| e = 21 ppm | 99.42564% | 2.8718 |
| D = 35.3125 ms | 99.5% | 2.5 |
| D = 35.3126 ms | 99.49998% | 2.5001 |
| Fit blackout 2.5 ms per receipt | 99.5% | 2.5 |
| Lookup to action 2.5 ms | 99.5% | 2.5 |
| Fit and action delay each 1.25 ms | 99.5% | 2.5 |
| Centered gate in parallel with delivery | 100% | 0 |
| Centered gate adds 12.5 ms before delivery | 99.4625% | 2.6875 |
| Second receipt delayed 15 ms | 99.48125% | 5.1875 |
| Second event omitted | 50.98125% | 490.1875 |
| Second event revoked | 50% | 500 |

The first failing ages are 532.8125 ms for J = 5 and 432.8125 ms for J = 25. The first case gives 9.8125 ms extra **pre-invalidation** delivery time for uninterrupted coverage and 12.3125 ms extra at 99.5%. That slack cannot hide an installation blackout. Increasing the 2.5 ms blackout by one tick also loses the 99.5% target.

## Reproduction and limits

From `research/utc_quorum`, use Python 3.11+ with a fresh output filename. Archive replay requires five original local folders, the pinned baseline and B14.18 report, and a Windows MSVC C++17 developer shell for the previous native join checker. Set the variables to approved absolute local paths. The simulation uses no archive.

~~~powershell
python -B -W error -m unittest tests.test_design20 tests.test_physical19 tests.test_event_evidence18 -q
python -B -W error -m verification.design20 --simulate --output "$out/generated.json"
python -B -W error -m verification.design20 --baseline $baseline --previous $previous --station @folders --output "$out/history.json"
~~~

Exit 0 means generated controls completed, 1 means arithmetic or roster disagreement, 2 means invalid inputs, missing toolchain or a nonfresh output, and 3 means the unqualified archive report was written. The CLI creates only the specified report and temporary build material. Keep outputs private. No capture or policy changes. Both acquisition holds remain in force. Neither station accuracy, UTC, an AP relationship nor physical instrument support has been demonstrated.
