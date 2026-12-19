"""Validate two loopback ledgers. Association is distinct from timing evidence."""

from __future__ import annotations

from dataclasses import dataclass
import re
import struct

from .capture import sha
from .clock_closure import number
from .station_handoff import require

UNSENT = 2**32 - 1
POISON = 0xCCCCCCCC
PREFIX = b"B1417B01"
TEST_NONCE = bytes(range(16))
FIELDS = (
    "op id before after deadline tries status error bytes control flags initial_bytes initial raw sha256"
).split()


def payload(nonce: bytes, i: int) -> bytes:
    require(
        type(nonce) is bytes
        and len(nonce) == 16
        and any(nonce)
        and number(i)
        and 1 <= i <= 8,
        "payload",
    )
    return PREFIX + nonce + struct.pack("<II", i, i ^ UNSENT)


def fill(i: int, k: int) -> int:
    require(
        number(i)
        and number(k)
        and (i == UNSENT and k == 1 or 1 <= i <= 8 and 1 <= k <= 3),
        "lookup roster",
    )
    return (0xA5 if i == UNSENT else 0x40 + 3 * (i - 1) + k) * 0x0101010101010101


SENTINELS = frozenset(
    [fill(UNSENT, 1)] + [fill(i, k) for i in range(1, 9) for k in range(1, 4)]
)


def changed(a: int, b: int) -> int:
    require(number(a) and number(b), "word")
    return sum(
        x != y
        for x, y in zip(a.to_bytes(8, "little"), b.to_bytes(8, "little"), strict=True)
    )


def classify(i: int, k: int, error: int, n: int, raw: int) -> str:
    fill(i, k)
    require(number(error) and number(n) and n <= UNSENT and number(raw), "result")
    if error == 10035:
        return "unavailable" if i == UNSENT else "missing" if k == 3 else "pending"
    if i == UNSENT and error in (10022, 11004):
        return "rejected"
    require(error == 0 and n == 8, "unusable lookup")
    return "zero" if not raw else "sentinel" if raw in SENTINELS else "opaque"


def chronology(send: int, peer: int, lookup: int, stamp: int, error: int) -> str:
    """Synthetic known-QPC comparison. Never infer a source from a plausible order."""
    require(
        all(number(x) for x in (send, peer, lookup, stamp, error))
        and send <= min(peer, lookup),
        "order",
    )
    if stamp + error < send:
        return "outside"
    if stamp - error > peer:
        return "late_for_peer"
    if stamp - error >= send and stamp + error < min(lookup, peer):
        return "earlier_than_lookup"
    return "overlap"


@dataclass(frozen=True)
class Proof:
    known_nic: bool
    same_path: bool
    mapped: bool
    source: str
    epoch: int
    same_frame: bool
    expires: int
    use: int
    active: bool
    general_udp: bool
    reference_plane: bool
    independent: bool
    retry_bound: bool


def comparison() -> Proof:
    return Proof(
        True, True, True, "hardware", 1, True, 500, 450, True, True, True, True, True
    )


def eligible(p: Proof) -> bool:
    """Generated requirements checklist, no runtime authority."""
    return (
        p.source == "hardware"
        and number(p.epoch)
        and p.epoch == 1
        and number(p.use)
        and number(p.expires)
        and p.use < p.expires
        and all(
            v is True
            for v in (
                p.known_nic,
                p.same_path,
                p.mapped,
                p.same_frame,
                p.active,
                p.general_udp,
                p.reference_plane,
                p.independent,
                p.retry_bound,
            )
        )
    )


def begin(client: int, peer: int, count: int, freq: int, injected: bool) -> dict:
    require(
        all(number(x) and 49152 <= x <= 65535 for x in (client, peer))
        and client != peer
        and number(count)
        and 1 <= count <= 8
        and number(freq)
        and 1000 <= freq <= 10**10
        and type(injected) is bool,
        "session",
    )
    return dict(
        op="begin",
        frequency=freq,
        count=count,
        client_port=client,
        peer_port=peer,
        injected=injected,
    )


def peer_record(op: str, i: int, start: int, finish: int, digest: str) -> dict:
    return dict(op=op, id=i, before=start, after=finish, sha256=digest, bytes=32)


