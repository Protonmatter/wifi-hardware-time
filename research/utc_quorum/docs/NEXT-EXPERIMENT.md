# Prospective campaign design

See [field results](FINDINGS.md) for the subsequent slow diagnostic and separate local measurements.

Updated for [specification](SPEC.md) revision 2.4 on 2026-12-17. The
original revision 2.2 proposal was corrected
for revision 2.3 after a third independent review found four
errors on this page: a count of judged windows, a reading of the probability
table, a "worst case" that was a median case, and a claim about detecting
roams. Each correction is marked where it was made. This is a proposal.
Nothing in it has been run and nothing in it is authorized to run: no
capture, no settings change, no purchase. Decisions D2, D3, D6, D7 and D8
(spec section 9) are yours, and this page does not make any of them.

## 1. Three questions, kept apart

| Question | Best evidence so far | Kind of evidence | What is missing |
|---|---|---|---|
| 1. How well is the station's TSF mapped onto QPC, and what ties it to the access point? | 2026-10-10: settled median half-width 158.371 microseconds (idle hour) and 164.172 (load hour), 9 of 9 criteria in three runs | Measured, and conditional on bounded rate, causal capture, one continuous TSF and station TSF equal to access-point TSF | The read point inside the roughly 250 microsecond capture window; any access-point or UTC calibration |
| 2. How tightly do independent sources agree at one QPC instant? | 2026-12-16 hour: span median 0.585 ms, under 1 ms in 54 of 59 windows, maximum 2.460 ms. Failed 3 of 4 criteria | Measured, on the system timescale, exploratory (profile declared after the run started) | Any run on the QPC timescale; a profile declared before the run |
| 3. How close is an application timestamp to independently validated UTC? | None | Nothing measured. The 7.2 ms radius is a conditional bound, not an error | An independent reference that does not share the Wi-Fi path |

A pass on one row establishes neither of the others. The October half-widths
and the December spans are not terms of one budget: they bound different
quantities under different assumptions, two months apart.

Everything revisions 2.2 through 2.4 added to the QPC path (the endpoint rule,
source independence, completion evidence, link coverage, the access point's
identity, the fewest agreeing operators) has been exercised on synthetic
data only.

## 2. Experiment A: the first declared QPC-timescale agreement campaign

No hardware, no elevation, no settings change. It needs D6 and D7, and a
fast roster of at least three operators that may be polled at the research
cadence (section 2.2).

**Question.** With Windows Time's own motion removed from the measurement, do
at least three independent operators agree within 1 ms, window after window,
on days and conditions fixed in advance?

**"At least three" is now what the code scores** (corrected in revision
2.3). A window forms when a majority of the eligible operators overlap, and
with three eligible that is two. Before this correction a run in which two
operators agreed and the third sat 40 ms away passed every criterion: the
review's fixture did, in 31 of 31 windows. A QPC profile now counts a window
only with the declared `min_agreeing` operators in the overlap. The default
is three. Strict campaign analysis excludes the two-operator diagnostic (spec P6). With a roster of exactly three, that means
all three must agree in a window for it to count, so one operator lost for a
minute costs that window. With four, one can be lost or outvoted and three
still agree.

**Why it is next.** The hour failed on the system timescale, and by the known
limit of profile v1 that failure cannot be assigned to the servers or to the
clock. Window 37 rules out steady drift and cannot rule out a discrete
adjustment (spec P8). Only a run that records QPC can separate them.

**Frozen before the first packet**, in a commit whose hash goes in the run
record:

| Item | What is fixed | Why |
|---|---|---|
| Roster (D6) | For each source: operator, host name, pinned address, expected stratum, its role (voter or monitor), and one sentence on why it is believed independent of the others. At least three voting operators that may be polled at the research cadence; four or more lets one be lost while three still agree | Names are labels. Independence beyond "different address, different operator" is a declaration (spec P4) |
| Source policy | Stratum 1 or 2, no smearing service, one vote per independent source, as the code already enforces | So a policy cannot be adjusted to the result |
| Schedule | Period, rounds, start times, and which runs are idle and which are loaded | So a run cannot be stopped when it looks good |
| Conditions | Power source, band, one access point, lid open, Windows Time left exactly as it is | One host, one link; nothing is changed for the experiment |
| Profile | A new profile ID on the QPC timescale, added as a new entry beside v1. Its limits and its `min_agreeing` are yours to declare. The capture names it (`probe.py --profile`), so the manifest carries the SHA-256 of the definition and a result under any other definition is exploratory | A limit chosen after the result is not a test |
| Campaign rule | How many runs, what counts as a unit, when the campaign stops, and what result means what (below) | So a campaign cannot be extended until it passes |
| Roles of runs | Which runs are shake-down (never judged) and which are qualifying | Anything learned from a qualifying run that changes the profile means a new profile ID and new runs |

