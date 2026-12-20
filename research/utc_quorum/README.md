# Windows clock observer and UTC quorum over Wi-Fi

How much of a measured time offset comes from Windows changing its own rate?
This directory contains two independent measurement paths and a retrospective
reader for the Qualcomm station clock. The Windows measurements explain local
clock movement. They cannot establish the accuracy of UTC or of an access point.

[Field findings](docs/FINDINGS.md) · [Windows observer](docs/LOCAL-CLOCK.md) · [Quorum specification](docs/SPEC.md) · [Operating procedures](docs/RUNBOOK.md) · [Campaign design](docs/NEXT-EXPERIMENT.md) · [Exact oracle](verification/oracle/README.md)

## Start offline

[B14.27A](docs/FINDINGS-B14.27A.md) tests a supplied finality claim against
the entire buffered observation span. [B14.27B](docs/FINDINGS-B14.27B.md)
reads the sealed P26 traces to calculate exact deadline and queue thresholds.
Use the [plan](docs/EXPERIMENT-B14.27.md), [method](docs/DESIGN-B14.27.md)
and [offline reproduction guide](docs/REPLAY-B14.27.md).

[B14.26A](docs/FINDINGS-B14.26A.md) tests the lifetime of selected station
evidence and reauthorization at the consumer. [B14.26B](docs/FINDINGS-B14.26B.md)
compares READY with one bounded scan at dispatch and identifies the first free
slot after an output stall. Start with the [plan](docs/EXPERIMENT-B14.26.md),
[design](docs/DESIGN-B14.26.md) and [replay guide](docs/REPLAY-B14.26.md).

[B14.25A](docs/FINDINGS-B14.25A.md) rechecks authority in a second consumer.
[B14.25B](docs/FINDINGS-B14.25B.md) tests a bounded wait for a tighter interval.
See the [plan](docs/EXPERIMENT-B14.25.md) and [replay guide](docs/REPLAY-B14.25.md).

[B14.24A](docs/FINDINGS-B14.24A.md) orders cancellation intent with a private
write. [B14.24B](docs/FINDINGS-B14.24B.md) compares waiting for a positive
observation with using only validated inputs. See the [delay calculation](docs/READINESS-B14.24B.md)
and [replay commands](docs/REPLAY-B14.24.md).

[B14.23A](docs/FINDINGS-B14.23A.md) orders a reversible transaction with withdrawal.
[B14.23B](docs/FINDINGS-B14.23B.md) measures paced delivery and compares evidence
cutoffs with the [original deadline](docs/PROTOCOL-B14.22B.md).
Use the [offline reproduction guide](docs/REPLAY-B14.23.md).

[B14.22A](docs/FINDINGS-B14.22A.md) separates clock publication from authority.
[B14.22B](docs/FINDINGS-B14.22B.md) tests a native buffered station clock and
the sensitivity of withheld observations. Use the [offline checks](docs/REPLAY-B14.22.md).

[B14.21A](docs/FINDINGS-B14.21A.md) tests expiry when the producer stalls or exits.
[B14.21B](docs/FINDINGS-B14.21B.md) computes guarded station labels and minimum
common reporting delays. Start with the [offline checks](docs/REPLAY-B14.21.md).

[B14.20A](docs/FINDINGS-B14.20A.md) tests three independent clock readers.
[B14.20B](docs/FINDINGS-B14.20B.md) tests station correction evidence, rate
ambiguity and delayed event labels. See the [offline procedure](docs/REPLAY-B14.20.md).

[B14.19A](docs/FINDINGS-B14.19A.md) traces native publication through
the reader's last check, including competing access and stale tickets.
[B14.19B](docs/FINDINGS-B14.19B.md) compares Windows socket options and
tests the placement needed at 2 Hz. Use the [offline replay guide](docs/REPLAY-B14.19.md).

[B14.18A](docs/FINDINGS-B14.18A.md) measures the native station fit and
compares a separate delayed consumer. [B14.18B](docs/FINDINGS-B14.18B.md)
tests independent timing evidence and four local UDP controls. The
[reproduction guide](docs/REPLAY-B14.18.md) separates saved and generated
checks from live client activation.

