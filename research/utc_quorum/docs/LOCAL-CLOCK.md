# Windows adjustment and station TSF observer

**Schema `wht/local-adjustment-v1` · comparison `wht/qpc-comparison-v1` · exploratory only.**

The observer records how Windows wall time moves relative to the Windows
performance counter (QPC). A separate offline reader can align observations
with the existing Qualcomm persistent sampler and the independent NTP
quorum. A run can be useful with the network disconnected.

Run from the `research/utc_quorum` root on Windows with Python 3.11 or later. The
observer needs no elevation or third-party modules. It never starts the
other producers, sends a time request, changes power policy, adjusts the OS
clock, controls ETW, or issues a device command. Existing analysis and
capture entry points do not import this package.

## Local use

Use a new output directory for each run. For example, a six-minute
observation of the existing desktop workload is:

```powershell
python -B -m clock_observer.capture capture runs/local-001 --seconds 360 --label ambient
python -B -m clock_observer.capture replay runs/local-001
```

The label describes the intended condition. It does not generate load.
Options include `--label ambient|idle|loaded|transition`, `--seconds`
(1–86,400), `--period-ms` (default 250, at least 25 and strictly below
the one-second freshness limit), and `--reads` (1–32, default seven).
The maximum is 150,001 scheduled points. Choose the duration and spacing
accordingly. Interrupted runs lack a usable completion record. Preserve
them separately. Replay issues no clock or device queries for sample data.

Each run has three files. Keep these private because the counter readings,
precise wall times and session metadata can correlate activity.

| File | Contents |
|---|---|
| `plan.json` | Schema, random recording ID, creation time, QPC frequency, policy, schedule, condition, watched producer kinds and source digests |
| `observations.jsonl` | Every slot actually observed. Each row has the source readings, derived local result and any newly witnessed start markers |
| `complete.json` | QPC start and end, source and observation bindings, marker evidence, scheduled and missed slots, coverage, reset reasons and residual summary |

Replay checks the source hashes, file hashes, timestamps, slots, prediction
fields and summary. Keep the matching source bytes with archived evidence.
No signing or authentication of a fabricated set is implied. A successful
process exit means the diagnostic ran. It cannot qualify a campaign.

## How to read the local clock

The collector preserves every QPC-before, precise system time, QPC-after
triple in `observation.reads` as integer nanoseconds. QPC coordinates use
the same absolute tick-to-nanosecond conversion as the NTP probe. It picks
the narrowest triple, keeping the first tie. `q2` is **twice** its midpoint,
so half-nanoseconds survive. `begin` and `available` bracket the adjustment
query, in QPC nanoseconds. They refer to reading the adjustment, not the
unknown instant when a change took effect.

[GetSystemTimeAdjustmentPrecise](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimeadjustmentprecise)
returns the adjusted update frequency A, nominal frequency I and disabled
flag. The empirical relationship tested on this Surface is:

```text
f_i           = I_i / A_i
observed[k]   = (wall[k] - wall[0]) - (q[k] - q[0])
predicted[k]  = sum((f_i - 1) * (q[i+1] - q[i])) for i < k
residual[k]   = observed[k] - predicted[k]
```

The model consumes only the previous available adjustment for an interval.
It never fits to the wall observations it predicts. It starts each epoch
from zero. Call `Model.predict(q_ns)` on the current state to extrapolate
only as far as its expiry. Before availability, after expiry and for an
invalid reading it returns `None`. Local outputs ending in `_fs` are signed
integer femtoseconds for arithmetic precision. Divide by 1,000,000,000 for µs.
They do not describe physical resolution.

For bracket half-width h at each sample, the exact linear sensitivity of
the residual at k is bounded by:

```text
f_0 h_0 + sum(abs(f_i - f_(i-1)) h_i) for 0 < i < k, plus f_(k-1) h_k
```

Interior readings occur in adjacent intervals, so their shared coefficient
is a difference. The implementation uses exact ratios per term, carries
outward-rounded lower and upper accumulators and rounds width contributions
up. `low_fs` and `high_fs` enclose the residual at that reading under the
chosen brackets and sampled ratios. They do not bound hidden update times,
wall-clock quantization, UTC error or step timing. The median and maximum
residual summary excludes anchors and invalid samples and keeps their counts.

## Epochs and failure handling

| Observation | Action |
|---|---|
| API error, disabled adjustment, zero frequency, unknown power state, read bracket over 250 µs or adjustment at least 1 s late | Mark invalid, discard prior state, require a fresh anchor |
| Missed scheduled slot, gap exceeding 1 s or overlapping availability | Start a new epoch without predicting across the gap |
| Wall time went backward, or the one-interval change departs from the prediction by over 5 ms beyond the bracket allowance | Preserve the signed discontinuity in `break_ns` and re-anchor |
| AC/battery change or over 100 ms disagreement between QPC elapsed time and awake elapsed time | Re-anchor. This is a continuity warning, not proof of a particular transition |
| Counter reversal between samples | Model resets. Inconsistent schedules or a reversed timeline cannot be combined |
| Invalid evidence, manifest changed, ambiguous producer or existing output | Refuse. Inspect the inputs without replacing them |

These are diagnostic policy choices. They are not calibration results.
[Unbiased interrupt time](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryunbiasedinterrupttimeprecise)
excludes sleep. [GetSystemTimes](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getsystemtimes)
supplies coarse system utilization between observations. CPU values are
per mille and can be null. The observer does not force transitions.

## Combined experiment

The companion uses the existing producers' evidence contracts. It watches
for new files during the local run. It cannot confer permission to operate
the sampler or to query a time service. Maintain the existing quarantine,
time-server permissions, lifecycle controls and approval requirements.
Historical captures cannot be made concurrent by matching timestamps.

1. Choose one local wall observer and one run per other producer on the
   same Windows host and boot. Use existing dedicated watch directories.
   The NTP directory is where the probe writes its run files. For TSF,
   choose a condition, its parent or its grandparent. Only one new
   `sampler-session-start.json` may appear. The observer ignores pre-existing
   markers and refuses ambiguous new ones.
2. Start the local observer first. Allow setup and shutdown time on both
   sides. The following command starts only the clock observer.

```powershell
python -B -m clock_observer.capture capture runs/local-joint-001 --seconds 4200 --watch-ntp runs --watch-tsf "<dedicated existing TSF parent>"
```

3. Only under separate applicable authorization, run the approved
   persistent sampler and network probe using their normal procedures.
   Finish both inside the local session. Avoid moving files between hosts
   or copying an old start marker into the watch directories. The observer
   records only each new marker's SHA-256 and detection time. The producer
   intervals must overlap, their frequencies must agree, and the same
   start bytes must still be present at replay.
4. After the producers close, inspect independently or compare offline.
   Use a trusted local Git checkout containing `wifi-hardware-time` commit
   `cd97c0d700888ce8cf925648c11ed54ba338537a`. The reader obtains 16
   allowlisted source files from this local Git object with lazy fetch
   disabled, verifies their combined digest before import, and drops the
   temporary copy after evaluation. It does not run a live sampler.

```powershell
python -B -m clock_observer.joint station --wht "<local wifi-hardware-time>" --tsf "<completed condition>"
python -B -m clock_observer.joint network --ntp "runs/<id>.jsonl" --window 60
python -B -m clock_observer.joint join --local runs/local-joint-001 --wht "<local wifi-hardware-time>" --tsf "<completed condition>" --ntp "runs/<id>.jsonl" --window 60 --output "results/<id>.joint.json"
```

Use a fresh file for the output under an existing directory. Select the
window width before collection. The reader refuses a frequency mismatch,
an unwitnessed or unrelated session, incomplete or lossy sampler evidence,
unresolved TSF continuity, missing delivery receipts or a malformed bundle.
Hashes and live detection guard against accidental cross-run matches.
They do not attest to hardware or protect against intentional forgery.

### What the comparison means

The comparison preserves one row per complete network window, including
declined, acquiring, stale or partly covered windows. Use `joint` and
`unavailable` per row. `post_acquisition_joint` excludes acquisition.
Every row refers to the network window midpoint on QPC.

1. `local.observed_interpolated_fs` gives the change in wall-minus-QPC
   since the epoch anchor, interpolated between adjacent measurements.
   `observed_available_ns` names the later observation. This is retrospective.
2. `local.predicted_fs` integrates the preceding adjustment. The row retains
   the prior availability time, selected slots and both endpoint residual
   ranges. No guarantee about unobserved steps inside the interval is made.
3. `station.low_ns` and `high_ns` are outward-rounded station TSF minus
   QPC. The pinned v3 settlement uses a 200 ppm rate prior, 25 µs jump
   allowance and ten-second intersection span. It requires a sample on
   each side, a contiguous bracket, and at most three seconds for bracketing
   and delivery. The cutoff includes the delay receipt, controller receipt
   and at least one tick after the report. `available_ns` is the settlement
   cutoff, not the radio sampling instant. An off-grid midpoint is withheld.
4. `network.estimate_ns` and the two absolute endpoint offsets are UTC minus
   QPC from the production evaluator. Its call receives network evidence
   alone. Local or TSF failures can invalidate a comparison row but cannot
   select voters, shift the estimate, widen or shrink its endpoints, or
   change the campaign verdict. Analysis uses the complete recording and
   makes no live publication-time claim.

Do not compare absolute origins of unrelated clocks. Compare changes on
the same grid within a continuous epoch. A shared, changing path bias
remains indistinguishable from a change in the network-derived clock.
Conditional station TSF is not an independent UTC or AP reference.

## Experiment B1

The [frozen design](EXPERIMENT-B1.md) fixes the observation protocol and
decision rule. Run the commands from `research/utc_quorum`. A full-history
checkout is needed for the two commands that inspect the pinned source.
Ordinary user permissions suffice.

### Check acquisition holds

```powershell
python -B -m clock_observer.preflight --state-root "<owner of acquisition artifacts>" --wht ../..
```

Point `--state-root` at the actual acquisition repository containing
`artifacts/`. The command reads marker status, checks administrator access,
samples Windows once and verifies the offline source pin. It emits no
marker payload, device IDs or absolute observation times. A passive marker
can outlive its owner. Its presence does not establish a running process.
An empty or separate checkout cannot establish release. A successful
inspection exits 3 because authorization remains outside this tool. API
setup or Git verification failure exits 2. Never remove markers to rerun.

### Rehearse four series without hardware

```powershell
python -B -W error -m verification.rehearse --wht ../..
```

