# B14.21A • What can a reader enforce without its producer?

[Plan](EXPERIMENT-B14.21.md) · [Procedure](REPLAY-B14.21.md) · [Reader](../verification/stream21.cpp) · [Integer audit](../clock_observer/lease21.py) · [Delayed labels](FINDINGS-B14.21B.md)

**Expiry works locally. An early unannounced revocation remains invisible until the producer signals or the reader reaches its deadline.** Across 434,804 native successes with a lease, none survived its exclusive lease boundary or a definitely completed invalidation. In a separate induced early loss of the producer, each implementation accepted 150 calculations after the source was already revoked. Both results are consistent. The deadline and the state of the source answer different questions.

## A1 • Enforce expiry in the reader

One producer and three readers share a monotonic domain. The producer binds the generation to min(session end, Q + duration) before that generation becomes visible. The original receipt Q determines expiry. A queued update that installs late gets no extra time. The experiment trusts Q and the common domain. A wrong producer-supplied Q could compromise that guard.

The [native build](../verification/native21.py) preserves the B14.20 implementations and controls. After validating the original ticket, the reader tightens a private copy of the cutoff. It checks the provisional calculation at the sampled action and the after-mark, then loads the latest generation. The private result is discarded on failure. Tests cover a cutoff tie, one tick earlier, crossing expiry during calculation, delayed installation, wrong domain, replacement, producer return and recovery. The hidden-revocation test produces identical reader-visible inputs and identical successful replies in two different source histories.

The lease applies to this in-process reversible calculation. It cannot authorize a subsequent external effect. A stronger mechanism would need a source guarantee through the action or a trusted path that revokes before the change can matter.

## A2–A3 • Injected faults at real time

Each case ran with a shared board and five-slot pool, both with and without a 500 ms lease. Four nominal source slots began at Q=24 ms, 500 ms apart. An early revocation took effect at 274 ms. Each 1.8 s case had 1,080 scheduled opportunities at three reader phases. The counts below are **per board**. The two implementations gave identical counts on this generated schedule.

| Fault | Successful reads after hidden revocation, open / leased | Credited service, open / leased | Interpretation |
|---|---:|---:|---|
| Steady | 0 / 0 | 1,065 / 1,065 | Fifteen startup opportunities |
| Second observation omitted | 0 / 0 | 1,065 / 765 | 300 otherwise eligible opportunities lost to expiry |
| Ordinary replacement delayed 650 ms | 0 / 0 | 675 / 675 | 390 old replies on the open path lose nominal credit |
| Revocation delayed 400 ms before signal | 240 / 150 | 825 / 825 | The lease closes the last 150 ms of exposure |
| Signal before 400 ms wait | 0 / 0 | 825 / 825 | Readers reject the invalid generation |
| Writer exits before early signal | 915 / 150 | 150 / 150 | Old data persists in memory |
| Writer exits just after early signal | 0 / 0 | 150 / 150 | No fallback to the old frame |
| Writer exits at ordinary second Q | 0 / 0 | 300 / 300 | 765 open replies crossed the expected update |

After early exit without signaling, the latest observed post-revocation action was 1,524.3345 ms on the open path and 249.3347 ms on the leased path. These are observed maxima within the workload. The illustrative 250 ms ceiling comes from the remaining half of the 500 ms lease, given this exact source change. An earlier change can leave almost the entire lease exposed. After the 400 ms pre-signal pause the three leased shared readers first recovered on generation 3 between 401.0012 and 404.3350 ms after the revocation. The 650 ms backlog also resumed with generation 3. The second generation's nominal lifetime had ended.

A writer exit here is a controlled return from the publication loop. The process and consumers stay alive. The test does not simulate an operating-system crash or corruption of shared memory. The early changes are injected facts. They are not measured Qualcomm corrections.

## A4 • Repeated historical workload

At 200× compression, one 2 ms physical reader period represents 400 ms of source time. Each consumer uses a different phase. The second base offset is 333,333 physical ns, close to one-sixth period. Repeat each offset twice, reversing the ordering within matched pairs. Use a one-second lease anchored to Q. This is an exploratory policy for these approximately 1 Hz sessions. It is not a measured bound on delivery.

| Source recording | Board | Credited / scheduled across four runs | Share | Skipped slots | Lease refusals | Largest completion gap |
|---|---|---:|---:|---:|---:|---:|
| Idle | Shared | 105,294 / 108,064 | 97.436704% | 14 | 1,780 | 18.0025 ms |
| Idle | Pool | 105,192 / 108,064 | 97.342316% | 111 | 1,798 | 30.8387 ms |
| Loaded | Shared | 107,178 / 108,122 | 99.126912% | 4 | 387 | 22.0017 ms |
| Loaded | Pool | 106,976 / 108,122 | 98.940086% | 126 | 439 | 45.3179 ms |

The gap is physical elapsed time between credited completions for one reader, including both edges. Scheduled-to-finish p95 ranged from 1.767 to 2.534 µs across historical runs. The figures include attempted refusals. Skips have no latency. The full denominators include startup, expiry and recovery. The extra 100 ns cross-thread screen from [B14.20A](ORDERING-B14.20A.md) applies before time scaling.

Across eight matched historical pairs, shared met the joint preference test once and the pool never did. The outer two runs of each four-run historical group used shared access. The generated groups similarly put the open case on the outside. Within-pair order and phase were balanced, but a run-position effect is still possible. The active host was uncontrolled, including other local analysis. The source labels describe the archived recordings. Do not infer a general speed ranking or live availability from these timings.

## A5 • Audit and decision

The single block contains 466,932 scheduled opportunities, 466,677 attempts, 449,534 native successes and 444,260 credited slots across all 48 cases. The full accounting includes 255 skipped opportunities and 5,247 successful calculations crossing a nominal source update. The latter include 2,910 over an injected revocation. There were no such hidden-revocation successes in the archived cases. Refusal counts and missed slots use different denominators. A late margin or ambiguous timing condition can overlap another exclusion.

The first recording manifest omitted the inherited Python reader parser from its source list. Its bytes matched the parent Git tree and the separately pinned B14.20 report. The [corrected verifier](../verification/study21.py) now requires that digest. It accepts the original recording identity only for its exact pinned manifest and reservation, keeps the recorded and replay source lists separate, and marks the inherited check as retrospective. The executable, schedules, transcripts and original manifests stayed untouched. The replay distinguishes latent source breaks from definitely published transitions. It matched every original count, interval check and preference after accounting for the more precise field names. This cannot prove that no transient local file change occurred during acquisition.

**Decision.** Keep the simpler shared-access implementation as the research baseline. Preserve reader-enforced expiry as a tested option. A 500 ms lease removes continued use after its own deadline, at a cost when a benign update is missing. Test an independently bounded revocation mechanism before relying on the clock for a real action. No production change, station acquisition or clock qualification follows.
