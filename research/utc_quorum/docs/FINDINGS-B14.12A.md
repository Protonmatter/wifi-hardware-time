# B14.12A • Joint TSF, SoC and host time

19 December 2026 · [Frozen plan](EXPERIMENT-B14.12A.md) · [Independent challenge](CHALLENGE-B14.12A.md) · [Math and reproduction](JOINT-B14.12A.md) · [Research decision](DIRECTION-B14.12A.md) · [B14.11A](FINDINGS-B14.11A.md)

**The SoC word can materially improve a conditional ±500 µs station clock.** With simultaneous sampling and the narrow variable SoC conversion, the midpoint radius stayed below 500 µs for 99.8367% idle and 99.7270% loaded. The host-only results were 98.7458% and 98.1863%. **Even perfect simultaneity does not get us to ±100 µs.** Both independent placement information and a way to bound movement between updates are needed. No tested scenario establishes a physical latch, AP time or UTC. Keep the policies and both acquisition holds. Historical exit 3.

## A1 • What the extra word contributes

The previous three B14.11A reports reproduced byte for byte. The five station files supplied 7,906 operations, 7,902 accepted pairs, four late results and 14 excluded groups. Real-time simulation used 18 epochs with a three-second expiry. All 81,103,990,302 QPC ticks count, including 181,629,778 without an estimate. This replay admits a measurement at complete receipt, before application validation. It never uses a later observation for an earlier estimate.

The SoC prior is 1,000,037 to 1,000,039 host ps per counter unit, allowed to vary. The TSF model assumes ±200 ppm progression, a 25 µs discrepancy allowance over each entire interval and one-unit bins. Both words are assumed fresh within the submission-to-report window. Under exact simultaneity every one of 7,884 within-epoch increments already permits the whole SoC duration interval under the TSF center constraints. An independent SoC transfer calculation reproduced all 31,608 starting and ending envelope checks across the outer and center models.

| Strict radius | Host idle | Joint idle | Host loaded | Joint loaded |
|---|---:|---:|---:|---:|
| ±100 µs | 0% | 0% | 0% | 0% |
| ±250 µs | 39.6658% | 50.4680% | 36.5794% | 47.8219% |
| ±500 µs | 98.7458% | 99.8367% | 98.1863% | 99.7270% |
| ±1 ms | 99.9147% | 99.9147% | 99.8069% | 99.8069% |

At 250 µs this gains 389.10 and 405.19 seconds in the two recorded sessions. Nearest whole-microsecond publication would yield 50.3435% and 47.6977%. At 500 µs the rounded figures are 99.8363% and 99.7264%. The longest continuous midpoint miss at 500 µs was 2.0801589 and 4.0291235 seconds. A high fraction alone cannot guarantee continuous service.

Across every one of 80,922,360,524 exposed ticks, two compatible continuous histories at bin centers exclude a strict 100 µs guarantee. The lowest half-separations during the two hours were 107.21867 and 103.92851 µs. These are lower bounds on worst-case error conditional on the information set. The smallest sufficient midpoint radii were 132.71867 and 129.42851 µs. The histories may differ across prefixes. A model that assumes additional knowledge can change those bounds.

## A2 • Skew and transfer

Here positive skew means the SoC reading occurs later. All of these are hypotheses. A known fixed skew shortens the physically possible window when both readings must fit inside it. A variable cap allows the positions to move relative to one another.

| SoC−TSF time assumption at 200 ppm | Idle below 250 µs | Loaded below 250 µs |
|---|---:|---:|
| Fixed −10 µs | 52.9573% | 50.3057% |
| Fixed +10 µs | 52.9563% | 50.3047% |
| Zero | 50.4680% | 47.8219% |
| Within ±1 µs | 50.0913% | 47.4464% |
| Within ±5 µs | 48.7516% | 46.0895% |
| Within ±10 µs | 47.4379% | 44.6842% |
| Within ±25 µs | 44.9537% | 42.0267% |
| Within ±50 µs | 42.8336% | 40.0009% |
| Within ±100 µs | 40.4120% | 37.4845% |
| No coupling | 39.6658% | 36.5794% |
| Zero, but ±200 ppm SoC duration | 39.6658% | 36.5794% |

The two one-sided ten-microsecond cases range from 48.9107% to 48.9952% idle and 46.1682% to 46.3379% loaded. Under fixed +10 µs or −10 µs the loaded center witness alone leaves some ticks undecided. The zero coverage of the outer test is insufficient to exclude better estimators there.

### Can long histories resolve the placement?

The independent reviewer proposed propagating earlier host brackets to the newest SoC word and looking for complementary early and late capture edges. Median feasible **full widths** in µs follow. These count arrivals, without weighting by time.