The fixture uses a synthetic local source, fabricated NTP exchanges and
synthetic screened station samples. The local writer, NTP evidence loader,
quorum and pinned station settlement are real. The rehearsal begins after
station screening. It cannot test firmware, ETW, device identity or
delivery from real hardware. Expect eight joint windows, three after
initial acquisition and two usable changes. Exit 1 indicates a failed
control. Exit 2 indicates an input or setup error.

The `join` output now also carries `changes`, schema `wht/qpc-changes-v1`.
There is one entry per window. The first has no predecessor. Each later
entry compares only its predecessor and lists refusal reasons instead of
numbers when unsupported. Require regular grid spacing, both windows
joint, one continuous local epoch and contiguous station sequences with
no inter-sample gap over three seconds across the supporting brackets.
Both initial acquisition and reacquisition withhold the change. The
older `post_acquisition_joint` count excludes only initial acquisition.

Windows values are changes in fs. Each station and network change interval
is in ns. Subtract the earlier high from the later low, then the earlier
low from the later high. Preserve the network point change separately.
Read the original rows for availability and the two endpoint brackets.
No interpolation or hidden rate-update guarantee is implied. Use
`changes.usable` to count comparable pairs even if `join` exits 0.

### Score the two local recordings

Record the two arms under the [B1 protocol](EXPERIMENT-B1.md) and use
fresh private result paths. The first command can also take a single run
without `--loaded`. Omit `--arm` for the single-run verification.

The field worker was one ordinary-priority Python process. It repeatedly
hashed a 64 KiB zero buffer with SHA-256 in batches of 512, checking AC,
the stop signal and a 490 s deadline between batches. The parent waited
for a worker-ready signal and stopped it in the capture cleanup path.
Record worker CPU time, elapsed time and exit reason outside the clock
trace. No radio or network load is involved.

```powershell
python -B -m clock_observer.cadence runs/b1-desktop --loaded runs/b1-loaded --output results/b1-pair.json
python -I -B verification/verify_cadence.py runs/b1-desktop results/b1-pair.json --arm desktop
python -I -B verification/verify_cadence.py runs/b1-loaded results/b1-pair.json --arm loaded
```

Only native 25 ms, seven-read v1 recordings with the default policy can
enter this comparison. Report each one-second block even if excluded.
For each retained cadence, read `groups.all`, `groups.changed` and
`groups.unchanged`. A change means at least two different frequency ratios
occur in the 41 native observations including the final endpoint. The
comparison uses identical endpoints for all four rates. The last rate
cannot predict its own preceding interval. `rounded_vs_4hz` counts
comparisons of the stored fixed-point residuals. Even when the rate stays
constant, rounding a different number of terms can separate those scores
by a few femtoseconds. Keep these counts for auditing the primary method.

Two **supplementary** comparisons were added after inspecting the desktop
arm. They do not enter the predeclared selection rule. `midpoint_vs_4hz`
compares the exact rational residual magnitudes. `bracket_vs_4hz` uses the
same possible read instant in both predictions. For 4 Hz residual A and
candidate B, evaluate the two affine forms A−B and A+B on every shared
native read bracket using the combined coefficients. Their product has
the sign of A²−B². Fixed equal signs imply the candidate has a smaller
absolute residual for every placement. Fixed opposite signs imply a
larger residual. An identically zero factor proves equality. The remaining
cases are unresolved. This accounts only for read placement under the
sampled model, with no confidence level or absolute accuracy guarantee.

A paired report requires sequential desktop and loaded observations on
one QPC scale. The rule checks duration, AC and coverage. It cannot
authenticate the workload, so verify the worker lifetime and exit status
separately. The output never changes the default. Exit 0 can mean that
no faster cadence met the rule. Exit 3 indicates insufficient evidence.
An existing output or a refused recording yields exit 2.

The independent verifier uses exact fractions to compute the extremes of
the linear residual in the read brackets. It checks every matched score,
the overall rank statistics and input hashes. It relies on production
replay for epoch validity and exclusions. Exit 0 means verified, 1 means
a discrepancy, 2 indicates invalid inputs and 3 means no matched score.

## Experiment B2

The [frozen native cadence protocol](EXPERIMENT-B2.md) uses eight
adjacent pairs of 60 s observations, with two starting orders in each
workload. A desktop pair alternates with a loaded pair. In each loaded
pair one child process hashes memory while the parent records both
cadences. The worker checks AC, its parent and its own 135 s deadline.
Neither process invokes the radio or network producers. Approval for
a hardware session is a separate decision.

### Capture only on an intended Windows host

Use Windows, Python 3.11 or later, AC power and ordinary user permissions.
Run from `research/utc_quorum`. Reserve 16 minutes plus setup and cleanup.
Use a fresh directory in a private existing parent. The runner writes a
source-bound plan before sampling. It requires `--execute` and never
resumes a partial experiment. The planned workload occupies approximately
one logical processor for eight minutes in total.

```powershell
python -B -m verification.native_trial --execute --output runs/b2-001
```

The trial folder holds `trial.json`, eight numbered pair directories and
`complete.json`. Each pair contains its receipt, a `4hz` recording and a
`10hz` recording. A receipt includes separate counter brackets around the
capture calls and process CPU observations. A worker has its own counters,
CPU time, batch count and stop reason. An interrupted, incomplete or
altered trial cannot produce a full native comparison. Preserve the
matching source and the exact B2 plan with the original recordings.

### Replay without acquisition

Use an existing private output parent and a fresh file.

```powershell
python -B -m clock_observer.native runs/b2-001 --output results/b2-001.json
python -B -m verification.verify_native runs/b2-001 results/b2-001.json
```

The report retains per-second errors, slot exclusions, all eight pair
differences, workload totals and the decision. A negative `p95_delta_fs`
means the 10 Hz midpoint statistic is smaller. Divide fs by 1,000,000,000
to obtain microseconds. `p95_range_fs` varies the positions inside the
recorded read brackets. An unresolved order is possible even when both
midpoint scores appear precise. The two native recordings do not share
endpoints. Never apply the shared-read calculation from B1 to them.

The independent check recomputes admitted block errors, exact fractional
extremes, ranks and decisions from the private observations. Run it after
the primary verifier, which handles receipt validation and exclusions.
CPU durations cover the capture function, including disk output. A zero
process CPU increment can occur on a coarse accounting clock. Report
such zeros as recorded and do not infer a free measurement.

For B2, exit 0 means a complete operation, including a usable result that
fails the hypothesis. Exit 1 indicates an independent verification
discrepancy. Exit 2 indicates a rejected input, setup or storage error.
Exit 3 indicates an interrupted or held workload or insufficient coverage.
Stop the foreground runner with Ctrl+C. The supervisor cleans up its own
worker. Keep failed evidence separate. No system setting needs restoration.

### Explore the exceptional second

After the native report passes both checks, use the same two private
inputs for an optional offline calculation.

```powershell
python -B -m verification.transition runs/b2-001 results/b2-001.json
```

The script examines admitted seconds whose residual interval excludes
zero. For a single observed rate change it tests two constant slopes
with a continuous clock against every wall read in the second. It
checks the switch against group membership and constructs feasible
placements at both extrema. It repeats the calculation with an added
±100 ns per wall value as a sensitivity check. The reported lead is
relative to availability of the new value. The range depends on this
model. It cannot identify a Windows event or the actual adjustment time.

This supplementary calculation trusts the previously verified report
for exclusions and scores. It does not revise either B2 decision.
Exit 0 means the check ran, including a model that does not fit. Exit 2
means invalid input and exit 3 means no admitted seconds.

## Experiment B3

The [frozen B3.1 plan](EXPERIMENT-B3.md) specifies the order and the
decision. Run from `research/utc_quorum` with standard-library Python
3.11 or later. Only the first command below observes the host and starts
deliberate CPU work. It needs an intended Windows host on AC, normal user
rights, a new destination, and about ten minutes. No network or device
requests are made. Keep the observer sources and plan with private data.

```powershell
python -B -m verification.transition_trial --execute --output runs/b3-001
python -B -m clock_observer.transitions runs/b3-001 --output results/b3-001.json
python -B -m verification.verify_transitions runs/b3-001 results/b3-001.json
```

Create private parent directories first. Eight sessions alternate between
ordinary desktop use and one supervised worker. A 20 s preconditioning
wait precedes four sessions. The B2 worker checks AC and its parent and
has its own 135 s deadline. Each 60 s recording holds 241 scheduled wall
groups and an extra query log. The observer targets roughly 5 ms between
additional queries. Wall groups take priority. There is no catch-up burst.
The trial and per-recording receipts bind the source, timing, workload,
native outputs and the sidecar. Evidence is unsigned. Protect the private
folder from modification.

### Read the comparison

* `runs[].blocks` holds one entry per scheduled second, including any
  exclusion reason. The v1 midpoint reference is retained. The two new
  estimates integrate from the same initial wall anchor, initialized
  once its first rate returns. Later updates take effect in the calculation
  at query return only. Future readings can invalidate an observation
  for scoring but cannot improve its earlier estimate. This is a replay
  of information available through the target time.
* `workloads` contains the paired p95 and peak errors. Divide integer fs
  by one million for ns. `sufficient` requires coverage and `met` requires
  the predeclared improvements in both workloads. `halves` compares the
  two 30 s intervals in a continuous recording. Do not equate this with
  starting two processes or changing cadence.
* `runs[].spans` fits each ten-second history separately. Equal sparse
  ratios share one intercept. A switch must connect lines continuously
  in the allowed gap. Prefix and suffix intervals propagate constraints
  from neighboring segments. A projected interval is the set of possible
  times for that edge, conditional on the other assumptions. Separate
  marginal extremes need not occur simultaneously. `lag_ns` counts time
  before the new sparse return, rounded outward.
* `witness` compares the projection with the extra query stream only
  after fitting. Additional rate reversals, guards that disagree,
  query gaps and invalid values remain visible. An overlap is compatibility
  between two observations of the same Windows mechanism. Neither stream
  gives an independently observed effective time.
* `held_out` tests a second fit omitting the wall values at every
  half-second group. Their QPC brackets and rates remain available.
  Each group is checked separately against the common training solution.
  Counts for missing spans and infeasible fits stay separate. The 100 ns
  tolerance is a sensitivity check. Neither fit feeds the causal estimates.

