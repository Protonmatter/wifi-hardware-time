"""What must be on disk beside a run before its result can qualify. Reads files, sends nothing.

A window-by-window result says how well the rows that survived agree. Whether those rows are
the run that was declared is a separate question, answered here from the capture's own records:

- the manifest (written before the first query) declares the roster, the pinned addresses, the
  round count and the counter frequency;
- the completion record (written after the last row, schema `wht/ntp-run-complete-v1`) says the
  capture closed in order, which run it was, how many rounds it ran and rows it wrote, and
  which bytes it left in the run file, the conditions file and the manifest.

Every field of the record is checked against what is on disk (third review, P0): a record is
evidence only for the files it names. A run that contradicts its manifest or its record cannot
be judged (`RunError`). A run that is merely short of them is kept for diagnosis and can never
qualify: every shortfall is an `insufficient evidence: ` reason. A schema v1 run predates both
records; it is a legacy replay, and says so.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from .estimate import MIN_QPC_HZ, endpoint
from .exchange import MAX_TIME_FROM_MEDIAN_NS, MIN_PERIOD_S, SCHEMA, RunError, Sample

COMPLETE_SCHEMA = "wht/ntp-run-complete-v1"
MANIFEST_SCHEMA = "wht/ntp-run-manifest-v1"
CAPTURE_CONTRACTS = (1, 2, 3)   # the capture contracts this version reads; a manifest naming none predates the field
# From contract 3 a snapshot's `link_id` is None unless the associated access point's address was
# read. Before it, a connected snapshot with no such address carried a hash of the salt alone,
# and the salt is never stored: analysis cannot tell that identity from a real one.
LINK_IDENTITY_CONTRACT = 3
RECORD_FIELDS = ("run_id", "rounds_completed", "rows", "run_sha256", "conditions_sha256")
P = "insufficient evidence: "


def file_sha256(path: Path) -> str | None:
    """SHA-256 of a file's bytes, or None when there is no such file."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def read_bytes(path: Path) -> bytes | None:
    """A file's bytes, or None when there is no such file. Any other failure to read raises:
    a file that is there and cannot be read is not an absent file."""
    try:
        return Path(path).read_bytes()
    except FileNotFoundError:
        return None


def sha256(data: bytes | None) -> str | None:
    """SHA-256 of bytes already read (None for None), so what is hashed is what was parsed."""
    return None if data is None else hashlib.sha256(data).hexdigest()


def json_object(data: bytes | None, what: str) -> dict | None:
    """The JSON object in `data` (None for None). RunError when the bytes are not one: `what`
    names the file in the message."""
    if data is None:
        return None
    try:
        value = json.loads(data.decode("utf-8"))
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise RunError(f"{what} cannot be read")
    return value