**Held-out validation.** One shake-down run first, explicitly not judged, to
find operational faults: a server that refuses, a roster address that moved,
a completion record that does not match. Then the qualifying runs, judged
once each. The predict-then-admit residual (spec P14) belongs to Task 9,
which is held; this campaign judges agreement only.

**How many windows an hour gives** (corrected in revision 2.3). This page
said 55. With the grid as built it is 54. A run of 360 rounds at 10 s starts
its last round at 3,590 s. A window is judged only when it is closed by a
later exchange or recorded round start. The window from 3,540 s to 3,600 s stays open. Its
exchanges are reported as the tail and are not judged. That leaves 59
windows, of which the first 5 are `acquiring`, so 54 are judged. A 95%
criterion over 54 windows allows 2 over (`floor(54 / 20)`), the same
allowance as over 55.

A nominal `--rounds 361` run gives
60 windows and 55 judged, checked on synthetic rows. Six further rounds
(`--rounds 366`) give the same 55 with a margin for a late last round. The
round count belongs in the declaration; adding rounds after seeing where a
run ended is a new run. Revision 2.4 also records the final scheduled
round when every source has requested silence. The unobserved complete
windows still count against coverage. Actual overruns can change the grid.

**What the arithmetic can and cannot say** (corrected in revision 2.3). If
windows were independent with a fixed chance `p` of being under 1 ms, the
chance that one run passes that one criterion, and that six in a row do, is:

| `p` | One run, 54 judged | Six runs, 54 judged | One run, 55 judged | Six runs, 55 judged |
|---:|---:|---:|---:|---:|
| 54/59, about 0.915 | 15.31% | 0.00129% | 14.44% | 0.00091% |
| 0.95 | 48.92% | 1.37% | 47.68% | 1.17% |
| 0.97 | 77.97% | 22.47% | 77.18% | 21.13% |
| 0.99 | 98.30% | 90.23% | 98.22% | 89.77% |

These are exact binomial sums, recomputed for this revision. Four things
limit what they mean.

- **A system that exactly meets the limit usually fails this rule.** At
  `p = 0.95` the six-run all-pass rule fails about 98.6% of the time. The
  earlier sentence here, "one hour cannot tell 95% from 99%, and six can",
  was wrong as written: six passes in a row are likely only for a system
  well above the limit, and six runs with a failure among them do not show
  the system is below it. The rule is severe, not discriminating.
- **It is one criterion of four.** The table says nothing about coverage,
  the worst span or the bias range, and a run must pass all of them.
- **54/59 is one observation.** It is the share in one exploratory hour on
  the system timescale. It is not an estimate of `p` for a QPC-timescale
  campaign, for which nothing has been measured. The chance that such a
  campaign succeeds is not known and this table does not supply it.
- **Windows are not independent.** A bad minute tends to follow a bad
  minute, and conditions change between days. The effective number of
  independent units in an hour is smaller than 54 by an amount nobody has
  measured, so every figure in the table is more confident than the data
  would be.

**Two kinds of campaign, to be chosen before the first run.**

- *An operational demonstration.* "On these N declared runs, under these
  conditions, every run passed the declared profile." That is a statement
  about those runs. It is what six passing hours would support, and it is
  the wording the L2 claim in the specification uses.
- *A statistical target.* A statement about the system beyond the runs
  made, such as "the share of windows under 1 ms is at least 95%". That
  needs a hypothesis and its alternative, the two error rates, what counts
  as an independent unit (a window, a block of windows, a run or a day), a
  stopping rule fixed in advance, and a treatment of the dependence between
  neighbouring windows, for instance block-wise intervals. None of that is
  designed here, and the acceptance code computes none of it.

Six passing hours are the first kind. They must not be reported as the
second.

**Uncertainty budget to publish with each result.** Each term keeps its own
line and its own kind; they are not summed into one figure.

