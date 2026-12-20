# B12 • How long can an application serve independent time?

**A separate clock can run without the Windows wall. This implementation missed its latency target, and the measured Wi-Fi pilot never supplied an admissible interval.** On this host the two failures require different work. Reducing lookup time cannot repair an interval tens of milliseconds wide.

18 December 2026 · [Frozen plan](EXPERIMENT-B12.md) · [Runbook](LOCAL-CLOCK.md#experiment-b12) · [Wired witness](WITNESS-B12.md) · [Clock ownership](CLOCK-OWNERSHIP.md)

## What the Windows trial measured

Four 120 s periods ran on one 10 MHz QPC Windows host in desktop, hashing load, hashing load, desktop order. All 1,932 passive status reads reported AC. That describes the reported line state only. Windows Time remained running. The trial used generated packets, the live caller, a producer thread and a separate Windows wall read. It sent no timing packets. Comparing a generated epoch numerically to this machine's wall would be meaningless.

Each period scheduled 24 updates and eight events per update. Within every period and phase, each API went first 12 times. The timer spans the application call through caller validation. Entries below are µs for accepted requests, using the median and nearest-rank tails. The status named `idle` means ordinary desktop use with no added worker.

| Workload | First read | Covered | Accepted | Median | p95 | p99 | Max | Above 50 µs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Desktop | Application | 192 | 120 | 42.35 | 109.8 | 224.2 | 270.3 | 33 |
| Desktop | Windows | 192 | 120 | 41.40 | 102.2 | 169.7 | 325.8 | 29 |
| Loaded | Application | 192 | 120 | 41.90 | 96.4 | 215.6 | 285.6 | 22 |
| Loaded | Windows | 192 | 120 | 41.60 | 63.3 | 123.4 | 126.2 | 18 |
| All | Both orders | 768 | 480 | 41.80 | 98.1 | 215.6 | 325.8 | 102 |

Every cell met the 95% observation requirement and missed the 50 µs p95 requirement. All 480 releases agreed with the independent fixture arithmetic. No entry crossed a phase. The other 288 requests expired before lookup. The application call alone had p95 83.3 µs. The separate direct Windows read had p95 8.0 µs over 768 observations, with a different contract. These costs cannot rank UTC accuracy or identify a service as the cause. Four periods do not establish a causal load or order effect.

### Why five of eight phases succeeded

The four generated operators had 200 µs round trips, 21 µs allowance per side, staggered receipt times and a +20 ppm point slope. The initial farthest endpoint was 127,026 ns away. With age `d` in ns, the monotone guard was

```text
127026 + ceil(100 d / 1000000) + ceil(20 d / 1000000) <= 400000
```

At 2,274,780,000 ns the guard is exactly 400,000 ns. One ns later it is 400,001 ns. This guard pays for growth about nominal QPC and motion of the estimated center. Replacing 100 ppm with a fitted frequency would discard the rate assumption. At age five seconds the guard is 727,026 ns. Under this fixture a continuous five-second interval would require total growth at most 54.5948 ppm before rounding and overhead, or a shorter refresh interval. Even a zero initial radius at 100 ppm cannot last five seconds under 400 µs.

Every request at 25, 250, 1,000, 2,000 and 2,200 ms succeeded. Every one at 2,500, 4,000 and 4,900 ms abstained. **62.5% is the scheduled success fraction.** Uniform event time would see an ideal duty fraction of about 45.50% before publication and validation costs. Neither describes measured network availability.

## What happened with recorded packets

The completed QPC pilot contained 40 exchanges across ten 70 s rounds. The replay checked the manifest, completion and conditions against the same evidence used for B11. It treated the last q₄ of each batch as the earliest possible publication, an optimistic assumption. The archive lacks actual processing times, an attested boot and a wired witness. Each of 80 Windows read brackets was evaluated against earlier completed rounds only.

| Reason for withholding time | Events |
|---|---:|
| First publication unavailable | 8 |
| Acquiring | 40 |
| Already stale | 32 |
| Released | **0** |

The first five cohorts were acquiring. The five later cohorts had fresh radii of 48.838298, 47.706186, 43.059818, 43.182044 and 43.750859 ms. Even the smallest was over 107 times the 400 µs allocation. The last fit was −33.158 ppm. No legacy 60 s window formed. Corrupting or removing wall-derived values **after archive admission** left every estimator state unchanged. The integrity check itself still requires the original archived bytes.

A separate offline diagnostic could project across 56 brackets, including acquisition and expiry. The median signed projected application minus Windows difference was +448.8155 µs. Its median guard was 56.959943 ms. **All 56 conditional difference intervals included zero.** They include 200 ns outward padding per side for the wall comparison. They provide no accuracy ranking. No diagnostic projection was served. The older system-timescale hour and the station recordings are separate experiments.

## What the controlled comparison established

Each row uses eight blocks, 32 warm updates and 12 scored updates per block with four events each. Drift alternates ±20 ppm. Each block reuses the exact virtual input trace across two freshly initialized algorithms, with four blocks per order in each case. One holds the latest phase, the other extrapolates a frequency from two points. Load here changes simulated publication and validation delays. Neither algorithm implements a named product. Common-event controller rankings use the full ±50 µs simulated witness interval, including events where the application abstained.

| Virtual input | Application served / 384 | Truth outside served guard | Phase wins | Frequency wins | Unresolved |
|---|---:|---:|---:|---:|---:|
| Symmetric, 200 µs RTT | 192 | 0 | 0 | 44 | 340 |
| Shared +80 µs bias, 200 µs RTT | 192 | 0 | 131 | 192 | 61 |
| Shared +2 ms bias, 6 ms RTT | 0 | — | 192 | 192 | 0 |
| Shared +2 ms bad stamps, 200 µs RTT | 192 | **192** | 192 | 192 | 0 |

The application appears in both arms and is counted once. In each releasing case 96 were tracking and 96 were holdover. Each missed heartbeat preserved the existing deadline. A clean refresh restored tracking. A later incompatible vote revoked the epoch and a fresh epoch needed 120 s before first tracking. The final row deliberately violates the honest-majority premise. Consistent sources can all be wrong. Counting wins also hides absolute error when both controllers are biased.

## Engineering findings and disposition

| Priority | Location and impact | Treatment and check |
|---|---|---|
| P0 | `application.Clock._update` could accept successive changes individually compatible with a single prior window even when the full history admitted no trajectory | Carry the reachable union in millionths of a ns as a veto only. The +250 and +500 µs sequence one second apart must invalidate. Keep full fresh majority pieces in public projections. |
| P0 | `application.Board.publish` could make a preempted writer appear visible too early | Mark visibility again after installation. Require identity at validation. Reject replacement, contention and stale reads. Replay the actual publication timeline. |
| P0 | `witness.review` could mask a short impossible jump with rounded growth | Propagate the entire prefix at 1/10,000 ns precision. At zero uncertainty 100 ns over 100 ns passes and 101 ns fails. |
| P1 | `witness_review.verify_artifacts` and `application_study.compare_controllers` could accept changed declarations or silently omit common events | Bind typed artifacts to evidence class and content. Test rehashed header changes. Score all 384 controller pairs even in the all-stale case. |
| P1 | `application.Clock` and `Board.lookup` cannot meet the joint availability and caller targets here | Preserve abstention and the deadline. Benchmark any new representation against the same oracle and phases before a live comparison. |

The ten-sample per-host rate history retains observations at least 15 s apart. Ten adjacent five-second observations would span only 45 s. This thinning applies only to the regression. Every eligible current observation still competes for its operator's vote. Its host needs at least three usable observations. The point uses the deepest agreeing group and at least three independent host slopes. Revisions can move event estimates backward across publications. Keep QPC for ordering.

## What would change the decision

1. Establish an independent wired UTC path with the [witness procedure](WITNESS-B12.md). First verify labels, lock, path separation and uncertainty. A parser cannot establish them. The exported example has six scheduled events, five observations and four pairs. It deliberately exercises a tie, an unresolved ranking, an abstention and a missing observation.
2. Address the input uncertainty before treating a faster caller as a timing solution. For a local cost experiment, keep identical forecasts and integer bounds and measure an optimized reader against the caller deadline. A shorter virtual cadence is a useful sensitivity test. It does not authorize more public traffic.
3. Compare Windows and application predictions against held-out truth at identical events. Only then consider a separately approved one-writer crossover on an isolated host. B12 supplies no evidence that replacing W32Time would correct this path.

No change to the independent UTC voter, qualification profile, clock discipline, station sampler or device settings. No physical witness, new Wi-Fi packet series or product comparison was performed. The 100 ppm envelope, operator independence and timestamp quality remain assumptions. All outcomes are research diagnostics.
