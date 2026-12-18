# B14.6A • Capture identity audit and evidence contract

[Technical plan](EXPERIMENT-B14.6A.md) · [Supplemental controls](IDENTITY-CONTROLS-B14.6A.md) · [Results](FINDINGS-B14.6A.md)

## What the source establishes

The question is whether an observed number came from a particular physical read. A sequence of successful software operations is only one part of that evidence.

| Evidence stage | Established for the studied path | Still required |
|---|---|---|
| Host action and completion | The [sampler](../../tsf/tsf_sampler.py) records pre-submission QPC, request sequence, terminal result, returned bytes and a QPC reading after completion is known. The [receipt validator](../../tsf/sampler_receipts.py) checks their internal consistency. | An independently grounded connection from this operation to a hardware trigger. A sequence allocated by a host process is meaningful only in its own namespace. |
| Device transport | The [inspected action-4 send path](../../../docs/tsf/action4-completion-and-report-contract.md) can accept work into a queue. The inspected completion handles outgoing storage. | Evidence that the identified command caused a new read, with exclusion of earlier, queued and unsolicited results. Do not use transport completion as a guaranteed hardware upper edge. |
| Firmware event extent | The [event ingress analysis](../../../docs/tsf/tsf-event-ingress-and-owned-copy.md) distinguishes original bytes from the normalized object. A short input can be padded. | Original length and schema for the exact firmware, trusted provenance, complete owned bytes and an unambiguous event class. Do not infer presence from the decoded size. |
| Handler and diagnostics | The [field-coverage study](../../../docs/tsf/tsf-association-and-quarantine-disposition.md) identifies unexposed fields. The [offline decoder](../../tsf/decode_tsf_report.py) illustrates reference layouts. The compared layouts give position 0x24 different meanings. | Exact-build semantics and validity for timer ID, MAC, link, event class, selection and generation. A zero identifier can be valid with independent validity evidence. A zero field by itself supplies no such proof. |
| Diagnostic arithmetic | Two 32-bit TSF words reconstruct the visible integer. The delay diagnostic agrees with the low 32 bits of TSF minus SoC. [The reduced consumer](../../../docs/tsf/private-tsf-fast-paths.md) uses a reduced difference. | Units, meaningful widths, wrap/reset handling and the actual sampling relationship. This arithmetic check is invariant to adding 2³² to a counter and supplies no transaction identity. |
| Refresh | In the separate [earlier comparison](../../../docs/acquisition/acquisition-campaign-2026-10-02-results.md), 18 action-4 operations changed the reported SoC value and 108 eligible action-3 comparisons reused it. | Distinguish a changed field, a newly sampled value after this trigger and a simultaneous pair. Those earlier counts do not label the 7,920 groups in this study. |
| Link, station and frame | The [packet-to-clock map](../../../docs/clock-models/packet-to-clock-map.md) separates an AP advertisement, a local RX timestamp and the station's generic timing report. | Establish the timing origin, event time and link epoch independently. A stable association or vdev does not make a report a beacon arrival, FTM frame or AP time observation. |

These are repository-local evidence statements. No new inspection of a running firmware image, proprietary binary or device was performed.

## Evidence acceptance checklist

Keep the following records in a private evidence package for any later, separately authorized demonstration. Do not issue a private request, restart a collector or modify a driver based on this checklist.

1. **Ownership and origin.** Identify the producer and its build, wire schema, original payload extent, preserved value bytes, validity and cutoff for buffer ownership. Account for discarded, partial and unknown records. Require original event identity before using normalized timing fields.
2. **Clock identity.** Identify counter selection, clock ID and validity, hardware MAC and link mapping, vdev, session, units, tick placement, width, rollover and generation. State whether the clock follows the BSS or an independent timebase. Revoke continuity at reset, loss, missing generation or unverified change.
3. **Event identity.** For a solicited read require a trustworthy echo on the result or an independently justified ordering and exclusion contract covering every producer, retry, in-flight operation and late delivery. A contradictory echo is disqualifying. For an autonomous event require intrinsic event provenance, a defined capture edge and a separate QPC association. Do not attach an unrelated request or use its timestamp as a bound.
4. **Freshness.** Identify what makes the value new, who updates it and how long it can be retained. For the solicited profile require a new hardware reading after the matched trigger. For an autonomous event require the actual event instant or a bounded age. Distinguish reception, payload processing and the time of the sample. A change from the preceding value is insufficient.
5. **Joint capture.** State the physical action producing each tag. Require evidence of a single shared latch or distinct calibrated readings with a signed skew interval valid under the relevant operating conditions. Verify the alignment of timestamp labels, source validity, event ordering, update policies, loss and continuity. A clock identifier cannot identify an individual capture.
6. **Host placement.** Establish a QPC interval for the same physical event, including the full aperture and residual bias. For a SoC-based route, propagate the calibrated SoC interval plus the complete signed TSF-minus-SoC skew interval and any additional conversion uncertainty. Keep placement, later delivery age and clock growth separate. The hypothetical ±25 µs target from [B14.5](FINDINGS-B14.5.md) is a design condition. Retain the existing controller and both quarantine markers.

