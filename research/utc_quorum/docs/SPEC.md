# Sub-millisecond UTC over Wi-Fi by server quorum: specification

Spec ID `WHT-UTC-Q-1`, revision 2.4, 2026-12-17 (America/New_York). Draft for review.
Section 12 records the changes and remaining limits. Revision 2.4 governs campaign qualification.

This document says what must be true, the logic that makes it true, why that
logic was chosen, and which part of the overall problem each piece solves. The
[runbook](RUNBOOK.md) covers operation. This is the revision 2.4 design record.
See the [field results](FINDINGS.md) for observations that postdate the design.

Nothing here authorizes a clock change, a settings change, a purchase or a
publication. Those are separate decisions, listed in section 9.

## 1. The claim we want to be able to make

> On this tablet, over Wi-Fi, a timestamp read at a declared QPC instant is
> within 1,000 microseconds of UTC, and this holds on every qualifying run
> against a quorum of stratum 1-2 servers from at least three operators.

Two words carry the weight.

- **Accuracy** is distance from UTC. It is not how tightly the clock follows one
  server, and it is not timestamp resolution.
- **Repeatable** means a run passes criteria written down before it started, on
  different days, under idle and load, and after the Wi-Fi link has changed.

The starting point is one server (`time-a.nist.gov`), a Windows Time status
line reading `Phase Offset: 0.0000001s`, and a result that comes and goes.

## 2. The big picture: one chain, seven error terms

Time reaches an application through a chain. Each link adds an error. A piece
of this design exists only because it removes, bounds or measures one of them.

```text
UTC -> server clock -> internet path -> modem/router -> access point
    -> Wi-Fi hop -> Wi-Fi chip + host stack -> QPC counter -> application
```

| Term | What it is | Size seen or expected here | Piece that deals with it |
|---|---|---|---|
| E1 | Server's own distance from UTC (root distance) | 0.02 to 5.3 ms reported by servers in run 1 | P3, P4 |
| E2 | Internet path asymmetry: outbound and return delays differ | Unknown. Bounded only by delay/2 = 2.4 to 22 ms | P5 bounds it, P12 measures it |
| E2c | The part of E2 shared by every server (modem, ISP access network) | Unknown, and invisible to any server-to-server comparison | P12 only |
| E3 | Wi-Fi hop asymmetry | Unknown. Hop round trip is 2 to 5 ms | P9, P11, P12 |
| E4 | Host timestamping: time between the software stamp and the radio | Tens to hundreds of microseconds, unmeasured | P11 (jointly with E3) |
| E5 | Local oscillator drift between measurements | Rate offset up to tens of ppm; wander unmeasured | P13, P14 |
| E6 | Contaminated exchanges: one direction delayed by 10 to 50 ms | About 25% of exchanges in run 1 | P2 removes it, P9/P10 find its cause |
| E7 | Read cost and quantization | 100 ns resolution | P1 |

E6 is why the result is intermittent. E2c is why a quorum alone can never prove
accuracy. Everything else is bookkeeping around those two facts.

## 3. Four levels of claim

Every result is labelled with exactly one level. A higher level needs strictly
more evidence. This mirrors the TSF work, where model half-widths, residuals and
`physical_bound_proven` are never merged into one number.

| Level | What it states | Evidence it needs | Status | Wording allowed |
|---|---|---|---|---|
| L0 Tracking | The clock follows one source's filtered samples | Windows Time status | Observed | "tracks its source" |
| L1 Bounded | UTC lies inside an interval, provided a majority of the voting operators' intervals are correct | Causal intervals and the majority-compatible region (P1-P5) | Hour run: +/- 7.2 ms median per window about the quorum median. Revision 1 quoted +/- 2.9 ms, which was the tightest overlap and not a bound | "within X if a majority of operators are right" |
| L2 Agreement | Independent operators' best estimates agree within S, window after window | L1 plus windows and predeclared acceptance (P6, P7) | Hour run: span p50 0.59 ms, under 1 ms in 91.5% of 59 windows; failed profile v1 (section 7) | "agrees with a quorum to within S" |
| L3 Calibrated | The estimate is within R of an independent reference | L2 plus a reference with its own stated uncertainty (P11-P13) | Not started; needs hardware | "accurate to UTC within R" |

The sentence in section 1 is an L3 sentence. Software alone reaches L2.

## 4. Notation

One NTP exchange has four timestamps: `t1` client send, `t2` server receive,
`t3` server send, `t4` client receive. `q1` and `q4` are QPC readings taken with
`t1` and `t4`.

- Offset `theta` = server time minus local time. Positive means the tablet is behind.
- Delay `delta = (q4 - q1) - (t3 - t2)`: time on the path, both directions.
- Root distance = `root_delay/2 + root_dispersion`, from the server's reply.
- Window: a fixed 60 s slice of a run. Voter: a server allowed into the quorum.
- Operator: the organization running a server. Contaminated: an exchange whose
  delay exceeds that server's best by more than 5 ms.

## 5. The pieces

Each piece lists its requirement, logic, reasoning and the term it addresses.
"Today" means the behaviour exists in `probe.py` / `analyze.py` now.

### P1. One exchange becomes one causal interval

- **Requirement R1.** Record `t1, t4` (system UTC, 100 ns resolution), `q1, q4`
  (raw QPC), `t2, t3`, stratum, leap indicator, reference ID, root delay, root
  dispersion, the server name, the IP pinned for the run, the round, and the
  interface and label in use. Reject and record, never drop silently.
- **Logic.** Causality gives a hard interval with no symmetry assumption:

  ```text
  theta in [t3 - t4, t2 - t1]         width = delta
  midpoint = ((t2 - t1) + (t3 - t4)) / 2
  midpoint error = (outbound delay - return delay) / 2,  so |error| <= delta/2
  ```

  A reply is valid only if it echoes our `t1` as its origin, is mode 4, has
  stratum 1 to 15, a leap indicator other than 3 and a non-zero transmit time.
  Stratum 0 is a kiss-o'-death: stop querying that server for the run.
- **Why.** The interval is the only statement an exchange supports without
  assumptions; your `userspace-clock` design states the same rule. The origin
  echo rejects stale and spoofed replies. `GetSystemTimePreciseAsFileTime` is
  used because the ordinary system time advances in coarse ticks. Delay is
  taken from QPC so a clock slew or step during the exchange cannot corrupt it.
  One connected UDP socket per query means the kernel discards datagrams from
  any other source.
- **Solves.** Turns raw packets into evidence. Bounds E2, E3, E4 together;
  addresses E7.
- **Revision 2: one clock pair per interval.** An interval's two ends and its
  width come from the same readings. On the system timescale `lo = t3 - t4`
  and `hi = t2 - t1`. On the QPC timescale `lo = t3 - q4` and `hi = t2 - q1`.
  Revision 1 put a width taken from QPC around a midpoint taken from the
  system clock. Those are read at different instants (`t1` before the request
  is built, `q1` just before the send), so the result can exclude the truth:
  with equal clocks and a 3 ms pause between the two reads, the causal
  interval is `[-1, 4]` ms and revision 1 gave `[0.5, 2.5]`. On three schema v2
  exchanges the two widths differed by 28 to 60 microseconds. Schema v1 runs
  kept only the midpoint and the QPC delay, so their widths stay as recorded
  and are marked `legacy`.
- **Revision 2: admission.** A reply is also rejected when its receive time is
  zero, when `t3 < t2`, or when the server's stated processing time exceeds
  the elapsed time measured here (a negative delay). On replay, a successful
  schema v2 row must carry all six times; derived values are recomputed from
  them. An unknown schema, two schemas in one file, or a malformed line other
  than the last is a defect, and a run with defects is not judged.
- **Revision 2.1.** Replay applies the same admission as capture: stratum
  outside 1 to 15, an unsynchronised leap flag, a negative root distance or a
  negative delay is rejected; a repeated row is a defect, so three copies of
  one exchange cannot stand in for three exchanges. A time more than 7 days
  from the rest of the file is a defect.
- **Revision 2.2: an interval is two facts at two instants.** The reply left
  the server before it arrived here, so at QPC instant `q4`, UTC minus QPC is
  at least `t3 - q4`. The request left here before the server received it, so
  at `q1`, UTC minus QPC is at most `t2 - q1`. Those are statements about two
  instants, up to the timeout apart. Revisions 2 and 2.1 treated both as
  holding at the midpoint `(q1 + q4)/2`. P8 gives the rule that replaces
  that. Each end also gets 1 microsecond (`QUANT_NS`) for quantisation: QPC
  ticks at 10 MHz on this tablet (100 ns), times are converted to whole
  nanoseconds, and NTP timestamps are rounded to 2^-32 s. One tick of a
  counter slower than about 1 MHz would exceed the allowance, so a run whose
  manifest gives a counter under 1.1 MHz cannot qualify (outcome 3); the
  window arithmetic itself does not know the frequency. The allowance is
  declared, not measured; an independent check found the smallest margin of
  an honest interval to be 90 ns at 1.1 MHz.
- **Revision 2.2: replay admits only what capture could have written.**
  Required fields are checked before any default is applied: a successful
  row without `offset_s`, or a row without `round`, is a defect, not a zero.
  Types are exact (`"1"` is not `1`, `true` is not `1`), leap is 0 to 3 and
  stratum 0 to 255. There is one row per server, interface and round, and
  round numbers follow time. A run with a defect is not judged (outcome 2).
- **Revision 2.2: the clock reads are bracketed.** Capture contract 2 reads
  QPC on both sides of each system-clock read and stores the two gaps
  (`wq1_ns`, `wq4_ns`). P15 uses them.
- **Status.** Built (Tasks 2 and 11, and revision 2.2). Schema v1 runs keep
  their recorded widths and are marked as such in every result.

### P2. Keep the minimum-delay exchange per server per window