The independent verifier uses difference constraints in absolute time
and an all-pairs shortest-path algorithm. It recomputes causal values by
summing changes over the remaining horizon, checks switch projections
and query brackets, held-out wall checks and the workload decision.
Native evidence admission belongs to the primary reader. Exit 0 means
completed, including a negative finding. Exit 1 is a verification
mismatch, 2 is invalid input or an operational failure and 3 means a
hold or insufficient coverage. Stop the foreground trial with Ctrl+C,
preserve partial evidence and use a fresh path. There is no OS rollback.

## Experiment B4

The [B4.1 protocol](EXPERIMENT-B4.md) fixes a counterbalanced sequence
of 72 separate 15 s recordings. Twelve blocks alternate between ordinary
desktop activity and one worker. Within each block the wall reader runs
at 4 Hz, with seven bracketed reads per group. Rate polling uses no
extra reads in the baseline, or a pre-read guard plus queries targeting
50, 20, 10 or 5 ms, or the adaptive policy. These targets describe the
wait after a return. They do not guarantee a delivery period.

### Field operation

Use ordinary Windows user permissions and Python 3.11+ on the intended
host. Run from `research/utc_quorum`. Check AC power and create private
`runs` and `results` parents. Allow about 19 minutes plus overhead. The
following command deliberately starts six bounded single-process loads,
one per loaded block. It makes no network or device requests.

```powershell
python -B -m verification.cost_trial --execute --output runs/b4-001
```

Only a fresh output folder is accepted. `trial.json` records the design
and source hashes. Each numbered block has six policy folders and a
receipt. Each policy has a native `local` recording and a `timing.json`
file with auxiliary queries and wait records. The final `complete.json`
binds the ordered receipts. Sensitive times remain private. Keep the
exact source versions with these unsigned records.

The worker waits for no human input. It hashes a local buffer, checks AC,
the parent and its 135 s deadline, and stops on the supervisor's signal.
The collector records its own process cycles and CPU time around each
capture, then measures the extra cost of serializing and writing the
timing file. Startup, validation and worker costs are separate. A zero
CPU-time increment can reflect coarse accounting. Counted software
waits do not establish hardware wakeups or battery cost.

### Replay a completed trial

Use the same source revision and a fresh private output path.

```powershell
python -B -m clock_observer.cost runs/b4-001 --output results/b4-001.json
python -B -m verification.verify_cost runs/b4-001 results/b4-001.json
```

The primary reader verifies the trial, worker coverage, native groups,
per-arm counters, sidecar chronology and scheduling decisions. The
independent verifier uses no production estimator or scheduler. It
checks the chosen order, deadlines, cost arithmetic, transition
intervals, all four shared read corners of each retained second and
the final rule. Run the primary checks first.

* `cells.idle` and `cells.loaded` contain each policy's scores and costs.
  `sparse` and `selected` compare two estimates on the same wall reads
  inside one recording. Independent recordings saw different adjustments.
  Endpoint placements are varied together across the two estimates.
* `arms` preserves order, per-second exclusions, absolute error scores
  and interval diagnostics. `simple` changes have matching guards and
  exactly one observed ratio change. `width_ns` spans the last old query
  start through the first new return. A report change may lag the actual
  clock adjustment. The baseline has no guard or extra-query interval.
* `cycles_per_s` and `waits_per_s` divide summed counts by summed elapsed
  QPC time. `cpu_ms_per_min` excludes the worker. `flush_cycles` includes
  deferred sidecar processing. File byte counts cover observations and
  timing data. `late_ns` measures delay to the first native read. Positive
  wait overshoot is recorded in `overshoot_ns`. Divide fs by 1,000,000
  for ns and ns by 1,000 for µs.
* Inspect `decision.sufficient`, `decision.ms5_benefit`, `candidates` and
  `selected`. A null selection with sufficient evidence means no policy
  cleared the frozen joint rule. This is a valid diagnostic. No decision
  changes a setting or enters the UTC calculation.

### Earlier data and reference comparisons

```powershell
python -B -m verification.cost_replay "<private B3 trial>" --output results/b4-development.json
```

This command retains the first available B3 query that began on or
after a simulated deadline, plus pre-read guards. It preserves the full
stream for the 5 ms reference and the same native reads for all policies.
Use only the common eligible seconds. This replay cannot measure actual
collector cost and is excluded from the prospective decision.

The optional reference reader requires original, concurrent, externally
reviewed uncertainty intervals. Do not use B3 data or a local clock
as a physical reference for B4. Only with the appropriate inputs, run

```powershell
python -B -m verification.cost_reference runs/b4-001 --reference "<private reviewed intervals.json>" --output results/b4-reference.json
```

The input JSON object has `schema` equal to `wht/cost-reference-v1`,
`kind` equal to `external` or `synthetic`, `trial_sha256` for the exact
trial completion bytes, `provenance_sha256` identifying the supporting
evidence, `qpc_hz` and a nonempty `samples` array. Explicit declarations
`same_boot`, `independent_path` and `calibration_included` must be true.
They record inputs to the comparison. Software cannot establish their
truth. Each sample specifies `recording` (native plan ID), zero-based
`second`, `target_twice_ns` (the last wall group's exact QPC midpoint
multiplied by two), and `lo_utc_ns` and `hi_utc_ns`, the inclusive UTC
interval at that target in Unix nanoseconds, including the uncertainty
of the reference and mapping. Only one interval per target is accepted.
Signed outputs are predicted time minus reference in fs. The synthetic
case remains labeled. No automatic accuracy qualification is possible.

For B4, exit 0 means completed, 1 indicates an independent mismatch,
2 indicates a rejected input or failed operation, and 3 means held,
interrupted or insufficient evidence. To abort press Ctrl+C in the
foreground runner. Preserve partial output. No services, startup tasks,
clock settings or wireless policies need restoration.

## Experiment B5

The [frozen plan](EXPERIMENT-B5.md) evaluates a conditional local
uncertainty budget. The [findings](FINDINGS.md) distinguish eligibility,
local prediction error, supported time and recorder cost. All code runs
from `research/utc_quorum` with Python 3.11+ and the standard library.
The default observer, station sampler and UTC votes remain separate.

### Test and reproduce privately

Use a matching source checkout with the original line endings. Both the
collector and the analyzer hash file bytes. Create an empty destination
under an existing private results directory. For an existing sealed
recording use

```powershell
python -B -W error -m unittest tests.test_budget tests.test_budget_report
python -B -m clock_observer.budget_report runs/b5-001 --output results/b5-replay.json
python -B -m verification.verify_budget runs/b5-001 results/b5-replay.json
```

The tests use synthetic data. The report reader binds the plan, source
hashes, 18 ordered receipts and AC and worker evidence. It recomputes v1
points and the schedule before scoring. Use the independent arithmetic
check **after** that validation. It reconstructs the same deadlines,
uncertainty charges, paired endpoint extremes and decisions using the raw
observations. A hash detects changes relative to a trusted digest. It
does not establish authenticity. Keep inputs and detailed reports private.

`decision.sufficient` describes recording and transition coverage plus
availability of the fixed control's cost measurements. `follow_up` also
requires all three gates in **both** workloads. A successful replay can
give a negative decision. `groups` contains costs, matched errors, read
placement summaries and six `shadow` cases. A shadow case reuses actual
timestamps. It cannot predict how much a different schedule would cost.
`runs` contains the original exclusions and one-second results. All
residuals are in femtoseconds. One µs equals one billion fs.

### Collect only a planned new series

On the intended Windows host, use ordinary user rights and continuous AC
power. Allow about 20 minutes with a normal desktop workload and no other
planned load changes. Each loaded minute uses one supervised hashing
worker, including five seconds of preconditioning before measurement.
The following is the only B5 command that starts observation or a worker.
Supply a fresh private folder below an existing directory.

```powershell
python -B -m verification.budget_trial --execute --output runs/b5-001
```

`trial.json` binds the scheduling code, order and plan. Each `run-NN`
contains the ordinary `local` evidence, `timing.json` with extra rate
queries and waits, and a cost and lifecycle `receipt.json`. The final
`complete.json` seals all 18 receipts. Never splice recordings from
different sessions. Ctrl+C stops the foreground runner and triggers
worker cleanup. Preserve incomplete output. Use a fresh folder for any
later series. No elevation, trace, radio, service or clock change is needed.

### Supplementary check of the local model

This exploratory check was specified during collection, after the frozen
design. It cannot change eligibility, the six scenarios or the decision.
From the same sealed input run

```powershell
python -B -m verification.budget_consistency runs/b5-001 --output results/b5-consistency.json
```

For each adjacent 250 ms pair in one epoch, use both agreeing guards,
all intervening valid rate observations and the two seven-read intervals
with the original 100 ns allowance. Keep all scheduled pairs in the
denominator and report rejected pairs separately. A switch from f to g,
known by a new return a, can have happened as early as the previous
query start b. Relative to applying g at a, it can move the prediction
by any amount between zero and (g − f)(a − b), with the endpoints sorted.
Add these signed intervals to the projected starting interval and test
for overlap with the next wall interval. Compare exact rational endpoints
before rounding. Count a visible change over 100 ppm separately.

Disjoint intervals contradict the joint assumptions for that pair. The
data cannot identify which assumption failed. Overlap is necessary and
insufficient to validate the clock. A common offset cancels and some
hidden rate excursions remain undetectable. No result is a bound on UTC.

### Interpretation and optional reference

The budget clock restarts on a valid wall group. A rate reading retains
the cost of earlier changes. Support under 5 µs assumes 100 ns of wall
allowance per read, a 100 ppm limit while blind and observable changes
without hidden excursions. Inspect `unsupported_ns`, `unavailable_ns`,
`past_deadline_ns` and `breaches` even if every midpoint score is small.
A one-second prediction has a separate origin and uses no intermediate
wall corrections. Neither calculation establishes UTC.

With original reference intervals and a reviewed provenance file, use

```powershell
python -B -m verification.budget_reference runs/b5-001 --reference "<private intervals.json>" --provenance "<calibration and mapping file>" --output results/b5-reference.json
```

Use the B4 interval fields above with schema `wht/budget-reference-v1`.
Bind `trial_sha256` to the B5 completion bytes and `provenance_sha256` to
the supplied nonempty file. The bridge compares the projected starting
intersection against the supplied UTC interval at the target midpoint,
without using the target wall value as a correction. Errors are signed
prediction minus reference, including anchor placement and the supplied
interval. This comparison does not add a separate rate-model guarantee.
Confirm calibration, provenance, boot mapping and an independent path
outside the Wi-Fi hop separately. Synthetic input stays labeled.

