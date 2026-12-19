# B14.16A • Between-grid coverage check

[Joint protocol](EXPERIMENT-B14.16.md) · 19 December 2026

An exploratory addition specified before new model scores. Can any untested real nonnegative rate and discrepancy between grid points rescue the three time budgets? Do not interpolate coverage percentages. For each rate interval [r₀,r₁] from the original grid take the exact necessary pairwise discrepancy at r₁ (before rounding to a whole microsecond) and charge rate r₀. Both terms are lower bounds on the cost of every compatible law in this block. Above 200 ppm take r=200 and J=0. Use the original tick boundaries, ideal latest placement and four-second calibration scenarios separately. This optimistic combination need not be jointly feasible. Report an exclusion at 99.5% only if every upper bound is insufficient. A surviving block remains undecided. No physical limit or other estimator is implied.

For clarity, split comparisons whose host windows intersect 2 or 60 seconds without falling wholly into one bucket. Classify ≤2 s first, ≥60 s second, strict interior third and the rest as straddlers. Require contiguous strictly ordered brackets inside each epoch. Use the full model fit for compatible whole-grid scenarios. Reserve any numerical held-out inference for the later part of each hour. Do not use the held-out sample for training or to change policy.
