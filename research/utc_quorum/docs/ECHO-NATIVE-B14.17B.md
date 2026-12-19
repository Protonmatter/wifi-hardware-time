# B14.17B • Native loopback client and injected tests

19 December 2026 · [Frozen plan](EXPERIMENT-B14.17.md) · [Prior socket control](FINDINGS-B14.16B.md) · [SDK bridge and parser](WINSOCK-NATIVE-B14.16B.md)

The prior external trial reported eight bytes and observed zero in initially zeroed storage. This client records the bytes before and after each lookup. An independent peer can corroborate receipt and echo. Neither observation locates a hardware event, identifies a clock or authorizes an exchange.

## Reproduce without sockets

Use Python 3.11+ with the repository requirements, an ordinary Windows account, a Win64 MSVC developer shell with a current SDK and a new filename in an existing local directory. Run from `research/utc_quorum`.

~~~powershell
python -B -W error -m unittest tests.test_echo17_native -v
python -B -W error -m verification.echo17_native --simulate --output "$env:TEMP\echo17-generated.json"
~~~

The [runner](../verification/echo17_native.py) pins the plan, the [shared trial](../verification/echo17.hpp), both native entry points and the unchanged B14.16B bridge and parser. It copies verified bytes into a temporary directory, builds C++17 with warnings as errors, checks image architecture and imports, and executes only the [injected fixture](../verification/echo17_fixture.cpp). That fixture links the system hash implementation and has no direct Winsock imports. The separate [client](../verification/echo17_client.cpp) is compiled and inspected. The unit test also builds it into an empty temporary folder to compare hashes. No client command, endpoint, activation flag, socket, setting change or packet forms part of this reproduction.

- Exit 0 means all 33 injected trials, argument checks and the complete two-ID generated transcript matched. Exit 1 means assertion or ledger disagreement. Exit 2 covers invalid arguments, missing toolchain, pin mismatch, build failure and output refusal. Existing output is never overwritten. Remove only the new report to roll back.
- The six Python tests include one native test that skips without MSVC. The standalone simulator refuses to run without that toolchain. The fixture covers exact and partial lengths, stale and replayed IDs, nonce mismatch, duplicate and malformed ancillary records, full capacity, backwards time, deadline equality, operator input, poisoned failure outputs, missing timestamps, unavailable data, cleanup and log failure.
- The generated begin row has `injected=true`. Initial QPC is 1,000,000, frequency 10 MHz. Each generated call takes 100 ticks unless the fixture changes it. The second successful lookup constructs a word 50 ticks before return. A delayed variant adds 20,000 ticks to the lookup itself and generates the word just before return. These examples test recognition of a value generated during retrieval. They say nothing about production latency.

## Local build evidence

MSVC 14.44.35207 and Windows SDK 10.0.26100.0 on Windows ARM64 produced these results. The AMD64 fixture ran under emulation. Within each target, five consecutive builds yielded identical client bytes and two complete offline simulations produced identical JSON. The generated NDJSON ledger, including CRLF, matched across targets with SHA-256 `ec4ddb3ba7afadd1bcebb1a7c8edd66d2ba5cf6df71cd3a403e7b3aa2f244bfd`. Different toolchains can change image hashes.

| Target | Client SHA-256 | Simulator report SHA-256 |
|---|---|---|
| ARM64 | `c6cd5bfcfe0b7ef09361bea603931a3814873d5a7b9088525c0eb6b7ac746ee6` | `00ea55816af6a80fca0cb215f3ec34aaf58053e0365ff5d76634680a6317d6ce` |
| AMD64 | `53b649d6c55f1d5beb908ccff786b59b410b6d10263a28a5d26a7928cc1dee6c` | `9a0a812d5ea9d3c5b759372e000773e994ea1ad8de4abdfac595703b47d71329` |

An early AMD64 build had two different function orders in fresh temporary directories even with `/Brepro`. Giving the fixture and client types named namespaces resolved the observed variation. The test checks a fresh rebuild. Source pins, compiler digest, fixture digest and all generated operation rows are in the output.

## Contract for an independently approved supervisor

