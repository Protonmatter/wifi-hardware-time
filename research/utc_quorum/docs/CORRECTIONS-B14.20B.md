# B14.20B • Can the application see a station clock change in time?

[Plan](EXPERIMENT-B14.20.md) · [Previous inventory](CLOCKS-B14.8A.md) · [Archive audit](../verification/corrections20.py) · [Generated contract](../clock_observer/correction20.py) · [Tests](../tests/test_corrections20.py) · [Joint budget](PHYSICAL-B14.20B.md)

**Keep the existing correction allowance.** The archived software recognizes several kinds of offset. No examined record establishes a complete, effective-dated sequence of phase changes to the selected station clock. Even a complete history through the reader's last check would leave a gap until the application acts. A smaller residual such as ±5 µs needs a separate guarantee that covers that gap.

## B1 • What the archived build actually supports

The [prior hashes](CLOCKS-B14.8A.md) matched the archived ARM64 driver package image and firmware diagnostic catalog. The study also checked two archived analysis reports against their own digests, the corresponding completed entries in two pinned receipts and the driver hash in both receipts. No vendor code ran. There is no new evidence binding the firmware runtime to the catalog version.

The first report names ordinary and extended target beacon transmission time (TBTT) offset updates separately from a virtual interface TSF report and a TSF measurement report. The second puts an adjusted TSF field in an offset handler and describes ignoring an event when a beacon buffer is absent. That condition matters for interpreting the handler. It does not show that this condition occurred, that the station received a notification, or that this handler lies on the station clock adjustment path. The two reports alone do not prove the path between them.

The catalog check reconfirmed the 20 earlier definitions and added 11. The additional candidates came from earlier inspection of these files. This is a retrospective classification. Argument counts describe format signatures only.

| IDs | Arguments per definition | Interpretation and limit |
|---|---:|---|
| 16851–16854 | 0 | Beacon contexts for two TSF banks. The labels cannot supply numeric offset values. |
| 16994 | 4 | Beacon period and TSF offset. No independently established instant of application. |
| 22792, 22793 | 1, 3 | Software beacon drift, cumulative and delta quantities. Neither definition establishes that a hardware clock stepped. |
| 22874 | 2 | Group owner correction. A group owner or AP scheduling adjustment cannot be assigned to the station by name. |
| 25042–25044 | 0, 3, 3 | Automatic reporting and deltas. A reporting threshold or delta alone does not identify a phase correction. |

### Saved events

The reader substituted a fixed list of 32 literal spellings in the pinned [B14.8A file reader](../verification/clock_trace_audit.cpp) before temporary compilation. Selection of numeric records stayed unchanged. The static inventory counts single-byte and UTF-16LE occurrences separately. The saved-file scanner counts each spelling at most once per event payload, searching both wide alignments and folding ASCII case. Neither test decodes arbitrary binary data. Only the four earlier WlanLogger formats have numeric decoders here.

The three roots contained 96 paths representing 53 distinct ETLs. Matching copies were compared byte for byte. The replay checked the prior file and companion hashes, event totals, header losses, overlapping markers and decoded family counts. The trace archive is a separate population from the five station sessions.

| Check | Result |
|---|---:|
| Delivered events | 22,566,230 |
| Header losses | 425 events, 0 buffers |
| Numeric commands | 5,291 |
| Numeric reports, SoC companions and delay records | 5,327 each |
| Events outside the four numeric families | 22,544,958 |
| Station report label hits | 10,654 |
| SoC and delay label hits | 5,327 each |
| Other 29 searched spellings | 0 hits |

The station report spelling matched twice as many payloads as the numeric report decoder. Do not pair or count these extra hits as clock events. No decoder identified a station change with source, effective instant and completeness. Unsupported binary fields, other spellings, provider filtering, disabled sources and upstream loss remain open. A header with zero reported losses could not establish firmware completeness either.

## B2 • The change can precede its notification

All ticks below are generated and share one exact time domain. The model starts from a trusted station, bank, generation, sequence and anchor tick. It uses immutable in-process object identity for binding. A real producer would have to authenticate this scope and prove clock continuity independently.

1. The frontier certifies **all changes through a tick**. Check the preceding sequence, ordered effect and availability ticks, no known loss and the terminal sequence. Every required record and certificate must be usable strictly before the decision. The guarantee cannot come from the largest sequence number received.
2. Live use also needs a binding guarantee for every instant after that frontier through the action, inclusive. A zero bound models a hold on changes. A nonzero bound limits absolute cumulative displacement from the frontier, including concurrent changes and any change during the final check-to-use interval. Two +3 µs changes can violate a 5 µs bound even when each passes separately. Generation continuity is required throughout.
3. A retrospective reader may wait for a later complete frontier and sum changes effective through the earlier action. A later contradiction invalidates the live assumption. It cannot retroactively authorize a previous decision.

| Tick | Common evidence or hidden change |
|---:|---|
| 110, 120 | +3,000 ns effective, then usable |
| 125, 130 | Complete through tick 125, certificate usable at 130 |
| 135, 140 | Hypothetical ±5,000 ns guarantee usable, then decision |
| 150 | A second history adds +5,001 ns without a visible notification |
| 160 | The application acts. The quiet history has +3,000 ns and the second has +8,001 ns |
| 161 | The second history reverses the change. Both totals now agree |
| 170, 171 | The two notifications become usable |
| 180, 182, 190 | Final coverage through 180, usable at 182, retrospective decision at 190 |

The observable prefix alone admits both histories. The hidden pulse violates the hypothetical guarantee by 1 ns. It is a test of detecting a broken guarantee, **not** a second history consistent with an honest ±5,000 ns guarantee. Sampling only after reversal would miss the discrepancy. Neither the pulse nor its timing was observed on the device.

The generated controls also refuse omission, replay, explicit loss, generation reset, wrong bank, reordered delivery, late evidence, a decision-time tie, an expired or untrusted guarantee and an unprotected suffix. Tests cover signed limits, the inclusive action edge, changes after the action and independent finalization. These tests cannot verify a producer's truthfulness.

## Reproduce without acquisition

Run from `research/utc_quorum`. Supply fresh output filenames in an existing private directory. The portable simulation needs Python 3.11 or newer. The archive pass additionally requires an ordinary Windows MSVC development shell and authorized local copies of the original archives, including their receipts. `$fixtures` contains the archived driver and catalog. Pass the two original analysis report paths, the B14.8A saved clock audit JSON and the three prior roots in order. No elevation or live trace session is needed.

~~~powershell
python -B -W error -m unittest tests.test_corrections20 -q
python -B -W error -m verification.corrections20 --simulate --output "$out/corrections-generated.json"
python -B -W error -m verification.corrections20 --fixtures $fixtures --dispatch $dispatch --handler $handler --audit $audit --roots $primary $mirror $bound --output "$out/corrections-archive.json"
~~~

Exit 0 denotes generated success, 1 a control discrepancy, 2 invalid evidence or execution failure and 3 a completed unqualified archive report. The JSON contains source digests and aggregate checks. The archive pass also includes the generated reader digest, catalog classifications, label counts and loss totals. Keep outputs private. Discard only the new reports for rollback. No settings changed. Neither acquisition hold is released.
