"""B14.19B file-only audit. Nothing starts a peer, client or socket."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from clock_observer.capture import encode, sha
from verification import option19 as o, option_evidence19 as v


def row(rows: list[dict], op: str, i: int = 1) -> dict:
    return next(r for r in rows if r["op"] == op and r.get("id") == i)


def artificial(mode: str) -> dict:
    """Exercise replay parsing in memory. The trusted digest remains external."""
    client, peer, hashes = v.generated(mode)
    client[0]["injected"] = peer[0]["injected"] = False
    for i, old in enumerate(hashes):
        hashes[i] = sha(bytes([i + 1]))
        for r in client + peer:
            if r.get("sha256") == old:
                r["sha256"] = hashes[i]
    return dict(
        schema="wht/option19-original-v1",
        mode=mode,
        sources=o.sources(),
        build=o.expected(mode),
        client_bytes=b"".join(encode(r) for r in client).hex(),
        peer=peer,
        hashes=hashes,
        exit=3,
        peer_exit=0,
        stderr_size=0,
        complete=True,
        peer_stopped=True,
    )


class OptionTests(TestCase):
    def test_modes_and_absence(self) -> None:
        for mode in o.IMAGES:
            client, peer, hashes = v.generated(mode)
            info = v.audit(mode, client, peer, hashes, True)
            self.assertFalse(info["qualified"] or info["independent_reference"])
            self.assertIsNone(info["source"])
            self.assertEqual(info["rx_changes"], {"0": 2, "4": 1, "8": 4})
            self.assertEqual(info["rx"], {"raw": 6, "zero": 1, "absent": 1})
            self.assertEqual(info["control_bytes"], {"0": 1, "24": 7})
            self.assertEqual(info["tx_lookups"], 8 if mode in ("tx", "both") else 0)
            self.assertEqual(
                info["unsent_error"], 10035 if mode in ("tx", "both") else None
            )
            # Unused control storage may even contain a complete stale timestamp.
            storage = row(client, "storage", 5)
            for after in ("00" * 96, storage["before"], storage["after"]):
                storage["after"] = after
                self.assertEqual(v.audit(mode, client, peer, hashes, True), info)
            for other in o.IMAGES.keys() - {mode}:
                with (
                    self.subTest(mode=mode, other=other),
                    self.assertRaises((ValueError, KeyError)),
                ):
                    v.audit(other, client, peer, hashes, True)

    def test_payload_and_call_rejections(self) -> None:
        for op, i, field, value in (
            ("send", 1, "control", 0),
            ("send", 1, "sha256", "b" * 64),
            ("send", 1, "id", True),
            ("send", 1, "after", v.SLOT + 1_500_000),
            ("send", 1, "deadline", 0),
            ("configure", 0, "initial_bytes", 0),
            ("configure", 0, "flags", 1),
            ("wait", 1, "flags", 0),
            ("wait", 1, "error", 10035),
            ("wait", 1, "tries", 2),
            ("rx", 1, "bytes", 31),
            ("rx", 1, "flags", 512),
            ("rx", 1, "sha256", "b" * 64),
            ("rx", 1, "status", "zero"),
            ("rx", 5, "raw", 12),
            ("tx", 1, "bytes", 4),
            ("tx", 1, "initial", 0),
            ("tx", 1, "initial_bytes", 0),
            ("tx", 1, "tries", 2),
            ("tx", 1, "error", 10035),
            ("tx", 1, "id", 2),
            ("storage", 1, "control", 0),
            ("storage", 1, "flags", 512),
            ("storage", 1, "before", "00" * 96),
            ("storage", 1, "after", "00" * 95),
            ("storage", 1, "id", True),
            ("storage", 1, "tries", 1.0),
            ("storage", 1, "junk", None),
            ("verify", 0, "status", "error"),
            ("cleanup", 0, "error", 1),
        ):
            client, peer, hashes = v.generated("both")
            row(client, op, i)[field] = value
            with self.subTest(op=op, field=field), self.assertRaises(ValueError):
                v.audit("both", client, peer, hashes, True)

    def test_ancillary(self) -> None:
        for offset in range(24):
            client, peer, hashes = v.generated("both")
            r = row(client, "storage")
            original = bytearray.fromhex(r["after"])
            original[offset] ^= 1
            r["after"] = original.hex()
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                v.audit("both", client, peer, hashes, True)
        for length in (1, 15, 16, 20, 23, 25, 48, 96, 97, 2**32):
            client, peer, hashes = v.generated("rx")
            row(client, "storage")["control"] = row(client, "rx")["control"] = length
            with self.subTest(length=length), self.assertRaises(ValueError):
                v.audit("rx", client, peer, hashes, True)

    def test_peer_and_roster(self) -> None:
        for key, value in (
            ("after", 1),
            ("id", 2),
            ("sha256", "a" * 64),
            ("bytes", 32.0),
            ("op", "echoed"),
        ):
            client, peer, hashes = v.generated("both")
            peer[1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                v.audit("both", client, peer, hashes, True)
        client, peer, hashes = v.generated("off")
        for pair in (
            (client, peer[:-1]),
            (client[:-1], peer),
            (client, peer[::-1]),
            (client + client[-1:], peer),
        ):
            with self.assertRaises(ValueError):
                v.audit("off", *pair, hashes, True)
        client[0]["injected"] = peer[0]["injected"] = False
        with self.assertRaises(ValueError):
            v.audit("off", client, peer, hashes, False)

    def test_expiry_and_pace(self) -> None:
        client, peer, hashes = v.generated("tx")
        send = row(client, "send", 2)
        send["before"] = row(client, "send")["after"] + v.HZ // 5 - 1
        send["deadline"] = send["before"] + v.SLOT
        with self.assertRaisesRegex(ValueError, "pacing"):
            v.audit("tx", client, peer, hashes, True)
        client, peer, hashes = v.generated("both")
        tx = row(client, "tx")
        tx["after"] = tx["deadline"]
        with self.assertRaisesRegex(ValueError, "deadline"):
            v.audit("both", client, peer, hashes, True)

    def test_never_issued_and_pending(self) -> None:
        client, peer, hashes = v.generated("tx")
        unsent = row(client, "unsent", v.e.UNSENT)
        saved = deepcopy(unsent)
        unsent.update(status="zero", bytes=8, error=0, raw=0)
        with self.assertRaisesRegex(ValueError, "unissued"):
            v.audit("tx", client, peer, hashes, True)
        unsent.update(saved)
        tx = row(client, "tx")
        tx.update(status="pending", error=10035, raw=77)
        for k in (2, 3):
            when = tx["after"]
            client.insert(
                client.index(tx) + k - 1,
                dict(
                    tx,
                    before=when,
                    after=when,
                    tries=k,
                    initial=v.e.fill(1, k),
                    status="missing" if k == 3 else "pending",
                ),
            )
        client[-1]["poll_calls"] += 2
        summary = v.audit("tx", client, peer, hashes, True)
        self.assertEqual(summary["tx"], {"missing": 1, "opaque": 7})
        self.assertEqual(summary["tx_changes"], {"8": 7})
        self.assertEqual(summary["tx_lookups"], 10)

    def test_empty_then_success(self) -> None:
        client, peer, hashes = v.generated("rx")
        wait = row(client, "wait")
        rx = row(client, "rx")
        before = wait["before"]
        storage = row(client, "storage")
        pos = client.index(wait)
        client[pos:pos] = [
            dict(wait, after=before),
            v.record(
                "rx",
                before,
                before,
                id=1,
                tries=1,
                deadline=rx["deadline"],
                error=10035,
                status="empty",
            ),
            dict(storage, control=96, flags=8),
        ]
        wait["tries"] = rx["tries"] = storage["tries"] = 2
        client[-1]["receive_calls"] += 1
        self.assertEqual(
            v.audit("rx", client, peer, hashes, True), o.simulate()["modes"]["rx"]
        )

    def test_saved_audit_and_privacy(self) -> None:
        with (
            patch.object(o, "acquire", side_effect=AssertionError),
            patch.object(o.native, "build", side_effect=AssertionError),
        ):
            for mode in o.IMAGES:
                info = artificial(mode)
                raw = encode(info)
                audited = o.replay(raw, sha(raw))
                self.assertFalse(
                    audited["origin_authenticated"] or audited["qualified"]
                )
                self.assertEqual(audited["original_sha256"], sha(raw))
                for private in (
                    "client_port",
                    "peer_port",
                    "client_bytes",
                    *info["hashes"],
                ):
                    self.assertNotIn(private.encode(), encode(audited))
                with self.assertRaises(ValueError):
                    o.replay(raw, "0" * 64)
                for k, val in (
                    ("complete", 1),
                    ("peer_stopped", False),
                    ("build", o.expected("tx" if mode == "off" else "off")),
                    ("sources", {}),
                    ("exit", 3.0),
                    ("stderr_size", False),
                    ("peer_exit", 1),
                    ("peer", info["peer"][:-1]),
                    ("unknown", True),
                ):
                    damaged = encode({**info, k: val})
                    with self.subTest(field=k), self.assertRaises(ValueError):
                        o.replay(damaged, sha(damaged))
                for bad in (raw + b" ", b'{"exit":3,' + raw[1:]):
                    with self.assertRaises(ValueError):
                        o.replay(bad, sha(bad))

    def test_cli_offline(self) -> None:
        with (
            TemporaryDirectory() as folder,
            patch.object(o, "acquire", side_effect=AssertionError),
            patch.object(o.native, "build", side_effect=AssertionError),
        ):
            output = Path(folder) / "report.json"
            with patch.object(
                sys, "argv", ["option19", "--simulate", "--output", str(output)]
            ):
                self.assertEqual(o.main(), 0)
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(o.main(), 2)
            self.assertEqual(output.read_bytes(), encode(o.simulate()))
            with (
                patch.object(
                    sys,
                    "argv",
                    [
                        "option19",
                        "--simulate",
                        "--mode",
                        "tx",
                        "--output",
                        str(output.parent / "new.json"),
                    ],
                ),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(o.main(), 2)
