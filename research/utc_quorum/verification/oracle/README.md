# Independent exact-arithmetic check

These scripts were written by a separate checker during revision 2.2 of the
[specification](../../docs/SPEC.md). It had not seen the repository's tests
or the reasoning behind the code. It was given the rule of spec P8 as text
and wrote its own generator of synthetic runs and its own oracle in exact
fractions. They are kept so the counts quoted in the specification can be
reproduced, and so the check can be repeated when the rules change.

Everything here is offline. Nothing sends a packet, reads a clock that
matters, or touches `runs/` or `results/`. The scripts write only to a
temporary folder.

## What each script does

| Script | What it does |
|---|---|
| `sim.py` | The generator and the oracle. `make_run(seed, mode)` builds a synthetic run with a known truth: a counter with a rate error inside or at the 100 ppm allowance, three to seven operators, some of them wrong. `oracle_windows` computes each window's majority-compatible region from the rule, in `fractions.Fraction`, without calling the package |
| `run_compare.py N mode...` | For seeds 0 to N-1 in each mode: the package's bound against the oracle's, window by window, and whether the truth is inside it |
| `extra_stats.py` | The point estimate against the bound, and the same comparison with the rows shuffled (every tenth seed) |
| `via_loader.py` | The same comparison after writing the rows as JSON lines and reading them back through `exchange.load_run` (three modes, seeds 0 to 299) |
| `adversarial.py` | Hand-built cases: a wrong narrow host, low counter frequencies, a tie, a clock step, NTP timestamp truncation |
| `cli_check.py` | Drives `analyze.main` over synthetic bundles, one per outcome |

The modes are `random`, `three`, `edge`, `drag` and `many`. The seed is the
only source of randomness (`random.Random(seed)`), so a run is repeatable.

## How to run it

From this folder, with Python 3.11 or later. Each script tests the code two
folders up, or the copy named by `WHT_CODE`.

```powershell
python -I -B run_compare.py 1500 random three edge drag many
```

```powershell
python -I -B extra_stats.py
```

```powershell
python -I -B via_loader.py
```

```powershell
python -I -B adversarial.py
```

```powershell
python -I -B cli_check.py
```

The first takes several minutes: the oracle works in exact fractions.

## Counts

The loader and shuffle rows reuse seeds from the first run. Keep these counts separate.

| What was counted | Revision 2.2 | Revisions 2.3 and 2.4, each run |
|---|---:|---:|
| Synthetic runs (5 modes, seeds 0 to 1,499) | 7,500 | 7,500 |
| Windows evaluated | 29,810 | 29,810 |
| Windows formed | 24,802 | 24,802 |
| Formed windows whose bound, piece count and bound voters equal the oracle's | 24,802 | 24,802 |
| Windows where the oracle finds a region and the package forms none (its rate fit declined) | 5 | 5 |
| Formed windows with a majority of the selected representatives correct | 23,426 | 23,426 |
| Of those, truth inside the bound | 23,426 | 23,426 |
| Formed windows without that majority | 1,376 | 1,376 |
| Of those, truth outside the bound | 75 | 75 |
| Individual correct intervals checked to contain the truth | 84,796 | 84,796 |
| Smallest margin of a correct interval, ns | 90.275 | 90.275 |
| Formed windows with the point estimate outside the enclosing bound | 1,819 | 1,819 |
| Formed windows with the radius short of an enclosing end | 0 | 0 |
| Shuffled rows: formed windows equal to the oracle's | 2,423 of 2,423 | 2,423 of 2,423 |
| Through the loader: formed windows equal to the oracle's | 2,993 of 2,993 | 2,993 of 2,993 |
| Problems reported by `run_compare.py` | 0 | 0 |

The revision 2.3 counts were produced twice on fresh copies of the working
files on 2026-12-17: once after the third review's corrections, and once
more after the corrections that followed the second checker (below). The
window code did not change between revisions 2.2 and 2.3, so identical
counts are what should be expected; the rerun shows nothing else moved them.

`cli_check.py` on the final code: 20 synthetic bundles; 3 exit 0 (complete
evidence, the same with `--campaign`, and a schema v1 replay, which reads
`LEGACY REPLAY PASS`), 1 exits 1, 6 exit 2 and 10 exit 3.

## Revision 2.4 checks

The original checker supplied the generator and exact arithmetic. The
project now maintains the scripts. This rerun uses the independently
written reference calculation. It does not commission a new oracle.