| Term | Size | Kind |
|---|---|---|
| Server's distance from UTC (root distance) | Per server, as advertised | Declared by the server |
| Path asymmetry, internet and Wi-Fi together | At most half the round trip | Causal bound |
| QPC rate error across `dx` | 100 ppm times `dx`: 3 ms at 30 s | Declared limit, not measured |
| Quantisation | 1 microsecond per end | Declared |
| Agreement span among voters | Measured per window | Measured |
| Error shared by every source (access network, Wi-Fi hop) | Unknown | Not observable in this experiment |

**What a pass would and would not mean.** A pass supports "agrees with a
quorum of N independent operators to within S, on these runs". It says
nothing about the last row of the budget, so it is not accuracy. The result
must come from `--campaign` with exit 0 and `campaign_pass=true`. Check
the profile, roster and conditions against the frozen declaration too.
A legacy replay cannot qualify (spec P7).

### 2.1 D7: the alternatives, without a recommendation

The pacer enforces 256 s per NIST address, whatever the period, and the
probe refuses to start a roster that holds a NIST host at a shorter period.
Two facts about the code as built apply to every row below.

- **The capture loop has one cadence.** It queries every target in each
  round and waits in line for each address's spacing, so a 256 s address in
  a 10 s roster slows every server to 256 s (spec P16, measured with a fake
  clock). None of the alternatives that keep NIST can be run by listing NIST
  in the roster. A monitor needs the schedule proposed in section 2.3, which
  is not built.
- **A host needs three valid exchanges in a window to be considered.** The
  count is per host. Exchanges with different hosts of one operator are not
  added together.

| Alternative | What it does to the experiment | What it costs |
|---|---|---|
| NIST as a slow monitor | NIST is queried once per 256 s and recorded. With one exchange per four windows it never has three in a window, so it never votes; three other operators must | NIST stops being a voter. About 14 NIST exchanges per hour remain for comparison with the earlier data. Needs section 2.3 |
| NIST left out of fast runs | The roster holds only sources that may be polled at the research cadence | No continuity with the server the project started from. Needs nothing new in the code |
| Longer windows so NIST can vote | Three ideal 256 s samples span 512 s. A 768 s window covers every phase at that exact cadence. Real delays can require a longer window. At 768 s, 30 judged windows plus five acquiring require at least 7 h 28 min. Clock-motion growth at half such a window is 38 ms | A new declared window, so a new profile; the conditional bound becomes very wide; the point estimate leans on the fitted rate across 13 minutes. The whole roster would run at 256 s unless section 2.3 is built |
| Several NIST addresses, each at 256 s | More NIST exchanges per hour, and no NIST vote: each address is its own host with at most one exchange per 60 s window, so none reaches three, and the hosts of one operator are not pooled. All of them are in any case one operator and one vote | It does not make NIST a voter at this window, so it buys monitoring only. Whether spreading load across NIST's addresses honours the request is a question of policy toward NIST, not of code. NIST's published guidance should be read again before this is considered; it was not re-read for this page |

### 2.2 What the fast roster needs

The recorded hour had three operators that could vote, and NIST was one of
them. The roster's other sources are kept out by the source policy: two
smear leap seconds and two answered at stratum 3 or 4. Replayed in memory
with the NIST rows removed, the same hour has 59 windows, two eligible
operators in each and no window formed, because the policy needs three. So
neither of the first two alternatives above can be run with the roster used
so far.

For 60 s windows Experiment A needs, under D6 and separately authorized, a fast
roster of at least three operators other than NIST, each of which may be
polled at the research cadence under its own published terms, each at
stratum 1 or 2, and each declared independent of the others with a reason.
Four gives redundancy. With three, every window in
which one operator times out or is outvoted fails to count (`min_agreeing`),
and the recorded hour lost 56 of 360 queries to one operator's timeouts. No
candidate is named here. Choosing operators means reading each one's usage
policy, which is a network activity and a decision, and neither was done for
this page.

### 2.3 A monitor on its own schedule (proposal; not built)

A design for the first alternative, so that a slowly paced source can be
recorded beside a fast roster without touching the fast roster's timing.
Nothing below exists in the code. It is written so that it can be reviewed,
and built test-first with a fake clock, before any packet is sent.

