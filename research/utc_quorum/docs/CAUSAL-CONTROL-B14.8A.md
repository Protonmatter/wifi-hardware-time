# B14.8A • Supplementary one-sided test

19 December 2026 · [Original plan](EXPERIMENT-B14.8A.md) · [Results](FINDINGS-B14.8A.md)

This exploratory test was specified **after** inspecting the first planned analysis. The seven unusually high middle TSF values needed different millisecond-scale adjustments. Their adjacent SoC increments looked closer to the corresponding log intervals. Successive extras in the two hours also appeared in pairs about half a second apart. These observations motivated this supplement. Keep the original protocol and all its outcomes. No separate sample was reserved.

## Can one discard the SoC observation entirely?

For each extra X use the nearest earlier **scheduled** report A. Assume only for this calculation that the scheduled TSF sample is no earlier than its recorded submission L, that X reflects a TSF value attained no later than its own report log H, and that the two values belong to one forward-running generation with the B14.6A ±200 ppm rate and 25 µs total jump allowance on this difference. Allow a microsecond for difference quantization and one QPC tick at the upper endpoint. No request, command, reply deadline or freshness lower bound is assigned to X.

With observed difference d in µs and 10 MHz QPC, compute the signed excess in attoseconds

`E = (d − 26) × 10^12 − (H + 1 − L) × 100000 × 1000200`.

A positive E contradicts this conjunction even allowing any age for the **extra's** SoC and any earlier sampling of its TSF under the same ordered clock model. It is a TSF value discrepancy. It is neither measured skew nor evidence that the scheduled sample was fresh. If only the lower time boundary can change, the minimum relaxation in µs is `E / (10^6 × 1000200)`. A nonpositive E passes this one-sided screen alone. Neither a successful operation nor a close pair of diagnostic log times proves either causal premise. This check does not follow from monotonicity of the stored words alone.

Keep all 14 comparisons. Flag whether each preceding assignment passed the original station screen. Compare the same upper bound for every adjacent accepted scheduled pair within each continuous segment. Test exact contacts, one tick on either side, invalid ordering, invariance to SoC changes and agreement with an independent fractional calculation. Describe consecutive extra reports in chronological pairs within each file, without an exclusion threshold. Include intervening assignments. No causal label or frequency estimate follows from these post hoc pairs.
