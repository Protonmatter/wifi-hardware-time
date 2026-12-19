# B14.18B • Which observation would resolve the ambiguity?

19 December 2026 · [Protocol](EXPERIMENT-B14.18.md) · [Proof](EVENT-B14.18B.md) · [Reproduction](REPLAY-B14.18.md) · [Native fit](FINDINGS-B14.18A.md)

**Measure absolute event placement independently.** In this model even a hypothetical observation of exactly nominal rate at every delivered sample leaves only a 5.6877 ms interval in which a strict ±100 µs midpoint can be guaranteed. Separately, every local Windows echo was corroborated, while both transmit and receive timestamp fields returned zero. The socket observations do not locate the station capture.

## B1 • Counterexamples and an all-history bound

The original ±50 ppm witness pair can be distinguished by an instantaneous rate observation with error strictly below 50 ppm, or a calibrated same-event placement observation with absolute error strictly below 99.1499995 µs. These thresholds reject particular alternatives. A rate reading centered on nominal with an 11 ppm half-width still permits a different pair in every exposed prefix. This is a statement about the specified outcome and model.

The [exact-nominal supplement](NOMINAL-B14.18B.md) tests an even stronger premise. At every delivered observation the base rate error is known to be exactly zero. Between observations it may vary continuously within ±200 ppm at a Lipschitz limit of 800 ppm/s. Grant simultaneous readings, no phase steps and closed one-count bins.

- Through 7,862 prefixes a common translation already works with nominal event rates. For 39 more, move only the final event of one path by another 0.8 µs, preserving the original host, SoC, integrated TSF and rate constraints. Opposite TSF bin positions with 1 ps interior margins give a gap of 200.099997 µs.
- For observation 204 of the exceptional loaded epoch, both placement extremes are attainable. At its Q the exact critical symmetric rate radius is 12,165,448,951 / 2,389,255,000 ppm, about 5.091733 ppm. At equality the strict requirement fails. A nominal-centered ±5 ppm interval supports 908 ticks (90.8 µs) and ±6 ppm supports none.
- Exact nominal event rates leave 56,877 supported ticks after that receipt. At the following tick the two admissible extremes already differ by at least 200 µs. Overall, **80,922,303,647 of 80,922,360,524 exposed ticks** rule out the strict guarantee. With the separate 0.5 µs midpoint rounding guard zero ticks pass. This is conditional information about a clock, without a frequency measurement, UTC reference or observed error distribution.

### Additional one-tick sensitivity

Review raised a concern about the 0.099997 µs margin. We recomputed the center placements with alternative host brackets, keeping admission, epochs, Q, expiration and the exposure denominator fixed. H is the report mark plus one tick under the primary rule. The tighter conventions are retrospective stress tests.

| Placement bracket | Gap for +0.8 µs move, nominal continuation | Gap for +0.95 µs move | Strict ticks left at observation 204 |
|---|---:|---:|---:|
| [L,H] | 200.099997 µs | 200.249997 µs | 56,877 |
| [L,H−1] | 199.999997 µs | 200.149997 µs | 77,301 |
| [L+1,H−1] | 199.899997 µs | 200.049997 µs | 96,484 |

The original constant-rate continuation loses the proof under each tighter convention. Rebuilding the histories leaves 0.983070–2.041586 µs of possible extra movement for the 39 last events, limited by the SoC increment. The 0.95 µs variant fits each one. Its altered triangles stay within 91.718618 ppm and 183.312927 ppm/s. The original ±50 ppm pair also survives all three conventions. Each query has its own alternatives. The exact 5.6877 ms figure depends on the primary bracket convention.

## B2 • Requirements for a calibrated event

[The implementation](../clock_observer/event_evidence18.py) propagates an independently supplied time bracket and asymmetric rate limits with exact saturation and distinct ages for the two edges. Count one TSF bin, the complete calibration uncertainty and the allowed phase excursion in each direction. See the [derivation and finite-window caveats](EVENT-B14.18B.md). The 96 generated cases assume evidence that has yet to be supplied.

With ±25 µs calibrated placement, J=25 µs, 23 ms delivery from the bracket center, K=800 and a 0.5 µs publication guard, the following are sufficient strict ±100 µs budgets.

| Initial rate interval centered at nominal | Last guarded center age | Maximum guarded spacing | Spacing allowing one miss |
|---|---:|---:|---:|
| Exact nominal | 369.9999 ms | 346.9999 ms | 173.4999 ms |
| ±11 ppm | 356.6281 ms | 333.6281 ms | 166.8140 ms |
| ±25 ppm | 340.7031 ms | 317.7031 ms | 158.8515 ms |
| ±200 ppm | 244.9999 ms | 221.9999 ms | 110.9999 ms |