- **Requirement R2.** A server's estimate for a window is its lowest-delay valid
  exchange in that window. Fewer than 3 valid exchanges means no estimate.
  Compare QPC delays in exact nanoseconds. For v1 use the recorded delay.
  At equal delays take the earliest send on the grid clock, then round and
  interface in ascending order. Equal-width hosts in an operator vote are
  ordered by canonical host key and original name. Window calculations
  visit server names in sorted order to keep the slope sums repeatable.
- **Logic.** Half-width `h = delta_min/2 + root distance`. The number of
  exchanges per window `K` is sized so a window with no clean exchange is rare:
  `p^K <= 0.001`, where `p` is the contamination rate. With `p = 0.29` (worst
  voter in run 1), `K = 6`.
- **Why.** Extra delay is never negative and lands in one direction, which
  shifts the midpoint by half of it. Run 1 shows this directly: the slope of
  offset against delay was -0.53 to -0.42 for most servers, exactly the
  signature of return-path delay. The lowest-delay exchange has the least room
  for that error. Averaging is wrong here because contamination is one-sided;
  it would import the bias instead of removing it.
- **Solves.** E6, the cause of intermittency. Windows Time takes one exchange
  per 64 s, so about one poll in four hands it a 5 to 25 ms error.
- **Limit.** This removes *extra* asymmetry. The fixed asymmetry of the best
  path (E2, E3) is untouched.
- **Status.** Today.

### P3. Count the server's own uncertainty

- **Requirement R3.** Root distance is added to every half-width.
- **Why.** It lets stratum 1 and stratum 2 servers be compared honestly. A
  stratum number is a hop count, not a quality figure: in run 1 the stratum 3
  server had the shortest path (4.8 ms) but reported 5.3 ms of root distance.
- **Solves.** E1. **Status.** Today.

### P4. Who may vote

- **Requirement R4.** Stratum at most 2. Leap-smearing services never vote. One
  vote per operator, cast by that operator's tightest interval. Fewer than
  three voting operators: decline.
- **Why.** Stratum 1-2 is the stated scope. Smearing services deliberately
  differ from UTC for about a day around a leap second; excluding them always
  avoids depending on a leap-second calendar. Several hosts steered to one time
  scale share one failure, so counting hosts would let one operator outvote the
  rest. Three is the smallest group in which one wrong operator can be outvoted.
- **Solves.** E1 and correlated server failure. Non-voting servers are still
  recorded as monitors.
- **Revision 2.1.** Smearing is decided per operator, not per host name, so a
  second host of a smearing service cannot vote. A server given as a bare
  address has no operator and never votes; it is recorded as a monitor.
- **Revision 2.2: one vote per independent source, not per name.** The
  operator is derived from the host name, and a name is a label typed by
  whoever starts the capture. Three names that resolve to one address are one
  clock. Per run, a name does not vote if its address is not recorded, if it
  was reached at more than one address, or if its address was also reached
  under another operator's name; among one operator's names at one address
  the first by name stands. Only names that could vote are weighed (at least
  one accepted reply at stratum 1 or 2), so a stratum 3 monitor at a voter's
  address changes nothing. A smearing service's name at a voter's address
  does exclude the voter: the address cannot belong to both, so neither
  votes. Excluded names are listed in the result with the reason.
- **What that does not show.** Two different addresses can still be one clock:
  anycast, one reference feeding several operators, one upstream. Reference
  IDs are recorded but not used to decide this, because a stratum 2 server's
  reference ID names an upstream that is often private. Independence beyond
  "different addresses, different operator names" is declared in a roster
  (decision D6), not measured.
- **Status.** Built (Tasks 1 and 11, the whole-branch fix pass, and revision 2.2).

### P5. The majority-compatible region (L1)

- **Requirement R5 (revision 2).** With `n` voters and `m = floor(n/2) + 1`,
  report every offset that at least `m` voter intervals contain: the
  majority-compatible region. It can be more than one piece; report the
  enclosing interval `[L, H]` and the number of pieces. The point estimate `c`
  is the median midpoint of the voters in the deepest overlap. The half-width
  quoted beside `c` is the radius `max(c - L, H - c)`, never half the width of
  an interval centred somewhere else. Record the eligible voters and,
  separately, the members of the deepest overlap.
- **Logic.** Sweep the interval endpoints keeping a coverage count; the region
  is wherever coverage is at least `m`. If at least `m` voters are correct, the
  true offset lies inside all of their intervals, so coverage there is at
  least `m`.
- **Why (this corrects revision 1).** Revision 1 reported the deepest overlap
  and called it a bound. It is not one. Take a true offset of 0, two correct
  voters `[-10, 10]` and `[-9, 9]` ms, and one wrong voter `[4, 5]` ms. The
  deepest overlap is `[4, 5]` and excludes the truth; the majority-compatible
  region is `[-9, 9]` and contains it. A wrong voter nested inside the correct
  ones makes the deepest overlap deeper and narrower, which is the opposite of
  what a bound should do. The deepest overlap still answers a useful question,
  "where do the most voters agree", so it supplies the point estimate.
- **What the bound is conditional on.** Each voter's interval is its causal
  interval widened by the root distance the server itself advertises. The
  bound holds if a majority of those are correct. It certifies nothing
  independently; that is P12.
- **Solves.** The L1 claim, and protection against a wrong or hostile server.
- **Limit.** In the hour run the radius was 6.8 to 8.3 ms (median 7.2), and
  all three operators agreed in all 59 windows. Apple's interval sat inside
  the other two every time and so decided revision 1's figure; the region is
  decided by the wider NIST interval. This level only catches errors of many
  milliseconds. Sub-millisecond disagreement is P6's job.
- **Revision 2.2: which host speaks for an operator in the bound.** On the
  QPC timescale, revision 2.1 chose each operator's tightest host among
  intervals that had already been moved with the fitted rate, so the bound
  depended on the rate it was meant to be independent of. For the bound,
  each operator is now represented by the host whose conservative interval
  at the window's instant (P8) is narrowest, ties by name. The point
  estimate, the members and the span still use the fitted intervals. The
  result records both sets (`bound_voters`, `point_voters`).
- **Revision 2.2: what "a majority of operators are right" means.** The
  narrowest host speaks for its operator, so an operator is right only if
  that host is. One wrong host that advertises a small root distance makes
  its whole operator wrong. Three right hosts of five, with a right host at
  every operator, is therefore not the condition: with two operators each
  spoken for by a wrong narrow host, the bound misses the truth, and a test
  pins that. Stated exactly, the condition is that a majority of the
  selected operator representatives supply correct intervals. A majority of
  all hosts being correct is a weaker condition and does not give the bound.
  Keeping the union of an operator's hosts' intervals, instead of selecting
  one, would hold under a weaker assumption and give a wider bound.
  Selecting the widest host would not: a wide interval can still be wrong,
  and revision 2.2 was mistaken to name it beside the union. Any such
  alternative is a separate research policy and is not adopted here.
- **Revision 2.2: the point estimate can lie outside the bound.** They are
  computed from different intervals on purpose. In an independent stress
  test this happened in 1,819 of 24,802 formed synthetic windows (7.33%).
  The radius is taken about the point estimate and reaches the far end of
  the enclosing interval (it fell short in none of those windows), so the
  L1 statement holds, and the result shows the state as it is: `bound_lo_s`
  and `bound_hi_s` then have the same sign.
- **Revision 2.3: clamping is not a repair.** Revision 2.2 said a consumer
  wanting a value the bound allows "must clamp it". That is not enough. When
  the voters split, the region has several pieces (`bound_pieces` above 1),
  and a point clamped to the enclosing interval can land in a gap between
  them, where no majority is compatible. A consumer that needs a supported
  point must project onto an actual compatible piece, keep the original
  estimate beside it, and recompute the radius about the new point. Nothing
  in this package does that: a result carries the enclosing interval and the
  number of pieces, not the pieces.
- **How to read the hour's 7.2 ms.** It is the median, over 59 windows, of
  the radius on the system timescale, from schema v1 widths (recorded from
  the QPC delay and marked `legacy`). It is conditional three times over: on
  a majority of three operators being within their advertised root
  distance; on the recorded widths; and on the system clock not moving
  between the exchanges of one window, for which v1 has no allowance and no
  data (P8). It is not a measured error and not a confidence interval.
- **Status.** Built (Tasks 11 to 13, and revision 2.2). `intersect` still
  returns the deepest overlap, for the point estimate; `bound` returns the
  region.

### P6. Agreement between voters (L2)

- **Requirement R6.** The quorum estimate is the median of the members'
  minimum-delay midpoints. The span is their maximum minus minimum.
- **Why.** The median ignores one member with a large bias; with three voters
  it is the middle one. It is reported on its own line because it rests on an
  assumption (best-case paths are symmetric) that L1 does not make.
- **Solves.** Gives a usable estimate inside the wide L1 interval, and a
  per-window number whose repeatability can be tested.
- **Revision 2.3: how many must agree.** A window forms when a majority of
  its eligible operators overlap, and a majority of three is two. The third
  review's fixture has operators at 0, +0.1 and +40 ms: 31 of 31 windows
  formed with a 0.1 ms span, and two operators were in the overlap. That is
  the right diagnostic. It is not three operators agreeing. A profile
  therefore states, before the run, the fewest operators that must be in the
  deepest overlap for a window to count (`min_agreeing`). A window that
  forms with fewer stays in both denominators and counts against coverage
  and against the under-1 ms share, exactly as an unformed window does; its
  span and its biases are not lent to the worst span or the bias range. The
  window itself is reported as before: `members` names those that agree,
  `voters` counts the eligible operators, `bound_voters` and `point_voters`
  name the hosts that spoke for them. The result adds `min_agreeing` and
  `windows_below_min_agreeing`, and the output says how many windows fell
  short. Profile v1 was declared before this rule, names no number and keeps
  its majority scores; in its hour three of three operators agreed in all
  59 windows, so nothing about that run turns on this. A profile on the QPC
  timescale that names no number is read as 3 (`MIN_AGREEING`).
