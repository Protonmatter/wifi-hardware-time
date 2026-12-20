# B14.14A • Four timing reversals and a short-lived placement constraint

19 December 2026 · [Frozen plan](EXPERIMENT-B14.14A.md) · [Stability supplement](STABILITY-B14.14A.md) · [Proof and replay](FORENSICS-B14.14A.md) · [Producer and experiment](PRODUCER-B14.14A.md)

**The same four reports admit an earlier TSF read, a displaced TSF value, a displaced SoC value and genuine continuous motion.** Each reconstruction respects all the other observations in its epoch. There is one actionable exception to the generally poor fixed-delay results. For a prespecified subset covering 4,634 of 7,902 timely pairs, all 25,809 comparisons up to ten seconds apart support a **relative** span within 50 µs under simultaneous sampling and the assumed SoC rate. Absolute placement is still unknown. Keep both acquisition holds. Historical exit 3.

## A1 • What else happened?

Verified the original five sessions against [B14.13A](FINDINGS-B14.13A.md), including 7,906 assigned operations, four late results, 14 unassigned groups, 194 skipped slots and 18 expiry epochs. The table gives elapsed times since submission L. C is the command log, U the original TSF log, I observed terminal completion, Q complete controller and diagnostic receipt and P a processing mark. A timely ordinal and a request position differ because late operations were excluded from timely numbering.

| Run, timely ordinal | Request | C µs | U µs | I ms | Q ms | P ms | Host rank among scorable session centers |
|---|---:|---:|---:|---:|---:|---:|---:|
| Idle 2,217 | 2,218 | 43.7 | 543.6 | 4.8854 | 23.8467 | 30.2809 | 264 of 3,524 |
| Loaded 3,180 | 3,183 | 31.2 | 625.2 | 3.7906 | 20.8089 | 28.1670 | 182 of 3,454 |
| Loaded 3,257 | 3,260 | 34.4 | 608.3 | 4.9598 | 23.5429 | 30.7397 | 319 of 3,454 |
| Loaded 3,381 | 3,384 | 28.6 | 506.4 | 3.6071 | 23.0070 | 30.9551 | 603 of 3,454 |

All four had two recorded flush calls. No unassigned report, late assignment or scan-list refresh appeared within ±10 seconds of any center. The sole scan-completion callback in those windows was 9.6595747 s **after** loaded 3,381. It could not warn at Q. Three windows included a nearby operation with a skip, including one later operation. The recorded link remained stable, and the observer reported no loss. Cache reads do not identify the physical TSF capture. No synchronized firmware offset history or per-event power trace is available. Absence of a callback cannot exclude unobserved device activity.

All 7,830 eligible five-word positions entered the host comparison. 7,468 had the required 30 preceding observations. Among the four selected cases and 36 deterministic matched decoys, the frozen host-only anomaly score ranked the cases 4th, 5th, 6th and 8th. Only one was among the first four. All four had submission-to-log delays above 500 µs, as did two decoys. This latter comparison was noticed after scoring. No predictive accuracy or independent-trial probability follows.

A separate 60-second prefix rate was available at 7,204 positions. The 30 µs incoming test flagged eight, the four cases and their immediate successors. A subsequent opposite movement confirmed all four reversals, 0.9938614–0.9981590 s after the respective Q. This is retrospective confirmation. The flag alone cannot decide which endpoint was displaced. Counting warm-up, interruptions and refusals, known unflagged observations covered 96.4174% idle and 92.8428% loaded. Waiting for another unflagged receipt before crediting the preceding one gave 96.3245% and 92.6336%. These are opportunities to use a diagnostic, not evidence of clock accuracy.

## A2 • Can we tell which word moved?

The [two-knot construction](FORENSICS-B14.14A.md) uses the line through the immediate neighbors. The table shows hypothetical changes to a **latent** value that would place the center on that line. They are not edits or proposed corrections to the measurements.

| Timely center | Add to T, µs | Add to S, counts | Example S read after T, µs |
|---|---:|---:|---:|
| Idle 2,217 | +71.487861 | −71.488255 | 71.490900 |
| Loaded 3,180 | +98.004395 | −98.004985 | 98.008612 |
| Loaded 3,257 | +96.003891 | −96.004373 | 96.008117 |
| Loaded 3,381 | +69.450710 | −69.451020 | 69.453589 |

For each case, both latent readings fit **one common trajectory** with all remaining counter centers and brackets unchanged. Taking only the earlier or only the later point yields the two alternative one-word explanations. The original unmodified words also admit motion without a step. All constructions still worked with the command as a hypothetical lower fence or completion as a hypothetical upper fence at the center. Completion was later than the report and adds no restriction here. There is no evidence that one explanation is the physical implementation.

An observed minimum bracket of 198.3 µs is not a fixed amount to add to skew. A proven read order opposite to the fitted one, or a proven aperture below the required separation under these premises, would change the decision. Earlier numerical agreement or a copied low-word residue cannot supply that proof.

## A3 • Where conditional stability exists

