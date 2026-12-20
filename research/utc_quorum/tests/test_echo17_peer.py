"""All peer tests are injected. No network initialization."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
import json
import unittest

from clock_observer import echo_evidence as e
from verification import echo17_peer as p


class SimPeer:
    def __init__(self, packets):
        self.packets = iter(packets)
        self.sent = []

    def recv(self, n):
        return next(self.packets)[:n]

    def send(self, data):
        self.sent.append(data)
        return len(data)

    def getsockname(self):
        return ("127.0.0.1", 55118)

    def getpeername(self):
        return ("127.0.0.1", 55117)


class Tests(unittest.TestCase):
    def test_peer(self):
        data = [e.payload(e.TEST_NONCE, i) for i in (1, 2)]
        fake = SimPeer(data)
        log = []
        p.serve(
            fake, 55117, 55118, e.TEST_NONCE, 2, iter(range(100)).__next__, log.append
        )
        self.assertEqual(data, fake.sent)
        self.assertEqual([v["op"] for v in log], ["received", "echoed"] * 2)
        self.assertEqual(log[0]["sha256"], e.sha(data[0]))
        self.assertEqual(log[2]["sha256"], e.sha(data[1]))

    def test_complete_generated_exchange(self):
        c, expected, h = e.generated()
        generated = SimPeer([e.payload(e.TEST_NONCE, i) for i in (1, 2)])
        stamps = iter(v[k] for v in expected[1:-1] for k in ("before", "after"))
        log = [expected[0]]
        p.serve(generated, 55117, 55118, e.TEST_NONCE, 2, stamps.__next__, log.append)
        log.append(expected[-1])
        ledger = b"".join(
            json.dumps(v, separators=(",", ":")).encode() + b"\r\n" for v in c
        )
        self.assertEqual(log, expected)
        self.assertEqual(h, [p.sha(w) for w in generated.sent])
        self.assertEqual(
            e.audit(p.native.ledger(ledger), log, h, True), p.demo()["association"]
        )

    def test_peer_rejects(self):
        first = e.payload(e.TEST_NONCE, 1)
        for wrong in (
            b"",
            first[:-1],
            first + b"0",
            e.payload(bytes(range(1, 17)), 1),
            e.payload(e.TEST_NONCE, 2),
        ):
            fake = SimPeer([wrong])
            with self.assertRaises(ValueError):
                p.serve(fake, 55117, 55118, e.TEST_NONCE, 1, lambda: 40, lambda x: None)
            self.assertFalse(fake.sent)
        fake = SimPeer([first, first])
        with self.assertRaises(ValueError):
            p.serve(fake, 55117, 55118, e.TEST_NONCE, 2, lambda: 40, lambda x: None)
        self.assertEqual(fake.sent, [first])
        with self.assertRaises(ValueError):
            p.serve(fake, 55117, 55119, e.TEST_NONCE, 2, lambda: 40, lambda x: None)

    def test_peer_late_or_reversed(self):
        for clock in ([50, 20, 20, 20], [10, 20, 30, 90], [10, 20, 20, 80]):
            fake = SimPeer([e.payload(e.TEST_NONCE, 1)])
            with self.assertRaises(ValueError):
                p.serve(
                    fake,
                    55117,
                    55118,
                    e.TEST_NONCE,
                    1,
                    iter(clock).__next__,
                    lambda x: None,
                    80,
                )

    def test_strict_ledger(self):
        self.assertEqual(p.ledger(b'{"x":1}\n'), [{"x": 1}])
        for invalid in [
            b"",
            b"[]\n",
            b'{"x":0,"x":1}\n',
            b'{"a":NaN}\n',
            b"{}",
            b"{}\n" * 101,
        ]:
            with self.assertRaises(ValueError):
                p.ledger(invalid)

    def test_simulation(self):
        with patch.object(p, "launch", side_effect=AssertionError("network disabled")):
            result = p.demo()
            self.assertFalse(result["live"])
            self.assertEqual(result["association"]["echoes"], 2)
            self.assertEqual(result["partial_write_bytes"], 1)
            self.assertIsNone(result["reference"])
            self.assertFalse(result["known_capable_interface"])

    def test_no_replay_substitution(self):
        with self.assertRaises(ValueError):
            p.saved(b"{}", "0" * 64)
        sample = p.encode(p.demo())
        with self.assertRaises(ValueError):
            p.saved(sample, p.sha(sample))

    def test_drain_on_failure(self):
        for timeout in (True, False):
            pipe = Mock()
            proc = Mock(exitcode=2)
            # A delayed row may appear after the client's short poll horizon.
            pipe.poll.side_effect = lambda budget: budget > 0.1
            items = [p.encode(e.begin(55117, 55118, 8, 10000000, False))] + [
                p.encode(dict(seq=i)) for i in range(17)
            ]
            pipe.recv_bytes.side_effect = items
            info = dict(
                peer=[], build=dict(client_sha256=p.sha(Path(__file__).read_bytes()))
            )
            with patch.object(p.subprocess, "run") as run:
                if timeout:
                    run.side_effect = p.subprocess.TimeoutExpired(
                        "test", 1, output=b"partial"
                    )
                else:
                    run.return_value = p.subprocess.CompletedProcess(
                        [], 2, b"partial", b""
                    )
                with self.assertRaises(
                    p.subprocess.TimeoutExpired if timeout else ValueError
                ):
                    p._records(
                        proc, pipe, Path(__file__), 55117, 55118, e.TEST_NONCE, info
                    )
                self.assertEqual(len(info["peer"]), 18)
                self.assertEqual(info["peer_exit"], 2)
                self.assertEqual(
                    info["client_partial" if timeout else "client_bytes"],
                    b"partial".hex(),
                )
                run.assert_called_once()

    def test_saved_shape_and_reviewed_image(self):
        from copy import deepcopy

        machine, compiler, image = next(iter(p.BUILDS))
        build = dict(
            machine=machine,
            compiler_sha256=compiler,
            client_sha256=image,
            pins=p.native.pins(),
        )
        valid = dict(
            schema="wht/loopback-original-v1",
            build=build,
            peer=[],
            sources=p.pins(),
            client_bytes=b"{}\n".hex(),
            hashes=[""] * 8,
            complete=True,
            peer_stopped=True,
            exit=3,
            peer_exit=0,
            stderr_size=0,
        )

        def check(v):
            data = p.encode(v)
            return p.saved(data, p.sha(data))

        with patch.object(e, "audit", return_value={}) as audit:
            self.assertFalse(check(valid)["origin_authenticated"])
            for key, new in [
                ("exit", 3.0),
                ("peer_exit", False),
                ("stderr_size", False),
                ("other", 1),
                ("build.machine", "INVALID"),
                ("build.client_sha256", None),
                ("build.compiler_sha256", "0" * 64),
                ("build.extra", 2),
            ]:
                item = deepcopy(valid)
                if "." in key:
                    item["build"][key.split(".")[1]] = new
                else:
                    item[key] = new
                with self.assertRaises(ValueError):
                    check(item)
            audit.assert_called_once()

    def test_cli_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "new.json"

            def call(mode):
                with patch("sys.argv", ["tool", *mode, "--output", str(path)]):
                    return p.main()

            with patch.object(
                p, "launch", side_effect=AssertionError("unexpected activation")
            ):
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(call(["--approved-loopback", str(path)]), 2)
                self.assertEqual(call(["--simulate"]), 0)
                original = path.read_bytes()
                self.assertEqual(json.loads(original), p.demo())
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(call(["--simulate"]), 2)
                self.assertEqual(original, path.read_bytes())
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(call(["--replay", tmp]), 2)