| Trailing Q horizon | Idle | Loaded |
|---|---:|---:|
| 3 s | 241.628 | 250.892 |
| 10 s | 237.284 | 247.555 |
| 30 s | 236.838 | 247.104 |
| 60 s | 236.838 | 247.104 |
| 300 s | 236.838 | 247.104 |

None of the five recordings yielded a width below 150 µs on any tested horizon. The smallest was 198.300 µs. At 300 s the separate TSF-only control yielded median widths of 258.000 and 274.100 µs. Inserting TSF into the *narrow SoC law* instead gave 7,190 empty newest windows across all recordings at 300 s. The two reported counters are not interchangeable under those assumptions.

## A3 • What a learned rate would miss

Minimum whole ppm about nominal consistent with every within-epoch constraint in each session, using the outer bins and discrepancy allowance.

| Attempts | Free skew | Zero skew | Variable ±10 µs | First-half zero-skew fit | First failing timely ordinal with fit frozen |
|---|---:|---:|---:|---:|---:|
| 146 | 39 | 42 | 42 | 42 | None |
| 289 | 42 | 42 | 42 | 42 | None |
| 297 | 42 | 42 | 42 | 42 | None |
| 3,589 idle | 44 | 87 | 67 | 44 | 2,217 |
| 3,585 loaded | 43 | 115 | 95 | 43 | 3,180 |

At ±100 ppm, zero skew conflicts under load. The smallest whole-ns symmetric variable skew cap that restores feasibility there is 7,132 ns. At 7,131 ns it fails. This reinforces [B14.6A](FINDINGS-B14.6A.md). It measures no physical skew. A ±10 µs cap permits 100 ppm in both hours, yet still gives zero 100 µs midpoint support.

A second test predicts a rate from the prior TSF/SoC secant and checks the **next interval** only. The maximum minimum necessary extra spread, in ppm, is:

| Trailing baseline | Idle | Loaded | Loaded intervals exceeding 48 ppm |
|---|---:|---:|---:|
| 3 s | 61.430 | 93.746 | 5 of 3,564 |
| 10 s | 49.978 | 78.004 | 5 of 3,537 |
| 30 s | 45.805 | 72.375 | 4 of 3,456 |
| 60 s | 44.600 | 71.405 | 4 of 3,337 |

Every p95 was zero after the 26 µs difference and SoC allowances. That means the test usually could not reject the predicted center. It gives no evidence of zero error. Two idle and six loaded intervals at each horizon required more than 16 ppm. The 146-attempt session had no scoreable 60-second forecast. None of these rates is an independently justified limit on future motion.

## A4 • Loss, expiration and numerical observability

| Joint model at 200 ppm | Idle / loaded below 250 µs | Idle / loaded below 500 µs |
|---|---:|---:|
| Original delivery, 3 s cutoff | 50.4680% / 47.8219% | 99.8367% / 99.7270% |
| 1 s cutoff | 39.8502% / 36.6751% | 94.8402% / 93.8705% |
| Every second timely pair omitted | 24.5512% / 23.2722% | 86.7618% / 85.2647% |

In the prespecified sensitivity, a single change of +100 or −100 SoC units produced **zero immediate contradictions in 512 trials** at 256 selected positions. These are in-memory timing changes after admission with coherent companion information assumed. The unchanged transport residue would detect a lone damaged data word. The challenge asks about a numerically consistent but differently timed report.

That motivated a separately frozen [exploratory test](RETROSPECTIVE-B14.12A.md). Vary one word at a time across all accepted pairs. Even when granted the entire epoch, the stricter continuous bin-center construction admitted 7,898 positive and 7,898 negative alternatives, **15,796 of 15,804**. Both signs were possible in separate histories at 7,894 positions. Eight single-sign trials were unresolved by this construction. In the unmodified data the possible common physical sampling time spanned at least 200 µs at 7,901 of 7,902 positions after using the entire epoch. That is placement width, not station-clock error. No evidence of corrupted hardware values or an error probability follows.

## A5 • Next discriminating evidence

An illustrative independent SoC-to-QPC phase tie of ±25 µs with zero skew and the original cadence gives the following sufficient single-anchor support below 100 µs. The calculation charges age from submission, uses the next available observation when a refresh becomes due and keeps all gaps. No phase values were generated.

| Hypothetical tie refresh | Idle | Loaded |
|---|---:|---:|
| Every observation | 22.1193% | 22.1487% |
| 10 s | 19.2815% | 19.3201% |
| 30 s | 14.2968% | 14.3948% |
| 60 s | 8.0128% | 8.0679% |
| Once per retained epoch | 0.2668% | 0.5427% |

These sufficient fractions are not upper limits on other estimators. A single initial observation does not freeze a varying conversion. Even a hypothetical ±1 µs tie on every pair yields only 34.0724% and 34.0753% by this rule at the original cadence. See the [decision record](DIRECTION-B14.12A.md) for the separate phase and progression requirements and what would resolve them.
