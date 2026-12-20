# UTC quorum over Wi-Fi: runbook

How to run, judge and extend the measurements defined in the
[specification](SPEC.md) (`WHT-UTC-Q-1`). Piece numbers P1-P17 refer to it.
Task numbers refer to the original design sequence. Follow the status gates below.
Private run filenames are examples. No recorded inputs ship in this folder.

Run every command from the `research/utc_quorum` folder in PowerShell.

For separate Windows adjustment telemetry and retrospective alignment with
screened station TSF, see [the local clock runbook](LOCAL-CLOCK.md).
These diagnostics never supply the campaign vote or its UTC bound.

Each procedure carries one of these tags:

| Tag | Meaning |
|---|---|
| TODAY | Works with the code as it is now |
| AFTER TASK n | Needs that plan task finished first |
| NEEDS HARDWARE | Needs a purchase decision (D2 or D3 in the spec) |
| YOUR ACTION | Changes a setting. You do it, you revert it; no script does |

## Rules for every run

These come from P7, P15 and P16. Each exists for a reason, given beside it.

1. **Declare, then run, then read.** Criteria are fixed before a run's
   measurements are looked at. *Why: a limit chosen after the result is not a test.*
2. **Never edit a file under `runs/`.** New analysis means a new file under
   `results/`. *Why: every result must be reproducible from the original bytes.*
3. **Every window counts.** Windows with no quorum, with gaps or with link
   changes stay in the denominator. *Why: otherwise a method looks better by refusing hard cases.*
4. **One change per experiment.** *Why: two changes cannot be told apart afterwards.*
5. **A failed run stays failed.** Fix the cause, then make a new run. Record both.
6. **Be a polite client.** Never under 4 s per server. Never more than 12
   servers. If a server sends kiss-o'-death the probe drops it for the run;
   leave it out for a day. *Why: a refused client loses a voter.*
7. **Stop the run** if two or more operators stop answering for over 5 minutes.

## R1. Preflight (TODAY)

Solves: P15. A result means nothing without its conditions.

| Check | Command | Expected on this tablet |
|---|---|---|
| Python | `python --version` | 3.11 or later (3.14.3 today) |
| Power | Look at the battery icon | On AC for idle and load runs |
| Wi-Fi power saving | See command below | AC index `0x00000000`, DC `0x00000002` |
| Link | `netsh wlan show interfaces` | Connected, 6 GHz, 802.11be, signal near -46 dBm |
| VPN | `Get-NetAdapter` then read the Status column | No VPN or tunnel adapter is `Up` |
| Windows Time | `w32tm /query /status` | Source `time-a.nist.gov`, poll interval 64 s |
| Sleep | Lid open; sleep-when-plugged-in set to Never for the run | Tablet stays awake |
| Traffic | Nothing large downloading | Idle, unless this is a load run |

```powershell
powercfg /query SCHEME_CURRENT 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1
```

The probe records the conditions itself at start, every 60 s and at the end.
To look at them by hand before a run:

```powershell
netsh wlan show interfaces | Select-String 'State|Band|Channel|Radio type|Rssi' | Out-File -Encoding utf8 runs\conditions-manual.txt -Append
```

That filter leaves out the network name and access point address on purpose.

## Revision 2: read this before any new capture

The specification was corrected on 2026-12-16 after an external review (spec
section 12). What that changes here:

- **No new capture at 10 s against a NIST host until decision D7.** NIST asks
  clients to poll no faster than once per 256 s, on top of its 4 s limit. The
  default server list includes NIST hosts, so the two commands in R2 are on
  hold as written. `probe.py` refuses to start a run that would do this
  (exit 2), and has no flag to override it.
- **A new capture cannot be judged yet.** New captures are schema v2 and are
  judged on the QPC timescale. Profile v1 is for the system timescale, so
  `analyze.py` exits 2 on them until a QPC profile is declared, before the run.