def object_sha256(value: object) -> str:
    """SHA-256 of a JSON value in a canonical spelling (sorted keys, no spaces)."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def completion_record(*, run_id: str, rounds_completed: int, rows: int, run_path: Path,
                      conditions_path: Path | None = None, manifest_path: Path | None = None,
                      round_clock: dict[str, int] | None = None) -> dict:
    """The record a capture writes once its run file is closed. It binds the bytes it wrote:
    the run file, the conditions file (None: none was written) and, when `manifest_path` is
    given, the manifest. A record without `manifest_sha256` was written before that field
    existed; its manifest is tied to it by run id only."""
    record = dict(schema=COMPLETE_SCHEMA, run_id=run_id, rounds_completed=rounds_completed, rows=rows,
                  run_sha256=file_sha256(run_path),
                  conditions_sha256=file_sha256(conditions_path) if conditions_path else None)
    if manifest_path is not None:
        record["manifest_sha256"] = file_sha256(manifest_path)
    if round_clock is not None:
        record["round_clock"] = dict(round_clock)
    return record


def declared_profile(manifest: dict | None) -> dict[str, str] | None:
    """The profile the capture named in its manifest (`id` and `sha256` of its definition), or
    None when it named none. RunError when the field is there and is not that."""
    declared = manifest.get("profile") if manifest else None
    if declared is None:
        return None
    if not isinstance(declared, dict) or not all(isinstance(declared.get(k), str) for k in ("id", "sha256")):
        raise RunError("the manifest's profile declaration cannot be read")
    return dict(id=declared["id"], sha256=declared["sha256"])


def profile_mismatch(declared: dict[str, str] | None, profile_id: str, profile: dict) -> str | None:
    """Why a result under `profile` is not the one the capture was made for, or None. A capture
    that named no profile constrains nothing."""
    if declared is None:
        return None
    if declared["id"] != profile_id:
        return "exploratory: the capture was made for another profile than the one this result is under"
    if declared["sha256"] != object_sha256(profile):
        return "exploratory: the profile's definition is not the one the capture named"
    return None


def roster(manifest: dict | None) -> dict[str, str] | None:
    """server -> pinned address in canonical spelling, from the manifest's `servers`; None when
    the manifest has no usable roster."""
    entries = manifest.get("servers") if manifest else None
    if not isinstance(entries, list) or not entries:
        return None
    out: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("server"), str) or not isinstance(entry.get("ip"), str):
            return None
        if entry["server"] in out:
            raise RunError("the roster lists a server more than once")
        out[entry["server"]] = endpoint(entry["ip"])
    return out


def declared_rounds(manifest: dict | None) -> int | None:
    rounds = manifest.get("rounds") if manifest else None
    return rounds if type(rounds) is int and rounds >= 1 else None


def schedule_end(samples: list[Sample], manifest: dict | None, record: dict | None,
                 reasons: list[str]) -> int | None:
    """Validate the pacing evidence and return an extra grid endpoint for empty final rounds.

    The last start closes preceding windows. The end after the final sleep only checks
    elapsed time. Neither can manufacture an exchange. Call after checking the record.
    """
    if not manifest or manifest.get("capture_contract") != 3 or samples[0].schema != SCHEMA:
        return None
    period = manifest.get("period_s")
    if period is None:
        reasons.append(P + "no declared poll period")
        return None
    if (type(period) not in (int, float) or not MIN_PERIOD_S <= period <= 2 * MAX_TIME_FROM_MEDIAN_NS / 1e9
            or not math.isfinite(period)):
        raise RunError("the declared poll period is outside the supported run span")
    args = manifest.get("args", {})
    if not isinstance(args, dict) or any(k in args and args[k] != manifest.get(field)
                                         for k, field in (("period", "period_s"), ("rounds", "rounds"))):
        raise RunError("the manifest's schedule contradicts its capture arguments")
    step = round(period * 1e9)
    # Two successive round starts are at least one period apart. A send can be
    # delayed within its own round. With no recorded starts, drop that first
    # interval and bound all the remaining whole periods between any two rounds.
    # 1 ms is a consistency tolerance for reading two clocks, never an accuracy credit.
    slack = 1_000_000
    first_by_round: dict[int, int] = {}
    for s in samples:
        first_by_round[s.round] = min(first_by_round.get(s.round, s.q1_ns), s.q1_ns)
    earliest: int | None = None
    for index, q in sorted(first_by_round.items()):
        if earliest is not None and q + slack < earliest + index * step:
            raise RunError("the poll period cannot fit the observed rounds")
        candidate = q - (index + 1) * step
        earliest = candidate if earliest is None else max(earliest, candidate)
    if record is None:
        return None
    done = record["rounds_completed"]
    last_round = max(first_by_round)
    if "round_clock" not in record:
        if last_round < done - 1:
            reasons.append(P + "no round clock to establish a silent tail")
        return None
    marks = record["round_clock"]
    keys = ("first_ns", "last_ns", "end_ns")
    if not isinstance(marks, dict) or any(type(marks.get(k)) is not int for k in keys):
        raise RunError("the round clock requires three integer counter readings")
    first, last, end = (marks[k] for k in keys)
    if (not 0 < first <= last <= end or (done == 1 and last != first)
            or last - first + slack < (done - 1) * step or end - last + slack < step
            or end - first > 2 * MAX_TIME_FROM_MEDIAN_NS):
        raise RunError("the round clock contradicts the completed schedule")
    for s in samples:
        lower = last if s.round == done - 1 else first + s.round * step
        upper = end if s.round == done - 1 else last - (done - 2 - s.round) * step
        if s.q1_ns < first or s.q1_ns + slack < lower or max(s.q1_ns, s.q4_ns) > upper + slack:
            raise RunError("an exchange cannot fit in the recorded round schedule")
    return last


def _kissed(samples: list[Sample]) -> dict[str, int]:
    """address -> the first round in which it sent a kiss-o'-death."""
    first: dict[str, int] = {}
    for s in samples:
        if not s.ok and s.error.startswith("kiss"):
            address = endpoint(s.ip) or s.ip
            first[address] = min(first.get(address, s.round), s.round)
    return first