def audit(
    client: list[dict], peer: list[dict], hashes: list[str], injected: bool
) -> dict:
    """Fail closed on a partial run. Never count an error word as a timestamp."""
    require(2 < len(client) <= 100 and 2 < len(peer) <= 18, "incomplete")
    require(all(type(x) is dict for x in client + peer), "row type")
    cfg = client[0]
    require(
        set(cfg) == {"op", "frequency", "client_port", "peer_port", "injected", "count"}
        and cfg["op"] == "begin",
        "header",
    )
    hz = cfg["frequency"]
    n = len(hashes)
    require(
        all(type(h) is str and re.fullmatch("[0-9a-f]{64}", h) for h in hashes)
        and len(set(hashes)) == n,
        "duplicate or invalid roster",
    )
    expected = begin(cfg["client_port"], cfg["peer_port"], n, hz, injected)
    require(cfg == expected == peer[0] and len(peer) == 2 * n + 2, "endpoint or origin")
    for header in (cfg, peer[0]):
        require(
            header["injected"] is injected
            and number(header["client_port"])
            and number(header["peer_port"])
            and number(header["count"])
            and number(header["frequency"]),
            "provenance",
        )
    fixture = [sha(payload(TEST_NONCE, i + 1)) for i in range(8)]
    require(
        (hashes == fixture[:n]) if injected else set(fixture).isdisjoint(hashes),
        "fixture evidence mixed",
    )
    seq = iter(client[1:-1])
    prev = 0

    def step(op: str, i: int = 0, k: int = 0) -> dict:
        nonlocal prev
        v = next(seq, None)
        require(v is not None, "missing operation")
        if v is None:
            raise ValueError("short")
        require(
            sorted(v) == sorted(FIELDS)
            and all(
                number(val)
                for key, val in v.items()
                if key not in ("op", "status", "sha256")
            )
            and v["op"] == op
            and type(v["sha256"]) is str
            and v["id"] == i
            and v["tries"] == k
            and prev <= v["before"] <= v["after"] < 2**63,
            "operation order or shape",
        )
        prev = v["after"]
        if not i:
            require(
                v["status"] == "ok"
                and not any(
                    v[f] for f in FIELDS if f not in ("op", "before", "after", "status")
                ),
                "setup or cleanup",
            )
        else:
            require(v["after"] < v["deadline"], "expired operation")
        if op not in ("tx", "unsent"):
            require(
                not v["initial"]
                and not v["initial_bytes"]
                and (op == "rx" or not v["raw"]),
                "unexpected outputs",
            )
        return v

    for op in ("startup", "socket", "bind", "prepare", "configure"):
        step(op)
    polls = reads = 0

    def lookup(i: int, due: int = 0) -> tuple[dict, list[str]]:
        nonlocal polls
        statuses = []
        for k in range(1, 4):
            v = step("unsent" if i == UNSENT else "tx", i, k)
            polls += 1
            if i == UNSENT:
                due = v["before"] + 750 * hz // 1000
            status = classify(i, k, v["error"], v["bytes"], v["raw"])
            require(
                v["deadline"] == due
                and v["status"] == status
                and v["initial"] == fill(i, k)
                and v["initial_bytes"] == POISON
                and not (v["control"] or v["flags"] or v["sha256"]),
                "lookup mismatch",
            )
            statuses.append(status)
            if status != "pending":
                return v, statuses
        raise ValueError("unfinished lookup")

    control, _ = lookup(UNSENT)
    rows = []
    peer_end = last = 0
    for i, digest in enumerate(hashes, 1):
        sent = step("send", i)
        due = sent["before"] + 750 * hz // 1000
        require(
            sent["deadline"] == due
            and sent["sha256"] == digest
            and sent["status"] == "sent"
            and sent["bytes"] == 32
            and sent["control"] == 24
            and not sent["flags"]
            and not sent["error"]
            and (i == 1 or (sent["before"] - last) * 5 >= hz),
            "send contract",
        )
        last = sent["after"]
        tx, statuses = lookup(i, due)
        for k in range(1, 4):
            wait = step("wait", i, k)
            require(
                wait["status"] == "ready"
                and wait["deadline"] == due
                and wait["flags"] == 256
                and not (
                    wait["error"] or wait["bytes"] or wait["control"] or wait["sha256"]
                ),
                "readiness",
            )
            rx = step("rx", i, k)
            reads += 1
            require(
                rx["deadline"] == due and not rx["flags"], "receive flags or expiry"
            )
            if rx["status"] != "empty":
                break
            require(
                rx["error"] == 10035
                and not (rx["sha256"] or rx["control"] or rx["raw"]),
                "empty result",
            )
        require(
            rx["bytes"] == 32
            and not rx["error"]
            and rx["sha256"] == digest
            and rx["control"] <= 96
            and (
                rx["status"] == "absent"
                and (rx["control"] == 0 or rx["control"] >= 16)
                and not rx["raw"]
                or (rx["control"] == 24 or rx["control"] >= 40)
                and rx["status"] == ("raw" if rx["raw"] else "zero")
            ),
            "echo metadata",
        )
        received, echoed = peer[2 * i - 1 : 2 * i + 1]
        for mark, label in ((received, "received"), (echoed, "echoed")):
            require(
                set(mark) == {"op", "id", "before", "after", "sha256", "bytes"},
                "peer schema",
            )
            require(
                all(number(mark[x]) for x in ("id", "bytes", "before", "after"))
                and mark == peer_record(label, i, mark["before"], mark["after"], digest)
                and peer_end <= mark["before"] <= mark["after"] < 2**63,
                "peer evidence",
            )
            peer_end = mark["after"]
        # Queueing and scheduling can overlap the two application calls.
        require(
            received["after"] >= sent["before"] and echoed["before"] <= rx["after"],
            "causal mismatch",
        )
        rows.append(
            dict(
                id=i,
                tx_status=tx["status"],
                attempts=statuses,
                changed_bytes=changed(tx["initial"], tx["raw"])
                if not tx["error"]
                else None,
                rx_status=rx["status"],
                control_bytes=rx["control"],
                round_trip_ticks=rx["after"] - sent["before"],
                peer_handling_ticks=echoed["before"] - received["after"],
                send_to_peer_ticks=received["after"] - sent["before"],
                lookup_minus_peer_ticks=tx["before"] - received["after"],
            )
        )
    for op in ("verify", "close", "cleanup"):
        step(op)
    require(
        next(seq, None) is None
        and client[-1]
        == dict(op="end", send_calls=n, poll_calls=polls, receive_calls=reads, exit=3)
        and peer[-1] == dict(op="end", received=n, echoed=n, closed=True)
        and peer[-1]["closed"] is True,
        "finalization",
    )
    for terminal in (client[-1], peer[-1]):
        require(
            all(number(v) for k, v in terminal.items() if k not in ("op", "closed")),
            "counts",
        )
    return dict(
        injected=injected,
        qpc_hz=hz,
        echoes=n,
        unsent=control["status"],
        unsent_error=control["error"],
        unsent_changed_bytes=changed(control["initial"], control["raw"]),
        rows=rows,
        source=None,
        qualified=False,
        associated_clock=False,
        independent_reference=False,
        utc_error_ns=None,
    )