- **The old "provable" figure was not a bound.** Read `bound radius
  (majority-compatible)` instead. For the recorded hour it is 7.2 ms (median),
  not 2.9 ms.
- **Both recorded runs are exploratory.** Profile v1 was declared at
  22:48:44Z, after both had started. Their verdicts stand as evidence; neither
  is a qualifying test.
- **A verdict needs 30 judged windows and a 60 s window.** The two-minute
  smoke run now ends in exit 3 (insufficient evidence), not a pass.
- **One capture at a time.** A capture holds `runs\probe.lock`. If a capture
  crashed and left it, delete that file by hand once no capture is running.
- **R7 and R8 are held.** The wired comparison must pair exchanges round by
  round, and the reference must reach the tablet over Ethernet, not over the
  Wi-Fi path being tested (spec P11, P12; decisions D2, D3, D8).

## Revision 2.2: what changed for the operator

The specification was corrected again on 2026-12-17 after a second
independent review (spec section 12).

- **Exit 0 now means one thing.** A qualifying pass: every criterion passed,
  the profile was declared before the run, the window is 60 s, at least 30
  windows were judged, the evidence is complete and the link was established
  for every window. The qualification line shows `qualification: QUALIFYING PASS`, or
  `qualification: not qualifying` and why. An exploratory result with no
  failed criterion now exits 3.
- **A capture leaves four files.** The run, the conditions, the manifest and
  a completion record written last. Keep them together. A run without its
  manifest or completion record cannot qualify.
- **Names at one address are one source.** If two names in the roster reach
  the same address under different operators, neither votes, and the output
  says so under `sources excluded from voting`.
- **The link has to be shown for the whole run.** Snapshots are taken every
  60 s. A stretch with no connected snapshot on both sides leaves its windows
  unestablished, and the run is insufficient evidence (exit 3).
- **NIST's 256 s is kept per address by the pacer**, not only checked at
  start. Decision D7 is still open and still yours.
- **Comparisons are matched by server** (R6).
- **No capture has been made under these rules.** Everything above was
  tested on synthetic data and on replays of the recorded files.

## Revision 2.3: what changed for the operator

The specification was corrected a third time on 2026-12-17 after a third
independent review (spec section 12). Nothing was captured for it.

- **Read `qualification`, not only the exit code.** Exit 0 still means a
  pass under the selected mode. The qualification line and the result's
  `qualification` field say of what: `QUALIFYING PASS` (`campaign`) for a
  run with its manifest, link record and completion record, or `LEGACY
  REPLAY PASS` (`legacy replay`) for a schema v1 run scored on its rows
  alone. `qualifying` is true only for a campaign. A replay must never be
  cited as a qualification.
- **`--campaign` for a campaign.** With it, `analyze.py` cannot exit 0 on a
  legacy replay: the result is insufficient evidence (exit 3). Use it for
  every run of a declared campaign, and in any script that acts on the exit
  code.
- **The completion record is checked against everything it names.** Run
  file, run id, row count, round count, conditions file and, for a capture
  under contract 3, the manifest. If any of the four files is edited,
  swapped or renamed afterwards, the run cannot be judged (exit 2). Keep the
  four files together, under the names the capture gave them, and never
  edit them.
- **A link identity needs the access point's address.** A snapshot from
  which the associated access point's address could not be read (hidden,
  missing, another language, two connected adapters) gives no identity, and
  its windows are unestablished (exit 3). Check the first snapshot of a run
  before relying on the rest: `link_id` must not be `null`.
- **Capture contract 3.** Runs captured under contract 2 or 1 are still
  read and reported, and cannot qualify, because nothing shows their link
  identity was an access point's.
- **Three operators must agree.** On a QPC profile a window counts only when
  at least `min_agreeing` operators are in the overlap. The default is three.
  A diagnostic can request two, which is ineligible for strict qualification. Two of three agreeing forms a window and does not count.
  The output says how many windows fell short. Profile v1 is unchanged.