- **Status.** Today, on the system-clock timescale. See P8.

### P7. Windows and predeclared acceptance

- **Revision 2.4.** A declared campaign requires `--campaign`, exit 0 and
  `campaign_pass=true` in the stored result. See the final entry in section 12
  for the stricter declaration and elapsed-time checks. Earlier field meanings
  below describe compatibility behavior.
- **Requirement R7.** Score fixed 60 s windows separately. Every complete
  window stays in the denominator, including those where no quorum forms. The
  incomplete tail is reported, not judged. Criteria carry a version and are
  declared before a run's measurements are read. A changed value is a new
  version and needs a new run.
- **Why.** One summary of an hour can hide ten bad minutes. Keeping declined
  windows in the denominator stops a policy from looking better by refusing
  hard cases. Thresholds chosen after the result are not a test.
- **Solves.** The word "repeatable".
- **Revision 2: outcomes.** A window's own claim is `none` (no quorum, or
  invalidated) or `L1`. L2 and L3 are verdicts on a whole run against a
  declared profile, never a property of one window. The analysis exits 0 only
  when every criterion passes, 1 when any fails, 3 when none fails but one has
  no data or no declared limit, and 2 when the run cannot be judged. A profile
  declared after the run started is reported as exploratory.
- **Revision 2.1: minimum evidence.** A verdict needs at least 30 judged
  windows. With fewer the outcome is at best 3, whatever the criteria say:
  two good minutes are not a pass. The window is 60 s; any other length makes
  the result exploratory, because a window chosen after seeing the data is a
  threshold chosen after the result. A schema v2 run whose link was never
  checked (no readable condition snapshot) is likewise at best 3. A crash is
  outcome 2, never 1: only a measured failure may look like a failure.
- **Revision 2.2: one meaning for exit 0.** Exit 0 means a qualifying pass
  and nothing else: every criterion passed, the profile was declared before
  the run, the window is the declared one, at least 30 windows were judged,
  the evidence is complete and the link was established for every window.
  The result carries `qualifying: true` only then, and the output ends with
  `qualification: QUALIFYING PASS` or `qualification: not qualifying`
  followed by the reasons. An exploratory result with no failed criterion
  exits 3; revision 2.1 exited 0 with a label. Revision 2.2 then made one
  exception, for schema v1 runs, and marked it badly: see the next item.
- **Revision 2.3: a replay is not a campaign.** A schema v1 run has no
  manifest, link record or completion record, by construction. Under
  revision 2.2 a passing one exited 0 with `qualifying: true` and
  `legacy_replay: true`, so a consumer reading the one flag took a replay
  for a campaign. The result now carries `qualification`: `campaign` (exit 0
  on a run with its manifest, link record and completion record), `legacy
  replay` (exit 0 on a schema v1 run, scored on its rows alone) or `none`.
  `qualifying` is true for `campaign` and for nothing else. A passing replay
  keeps exit 0 and its four figures, because the first review's frozen
  checks require a successful replay; its last line reads `qualification:
  LEGACY REPLAY PASS (not a campaign qualification: ...)`. With `--campaign`
  a replay cannot exit 0: it is insufficient evidence (outcome 3) and the
  result records `campaign_mode: true`. Exit 0 therefore means a pass with
  nothing held against it, and `qualification` says of what.
- **Revision 2.2: complete evidence.** A schema v2 run qualifies only with
  its manifest (roster, pinned addresses, declared rounds, counter
  frequency) and its completion record (rounds completed, row count, SHA-256
  of the run and conditions files), and only if the rows agree with both:
  no server outside the roster, no address other than the pinned one, no
  round beyond the declared count, and every expected exchange present
  except those after a kiss-o'-death. A truncated last line, a missing
  manifest or record, or missing exchanges is insufficient evidence
  (outcome 3). A record whose hash does not match the run file, or rows that
  contradict the manifest, cannot be judged (outcome 2).
- **Revision 2.3: the record is checked field by field.** A completion
  record is evidence only for the files it names. Revision 2.2 compared its
  run hash and treated its round count as a lower limit. A record written
  for a disconnected link, with a connected conditions file put in its place
  afterwards, qualified; so did a record claiming 1 row, another run's id or
  one round too many (third review, P0). Every field is now compared: the
  run file's bytes; the run id, against the manifest's and against the run
  file's own name; the row count, exactly; the conditions file's bytes; the
  manifest's bytes (a record from capture contract 3 carries
  `manifest_sha256`; an earlier one ties its manifest by run id only); and
  the round count, which may not exceed the manifest's or be smaller than a
  round the file holds. A contradiction cannot be judged (outcome 2). A
  shortfall, such as fewer rounds completed than declared or a conditions
  file the record names that is no longer there, is insufficient evidence
  (outcome 3) and stays on disk for diagnosis. A manifest of another schema,
  for another run, or naming a capture contract this version does not know
  cannot be judged. Neither can a manifest or record that is present and
  unreadable, which revision 2.2 treated as absent: for a schema v1 run that
  was a clean pass. Each of the four files is read once, so the bytes parsed
  are the bytes whose digests the result reports.
- **Revision 2.3: expected rows are counted, not listed.** The completeness
  check built the set of every (server, round) pair the manifest implied. A
  manifest claiming 1,000,001 rounds beside 21 rows asked for three million
  entries before anything was compared. The expected count is now arithmetic
  on the round count and the recorded kiss-o'-death rounds, and only rows
  that exist are walked. A test compares the count with the old listing on
  400 random small runs, and one with a round count of 10^15 returns at
  once.
- **Revision 2.3: the capture can name its profile.** `probe.py --profile
  ID` writes the profile's id and the SHA-256 of its definition into the
  manifest, which the completion record binds. Only a declared profile on
  the QPC timescale can be named. A result under another profile, or under
  that name with another definition, is exploratory. A capture that names
  none is judged under the profile asked for, as before. No QPC profile is
  declared yet, so no capture can name one today.
- **Revision 2.2: a result names what made it.** SHA-256 of the run,
  manifest, conditions and completion files, of every module and of the
  three entry points, and of the profile definition. A result is written to
  a temporary name, flushed to disk and linked into place, so a crash cannot
  leave half a result under the final name, and an existing result is never
  replaced.
- **Status.** Built as profile v1 (section 6) with these preconditions.

### P8. Measure against QPC, not the system clock

- **Requirement R8.** Every exchange is expressed as a point
  `x = (q1 + q4)/2`, `o = (t2 + t3)/2 - x`: at QPC instant `x`, UTC minus QPC
  was `o`, within `delta/2`. Points taken at different instants are compared
  only after removing the QPC rate: `o' = o - b * (x - x_w)`. The rate `b` is
  the pooled slope of each server's own points over the trailing 10 windows,
  with one intercept per server. The first 5 windows of a run are `acquiring`.
- **Logic.** For one server on one path, the fixed bias is the same in every
  point, so it cancels in the slope. Demean `x` and `o` per server, then
  `b = sum(x~ * o~) / sum(x~ * x~)` across all servers.
- **Why.** Today's offsets are relative to the system clock, and Windows Time
  is steering that clock using single exchanges, a quarter of which are
  contaminated. Two servers queried 30 s apart are compared against a clock
  that moved between them, which inflates the span. QPC is free-running: its
  rate is off by a large but nearly constant amount, and that is easy to
  remove. The rate needs no calibration because per-server bias cancels. It is
  also the timescale the `userspace-clock` contract already uses.
- **Size of the correction.** At 20 ppm, QPC drifts 0.6 ms in 30 s, so this is
  not optional. With 10 windows of points the rate is known to about 0.2 ppm,
  leaving roughly 10 microseconds of detrending error.
- **Solves.** Removes Windows Time's own behaviour from the measurement.
  Addresses E5 and makes P6, P11-P14 meaningful.
- **Revision 2: who may set the rate.** Only servers that may vote (P4)
  contribute. Each operator gets one slope, pooled over its own hosts; the
  rate is the median of the operator slopes and needs at least three. The
  spread `max |b_op - b|`, floored at 1 ppm, is the rate's stated error, and
  an interval moved across `dx` seconds grows by that error times `dx`. With
  no rate, nothing is moved and intervals grow by 100 ppm times `dx`. The
  instant `x_w` is the window's midpoint on the QPC grid, fixed in advance. A
  monitor changes nothing: in a test, one stratum 3 server drifting at 200 ppm
  moved revision 1's rate from 20 to 70 ppm and the voters' span from 0.6 to
  1.9 ms without ever voting. The "0.2 ppm" figure above was an estimate with
  nothing behind it and is withdrawn.
- **Revision 2.1: the bound does not use the fitted rate.** The spread of the
  operators' slopes says how much they differ from each other. It says nothing
  about an error they share, and three slopes fitted to the same few minutes
  of Wi-Fi share a great deal. In a test with every voter correct and a common
  midpoint error drifting inside the intervals, the fitted rate was 17 ppm,
  its stated error 1 ppm, and the reported bound missed the truth by 0.2 ms.
  So the region of P5 is built from intervals left where they were measured
  and widened by 100 ppm times `dx`, the declared limit on QPC's rate error,
  which costs up to 3 ms per side at 30 s. The fitted rate serves the point
  estimate, the members and the span only. An operator's slope needs 3 points
  over at least 120 s.
- **Revision 2.1: what `acquiring` means.** Only the first 5 windows of a run.
  The 5 windows after an invalidated one are marked `reacquiring`, are judged
  like any other and stay in every denominator. Revision 2 marked them
  `acquiring`, which let a profile that skips acquiring windows drop the
  damage a break caused: 30 windows with 4 breaks left 1 judged window and
  four passes.