State 2 requires a submission-to-window-close duration greater than 225 µs and at most 275 µs, with completion after the report log. It represented 2,303 of 4,096 timely positions in odd epochs and 2,331 of 3,806 in even epochs. Both groups cover nine epochs. The wider 275–400 µs class also met the size gate. For these two classes the maximum necessary midpoint differences over each group's full epochs were:

| Width class | Odd µs | Even µs | Fixed ±25 µs within each epoch at zero skew |
|---|---:|---:|---|
| (225,275] µs | 35.673090 | 36.237787 | Not contradicted by pair tests |
| (275,400] µs | 117.023008 | 140.093943 | Contradicted in both groups |

With separate midpoint offsets per state, all-state joint constraints still fail in 15 of 18 epochs at simultaneous sampling and 14 of 18 allowing ±10 µs variable skew. No full-population model passes every epoch at any of the five tested marks. In the selected class the opportunity fractions were 64.3503% idle and 50.1929% loaded. Longest refusals were 8.0096636 and 11.0006372 seconds.

### Exploratory stress test on state 2

A narrow width class can compress apparent residuals mechanically. The [supplement](STABILITY-B14.14A.md) keeps every observation in the constraints while scoring just the selected subset. Among simultaneous center histories, all 18 epochs permit at least one path with a selected midpoint-offset range ≤50 µs. **Ten also permit paths with range >50 µs.** In the two idle epochs, the minimum attainable ranges were 36.673 and 37.238 µs while maxima were 271.250 and 271.050 µs. The four loaded minima ranged from 20.751 to 25.571 µs and maxima from 256.111 to 271.400 µs. The remaining eight epochs with universally small center ranges are short epochs of the earliest session.

Even granting one exact, independently known first selected time per epoch, the sufficient single-transfer calculation supports strict ±25 µs at 212 of 4,634 selected positions. For 4,417, two compatible paths sharing a possible first time can disagree by at least 50 µs. Five remain undecided. The shared first value may differ across these worst-case examples. The uncalibrated whole-epoch translation alone rules out an absolute ±25 µs guarantee at every selected observation.

| Q separation | Compared pairs | Relative change bounded within 50 µs | Inconclusive | Largest upper bound, µs |
|---|---:|---:|---:|---:|
| ≤3 s | 6,920 | 6,920 | 0 | 42.230795 |
| ≤5 s | 12,377 | 12,377 | 0 | 42.230795 |
| ≤10 s | 25,809 | 25,809 | 0 | 49.666308 |
| ≤20 s | 52,456 | 52,427 | 29 | 64.285185 |
| ≤30 s | 78,522 | 77,654 | 868 | 74.922109 |

These are overlapping pair comparisons using inclusive SoC bins. No selected pair above is forced to exceed 50 µs. The ten-second result has only 0.333692 µs of margin at the worst pair. Variable read skew would need its own allowance. At five seconds the equal-width neighbors (275,325] and (325,375] had 8 of 2,347 and 22 of 85 comparisons forced outside. The narrower (175,225] group had only 13 comparisons. The local midpoint slope enclosures include zero in both hours for the selected class. The interleaved next-class differences have minimum spans of 98.049 and 92.024 µs. Even a hash split of the selected population shows minimum spans of 63.660 and 40.935 µs. These controls do not identify which mark the latch follows.

A hypothetical independent ±5 µs tie refreshed at the next selected Q after ten seconds would keep the transferred **sample placement** below ±25 µs at all 4,634 selected positions under the assumed SoC relation and simultaneity. That includes 325 ties idle and 310 loaded. At twenty seconds it supports 4,445. One such tie per epoch supports 175. These are design sensitivities, not performed calibrations. The observations outside the subset still count as refused.

## A4 • What information would discriminate?

The [route review](PRODUCER-B14.14A.md) separates a local RX descriptor, management-frame metadata, TX completion, the station diagnostic, host receipt and a driver cross timestamp. The smallest proposed addition for a skew test is an ordered, coherent S1,T,S2 record with verified source, generation and freshness. Three counts between the two S words have a conditional maximum duration of 4.000156 µs. The same count twice is possible within one bin. There is no evidence of a supported ordered triple or independently identified S-stamped frame in the retained input.

## A5 • Positive and negative controls

In 3,200 generated positions at a spacing of 180,000 SoC counts, 3,196 centers were screened, with four unsupported edges. The p99 through required validation was 383.1137 ms. Removing one observation reduced support to 3,191 centers. A 97 µs pulse produced three raw contradictions and a lasting change produced two. Neither passed. Delayed validation failed at 443.0137 ms p99. The equal-word 500,000-count design failed the individual distance gate. A three-count aperture at 200,000-count spacing passed the generated screen with 423.1152 ms p99. No actual firmware emission, scheduler performance or radio timing is implied.

**Decision.** Seek evidence of an identified, ordered hardware edge and an independent phase tie. Before any short-spacing trial, verify the counter generation, freshness and matched observation path. A generated engineering pass cannot authorize new observations. No changes to clock publication, adapter settings, controller ceiling, AP or UTC qualification.
