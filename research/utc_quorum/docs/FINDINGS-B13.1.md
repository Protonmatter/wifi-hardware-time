# B13.1 • Native application clock on Windows ARM64

18 December 2026 · [Frozen plan](EXPERIMENT-B13.1.md) · [Counter range amendment](EXPERIMENT-B13.1-RANGE.md) · [Build, use and replay](LOCAL-CLOCK.md#experiment-b131)

**The corrected native reader reached 45.6 µs p95 through validation.** This was 58.6% lower than the 110.1 µs Python p95 on the same events. Native was faster in 451 of 480 pairs. The median paired saving was 19.85 µs. The historical B12 value of 98.1 µs came from a separate series.

## Decision

| Criterion | Corrected series |
|---|---|
| Coverage and paired availability | Pass |
| Native p95 ≤50 µs in every workload and Windows read order | Miss, 3 of 4 groups |
| Native median ≤20 µs in those groups | Pass, 4 of 4 groups |
| Both targets in every reader-order subgroup | 4 of 8 subgroups |
| Lower paired p95 than Python per original group | 4 of 4 groups |
| Full candidate rule | Miss |

The desktop group with the clock pair before the Windows read missed the 50 µs limit by 0.8 µs. All four native-first subgroups exceeded the 20 µs median target. The reader is opt-in. Python remains the default and the exact reference. Both releases and abstentions matched. Performance is conditional on this host and synthetic input. No UTC qualification or controller change follows.

## What ran

Two complete series ran on the same 10 MHz QPC host. The first build exposed a computed-deadline range defect during testing. We kept all its data. A separate run with the corrected binary determines the decision. Each series used desktop, loaded, loaded, desktop periods of 120 s each. Each scheduled 96 updates and 768 events. A separate observer reported AC on 1,932 of 1,932 samples in the first series and 1,932 of 1,932 in the second.

A trusted B12 producer published generated operator observations into one board. At each event both readers used the same QPC value and read the same board. Each reader independently obtained a provisional value and validated the actual return time. A separate Windows read occurred before or after the pair. Within each period, wall order and phase, each reader went first six times. The two bounded hashing periods per series used the existing load worker. The default observer, quorum estimator and station clock were untouched.

All timings below are µs from caller entry through validation return on the 480 valid pairs per series. Each implementation withheld the same 288 stale events. Median is the midpoint of the two central observations for even samples. Tail statistics are nearest ranks. The timing includes the return of Python objects and caller QPC reads. Actual power states, background activity and scheduling can affect the results.

| Series and reader | Median | p95 | p99 | Max | Above 50 µs |
|---|---:|---:|---:|---:|---:|
| Development · Native | 21.60 | 56.7 | 108.8 | 260.6 | 28 |
| Development · Python | 35.00 | 96.2 | 145.7 | 235.3 | 66 |
| Corrected · Native | 18.35 | 45.6 | 105.3 | 220.9 | 19 |
| Corrected · Python | 34.20 | 110.1 | 162.6 | 570.0 | 93 |

### Corrected build by workload and Windows order

| Workload | First operation | Native median | Native p95 | Native p99 | Python median | Python p95 | Native faster |
|---|---|---:|---:|---:|---:|---:|---:|
| Desktop | Pair | 18.90 | 50.8 | 113.2 | 34.90 | 104.7 | 109/120 |
| Desktop | Windows | 18.35 | 35.3 | 60.6 | 33.65 | 98.8 | 116/120 |
| Loaded | Pair | 18.40 | 45.6 | 74.3 | 32.65 | 90.9 | 111/120 |
| Loaded | Windows | 16.90 | 30.2 | 93.8 | 35.10 | 118.0 | 115/120 |

### How much read order mattered

When native ran first its median was 22.20 µs and its p95 was 50.8 µs. When native ran second these were 13.00 and 26.2 µs. The Python-first p95 was 111.0 µs. The first-reader comparisons use different counterbalanced events. They are a useful check on sensitivity to ordering. They cannot identify a particular cache effect, clock adjustment or scheduling cause.

| Workload | First operation | First reader | Native median | Native p95 | Native p99 | Python median | Python p95 | Native faster |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Desktop | Pair | Native | 22.10 | 52.7 | 130.3 | 30.05 | 73.9 | 52/60 |
| Desktop | Pair | Python | 13.75 | 26.2 | 105.3 | 39.75 | 116.0 | 57/60 |
| Desktop | Windows | Native | 22.25 | 36.5 | 60.6 | 30.50 | 110.1 | 57/60 |
| Desktop | Windows | Python | 12.65 | 30.7 | 164.0 | 37.95 | 96.2 | 59/60 |
| Loaded | Pair | Native | 22.00 | 47.8 | 74.3 | 29.85 | 80.9 | 52/60 |
| Loaded | Pair | Python | 13.10 | 30.0 | 90.2 | 38.20 | 111.5 | 59/60 |
| Loaded | Windows | Native | 22.45 | 39.5 | 220.9 | 31.20 | 116.5 | 56/60 |
| Loaded | Windows | Python | 13.00 | 16.6 | 68.5 | 40.95 | 118.0 | 59/60 |

### Corrected periods

| Period | Workload | Native median | Native p95 | Native p99 | Python median | Python p95 | Native faster |
|---|---|---:|---:|---:|---:|---:|---:|
| 1 | Desktop | 19.25 | 52.7 | 130.3 | 34.75 | 107.3 | 112/120 |
| 2 | Loaded | 16.90 | 26.8 | 83.1 | 34.10 | 123.0 | 116/120 |
| 3 | Loaded | 19.20 | 47.8 | 90.2 | 34.30 | 88.4 | 110/120 |
| 4 | Desktop | 18.15 | 44.5 | 53.8 | 34.30 | 99.5 | 113/120 |

### Timing decomposition

Of 19 native calls above 50 µs, 13 had crossed the threshold by lookup return. Another 6 crossed it during validation and the final counter read. Lookup p95 was 35.1 µs. The separate validation span p95 was 4.5 µs. We measured both spans per call. Their percentiles do not add. This is an exploratory decomposition after the plan. It has no effect on eligibility.

## Exactness and failure paths

- [Native projection and validation](../verification/application_reader.cpp) use the existing lock, visibility mark and publication identity. A reader retains a strong reference, checks the domain, refuses stale or unavailable state and independently validates the returned generation, time direction and expiry. The caller checks expiration again after validation. A provisional value may never be consumed on its own.
- The integer calculation rounds the signed fit to nearest even and the two guard charges outward. A checked word path handles bounded products and a common single interval. Larger fractions, split regions and wider epochs retain arbitrary precision through the CPython integer API. All pieces, offset, UTC, guard and radius were checked against [Python](../clock_observer/application.py). The independent B12 fixture oracle enumerates all three-of-four intersections.
- **P0 for exact equivalence.** In the first build, `lookup` and `validate` tried to convert a derived deadline to an unsigned 64-bit coordinate. The publication can legitimately outlive that representable range. The new counterexample failed on the first source and passed with exact integer comparisons. The revised tests include the largest event, disjoint regions, signed ties, overflow, generation replacement, failed installation, a paused writer and lock cleanup after a failed read. The original run was far from that boundary.
- The paired trial and [offline reader](../verification/native_application_report.py) bind the protocol, source, image hash, acquisition receipts, power, worker lifetime, phase and both order assignments. Offline replay reads the native image as bytes only. A digest establishes consistency with a declared build. It cannot attest a machine, clock or binary author.
- Development source SHA-256 was `b9b5d28e649ac4f65585581ba926439faf0b511233d1c7cccd4d70a389a01a91`. Corrected source SHA-256 was `b00938484719d3eb4e6995cca8d9b0df29e9077d84270e4804c3aedf1a7341d9`. Replay each with its own source revision. The amended build also reduces argument packing and uses checked single-interval arithmetic. The trials are separated in time, so any change between them cannot be attributed to a particular optimization.

## Limits and next decision

The same five B12 phases were admissible and the same three expired in every cycle. The first-invalid age remains 2,274,780,001 ns. A faster reader cannot increase that validity window. No new station capture, public timing request or time-service action occurred. Results describe software delivery cost. They provide no measurement of oscillator accuracy, Wi-Fi asymmetry or absolute UTC error.

For a single-reader application, budget against the first-reader result. A useful follow-up would isolate call dispatch, publication access, integer arithmetic and Python object creation with independently timed controls after the same idle gaps. Preserve the uninstrumented end-to-end measurement as the acceptance test. Keep the full validity and generation checks in both paths.
