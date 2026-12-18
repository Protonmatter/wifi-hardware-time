# B14.6A • Additional identity controls

These checks were added after the primary replay. They use the same sources and do not change the main test or decision. [Plan](EXPERIMENT-B14.6A.md) · [Results](FINDINGS-B14.6A.md)

## One exactly anchored SoC path

The original alternative histories could change both capture times. Hold the entire SoC path fixed. Let X be the earliest common feasible path in a segment of the zero-jump, centered-bin model under ±200 ppm. Let W be the smallest upper slack of X inside the chosen margins. Use one SoC path X + floor(W/2) in both worlds. Place TSF at X in one and X + W in the other. Check the path constraints again. The inferences are identical SoC capture coordinates, identical visible TSF and SoC values and a separation W in the unknown TSF capture coordinate. A single answer must be wrong by at least W/2 in one world. Report twice that lower radius in integer picoseconds. This is a witness within the declared model. It does not require that a physical source actually changes phase. It exploits an unobserved origin of a separate clock. A verified co-latch, a calibrated signed skew or another physical binding could remove this freedom.

## Additional checks on the translated history

For every translated stale reading verify that even the submitted lower edge minus its translation exceeds the preceding full operation's completion and last diagnostic receipt. For the first scheduled operation use the original sampler start. This additional sufficient check counts support across segment boundaries without asserting counter continuity through gaps. The hidden origin can differ between segments.

## Inspect unscheduled reports in both directions

The primary replay found counter discrepancies on some edges involving an unscheduled report. For each such report, locate the preceding and following scheduled reports in raw order. Use the two increments to the scheduled neighbors separately, even when two unscheduled reports are adjacent. Use only the ±200 ppm TSF rate, 25 µs jump, one difference bin for each clock and +37 to +39 ppm SoC conversion. Never borrow the nearest request's QPC lower bound. Count the pattern of excess TSF going in and deficient TSF going out, the reverse, both compatible, other and missing context. Also check the two scheduled neighbors against each other. A failure excludes the joint assumptions on those increments. It cannot identify the actual producer, a firmware defect, a particular cached field or an RF event. Treat the counts as exploratory and dependent.