Exit 0 means the diagnostic completed, 1 means the independent audit
found a mismatch, 2 means an invalid input or failed operation and 3
means a hold, interruption or insufficient evidence. Retain the original
files and choose a fresh output path. To roll back, return to the prior
observer and retain the exact B5 source for replay. No persistent machine
setting requires restoration.

## Experiment B6

The [B6.1 design](EXPERIMENT-B6.md) fixes the placement estimators,
thresholds, sample order and exclusions. Each group keeps eight triples.
Raw v1 points replay against those eight. For the B6 analysis only, the
reader reconstructs a second series with the first seven triples. The
eighth is an additional Windows read. Both series share the same clock.

### Reproduce B6 without collecting

Use Python 3.11+ in `research/utc_quorum`, the exact matching source bytes
and a fresh report under an existing private directory. Standard-library
tests use generated measurements and mocked worker failures.

```powershell
python -B -W error -m unittest tests.test_placement tests.test_placement_series tests.test_placement_trial
python -B -m clock_observer.placement_report runs/b6-001 --output results/b6-replay.json
python -B -m verification.verify_placement runs/b6-001 results/b6-replay.json
```

Keep the original `trial.json`, ordered `run-NN` folders and `complete.json`
together. Each run requires native files under `local`, extra calls and
waits in `timing.json`, and the accounting and worker `receipt.json`.
The primary check binds digests, validates lifecycle and replays all
observations. The independent calculation then reads the raw records
again and checks the same results with absolute intercepts and pairwise
constraints. Neither validates authenticity against an untrusted author.
Keep detailed evidence private. Only aggregate findings belong in Git.

In `groups`, first check `minimum_eligible` and the transition and stable
counts. `decision.sufficient` gates interpretation. A true
`further_evaluation` permits a recommendation for another experiment only.
`separated` reports a stricter comparison over the held-out brackets.
Errors use integer femtoseconds. Local signed errors are observed minus
predicted time. S is a single narrowest read, I is the center of seven
constraints. The first character selects the start. The second selects
the scoring target. S8 and I8 use the same held-out read. Effects named
`twice_fs` must be divided by two before converting units.

The `consistency` object reports lower bounds on a uniform symmetric
allowance derived within individual groups and across continuous segments.
It also counts incompatibilities with the declared allowances. A passing
segment can still contain invisible changes, common bias or timing errors
outside the modeled assumptions. The observed rate excursions do not
calibrate a blind rate limit.

### Run a separate series only when intended

The following command starts Windows measurement and bounded CPU work.
Use ordinary user rights, continuous reported AC, a new private path, and
allow roughly 13 minutes. The six two-minute periods use one rate policy,
with five seconds of preconditioning before each. Three periods add one
hashing child each. The independent worker timeout is 135 s.

```powershell
python -B -m verification.placement_trial --execute --output runs/b6-001
```

If Windows reports offline or unknown power, the experiment stops.
`GetSystemPowerStatus` provides a [reported AC state](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-system_power_status).
It does not identify the cause of a state change. Preserve the interrupted
folder. A series without a final seal is ineligible even if some of its
recordings were individually complete. Never concatenate or resume such
attempts. A new series requires a new folder. Ctrl+C stops collection and
triggers cleanup of the owned child.

### Retrospective check of the original B5 effect

This optional analysis was specified separately during B6 acquisition.
It takes the earlier sealed B5 series and decomposes its observed two-end
change on the same eligible seconds. Use the original B5 admission rules
and the 100 ns allowance. Require exact agreement with B5 on the single
and intersection residuals before reporting the mixed cases. Group by
original workload and schedule. Keep the descriptive results out of the
B6 decision. The B5 groups had seven reads and have no eighth witness.

```powershell
python -B -m verification.placement_archive runs/b5-001 --output results/b5-placement.json
```

### Optional independent comparison

Use only original, time-aligned input with supporting evidence. For
synthetic controls set `kind` to `synthetic` in both input documents.
No live reference traffic or device interaction comes from this reader.

```powershell
python -B -m verification.placement_reference runs/b6-001 --reference intervals.json --provenance provenance.json --calibration calibration.bin --mapping mapping.bin --output results/b6-reference.json
```

- The interval JSON contains exactly `schema` = `wht/placement-reference-v1`,
  `kind` (`external` or `synthetic`), `trial_sha256` of the trial completion
  file, `provenance_sha256`, positive integer `qpc_hz` and a nonempty `samples`
  list. Each entry contains `recording` (original native plan ID), `second`
  (zero based), `target_twice_ns` (sum of the target eighth bracket's two
  QPC coordinates), `lo_utc_ns`, `hi_utc_ns` and `transfer_ns`. Numeric
  fields are integers. One entry per target. UTC endpoints use Unix ns and
  include the reference clock's calibration uncertainty.
- The provenance JSON contains exactly `schema` = `wht/placement-provenance-v1`,
  matching `kind` and `trial_sha256`, true `same_boot`, `independent_path`
  and `calibration_included`, `transfer_convention` = `separate` and the
  SHA-256 fields `calibration_sha256` and `mapping_sha256`. Supply distinct,
  nonempty calibration and mapping files. Bind the exact original bytes.
- `transfer_ns` is a nonnegative symmetric uncertainty in time for the
  transfer onto QPC. The reader widens the UTC interval once by this amount.
  Reported external signed intervals are prediction minus UTC. Both error
  comparisons vary a single shared target. A tie at either possible
  endpoint leaves direction unresolved. Preserve the printed sign convention
  when comparing external with local results.
- Independent human review of the boot, calibrated source and path outside
  the Wi-Fi hop is still necessary. Metadata alone cannot establish them.
  No input can set `reference_validated` or `campaign_pass` to true.

For B6, exit 0 means completed, 1 indicates an arithmetic mismatch, 2
indicates an input or operational failure and 3 indicates an interruption,
hold, insufficient coverage or no comparable reference sample. Inspect the
decision separately. To roll back, retain the source and evidence for replay
and return to the standard observer. There are no persistent host changes.

## Experiment B7

The [frozen design](EXPERIMENT-B7.md) separates first-read latency,
spacing sensitivity, paired prediction error, natural power behavior and
external reference resolution. The [measurements](FINDINGS.md) use a
different scoring design from B6. Compare estimators within the same B7
prediction. Raw outputs contain precise local measurements and belong in
private storage. Run from `research/utc_quorum` using Python 3.11+ and a
matching checkout with the original source bytes and line endings.

### Offline checks first

Use an existing sealed directory and fresh result files. None of these
commands starts a Windows status observer, radio or workload.

```powershell
python -B -W error -m unittest tests.test_order tests.test_order_trial tests.test_order_series tests.test_power_watch
python -B -m clock_observer.order_report runs/b7-001 --output results/b7-replay.json
python -B -m verification.verify_order runs/b7-001 results/b7-replay.json
python -B -m verification.power_watch --replay runs/b7-001/power --output results/b7-status.json
```

1. The main reader validates the prewritten design, raw rows, waits, ordered
   receipts, child lifecycle and linked status stream. The original v1
   eight-read points are verified and discarded for B7 analysis. The
   scoring position is removed before rebuilding the seven-read epochs.
2. The independent checker recomputes predictions in absolute intercept
   coordinates and checks the schedule, power, ranks and decision. Use it
   after canonical evidence validation. Hashes cannot establish authorship.
3. Inspect `decision.sufficient` first. The three conclusions are separate.
   `first_penalty` describes consecutive burst calls. `spacing_penalty`
   compares later bracket widths after the intervention. `placement_follow_up`
   requires the intersection to meet all four workload and spacing gates.
   None changes the default. Timing values use ns and local signed errors
   use observed minus predicted fs. A µs contains one billion fs.
4. `latency` includes recorded target groups even when their forecast was
   declined. CPU quartiles are formed from the preceding group in the same
   run. Equal CPU values are split by run and prediction order. Report
   overlapping ranges. Activity on other cores can affect those values.

### Native timing trial

Use ordinary user permissions on the intended Windows host. Verify that
Windows reports AC and allow about 13 minutes of uninterrupted time. Use
an existing private parent directory, with no active acquisition of a
separate timing source unless that activity is independently authorized.

```powershell
python -B -m verification.order_trial --execute --output runs/b7-001
```

The explicit command starts one bounded passive sampler, six 120 s wall
recordings and one additional supervised hashing worker in each of three
loaded periods. The power process has its own deadline. No clock or
power-control API is called to change state. The collector sleeps between
spaced reads and retains actual gaps. Sleep requests can overrun.

Keep `trial.json`, `complete.json`, the `power` directory and all six
`run-NN` folders together. Each run contains the original `local` data,
`timing.json` and `receipt.json`. A status hold, worker failure or Ctrl+C
can leave partial results. Preserve them. Only a complete series is
admissible. Do not replace an individual recording. A separately sealed
passive stream can still be inspected after a strict hold.

### Standalone passive status

For a separate observation without an added hashing workload or a wall
clock trial, choose a fresh destination and a duration of 1–900 seconds.
This mode does not require AC and does not set or emulate the power source.

```powershell
python -B -m verification.power_watch --execute --seconds 120 --output runs/status-001
python -B -m verification.power_watch --replay runs/status-001 --output results/status-001.json
```

The 4 Hz observer records each call's own QPC bracket, raw status fields
and error values in `status.jsonl`. The separate plan and final digest
bind that file. An invalid sample, gap, disagreement or change in the
tracked flags splits coverage. Only a prior return and a following new
query in the same valid epoch can cover a prediction.