def check_against_manifest(samples: list[Sample], manifest: dict | None, *, run_id: str | None = None) -> None:
    """RunError when the manifest is not one this version reads (another schema, or a capture
    contract outside `CAPTURE_CONTRACTS`), when it is for another run than `run_id` (the run
    file's own name, when given), or when the rows contradict it: a server outside the roster,
    a row at another address than the pinned one, a round beyond the declared count, or a row
    to an address after that address sent a kiss-o'-death (capture never queries it again)."""
    if manifest is None:
        return
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise RunError("the manifest is not a manifest this version reads")
    contract = manifest.get("capture_contract")
    if contract is not None and (type(contract) is not int or contract not in CAPTURE_CONTRACTS):
        raise RunError("the manifest names a capture contract this version does not read")
    if run_id is not None and manifest.get("run_id") != run_id:
        raise RunError("the manifest is for another run")
    names = roster(manifest)
    rounds = declared_rounds(manifest)
    # Contract 3 has one query per name per round and no per-interface
    # capture mode. A second interface label cannot create an extra slot.
    if contract == 3 and any(s.iface for s in samples):
        raise RunError("an interface label contradicts the single-interface capture contract")
    for s in samples:
        if names is not None:
            if s.server not in names:
                raise RunError("the run holds a server that is not in its manifest's roster")
            if endpoint(s.ip) != names[s.server]:
                raise RunError("a row's address is not the one its manifest pinned")
        if rounds is not None and s.round >= rounds:
            raise RunError("the run holds a round beyond the rounds its manifest declares")
    kissed = _kissed(samples)
    if any(s.round > kissed.get(endpoint(s.ip) or s.ip, s.round) for s in samples):
        raise RunError("rows follow a kiss-o'-death from the same address")


def campaign_reasons(manifest: dict | None, record: dict | None,
                     declared: dict[str, str] | None, minimum: int | None) -> list[str]:
    """Extra requirements for a declared experiment. Ordinary replay stays available."""
    reasons = []
    if minimum is None or minimum < 3:
        reasons.append(P + "a campaign requires at least three agreeing operators")
    if declared is None:
        reasons.append(P + "the capture named no acceptance profile")
    if record is not None and "manifest_sha256" not in record:
        reasons.append(P + "the completion record lacks the manifest digest")
    if not manifest or manifest.get("capture_contract") != 3:
        return reasons   # completion already reports any missing or older contract
    args = manifest.get("args", {})
    if not isinstance(args, dict):
        raise RunError("the capture arguments cannot be read")
    if "profile" in args and args["profile"] != (declared["id"] if declared else None):
        raise RunError("the profile declaration contradicts the capture arguments")
    requested = args.get("servers")
    if requested is not None:
        if not isinstance(requested, list) or not all(isinstance(n, str) for n in requested):
            raise RunError("the requested roster cannot be read")
        if sorted(requested) != sorted(roster(manifest) or {}):
            reasons.append(P + "the pinned roster differs from the requested roster")
    return reasons


def _check_record(samples: list[Sample], manifest: dict | None, record: dict, *, run_sha256: str,
                  bound: dict[str, str | None] | None) -> list[str]:
    """RunError when a completion record disagrees with what it is a record of; the reasons
    (each stops the result qualifying) for what is merely absent.

    Compared exactly: the run file's bytes, the run id (against the manifest's, and against
    `bound["run_id"]`), the row count (every row capture writes loads as one sample), the
    conditions file's bytes and, when the record names them, the manifest's. The round count may
    not exceed the manifest's, and no row may sit in a round the record does not count. A count
    below the manifest's is a capture that closed early: `completion` reports it as a reason.
    """
    if record.get("schema") != COMPLETE_SCHEMA or any(k not in record for k in RECORD_FIELDS):
        raise RunError("the completion record is not a completion record this version reads")
    if record["run_sha256"] != run_sha256:
        raise RunError("the completion record does not match the run file")
    ids = [manifest.get("run_id")] if manifest is not None else []
    ids += [bound["run_id"]] if bound is not None and "run_id" in bound else []
    if not isinstance(record["run_id"], str) or any(record["run_id"] != other for other in ids):
        raise RunError("the completion record is for another run")
    reasons = []
    if bound is not None:      # what the caller found; a key it does not hold is a file it did not find
        if "manifest_sha256" in record and record["manifest_sha256"] != bound.get("manifest_sha256"):
            raise RunError("the completion record does not match the manifest")
        named, found = record["conditions_sha256"], bound.get("conditions_sha256")
        if named is None and found is not None:
            raise RunError("the completion record says no conditions file was written, and one is present")
        if named is not None and found is None:
            reasons.append(P + "the conditions file the completion record names is not present")
        elif named != found:
            raise RunError("the completion record does not match the conditions file")
    if type(record["rows"]) is not int or record["rows"] != len(samples):
        raise RunError("the completion record's row count is not the run file's")
    done = record["rounds_completed"]
    if type(done) is not int or done < 0:
        raise RunError("the completion record's round count is not a count")
    rounds = declared_rounds(manifest)
    if rounds is not None and done > rounds:
        raise RunError("the completion record counts more rounds than the manifest declares")
    if any(s.round >= done for s in samples):
        raise RunError("the run holds rounds its completion record does not count")
    return reasons


