# B14.22A • Reader and authority protocol

[Experiment](EXPERIMENT-B14.22.md) · [Native reader](../verification/stream22.cpp) · [Pinned builder](../verification/authority_native22.py) · [Wire tests](../tests/test_authority_native22.py)

The reader samples an action, computes a private interval and checks whether that earlier calculation can be retained. Publication and authority are separate. A producer return leaves both the board and the notification worker alive. The worker can withdraw a grant without publishing a clock frame. This is a generated, single-process test. All threads still depend on the same process, scheduler and local counter.

## State and ordering

A session owns a fresh board domain. Every successful frame inherits its source era from the clock history, including expiry and reset handling. The input era is an assertion checked against that history. The reader uses only a validated ticket. A grant for the next era cannot authorize an old frame or change its fit.

The notifier is the only writer of one sequentially consistent atomic integer. Zero denies use. For era g starting at one, 2g grants use and 2g+1 seals the era. The notifier rejects a different domain or out-of-range token, retains the greater of its current state and each valid message, and records even duplicates and stale arrivals. This load and conditional store relies on a single writer. A second concurrent writer would need serialization or an atomic compare-and-exchange loop. This trusted script binds all input notices to this session at construction. It supplies neither message authentication nor restart-safe transport.

Both reader modes use the same [lease and private calculation](../verification/stream21.cpp). For every clock-validated ticket, they read authority between the return and validation marks, then again between the end and final marks. In guarded mode the first mismatch blocks projection. The second load still runs. Otherwise a clock or lease failure takes precedence over a final authority mismatch. In control mode both observations are logged and neither gates acceptance.

Because authority only advances, equal valid samples bracket the calculation without an intervening withdrawal on this channel. The board independently checks the original identity after the end mark. The lease remains exclusive and anchored to original receipt Q. There is no atomic snapshot of both channels at return. A withdrawn source whose notice is delayed or missing can still appear granted.

## Transcript reference

The executable reads a single ASCII request on standard input. Use canonical unsigned decimal integers separated by single spaces and finish each line with a newline. The dedicated `SELFTEST` request runs the previous controls plus both new adapter checks. Success returns `OK` and exit 0. Invalid input or worker failure returns exit 2 without a partial transcript.

- The header is `count base end speed readers period policy lease offset fault_id stage delay guarded packet_count`. The first twelve fields follow [B14.21A](../verification/stream21.cpp). Policy 0 selects shared access and 1 selects the five-slot pool. Guarded is 0 or 1.
- Each of the next `count` rows is `Q L H TSF SoC era`. Era is zero on revocation and stale rows. Check every row, including a suffix never reached by a stopped producer.
- Each of the last `packet_count` rows is `due_ns token`. Allow zero to 10,000 notices. Physical due times must be nondecreasing and strictly before the session horizon. Equal times preserve input order. Tokens range from 2 through twice the last source era plus one.

The transcript groups records by producer, notifier and reader. File order across groups does not establish execution order.

| Record | Meaning |
|---|---|
| P | Original publication marks for the actual published prefix only |
| X | Original fault fields. In stop stages 3 and 4 the last timestamp is sampled immediately after the publication function returns |
| N | One-based index, due, wake, before, after, received token, resulting token. Wake marks local receipt. Before and after bracket delivery processing, which may leave state unchanged |
| A | Original 17 fields followed by first authority sample, second sample and clock-validated candidate ID. If original validation failed, all three are zero. A positive candidate ID with two zero-valued samples means no grant was observed. Every refusal clears all six original result fields |
| F | Original per-reader count and stop mark |

Use physical nanoseconds for timing brackets. For a stop experiment, require the stop upper mark plus the physical clock ambiguity margin to precede both wake and before for the relevant delivered revocation. Report ambiguous order separately. An unreceived notice has no delivery time. Scheduled source changes and actual state transitions answer different questions.

## Effects and races

The deterministic probes change authority at each of the five sample boundaries, including after the final checks. They cover an old domain, replays, a grant ahead of the frame, a late prior revocation, recovery and an equal-data replacement. A deliberately unsafe last-arrival rule would reopen a sealed era.

1. **Private calculation.** A detected withdrawal through the second check causes a refusal with no interval.
2. **Queued work.** If the work would act on current authority, validate again when consuming it. A retained historical result supplies no continuing grant.
3. **Irreversible action.** A local counter in the test models a commit after a successful check. Withdrawal between the check and that simulated commit leaves a stale effect. Repeating the same check only moves this race. A live action needs a source guarantee through completion or a conditional commit that orders authorization, revocation and expiry with the effect.

Run `python -B -W error -m unittest tests.test_authority_native22 -v` from the UTC quorum directory with the C++17 compiler available. The tests use a temporary executable and generated requests. They establish software behavior under the tested interleavings. They do not measure physical revocation latency or authorize a station, clock or external operation.