- **The capture can name its profile.** `probe.py --profile ID` records the
  profile and the hash of its definition in the manifest. A result under any
  other profile or definition is exploratory. Only a declared QPC profile
  can be named, and none is declared yet.
- **Comparisons need 300 matched exchanges an arm** (R6), counted on the
  paths both arms share.
- **One loop, one cadence.** A slowly paced server in the roster slows every
  server. A separately paced monitor is designed and not built
  ([the next experiment](NEXT-EXPERIMENT.md), section 2.3).

## Revision 2.4 campaign checks

1. Freeze the approved roster, cadence, round count, run roles, conditions and
   profile before the first packet. Require at least three agreeing operators.
   There is currently no declared QPC profile. D6 and D7 remain open.
2. Keep the four files together. The manifest digest is checked before and
   after capture. A change stops completion and leaves the files for diagnosis.
   The completion record now includes `round_clock` with counter nanoseconds
   at the first and last round starts and the end of the final period.
3. Use `--campaign` with the profile named at capture. Require exit 0,
   `campaign_mode=true` and `campaign_pass=true` in the saved result.
   Compare the actual roster and schedule with the approved declaration.
   The older `qualification` and `qualifying` fields also support ordinary
   analysis. They cannot replace this check.
4. If the last server requests silence, never resume its queries to fill the
   file. Empty rounds still consume scheduled time. In the synthetic 360-round
   control, stopping in round 216 gave 31/54 coverage and exit 1. Without
   clock marks, a silent final stretch cannot qualify.
5. Exit 2 requires correcting the input or storage failure. Preserve original
   files. Recover a matching bundle from the original acquisition or classify
   the evidence as unavailable. No clock, adapter or service rollback is needed.
   Exit 3 indicates an exploratory or insufficient result when no criterion
   failed. Keep all measured failures, including partial campaigns.

## R2. Capture (ON HOLD as written, see above)

Solves: P1, P2, P16. Produces the raw exchanges everything else replays.

A two-minute smoke run, to confirm the servers answer:

```powershell
python probe.py --rounds 14 --period 10
```

A qualifying hour (360 rounds of 10 servers):

```powershell
python probe.py --rounds 360 --period 10
```

While it runs: keep the lid open, stay on the same network, and do not start
or stop a VPN. Ordinary light use is fine for an idle run.

Check it finished properly:

- The last console line names a file under `runs\`.
- Beside it are `<run>.conditions.jsonl`, `<run>.manifest.json` and
  `<run>.complete.json`. If the last is missing the capture did not close
  properly; keep the files, record the attempt (R12), and make a new run.
- The completion record names the run id, the rounds completed, the row
  count and the SHA-256 of the run, conditions and manifest files. Analysis
  compares every one of them. Do not rename, edit or regenerate any of the
  four files; a record that no longer matches cannot be judged.
- The first line of `<run>.conditions.jsonl` has `"state": "connected"` and
  a `link_id` that is not `null`. If it is `null`, the access point's
  address could not be read and the run cannot establish its link: stop,
  find out why (R1), and do not spend an hour on it.
- Row count is rounds times servers (3,600 for the hour), minus servers dropped
  for kiss-o'-death.
- The summary table lists every server. Servers with failures are named below it.

A **load run** is the same command with a sustained download over the same
Wi-Fi link and a CPU workload running throughout. Record the actual bytes moved
and the duration, as the 2026-10-10 TSF load hour did.

## R3. Judge a run (TODAY)

Solves: P7. Turns an hour of exchanges into a pass or fail on repeatability.

```powershell
python analyze.py runs\historical-hour.jsonl --window 60
```

How to read the output:

| Line | Meaning | Spec |
|---|---|---|
| `quorum formed in N/M windows` | How often a majority of at least three eligible operators overlapped. A majority of three is two: this line does not say three agreed | P4, P5 |
| `agreement below the declared minimum of K operators in X of Y judged windows` | Printed only when it happened. Windows that formed with fewer than `min_agreeing` operators in the overlap. They count against coverage and against the under-1 ms share | P6 |
| `all voters agreeing in X of Y` | How often that majority was every voter, not two of three | P5 |
| `operators outvoted` | Times an eligible operator fell outside the majority | P5 |
| `voter agreement span ms` | Spread of the voters' best estimates per window | P6 |
| `bound radius (majority-compatible) ms` | How far UTC can be from the estimate if a majority of operators' intervals are right. About 7 ms over the internet | P5 |
| `tightest overlap half-width (not a bound) ms` | Where the most voters agree. A wrong voter can narrow it, so it bounds nothing | P5 |
| `quorum median offset ms` | Where the group puts UTC relative to the tablet clock, over the run. Its range shows how much the system clock moved | P8 |
| Voter table | Each voter's typical offset from the group and how much it wanders | P13 |
| Server table | Failures and the share of contaminated exchanges per server | P2, P9 |
| Acceptance table | Measured value, declared limit and verdict per criterion | P7 |
| `sources excluded from voting` | Names that did not count as independent sources, with the reason | P4 |
| `completion` | `complete`, `incomplete` or `not recorded`, from the manifest and the completion record. A schema v1 run says `legacy replay`: no manifest existed when it was captured | P7 |
| `capture contract` | Which capture rules the run was made under; `not recorded` for runs before revision 2.2. Only contract 3 establishes the access point's identity | P15, P16 |
| `qualification` | The one line that says what this result may be cited as: `QUALIFYING PASS`, `LEGACY REPLAY PASS (not a campaign qualification: ...)`, or `not qualifying (...)` with the reasons | P7 |

An L2 statement requires all four criteria, a saved strict campaign pass and
the declared experimental conditions. Its scope is that run. `LEGACY REPLAY PASS` is a statement about
the rows of an old file and supports no qualification. A `FAIL`
on a span line has more than one possible cause (the clock moving, or the two
directions of a path differing); steady drift cannot explain the recorded hour's worst window,
but a discrete adjustment remains possible (spec P8).
Do not re-judge it under different limits.

The command writes a result file under `results\` and never overwrites one.
Exit codes: 0 a pass, and `qualification` says whether it is a campaign's
or a legacy replay's; 1 at least one criterion failed; 3 none failed but the
result does not qualify (no data, no declared limit, fewer than 30 judged
windows, incomplete evidence, link not established, a capture contract below
3, a legacy replay under `--campaign`, or exploratory); 2 the run could not
be judged (empty, defective, contradicting its manifest or its completion
record, an unreadable manifest or record, or the wrong timescale for the
profile).

For a run of a declared campaign, judge with `--campaign`:

```powershell
python analyze.py runs\<file>.jsonl --profile <declared profile id> --campaign
```

The result file's fields that say what was judged: `qualification`,
`qualifying`, `campaign_mode`, `campaign_pass`, `round_clock` when recorded,
`legacy_replay`, `min_agreeing`,
`windows_below_min_agreeing`, `declared_profile` (what the capture named, or
`null`), `inputs` (SHA-256 of each of the four files as read) and
`reasons`.

The bound printed for the recorded hour (median 7.2 ms) is conditional: on a
majority of operators being within their advertised root distance, on widths
recorded under schema v1, and on the system clock not moving between the
exchanges of a window. It is not a measured error.

## R4. Replay a run under the current policy (TODAY)

Solves: P4, P5. Lets a policy change be tested without touching a server.

```powershell
python probe.py --replay runs\historical-short.jsonl
```

## R5. Find where contaminated exchanges come from (AFTER TASK 6)

Solves: P9. About a quarter of exchanges carry 10 to 50 ms of one-way delay.
Power saving is already at Maximum Performance on AC, so the cause is not known.

```powershell
python probe.py --rounds 180 --period 10 --hop --label hop-attribution
```

Then compare the hop file's spikes with the NTP contamination column:

| Hop round trip | NTP exchanges | Conclusion | Next |
|---|---|---|---|
| Spikes above 5 ms at a similar rate | Contaminated | The Wi-Fi or LAN hop is the cause | R6 |
| Stays under 5 ms | Contaminated | The router, modem or beyond | R7 will confirm; R6 will not help |
| No answer by TCP or ICMP | Any | The gateway cannot be timed | Go to R7 |

A refused connection takes Windows about 2 s to report, so it cannot time the
hop. The probe uses an open port on the gateway when there is one and falls
back to an ICMP echo by itself when there is not. The `method` column of the
hop file shows which was used; it must be the same for the whole run.

## R6. Test ways to reduce contamination (AFTER TASK 6, partly YOUR ACTION)

Solves: P10. Fewer contaminated exchanges means fewer queries and shorter windows.

Run each arm for 30 minutes (`--rounds 180`). Alternate baseline and change
(A, B, A, B) so time of day cannot masquerade as an effect.

| Arm | What changes | How | Revert |
|---|---|---|---|
| Baseline | Nothing | `--label baseline` | n/a |
| Pre-wake | A tiny datagram to the gateway 20 ms before each query | `--prewake-ms 20 --label prewake20` | n/a (a flag) |
| Scans off | Windows stops background scanning | YOUR ACTION, below | Below |
| 5 GHz | The link moves from 6 GHz | YOUR ACTION: change `Preferred Band` in the adapter's advanced properties | Set it back to `6Ghz Band Preferred` |
| Battery | Power saving goes from index 0 to 2 | Unplug | Plug in |

Scans off, in an elevated terminal. While it is off Windows will not reconnect
by itself if the link drops, so turn it back on straight after the run:

```powershell
netsh wlan set autoconfig enabled=no interface="Wi-Fi"
```

```powershell
netsh wlan set autoconfig enabled=yes interface="Wi-Fi"
```

Changing the band drops and re-forms the link. That is a new link epoch (P15):
run R1 again before measuring.

Decide with:

```powershell
python compare.py runs\<baseline file>.jsonl runs\<changed file>.jsonl
```

Read `match_scope` before attributing a change to Wi-Fi. A blank interface
means endpoint-only matching. Even an interface label needs independent
egress evidence. A separated result requires at least 300 valid exchanges in
each arm on the paths the two arms share (`matched_n_a`, `matched_n_b`), and
a 95% interval for the matched difference that excludes zero. The matched
difference compares each server, at one address over one interface, with
itself across the two arms, so an arm that merely heard more from a noisier
server cannot look like an effect. Read what was left out before trusting
the answer: `unmatched_a` and `unmatched_b` (valid exchanges that entered no
matched pair), `excluded_strata` (paths with data in only one arm) and
`endpoint_changes` (servers whose address or interface differed between the
arms). A large unmatched share means the arms were not the same experiment.
The pooled rates are printed too, as description only. Otherwise record "no
demonstrated effect" and leave the setting as it was.

A separated result shows that the label and the rate went together in these
runs. Alternating the arms is what lets that be read as the change's doing;
two arms run once each, hours apart, cannot tell the change from the time of
day.

## R7. Wired differential (HELD by spec revision 2, NEEDS HARDWARE)

Solves: P11. Measures what the Wi-Fi hop adds, using no trusted clock.

1. Plug a USB-C Ethernet adapter into the same router the access point uses.
   Keep Wi-Fi connected.
2. Find the two local addresses:

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -in 'Wi-Fi','Ethernet' } | Select-Object InterfaceAlias, IPAddress
```

