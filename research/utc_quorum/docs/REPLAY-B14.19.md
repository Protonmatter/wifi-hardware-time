# B14.19 • Runbook and evidence handling

19 December 2026 · [Plan](EXPERIMENT-B14.19.md) · [Handoff](FINDINGS-B14.19A.md) · [Windows and physical evidence](FINDINGS-B14.19B.md)

## Offline checks

Use ordinary user rights, Python 3.11+, existing repository requirements and a C++17 compiler. For full reproduction use the original Windows ARM64 MSVC developer environment, including the SDK and dumpbin. From `research/utc_quorum` use an existing private local output directory with fresh filenames. The following commands need no peer or device.

~~~powershell
python -B -W error -m unittest tests.test_board19 tests.test_handoff_native19 tests.test_readers19 tests.test_ingress19 tests.test_physical19 tests.test_capability19 tests.test_option19 tests.test_option19_native tests.test_design19 -q
python -B -W error -m verification.study19 --simulate --output "$out/board.json"
python -B -W error -m verification.readers19 --simulate --output "$out/readers.json"
python -B -W error -m verification.ingress19 --simulate --output "$out/ingress.json"
python -B -W error -m verification.option19 --simulate --output "$out/options.json"
python -B -W error -m verification.design19 --output "$out/requirements.json"
~~~

The clock commands compile temporary native programs, use generated values and run protected race tests. Timing summaries belong only to the separate measurement modes. C++17 is required for generated clock execution. Injected UDP testing uses the generated Python twin. Native client fixture tests need Win64 MSVC. No network dependency is needed for these commands once prerequisites are installed.

## Historical station evidence

Provide the B14.17A study as `$baseline`, B14.18A study as `$previous` and the five original station folders as the PowerShell array `$station`. Supply the corresponding private directories and separately retained SHA-256 digests of their manifests. Use the preserved ARM64 build. A different compiler or generated source can change the executable identity.

~~~powershell
python -B -W error -m verification.study19 --baseline $baseline --previous $previous --station @station --replay $primary --digest $primaryHash --output "$out/history.json"
python -B -W error -m verification.readers19 --baseline $baseline --previous $previous --station @station --replay $paired --digest $pairedHash --output "$out/paired.json"
python -B -W error -m verification.ingress19 --baseline $baseline --previous $previous --station @station --replay $ingress --digest $ingressHash --output "$out/early.json"
~~~

Each command rechecks earlier sources, original rosters, native image identities and transcript hashes. For a new CPU-only replay with fresh timings, replace `--replay <directory> --digest <sha256>` with `--measure <unused-private-directory>`. Keep the new reservation and original records. The native tests may temporarily load CPU cores. None of these commands queries or captures Wi-Fi. Expect distinct new elapsed times.

[study19.py](../verification/study19.py) consumes the pinned [B14.18 loader](../verification/study18.py). The native stream starts with record count, session start, exclusive end and mode (0 active, 1 competing, 2 paced, 3 protected self-test). Input rows are Q, L, H, TSF and SoC. All four data fields zero signify revocation. A records carry the ID, ten elapsed ns marks from input through caller end, reader and end ticks, status, generation, epoch, suffix, endpoints and cutoff. R and P use the [earlier wire](REPLAY-B14.18.md) with visibility substituted for readiness. The [reader comparison](../verification/readers19.py) derives the shared variant in a temporary directory. [ingress19.py](../verification/ingress19.py) additionally tests revocation before a frame-lock wait. A new benchmark does not requalify another executable.

## Windows and loopback records

Use the separately saved private originals. Reproduction never runs the live socket programs. The original queries used the existing [probe](../../windows_timestamps/ndis_query_probe.c). Its reviewed Windows source bytes are pinned, including line endings.

~~~powershell
python -B -W error -m verification.capability19 --replay $adapterFile --digest $adapterHash --output "$out/adapter.json"
python -B -W error -m verification.option19 --replay $oneLedger --digest $oneHash --output "$out/session.json"
python -B -W error -m verification.matrix19 --inputs @files --digests @hashes --output "$out/matrix.json"
~~~

The 14 entries in each array have the same order. First supply the B14.16B saved evidence report and B14.19 adapter original. Follow with four B14.18B ledgers in chronological order, then the eight B14.19B ledgers in [block order](OPTIONS-B14.19B.md). Keep a separately trusted list of expected digests. A matching file and self-supplied hash alone cannot establish origin. The deliberately bounded study recognizes only its reviewed builds. The [aggregator](../verification/matrix19.py) rejects duplicate identities, unexpected modes and mixed inputs. No field grants timing authority.

## Effects and recovery

- Exit 0 means generated agreement, 1 disagreement, 2 invalid, refused or incomplete evidence and 3 completed unqualified research. Read the per-case criteria and source flags. Keep original directories private, including partial attempts and digests. Remove only new derived reports to undo offline work.
- All live controls in this protocol are complete. The separate capability `--query` option would read current physical inventory and the selected driver's registry and file metadata, then call the public supported and active APIs once each. It requires a reviewed driver, matching interface index/GUID/LUID, standard PowerShell 7, the original compiler and a fresh private local folder. It cannot take a cross timestamp or enable traces. Query errors are data, with no assumed capability bits.
- The [socket procedure](OPTIONS-B14.19B.md) documents each separate explicit activation. No live mode is invoked by the test suite, CI, aggregate reader or private replay. There is no alternate network destination. Do not automatically reuse a reservation or retransmit after a failure.
- No permanent service, timer policy or network/clock setting is created. Preserve observed receipts. A Git revert can undo this revision but cannot recall transmitted packets.