- `sim.py` resolves equal integer delays by send instant, round and interface.
  The generated physics and random sequence are unchanged.
- `run_compare.py` exits nonzero on any reported problem or an empty
  conditional sample. Perturbing each formed upper endpoint by 1 ns in
  memory on the first ten random seeds gives 42 problems and exit 1.
- `extra_stats.py` compares complete original and shuffled window records
  directly and checks the shuffled endpoints against the rational oracle.
  A length mismatch, changed result or incorrect endpoint fails the run.
- `via_loader.py` checks the round trip, window counts, exact endpoints and
  containment when a majority of selected representatives is correct.
  All 2,993 formed windows matched and 2,763/2,763 met the conditional check.
- `adversarial.py` checks the hand-built intervals, host tie, conversion
  loss and containment within the declared assumptions. The deliberately
  unsupported low frequencies illustrate failures outside them.
- `cli_check.py` compares each case with its expected exit and saved
  qualification fields. Its strict positive control names the profile and
  binds the manifest digest. Ordinary and strict passes differ in
  `campaign_pass`. The outcome counts above still hold.

Run the five commands separately and check each process exit. No script
requires a live capture. Use `tests/test_campaign.py` for the elapsed-time,
shared-asymmetry and evidence counterexamples.

## Changes made when the original scripts were retained

The following changes preceded revision 2.4.

- All but `sim.py`: the path to the code under test is read from `WHT_CODE`
  or taken as two folders up, where it had been a fixed scratch folder.
