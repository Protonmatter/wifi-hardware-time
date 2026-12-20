# B14.4B • Supplemental bound for a shared capture instant

18 December 2026 · [Original frozen plan](EXPERIMENT-B14.4B.md) · [Interpretation](PHASE-B14.4B.md)

The original common-interval test gave zero on a synthetic series with a wide bracket. The independent earliest and latest placements can erase the intersection. Retain that result and its empty count. A zero lower bound is inconclusive. Add a **separate** calculation before examining its results. Keep the same sample and event populations, primary decision and current clock policy.

Assume the two tags are captured simultaneously and QPC duration per raw SoC unit is between 1,000,037 and 1,000,039 ps, as a sensitivity test. These assumptions are unverified. Let H_i be the unknown physical capture QPC in ticks and d_i the minimum distance in ticks of query q to its recorded bracket. An exact placement would make the difference between v3 upper i and lower j, in ps,

```text
51,000,000 + 10^6(T_i − T_j) + 100,000(H_j − H_i)
           + 20(|q − H_i| + |q − H_j|).
```

The fixed term covers one TSF unit and two jump allowances. Lower-bound the third term by 1,000,038(S_j − S_i) minus |S_j − S_i| and one raw counter bin of 1,000,039 ps. Replace each distance by d_i. Use the triangle inequality around a common pivot S_p to bound the missing rate term. With f_i = 10^6 T_i − 1,000,038 S_i the resulting lower bound on full width is

```text
51,000,000 − 1,000,039
  + min_i( f_i + 20d_i − |S_i − S_p|)
  + min_i(−f_i + 20d_i − |S_i − S_p|).
```

Choose the last submission at or before q. Take both minima over the entire continuous segment. Use prefix and suffix minima for samples wholly to either side and handle the pivot separately. Clip below at zero. Halve and round down for the reported lower radius in ns. Check the 100 µs threshold before rounding. Compare with an independent direct scan and feasible exact trajectories. This bounds the output of the **unchanged v3 algorithm** given stronger physical information. It proves neither hardware accuracy nor a limit on other estimators. Never convert it into a service guarantee.