3. Note the wired adapter's sent-packet count, capture for 30 minutes, then
   note it again:

```powershell
Get-NetAdapterStatistics -Name 'Ethernet' | Select-Object SentUnicastPackets
```

```powershell
python probe.py --rounds 180 --period 10 --iface wifi=<Wi-Fi address> --iface eth=<wired address> --label differential
```

4. The count must have risen by at least rounds times servers. If it has not,
   the wired queries left by Wi-Fi and the run is void.
5. Analyze:

```powershell
python differential.py runs\<file>.jsonl
```

| Result | Meaning |
|---|---|
| Median near 0, range under 0.3 ms | Wi-Fi adds little asymmetry at best case. E3 is characterized |
| Steady non-zero median | A fixed Wi-Fi bias. It can be subtracted; record its sign and size |
| Range above 0.3 ms | The Wi-Fi hop wanders. Sub-millisecond over Wi-Fi needs R6 fixes first |
| Contamination on Wi-Fi only | Confirms the hop as the source of E6 |
| Contamination on both | The cause is beyond the router |

The wired side is not perfect: a USB adapter adds up to 0.1 ms of its own
(a declared allowance, not a measurement).

## R8. Independent reference and calibration (HELD by spec revision 2, NEEDS HARDWARE)

Solves: P12, P13. The only path to saying "accurate to UTC".

