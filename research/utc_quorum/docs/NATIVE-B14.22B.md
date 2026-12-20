# B14.22B • How the native station labeler works

[Protocol](EXPERIMENT-B14.22.md) · [Rate model](LABELS-B14.21B.md) · [C++17](../verification/label22.cpp) · [Builder](../verification/native22.py) · [Independent audit](../clock_observer/labels22.py) · [Batch controls](../verification/throughput22.py)

The FIFO dates a buffered event at target x using evidence available at D = x + lag. The separate interval certificate accounts for all possible target ticks, even if the application submitted none. Neither path provides permission for a live action. Both assume the recorded host bracket covers the physical sampling instant and the station satisfies the rate and pairwise phase bounds. No independent placement or UTC truth enters the calculation.

The direct input also requires every positive bracket to begin strictly
after the most recent explicit revocation or stale reset. A delayed sample
from a prior era is refused, including when its low edge ties the reset.

## Reproduce the generated checks

Use an ordinary local account, Python 3.11 or later and a C++17 compiler. On Windows use a 64-bit Visual Studio developer shell with `cl.exe`. On Linux use `c++`. From `research/utc_quorum`, with a fresh absolute output path in an existing private directory, run

~~~powershell
python -B -W error -m unittest tests.test_label_native22 -v
python -B -W error -m verification.labels22 --simulate --output "$out/labels22-generated.json"
~~~

The builder checks the frozen plan and B14.18 arithmetic source, renames its entry point in temporary storage and compiles with warnings as errors. The generated run checks the FIFO and the all-tick certificates. It does not launch a timed batch. The driver returns 0 for generated success, 1 for a disagreement, 2 for a rejected invocation or execution failure and 3 for completed unqualified historical or timing work. Retain private evidence and failed attempts separately. Rollback consists of reverting these research additions. The builder removes its temporary image and makes no clock, radio, network or service changes.

## Signed endpoints and accounting

For an observed whole-microsecond word y, let u = x − H and v = x − L in 10 MHz ticks. H already includes the upper tick. Evaluate in integer picoseconds.

~~~text
low  = (y − 25) × 1,000,000 + u × (99,980 if u ≥ 0 else 100,020)
high = (y + 26) × 1,000,000 + v × (100,020 if v ≥ 0 else 99,980)
~~~

The 26 includes one bin and 25 µs of phase allowance. Distances use ordered unsigned subtraction. Eligible D is after Q and before L + 30,000,000, and lag is at most 30,000,000. Hence both absolute ages are at most 30,000,000 ticks. Each distance product is at most 3,000,600,000,000 ps. The checked signed integer from B14.18 holds 54 decimal digits. Even with a maximum uint64 word, the absolute endpoints and radius comparison require at most 26 digits. The word becomes a wide integer before any addition or scaling. An independent unsigned residue exists only for the batch checksum.

The lower winner is the maximum over all eligible records. The upper winner is the minimum. Exact ties go to the earliest input record. Negative width is a contradiction. Width at or above (2R − 1) × 1,000,000 ps fails the rounding guard, including equality. At R = 500 µs the limit is 999 µs.

For each supported epoch, the certificate moves through the eligibility boundaries Q + delay + 1 and L + 30,000,000, translated back by lag. It also stops at each active L or H inside that target slice. Between these cuts each candidate bound is affine. Keeping the same winning IDs and width class means satisfying a set of linear inequalities with the appropriate strict or inclusive ties. This set is an interval. If the last tick disagrees with the first, binary search finds the first change. The Python verifier reconstructs the boundaries independently and checks both extrema at both ends, including the losing candidates and exact reference intervals. This proves the claimed state throughout a piece without enumerating every tick. The proof assumes the eligibility and kink checks pass.

## FIFO and unavailable results

