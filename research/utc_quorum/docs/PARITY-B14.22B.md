# B14.22B • Checking every target tick and every queued event

[Plan](EXPERIMENT-B14.22.md) · [Native algorithm and wire format](NATIVE-B14.22B.md) · [Exact Python reference](../clock_observer/labels21.py) · [Audit](../clock_observer/labels22.py) · [Driver](../verification/labels22.py) · [Workloads](../verification/throughput22.py) · [Tests](../tests/test_labels22.py) · [Future protocol](PROTOCOL-B14.22B.md)

The native and Python calculations agreed on all **30 session, delay and radius combinations**. Their 248,720 pieces account for 81,103,990,302 original 100 ns ticks under each setting. Every original host bracket and station word stays on its recorded timeline. These results establish agreement under the model. The recordings contain no independent measurement of physical error.

## The full denominator

The driver checks the B14.17 and B14.18 reports, matches all five input folders by their file digests, and repeats the prior join and native grouping. It recovers 7,906 requests, 7,902 accepted samples, four revocations, 14 unassigned groups, 194 skipped slots and 18 epochs. There is no synthetic sample at a missed slot. All settings keep a 500 ms lag. Each column below gives **credited ticks** at the indicated guarded radius. The last column gives the longest continuous interval without credit in ticks, including session edges, at ±500 µs with 25 ms validation.

| Session | All ticks | ±250 µs, 0 ms | ±500 µs, 0 ms | ±250 µs, 25 ms | ±500 µs, 25 ms | Longest miss |
|---|---:|---:|---:|---:|---:|---:|
| Idle 146 | 3,011,611,420 | 1,034,697,478 | 2,691,079,648 | 1,008,799,169 | 2,684,109,850 | 24,351,684 |
| Idle 289 | 3,010,997,565 | 2,534,774,701 | 2,952,224,354 | 2,478,539,783 | 2,951,974,354 | 43,006,396 |
| Idle 297 | 3,019,915,714 | 2,621,397,958 | 2,993,188,537 | 2,563,330,104 | 2,992,938,537 | 19,250,437 |
| Idle 3,589 | 36,020,893,580 | 30,051,521,721 | 35,963,302,640 | 29,392,547,736 | 35,960,579,225 | 20,555,356 |
| Loaded 3,585 | 36,040,572,023 | 28,340,798,186 | 35,899,518,204 | 27,712,855,317 | 35,893,453,537 | 39,956,698 |

Both ±100 µs columns are zero for all five sessions. No setting produced a crossed interval. Only the two long sessions pass the separate 99.5% test at the primary ±500 µs setting. Each loses the last 5,000,000 ticks to the reporting lag. In the idle hour another 35,247,102 ticks lacked support and 20,067,253 were too wide. The loaded hour lost 83,635,229 and 58,483,257 ticks in those categories. The full per-case counts, including unverified outcomes, are in `historical.sessions.*.cases` in the private report.

## Why two endpoints can establish a whole piece

1. The Python audit scans the original events to find epoch cuts at revocations, late receipts and expiry. It clips the first supported target to the larger of first H and the preceding stop. It intersects each epoch with the requirement that the issue stay in the same epoch. An anchor becomes available at Q + validation + one tick and expires at L + 30,000,000, clipped to the epoch. Shifting these bounds back by lag gives independent changes of membership in target space. The audit does not read membership from the native output.
2. The verifier requires a gapless partition, including startup, intervening unsupported intervals and tail. Every piece must stay in one such slice. It rejects a slope change strictly between the first and last represented ticks for **any** eligible anchor, even a losing one. Every bound is now affine on the piece.
3. At both ends it recomputes every signed bound, the winning original IDs with earliest ties, and the explicit contradiction or width state. It checks the result against the exact B14.21 Python interval. Each comparison between the claimed winner and an alternative is affine. If it holds at both ends, including the required strictness for an older alternative, it holds throughout. The same argument applies to width after the winners are fixed.
4. The old scorer finds acceptable spans by a different calculation over all pairs of upper and lower bounds. Its credited, contradictory, wide, unverified, unsupported and tail counts, longest miss and per-session decision must match the reconstructed certificate. A malformed record, an omitted interval, an incorrect witness or a single different endpoint fails the audit.