- **Revision 2: what P8 will and will not explain.** The hour run's worst
  window (index 37, span 2.46 ms) had its two extremes, NIST and USNO, in the
  same round, 0.127 s apart. At 20 ppm that is 2.5 microseconds of drift. So
  clock motion does not explain that window, and P8 is needed to separate the
  causes, not expected to remove the failures. All 177 selected exchanges were
  within 2.6 ms of their server's best delay, so minimum-delay selection did
  its job and the disagreement survived it: two exchanges with the same round
  trip, 5 + 5 ms and 7 + 3 ms, have midpoints 2 ms apart.
- **Revision 2.2: the bound moves each end from its own instant.** With
  `B = 100 ppm`, `E` the server's root distance rounded up to a nanosecond
  plus `QUANT_NS`, and `x` the window's instant:

  ```text
  lower(x) = t3 - q4 - E - ceil(|x - q4| * B)
  upper(x) = t2 - q1 + E + ceil(|x - q1| * B)
  ```

  in exact integer nanoseconds, converted to floats rounded outward.
  Revision 2.1 grew both ends from the midpoint, which left the far end short
  by `B` times half the exchange: 0.5 microseconds for a 10 ms exchange, 50
  for a 1 s exchange, 75 at the 1.5 s timeout. The second review's
  counterexample has three correct servers and UTC gaining 99 ppm on the
  counter (the counter running slow), inside the allowance: revision 2.1
  reported a radius of 995.259 microseconds where the true error was
  1,001.701. The rule above gives the interval from -946.259 to +1,046.259
  microseconds about the point estimate: a radius of 1,046.259 (995.259,
  plus 50 for the far end of a one-second exchange, plus the 1 microsecond
  allowance), which contains the truth with 44.558 to spare. The recorded
  runs are on the system timescale and their figures do not change.
  (Revision 2.2 printed 1,045.259 here and called the counter fast. Both
  were errors in this document, found by the third review: the figure left
  out the allowance and the sign was reversed. The code was as described
  above.)
- **Revision 2.2: a slope needs a baseline inside one host.** An operator's
  slope pools its hosts with one intercept each. Two hosts sampled 120 s
  apart for 5 s each passed the "120 s" test while every slope inside a host
  rested on 5 s. A host now contributes only if its own points span 120 s,
  and the operator needs 3 points among such hosts.
- **Revision 2.2: what window 37 rules out, and what it cannot.** Its two
  extremes were 0.127 s apart. Drift at 20 ppm is 2.5 microseconds over that
  gap, and at the 100 ppm limit 12.7, so drift is ruled out as the cause of
  a 2.46 ms span. A discrete adjustment of the system clock between the two
  exchanges is not ruled out. Schema v1 kept, per exchange, one system-clock
  time, the midpoint offset and a delay from QPC, and no QPC instants, so the
  clock's motion between exchanges cannot be reconstructed from that file.
- **Status.** Built (Tasks 2, 4 and 12, the whole-branch fix pass, and
  revision 2.2), and exercised only on synthetic data: no QPC-timescale run of useful length
  exists yet. Runs recorded before Task 2 can only be analyzed on the system
  timescale and are marked `timescale: system`.

### P9. Where do contaminated exchanges come from?

- **Requirement R9.** Each round also times the Wi-Fi hop alone: a TCP connect
  to an open port on the gateway, QPC-timed. If the gateway has no open port,
  an ICMP echo through the Windows `IcmpSendEcho` call, timed around the call.
  A refused port cannot be used: Windows retries a refused connection and
  reports it only after about 2 s (measured on this tablet, 2,033 ms).
- **Logic.** Compare the rate and size of hop spikes with NTP spikes. Hop
  spikes at a similar rate: the Wi-Fi or LAN hop is the cause. A clean hop with
  spiking NTP: the router, modem or beyond.
- **Why.** Power saving was the first suspect, but the AC power-saving index is
  already 0 (Maximum Performance) and run 1 was on AC. The cause has to be
  measured. This needs no hardware and no settings change.
- **Solves.** Directs every later experiment on E6 and E3.
- **Status.** Built (Task 6). No labelled comparison has been run yet.

### P10. Reduce contamination at the source

- **Requirement R10.** Compare labelled runs that differ in one condition:
  a small datagram to the gateway shortly before each query (pre-wake),
  background scanning off, 5 GHz against 6 GHz, battery against AC. A
  condition is adopted only if the contamination rates' 95% Wilson intervals
  do not overlap, with at least 300 valid exchanges per arm.
- **Why.** Fewer contaminated exchanges means a smaller `K`, less load on
  public servers and shorter windows, which in turn reduces E5. An interval
  test stops a lucky run being read as an improvement.
- **Solves.** E6 at its origin instead of filtering it afterwards.
- **Revision 2.2: compare like with like.** Pooled rates can differ with no
  change at any server. If one arm simply received more replies from a
  server that is always more contaminated, the pooled rate moves: 12.5%
  against 37.5% in a test where every server's rate was the same in both
  arms. The decision now rests on a matched comparison: for each server
  present in both arms, the difference in its rates, combined with weights
  `n_a * n_b / (n_a + n_b)`, with an interval built from each server's two
  Wilson intervals. `separated` is true only when that interval excludes
  zero and each arm has at least 300 valid exchanges. Pooled rates are still
  printed, as description. A separated result is an association between a
  label and a rate in these runs; alternating the arms is what makes it
  evidence about the change itself.
- **Revision 2.3: the minimum is of matched evidence.** The 300 was counted
  over every valid exchange of a server named in both arms. In the third
  review's case each arm held 420, of which 20 were with a server the other
  arm also had valid data for, and the result was `separated`. The minimum
  now applies to the exchanges the matched interval was computed from
  (`matched_n_a`, `matched_n_b`). What was left out is reported:
  `unmatched_a` and `unmatched_b`, the number of `excluded_strata`, and
  `endpoint_changes`. Group on server name, canonical address and interface
  label. `match_scope` reports endpoint-only evidence when a contributing
  label is blank. Neither a label nor an AP association proves egress.
- **Status.** Built (Task 6, and revision 2.2). Settings changes are manual;
  see the runbook.

### P11. Isolate the Wi-Fi hop with a wired comparison

- **Requirement R11.** With a wired adapter on the same router, query the same
  server IP over both interfaces within the same round, alternating which goes
  first. Report `D = offset_wifi - offset_wired` per server per window.
- **Logic.** Both use the same local clock and the same path beyond the
  router, so `D = (Wi-Fi hop asymmetry - wired hop asymmetry) / 2`. The wired
  term is declared at no more than 0.1 ms (a USB adapter adds its own latency).
- **Why.** It is a differential measurement: it needs no accurate clock and no
  trusted server. It is the most direct answer to "what does Wi-Fi add?".
- **Solves.** E3 and E4 together, by measurement.
- **Status.** Planned (Task 7). Needs a USB-C Ethernet adapter (decision D2).

### P12. An independent reference (L3)

- **Requirement R12.** A GNSS-disciplined stratum 1 server with a pulse-per-
  second input on the wired LAN, with a stated uncertainty `U_ref` of at most
  0.05 ms that is justified, not assumed. It is never a voter.
- **Logic.** With `theta` the true offset and `a` a half-asymmetry:

  ```text
  offset_wired(ref)     = theta + a_wired            (a_wired ~ 0)
  offset_wifi(ref)      = theta + a_wifi             -> a_wifi, a second way (P11)
  offset_wifi(server i) = theta + a_wifi + a_wan_i + e_i
  bias_i = offset_wifi(server i) - offset_wifi(ref) = a_wan_i + e_i
  residual = quorum estimate - reference              -> the L3 number
  ```

- **Why.** A delay common to every server (E2c) shifts them all equally, the
  clock follows, and no comparison between servers can see it. Your own
  roadmap says the same: physical validation cannot be inferred from further
  same-machine fitting. This is Gate 2 of the microsecond evaluation, applied
  at the millisecond scale.
- **Solves.** E2 and E2c. It is the only route to the section 1 sentence.
- **Revision 2: the reference must not share the path under test.** In the
  equations above, the reference seen over Wi-Fi carries the same `a_wifi` as
  every server, so `quorum - offset_wifi(ref)` cancels it. If the Wi-Fi hop
  had a constant 2 ms asymmetry, every server and the reference would agree,
  the residual would be zero, and the estimate would be 2 ms wrong. The L3
  residual is therefore `quorum estimate - offset_wired(ref)`, with the
  tablet reaching the reference over Ethernet at the same time. That needs
  decisions D2 and D3 together. A reference seen only over Wi-Fi can measure
  the per-server biases `a_wan_i`, nothing more. The reference never enters
  voting, the rate, or any tuning, and calibration and validation use
  separate runs.
- **Status.** Held (Task 8), pending decisions D2, D3 and D8.

### P13. Calibration that expires

- **Requirement R13.** Store per-server bias, its p5-p95 range, the number of
  windows, the server's minimum-delay fingerprint and the reference identity.
  Apply a bias only if the fingerprint still matches within the larger of 1 ms
  or 10%, the calibration is under 30 days old and at least 30 windows back it.
  The calibrated half-width is
  `U = U_ref + (largest member range)/2 + (calibrated span)/2 + rho * age`.
- **Why.** A bias is a property of one network path. When the path changes the
  minimum delay changes, and a stale correction would be worse than none. When
  calibration lapses the output drops to L2 wording instead of pretending.
- **Solves.** Carries L3 accuracy through periods when the reference is
  offline, with an honest fallback.