[B14.17A](docs/FINDINGS-B14.17A.md) compares recent station observations
with individual expiry and proves a conditional limit on a causal clock.
[B14.17B](docs/FINDINGS-B14.17B.md) tests packet association and timestamp
buffers using an injected native client and a separately logged peer.
See the [plan](docs/EXPERIMENT-B14.17.md) and [replay](docs/ANCHORS-B14.17A.md#reproduction).

The [B1 implementation plan](docs/EXPERIMENT-B1.md) fixes the workloads,
cadences, joint evidence checks and follow-up rule. See the
[B1 runbook](docs/LOCAL-CLOCK.md#experiment-b1) for the read-only preflight,
paired replay and synthetic four-channel rehearsal.

The [B2 plan](docs/EXPERIMENT-B2.md) compares separate native 4 Hz and
10 Hz recordings under alternating workloads. The [native recording and
replay procedure](docs/LOCAL-CLOCK.md#experiment-b2) describes a bounded,
opt-in CPU workload. Neither the unit suite nor the synthetic rehearsal
launches this field experiment.

The [B3 protocol](docs/EXPERIMENT-B3.md) adds a separate stream of Windows
rate queries during the 4 Hz observer's waits. It compares availability-time
estimates, reconstructs several rate changes jointly, and tests the fit
against withheld clock values. See the [B3 procedure](docs/LOCAL-CLOCK.md#experiment-b3)
for evidence requirements, replay and independent verification.

The [B4 protocol](docs/EXPERIMENT-B4.md) compares the cost of the standard
wall reader with five optional adjustment-query policies, including a
causal adaptive schedule. The [cost procedure](docs/LOCAL-CLOCK.md#experiment-b4)
separates opt-in Windows collection, private replay, independent checks
and development-data simulations. No policy changes the default.

The [B5 protocol](docs/EXPERIMENT-B5.md) asks when another adjustment
query is needed to stay within a conditional 5 µs local allowance. It
compares that schedule with B4 adaptive and fixed 5 ms polling over full
minutes. See the [B5 procedure](docs/LOCAL-CLOCK.md#experiment-b5) for
private replay, the independent audit and an optional reference check.

The [B6 placement experiment](docs/EXPERIMENT-B6.md) compares the
narrowest read and a seven-read intersection at each end of a prediction.
An eighth read stays outside both estimators. The [B6 runbook](docs/LOCAL-CLOCK.md#experiment-b6)
also describes the segment consistency check and separate reference inputs.

The [B7 read-order experiment](docs/EXPERIMENT-B7.md) preassigns the
scoring read and spacing in separate target groups. It includes a bounded
passive Windows power reader and an external-reference resolution test.
See the [B7 runbook](docs/LOCAL-CLOCK.md#experiment-b7) for the two
collection modes, offline checks and calibration requirements.

The [B8 experiment](docs/EXPERIMENT-B8.md) compares Python and native
Windows bursts with zero, one or two preliminary reads, counter-only
controls and delays. It pairs a longer independent passive observation
with the controlled series. The [B8 procedure](docs/LOCAL-CLOCK.md#experiment-b8)
covers replay, the optional live build and two different uncertainty budgets.

The [B9 trial](docs/EXPERIMENT-B9.md) follows a timestamp through selection
and application use. Read the [consumer and Wi-Fi results](docs/FINDINGS-B9.md)
and the [B9 procedure](docs/LOCAL-CLOCK.md#experiment-b9) for separate
latency, throughput, station and network evidence.

The [B10 experiment](docs/EXPERIMENT-B10.md) times the complete Windows
model update, inverts station event timestamps on retained data, and
compares retrospective and delivery-time network budgets. See the
[results](docs/FINDINGS-B10.md) and [procedure](docs/LOCAL-CLOCK.md#experiment-b10).

The [B11 study](docs/EXPERIMENT-B11.md) separates forecast lookup from
telemetry refresh and tests a transition model, deadline-based station
decisions and event-time network bounds. See the [caller amendment](docs/EXPERIMENT-B11-RETURN.md),
[measurements](docs/FINDINGS-B11.md), [W32Time review](docs/CLOCK-OWNERSHIP.md)
and [runbook](docs/LOCAL-CLOCK.md#experiment-b11).

The [B12 application clock](docs/EXPERIMENT-B12.md) estimates time from
counter and server observations alone. Its [results](docs/FINDINGS-B12.md)
separate real caller cost, the recorded Wi-Fi pilot and simulated controller
comparisons. See [the runbook](docs/LOCAL-CLOCK.md#experiment-b12) and
[independent reference example](docs/WITNESS-B12.md) for replay and limits.

The [B13.1 native reader](docs/EXPERIMENT-B13.1.md) accelerates projection
and validation on the existing Python board. Read the [range amendment](docs/EXPERIMENT-B13.1-RANGE.md),
[timing results](docs/FINDINGS-B13.1.md) and [build and replay instructions](docs/LOCAL-CLOCK.md#experiment-b131).
The optional build uses matching Windows CPython headers and MSVC.

The [B13.2 study](docs/EXPERIMENT-B13.2.md) measures relative clock stability,
power and load boundaries, and the range of rates compatible with one
starting time. See [results](docs/FINDINGS-B13.2.md) and the
[offline procedure](docs/LOCAL-CLOCK.md#experiment-b132).

The [B13.3 study](docs/EXPERIMENT-B13.3.md) adds a wired PPS reference
reader, a local-only three-period trial and a separate synthetic rehearsal.
Read the [results](docs/FINDINGS-B13.3.md) and [private intake procedure](docs/REFERENCE-B13.3.md)
before interpreting a rate score or configuring a lab.

The [B14.1 equipment guide](docs/HARDWARE-B14.1.md) compares three physical
reference paths. The [technical plan](docs/EXPERIMENT-B14.1.md) and
[results](docs/FINDINGS-B14.1.md) distinguish installed driver packages,
available hardware and simulated uncertainty budgets. Procurement is on hold.

The [B14.2 residual study](docs/EXPERIMENT-B14.2.md) compares forecasts
made before an event with reconstructions using later adjustment returns.
The [results](docs/FINDINGS-B14.2.md) retain the current clock policy.
See the [offline procedure](docs/RESIDUAL-B14.2.md) for the incomplete
station cohort, exit meanings and exact comparison rules.

The [B14.3 SoC study](docs/EXPERIMENT-B14.3.md) checks whether the
Qualcomm SoC timer can narrow the station clock intervals. Read the
[findings](docs/FINDINGS-B14.3.md) and [offline procedure](docs/SOC-B14.3.md)
for the difference between whole-hour fitting and prior calibration.

The [B14.4A Windows study](docs/EXPERIMENT-B14.4A.md) tests residual
persistence and exponential decay against six reserved B9 periods.
Read the [decision](docs/FINDINGS-B14.4A.md) and the
[replay guide](docs/PERSISTENCE-B14.4A.md) for the model selection rules.

The [B14.4B capture study](docs/EXPERIMENT-B14.4B.md) separates changes
in delivery delay from the physical capture instant. See the
[findings](docs/FINDINGS-B14.4B.md), [procedure](docs/PHASE-B14.4B.md)
and [sampling limit](docs/PHASE-BOUND-B14.4B.md).

The [B14.5 cadence study](docs/EXPERIMENT-B14.5.md) tests whether faster
sampling or a different rate allowance could support a 100 µs station clock.
See the [findings](docs/FINDINGS-B14.5.md), [offline procedure](docs/CADENCE-B14.5.md)
and [interpolation control](docs/INTERPOLATION-B14.5.md).

The [B14.6A capture identity study](docs/EXPERIMENT-B14.6A.md) separates
report association, hardware freshness and TSF-to-SoC skew. Read the
[findings](docs/FINDINGS-B14.6A.md), [evidence checklist](docs/IDENTITY-B14.6A.md)
and [additional controls](docs/IDENTITY-CONTROLS-B14.6A.md).

The [B14.6B delivery study](docs/EXPERIMENT-B14.6B.md) locates the long
delays and tests what faster delivery could recover. See the
[findings](docs/FINDINGS-B14.6B.md), [offline procedure](docs/DELIVERY-B14.6B.md)
and [coverage ceiling](docs/DELIVERY-CEILING-B14.6B.md).

The [B14.7 native handoff](docs/EXPERIMENT-B14.7.md) joins copied station
events offline and tests identity, delivery and revocation. See the
[findings](docs/FINDINGS-B14.7.md), [build and replay guide](docs/HANDOFF-B14.7.md)
and [quiet-period test](docs/QUIET-B14.7.md).

The [B14.8A clock study](docs/EXPERIMENT-B14.8A.md) checks the source and
clock units behind the diagnostic words. See the [findings](docs/FINDINGS-B14.8A.md),
[clock map and offline replay](docs/CLOCKS-B14.8A.md) and
[physical verification protocol](docs/VERIFICATION-B14.8A.md).
The shared sampling edge remains unverified.

The [B14.8B notification experiment](docs/EXPERIMENT-B14.8B.md) compares
streamed delivery, two blocked workers and an already-signaled local event.
See the [findings](docs/FINDINGS-B14.8B.md) and [runbook](docs/NOTIFICATION-B14.8B.md).

[B14.9A](docs/FINDINGS-B14.9A.md) tests the timing of unassigned reports
against independent scan markers and reconstructs two possible clock
histories. See the [plan](docs/EXPERIMENT-B14.9A.md), [offline replay](docs/SOURCES-B14.9A.md)
and [evidence requirements](docs/OBSERVABLES-B14.9A.md).

[B14.10A](docs/FINDINGS-B14.10A.md) projects scan-era clock rates and
phases and checks a native receipt-order warning against Python. See the
[plan](docs/EXPERIMENT-B14.10A.md), [replay](docs/TRANSITIONS-B14.10A.md)
and [source and mapping requirements](docs/DISCRIMINATION-B14.10A.md).

[B14.11A](docs/FINDINGS-B14.11A.md) tests when a partial warning is possible,
decomposes the delivery path and projects delayed observations to current
station time. See the [plan](docs/EXPERIMENT-B14.11A.md), [replay](docs/AVAILABILITY-B14.11A.md)
and [producer evidence requirements](docs/PRODUCER-B14.11A.md).

[B14.12A](docs/FINDINGS-B14.12A.md) tests how much a second counter can
constrain station time through [joint replay](docs/JOINT-B14.12A.md).
The [design decision](docs/DIRECTION-B14.12A.md) separates independent
placement from the evidence needed to project through the next gap.

[B14.13A](docs/FINDINGS-B14.13A.md) checks which correction models fail
and when a delayed device event can have a tighter interval. See the
[mathematics and replay](docs/CORRECTIONS-B14.13A.md) and
[independent reference design](docs/REFERENCE-B14.13A.md).

[B14.14A](docs/FINDINGS-B14.14A.md) reconstructs four timing reversals,
tests conditional placement by host state and specifies a generated
[ordered read experiment](docs/PRODUCER-B14.14A.md). See the
[proof and offline replay](docs/FORENSICS-B14.14A.md).

[B14.15A](docs/FINDINGS-B14.15A.md) tests when a reported SoC endpoint
can tighten placement bounds. See the [producer audit](docs/PRODUCER-B14.15A.md)
and [transfer equations and replay](docs/ORDERED-B14.15A.md). No ordered
triple or independent event tie has been established on the target.

[B14.16A](docs/FINDINGS-B14.16A.md) evaluates station progression,
unobserved motion and [conditional clock budgets](docs/PROGRESSION-B14.16A.md).
[B14.16B](docs/FINDINGS-B14.16B.md) separates the Windows UDP socket
path from packet timestamp provenance. The [offline controls](docs/WINSOCK-NATIVE-B14.16B.md)
require no network. The separate one-shot experiment has concluded.

Use Windows and Python 3.11 or later. No additional packages, administrator
rights, time server access or radio hardware are required for offline
Python checks. B8 through B11 live collection and the optional native ABI tests
also use a matching installed MSVC developer toolchain.
From the repository root run

```powershell
Set-Location research/utc_quorum
python -m compileall -q .
python -B -W error -m unittest discover -s tests -t . -q
```

Root test discovery also runs this suite and the pinned synthetic rehearsal
in isolated Windows subprocesses.
The nested tests use their own package imports. A full Git history containing
`cd97c0d700888ce8cf925648c11ed54ba338537a` is required for station replay
and the pinned rehearsal.
The station reader verifies the digest of 16 upstream source files before import.

## Measurement boundaries

* `clock_observer.capture` records local QPC brackets, precise Windows time,
  adjustment availability, power and CPU observations. `clock_observer.model`
  predicts cumulative Windows movement from the preceding adjustment. The
  [local runbook](docs/LOCAL-CLOCK.md) explains expiry and discontinuities.
* `probe.py` is a **live network client** unless invoked for replay. Review
  service permissions and pacing before any request. The historical fast
  roster is on hold. `analyze.py` and `compare.py` operate on files. The
  `utc_quorum` package selects independent representatives and transports
  each causal endpoint from its own time. The observer never casts a vote.
* `clock_observer.joint` compares four series at the same QPC coordinate.
  Its station input comes from the [persistent sampler](../tsf/README.md).
  Comparison starts no sampler. Each producer retains its own uncertainty,
  time of availability and operating controls.
* An ordinary replay exit 0 can be exploratory. A campaign requires
  `--campaign`, a predeclared matching profile and manifest digest, exit 0
  and `campaign_pass=true`. The current system-clock profile does not
  qualify a QPC campaign.

Use new private directories for each run. Keep raw files, clocks, radio and
network identifiers, profiles with endpoint details and results outside Git.
Retain the matching source bytes with every private recording. For rollback
stop the foreground observer and keep incomplete folders separate. Removing
the research module, its test entry and index link requires no OS rollback.