- `via_loader.py`, `cli_check.py`: output goes to a temporary folder.
- `cli_check.py`: its synthetic bundles were brought up to the revision 2.3
  evidence rules, without which every one is refused (the manifest names its
  schema and run, and the completion record names the run and the conditions
  file's bytes). Four cases were added: a record with an edited row count,
  a conditions file replaced after the capture, and `--campaign` on a
  complete bundle and on a schema v1 replay. Under the new rules "capture
  closed early" is a contradiction (exit 2), where it had been insufficient
  evidence (exit 3): the record counts fewer rounds than the file holds.

The table preserves the original hashes and gives the current SHA-256 values.

| Script | As written | Revision 2.4 |
|---|---|---|
| `adversarial.py` | `72e3b38675c907afb62abecba5c20471eae5b7eb4eb4819b3b18d361f934227d` | `c9f7890fab83b1867f577de5cfe9d8bfe9cf332037b7a324139aeeed962dae9b` |
| `cli_check.py` | `3083d1642f401606f2076c28f7cd50aa4a5405f7595500fc69864f7dfa327a01` | `f1d0dd034da7d0cd82424d70539293a6910ae9324485ac685a87d52ecb94b1cd` |
| `extra_stats.py` | `8fb135ebe9e08cd979e4a59a74e5d2d7b756c75cf8d45a14a0f0eb575abf5187` | `38c5500ada00e6aae1b0148b6e91a6bc301ea960ca401e34785291d59ab3b872` |
| `run_compare.py` | `c27a3e52a70cb95fc4db9649f38471f3fbffffb0bbc43aa80b66e7d0d979cef6` | `3f5f9fcf34310a41a6b231caab308017a8d33edb16e0e1e10b6f680cf28ed809` |
| `sim.py` | `660b2887bae08a1d9107ecd15e5667fff5c32f1dbaba1ff32b0bfab1add08333` | `fee87b71bc2f70e2fc1a687339716339ce996b1ecdac99eafbc7e940051e4737` |
| `via_loader.py` | `008f360cad66e1508b007d2f6c4461e866c598a6046359c9f20d7c570520a61b` | `66f20c4a3d3589bd0467f11cb31e1f2c47c20b1c3a533bd7f48a7c986f5b93c3` |

## The second checker (revision 2.3)

A second independent checker was given the rules added in revision 2.3 as
text, wrote its own references and compared them with the package. Its
scripts were scratch work and are not kept; its seeds and counts are:

| Rule | Seed | Cases | Agreement |
|---|---:|---:|---|
| Owed exchanges counted, not listed (`evidence.completion`) | 20261217 | 20,000 random, 12 hand-built | All. A round count of 10^12 beside 8 rows returns at once with the exact figures |
| Acceptance measures with a minimum agreeing count (`acceptance.measure`, `below_minimum`) | 424242 | 6,000 | All; nearest-rank percentiles checked for n = 1 to 2,000 |
| Matched comparison (`compare.compare_runs`) | 31337 | 5,000 | All, against a 60-digit reference |
| Binomial table of the experiment design | exact | 16 figures | Equal to the document's table at the precision printed |
| Window counts | none | 2 | 360 rounds: 59 windows, 5 acquiring, tail 18. 361 rounds: 60, 5, tail 3 |

What it found when asked to break the corrections, and what was done:

| Finding | Done |
|---|---|
| Five listings that gave a link identity without the associated access point's address: no `Name` lines; an empty `AP BSSID` label beside another address line; a colocated list printed one field a line; a second connected interface spelled `Connected` or listed before the first `Name`; the placeholder `02:00:00:00:00:00` | Each reproduced as a failing test and closed (`tests/test_conditions.py`, `AccessPointIdentity`) |
| A network name containing a line break followed by an address line, in the older listing format | Not closed. Recorded as a limit in spec P15 |
| A direct call with an empty binding skipped the record's conditions and manifest comparison | Closed (`tests/test_qualification.py`). `analyze.py` always passed a full binding |
| No completion record that contradicts its files gets through `analyze.py`, apart from a record without `manifest_sha256`, which ties its manifest by run id only | Documented limit (spec section 12) |
| The contamination marker's comparison at exactly 5,000,000 ns is decided by floating-point rounding | Not changed. Recorded in spec section 10; no exchange in the recorded hour is within 1 ns of the marker |
| `acceptance.min_agreeing` raises `KeyError` for a profile with no `timescale` | Not changed. Every profile declares its timescale, and `analyze.py` reads it first |

## The code these counts are for

SHA-256 of the runtime code tested for revision 2.4. If any
differs, the counts above are for other code and the scripts should be run
again.

| File | SHA-256 |
|---|---|
| `utc_quorum/__init__.py` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `utc_quorum/acceptance.py` | `b8f359979ef66f2f5ccfabfd8403f1deaea2b5d20bf4826c567585d997b156f2` |
| `utc_quorum/clockmodel.py` | `d6c501a1c470bea9ec5452c5554bb3dc54b66b8243e70dd1ad7511791b7f8ed1` |
| `utc_quorum/compare.py` | `13edc528946f19d58a2ac9661791bdc7d64980a8c756eb310ea6e5de88f12945` |
| `utc_quorum/conditions.py` | `5efe207eede7c3bd7c3b9573ef1b7eda0816d4cd2dd3ffa3497efe629727ad02` |
| `utc_quorum/estimate.py` | `423e3fdf4fc451fe052dc4035bcca8fcb9af6473ce680d42f1efa28d601f0053` |
| `utc_quorum/evidence.py` | `f7a7431e63dde10324e0b4fd8084df39b371ff361e3ec785d91e0107fdc86428` |
| `utc_quorum/exchange.py` | `5601b8bb9fc3ed1ee740f1f56a3f9c36f90d0a0ae958881f3d27ef721c63d9c2` |
| `utc_quorum/hop.py` | `af483e88ae61012f72da60640ae5857662f87c7781f17746b525d69202d51e71` |
| `utc_quorum/pacing.py` | `ae8bf4713aa49e49eb2ff0e1f6c2f02d76cac74d621a59e6b565148674a0257b` |
| `utc_quorum/quorum.py` | `fc6f9b0599edc388a5e3c8135d7b352e23030b4bb71ccdd48942449d51457bf4` |
| `utc_quorum/report.py` | `ebe7ab2f2a6d8efe868b98571f5210b8a118d44b0a03fae1166aeee6824d9cfc` |
| `utc_quorum/sources.py` | `8aa752ba1621d3344f31deda4763ddf21d5993aa5d26e25fcc860f1f008bc2e7` |
| `utc_quorum/windows.py` | `2c155a646b2b686484cc520f1dc056f027c2de0d14e0ab8a7c75ac2d6e3ab038` |
| `analyze.py` | `606edf7989191d0d2f1d0ccf3a536bb728c8c0d9822bd7514eaf23f279a3fa86` |
| `compare.py` | `33e8d62a4e0115fa6f81a1fbbae5b8cf9d37f0245d6def90e6c7df3c071b3d4a` |
| `probe.py` | `9a3672986df0be60621d06dc83c780c06480b10a17a547b7f194fa5a7a7823e5` |