This section describes the executable boundary. A live invocation requires its own approval, independent peer, fresh reservation and process deadline. The prior external approval is closed. The build function `compile_client(directory)` requires a private empty directory and only writes the client image. Check its digest against the reviewed build before use. Do not reuse a session, repeat an ambiguous exchange, load the executable as a library or call the borrowed-socket export inherited from the older adapter.

1. The executable accepts only `--approved-loopback CLIENT_PORT PEER_PORT COUNT`. Require distinct canonical decimal ports 49152 through 65535 and 1 through 8 IDs. Both endpoints are fixed to IPv4 127.0.0.1. No DNS, wildcard, Wi-Fi or other network mode exists in the executable command line. Its only socket is nonblocking, exclusively bound and connected. The supervisor must verify both endpoints independently.
2. Require private input and output pipes. The supervisor writes 32 lowercase hexadecimal digits for a fresh nonzero 16-byte nonce followed by one LF, then closes stdin. Never log the nonce or send it in arguments. Drain stdout concurrently and enforce the hard process deadline including startup and shutdown. The nonce correlates a session. It cannot authenticate a peer.
3. A packet is exactly the eight ASCII bytes `B1417B01`, the nonce, then two little-endian uint32 values for the ID and its bitwise complement. The client uses IDs 1 through COUNT, one send per ID, and checks each echo in full. SHA-256 covers the submitted and received packet bytes. A successful submission alone does not imply receipt.
4. Configure RX and TX with eight TX slots. Look up never-sent ID 4294967295 once before submission. For real IDs allow at most three TX lookups with nominal waits of 1 and 4 ms after a would-block result. Limit receive attempts to three per ID. The client requests a 201 ms pause between completed exchanges and enforces at least 200 ms from the previous send return. The absolute 750 ms slot starts at send entry. At or beyond the deadline a result is late, even if the OS returned success. No send retry or fallback exists.
5. Verify endpoint binding before sends and reads and again at termination. A failed check, partial send, changed payload, malformed control chain, exhausted reads, clock regression or missed deadline stops further submissions. A pre-I/O binding failure may stop the trial before the corresponding operation row. Reject any incomplete ledger even when the terminal check succeeds. A snapshot cannot prove continuous binding.
6. Keep the full two-process logs private. The client begin row reports frequency, count, both ports and `injected=false`. Operation rows carry QPC entry and return, slot deadline, ID, attempt, status, error, byte counts, flags, controls, original and final words, and payload digests where applicable. The terminal row counts send, lookup (including unsent) and receive calls. Client exit 3 means complete **without timing qualification**, 1 means incomplete and 2 means refusal or setup failure. A missing terminal row, failed cleanup or inconsistent peer ledger prevents completion.

## Interpreting a lookup

`initial_bytes` is 0xCCCCCCCC and `bytes` records the post-call DWORD. `initial` and `raw` are the actual 64-bit little-endian word before and after the call. The unsent probe uses eight 0xA5 bytes. For a sent ID the repeated byte is `0x40 + 3*(id-1) + attempt`. Use integer-safe readers. Never trust length or data as API output after failure.

| Observation | Interpretation |
|---|---|
| Error 10035 | Unavailable on the unsent probe. For sent IDs, pending until the third attempt, then missing. An error can leave changed bytes. |
| Unsent 10022 or 11004 | Rejected control lookup. Subsequent independent packet evidence can still be examined. Other fatal errors abort. |
| Success with length other than eight | Refuse the width and stop. |
| Success with eight zero bytes | The nonzero prefill changed. No clock or reason for zero follows. |
| Unchanged or other reserved sentinel | No usable result. A genuine equal value cannot be excluded. |
| Other nonzero word | Opaque, including partial-looking values. The injected four-byte write reports eight bytes and leaves the upper half unchanged. Matching bytes cannot establish which bytes were written. |

A correct reply can coexist with a missing TX result or absent RX control. A connected receive with an exact datagram and a structurally valid ancillary word can establish association under this protocol. No result enters a timing estimator. A real loopback test would share the host and bypass the Wi-Fi path. Neither acquisition hold changes.