**The requirement.** Adding or removing a monitor must not change when any
fast server is queried, which fast rows are written, or any window's
selection, estimate or bound in deterministic simulation. Reject a
monitor that would share a pinned address with a voter. The two roles
would otherwise share pacing and stop requests. A monitor that cannot fit
is skipped. A timeout and a margin cannot guarantee a real scheduling
deadline. Record overruns and test the actual timing separately.

**Roster.** An explicit roster file replaces the list of names on the
command line. One entry per source: `name`, `operator`, `address` (pinned
before the run and checked against a mocked resolver in tests), `role`
(`voter` or `monitor`) and `min_interval_s`. A voter's interval is the run's
period. A monitor's is its own and is never less than what its operator asks
(256 s for a NIST host, enforced as now). The manifest records the roster as
declared, and the completion record binds the manifest's bytes.

**Schedule.** Each round keeps its shape: the fast queries, in shuffled
order, then the hop timing and the conditions snapshot, then the sleep to
the next round. A monitor is considered only in the idle stretch after the
round's fast work, and at most one per round:

```text
round start (the fast roster's period decides this, and nothing else does)
  fast queries, as now            waits only on fast addresses
  hop timing, conditions          as now
  for the monitor longest overdue:
      due        = now >= its last send + its min_interval_s
      fits       = now + timeout + margin <= next round start
      if due and fits: query it, write its row
      else:            leave it for a later round, and count the deferral
  sleep to the next round start
```

`pacer.wait` is never called for a monitor: a wait is what holds the loop
today. The pacer is asked whether the address is due, and the answer "not
yet" costs nothing. The margin covers the write and the flush; 0.5 s is a
starting value to be declared, not a measured one. If the fast work of a
round overruns, there is no idle stretch and the monitor is deferred, so a
congested network sheds monitor queries first.

**Rows and rounds.** A monitor row carries the round in whose idle stretch
it was sent and `role: monitor`. Completeness accounting counts the rows
owed by voters exactly as now and owes nothing for monitors: a monitor's
rows are reported (sent, answered, deferred) and their absence is not a
missing exchange. This is a change to the admission and completion rules and
needs its own tests, including that a monitor row cannot stand in for a
missing voter row.

**Voting.** A source with `role: monitor` is excluded from source selection
by its declared role, before any counting, and is listed under `sources
excluded from voting` with that reason. Today a slow source fails to vote
only because it lacks three exchanges in a window. That is an accident of
the window length, and at a longer exploratory window it would start voting.
A monitor also never contributes to the fitted rate, grid endpoints or
gap detection. A stratum 3 name in older replay data retains the existing
exclusion rules.

**Kiss-o'-death.** A monitor told to stop is silenced for the run, as a
voter is. Shared addresses must have been refused before the run.

**Tests that must exist and fail first**, all with a fake clock and a fake
query function, sending nothing:

1. The fast roster's send times with a monitor in the roster are identical,
   to the tick, to its send times without one, over at least 100 rounds, for
   every shuffle order tried. This replaces the characterisation test
   `OneLoopOneCadence` in `tests/test_probe.py`, which pins the present
   blocking behaviour.
2. The same with the monitor's query taking its full timeout every time.
3. A round whose fast work overruns the period sends no monitor query, and
   the next round starts when it would have.
4. Two queries to one monitor address are never closer than its interval,
   over a long run with random fast-query durations.
5. With the monitor rows removed from a run file, every window's members,
   estimate, span and bound are equal to those with the rows present.
6. A monitor never appears in `members`, `bound_voters` or `point_voters`,
   at any window length.
7. Completion: a run with every voter row and no monitor row is complete; a
   run missing one voter row is not, however many monitor rows it has.
8. A roster that gives a NIST host the role `voter` at a period under 256 s
   is still refused, with no flag to override.
9. A kiss-o'-death to a monitor stops the monitor and leaves the fast
   roster's timing unchanged. An overlapping address is refused before any query.

**What the tests cannot show.** A fake clock shows the schedule is
independent. It cannot show the radio is. A monitor query in the idle
stretch is still traffic on the same link, and it may wake the radio or
occupy the path just before the next round. Whether it changes the fast
roster's contamination is an empirical question for the matched comparison
(spec P10): runs with and without the monitor, alternated, compared path by
path. Until that is done, a campaign that includes a monitor should say so,
and a campaign that wants no such doubt leaves the monitor out.

**What this does not decide.** Whether NIST is kept at all (D7), which
operators vote (D6), and whether a monitor's data is worth its place. The
proposal only removes a mechanical obstacle to one of the alternatives.

