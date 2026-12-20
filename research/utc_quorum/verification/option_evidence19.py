"""B14.19B. Verify both ledgers. Interpret only bytes covered by valid calls."""

from __future__ import annotations
from collections import Counter
import re
import struct

from clock_observer import echo_evidence as e
from clock_observer.capture import encode, sha
from clock_observer.clock_closure import number
from clock_observer.station_handoff import require

HZ = 10_000_000
COUNT = 8
SLOT = 7_500_000
FLAGS = {"off": 0, "rx": 1, "tx": 2, "both": 3}
HEADER = struct.pack("<Qii", 24, 65535, 12298)
FIXTURE = tuple(sha(e.payload(e.TEST_NONCE, i)) for i in range(1, 9))


def record(op: str, before: int, after: int, **kw: object) -> dict:
    return {
        **dict.fromkeys(e.FIELDS, 0),
        "op": op,
        "before": before,
        "after": after,
        "status": "ok",
        "sha256": "",
        **kw,
    }


def _storage(row: dict, i: int, k: int, empty: bool) -> tuple[str, int, int | None]:
    """The 96 bytes exist on the stack even if no control was returned."""
    before = bytes([0x80 + i]) * 96
    after = bytes.fromhex(row["after"])
    n = row["control"]
    require(
        len(after) == 96
        and number(n)
        and n < 2**32
        and number(row["flags"])
        and row["flags"] < 2**32
        and encode(row)
        == encode(
            dict(
                op="storage",
                id=i,
                tries=k,
                control=n,
                flags=row["flags"],
                before=before.hex(),
                after=after.hex(),
            )
        ),
        "storage mismatch",
    )
    if empty:
        return "empty", 0, None
    require(row["flags"] == 0, "truncated or flagged receive")
    if n == 0:
        return "absent", 0, None
    require(n == 24 and after[:16] == HEADER, "expected sole SO_TIMESTAMP")
    word = int.from_bytes(after[16:24], "little")
    return (
        "raw" if word else "zero",
        word,
        e.changed(int.from_bytes(before[16:24], "little"), word),
    )


