# B14.25 • Authorization at consumption and bounded timestamp refinement

20 December 2026, New York · [Starting tree](https://github.com/Protonmatter/wifi-hardware-time/commit/1d7e051c9be71ed893fcdee3ca5199b8f858bb99) · [Prior authority](FINDINGS-B14.24A.md) · [Prior delivery](FINDINGS-B14.24B.md) · [Validation assumptions](READINESS-B14.24B.md)

## Starting evidence and scope

All seven parent reports reproduced byte for byte from the prior source and private inputs. The previous one-transaction model admits an ordering in which a reply is valid and its later use is stale. The two station policies tied on 2,400 longer-run positions each at ±500 µs. Under two 300 ms positive delays READY kept twelve additional labels, with wider intervals. At tighter radii its wider intervals sometimes cost labels. These observations motivate the new tests. They cannot qualify a physical timestamp.

Freeze this plan before the first implementation. Develop both tracks in the same isolated offline study. Separate the official timed workloads. No production action, hardware acquisition, network experiment, firmware command, change to W32Time, clock, adapter, priority, timer or power policy. Keep the existing 2 Hz source ceiling and both acquisition holds. Use unprivileged CPU work, original immutable evidence and fabricated test actions only. Changes are low risk to the host but material to timing interpretation. Keep earlier programs byte-identical.

## A1 • Test the owner that acts

Implement a native two-stage application fixture with a bounded FIFO and a distinct consumer thread. The producer validates an immutable ticket before returning an acknowledgment. The second stage owns a separate reversible accumulator, count and consumed-request set. Receipt of a ticket never constitutes the downstream effect. The control accepts upstream validation alone. The guarded receiver must separately authorize the same ticket while it owns the private state. Enforce exactly one terminal disposition per submitted ID including duplicate attempts, queue refusals, missing receiver and unserved work.

## A2 • Bind the request

Include source incarnation, source frame and authority generation, receiver incarnation, request ID, original Q, original frame deadline, request deadline and integer interval endpoints. Preserve a strict uncertainty test and the earliest of all original limits including Q plus 500 ms. A newer frame with identical numbers cannot authorize an old request. Verify the handoff against an immutable producer record, rejecting a changed bound or time, expired work, stale generation, loss or unavailable receiver. Keep request deduplication independent of the live queue and preserve replay protection across modeled receiver restart. Never renew at consumption.

## A3 • Test withdrawal and expiry at every stage

Order notification intent independently of the consumer lock. Take a first observation at consumption, stage reversibly and take a final ordered observation before closing the clock bracket. A canceled or expired transaction must restore all private state before it becomes observable. One 100 ns tick of guard remains. The local decision is conditional on the closed bracket. Later external use still requires its own authority.

Force withdrawal after the producer reply but before consumption, during the private write and after the final observation. Include known loss, receiver restart, source restart, stale and duplicate delivery, queue exhaustion, slow receiver, binding changes, one-tick deadline boundaries and a silent change. Retain deliberately unsafe controls. A withdrawal requested before publication is distinct from an observed intent. No crash durability or irreversible actuation is claimed.

## A4–A5 • Evidence and decision

Record bounded native workloads with matched guard-off and guard-on variants, reverse order on repeat. Freeze the detailed generated schedule and input digest before timing. Use explicit synchronization to reproduce races and keep real counter marks. Independently reconstruct dispositions and state transitions in Python, including order, membership, earliest deadline, post-write rollback, non-reuse and final value. Enumerate a reduced two-owner model separately. A committed guarded mutation from stale permission, an incorrectly retained duplicate, a retained deadline crossing or an unreconciled disposition fails verification. Report observed service, contention or queue delay and effect timing alongside refusal reasons. Keep controlled races separate from any claim about their natural frequency.

## B1 • Freeze the event contract

The original 20 Hz application grid, station word quantization, host brackets, signed integer rate intersection, ±200 ppm base rate and 25 µs pairwise phase allowance remain fixed. For each original event x, freeze represented source facts at C = x + 480 ms. Delivery is due at D = x + 500 ms. Preserve original epochs, withdrawals through C including equality and 3 s retention. Never credit an event with D at or past session close. No station capture is added. Validation completion remains modeled, using the observed local replay receipt R plus 25 ms and the prescribed extra cost. Use the tick strictly after this sum. A numeric guard at radius r requires interval width strictly below (2r − 1) µs.

## B2 • Three consumers

1. WAIT considers every active positive with nominal Q + 25 ms < C and waits for all of them to become usable.
2. READY uses the subset ready by C. Its membership remains frozen if the feeder wakes late.
3. HYBRID uses the same nominal set. Start with the READY subset and test observations already validated at dispatch, with a hard evidence refinement horizon H = C + 10 ms. If a coherent interval already meets the requested guard, do not sleep to tighten it. Where it is unavailable or too wide and a nominal positive remains pending, allow the next validation or horizon timeout. Stop at the first sufficient interval, contradiction, or exhaustion of that budget. Never consume a positive validated after H. A late timer can still miss D. Log the cost of waking and refuse late credit. There is no authority to read station words at a later represented Q or use unseen values to choose which work to wait for.

All variants use the same bounded sink, sixteen pending places, four waiting places and one item in service. Warm earlier station history from recorded Q. Charge actual dispatch, computation and sink completion. Maintain the original ID through end-of-session, refusal and overflow. Audit the complete nominal set separately to detect a conflict hidden by missing evidence. A hidden contradiction earns zero retrospective credit even if the private copy arrived early. Report such a candidate explicitly. No correction from that audit enters the online policy.

## B3 • Deterministic controls and cost sweep

Check equality and ±1 tick at C, H and D, the original tail, readiness holes, a changed future positive, withdrawn evidence at C, hidden contradictory positives, recovery, a full output queue and adverse scheduling. Require three-way mask and endpoint checks. On the same history a consistent HYBRID answer is contained in READY and contains WAIT whenever the corresponding intervals exist.

Run deterministic sweeps with synthetic schedules and original development recordings. Compare radii ±250, ±400 and ±500 µs directly. Additional validation costs include 0, 5, 10, 15, 25, 50, 100 and 300 ms. Inject on every positive, every second and every fifth, including sustained impairment. Keep cost, injection placement, uncertainty threshold, readiness rule and release time distinct. Simulated zero processing time cannot establish live service.

## B4 • Paired wall-clock trials

Use both original hour recordings at 1× elapsed time. Each workload runs in all three policies with a cyclic order, using identical event IDs, preserving all failures and starting each process with a fresh queue. Freeze trial lengths and starts independently of observed results.

| Workload per source | First original ID | Positions | Radius | Impairment |
|---|---|---:|---:|---|
| Long | 1 + floor(3N/4) | 1,200 | 500 µs | None |
| Narrow | 1 + floor(3N/4) | 120 | 250 µs | None |
| Sustained | 1 + floor(N/2) | 120 | 500 µs | Every non-warm positive +100 ms |
| Intermittent | 1 + floor(N/2) | 120 | 400 µs | First then every second non-warm positive +300 ms |
| Output stall | 1 + floor(N/2) | 120 | 500 µs | 600 ms at local position 41 |

N includes all original positions. This gives ten matched triples, 30 timed trials and 10,080 scheduled occurrences. Include the prior idle ID 54,053 without selecting it again for a favorable outcome. Preserve the empty startup and reset cases in separate virtual checks. Give a full per-position accounting. Use timeout-protected processing and record every attempt. The original idle or loaded name describes the acquisition. The replay host is uncontrolled.

## B5 • Evaluate without tuning to the result

Compare each matched population separately. Retain scheduled counts, eligibility, credited IDs, drops, contradictory results, completion minus D, widths, time waiting, bounded fallback decisions and recovery. Report each one-minute trial against the 99.5% criterion independently. Count non-identical histories as separate timing observations. Reject any inference that an advantage under injected pressure proves a universal benefit. No physical or UTC claim follows.

## Files, verification and rollback

Use new research-only C++17 fixtures, typed Python reference and verification modules with a 25 suffix, tests and B14.25 notes. Use fresh write-once ledgers, source and binary identity checks, request order, exact transcript hashes and replay by independently retained manifest digest. Generated agreement exits 0. Arithmetic or audit disagreement exits 1. Invalid requests or execution failures exit 2. Measurement and archival studies exit 3 even on successful completion. Do not expose proprietary inputs, raw recordings or absolute host-counter values.

Use Python 3.11+, MSVC ARM64 /O2 /W4 /WX /Brepro, python -B -W error -m unittest discover -s tests -t . -q, focused mutation and failure-path tests, four frozen external suites, rehearsal, syntax, Ruff and mypy. Verify replays from an independent source extraction. Keep raw ledgers private. Provide the implementation, evidence and rollback procedures locally. Shared publication requires the corresponding user authorization. Local rollback consists of discarding the isolated candidate while preserving all original evidence.
