# B14.26 • Evidence lifetime and a single dispatch scan

20 December 2026 · Frozen before implementation · Parent [829c1423a8dc](https://github.com/Protonmatter/wifi-hardware-time/commit/829c1423a8dcae07ab6d6f5312aadf5164ba2601)

## Decisions to make

1. When does a historical station interval lose the evidence on which it depended? Can an owner safely reject stale requests with bounded storage?
2. Does the first dispatch scan capture the benefit of later validation without a second wait? What determined the two losses at position 53 in [the earlier comparison](FINDINGS-B14.25B.md)?

Both studies are offline. [B14.25A](FINDINGS-B14.25A.md) protects a private write up to an observation. B14.26A addresses evidence available at that decision. B14.26B replays two archived hour schedules at elapsed speed. Keep all previous acquisition, adjustment, publication, UTC and quorum policies unchanged. No new radio observations, network experiments, device calls, priority or timer changes. Preserve the original ledgers and private inputs. Reproduce all six B14.25 reports, including the sweep, from their pinned inputs.

## A1 • Versioned historical evidence

Build a typed, immutable application record in clock_observer/dependency26.py. Bind the session and clock incarnation, support epoch, target x, cutoff C, issue cursor, original expiration, exact interval in integer picoseconds, radius, every selected observation identity and its full QPC bracket. Preserve even redundant anchors. Identify the evidence of continuous support separately from the sources of the numerical endpoints. Bind the entire record to the decision. A digest identifies bytes within this fixture. Origin and trust remain inputs to the model.

Use the closed span from the earliest of x and all bracket starts to the latest of x and all bracket ends. Q is the represented receipt. It must never stand in for a sampling instant. An observation after x may narrow the result. A break before that observation can invalidate the argument for the result.

## A2 • Effective time and receipt order

Represent direct anchor and continuity-witness retractions, effective closed ranges of breaks, unknown applicability and known loss. Distinguish session, epoch and identity from time. Consume only the notice prefix known at the decision, in receipt ordinal order. Receipt times cannot run backward. A later receipt may concern an earlier instant. Refuse on overlap, including a single shared endpoint. Direct dependency retractions apply even when their notice arrives outside the span. Prove disjoint scope before ignoring a notice. Missing facts, uncertain scope or loss must fail closed. Track historical support separately from current authority to act.

## A3 • Finite retention and reauthorization

Use bounded retention with an explicit floor and head. Require a complete relevant prefix at issue, a complete suffix at use, and a separate trusted assertion of coverage. A contiguous local sequence cannot establish the absence of an unsent message. An old cursor below the retained floor must refuse. Never revive a revoked record by eviction or grant renewal. Test the last retained position, first missing position, a suffix gap, replacement and stale authorization after a new notice. Bind a fresh grant to the owner, operation, record and current receipt state. Check strict time remaining at the original expiry and a final observation at use. A positive result is conditional at that observation. Later withdrawal, hidden changes and the gap to an external effect remain possible. No real source supplies finality.

## A4 • Controls and archived geometry

Use generated controls including a future anchor at x + 90 ms, break effective at x + 50 ms received after C, a retracted non-winning observation, an isolated continuity witness, unrelated named evidence, a missing identity, both span boundaries and one tick on each side, receipt ties, out-of-order effective times, eviction, owner change and exact expiry. Compare bounded decisions with a separate unlimited-history reference where history is complete. Count safe refusals due solely to missing history separately. Demand zero unsafe approvals and genuine positive controls.

Use the original B14.25 nominal READY predicate on both complete 20 Hz hour grids. Reconstruct support from represented history at C, including reset at C, lifetime, epoch start, strict width and hard tail D. Cross-check eligibility and endpoints using the prior reference. Report every denominator, forward dependence and horizon, and count conditional overlaps with a hypothetical break at x + 50 ms. Mutate later history to test prefix causality. Archived geometry cannot establish actual breaks, continuity certification or current grants. Keep generated notice outcomes separate.

## A5 • Outputs and advancement

Use verification/dependency26.py, tests/test_dependency26.py and related focused tests. Provide generated controls and deterministic private-input replay. Record source, plan and input identities with write-once output. Preserve the original historical estimate on invalidation. A single false approval, dependency mismatch or failure of causal reconstruction blocks the model. No generated positive authorizes external publication.

## B1 • Frozen worker contract

Use a new C++17 P26 worker, the existing B14.23 counter, four-slot waiting queue and private sink, with an independent Python verifier. Echo the timing mode, policy, schedule and injected costs. Keep integer 100 ns schedule ticks. Let C = x + 480 ms, H = x + 490 ms, D = x + 500 ms. Preserve the earlier 20 Hz grid, original nominal membership Q + 25 ms < C, Q-before-C tie precedence, expiry at three seconds, reset/epoch handling and strict width below (2r − 1) µs. Positive completion is effective receipt plus 25 ms, any injected delay and one tick. Withdrawals remain frozen at C. The original rate, jump and quantization assumptions remain conditional.

- READY selects nominal observations complete by C.
- DISPATCH performs exactly one scan using nominal positives complete by min(first scan, H). No policy waits for a missing positive or requests a second scan. Later scheduling cannot extend eligibility. Simulated scan lag is permitted only in generated tests.

Read back the selected mask and exact endpoints. Verify queue order, occupancy, operation identity, marks and deadlines. Reject an inconsistent nominal intersection in retrospective scoring. Do not claim the worker could see an unavailable word. Keep every scheduled position in its denominator, including refused, late, tied and dropped events.

## B2 • Controlled arithmetic

On each measured history recompute both selections with identical represented Q, receipt and validation marks, scan, push, pop and completion history. Separate newly usable intervals, narrowing, unchanged endpoints, unusable observations and conditional credit changes from the separately paced results. A fixed-history comparison ignores any change in computation cost. Check subset inclusion and nested compatible intervals. Test exact C and H, one tick on either side, oversleep beyond H, validation exactly at the scan, pending payload substitution, a delayed conflict, reset at C, invalid request identity, extra scan and corrupt sink ordering. Include a generated case where DISPATCH gains a timely result and one where neither can.

## B3 • Elapsed comparison

Preselect B14.25 section origins and positive-delay phase. Let n be the number of grid positions in one source. Use one-based first position 1 + floor(3n/4) for long and narrow trials, 1 + floor(n/2) otherwise. Begin counting impaired positives at the first new timely positive after warmup. For each scenario use the idle then loaded source. Alternate the first policy by source and scenario index, starting READY. Short scenarios have a second matched pair in reverse order on each source. One program per policy and selection.

| Scenario | Events per program | Radius | Impairment | Pairs per source |
|---|---:|---:|---|---:|
| long | 1,200 | ±500 µs | none | 1 |
| narrow | 120 | ±250 µs | none | 2 |
| sustained | 120 | ±500 µs | +100 ms every new positive | 2 |
| intermittent | 120 | ±400 µs | +300 ms alternate new positives | 2 |
| stall | 120 | ±500 µs | 600 ms at sink position 41 | 2 |

Total 36 programs, 18 pairs, 4,320 positions per policy. Reserve the exact roster and input hashes before timing. Run sequentially at 1× in one local session. Avoid competing builds and large tests during timing. Background host activity is uncontrolled. No replacement of poor trials. Preserve failed attempts and report any invalid blocks. Compare IDs within each pair. Each long program independently requires at least 1,194 timely compatible positions of 1,200 for the earlier 99.5% criterion. No extrapolation to an hour. Keep READY unless a repeatable service benefit appears without an unaccounted regression.

## B4 • First free slot

Read back the six old stall programs and all eight new ones. Check that 41 was served, 42–45 filled the queue, 46–52 were rejected and no earlier dequeue invalidates the proposed crossing. Classify a different queue history explicitly. For the intended history compare push53 against pop42, using sequence for equal marks. With C53 − C41 = 600 ms, the signed margin is

    push53 − pop42
      = (push53 − C53) − (pop41 − C41)
        − (done41 − pop41 − 600 ms) − (pop42 − done41).

Separate dispatch lateness, scan, computation and enqueue from consumer delay. Report first post-stall acceptance separately from first timely valid delivery. Test a fixed-push ideal-drain queue with both tie orders, release at push53 ± one tick and exact equality, and 550, 600 and 650 ms service. These virtual changes isolate the queue under stated assumptions. They are not alternative measurements of Windows.

## B5 • Verification and advancement

Use clock_observer/scan26.py and recovery26.py, verification/scan26.cpp, native26.py, scan26.py, verification/recovery26.py and focused tests. Reuse the immutable ledger procedure. Pin native image, controls, input histories, schedule, verifier and plan. Audit the original ledger before comparing any private marks. Reject drift or extra files. No identifiers, raw timestamps, private traces or native binaries enter Git. Only conditional arithmetic and aggregate results may be shared. Report disagreements even if the aggregate count is unchanged.

## Release checks and rollback

Run generated and negative tests first. Build under MSVC ARM64 C++17 release settings with warnings as errors. Verify source extraction, exact second replay, external timing suites, offline rehearsal, static typing, Ruff, repository parent tests, knowledge indexes and Git diff. Register portable tests for hosted Linux and Windows. Review both tracks independently before updating PR #19 with an expected-head check. Add companion Obsidian notes, evidence, map and replay instructions. Preserve prior links and private ledgers.

Use Python 3.11+ and the existing research tooling. Exit 0 covers generated agreement, 1 a detected arithmetic inconsistency, 2 invalid inputs or execution failure and 3 a completed unqualified archival or elapsed study. Revert the study commit and regenerate the indexes for rollback. Keep ledgers for audit. No adapter, system or service changes require reversal.