The [AC line and battery flags](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-system_power_status)
describe reported status. The second read uses only
[SystemBatteryState](https://learn.microsoft.com/en-us/windows/win32/api/powerbase/nf-powerbase-callntpowerinformation).
The [battery rate](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-system_battery_state)
is signed mW. The observer retains the word and excludes `0x80000000`
from numeric summaries. Rates may be unavailable, zero or inconsistent
with flags. Do not infer mechanical connection, active charging mode,
energy use or cause from these observations.

### External interval preparation

Supply an independently calibrated UTC path outside the shared Wi-Fi hop.
For example, a lab reference can generate a hardware-timed event that a
separate timestamping system also observes in the same boot's QPC domain.
Bound the cable and event delays, reference error, association, clock
transfer, holdover and quantization. Preserve raw matching events, hardware
identity, lost-event counts, fit residuals on withheld events, a worst-case
transfer allowance and calibration validity. Exclude ambiguous event
identities, steps, gaps and unsupported extrapolation. A software receipt
timestamp by itself cannot bound arrival latency. See Microsoft's
[QPC guidance](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps).

```powershell
python -B -m verification.order_reference runs/b7-001 --reference intervals.json --provenance provenance.json --calibration calibration.bin --mapping mapping.bin --output results/b7-reference.json
```

- Use the B6 reference and provenance fields above with schemas
  `wht/order-reference-v1` and `wht/order-provenance-v1`. In a sample
  replace `second` with zero-based `prediction` (0–95). At slot
  `5 * prediction + 4`, use the declared 1-based position. The two
  endpoints of that bracket sum to `target_twice_ns`. Bind both documents
  to the B7 trial completion digest. Declare `synthetic` for simulations.
- Use inclusive UTC bounds containing calibration error, with the separate
  nonnegative `transfer_ns` applied once. For each evaluated prediction
  the signed result is prediction minus reference. `max_transfer_ns` is
  the maximum integer extra allowance retaining a strict winner for that
  supplied interval. Null means no such winner, even at zero extra width.
- The main report's `resolution` is a different question. It centers an
  imagined reference on one prediction and asks how many pairs would be
  separable for each total half-width. The 5 ns calibration scenario is
  hypothetical. A reference farther from the bisector could tolerate a
  wider interval. The reported comparison cannot certify provenance.

For B7, 0 means a completed diagnostic, 1 an independent mismatch, 2
invalid evidence or an operational failure, and 3 a hold, interruption or
insufficient evidence. Stop only the foreground run with Ctrl+C. A new
attempt needs a new folder. Roll back by returning to the prior observer
and retaining the matching B7 revision for private replay. No service,
firmware, scheduler or power setting requires restoration.

## Experiment B8

Read the [frozen B8.1 design](EXPERIMENT-B8.md) and [aggregate findings](FINDINGS.md).
Use a matching, trusted checkout in `research/utc_quorum`, Python 3.11+
and fresh private destinations. Keep the original source bytes and the two
sealed folders. Field results cannot change the Windows clock or UTC vote.

### Verify the original data

These commands replay existing files. Replay only hashes the recorded
native binary. It never loads or executes a DLL from the evidence.

```powershell
python -B -m clock_observer.prelude_report runs/b8-001 --watch runs/b8-watch --output results/b8-replay.json
python -B -m verification.verify_prelude runs/b8-001 --watch runs/b8-watch --report results/b8-replay.json
python -B -m clock_observer.power_events runs/b8-watch --output results/b8-power.json
```

1. The first command verifies the fixed schedule, source and build hashes,
   reciprocal monitor acknowledgement, raw observations, waits, power
   coverage, child lifetime and measurement boundaries. A digest binds
   bytes to a trusted record. It cannot establish that a capture is genuine.
2. Run the separate arithmetic audit after primary admission. It rebuilds
   the assignments, eligibility, absolute clock intercepts, power-side
   comparisons, blocked contrasts, quantiles and decisions.
3. The last command also works on a sealed standalone passive stream.
   It compares adjacent samples only within one power and clock epoch.
   Each usable event needs four samples on either side. A paired count
   of zero means no empirical before/after comparison is available.

Read `decision.sufficient` before the first-read, wall-specific and
candidate results. A successful diagnostic can reject the hypothesis.
In `groups`, each path contains `cells` and `contrasts`. Positive paired
reductions mean the test arm is shorter than its matched control.
`dispatch_ns` includes the preliminary operation, any requested sleep,
the Python or native call and materialization of all seven values.
`span_ns` covers the seven reads alone. The separate eighth read follows
the dispatch and cannot become the scoring observation. Error signs are
observed minus predicted time in fs. One µs is 1,000,000,000 fs.

### Prepare and run a new experiment only when intended

Use ordinary user rights and a private local disk. The controlled runner
requires Windows and an installed MSVC developer shell targeting the same
architecture as the current Python process. Verify the target and compiler
before starting. Use the same environment for the native test.

```powershell
python -B -c "import sysconfig; print(sysconfig.get_platform())"
$env:VSCMD_ARG_TGT_ARCH
Get-Command cl.exe -CommandType Application | Select-Object Source, Version
python -B -W error -m unittest discover -s tests -t . -p 'test_prelude*.py'
python -B -W error -m unittest tests.test_passive_clock
```

If several compilers are installed, point the process-local
`WIFI_TIME_NATIVE_CC` at one trusted `cl.exe` matching the target. The
compiled ABI test runs when that variable is set on Windows. The runner
otherwise resolves `cl.exe` from the developer shell. Compile only from
reviewed project sources. No installer, service or elevated session is
needed. Use two foreground terminals in the same checkout.

**Terminal A.** Start a new 20-minute monitor. The future trial directory
must not exist yet. Leave this process running to its fixed end.

```powershell
python -B -m verification.passive_clock --execute --seconds 1200 --output runs/b8-watch --witness runs/b8-001
```

The monitor uses the standard seven-read observer and two status calls
at 4 Hz with distinct QPC brackets. It records no network or station data.
For a separate 1–1,800 s passive observation omit `--witness` and use a
new destination. Standalone power replay does not require MSVC.

**Terminal B.** After the monitor has written its plan, start the
controlled trial within the first few minutes. It needs reported AC and at
least 760 s remaining when checked. The build takes place in a fresh
directory. The only DLL loaded for measurement is the new fixed-function
helper built from `verification/burst.c`. The working files other than
the measured DLL are temporary.

```powershell
python -B -m verification.prelude_trial --execute --output runs/b8-001 --watch runs/b8-watch
```

The trial's first handshake must complete before any run. It includes
six 120 s periods with 5 s preconditioning. Three periods each add a
bounded hashing worker. Terminal A continues after Terminal B exits.
Wait for both completion records before joint replay. An unknown or
non-AC reading can stop strict collection. Preserve the failed attempt
and let the passive monitor finish if possible. Do not infer physical
disconnection or charging mode from a status flag. Never patch or splice
two attempts. Neither invocation changes a power or timing policy.

Keep `trial.json`, `native/burst.dll`, `run-NN` and `complete.json` together.
Each run contains the sealed local recording, timing sidecar with raw
preliminary reads and enclosing times, and a worker and accounting receipt.
The passive folder contains its plan, `local` clock record, `status.jsonl`,
completion record and, when joined, `ack.json`. Protect these as private
evidence. Never distribute a field DLL as an installation artifact.

### Assess a proposed end-to-end uncertainty budget

The main report intentionally leaves the physical bound unset. For a
separate reviewed same-event assessment create a UTF-8 JSON manifest with
exact fields `schema` = `wht/timing-budget-v1`, `kind` (`synthetic` or
`external`), `route`, `boot`, `epoch`, `event`, `independent_reference`
(Boolean), and `components`. The three identity fields are nonempty private
strings, shared by every term. A present reference must be independent.

| Route | Distinct components |
| --- | --- |
| `station_application` | `windows`, `station`, `network`, `reference` |
| `station_qpc` | `station`, `network`, `reference` |
| `network_qpc` | `network`, `reference` |

Each available component contains precisely the three shared identity
fields, signed integer `bias_ns`, nonnegative integer `half_width_ns`,
`reviewed` set to true, and `source_sha256`. Supply distinct original
evidence files named `windows.bin`, `station.bin`, `network.bin` and
`reference.bin` as appropriate. Use lowercase SHA-256 digests. Omit an
unavailable component or assign null. Do not enter zero to mean unknown.
Retain calibration, validity, event matching and the treatment of
asymmetry and holdover in each artifact. A common label cannot prove a
common event. Check the independence and meaning of the evidence outside
this arithmetic check.

```powershell
python -B -m clock_observer.timing_budget private/budget.json --evidence private/terms --output results/b8-budget.json
```

The tool sums absolute remaining bias plus half-width with no cancellation.
Every term must meet its own allocation, leaving at least 150 µs unspent
on a 1 ms objective. Excluded stages do not donate budget to another term.
The fine budget in the main report answers a different question. It
counts estimator pairs distinguishable by a hypothetical reference centered
on either prediction. Its 10 ns design case is not a UTC specification.

For B8, 0 denotes a completed diagnostic. The separate budget checker
returns 1 when a complete case exceeds the allocations. The independent
audit returns 1 on a discrepancy. Exit 2 covers malformed inputs or an
operational error and 3 denotes a hold, interruption or missing evidence.
Use Ctrl+C in each intended foreground terminal to interrupt it. The
worker belongs to Terminal B. Retain the producer and matching evidence
for replay. Reverting B8 and its index changes restores the prior tree.
No system settings require rollback.

## Experiment B9

Read the [frozen protocol](EXPERIMENT-B9.md) and [results](FINDINGS-B9.md).
B9 keeps the normal v1 archive, independent QPC network vote and station
algorithms unchanged. All commands below run from `research/utc_quorum`.
Use a matching source revision, Python 3.11+ and fresh private outputs
under existing parents. Paths in angle brackets stand for private inputs.

### Replay first

```powershell
python -B -m clock_observer.consumer_report "<sealed B9 folder>" --output results/b9.json
python -B -m verification.verify_consumer "<sealed B9 folder>" --report results/b9.json
python -B -m verification.path_audit --wht "<full Git checkout>" --station $s1 $s2 $s3 $s4 $s5 --network $pilot --legacy $hour --output results/b9-paths.json
```

- The first command verifies six run receipts, v1 eight-read archives,
  adaptive guards, raw words, trial and worker lifetimes and the linked
  status recording. It compares the entire seven-read model with a view
  that preserves only the first start and chosen read alongside ordinary
  v1 metadata. It never loads the recorded DLL. Keep `native/compact.dll`
  as opaque evidence and use the original line endings for pinned files.
- The second requires an exact byte replay. A separate calculation
  reconstructs each timestamp and interval from raw words, checks timing
  statistics, winner ties and batch ages, rescans the power brackets and
  recomputes paired decisions. It shares the file reader and v1 model.
  A guard needs a successful enabled read, positive frequencies and age
  under 1 s at the post-read return. Read `guards.width_over_5ms` to see
  how often B5's separate call-duration test would matter.
- The last command runs separately. Supply the five retained station
  directories, the completed QPC JSONL pilot with matching manifest,
  conditions and completion sidecars, and the v1 system-clock JSONL.
  The checkout must contain the pinned upstream station commit. The
  offline reader checks source digests, station continuity, five distinct
  session markers and five distinct raw timing streams. It reports
  known-QPC offset widths on a 15 s grid, both network grids and the
  historical system-hour radius. It never joins the sessions. A separate
  exploratory section shifts the grid by 500 ms in hour-long sessions
  to test sensitivity to sampling phase. It cannot affect a decision.
- `median2` stores twice the median in the enclosing unit. For example,
  divide `ready.median2` by 2,000 for microseconds. p95 is the observed
  nearest rank. Empty distributions have null statistics. For throughput,
  divide `batches.<variant>.elapsed_ns` by `items`. The first and last
  ages measure the lag from the selected upper QPC to return from C.
  Do not divide the batch p95 to infer single-call latency.

### Optional controlled Windows trial

Use a standard user process on stable AC, in a developer shell with
`cl.exe` targeting the running Python architecture. The optional
`WIFI_TIME_NATIVE_CC` points to that compiler. The 10 MHz restriction
keeps all conversions exactly reversible. The live runner builds fixed
C sources under the fresh private trial folder. It never accepts a DLL
path as input. It starts a bounded 4 Hz status observer and one owned
hashing worker during each of three loaded periods. Expect about
12.5 minutes and temporary CPU use. Other desktop activity is uncontrolled.

```powershell
python -B -m verification.consumer_trial --execute --output runs/b9-001
```

Wait for all six receipts and the top-level completion record before
replay. The consumer timestamps the local dispatch event with a unit-rate
translation. Its timer includes conversion and result construction.
Deferred audit, archival read eight, model replay, storage and the
application's later use are outside that latency. These measurements
cannot calibrate a Windows-to-UTC transfer. No station acquisition or
external time request runs as part of B9.

Exit 0 indicates completed diagnostics, including a negative performance
decision. Exit 1 indicates independent disagreement, 2 indicates input,
build or operational error and 3 indicates interruption, hold or insufficient
coverage. If interrupted with Ctrl+C, keep partial evidence separate.
The supervised children have their own stop conditions. Do not stitch
periods or overwrite a run. Reverting the B9 code, docs and two generated
indexes restores B8. No persistent OS configuration needs restoring.

## Experiment B10

Start with the [frozen design](EXPERIMENT-B10.md) and
[findings](FINDINGS-B10.md). The provider is an opt-in research path on
Windows at 10 MHz. It leaves the normal observer, external probes and
station collection untouched. Run from `research/utc_quorum` with
Python 3.11+ and a matching full checkout. Use fresh output names under
existing private parents. A Git archive of this module can also replay
the local recording. The station study needs the pinned full Git history.

### Verify retained evidence

```powershell
python -B -m clock_observer.provider_report "<sealed B10 folder>" --output results/b10.json
python -B -m verification.verify_provider "<sealed B10 folder>" --report results/b10.json
python -B -m verification.inverse_study --wht $checkout --station $s1 $s2 $s3 $s4 $s5 --output results/b10-inverse.json
python -B -m verification.network_study --network $pilot --output results/b10-network.json
```

- The local reader binds the plan, code, compiled image, power recording
  and four periods. It verifies every selected point using the raw seven
  reads. The DLL in the recording is opaque data on replay. A failed seal
  requires the original matching files. Never repair receipts by hand.
- The independent pass uses the admitted frames, recomputes prior wall
  predictions, endpoint differences, timing, AC coverage and decisions,
  and checks the saved report bytes. The two programs share the archive
  reader and v1 state machine. Use `return_ns` for the integrated result.
  `forecast_ns` ends inside the call. Treat forecasts from an expired
  prior or a superseded epoch as unusable. The optional count of computed
  forecasts alone says nothing about usable delivery.
- The separate `exploratory` section breaks the interval between forecast
  computation and the adjustment query into time before, inside and after
  the seven reads. It also records status gaps and rate changes coinciding
  with sensitivity misses. None of these fields affects eligibility or the decision.
- Pass five different retained station folders to the inverse study.
  `$checkout` must contain the upstream pin, with no lazy fetch required.
  The input reader screens the complete record. Within that accepted
  record the inverse fit excludes each event's own QPC bracket. The
  forward-envelope check runs on every available interval. The five
  synthetic phases have no measured event time. Keep them separate.
- Point `$pilot` at a completed QPC JSONL run with its original manifest,
  conditions and completion files. The simulation uses the real client
  loop with in-memory outputs and virtual time, sleep, order and reply
  functions. It does not perform DNS, open a socket or run a gateway
  probe. The Windows exchange module reads counter frequency on import.
  These are feasibility scenarios, without permission to poll a service.
- `median2` stores twice the median of the named unit. Divide nanosecond
  values by 2,000 for median µs and femtosecond values by 2,000,000
  for median ns. p95 uses nearest rank. Empty cells retain null statistics.

### Optional Windows collection

Use stable reported AC, standard user privileges and a matching installed
MSVC developer shell. `WIFI_TIME_NATIVE_CC` may identify the matching
`cl.exe`. The built-in compiler path uses only the adjacent trusted
sources. Keep the recorder in the foreground for about 13.5 minutes.

```powershell
python -B -m verification.provider_trial --execute --output runs/b10-001
```

The recorder writes a private build and protocol, a separate 4 Hz status
trace, and four period folders with frame files and receipts. One owned
hashing worker runs in each loaded period. Worker deadlines are 225 s,
the power witness is capped at 900 s and each period is 200 s. The
parent checks the witness between periods and the worker at period end.
A failed child can therefore go undetected for nearly a period. Missing
or insufficient coverage cannot qualify the run. AC is checked in each
sample. Do not infer a physical disconnection from an OS status change.

Wait for the top-level completion record. Ctrl+C interrupts collection.
Keep partial attempts separate and use a new destination. Exit 0 marks a
completed diagnostic, even when the comparison fails. Exit 1 indicates
an audit disagreement, 2 an input, build or operational error and 3 an
interruption, hold or insufficient pair count. No exit qualifies UTC.
There is no new service or setting to undo. Revert the B10 commit with
its generated indexes for code rollback. Retain the matching checkout
for historical replay.

## Experiment B11

Use the [technical plan](EXPERIMENT-B11.md), [caller timing amendment](EXPERIMENT-B11-RETURN.md),
[results](FINDINGS-B11.md) and [W32Time review](CLOCK-OWNERSHIP.md) together.
All commands below start in `research/utc_quorum` on Windows with Python 3.11+
and fresh private output paths. They work with the existing source pins.
The local wall predictions and the network UTC analysis are independent.

### Reproduce the measurements

```powershell
python -B -m clock_observer.lookup_report $series --output results/b11.json
python -B -m verification.verify_lookup $series --report results/b11.json
python -B -m verification.transition_bounds $b10 --output results/b11-transitions.json
python -B -m verification.deadline_study --wht $checkout --station $s1 $s2 $s3 $s4 $s5 --output results/b11-station.json
python -B -m verification.event_network --network $pilot --output results/b11-network.json
python -B -m verification.wall_identifiability --network $pilot --output results/b11-wall.json
```

- `$series` is a sealed B11 directory. The report checks the plan, source
  hashes, passive witness, all four periods, worker receipts, dual lookup
  order, raw seven-read decisions and full v1 model points. Revision 1 is
  an internal timer with caller bounds. Its source digest is fixed and its
  original writer retained privately. Only revision 2 (`external=true`)
  times actual returns in the caller. Compare their reports separately.
  Use a different new destination for each run.
- The verification pass rebuilds same-event predictions with exact
  fractions, checks direct witness residuals, power and eligibility,
  then recomputes paired outcomes. It shares the original file reader
  and full-model replay. Neither tool executes a saved DLL.
- `$b10` is the original sealed integrated provider series. The transition
  study checks one-switch endpoints against an independent enumeration
  at the possible extrema. It does not correct a previously delivered
  prediction. Compare both the source seal and the matched population.
- `$checkout` must contain the pinned station Git history. Supply the
  same five distinct original folders. The release simulation consumes
  screened station observations in receipt order. A non-null phase is
  a synthetic scenario. The reported service clock excludes archive
  screening and compute time, whose live availability has not been shown.
- `$pilot` is the original completed QPC JSONL bundle with sidecars.
  The event study uses optimistic q₄ arrival cutoffs, local simulation
  and independent interval votes. Use `--include-events` only with a
  private destination to retain the individual point and all majority
  pieces. The wall sensitivity study reuses the same sealed exchanges to
  check multiple feasible UTC mappings. It cannot measure a service effect.
- Statistics use nearest-rank p95. `median2` is twice the median in the
  named units. Divide twice-ns by 2,000 for µs or twice-femtoseconds by
  2,000,000 for ns. Missing distributions retain nulls.
- No replay sends clock traffic, calls a vendor device or changes the host
  clock. The existing exchange module reads counter frequency on import.

### Optional local caller trial

From a matching installed MSVC developer environment, use standard privileges
and stable reported AC on a Windows host with a 10 MHz QPC. The optional
`WIFI_TIME_NATIVE_CC` names the matching compiler. Reserve a private output
under an existing parent. Do not point it at another trial.

```powershell
python -B -m verification.lookup_trial --execute --output runs/b11-001
```

The foreground recorder builds its own normalized native source, starts
a separate 4 Hz status process and uses one producer thread per period.
There are four periods of 162 s, including eight warm-up slots each.
Two loaded periods use a bounded hashing process. Monitor the four completion
lines and the top-level receipt. The loop checks owned child health between
events. Only use full sealed series. Waits and method calls can be delayed
by Windows scheduling, and an in-flight OS call can delay interruption.

Press Ctrl+C to stop. Preserve partial data and do not splice periods.
Exit 0 means the diagnostic completed, including a negative adoption result.
Exit 1 indicates an independent numerical mismatch, 2 an operational or input
failure and 3 a live hold, interruption or insufficient performance coverage.
No code sets system time, reconfigures W32Time or starts station acquisition.
Revert B11 with its generated indexes for code rollback. The previous
handbook snapshot can restore the notes. No service or setting needs rollback.

## Experiment B12

Read the [technical plan](EXPERIMENT-B12.md), [findings](FINDINGS-B12.md) and
[private reference procedure](WITNESS-B12.md). Work from `research/utc_quorum`
as a standard user with matching Python sources. Use unused private destinations
below existing parents. Keep trial streams, station data and network evidence
outside Git. The local trial uses a 10 MHz QPC Windows host on reported AC,
a producer thread, passive power monitor and two bounded CPU load periods.
Allow about nine minutes. No compiler, elevation or access to a time server
is needed for B12. Normal machine use and scheduling can change the tails.

```powershell
# Only this command starts a live trial. It uses synthetic time anchors.
python -B -m verification.application_trial --execute --output runs/b12-001
if ($LASTEXITCODE -ne 0) { throw "Retain partial evidence and investigate" }
```

Watch for four completion lines and verify `complete.json`. Ctrl+C stops
the series. Retain incomplete evidence separately. Never splice periods or
reuse a directory. An in-flight OS call may delay interruption. No service,
clock, radio, power policy or station setting changes.

```powershell
# Offline. $pilot points at the completed QPC JSONL and its original sidecars.
python -B -m verification.application_report runs/b12-001 --output results/b12-service.json
python -B -m verification.application_study --network $pilot --output results/b12-study.json
python -B -m verification.witness_review --rehearse --output results/b12-witness.json
python -B -W error -m unittest tests.test_application tests.test_application_trial tests.test_application_report tests.test_application_study tests.test_witness
```

- `application_report` verifies source hashes, receipts, power coverage, the
  publication timeline, caller times and synthetic truth. Inspect `sufficient`,
  `cost_candidate`, `cells` and `phases` separately. Durations are ns.
- `application_study` uses a complete bracketed QPC pilot, its manifest,
  completion record and conditions. The prior cohort is the latest usable
  input. The simulations are separate. Each block occurs in two policy
  arms. Use `comparisons` for paired policies and one arm for application
  availability. Never serve the historical diagnostic projections.
- `witness_review` exercises independent interval arithmetic. Use
  `--rehearse --example-dir` to export a synthetic bundle or `--bundle`
  to verify an existing private directory. See [the worked example](WITNESS-B12.md#rehearsal).
- The library contract requires a trusted single writer. Maintain one
  `Clock` and `Board` per domain. On any producer failure, identity loss,
  unknown continuity or exception, call `Board.revoke()` and reacquire in
  a new epoch. A stopped producer cannot extend the last deadline. Use
  `lookup` followed by `validate` and check expiry again at validation
  return, as in `verification.application_trial.read`. A candidate object
  alone is never permission to serve a timestamp.

Exit 0 means the diagnostic completed, even when a cost criterion failed.
Exit 1 indicates arithmetic disagreement, 2 bad inputs or an operational
failure and 3 a live hold, interruption, incomplete coverage or insufficient
witness pairs or budget. No exit qualifies UTC. For rollback revert the B12
change with both research indexes and retain evidence with its pinned source
version. No OS restoration is needed.

## Experiment B13.1

[Design](EXPERIMENT-B13.1.md) · [Range amendment](EXPERIMENT-B13.1-RANGE.md) · [Results](FINDINGS-B13.1.md)

The optional C++ reader serves the existing application board. Keep one trusted
writer and a single board per continuous domain. A reader never writes a
clock. It uses the same Python publication object, lock, domain and expiry.
The existing Python implementation is the default and remains the exact
reference. The native path requires release Windows CPython 3.11+ with the
GIL enabled, matching headers and import libraries and a matching MSVC
developer environment. No elevation, third-party time service or driver
is required. Use a fresh private directory on local storage for each build.

From `research/utc_quorum` in a matching Developer PowerShell session, set
`WIFI_TIME_NATIVE_CC` to the full path to the installed compiler, then run

```powershell
$env:WIFI_TIME_NATIVE_CC = (Get-Command cl.exe -CommandType Application -ErrorAction Stop).Source
python -B -W error -m unittest tests.test_native_application tests.test_native_application_trial tests.test_native_application_report -v
```

The reader tests compile in a private directory, exercise the extension in a
child interpreter and remove the directory after that process exits. The
build test is skipped without explicit compiler selection. To use the reader
inside a research application, supply the existing `board`, its `key`, a
trusted QPC nanosecond function `now` and a fresh `build_path` of type `Path`.

```python
from verification.native_application import Reader, build
from verification.native_application_trial import timed

library, identity = build(build_path)
reader = Reader(board, library)
event = now()
begin, returned, validated, status, reply = timed(reader, key, event, now)
if status == "ok":
    timestamp = reply.value.utc
    uncertainty = reply.value.guard
else:
    timestamp = uncertainty = None
```

The build uses the adjacent source only. Never load a saved evidence image.
A lookup returns a provisional value. Retain a result only after the validation
return stamp has passed the expiry check. Do not retry a stale, busy, reversed,
revoked or replaced read as though it belonged to the original event. Revoke
on producer failure. Use QPC for ordering across revisions.

### Optional local comparison

Use a standard user session, reported AC, a 10 MHz QPC and existing private
parent directories. The first command takes about eight minutes. It uses
four synthetic-input periods, a separate power observer and one bounded CPU
worker in each middle period. It sends no packets. Monitor the four completion
lines and require `complete.json`. Ctrl+C stops foreground collection. Keep
partial data separate and never overwrite, resume or concatenate periods.

```powershell
python -B -W error -m verification.native_application_trial --execute --output runs/b13-001
if ($LASTEXITCODE -ne 0) { throw "Preserve the partial B13.1 directory" }
python -B -W error -m verification.native_application_report runs/b13-001 --output results/b13-001.json
```

The second command is offline. It checks the pinned sources and build hash,
power, schedule, both return times, all interval pieces and both generations.
Inspect `sufficient`, `p95_target`, `median_target` and `robust_candidate`
separately. The four `cells` split by workload and Windows read order. Eight
`orders` additionally split by which application reader ran first. The
`difference_ns` distribution uses native minus Python on paired successes.
`median2` is twice the median. For each successful call, `validation_span_ns`
measures from lookup return through the final validation stamp. The fields
`over_50us_before_validation` and `crossed_50us_during_validation` split the
total misses at that boundary. A timing pass cannot establish UTC accuracy.

Exit 0 means a complete diagnostic, 1 a numerical mismatch, 2 invalid input,
build or operational failure and 3 a hold, interruption or insufficient
coverage. Use fresh destinations. For rollback keep the Python reader,
exit the interpreter to release the native image and archive the source and
trial together. No permanent system changes require reversal.

## Experiment B13.2

Read the [plan](EXPERIMENT-B13.2.md) and [findings](FINDINGS-B13.2.md).
The offline study uses a fixed cohort. Use matching source files, Python
3.11+ and the full repository history. No compiler, administrator privileges,
active device, external time server or service control is needed. Never use
untrusted evidence folders. Keep all inputs and absolute timing coordinates
private. Supply the original completed artifacts.

- `$b1` is the B1 parent with `idle` and `loaded`. Each holds the 480 s
  observation file, plan and completion. Do not substitute a shorter run.
- `$trial` and `$watch` are the linked B8 trial and passive watch. The
  existing loader verifies the original native image as data only.
- `$pilot` is the 40-exchange QPC JSONL with original sibling files.
- `$checkout` points to the full Git checkout. `$s1` through `$s5` point
  to the five distinct station directories with the original request,
  sampler, observer, workload where present, and result evidence. Order is
  immaterial. The loader verifies pinned code before offline import.
- `$report` is a new JSON path under an existing private parent. From
  `research/utc_quorum` run

```powershell
python -B -W error -m unittest tests.test_holdover tests.test_stability tests.test_stability_study -v
python -B -W error -m verification.stability_study --b1 $b1 --trial $trial --watch $watch --network $pilot --wht $checkout --station $s1 $s2 $s3 $s4 $s5 --output $report
```

`clock_observer.stability` forms relative rate windows, integrates recorded
Windows adjustments from availability and evaluates station rate and phase
forecasts. `clock_observer.holdover` computes hypothetical deadlines and
solves the common-intercept problem. `verification.stability_study` checks
input identity, segments the series and writes a single aggregate report.

Inspect `b1` and `b8` by `horizon_ms`, `stations` by request `lag`, then
`pilot.models` and `sensitivity.rows`. The output uses ns, integer parts per
trillion (ppt) and, where indicated, parts per billion (ppb). Divide ppt by
1,000,000 for ppm. Divide `median2` by two before converting units. Signed
rates measure the named clock relative to nominal QPC. The observed or
predicted movement is elapsed time minus QPC elapsed. Errors use observed
minus predicted. `abs_p95` is nearest rank over magnitudes. `upper_ns` adds
the documented measurement allowances to the absolute residual.
`width_ppt` is a full width. Missing support produces null statistics.
Use `planned`, `missing_or_no_prior` and `crossed_or_invalid` to audit
exclusions. A null deadline in the hypothetical zero-growth row is unbounded
only under that assumption. It cannot be used to serve an application read.

Exit 0 means the study completed. Exit 1 indicates mathematical disagreement,
2 invalid inputs, operational failure or a reused destination, and 3 an
insufficient required lane. None qualifies UTC or changes a production
allowance. Revert only the B13.2 change and its generated research indexes
to roll back. The analysis leaves no service, driver or clock setting to restore.

## Experiment B13.3

Use the [independent reference runbook](REFERENCE-B13.3.md) for read-only
host discovery, the gated three-period local test, synthetic rehearsal,
private calibration, evidence freeze and held-out evaluation. See the
[plan](EXPERIMENT-B13.3.md) and [results](FINDINGS-B13.3.md) together.
The local trial uses a generated application epoch and temporary CPU load.
The offline study never queries an adapter. Neither changes a clock owner
or the live holdover policy.

## Experiment B14.1

The [equipment guide](HARDWARE-B14.1.md) gives the Windows package inventory,
offline comparison commands and exit codes. Read the [plan](EXPERIMENT-B14.1.md)
and [findings](FINDINGS-B14.1.md) before requesting hardware. The design study
cannot authorize an application release or change Windows time.

## Experiment B14.2

Read the [residual study procedure](RESIDUAL-B14.2.md) with its
[frozen design](EXPERIMENT-B14.2.md) and [findings](FINDINGS-B14.2.md).
The historical command writes an aggregate and exits 3 when the required
station evidence is insufficient. No forecast from this study can release
a timestamp or change the rate allowance.

## Experiment B14.3

Use the [SoC replay procedure](SOC-B14.3.md) for the public controls or
the exact five historical station sessions. The [plan](EXPERIMENT-B14.3.md)
and [results](FINDINGS-B14.3.md) keep station time separate from Windows
adjustments. The historical decision is held with exit 3.

## Experiment B14.4A

The [Windows persistence procedure](PERSISTENCE-B14.4A.md) separates
simulation, development and reserved validation. The [frozen plan](EXPERIMENT-B14.4A.md)
and [findings](FINDINGS-B14.4A.md) explain why a transient can have a
bounded contribution even when absolute clock error remains unknown.

## Experiment B14.4B

Use the [capture phase procedure](PHASE-B14.4B.md) to reproduce the
control or the five archived sessions. The [design](EXPERIMENT-B14.4B.md)
and [results](FINDINGS-B14.4B.md) retain the uncertainty policy. The
[supplement](PHASE-BOUND-B14.4B.md) addresses the limits of a perfect
capture timestamp at the existing sample spacing. Expect historical exit 3.

## Experiment B14.5

Use the [offline cadence procedure](CADENCE-B14.5.md) for generated
controls or replay of five original sessions. The [plan](EXPERIMENT-B14.5.md)
and [interpolation control](INTERPOLATION-B14.5.md) distinguish hypothetical
timelines from measurements. The [findings](FINDINGS-B14.5.md) explain
historical exit 3. No acquisition frequency or clock policy changed.

## Experiment B14.6A

The [capture identity guide](IDENTITY-B14.6A.md) covers the existing
station files, source requirements and expected historical hold. Read
the [plan](EXPERIMENT-B14.6A.md), [findings](FINDINGS-B14.6A.md) and
[supplement](IDENTITY-CONTROLS-B14.6A.md) before using any counter pair.

## Experiment B14.6B

The [delivery procedure](DELIVERY-B14.6B.md) replays controller and
observer timing offline. Expect historical exit 3. The
[plan](EXPERIMENT-B14.6B.md), [findings](FINDINGS-B14.6B.md) and
[coverage ceiling](DELIVERY-CEILING-B14.6B.md) distinguish observed
service from hypothetical earlier delivery and additional observations.

## Experiment B14.7

The [native handoff procedure](HANDOFF-B14.7.md) covers synthetic controls,
historical refusal and software-only measurements. Use the [primary design](EXPERIMENT-B14.7.md),
[quiet-period protocol](QUIET-B14.7.md) and [results](FINDINGS-B14.7.md)
to interpret the output. Historical exit 3 preserves the hold.

## Experiment B14.8A

Use the [saved-file replay](CLOCKS-B14.8A.md#offline-runbook) for the
Qualcomm catalog, archived ETLs and independent five-session clock study.
Read the [results](FINDINGS-B14.8A.md) before interpreting field names.
The [lab design](VERIFICATION-B14.8A.md) confers no acquisition authority.

## Experiment B14.8B

See the [notification procedure](NOTIFICATION-B14.8B.md) for generated
controls, a Windows timing run, file replay and historical refusal. The
[design](EXPERIMENT-B14.8B.md) and [results](FINDINGS-B14.8B.md)
separate signal timing from placement and clock qualification.

## Experiment B14.9A

Use the [offline source study](SOURCES-B14.9A.md) for generated controls,
the five station sessions and a separate saved-ETL comparison. Historical
exit 3 preserves both holds. Read the [findings](FINDINGS-B14.9A.md) and
[minimum evidence requirements](OBSERVABLES-B14.9A.md) before designing any
further experiment.

## Experiment B14.10A

The [transition study](TRANSITIONS-B14.10A.md) compares exact projections,
Python and C++ receipt-order decisions and a separate generated active-loop
benchmark. The [findings](FINDINGS-B14.10A.md) preserve both holds. Only
existing local data enter the two archive modes, which return 3.

## Experiment B14.11A

Follow the [availability replay](AVAILABILITY-B14.11A.md) to reproduce
partial checks, timing joins and current-time bounds. Historical results
remain unqualified, exit 3. Read the [findings](FINDINGS-B14.11A.md)
and [producer contract](PRODUCER-B14.11A.md) before any future design.

## Experiment B14.12A

See the [joint replay](JOINT-B14.12A.md#reproduction) for generated controls
and private Windows replay of the five verified sessions. Historical exit 3
keeps the [findings](FINDINGS-B14.12A.md) conditional. The [research
decision](DIRECTION-B14.12A.md) leaves all acquisition and publication gates intact.

## Experiment B14.13A

Follow the [motion replay](CORRECTIONS-B14.13A.md#reproduction) to recheck
the five recordings or run portable generated controls. Historical exit 3
keeps the [results](FINDINGS-B14.13A.md) conditional. The [reference
design](REFERENCE-B14.13A.md) does not authorize collection.

## Experiment B14.14A

The [forensic replay](FORENSICS-B14.14A.md#reproduction) uses either
generated controls or the five verified station archives. Historical
exit 3 preserves the conditional [findings](FINDINGS-B14.14A.md).
The [producer requirements](PRODUCER-B14.14A.md) are design evidence only.

## Experiment B14.15A

The [file-only procedure](ORDERED-B14.15A.md#reproduction) separates a
[saved-event search](PRODUCER-B14.15A.md) from the station replay and
generated reference controls. The [findings](FINDINGS-B14.15A.md)
leave both acquisition holds and the original publication policy intact.

## Experiments B14.27A and B14.27B

The [finality study](FINDINGS-B14.27A.md) shows what a consuming owner
needs beyond its local notice log. The [cost and queue study](FINDINGS-B14.27B.md)
uses saved P26 marks to locate strict deadline and first-free-slot thresholds.
See the [plan](EXPERIMENT-B14.27.md), [design](DESIGN-B14.27.md) and
[replay procedure](REPLAY-B14.27.md). No live finality source is qualified.

## Experiments B14.26A and B14.26B

The [evidence lifetime model](FINDINGS-B14.26A.md) names every selected
observation and the witnesses needed to carry it across the target. The
[single-scan comparison](FINDINGS-B14.26B.md) measures a bounded dispatch
selection and reads back the first queue slot after a stall. Use the
[technical plan](EXPERIMENT-B14.26.md), [design](DESIGN-B14.26.md) and
[offline procedure](REPLAY-B14.26.md). Results remain conditional on the
archived inputs and declared clock assumptions.

## Experiments B14.25A and B14.25B

The [second consumer](FINDINGS-B14.25A.md) rechecks permission before
retaining a private effect. The [buffered worker](FINDINGS-B14.25B.md)
limits which delayed validations it can add. Read the [study plan](EXPERIMENT-B14.25.md),
[design](DESIGN-B14.25.md) and [offline replay instructions](REPLAY-B14.25.md).
These experiments leave live acquisition, clock adjustment and publication unchanged.

## Experiments B14.24A and B14.24B

The [atomic intent study](FINDINGS-B14.24A.md) tests cancellation before
the notifier acquires the application lock. The [paired delivery trials](FINDINGS-B14.24B.md)
compare two consumers at the same 480 ms evidence cutoff. See the
[plan](EXPERIMENT-B14.24.md), [timing model](READINESS-B14.24B.md)
and [reproduction procedure](REPLAY-B14.24.md). No live policy changed.

## Experiments B14.23A and B14.23B

The [conditional sink](FINDINGS-B14.23A.md) orders private updates and notices.
The [paced consumer](FINDINGS-B14.23B.md) reports the difference between the
evidence cutoff, intended deadline and worker completion. Read the
[plan](EXPERIMENT-B14.23.md), [cutoff analysis](CUTOFF-B14.23B.md)
and [offline reproduction guide](REPLAY-B14.23.md). Neither changes live policy.

## Experiments B14.22A and B14.22B

Use the [plan](EXPERIMENT-B14.22.md) and [reproduction guide](REPLAY-B14.22.md).
The [separate authority channel](FINDINGS-B14.22A.md) protects a private
calculation after a delivered notice. The [native queue](FINDINGS-B14.22B.md)
dates earlier events. Neither changes the operational application clock.

## Experiments B14.21A and B14.21B

Use the [experiment plan](EXPERIMENT-B14.21.md) and [offline commands](REPLAY-B14.21.md).
The [expiry trials](FINDINGS-B14.21A.md) and [retrospective labels](FINDINGS-B14.21B.md)
use different targets. Delayed data cannot authorize a prior application action.

## Experiments B14.20A and B14.20B

Use the [protocol](EXPERIMENT-B14.20.md) and [replay commands](REPLAY-B14.20.md).
The [application comparison](FINDINGS-B14.20A.md) uses local CPU time and
private reversible calculations. The [physical study](FINDINGS-B14.20B.md)
uses saved traces and generated controls. Neither changes operational policy.

## Experiments B14.19A and B14.19B

See the [plan](EXPERIMENT-B14.19.md), [reproduction commands](REPLAY-B14.19.md),
[reader and revocation trials](FINDINGS-B14.19A.md) and
[Windows and physical evidence](FINDINGS-B14.19B.md). Real local sessions
and read-only inventory are finished. Neither is needed for generated tests.

## Experiments B14.18A and B14.18B

See the [protocol](EXPERIMENT-B14.18.md), [offline build and replay](REPLAY-B14.18.md),
[station measurements](FINDINGS-B14.18A.md) and [socket findings](FINDINGS-B14.18B.md).
Four authorized loopback sessions completed. Unit tests and replay need no
new traffic. Historical costs are bound to the original compiled image.

## Experiments B14.17A and B14.17B

Use the [protocol](EXPERIMENT-B14.17.md), [history and simulation procedure](ANCHORS-B14.17A.md#reproduction)
and [independent peer runbook](FINDINGS-B14.17B.md#runbook). Both sets of
controls run offline. Neither real peer activation nor a radio capture forms
part of the tests. Keep the original acquisition and publication gates.

## Experiments B14.16A and B14.16B

See the [common plan](EXPERIMENT-B14.16.md) and the
[station replay](PROGRESSION-B14.16A.md#reproduction).
The [Winsock controls](WINSOCK-NATIVE-B14.16B.md) use injected calls.
The [saved control](FINDINGS-B14.16B.md#reproduce-without-packets)
requires private evidence and never starts another exchange.
Do not use the B4 executable for reproduction.

## Exit codes and rollback

0 means the requested diagnostic completed with usable data. 2 indicates
a refused input, API setup failure or storage error. 3 means no tracked
interval, missing watched producer, empty grid or no usable joint window.
No exit represents qualification. Interrupted evidence stays unqualified.
No system rollback is needed. Stop this foreground observer with Ctrl+C
without disturbing either producer. An unfinished folder must not be
reused. The observer has no service, startup task or persistent setting.

Run `python -B -W error -m unittest tests.test_clock_observer tests.test_joint_clock`
for offline tests. Use the existing full repository and external suites
for regression coverage. Run the live observer only on the intended host.