def generated() -> tuple[list[dict], list[dict], list[str]]:
    """Independent Python twin of the two-packet injected transcript."""
    hashes = [sha(payload(TEST_NONCE, i)) for i in (1, 2)]
    c = [begin(55117, 55118, 2, 10_000_000, True)]
    p = [dict(c[0])]

    def add(op: str, t: int, **kw: object) -> None:
        row = dict.fromkeys(FIELDS, 0)
        c.append(
            {
                **row,
                "op": op,
                "before": t,
                "after": t + 100,
                "status": "ok",
                "sha256": "",
                **kw,
            }
        )

    for i, k in enumerate(("startup", "socket", "bind", "prepare", "configure")):
        add(k, 1000000 + 200 * i)
    add(
        "unsent",
        1001000,
        id=UNSENT,
        deadline=8501000,
        tries=1,
        error=10035,
        status="unavailable",
        initial=fill(UNSENT, 1),
        raw=fill(UNSENT, 1),
        initial_bytes=POISON,
        bytes=POISON,
    )
    for i, t in enumerate((1001200, 3012000), 1):
        digest = hashes[i - 1]
        due = t + 7500000
        add(
            "send",
            t,
            id=i,
            deadline=due,
            sha256=digest,
            status="sent",
            bytes=32,
            control=24,
        )
        add(
            "tx",
            t + 200,
            id=i,
            deadline=due,
            tries=1,
            initial_bytes=POISON,
            initial=fill(i, 1),
            status="zero" if i == 1 else "opaque",
            raw=0 if i == 1 else t + 250,
            bytes=8,
        )
        add("wait", t + 400, id=i, deadline=due, tries=1, status="ready", flags=256)
        add(
            "rx",
            t + 600,
            id=i,
            deadline=due,
            tries=1,
            status="raw",
            bytes=32,
            control=24,
            raw=9123456,
            sha256=digest,
        )
        p.extend(
            (
                peer_record("received", i, t + 20, t + 140, digest),
                peer_record("echoed", i, t + 250, t + 365, digest),
            )
        )
    for i, k in enumerate(("verify", "close", "cleanup")):
        add(k, 3012800 + 200 * i)
    c.append(dict(op="end", send_calls=2, poll_calls=3, receive_calls=2, exit=3))
    p.append(dict(op="end", received=2, echoed=2, closed=True))
    return c, p, hashes