- **Revision 2: limits of this formula.** Half of a p5-p95 range is a typical
  spread, not a worst case, so `U` as written is not a bound. A residual at
  the 1.0 ms limit leaves no room for `U_ref`: the L3 criterion becomes
  `|residual| + U_ref + wired allowance <= 1.0 ms`. An unchanged minimum
  delay does not show an unchanged asymmetry, so the fingerprint is necessary
  and not sufficient; validity is re-checked against the reference.
- **Status.** Held (Task 8), with P12.

### P14. A causal clock model with holdover

- **Requirement R14.** Predict each window's quorum value from earlier windows
  only: the median of the previous 10 formed windows' values, each moved to the
  new instant with rate `b`. Record the residual before admitting the window.
  States: `acquiring`, `tracking`, `holdover` (no quorum this window), `stale`
  (half-width above 1 ms), `invalid` (link or continuity event; model reset).
  Holdover widens the half-width by `rho * age`, with `rho = 2 ppm` declared.
- **Why.** An application reads time between measurements, so the claim has to
  cover the gap. Predict-then-admit is the same holdout discipline as the TSF
  learned-rate check. `rho` is a declared allowance, like `J = 25 us`: it is
  not a measurement and must not be narrowed to improve a number.
- **Solves.** E5, and the difference between "measured at this instant" and
  "available to a consumer at any instant".
- **Status.** Planned (Task 9).

### P15. Conditions, link epochs and invalidation

- **Requirement R15.** Each run has a manifest (arguments, pinned IPs, script
  hash) and condition snapshots at start, every 60 s and end: power source,
  power-saving index, band, channel, signal, Windows Time state, and a salted
  hash of the access point identity. A change of link, a gap over three poll
  periods, or a system clock step marks the window `invalidated`. It stays in
  the denominator with its reason.
- **Why.** Wi-Fi asymmetry and path calibration belong to one link and one
  path. This is the "epoch" rule from the TSF work. Hashing keeps access point
  identifiers out of files, matching the existing publication boundary.
- **Solves.** Reproducibility, and stops a result measured on one link being
  applied to another.
- **Revision 2.** The link identity hashes each address with the role it was
  reported under, in order, so two access points swapping roles is a change.
  A gap invalidates every window it overlaps, not only the one where sampling
  resumed. A clock step is also looked for inside each exchange, where the
  system clock's elapsed time and QPC's differ by more than 5 ms. After an
  invalidated window the rate and its history are discarded and acquisition
  starts again. Snapshots 60 s apart cannot prove the association never
  changed between them; that limit is stated in every result.
- **Revision 2.1.** A link change invalidates every window from the last
  snapshot that saw the old link to the first that saw the new one, since the
  change happened somewhere between them. The salt for the link hash is never
  written: a 48-bit address hashed with a salt stored beside it can be found
  by searching vendor prefixes. Runs recorded before this keep their salt in
  a local, git-ignored manifest. A Windows Time source that is a bare address
  is recorded as `address`.
- **Revision 2.2: the link must be shown window by window.** Revision 2.1
  asked for one readable snapshot. Now two consecutive snapshots that both
  report `connected` with a link identity, no more than
  `2 x max(60 s, period)` apart, establish the link for the stretch between
  them. A window not covered that way is not invalidated, since nothing was
  seen to go wrong, but the run is insufficient evidence (outcome 3) and the
  result counts those windows. A change of link or a disconnection still
  invalidates.
- **Revision 2.3: a link identity is the access point's.** The identity
  was a salted hash of every access-point address in the connected
  interface's listing. With no address in the listing it was a hash of the
  salt alone: the same in every snapshot, not empty, and read as a link
  that never changed. A synthetic conditions file made that way qualified
  (third review, P0). The identity is now None unless the associated access
  point's own address was read: exactly one connected interface, with
  exactly one `AP BSSID` line holding a real address. A `BSSID` field alone
  on its line stands in for it only in the older listing, which has neither
  that label nor a colocated-AP list. A listing without the line, with the
  address hidden, malformed or a placeholder, with the label there and its
  value unreadable, with the field under a name the parser does not know,
  with only the colocated-AP list, with no `Name` lines to tell interfaces
  apart, or with a second connected interface anywhere in it, however its
  state is spelled, identifies no link. (Five of these were found by an
  independent checker after the first version of this rule was built, each
  giving an identity without the access point's address: the placeholder,
  the unreadable label beside another line, the colocated list printed one
  field a line, the missing `Name` lines, and the second interface however
  spelled.) The snapshot still records state, band and channel, and no
  address is written to make the check. A
  snapshot without an identity covers nothing, so its windows are
  unestablished (outcome 3); beside a snapshot that has one, it is a change
  and invalidates. This is capture contract 3. A run captured under an
  earlier contract may carry the hash of nothing, and since the salt is
  never stored analysis cannot tell: such a run is judged and reported, and
  cannot qualify. Four limits remain. Nothing in the listing says which
  interface carries the traffic when a wired one is also up. The rule knows
  the English field names; another language gives no identity, which fails
  safe. The listing is text: in the older format, a network name containing
  a line break followed by `BSSID : <address>` would be read as the
  association, and whether the system prints such a name raw was not
  checked. And the rule has not been run against a full listing from this
  tablet: none is saved, because the saved excerpts were filtered to leave
  addresses out, and none was taken for this revision. What saved evidence
  does show is that the three earlier captures whose salt was kept each
  recorded an identity that is not the hash of nothing, so address lines
  were being read on this tablet. If the real listing differs from the
  fixture, a contract 3 capture records no identity and the run cannot
  qualify; the runbook says to check the first snapshot.
- **Revision 2.2: the grid is checked before anything walks it.** A window
  that is not a positive finite number, is under 1 ns, or implies more than
  100,000 windows is refused (outcome 2) before invalidation or evaluation
  allocate anything. Snapshots out of time order, or more than 7 days from
  the run, are refused in the same way.
- **Revision 2.2: a stalled read is not a clock step.** With the bracket of
  P1, each system-clock reading is known to lie within its gap of the QPC
  read beside it. A step is declared only when the two clocks' elapsed times
  differ by more than 5 ms beyond what the brackets allow. A bracket that is
  itself over 5 ms is labelled `read_stall`; the window is still
  invalidated, because an exchange stamped that late says little, but the
  label tells a busy host from a moved clock. Rows without a bracket
  (schema v1, capture contract 1) keep the old rule. This closes the item
  left open at the end of section 12.
- **Status.** Built (Tasks 3 and 12, the whole-branch fix pass, and revision 2.2).

### P16. Being a good client