Before any measurement, write down:

- What the reference is: a GNSS receiver with a pulse-per-second output
  disciplining an NTP server, on a wired port of the same router.
- Its uncertainty `U_ref` and where that figure comes from. It must be at most
  0.05 ms. An assumed figure does not count.

Commission it:

```powershell
python probe.py --rounds 6 --period 4 <reference address>
```

Expect stratum 1, a root distance well under 0.1 ms, and no failures. Confirm
on the device itself that GNSS is locked and the pulse input is active.

Calibration run, one hour, both interfaces, reference included:

```powershell
python probe.py --rounds 360 --period 10 --reference <reference address> --iface wifi=<Wi-Fi address> --iface eth=<wired address> --label calibration
```

```powershell
python calibrate.py runs\<file>.jsonl --reference <reference address> --reference-uncertainty-ms 0.05
```

This procedure is held, and its commands are kept for the record only. As
first written it queried the reference "Wi-Fi only". That cannot give an L3
residual: a reference seen over Wi-Fi shares the hop's asymmetry with every
server, and the residual cancels the error being looked for (spec P12). The
reconciled rule is:

- the quorum is formed from Wi-Fi exchanges only;
- the reference is read at the same time over Ethernet, or as a pulse
  timestamped on the tablet (decisions D2, D3, D8);
- the reference never votes, never enters source selection or the rate, and
  never calibrates the run it judges;
- calibration and validation are separate runs.

Qualifying campaign for an L3 statement (profile `wht/utc-quorum-l3-v1`,
declared before the first run): one idle hour and one load hour on each of
three days, quorum over Wi-Fi, reference over the wired path, recorded but
never voting.

```powershell
python analyze.py runs\<file>.jsonl --profile wht/utc-quorum-l3-v1 --calibration calibration\<id>.json --reference <reference address>
```

Every one of the six runs must pass. Then, and only then, the section 1
sentence of the spec may be written, with the six runs cited beside it.

## R9. First QPC-timescale hour (NEEDS decision D7 and a declared QPC profile)

Solves: P8, P14. Removes Windows Time's own motion from the result.

What has to be fixed before the first packet, and what one hour can and
cannot show, is set out in [the next experiment](NEXT-EXPERIMENT.md). Profile
v2 is only proposed: it has to be added as a new entry, with its
`min_agreeing`, and committed before the run. The capture then names it, and
the manifest and the result record the SHA-256 of its definition. The roster
needs at least three, preferably four, operators that may be polled at the
research cadence; the recorded roster has two besides NIST.

1. Confirm the v2 profile is unchanged since before this run:

```powershell
git log -1 --format="%H %cI" -- utc_quorum/acceptance.py
```

2. Capture as in R2, adding `--profile wht/utc-quorum-acceptance-v2` and one
   round beyond the hour (`--rounds 361`): 360 rounds give 59 windows and 54
   judged, because the last window is never closed; 361 give 60 and 55. The
   run file now carries raw QPC.
3. Judge:

```powershell
python analyze.py runs\<file>.jsonl --profile wht/utc-quorum-acceptance-v2 --campaign
```

