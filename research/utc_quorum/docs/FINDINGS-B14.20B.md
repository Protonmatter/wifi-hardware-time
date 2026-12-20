# B14.20B • Which observations would make a station timestamp defensible?

[Protocol](EXPERIMENT-B14.20.md) · [Static and trace evidence](CORRECTIONS-B14.20B.md) · [Proofs and budgets](PHYSICAL-B14.20B.md) · [Reproduction](REPLAY-B14.20.md)

**The five archives cannot guarantee an instantaneous rate within ±10 ppm under the tested model.** Two continuous histories per epoch produce identical station and SoC readings at the same event positions. At every accepted event their rates differ by 142 ppm. Even exact positions for those events would leave that ambiguity. We also found no verified correction stream covering a decision through its actual use.

## B1–B2 • A recognized event and a binding guarantee are different evidence

The static audit verified the prior driver, firmware message catalog and two analysis receipts. It checked 20 previously reviewed catalog records and 11 additional records. The driver includes normal and extended beacon-offset events and an offset-handler context with a missing beacon-buffer condition. Scheduling a beacon, correcting a group owner's clock and changing the selected station counter have different effects. Those labels cannot identify the latter.

The saved-file pass reconciled 96 paths to 53 unique ETL files with 22,566,230 delivered events. It decoded 5,327 each of report, SoC and delay records and 5,291 commands. Three label families matched. The other 29 yielded no identified adjustment stream. Header totals reported 425 lost events and zero lost buffers. Another 22,544,958 events lie outside the four numeric families. The search leaves unknown formats and runtime firmware identity open.

The [generated chronology](../clock_observer/correction20.py) distinguishes an effect, its arrival, a decision and an action. The visible prefix is identical at decision tick 140. One possible change takes effect at 150, before the action at 160, and becomes visible at 170. It changes a known 3,000 ns displacement to 8,001 ns before reversing. A hypothetical 5,000 ns bound fails by 1 ns. Checking the final net offset alone would miss it. A valid live claim needs coverage or a binding cumulative limit through use, including any gap after the last check.

## B3 • Physical placement

A calibrated shared-counter latch would need the same original event, direction, frame, attempt, station bank and generation. Subtract the signed latch skew from the independent mapping interval, include rate growth, quantization and bias once, then intersect with the host bracket. A generated interval [190,210] µs meets ±10 µs exactly. An extra picosecond of bias fails. The archived conditional realizations permit at least 198.299999 µs of common translation in every epoch. High precision in differences cannot resolve that offset.

## B4 • Instantaneous frequency

The [two-history proof](PHYSICAL-B14.20B.md) uses the same admissible event positions and bin positions in both histories. Alternate +71 and −71 ppm at the samples and invert every sign in the other history. Within each of the 7,884 gaps, mix two capped rate curves to reproduce the exact TSF increment. The rate stays inside ±200 ppm, changes by at most 800 ppm/s and uses no phase jumps. The histories reset only at the 18 epoch boundaries.

An independent implementation reconstructed the original sessions and integrated both paths as rational piecewise-linear curves. All 15,768 interval integrations agreed. The tightest margin is 36.2477736 ns, at accepted observation 3,180 of the loaded recording. The neighboring ±72 ppm construction fails there by 142.5022264 ns. This is a witness selected on these archives. It establishes neither a maximum possible separation nor the actual oscillator behavior. It leaves an independent measurement of instantaneous rate fully viable.

A trailing 12.5 ms two-reading meter has room for 62.5 ns of combined change uncertainty at the ±10 ppm target when all other errors vanish. A centered 25 ms meter allows 125 ns but needs the future 12.5 ms. Timing uncertainty, alignment, calibration and jumps consume that budget. The [meter tests](../tests/test_design20.py) check the boundary with actual duration intervals.

## B5 • Real-time budget at a hypothetical 2 Hz

Assume independent ±10 µs placement, ±10 ppm initial rate measurement, 23 ms delivery from bracket center, the specified cap and slew, and the guarded ±100 µs rule. The model evaluates every 100 ns lookup opportunity over two periods. Each row below changes one condition unless stated. There is no claim that these inputs are available on the tablet.

| Conditional case | Guarded service | Longest interruption |
|---|---:|---:|
| ±5 µs residual through use | 100% | 0 |
| An unseen ±25 µs displacement remains possible | 81.9625% | 90.1875 ms |
| 2.5 ms installation after each invalidation | 99.5000% | 2.5000 ms |
| 2.5001 ms installation after each invalidation | 99.49998% | 2.5001 ms |
| Second receipt delayed by a 15 ms retry | 99.48125% | 5.1875 ms |
| Second observation absent, previous allowed until expiry | 50.98125% | 490.1875 ms |
| Second receipt explicitly revokes | 50% | 500 ms |
| Centered measurement adds 12.5 ms in series | 99.4625% | 2.6875 ms |

With J=5 µs the first failing age is 532.8125 ms. Delivery can slip 9.8125 ms from 23 ms before losing uninterrupted coverage. Invalidation before fitting creates its own blackout. The model must pay for that separately. Do not use local A timings as physical placement or a delivery guarantee.

## Exploratory option • Label past events with a bounded delay

The Mythos exchange raised a useful alternative for buffered applications. The [additional study](DELAYED-B14.20B.md) tests a fixed reporting delay with one independently qualified anchor on either side. It needs **no instantaneous rate meter**. It still needs ±10 µs absolute placement, a ±200 ppm cap, continuous identity and a ±25 µs cumulative phase bound between the actual anchor and target. Each source must be qualified strictly before reporting. A per-step bound alone is inadequate.

Use the earlier observation while the target is strictly less than 320 ms from its center. Beyond that, use the following observation if already verified by the reporting deadline. The [integer implementation](../verification/delayed20.py) checks both signs of placement and rate, including targets inside the physical bracket. With nominal 500 ms spacing and a 23 ms delivery **assumption**, the next observation is available at 523 ms. Reporting 203.0001 ms after each target covers every tick. A 200.5001 ms lag covers exactly 99.5%. Reducing either delay by 100 ns misses its respective target.

There is little margin. With the first delay, a 501 ms gap loses 1 ms. A later report delivered at 30 ms loses 7 ms. An unavailable successor leaves only 64% covered. Requiring another full period to confirm both observations leaves zero credit at that delay. With one missed observation giving a 1 s gap, even unlimited waiting leaves 360.0001 ms uncovered. At exactly 640 ms between observations one tick fails the strict guard. At ±25 µs placement, even ample waiting covers only 97.99998% of a 500 ms gap under this rule.

**Decision.** Pursue an independently time-mapped edge and proof of cumulative phase behavior before lowering any guard. If the application can accept delayed labels, test that contract separately from live decisions. A future observation can help date a past event. It cannot authorize an irreversible action in the past. No hardware, AP or UTC claim follows. Both acquisition holds stay in force.