- **Requirement R16.** At least 4 s between queries to any one NIST host
  (NIST's published rule). Research cadence: one query per server per 10 s.
  Steady state: one per 16 s. Stop on kiss-o'-death. Pin each server's IP for
  the run. At most 12 servers. No personal data in any request.
- **Why.** Public time servers are shared. A client that is refused service
  loses a voter, and NIST refuses clients that poll too fast.
- **Revision 2.** Spacing is enforced per resolved address from the actual
  send times, since a slow round can bring two rounds' queries closer than
  the period. A period that is not a positive finite number is refused. Run
  files are created exclusively, so a second start in the same second cannot
  overwrite a capture. NIST also asks clients to poll no faster than once per
  256 s (`minpoll 8`), in addition to its 4 s hard limit. The hour run polled
  `time-a.nist.gov` every 10 s: inside the limit, outside the request. No
  further capture polls a NIST host faster than 256 s until decision D7.
- **Revision 2.1.** That hold is enforced, not just printed: the probe refuses
  to start a run that would poll a NIST host faster than 256 s, and has no
  flag to override it. One capture runs at a time (a lock file), since two
  would each keep 4 s and together break it. Spacing is 4.1 s, because the
  send time is stamped just before the socket is opened. A kiss-o'-death
  silences the address, not only the name.
- **Revision 2.2: spacing is counted from after the send.** The pacing mark
  was taken before the socket was opened, so a query that stalled 150 ms
  before sending let the next one follow 3.950 s after it on the wire. The
  mark is now taken when the query returns, which is never earlier than the
  send. The 256 s request is kept by the pacer for each NIST address, as
  well as checked from the period at start, so a reordered or lengthened
  round cannot bring two queries to one NIST address closer than 256 s.
- **Revision 2.2: a capture says how it ended.** Capture contract 2 writes
  four files: the run, the conditions, the manifest (which now carries
  `capture_contract: 2`) and, once the others are closed, a completion
  record. An interrupted capture leaves no record, or one that says how many
  rounds finished. Either way the run cannot qualify (P7).
- **Revision 2.3: capture contract 3.** The link identity rule of P15, and
  a completion record that also names the manifest's bytes. The manifest may
  name the profile the capture is for (P7).
- **Revision 2.3: one loop, one cadence.** The capture loop queries every
  target once per round, in sequence, and waits in line for each address's
  spacing. An address held to 256 s therefore holds the whole roster to 256
  s from its second query on: with three fast servers at a 10 s period and
  one such address, a test with a fake clock measures gaps of 10.0, 246.3
  and 256.02 s between a fast server's queries. That is why the probe
  refuses a NIST host at any period under 256 s, and why a slow monitor
  cannot be added to a fast roster by listing it. A monitor needs its own
  schedule; the design and the tests it must pass are in
  [the next experiment](NEXT-EXPERIMENT.md). It is not built.
- **Status.** Built (Task 13, the whole-branch fix pass, and revisions 2.2
  and 2.3). No capture has been made under contract 2 or 3.

### P17. Output for consumers

- **Requirement R17.** Emit `wht/utc-quorum-estimate-v1` records: QPC
  reference instant and frequency, UTC minus QPC, rate, state, claim level,
  three separate half-widths (provable, agreement, calibrated or null),
  members, calibration ID, acceptance version. The OS clock is not written.
- **Why.** `userspace-clock` owns the application API and keeps raw QPC and
  uncertainty. Not steering the OS clock keeps the measurement independent of
  Windows Time, is fully reversible and needs no elevation.
- **Solves.** The hand-off from research to an application.
- **Status.** Planned (Task 10). Consuming it inside `userspace-clock` is a
  separate plan in that repository.

## 6. Acceptance profiles

| Profile | Applies to | Criteria | State |
|---|---|---|---|
| `wht/utc-quorum-acceptance-v1` | L2, system timescale | Quorum coverage >= 0.995; windows with span under 1 ms >= 0.95 of all windows; span max <= 2.0 ms; any voter's bias p5-p95 range <= 0.5 ms | Declared 2026-12-16T22:48:44Z, about 30 minutes after the hour run started and before its measurements were read. The hour run is therefore exploratory evidence, not a qualifying test |
| `...-acceptance-v2` | L2, QPC timescale | The v1 four, judged after the first 5 windows of the run (windows after a break are judged), over windows in which at least `min_agreeing` operators agree (3 unless the profile names more; P6); holdout residual p99 <= 0.3 ms and max <= 1.0 ms | Proposed. Binding only once declared before a run |
| `wht/utc-quorum-l3-v1` | L3 | Residual against the reference: max <= 1.0 ms and p99 <= 0.5 ms; L3 coverage >= 0.995; one idle hour and one load hour on each of 3 days; `U_ref` <= 0.05 ms | Proposed |
| Hop characterization | P11 | p5-p95 range of `D` per window <= 0.3 ms | Proposed |

Known limit of v1: it is measured against a clock Windows Time is moving, so a
span failure may be the clock's motion and not the servers'. A pass is
therefore conservative; a fail needs P8 before it can be interpreted.

## 7. Evidence so far

| Run | What | Result | Level |
|---|---|---|---|
| `historical-short` | 10 servers, 14 rounds, 2.2 min, AC, 6 GHz | 75% of exchanges within 1 ms of their server's best; contamination 7 to 29% per voter; stratum 1 best-case offsets span 1.41 ms; quorum of 3 operators: tightest overlap +/- 5.213 ms (not a bound; the majority-compatible radius was 7.2 to 7.4 ms), agreement span 0.60 and 0.72 ms in 2 windows | L1 in each of 2 windows. L2 not judged: two windows are insufficient evidence (outcome 3). Revisions 1 to 2.1 labelled this row "L2 (2 windows)", which was wrong: L2 is a verdict on a run against a declared profile |
| `historical-hour` | Same, 360 rounds, 1 hour (59 complete windows), AC, 6 GHz, link unchanged start to end | **Profile v1: FAIL, 3 of 4 criteria.** Coverage 59 of 59 windows, no operator outvoted (PASS). Span under 1 ms in 91.5% of windows (limit 95%, FAIL). Span max 2.46 ms (limit 2.0, FAIL). Widest voter bias range 1.11 ms (limit 0.5, FAIL). Span p50 0.585 ms, p90 0.993 ms. Tightest overlap half-width p50 2.86 ms, max 3.68 ms; that is not a bound (P5). Majority-compatible radius about the quorum median: p50 7.24 ms, max 8.35 ms. Contamination 7 to 16% per voter; `time.apple.com` lost 56 of 360 queries to timeouts. The system clock moved 1.46 ms against the quorum during the hour, so by the known limit in section 6 the three failures cannot be attributed to the servers or to the clock until P8. Judged with the code at commit `544647e`. Re-judged at commit `d8abe28` after revision 2: the same four figures, and the run is labelled exploratory because profile v1 was declared after it started. | L1; L2 not shown |

Both runs were replayed with the revision 2.2 working tree on 2026-12-17 from
the original bytes (SHA-256 `18fa0061...f03b5` for the hour, `82c0dde2...c166a`
for the two-minute run). The hour gives the same four figures (1.0000, 0.9153,
2.4601105 ms, 1.112019 ms), 59 of 59 windows formed, outcome 1; the two-minute
run gives outcome 3. The hour at a 600 s window gives outcome 3. The four
schema v2 files (nine stratum 3 replies between them) are refused by profile
v1 with outcome 2. Each new result adds the fields of P7 and two more
sentences under `limits`; no measured value differs. These replays are not new
evidence and not a qualification.

The same replays were repeated with the revision 2.3 working tree, from the
same bytes, with the same outcomes and the same four figures; 30 fields of
each result are identical to the result made at commit `73de2da`, and none
was removed. Each result now also says `qualification: none`, `qualifying:
false`, `legacy_replay: true`, `min_agreeing: null` (profile v1 names none)
and `windows_below_min_agreeing: 0`. In the hour, three of three operators
agreed in all 59 windows, so the question of how many must agree does not
touch it. The hour judged with `--campaign` is outcome 1 as before, with one
more reason recorded: a schema v1 run is a legacy replay, not a campaign.

Twenty gateway pings measured 2 to 5 ms round trips. Their half-spans of
1 to 2.5 ms describe those pings. Each NTP exchange needs its own readings
and allowances.

## 8. How this connects to the TSF research

The two tracks stay separate, as the research history requires. They answer
three different questions, and a pass on one establishes neither of the
others:

1. **Station TSF to host QPC.** How well is the Wi-Fi chip's TSF mapped onto
   QPC, and what ties the station's TSF to the access point's? The October
   work answers the first half conditionally (settled median half-width
   158.371 microseconds idle and 164.172 under load, on 2026-10-10) and
   leaves the second half as a declared assumption.
2. **Agreement.** How tightly do independent external sources agree at one
   QPC instant? That is L2 here.
3. **Accuracy.** How close is an application timestamp to independently
   validated UTC? That is L3, and nothing in either track measures it yet.

The October half-widths and December's spans must not be added into one
error budget: they are conditional on different assumptions, were measured
two months apart, and bound different quantities. What the two tracks can
give each other is set out in [the next experiment](NEXT-EXPERIMENT.md).

- **Shared rules.** Predeclared acceptance, denominators that include failures,
  declared allowances, epochs, and half-widths kept apart from residuals.
- **Shared timescale.** Both express results against QPC, so a TSF-derived
  estimate and a quorum estimate can be compared at the same instant.
- **Identity.** October's monitor observed the adapter and driver. An AP
  transition needs separate link evidence. A roam and return can fall between snapshots.
- **If Gate 1 reopens.** Evaluate per-packet hardware timestamps with a measured
  clock relationship. Their benefit depends on the timestamp location and path.
  A synthetic 1 ms software exchange at its midpoint with zero server dwell,
  zero root delay, 1/65536 s root dispersion and the current margins yields
  ±516.309 µs. That illustrates the conditional arithmetic only.
- **Not planned.** Using the access point's TSF as a relay to UTC. It needs the
  access-point reference design, which is blocked on hardware access.

## 9. Decisions that are yours

| ID | Decision | Affects |
|---|---|---|
| D1 | Proposed here as `research/utc_quorum` in `wifi-hardware-time` | Task 1 layout |
| D2 | Buy a USB-C Ethernet adapter | P11 |
| D3 | Buy or build a GNSS reference with PPS | P12, P13, any L3 claim |
| D4 | Allow temporary Wi-Fi setting changes for experiments | P10 |
| D5 | Final consumer: `userspace-clock` only, or also steer the OS clock later | P17 |
| D6 | Which operators to qualify as voters, as an explicit roster declared before a run: operator, host name, pinned address, and why each is believed independent of the others | P4 |
| D7 | NIST asks for at most one poll per 256 s. Keep NIST as a slow monitor at that pace, or drop it from fast runs and vote with other operators. A monitor would need its own schedule, which is designed and not built (P16). The alternatives and what each costs are laid out, without a recommendation, in [the next experiment](NEXT-EXPERIMENT.md) | P2, P4, P16 |
| D8 | How the reference reaches the tablet for L3: Ethernet to the tablet (needs D2 and D3), or a locally timestamped PPS | P12, P13 |

## 10. Non-goals and risks

Non-goals: writing the OS clock, changing Windows Time, microsecond-class
claims, multi-device synchronization, and authenticated time (NTS). NTS would
harden P4 against impersonation and is worth a later revision.

| Risk | Effect | Handling |
|---|---|---|
| One home, one ISP, one access point | Results do not generalize | Stated in every result; scope is one host |
| ISP route changes | Biases move | P13 fingerprint and expiry |
| A public server rate-limits us | Lose a voter | P16; quorum tolerates loss down to three operators |
| Python scheduling delay in `t1`, `t4` | Inflates E4 | Inside the interval, so the bound holds; a native helper is a later option |
| Sleep or lid close mid-run | Gaps | P15 invalidation; runbook preflight |
| Too few independent stratum 1-2 operators reachable | Quorum declines often | D6 |
| The contamination marker is compared in floating point | An exchange whose excess delay is exactly 5,000,000 ns can fall on either side | Not changed: the marker is descriptive and enters no bound or verdict except the comparison of P10. No exchange in the recorded hour is within 1 ns of it (0 of 3,499). An integer comparison would be a new declared definition |
| A leap second inside a run | UTC minus QPC steps by 1 s; no rate term covers it, and the leap flag is recorded but does not invalidate a window | Not handled. Do not capture across a leap instant; a run that spans one is void (revision 2.2) |

## 11. Declared constants

| Name | Value | Kind |
|---|---|---|
| Window | 60 s | Design |
| Research cadence / exchanges per window | 10 s / 6 | Design, from P2 |
| Minimum valid exchanges per server per window | 3 | Design |
| `MAX_STRATUM`, `MIN_OPERATORS` | 2, 3 | Policy |
| Contamination marker | 5 ms over the server's best | Analysis only |
| Rate and model horizon / acquiring and reacquiring windows | 10 windows / 5 | Design |
| `rho` wander allowance | 2 ppm | Declared, not measured |
| Gap threshold | 3 poll periods | Design |
| Calibration: minimum windows / fingerprint / expiry | 30 / max(1 ms, 10%) / 30 days | Proposed |
| `U_ref`, wired-hop allowance | 0.05 ms, 0.1 ms | Requirement, declared |
| NIST spacing / steady-state cadence | 4 s minimum / 16 s | External rule / design |
| NIST requested poll floor | 256 s | External request (revision 2) |
| Rate error floor / allowance with no rate | 1 ppm / 100 ppm | Declared (revision 2) |
| In-exchange clock step limit | 5 ms | Design (revision 2) |
| Bound growth for clock motion (QPC timescale) | 100 ppm times `dx` | Declared (revision 2.1) |
| Operator slope minimum | 3 points over 120 s | Design (revision 2.1) |
| Minimum judged windows for a verdict | 30 | Declared (revision 2.1) |
| Send spacing enforced by the probe | 4.1 s, counted from after the send | 4 s rule plus margin (revision 2.2) |
| Spacing per NIST address | 256 s, enforced by the pacer | External request (revision 2.2) |
| Quantisation allowance per interval end (`QUANT_NS`) | 1 microsecond | Declared (revision 2.2) |
| Slowest supported counter (`MIN_QPC_HZ`) | 1.1 MHz | Follows from `QUANT_NS` |
| Slope baseline inside one host | 120 s | Design (revision 2.2) |
| Largest gap between snapshots that establishes the link | 2 x max(60 s, period) | Design (revision 2.2) |
| Most windows a run may imply | 100,000 | Design |
| Capture contract | 3 | Version (revision 2.3); 2 and 1 are read and cannot establish the link |
| Fewest agreeing operators, QPC profile naming none (`MIN_AGREEING`) | 3 | Declared (revision 2.3); profile v1 names none and keeps majority scoring |
| Matched comparison minimum | 300 valid exchanges an arm on matched paths | Design (revision 2.3 moved it from pooled to matched) |

## 12. Revision 2: what changed and why

An external review of the code through commit `b41dcbf` was checked finding by
finding against the code and the recorded hour. All sixteen findings
reproduced. The review and its interactive view of the hour are kept outside
this repository.

| Finding | What was wrong | Rule now | Where |
|---|---|---|---|
| P0-1 | The deepest overlap was reported as a bound on UTC | Majority-compatible region; radius about the point estimate | P5, Task 11 |
| P0-2 | A width from QPC around a midpoint from the system clock | One clock pair per interval | P1, Task 11 |
| P0-3 | Zero receive time and negative delay were accepted, and could win selection | Admission rules; replay recomputes from raw times | P1, Task 11 |
| P0-D1 | The reference would be seen over the Wi-Fi path being tested | Residual against the reference over Ethernet; Task 8 held | P12, P13 |
| P1-1 | A server that may not vote could move the rate | Rate from voters only, one slope per operator, median, stated error | P8, Task 12 |
| P1-2 | One successful row without QPC times made 2,967 windows from 3 samples | Raw times required on replay and again at evaluation | P1, Task 12 |
| P1-3 | Two of three reported as a quorum of three; claims on unusable windows | Voters and members recorded apart; window claim is `none` or `L1` | P5, P7, Task 12 |
| P1-4 | Link hash ignored roles; a gap flagged one window; rate kept across a break | Ordered roles; every overlapped window; reacquire | P15, Task 12 |
| P1-5 | Whole-second file names opened for overwrite | Exclusive creation | P16, Task 13 |
| P1-6 | Period check did not enforce spacing per destination | Per-address spacing from send times; finite period | P16, Task 13 |
| P1-7 | Missing evidence could exit 0; "declared before the run" was untrue for the hour | Four exit codes; exploratory label | P7, Task 13 |
| P1-D2 | Wired and Wi-Fi minima could come from different rounds | Pair by round before summarising; Task 7 held with D2 | P11 |
| P1-D3 | A window's result is known only after it closes, yet could feed a "live" value | Every estimate carries its measurement instant, the instant it became available, and its expiry; predictions use only earlier windows | P14, P17, Tasks 9 and 10 |
| P2-1 | `ONE.TEST`, `one.test.` and `one.test` counted as three operators | Names normalised before grouping and smear matching | P4, Task 11 |
| P2-D4 | Causes stated as facts | The explanations in sections 2, 7 and 8 for what causes contamination and span failures are hypotheses until P8 to P11 measure them | Sections 2, 7, 8 |
| P3-1 | Lint and type-check findings | Cleaned up at the whole-branch review | - |

The review's wider point stands as the next research question: three operator
groups agreed to a median 0.585 ms, and nothing measured so far says how much
error all three share.

### Revision 2.1: the whole-branch review

After Tasks 11 to 13 a second, independent review read the whole branch and
re-ran the first review's counterexamples. Five findings were closed and six
partly closed. It also found two defects in the QPC path that revision 2
itself had introduced, both above: a bound that leaned on the fitted rate
(P8), and breaks that could leave the denominator (P8, R7). Neither changes a
figure for the recorded runs, which are on the system timescale.

| Found | Rule now | Where |
|---|---|---|
| Bound could exclude the truth with every voter correct | Bound from unmoved intervals plus 100 ppm | P8 |
| Windows after a break could leave the denominator | `reacquiring` is a label, not an exemption | P8 |
| Two good minutes gave four passes | 30 judged windows, fixed 60 s window, link checked | P7 |
| A crash exited like a failed criterion | Every crash is outcome 2 | P7 |
| One absurd timestamp allocated without limit | Defect on replay; cap before allocating | P1 |
| A link change marked one window | Every window between the two snapshots | P15 |
| The access point address could be recovered from the salt | Salt never written | P15 |
| The default command polled NIST every 10 s | Refused under 256 s | P16 |
| Replay admitted what capture rejects | Same admission both ways | P1 |
| A second host of a smearing service could vote | Smearing per operator | P4 |
| The whole-run summary called a mix of instants a bound | Printed as an overlap region, not a bound | P5 |

Left open by choice: a thread pause of over 5 ms between reading the system
clock and QPC is read as a clock step and invalidates a window, which is
conservative; it should be bracketed with two QPC reads before a load test.
Revision 2.2 added that bracket (P1, P15).

### Revision 2.2: the second independent review

A second independent review read the branch at commit `73de2da` and supplied
14 further checks, 10 of which failed there. Each finding was reproduced
before anything was changed. All ten were real. Where this revision differs
from what the review proposed, the difference is stated.

| Found | Rule now | Where |
|---|---|---|
| Both ends of an interval were grown from the exchange midpoint; a 99 ppm rate error inside the 100 ppm allowance put the truth 6.4 microseconds outside the reported radius | Each end is moved from its own instant; 1 microsecond per end for quantisation | P1, P8 |
| The host that spoke for an operator in the bound was chosen using the fitted rate | Narrowest conservative interval per operator, chosen without the rate | P5 |
| Three names at one address counted as three operators | One vote per independent source; exclusions listed | P4 |
| Missing fields became zeros; every row could claim round 0; a 187-round file passed under a 360-round manifest | Admission before defaults; one row per slot; rows checked against manifest and completion record | P1, P7 |
| One snapshot stood for the whole run's link | Coverage window by window | P15 |
| A window of zero, or a snapshot years away, was walked before it was checked | Grid validated first | P15 |
| Spacing was counted from before the send; NIST's 256 s was checked only from the period | Mark after the send; 256 s per address in the pacer | P16 |
| Pooled contamination rates separated with no change at any server | Matched comparison | P10 |
| Exit 0 could be an exploratory result; a result could be half-written | Exit 0 only for a qualifying pass; atomic results; inputs hashed | P7 |
| Two hosts 120 s apart gave a 120 s slope baseline | Baseline inside one host | P8 |
| A thread pause read as a clock step | Bracketed reads; `read_stall` | P1, P15 |

Where this revision departs from the review:

- **Shared addresses.** Excluding every name that shares an address would
  contradict a check from the first review, in which a stratum 3 monitor at a
  voter's address must change nothing. Only names that could vote are
  weighed. Both reviews' checks pass.
- **Unestablished link.** A window with no link evidence is insufficient
  evidence, not invalidated. Invalidation is kept for something seen to go
  wrong.
- **Exit codes.** The review asked for an unambiguous qualification. This
  revision goes further than a label: an exploratory result can no longer
  exit 0.
- **Quantisation.** The 1 microsecond allowance was not asked for. It covers
  a term the endpoint rule would otherwise leave to chance.

After the fixes, a separate checker that had not seen the tests or the
reasoning wrote its own generator and its own exact-fraction oracle from the
rule as stated in P8. Its scripts are kept in
[`verification/oracle`](../verification/oracle/README.md) with their seeds,
so the counts below can be reproduced; the third review did so. They are
five counts of different things and are not to be added together:

| What was counted | Count |
|---|---|
| Synthetic runs: 5 generator modes, seeds 0 to 1,499 each | 7,500 |
| Windows evaluated in those runs | 29,810 |
| Of those, windows that formed, each with a bound equal to the oracle's | 24,802 of 24,802 |
| Formed windows in which a majority of the selected representatives were correct, each containing the truth | 23,426 of 23,426 |
| Formed windows in which that condition did not hold; truth outside the bound in | 75 of 1,376 |
| Formed windows with the point estimate outside the enclosing bound | 1,819 of 24,802 (7.33%) |
| Formed windows whose radius fell short of an enclosing end | 0 |
| The same comparison after writing rows to a file and reading them back: 3 modes, seeds 0 to 299, formed windows equal to the oracle's | 2,993 of 2,993 |
| The same comparison with the rows shuffled: every tenth seed of all 5 modes, formed windows equal to the oracle's | 2,423 of 2,423 |

The last two rows reuse seeds from the first. They test other paths through
the same data and are not further windows. A progress note written during
revision 2.2 gave "30,218 windows", which was 24,802 + 2,993 + 2,423: a sum
of overlapping counts that the third review rightly could not reconcile with
the grid. The count of distinct windows is 29,810 evaluated, 24,802 formed.

The checker also drove the command line through each outcome. Its three
observations are recorded where they belong: the meaning of the majority
condition and the point estimate outside the bound (P5), the counter
frequency (P1), and leap seconds (section 10).

Not changed by this revision: every measured figure for the recorded runs,
their outcomes, and the three claim levels. Still exercised only on synthetic
data: the whole QPC timescale.

### Revision 2.3: the third independent review

A third independent review read the uncommitted revision 2.2 working tree
(on commit `73de2da`) and reproduced its tests, both earlier frozen suites,
the oracle comparison and the recorded measurements. It accepted the
endpoint arithmetic of P8 under its stated assumptions, and that arithmetic
is unchanged here. It supplied 12 further checks; 7 of them failed on
revision 2.2 (9 failures counting sub-cases). Each finding was reproduced
before anything was changed. All were real: six in the code and the rest in
the documents.

| Found | Rule now | Where |
|---|---|---|
| A completion record's conditions hash, row count, round count and run id were not compared. A record written for a disconnected link qualified beside a substituted connected one | Every field of the record is compared with the file it names; a contradiction cannot be judged | P7 |
| A connected snapshot with no readable access-point address hashed to a stable identity of nothing, and qualified | No identity unless the associated access point's address was read; capture contract 3 | P15, P16 |
| "At least three operators agree" was scored by a majority, so two of three passed with the third 40 ms away | A QPC profile counts a window only with `min_agreeing` operators in the overlap, 3 unless it declares more | P6 |
| A manifest's round count was expanded into a set of every expected row before any check | Expected rows are counted by arithmetic | P7 |
| The matched comparison's minimum of 300 counted exchanges with servers that entered no matched pair | The minimum is of matched exchanges; unmatched data and endpoint changes are reported | P10 |
| A passing schema v1 replay carried `qualifying: true` | `qualification` is `campaign`, `legacy replay` or `none`; `qualifying` only for a campaign; `--campaign` refuses a replay exit 0 | P7 |
| A manifest or record that was present and unreadable was treated as absent, which for a schema v1 run was a clean pass | Cannot be judged | P7 |
| The 99 ppm counterexample was documented as 1,045.259 microseconds with the counter fast | 1,046.259, with UTC gaining on the counter; the code was already so | P8 |
| "Must clamp it" and "the widest interval or the union" | Projection onto a compatible piece; only the union is the weaker-assumption alternative | P5 |
| A progress count of 30,218 windows could not be reconciled | Five separate counts, with the scripts and seeds kept | Revision 2.2 above |
| The experiment design gave 55 judged windows for an hour, read six passing hours as telling 95% from 99%, called a median-sized rate bound the worst case, and assumed roams show in TSF within a second | 54 (55 needs one more round); one criterion, severe and not discriminating; 5.3 to 5.5 ppm at the median size and 16.2 at the loaded maximum; roam detection at that grain is not established | [The next experiment](NEXT-EXPERIMENT.md) |
| A slow monitor listed in a fast roster would slow every server | Characterised by a test; a separate schedule is designed, not built | P16 |

Where this revision goes beyond the review, or stops short of it:

- **Capture contract 3, and no qualification below it.** The review asked
  that an empty identity not qualify. Because the salt is never stored, an
  identity already written cannot be checked for emptiness afterwards. So
  the rule had to change at capture, under a new contract number, and a QPC
  run under an earlier contract is reported and cannot qualify. No recorded
  run is affected: the four schema v2 files on disk are refused under
  profile v1 for other reasons (section 7), and no profile they could
  qualify under exists.
- **A legacy replay still exits 0.** The first review's frozen checks
  require a passing replay to succeed, so the default was kept and the
  ambiguity was removed from the result (`qualifying` false,
  `qualification: legacy replay`) and from the last line. `--campaign` is
  the strict mode. A consumer that reads only the exit code, without
  `--campaign`, can still mistake a replay for a campaign pass.
- **A record without the manifest's hash is still accepted.** The review's
  own control builds a record without `manifest_sha256`. Such a record ties
  its manifest by run id only. Captures under contract 3 write the hash.
- **A renamed bundle cannot be judged.** The run id in the manifest and the
  record must be the run file's own name. This was not asked for; it closes
  the path by which a record for one run is put beside another.
- **A window short of the minimum is scored, not refused.** It stays in the
  denominators and counts as not agreeing. No limit was changed, no window
  was dropped, and profile v1's definition is pinned by a test of its hash.
- **Two connected wireless adapters identify no link.** The listing cannot
  say which one carries the traffic.
- **Profile binding is optional**, because no QPC profile is declared yet. A
  capture that names no profile is judged under the one asked for.
- **The scheduler was not changed.** A separately paced monitor is a design
  on paper with its tests listed.

Limits that remain and are not closed by this revision:

- **Hashes bind files to each other, not to events.** A complete bundle
  fabricated together, consistent in every field, is accepted. Nothing here
  is signed, and nothing ties a capture to the time or the machine it
  claims. The checks stop accidents, substitutions and partial edits.
- **Egress is not observed.** If a wired interface carries the traffic while
  Wi-Fi stays associated, the link evidence still reads as established.
- **The link rule reads English field names.** Another display language
  gives no identity, which fails safe and makes capture unusable there.
- **The link rule has not met a full listing from this tablet**, and in the
  older listing format a crafted network name could stand in for the
  association (P15).
- **A roam and return between two snapshots 60 s apart is not seen.**
- **The matched comparison matches the path only.** Method, egress and
  condition are not in a row.
- **Three agreeing operators are not three independent errors.** Agreement
  among sources that share the access network says nothing about error they
  share (L2 is not L3).
- **The whole QPC timescale has run on synthetic data only**, including
  every rule added in this revision.

The exact-arithmetic comparison was repeated on the final code with the
kept scripts, and every count of revision 2.2 was reproduced. A second
checker, again without sight of the tests or the reasoning, wrote fresh
references for the rules added here: the count of owed exchanges (20,000
random cases), the acceptance measures with a minimum (6,000), the matched
comparison (5,000), the binomial table and the window counts. It found no
disagreement with those rules. Asked to break the two P0 corrections, it
found no completion record that contradicts its files through `analyze.py`,
and five listings that gave a link identity without the access point's
address. Each of the five was reproduced as a failing test and closed (P15);
a sixth, the crafted network name, is recorded as a limit. It also showed
that a direct caller passing an empty binding skipped the comparison, which
is closed, and that the contamination marker's comparison at exactly 5 ms is
decided by floating-point rounding, which is recorded in section 10 and not
changed, because the marker is descriptive and the recorded figures rest on
it. The counts are in
[`verification/oracle/README.md`](../verification/oracle/README.md).

Not changed by this revision: every measured figure for the recorded runs
and their outcomes, every acceptance limit, the endpoint rule, and the three
claim levels.

### Revision 2.4 — campaign timing and interpretation

**Elapsed duration.** Capture contract 3 adds `round_clock` to the completion
record. It contains `first_ns` and `last_ns` at the starts of the first and
last rounds and `end_ns` after the final period, all on QPC. The grid still
begins at the earliest send and closes at the later of the last send and
the last round start. The final sleep cannot close another window. The same
grid drives scoring, link coverage and invalidation. A stopped address owes
no more exchanges. Its silence cannot remove the remaining observation time.
Without these marks a run missing the last completed round has insufficient
evidence. An older file with observations through its last round can still be
judged. No schedule expands an untrusted count into one object per round.

The poll period must agree with the capture arguments when present. For
rounds i and j with j greater than i, the send in round i can occur late.
At least j − i − 1 full periods must still fit before the first send in j.
Actual marks also constrain the row timestamps, round span and final period.
The 1 ms scheduling tolerance allows clock-read skew only. It contributes
nothing to the estimator and has no empirical accuracy interpretation.
A contradictory clock or cadence is exit 2. A period outside the admitted
4 s to 14 day range cannot support this capture contract.

**Reproduction.** A simulated hour has 360 rounds at 10 s, three voters and
five acquisition windows. With 1,080 good replies the run passes 54/54.
If every address asks to stop in round 216 (zero based), the probe writes
651 rows. Revision 2.3 passed 31/31. Revision 2.4 reports 31/54 and fails,
the same coverage as continuous timeouts from the same round. A single
retirement with three healthy voters retains coverage. See `tests/test_campaign.py`.

**Evidence.** Before the first query the writer hashes the manifest. If the
digest changes before completion it keeps the partial evidence and issues
no completion record. Contract 3 checks identity encoding, send brackets
and successful receive brackets, single-interface slots and the start
time against the first exchange. A missing AP observation still denotes
unknown state. A malformed identity cannot establish continuity.

**Strict campaign.** Require a named QPC profile with matching definition,
a manifest digest, at least three agreeing operators, and consistency of
the requested roster with the pinned roster when the arguments are present.
An explicit two-operator diagnostic remains available for ordinary analysis.
The existing `qualification` and `qualifying` fields retain their compatibility
meanings. Only `campaign_pass` signifies successful strict analysis. The
analyzer prints its verdict after saving. Missing evidence yields 3 unless
a criterion failed (1). Contradictions and storage errors yield 2.
Profile v1 and all four thresholds are unchanged.

**Limits.** These checks cannot authenticate a fabricated bundle, prove the
independence of the operators or establish which interface carried a packet.
D6, D7 and the QPC profile remain open. A separate declaration must still
freeze the operator identities, roles, approved cadence and conditions.
The held-out experiment and independent UTC reference remain outstanding.
[Experiment B](NEXT-EXPERIMENT.md) gives two indistinguishable clock histories
that differ by 3.510 ms. [The retained verifier](../verification/oracle/README.md)
records the reproducible arithmetic checks.
