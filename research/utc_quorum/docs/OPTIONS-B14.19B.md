# B14.19B • Socket option controls

[Protocol](EXPERIMENT-B14.19.md) · [Prior local control](RECEIVE-B14.18B.md) · [Supervisor](../verification/option19.py) · [Native build](../verification/option_native19.py) · [Audit](../verification/option_evidence19.py)

The comparison asks whether a matched local UDP echo carries an SO_TIMESTAMP record under each socket setting. The separate Python peer and native client share a host, QPC and the loopback path. This experiment can distinguish metadata presence from an always-present zero on this provider. Even a perfect association does not establish a physical capture instant, hardware source or UTC accuracy.

## Frozen arms

| Mode | SIO_TIMESTAMPING call | TX slots | SO_TIMESTAMP_ID and TX lookup | RX inspection |
|---|---|---:|---|---|
| off | None | No request | Neither | Yes |
| rx | RX flag 1 | 0 | Neither | Yes |
| both | RX and TX flags 3 | 8 | Yes | Yes |
| tx | TX flag 2 | 8 | Yes | Yes |

Compare off with rx and tx with both. The two blocks run in the table order and its reverse, one separately reserved session per cell per block. Each uses a new exclusive IPv4 socket pair on 127.0.0.1, fresh session nonce and eight distinct 32-byte requests. The order balances a linear progression in session number. It does not randomize background load, compiler differences among modes or port allocation. Consecutive operations on one socket share an environment. Report both sessions separately before aggregating. An absent TX path by design contributes zero TX trials.

## Offline reproduction

From `research/utc_quorum` use the existing Python environment and a fresh output filename. No administrator rights are needed. The portable simulation generates records under all four configurations, including intentionally implausible observations to catch an audit that assumes the result from the setting.

~~~powershell
python -B -W error -m unittest tests.test_option19 tests.test_option19_native -v
python -B -W error -m verification.option19 --simulate --output "$out/options-generated.json"
~~~

The native test runs in a Win64 MSVC developer shell. Without a compiler it skips the SDK fixture. The compiler builds a fake with SDK types and no Winsock import, checks its import table and executes only that fake. Compare all four exact transcript hashes, the full ordered operations and all before/after storage against independent Python-generated expectations. A separate build-only path creates each client in an empty private folder. Verify `option_native19.build(folder, mode) == option19.expected(mode)` with the reviewed HostARM64/ARM64 compiler before any experiment. A changed build stops the session. Keep the earlier protocol and all pinned source files byte-identical.

On Windows, read a **private original** with its separately recorded SHA-256. The following path starts neither process.

~~~powershell
python -B -W error -m verification.option19 --replay $ledger --digest $savedDigest --output "$out/options-checked.json"
~~~

The ledger must be on a local fixed drive. The original and derived reports are separate. Replay rechecks source and image pins, the mode-specific configuration and call sequence, directional controls, deadlines, exact client and peer digests, chronology, output widths, cleanup and process results. Digest equality alone cannot authenticate the original. The caller must also verify the eight-session order and disjoint payload rosters across originals. Keep nonces, endpoints, individual payload digests, QPC readings and original bytes private.

## Interpretation

- The client's private `configure` row records the requested flags and the TX capacity in `initial_bytes`. An off-mode client has no such row. Only TX-enabled sessions perform the never-issued-ID control before the first send. Success on that ID stops transmission. Success on an issued ID requires eight reported bytes. `tx_lookups` counts all issued-ID attempts, excluding the never-issued control. A pending result followed by a success is one final outcome. An unavailable result through the third attempt counts as missing. Returned bytes on failures are diagnostic only.
- The client prefills all 96 ancillary bytes with a per-ID pattern before every receive. Its separate `storage` record logs the full initial and final storage, control length and flags even for a failed call. For an exact, successful echo with length zero the audit records absence and never interprets the buffer. A successful nonempty observation must be the sole 24-byte SOL_SOCKET / SO_TIMESTAMP record, with the exact Win64 header, clear flags and eight data bytes. A truncated, extra or substituted control fails the session.
- `rx_changes` counts differing bytes only in returned timestamp words. An absent control has no word. Zero differences include possible equal-value rewrites. One through seven differences cannot establish a partial write because some returned bytes may match by chance. Eight differences establish a change at every compared byte. `raw` describes a parsed nonzero RX field, including one equal to the prefill. `zero` describes a parsed zero. Neither label identifies a clock.
- No result authorizes an interface change, another capture, calibration, publication or inclusion in a station estimate or UTC vote.

## Activation and recovery boundary

Only an explicitly approved local session uses `--approved-loopback <new-private-folder> --mode <mode> --output <separate-new-file>`. Both paths must be absolute, local, free of reparse points and under existing access-controlled parents. The supervisor reserves the folder exclusively and checks the compiler, sources, image and peer header before the first submission. There is no remote address, automatic session loop, resend or alternate destination. The operator controls the frozen order and stops at the first failure.

An ordinary request slot expires 750 ms after send entry. The next send must start at least 200 ms after the preceding send return. The peer uses a 2.5 s socket timeout and a 12 s session budget. Collection uses the inherited 15 s parent budget after launch, separate from compilation and bounded cleanup. These are acceptance limits. Windows may return from an operation later. A failed or interrupted run may leave only the reservation or a partial ledger. Retain both and diagnose before any new decision. Never reuse an attempted folder.

Exit 0 indicates generated agreement, 1 a generated mismatch, 2 refusal or incomplete evidence, and 3 complete unqualified evidence. The processes close their dedicated sockets and the supervisor removes temporary client files. No service or configuration rollback is needed. Preserve private originals and remove only unwanted derived reports. Transmitted datagrams cannot be withdrawn.