The unguarded ±200 ppm center-age budget is 247.4999 ms under this two-edge calculation. B14.5 used the earlier edge for both growth terms and gave 247.4749 ms center-relative. The 25 µs difference follows from different propagation rules. No hardware limit or change to the 2 Hz policy follows.

## B3 • Local-only Windows loopback observation

Four separately reserved ARM64 sessions each sent eight 32-byte requests to a dedicated Python peer on 127.0.0.1. The peer echoed only the expected records. Each session had a fresh private nonce, distinct ephemeral ports and separate QPC logs. Across the four sessions there were 32 original submissions and 32 matching echoes, 32 distinct payload digests, 32 single-attempt successful TX lookups, and four never-issued-ID controls returning 10035 with unchanged prefill. All children stopped and all endpoint logs closed. No public or LAN peer was contacted.

| Session | Through the peer | TX output | RX SO_TIMESTAMP | Peer receive mark before first lookup |
|---|---:|---|---|---:|
| Original 1 | 8/8 | 8 overwritten zeros | 8 parsed zeros | 0/8 |
| Original 2 | 8/8 | 8 overwritten zeros | 8 parsed zeros | 2/8 |
| Supplement, even IDs delayed | 8/8 | 8 overwritten zeros | 8 overwritten zeros | 5/8 |
| Supplement, odd IDs delayed | 8/8 | 8 overwritten zeros | 8 overwritten zeros | 6/8 |

Every RX control was 24 bytes. The initial two sessions used zero-initialized RX storage, so their headers and parsed zeros alone leave the data write uncertain. We then froze a [counterbalanced supplement](RECEIVE-B14.18B.md) with 96 prefilled bytes, before/after capture of the first data word and exact header validation. In all 16 subsequent receives, the sole record was SOL_SOCKET / SO_TIMESTAMP (65535 / 12298), length 24, with **all eight data bytes changed to zero**. Injected fixtures separately check nonzero data, no change, four-byte changes and equal-value writes.

The 10 ms pause was requested after successful send return on alternating IDs, reversing the assignment for the second session. In the 16 supplementary operations the observed delay to first lookup was 5.3–52.5 µs without the pause and 12.6316–16.0038 ms with it. All eight delayed lookups began **12.5761–15.9487 ms after** the corresponding peer application receive mark. The lookup still returned eight zeros. Three of the eight immediate lookups also followed that mark. Each issued ID needed exactly one lookup, so first and final attempts coincide here. Waiting also postpones the client receive. Round-trip differences cannot be assigned to the network.

The nonzero prefill rules out an unchanged data buffer for the compared bytes. A late lookup returning zero rules out a useful advancing QPC reading for that observation. The result does not identify where zero originated, when the field was populated, or how another provider would behave. A peer receive mark is an application timestamp on the same host. Loopback bypasses the radio. The uncorroborated B14.16B Wi-Fi attempt stays a separate result.

## B4–B5 • What would count as a positive control?

A read-only physical adapter inventory found three Qualcomm FastConnect 7800 entries on driver 1.0.4374.1300, one up, one disconnected and one absent. Those are OS entries, not a count of separate chipsets. No other up, independently qualified comparison NIC was available. The earlier [public API inventory](FINDINGS-B14.16B.md) recorded error 23 with no returned capability values. Those queries were not repeated. No traces or interface settings were changed.

[Microsoft's Winsock description](https://learn.microsoft.com/en-us/windows/win32/winsock/winsock-timestamping) distinguishes interface software QPC timestamps from NIC clock values. Its [hardware capabilities structure](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_timestamp_capabilities) separates general or tagged traffic from PTP-specific support. A comparison must independently establish support **and** active configuration for the chosen direction and UDP class. Use a separately approved, instrumented path. Bind each ID to the same physical frame and retry, check clock scale and generation, include a valid bounded mapping to the reference at use and account for reference-plane bias. Only then test order and sensitivity to delayed lookup. An unrelated frame or unobservable retry fails.

The injected eligibility checklist rejects missing fields, wrong epochs, expired mappings and uncertain ordering. Passing it never confers hardware qualification. The next useful evidence is an independent event identified in both time domains with a defensible bound on absolute placement. More zero-valued loopback repetitions will not supply it. The existing radio holds, clock and publication policies remain unchanged.