def audit(
    mode: str, client: list[dict], peer: list[dict], hashes: list[str], injected: bool
) -> dict:
    flags = FLAGS[mode]
    tx = bool(flags & 2)
    require(
        type(client) is list
        and type(peer) is list
        and type(hashes) is list
        and 2 < len(client) <= 115
        and len(peer) == 18
        and all(type(r) is dict for r in client + peer),
        "record count",
    )
    require(
        len(hashes) == COUNT
        and all(type(h) is str and re.fullmatch("[0-9a-f]{64}", h) for h in hashes)
        and len(set(hashes)) == COUNT
        and (tuple(hashes) == FIXTURE if injected else set(hashes).isdisjoint(FIXTURE)),
        "payload roster",
    )
    header = e.begin(
        client[0]["client_port"], client[0]["peer_port"], COUNT, HZ, injected
    )
    require(
        encode(client[0]) == encode(peer[0]) == encode(header),
        "endpoint, clock or origin",
    )
    index = 1
    last = 0

    def step(op: str, **values: object) -> dict:
        nonlocal index, last
        row = client[index]
        index += 1
        b, a = row["before"], row["after"]
        due = row["deadline"]
        require(
            number(b)
            and number(a)
            and last <= b <= a < 2**63
            and number(due)
            and (not due or a < due < 2**63)
            and encode(row) == encode(record(op, b, a, **values)),
            "invalid call or deadline",
        )
        last = a
        return row

    def lookup(i: int, due: int) -> dict:
        for k in range(1, 4):
            row = client[index]
            err, n, raw = row["error"], row["bytes"], row["raw"]
            status = e.classify(i, k, err, n, raw)
            step(
                "unsent" if i == e.UNSENT else "tx",
                id=i,
                tries=k,
                status=status,
                deadline=due,
                error=err,
                bytes=n,
                initial_bytes=e.POISON,
                initial=e.fill(i, k),
                raw=raw,
            )
            if status != "pending":
                return row
        raise ValueError("unfinished lookup")

    for name in ("startup", "socket", "bind", "prepare"):
        step(name)
    if flags:
        step("configure", flags=flags, initial_bytes=COUNT if tx else 0)
    unsent = None
    if tx:
        unsent = lookup(e.UNSENT, client[index]["before"] + SLOT)
        require(
            unsent["status"] in ("unavailable", "rejected"),
            "unexpected result on unissued ID",
        )
    sends_end = peer_end = reads = polls = 0
    tx_status: Counter[str] = Counter()
    rx_status: Counter[str] = Counter()
    tx_changes: Counter[str] = Counter()
    rx_changes: Counter[str] = Counter()
    lengths: Counter[str] = Counter()
    for i, h in enumerate(hashes, 1):
        due = client[index]["before"] + SLOT
        sent = step(
            "send",
            id=i,
            deadline=due,
            control=24 if tx else 0,
            status="sent",
            bytes=32,
            sha256=h,
        )
        require(i == 1 or sent["before"] - sends_end >= HZ // 5, "pacing")
        sends_end = sent["after"]
        if tx:
            result = lookup(i, due)
            polls += result["tries"]
            tx_status[result["status"]] += 1
            if not result["error"]:
                tx_changes[str(e.changed(result["initial"], result["raw"]))] += 1
        for k in range(1, 4):
            step("wait", id=i, tries=k, deadline=due, flags=256, status="ready")
            reads += 1
            row = client[index]
            raw = client[index + 1]
            empty = row["error"] == 10035
            status, word, changes = _storage(raw, i, k, empty)
            if empty:
                require(
                    number(row["bytes"]) and row["bytes"] < 2**32,
                    "failure output width",
                )
                step(
                    "rx",
                    id=i,
                    tries=k,
                    deadline=due,
                    status=status,
                    error=10035,
                    bytes=row["bytes"],
                )
                index += 1
                continue
            rx = step(
                "rx",
                id=i,
                tries=k,
                deadline=due,
                status=status,
                bytes=32,
                sha256=h,
                control=raw["control"],
                raw=word,
            )
            index += 1
            break
        else:
            raise ValueError("missing echo")
        received, echoed = peer[2 * i - 1 : 2 * i + 1]
        for mark, label in ((received, "received"), (echoed, "echoed")):
            b, a = mark["before"], mark["after"]
            require(
                number(b)
                and number(a)
                and peer_end <= b <= a < 2**63
                and encode(mark) == encode(e.peer_record(label, i, b, a, h)),
                "peer chronology or identity",
            )
            peer_end = a
        require(
            received["after"] >= sent["before"] and echoed["before"] <= rx["after"],
            "impossible exchange",
        )
        rx_status[status] += 1
        lengths[str(raw["control"])] += 1
        if changes is not None:
            rx_changes[str(changes)] += 1
    for name in ("verify", "close", "cleanup"):
        step(name)
    require(
        index == len(client) - 1
        and encode(client[-1])
        == encode(
            dict(
                op="end",
                send_calls=COUNT,
                poll_calls=polls + int(tx),
                receive_calls=reads,
                exit=3,
            )
        )
        and encode(peer[-1])
        == encode(dict(op="end", received=COUNT, echoed=COUNT, closed=True)),
        "finalization",
    )
    return dict(
        mode=mode,
        injected=injected,
        echoes=COUNT,
        qpc_hz=HZ,
        rx=dict(rx_status),
        rx_changes=dict(rx_changes),
        control_bytes=dict(lengths),
        tx=dict(tx_status),
        tx_changes=dict(tx_changes),
        tx_lookups=polls,
        unsent=unsent["status"] if unsent else None,
        unsent_error=unsent["error"] if unsent else None,
        unsent_changed=e.changed(unsent["initial"], unsent["raw"]) if unsent else None,
        qualified=False,
        source=None,
        independent_reference=False,
        origin_authenticated=False,
    )


def generated(mode: str) -> tuple[list[dict], list[dict], list[str]]:
    """Independent expected calls for the SDK-shape fixture, including unusual writes."""
    flags = FLAGS[mode]
    tx = mode in ("tx", "both")
    client = [e.begin(55117, 55118, COUNT, HZ, True)]
    peer = [dict(client[0])]
    now = 1_000_000

    def emit(op: str, **kw: object) -> None:
        nonlocal now
        client.append(record(op, now, now + 100, **kw))
        now += 200

    for name in ("startup", "socket", "bind", "prepare"):
        emit(name)
    if flags:
        emit("configure", flags=flags, initial_bytes=8 if tx else 0)
    if tx:
        unsent_word = e.fill(e.UNSENT, 1)
        emit(
            "unsent",
            id=e.UNSENT,
            deadline=now + SLOT,
            tries=1,
            status="unavailable",
            error=10035,
            bytes=e.POISON,
            initial_bytes=e.POISON,
            initial=unsent_word,
            raw=unsent_word,
        )
    for i, h in enumerate(FIXTURE, 1):
        if i > 1:
            now += 2_010_000
        due = now + SLOT
        peer.extend(
            (
                e.peer_record("received", i, now - 20, now + 10, h),
                e.peer_record("echoed", i, now + 20, now + 30, h),
            )
        )
        emit(
            "send",
            id=i,
            bytes=32,
            control=24 if tx else 0,
            status="sent",
            deadline=due,
            sha256=h,
        )
        if tx:
            emit(
                "tx",
                id=i,
                tries=1,
                bytes=8,
                initial_bytes=e.POISON,
                initial=e.fill(i, 1),
                raw=0 if i == 1 else now + 50,
                status="zero" if i == 1 else "opaque",
                deadline=due,
            )
        emit("wait", id=i, tries=1, flags=256, status="ready", deadline=due)
        initial = bytes([0x80 + i]) * 96
        data = initial[16:24]
        if i == 2:
            data = b"\x00" * 4 + data[4:]
        elif i == 3:
            data = b"\x00" * 8
        elif i > 4:
            data = struct.pack("<Q", 9123456)
        n = 0 if i == 5 else 24
        word = int.from_bytes(data, "little") if n else 0
        emit(
            "rx",
            id=i,
            tries=1,
            bytes=32,
            control=n,
            status="absent" if not n else "raw" if word else "zero",
            sha256=h,
            raw=word,
            deadline=due,
        )
        client.append(
            dict(
                op="storage",
                id=i,
                tries=1,
                control=n,
                flags=0,
                before=initial.hex(),
                after=(HEADER + data + initial[24:]).hex(),
            )
        )
    for name in ("verify", "close", "cleanup"):
        emit(name)
    client.append(
        dict(op="end", send_calls=8, poll_calls=9 if tx else 0, receive_calls=8, exit=3)
    )
    peer.append(dict(op="end", received=8, echoed=8, closed=True))
    return client, peer, list(FIXTURE)