The synthetic `Claim` checker in [capture_records.py](../clock_observer/capture_records.py) tests the consistency of declarations for the two profiles. It does not authenticate flags or ingest physical evidence. For calibrated TSF and SoC time intervals [a,b] and [c,d], a conservative signed skew range is [a−d,b−c]. A shared event can have different sample times. A zero in the range allows a common instant but does not prove one.

## Reproduce the study

From `research/utc_quorum` in the trusted revision use a standard account, Python 3.11+ and new private destinations under existing parents. The unit tests and generated controls require no private inputs.

```powershell
python -B -W error -m unittest tests.test_capture_identity tests.test_capture_records tests.test_capture_identity_study -q
python -B -W error -m verification.capture_identity_study --simulate --output ./identity-controls.json
```

For historical replay, use the original five distinct persistent sessions, each with its untouched schedule, diagnostic copies, receipts, session metadata, cache and applicable workload evidence. Set the five variables to their folders. The full local checkout at `--wht` supplies the pinned upstream Git objects. No executable in the recordings is loaded.

```powershell
python -B -W error -m verification.capture_identity_study --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./identity-history.json
$code = $LASTEXITCODE
if ($code -eq 3) {
    $report = Get-Content -LiteralPath ./identity-history.json -Raw | ConvertFrom-Json
    $report.historical.counts
    $report.historical.unresolved
} else {
    throw "Unexpected identity replay exit $code. Check the inputs and retain the diagnostic."
}
```

- **0** means the generated controls executed successfully.
- **1** indicates arithmetic or witness disagreement.
- **2** indicates a refused input, source or chronology problem, missing pinned dependency or output error. Keep partial output separate and choose a new name.
- **3** is the expected historical hold. The report contains diagnostics and no physical authorization. This version has no acceptance mode for new hardware data.

The [orchestrator](../verification/capture_identity_study.py) uses the B14.5 roster and service bindings, B14.3 counter extraction and the pinned original screening code. It rehashes the files, binds the records, then calls the [interval solver](../clock_observer/capture_identity.py). The historical reader does not select devices or generate traffic. Output is tagged `wht/capture-identity-v1`. The program reads local files, temporarily exports pinned Python sources and writes a single aggregate report. Source hashes aid reproduction. They do not authenticate the original capture.

## Interpreting intervals and solver output

**Original allowance model.** A tag time lies conditionally in the interval from pre-submission QPC through the report-log tick. On two tags intersect each counter's elapsed interval with the host duration interval. Use a 1 µs TSF difference bin and 25 µs of pairwise jump. The SoC duration allows one raw unit either way and 1,000,037 to 1,000,039 ps per increment. The [protocol](EXPERIMENT-B14.6A.md) gives the exact formulas. The `change_ps` and `excess_tsf_ps` pairs are numerators and denominators in ps. A 14.2614195696 µs TSF shortfall divided by 0.9999 is a 14.262845854… µs duration gap. Rounding either value too early changes the minimum whole-ns budget.

**Stronger center-bin model.** Associate two latent integer-ps coordinates T and S with every report. Their coordinate ranges and T−S form a rectangle clipped by two diagonal half-planes. Move it forward by the rectangle of independent permitted TSF and SoC increments. In two dimensions the sum retains the same edge directions. Intersect the result with the next host box and the chosen skew range. Closing the coordinate and difference bounds preserves all feasible points. To recover an integer history, intersect each preceding region with the increment rectangle translated back from the selected successor. All boundaries are integer coordinate or signed-difference inequalities, so each nonempty predecessor contains a lattice point. The code verifies every reconstructed edge and host placement. Search the monotone feasibility predicate for the first symmetric integer-ps cap and verify its predecessor fails when the minimum is positive. A null minimum denotes infeasibility under that model.

**Phase and freshness controls.** At 200 ppm separately derive the earliest common path by propagating future lower bounds backwards and then earlier minimum increments forwards. Its minimum upper slack W is the largest common translation within the chosen margins. A later feasible path cannot increase this minimum. Test both read orders and recheck the two histories with one identical physical SoC path. `fixed_soc_twice_radius_ps` is the full separation W. Divide by two for the minimax lower radius. Translate both readings together to construct the earlier-pair control. See the [additional controls](IDENTITY-CONTROLS-B14.6A.md) for the assumptions and why these constructions cannot establish the chip's real behavior.

Keep conflicts from the two models separate. Pairwise feasibility is necessary for the original assumptions. A constructive path satisfies the explicitly stronger assumptions of that example. Neither confers an absolute timing guarantee. Roll back the software by reverting only this revision and regenerating shared indexes, preserving later work. Restore only touched handbook files after checking for intervening changes. No device-state rollback is needed.