The replay feeder advances to each due time and presents only receipts with Q ≤ D to the consumer. Revocation at D closes the epoch immediately. Ordinary records can contribute only when Q + delay < D. Pending validation leaves prior eligible records usable. Each record expires individually at L + three seconds. An expiry gap or revocation clears the history. A later epoch cannot date an earlier target.

The retrospective certificate starts support at the first H clipped to the preceding epoch stop. If H precedes the first receipt, the certificate can call this time unverified. Before seeing that receipt the queue reports unsupported. Neither case gives credit. Once Q has arrived, unverified distinguishes a supported target with no currently eligible evidence. This is the only intentional distinction in startup classification.

A fixed ring stores target and ID. Due work goes first on a tie. A full ring immediately acknowledges the rejected ID on a separate channel. There is no overwrite, retry or reordering of accepted events. At session close all remaining D ≥ end receive tail status with no payload. The test transcript records actual emission order. To expose only one ordered stream, stop admission upstream when slots are exhausted, or reserve a bounded acknowledgement slot per admitted input and apply backpressure before that reserve runs out. Unbounded sorting of a rejection stream would invalidate the storage claim.

## Private wire contract

One request per process, ASCII decimal integers without signs or leading zeros, single spaces and a final LF. IDs are one-based in original input order. Use a zero observation payload with valid = 0 for revocation. Use valid = 1 for a positive observation. A positive record already expired at Q provides no support. Only emitted picosecond endpoints may be signed.

~~~text
L22 start end n lag delay radius capacity m
Q L H word valid                     (n rows)
x                                     (m rows)
~~~

The process accepts 1–10,000 strictly increasing in-session Q values, disjoint ordered positive brackets with start ≤ L ≤ H ≤ Q, and 0–100,000 nondecreasing in-session targets. The session is half-open. Lag and delay are 0–30,000,000 ticks. Radius is 1–1,000,000 µs. Capacity is 1–65,536. Require end ≤ INT64_MAX − max(lag, delay + 1) and L ≤ INT64_MAX − 30,000,000. There may be at most 16 unexpired simultaneous observations, pending validation included, and at most 200,000 emitted pieces. Excess observation history rejects the request instead of silently discarding constraints. The wrapper also limits input to 2,000,000 bytes and output to 80,000,000 bytes.

~~~text
P a b state first last lowID highID low(a) high(a) low(b−1) high(b−1)
E id x state low high
R id x
S accepted overload peak
~~~

P records cover [start,end) without holes. Each [a,b) has contiguous eligible IDs first through last. Inactive pieces have zero IDs and values. Active pieces include raw endpoints even for wide or contradictory intervals. E records carry nonzero data only when permitted by state ok. R records interleave with E as overload occurs. S counts every admitted slot, including tail, under accepted.

## Timed workload and memory interpretation

Replacing L22 with B22 and supplying at least one target selects a queue-only batch. The steady clock brackets the replay feeder, history updates, ring operations, projection, result counting and checksum. Parsing, input validation, allocation, text rendering and the all-tick certificate are outside that window. Results use

~~~text
B elapsed_ns accepted overload peak ok checksum slot_bytes fifo_bytes state_bytes
~~~

The checksum starts at zero. For each emitted result in actual order, fold ID, target, state code, low and high successively as (1,000,003 × accumulator + field) modulo 2⁶⁴. Codes 1 through 7 mean tail, unsupported, unverified, contradiction, wide, ok and overload. Only ok contributes endpoints. The checksum is a compact regression control. The untimed comparison checks individual records.

The 64-bit layout has 16 bytes per slot and 872 bytes of fixed queue state, including the configuration, slot pointer, 16 observation records, history and ring counters. Capacity 100 therefore uses 2,472 bytes of structural storage and capacity 128 uses 2,920. These totals exclude allocator overhead, stack temporaries, the input vectors, sink, transcript and Python audit. They do not measure process working set. Batch throughput excludes physical waiting, asynchronous scheduling, capture and downstream consumption. The represented deadlines are inputs to a replay. No measured batch proves a live delivery deadline.