The first 5 windows of the run are `acquiring` and are not judged, by
declaration. Windows after a break are marked `reacquiring` and are judged.

## R10. When a result stops being valid

Solves: P13, P15. A result belongs to one link, one path and one build.

| Event | What lapses | Action |
|---|---|---|
| Wi-Fi driver or access point firmware update | Hop characterization (R7) | Repeat R7 |
| Roam, band or channel change | The current link epoch | Automatic invalidation; nothing to redo unless it persists |
| A server's minimum delay shifts by over 1 ms or 10% | That server's calibration | Automatic; repeat R8 when the reference is available |
| New ISP, modem or router | All calibration and R7 | Repeat R7 and R8 |
| Calibration older than 30 days | L3 wording | Output falls to L2 until R8 is repeated |
| A leap second is announced | Any run that spans the leap instant: the analysis does not handle the 1 s step | Do not capture across it. Note it in the run record |

## R11. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| A server shows `TimeoutError` now and then | Packet loss or server-side rate limiting | Normal under a few percent. Above 10%, drop it from the next run |
| `kiss-o'-death` | The server is asking us to stop | The probe already stopped. Leave it out for a day |
| `quorum: declined` | Under three operators had 3 valid exchanges, or no majority overlapped | Read the server table; check R1 |
| Span fails, coverage passes (profile v1) | Not known. The clock moving inside windows is one candidate; unequal delay in the two directions is another | Judge a new run on the QPC timescale to separate them |
| A voter's bias wanders | Its route is changing | Keep it as a monitor, not a voter |
| Row count is short | Sleep, lid close or Wi-Fi drop | The run is void for acceptance; keep the file and record why |
| Every server contaminated in the same round | A local event: scan, roam or heavy traffic | Check the conditions snapshots |
| `analyze.py` exits 2 | The run is empty or has defects, or the profile's timescale does not match the run | Read the printed reason. Use v1 only for runs made before Task 2 |
| `analyze.py` exits 3 | No criterion failed, but there were under 30 judged windows, a criterion had no data, the link was not established, the capture contract is below 3, or a legacy replay was judged with `--campaign` | Read the saved reasons and the qualification line |
| `the completion record ... does not match` or `is for another run` (exit 2) | One of the four files is not the one the capture wrote: edited, swapped, renamed or regenerated | Restore the original four files. If they are gone, the run cannot be judged; record it (R12) |
| `link state not established` with `link_id` null in the snapshots | The access point's address could not be read from the adapter listing | Check R1. A hidden address, another display language or two connected adapters all give this |
| `agreement below the declared minimum` | Windows formed with fewer operators in the overlap than the profile requires | Read the voter and server tables: an operator is timing out or being outvoted. A roster of exactly three has no spare |
| `probe.py` exits 2 with `refused: NIST asks...` | The run would poll a NIST host faster than once per 256 s | Decision D7: leave NIST out of fast runs, or poll it slowly |
| `another capture is running` | `runs\probe.lock` exists | Wait, or delete the file if a capture crashed |
| `inverted interval` error | The system clock stepped backwards inside an exchange | The exchange is left out; if it recurs, check Windows Time |

## R12. Recording a run

Solves: the reproducibility goal shared with the TSF research. Write one entry
per run, including failed and void ones:

```text
Run file and SHA-256:
Manifest, conditions and completion files, and their SHA-256:
Question this run answers:
Profile ID, when it was declared, and the profile SHA-256 from the result:
Code revision (git commit):
Conditions at start and end (R1):
Arms or labels:
All attempts, including aborted ones:
Result (measured values and verdicts):
Interpretation and what it does not show:
Next decision:
```

```powershell
Get-FileHash runs\<file>.jsonl -Algorithm SHA256
```

Raw runs, condition snapshots, calibration files and anything naming the
network stay local. Aggregates, criteria, code and these documents can be
published, following the boundary the existing repositories already use.