## 3. Experiment B: four clocks on one counter

The [local observer and offline comparison](LOCAL-CLOCK.md) are implemented.
The joint live experiment remains held. The TSF sampler needs separate
authorization, elevation and ETW. The NTP campaign still needs an approved
roster and schedule. The short A0 run had no simultaneous station TSF.

**Idea.** Record, against one QPC counter in one process epoch: the Windows
system clock (already bracketed, spec P1), the station TSF (the October
sampler, one sample per second), and the NTP quorum. Each pair sees a
different subset of what can go wrong.

| Event | System clock minus QPC | TSF minus QPC | Quorum (UTC) minus QPC |
|---|---|---|---|
| Windows Time steps or slews the system clock | Step, or change of slope | Nothing | Nothing |
| QPC's oscillator changes rate (temperature, load) | Change of slope, until Windows Time reacts | Change of slope | Change of slope, resolved slowly |
| Access point's oscillator changes, a roam, a TSF reset | Nothing | Step or change of slope, if larger than the sample's uncertainty; otherwise nothing visible | Nothing, unless the path changes too |
| One time server is wrong | Nothing | Nothing | One operator leaves the others |
| The host stalls | The read bracket widens | The capture window widens | One side of one exchange lengthens |
| Asymmetry shared by every server | Nothing | Nothing | A constant shift can mimic offset and a changing shift can mimic rate |

The last row is why this experiment cannot replace a reference.

**What the two tracks give each other.**

- *Oscillator behaviour.* TSF against QPC compares the tablet's counter with
  station TSF. Interpreting that as AP time requires the station-to-AP assumption. Each settled sample is an
  interval, and the widths vary: in October the median half-width was 158 to
  164 microseconds and the largest was 430 (idle) and 485 (load). Two
  intervals 60 s apart bound the relative rate over that minute to the sum
  of their half-widths divided by 60 s. For two median-sized intervals that
  is 5.3 to 5.5 ppm. For two at the loaded maximum it is 16.2 ppm. (This
  page called about 5 ppm "the worst case"; it is the median-sized case, and
  the third review corrected it.) The uncertainty for any pair has to be
  computed from that pair's own two intervals, not from a typical width, and
  a fit over many samples needs its own stated assumptions before it is
  credited with doing better. The network estimate can include a bias
  shared by every operator. Its movement relative to QPC therefore cannot
  by itself calibrate the 100 ppm rate or 2 ppm holdover assumptions.
- *Clock continuity* (corrected in revision 2.3). This page said a roam or
  reassociation "shows in TSF within a second" and that the October identity
  monitor could supply link-change events at that grain. Neither is
  established. A TSF sample each second can show a discontinuity only if the
  new access point's timer differs from the old one's by more than the
  sample's own uncertainty, and nothing measured says how often that holds:
  a roam between access points with close timers, or a reset that lands
  near the old value, would pass unseen. The identity monitor in the October
  work records the adapter and driver identity about every 30 s. It was
  built to notice a changed adapter, not a changed access point, and it has
  no access-point clock to compare against. So the link evidence a combined
  run would have is what the probe already records: a snapshot every 60 s
  (spec P15), now with the associated access point's identity or none. A
  roam and return inside one 60 s gap is not detectable by either track.
  Detecting roams at a finer grain would need an event source that has not
  been identified or tested. The bracketed reads can flag some wall-clock
  movements against QPC. In a tight-bracket simulation a 4 ms step went
  unflagged and a 6 ms step was detected. The readings do not identify
  Windows Time as the cause or pinpoint a change between samples.
- *Application timestamps.* An application stamps an event with QPC. The
  quorum maps QPC to UTC with a wide conditional bound; TSF maps QPC to the
  access point's time with a narrow one. They are different destinations.
  They would meet only if the access point's own time were tied to UTC, which
  is the blocked access-point reference design.

### What two identical packet histories can tell us

Write the quorum clock as `N(q) = UTC(q) + b(q)` on counter time `q`. If
both rates use the same instants and weights, subtracting the slope of
`N − q` from the slope of `station TSF − q` leaves the slope of
`station TSF − UTC` minus the slope of the shared bias `b`. A varying
bias survives this subtraction. If the fits use different samples or
weights, compare the series on a common grid before interpreting a slope.