def completion(samples: list[Sample], manifest: dict | None, record: dict | None, *, run_sha256: str,
               truncated: bool = False, bound: dict[str, str | None] | None = None) -> tuple[str, list[str]]:
    """(status, reasons). Status is `complete`, `incomplete` or `not recorded`; every reason
    starts `insufficient evidence: ` and stops the result qualifying.

    With a manifest, every roster server owes one row per declared round, except the rounds
    after its address sent a kiss-o'-death (and, in that round, the other names at that
    address). The owed rows are counted, never listed: the manifest's round count is a number
    read from a file, and no loop runs over it. A schema v2 run must also have a manifest with a
    roster and a supported counter frequency, and a completion record that agrees with the run
    in every field (`_check_record`) and counts as many rounds as declared. `bound` holds what
    the caller found beside the run: `run_id` (the run file's name), `conditions_sha256` and
    `manifest_sha256` (None for a file that is not there); without it only the record's own
    fields, the run bytes and the manifest's run id are compared. A schema v1 run without a
    manifest is `not recorded` with no reason: nothing was ever written for it to be checked
    against. RunError when a completion record is not one, or disagrees with what it records.
    """
    v2 = any(s.schema == SCHEMA for s in samples)
    reasons: list[str] = []
    if truncated:
        reasons.append(P + "the run file ends in an incomplete line")
    if record is not None:
        reasons += _check_record(samples, manifest, record, run_sha256=run_sha256, bound=bound)
    if manifest is None:
        if v2:
            reasons.append(P + "no capture manifest")
        return ("incomplete" if truncated else "not recorded"), reasons

    names = roster(manifest)
    rounds = declared_rounds(manifest)
    if v2:
        contract = manifest.get("capture_contract")
        if type(contract) is not int or contract < LINK_IDENTITY_CONTRACT:
            named = contract if type(contract) is int else "not recorded"
            reasons.append(P + f"capture contract {named} does not establish the access point's identity")
        elif any(s.wq1_ns < 0 or (s.ok and s.wq4_ns < 0) for s in samples):
            reasons.append(P + "missing counter brackets for a contract 3 clock read")
        hz = manifest.get("qpc_hz")
        if type(hz) is not int or hz < MIN_QPC_HZ:
            reasons.append(P + "the manifest's counter frequency is missing or below the supported minimum")
        if names is None:
            reasons.append(P + "the manifest holds no roster")
    if rounds is None:
        reasons.append(P + "the manifest declares no round count")
    else:
        if names is None:     # a legacy manifest without a roster: the servers the run itself holds
            names = {s.server: endpoint(s.ip) or s.ip for s in samples}
        kissed = _kissed(samples)
        present = {(s.server, s.round) for s in samples}
        # A name owes rounds 0 up to (not including) the round its address was told to stop, or
        # every declared round; in the kiss round itself, only a row that is there is expected.
        stop = {name: min(kissed.get(address, rounds), rounds) for name, address in names.items()}
        held = {name: 0 for name in names}       # rows present in the rounds the name owes
        extra = 0                                # rows present in a kiss round: expected because they exist
        for name, r in present:
            if name in stop and 0 <= r < stop[name]:
                held[name] += 1
            elif name in stop and r == stop[name] < rounds:
                extra += 1
        owed = sum(stop.values()) + extra
        missing = sum(stop[name] - held[name] for name in names)
        if missing:
            seen = len({r for _, r in present})
            short = f" ({seen} of {rounds} declared rounds present)" if seen < rounds else ""
            reasons.append(P + f"run incomplete: {missing} of {owed} expected exchanges are missing{short}")
    if v2:
        if record is None:
            reasons.append(P + "no completion record")
        elif rounds is not None and record["rounds_completed"] < rounds:
            reasons.append(P + f"the capture closed after {record['rounds_completed']} of {rounds} rounds")
    return ("incomplete" if reasons else "complete"), reasons