## Queue checks and overload recovery

For the primary case only, feed a 20 Hz grid from each session start to its exclusive end, using capacity 16. This grid tests the queue separately from the all-tick calculation. A Python deque emits due results before accepting an arrival at the same time. Each immediate rejection appears in its actual place among the accepted deliveries. The verifier consumes the transcript in order and checks each input ID, target, disposition, permitted payload and summary. It never sorts responses. Startup support before first Q can only be identified retrospectively. The queue reports unsupported there, with no credit.

| Session | Offered | Credited | Unsupported | Too wide | Tail |
|---|---:|---:|---:|---:|---:|
| Idle 146 | 6,024 | 5,365 | 103 | 546 | 10 |
| Idle 289 | 6,022 | 5,904 | 91 | 17 | 10 |
| Idle 297 | 6,040 | 5,985 | 39 | 6 | 10 |
| Idle 3,589 | 72,042 | 71,919 | 71 | 42 | 10 |
| Loaded 3,585 | 72,082 | 71,793 | 167 | 112 | 10 |

All five reached depth 10. All 162,210 IDs received a disposition, 160,966 with credit. There were no overloads, contradictions or unverified grid events. These are represented issue times. The test does not observe real scheduling or validator completion.

Generated inputs offer 24,000 events over 120 represented seconds against a 2 Hz source. Regular 200 Hz inputs reach depth 100 at capacities 128 and 100. Both admit every event and return 23,899 labels, one startup refusal and 100 tail refusals. At capacity 100 a burst of 200 simultaneous events once a second for 100 seconds rejects exactly 10,000 new arrivals. Regular spacing resumes for 20 seconds. Input 20,000 is the last rejected ID and 20,001 the first later credited ID. The burst case admits 14,000 and credits 13,800. Distinct controls change a positive payload to the largest unsigned 64-bit value, check the first tick after validation, revoke at the exact issue tick, force a reset and straddle both the strict width and expiry limits.

## Offline verification and evidence retention

Use a local Windows ARM64 Visual Studio developer shell for the private inputs. Start in `research/utc_quorum` with existing absolute paths and fresh output names. The generated unit checks also support Linux C++17. No elevated privileges or device access are required.

~~~powershell
python -B -W error -m unittest tests.test_labels22 tests.test_label_native22 -v
python -B -W error -m verification.labels22 --simulate --output "$out/generated.json"
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.labels22 @inputs --output "$out/parity.json"
python -B -W error -m verification.labels22 @inputs --replay $ledger --digest $trustedManifestSha --output "$out/replayed.json"
~~~

The historical-only invocation performs the full parity audit without timing. Replay rebuilds and verifies the original image, sources, inputs and all untimed results, then checks the stored timing transcripts against the supplied trusted manifest digest. Recomputing a digest from unreviewed material cannot establish its identity.

For a separately intended **new** timing block, supply `--measure $freshDirectory` in place of the two replay arguments, with another fresh output. The driver reserves the run before timing, then runs each of the six permutations of the three workloads. It retains the original measured lines, order and per-request hashes. It checks each set of counters, checksum and structural sizes against the untimed audit and the 64-bit layout. Each rate is the integer floor of count times one billion divided by elapsed nanoseconds. Offered, admitted and credited rates have different numerators. Keep failed and partial reservations. Never use a new block as a substitute for replay.

Exit 0 means successful generated checks, 1 an audit disagreement, 2 invalid input or execution failure, and 3 completed unqualified historical or timing research. Keep reports and ledgers private. Rollback removes only this research revision and restores the corresponding notes. There is no operating-system configuration to restore.