The offline test `CommonDelay.test_same_packets_two_feasible_utc_histories`
constructs a 10 ms exchange with no server dwell. Let `q` be the midpoint
in seconds since the first send. All three servers give the same stamp
`q + q × 10⁻⁶` relative to an arbitrary epoch.

1. UTC follows the counter exactly. The forward delay is 5 ms plus `q`
   microseconds and the return delay is 5 ms minus `q` microseconds.
   Both legs stay positive for the full hour.
2. UTC gains 1 µs per counter second. The server event is exactly at the
   counter midpoint, with equal forward and return delays.

The observable local readings and server stamps coincide in both cases.
At the last judged midpoint, `q = 3510 s`, the two possible UTC values
are 3.510 ms apart. By the triangle inequality any single estimate from
those inputs has error at least 1.755 ms in one of the two cases.
Every window has zero voter span. The computed interval contains both
histories, including the opposite-sign construction. This is a synthetic
example about what the observations identify. It places no measured
lower bound on the accuracy achievable on this tablet.

**Analyses to declare before such a run, all exploratory at first.**

1. The relative slope between station TSF and the network estimate. List
   separately the assumed station-to-AP relationship and the possible
   contribution from a changing shared bias. Neither is resolved here.
2. Each detected discontinuity of system clock minus QPC, with its time bracket, set
   beside the windows whose span exceeded 1 ms on the system timescale. This
   is the window-37 question asked directly.
3. The residual of TSF minus QPC about a straight line within each 60 s
   window, as a measured statement about wander at that interval, with each
   sample's own interval carried through and not replaced by a typical
   width.

A result of analysis 3 must not narrow any bound in the run that produced it.
If it is ever to replace the 100 ppm allowance, that is a new declared
profile and new runs.

**A check on the experiment itself.** The TSF sampler flushes traces every
second and the probe adds traffic. Before trusting a combined run, compare
NTP contamination with and without the sampler running, using the matched
comparison (spec P10), alternating the arms.

## 4. Experiment C: the reference that question 3 needs

Held, with Tasks 7 and 8. Needs D2, D3 and D8.

- The reference must reach the tablet by a path that does not include the
  Wi-Fi hop under test: Ethernet to a GNSS-disciplined server on the wired
  LAN, or a pulse-per-second signal timestamped on the tablet itself. A
  reference seen only over Wi-Fi shares the hop's asymmetry with every
  server, and the residual would cancel exactly the error being looked for
  (spec P12).
- A pulse timestamped through USB carries the USB polling latency. That
  latency has to be measured and stated as part of `U_ref`; it is not known
  for this tablet.
- The reference never votes, never enters source selection, never sets the
  rate, and never supplies a calibration to the run it judges. Calibration
  and validation are separate runs.
- The criterion is `|residual| + U_ref + wired allowance <= 1.0 ms`, with
  `U_ref` at most 0.05 ms and justified, not assumed.

Until such a run exists, the wording "accurate to UTC" is not available.

## 5. What a consumer would be handed

For the held Tasks 9 and 10. Every estimate carries, separately:

| Field | Meaning |
|---|---|
| Measurement instant | The QPC instant the window's value refers to |
| Availability instant | The QPC instant after which the value existed. It is later than the measurement instant by at least half a window, since a window is known only once it has closed |
| Prediction time | The instant the consumer is asking about. A prediction uses only values available before it |
| Expiry | The instant after which the value must be reported as stale |
| Uncertainty | Three numbers, never merged: the conditional bound radius, the agreement span, and the calibrated half-width, which stays null until experiment C |
| Reset | A link change, a sleep, a counter discontinuity or a restart starts a new epoch, and nothing is carried across it |

This is the same shape as the two-phase TSF timestamps in `userspace-clock`:
an answer available at once from what has already arrived, and a settled
answer once later evidence brackets the event. A quorum estimate for an
instant inside two formed windows is the settled kind; one for an instant
after the last available window is provisional and widens with age.

## 6. The smallest next decision

D6: whether to look for a fast roster of at least three, preferably four,
operators other than NIST that may be polled at the research cadence
(section 2.2). The 60 s design requires this because the recorded roster
has only two operators besides NIST that the source policy admits. A
longer-window design would need a separate policy and implementation. D7 then
decides whether NIST is left out or kept as a monitor, and only the second
needs section 2.3 built. Experiment B needs your authorization to run the
TSF sampler, and experiment C needs D2, D3 and D8.
