# B14.22A • When can a reader know a clock is no longer valid?

[Plan](EXPERIMENT-B14.22.md) · [Native protocol](AUTHORITY-B14.22A.md) · [Replay](REPLAY-B14.22.md) · [Buffered timestamps](FINDINGS-B14.22B.md)

**A separate authority channel stopped the observed use of an old grant after the revocation was delivered.** It did not protect the interval between a source change and its notification. In the 25 ms delayed-exit trials there were still 240 old calculations before delivery. A lost notice left almost 250 ms of exposure. Keep the 500 ms reader lease and the notification check as separate defenses in this experiment. No operating clock or driver was changed.

## A1 • Independent from the publisher

An additional native thread delivered scripted grant and revoke notices. It used its own wait loop and no frame lock. A fresh in-process domain owned the channel. Only the notifier could advance its state. Sealing an era prevented a replayed grant from reopening it. Granting a newer era could not authorize an older frame. Readers checked both the clock frame and the matching grant around a tentative private calculation. The comparison path logged the same two authority observations without applying them. Both paths enforced the original Q-based lease and interval cutoff.

The [implementation](../verification/stream22.cpp) shares one scheduler, process, host and counter. Notices were generated in memory. Neither software separation nor a correct counter proves timely hardware notification. The tests assume the input was trusted and bound to this session. An actual restart needs a new unambiguous incarnation and a trusted binding beyond this process.

## A2–A3 • Loss, delay and recovery

Three readers had 5 ms periods over a 900 ms generated session. The first Q was at 24 ms, its lease expired at 524 ms and a hidden revocation was injected at 274.173 ms. A stopped producer returned before invalidating the board. In each of the 48 exit runs with a delivered withdrawal the publisher-return mark preceded both the notifier wake and update bracket by more than a physical counter tick.

The table counts **native successes after the injected change**, even when the subsequent audit withheld service credit. Each count combines both storage policies and both phases. The run counts are per authority setting. The scenarios use different trial counts.

| Scenario | Runs per setting | Lease only | Lease plus authority | Last exposed guarded action after change |
|---|---:|---:|---:|---:|
| Writer returns, 1 ms notice | 4 | 598 | 2 | 0.8282 ms |
| Writer returns, 25 ms notice | 16 | 2,388 | 240 | 24.9978 ms |
| Writer returns, notice lost | 4 | 598 | 598 | 249.1614 ms |
| Writer returns, revoke then stale grant | 4 | 598 | 60 | 24.9948 ms |
| Publisher pauses 400 ms before invalidation, 25 ms notice | 16 | 2,392 | 240 | 24.9964 ms |

With a delayed exit notice the observed update lag was 25.0001–25.0006 ms. In the recovery runs the channel granted era 2 while the clock producer remained paused. That grant did not restore era 1. All 48 guarded readers recovered on clock publication 3, from 400.8277 to 404.9967 ms after the change. Duplicate and late prior-era notices left the grant sealed. Withholding the initial grant produced no guarded successes and 2,102 control successes across four trials per setting.

The late action ages are observations. Given the injected change time, the remaining nominal authority lifetime was 249.827 ms. A revocation earlier in the lease could leave more time exposed. When the writer and notification path both fail, this design has no positive evidence of continued validity beyond the source contract.

## A4 • Balanced comparisons

The [driver](../verification/study22.py) used a four-treatment balanced order across two phases. In each phase of the five primary workloads, each treatment occupied every ordinal position once and each ordered pair of different treatments appeared once as adjacent runs. The four additional controls ran once per treatment and phase. The two historical workloads used the original first 120 s of each hour at 200×. Historical notification timing was simulated from input transitions. The complete five sessions belong to the separate buffered study.

| Workload | Credited, lease only | Credited, guarded | Largest guarded completion gap |
|---|---:|---:|---:|
| Generated steady | 8,408 / 8,640 | 8,408 / 8,640 | 28.3461 ms |
| Generated 25 ms delay and exit | 2,408 / 8,640 | 2,408 / 8,640 | 629.9995 ms |
| Generated recovery | 4,568 / 8,640 | 4,568 / 8,640 | 405.0023 ms |
| Idle prefix | 13,648 / 14,400 | 13,588 / 14,400 | 25.2618 ms |
| Loaded prefix | 13,767 / 14,400 | 13,765 / 14,400 | 22.0040 ms |

A native success only earns credit when it also meets the nominal source, schedule and ordering checks. Suppressing an obsolete calculation therefore improves safety without necessarily increasing this count. The gap uses physical completion marks per reader, including the session edges. The host workload was uncontrolled. The older full-hour time-coverage result and these sampled reader counts answer different questions.

Of 80 matched primary comparisons, the shared board won 14 and the five-slot board won 14 under the joint credit, maximum gap and p95 rule. Neither satisfied the requirement to win all pairs. Keep the simpler shared board as the research baseline. Do not infer a causal performance ranking.

## A5 • Which effects can be protected?

- Across 192 timed runs, 126,720 opportunities produced 126,666 attempts, 98,967 native successes and 91,250 service credits. There were 54 skipped slots. Guarded and control readers accounted for 45,686 and 53,281 successes, respectively. No success passed an enforced lease or a definitely completed clock invalidation.
- The authority check denied 14,398 calls. There were **zero guarded successes after a definite authority withdrawal** versus 5,434 old control successes after delivery. The guarded path still had 1,140 successes after the uncommunicated source change, including 598 in the loss case. Authority observation times are screened using the one-tick physical margin from [B14.20](ORDERING-B14.20A.md).
- All timed authority denials already disagreed at the first token read. The second-check-only race was observed in deterministic interleaving controls. A deliberately unsafe last-arrival policy reopened a sealed grant. The monotone policy rejected the replay and earlier-incarnation input.
- A private calculation can be discarded. Queued work that requires current permission must check again at consumption. A test-only sink demonstrated a withdrawal after both checks but before a simulated irreversible effect. Repeating a check cannot close this final interval. A live effect needs an independently enforceable guarantee through completion or a conditional commit ordered with revocation and expiry.

**Audit correction.** The initial Python checker could accept a fabricated replacement or expiry as a refusal on an otherwise validated ticket. A regression reproduced that misclassification. The [revised audit](../clock_observer/authority22.py) verifies cutoff and replacement precedence, keeps the single frozen recording identity separate from the replay source list and accepts it only with the original manifest and reservation. The native image, requests and all 192 transcripts stayed unchanged. Every outcome, count and comparison reproduced. No acquisition or policy change follows.
