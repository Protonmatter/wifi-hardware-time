"""Portable refusal and reference checks, plus the isolated Windows fixture."""

from dataclasses import astuple
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import udp_offline as udp


def vector() -> bytes:
    return "".join(
        f"{name} {' '.join(map(str, astuple(record)))}\n"
        for name, record in udp.reference().items()
    ).encode("ascii")


class UDPTests(unittest.TestCase):
    def test_pins(self) -> None:
        self.assertEqual(udp.pins()[udp.PLAN.name], udp.PLAN_SHA)
        with patch.object(udp, "PLAN_SHA", "0" * 64), self.assertRaises(ValueError):
            udp.pins()
        with patch.object(udp, "SOURCES", (("udp_fixture.cpp", "0" * 64),)):
            with self.assertRaises(ValueError):
                udp.pins()

    def test_deadlines(self) -> None:
        for when, result in [(198, "raw"), (199, "late"), (200, "expired")]:
            self.assertEqual(udp.poll(when).status, result)
        self.assertEqual(udp.poll(199).raw, 120)
        self.assertEqual(udp.poll(200).raw, 0)
        self.assertEqual(udp.poll(duration=-1).status, "clock")
        self.assertEqual(udp.poll(error=10035, attempt=2).status, "pending")
        self.assertEqual(udp.poll(error=10035, attempt=3).status, "missing")
        self.assertEqual(udp.poll(error=10035, deadline=107).status, "late")
        self.assertEqual(udp.poll(error=10022).raw, 0)
        self.assertEqual(udp.poll(width=9).raw, 0)
        self.assertEqual(udp.poll(raw=0).status, "zero")
        self.assertEqual(udp.poll(raw=udp.U64).raw, udp.U64)

    def test_complete_reference(self) -> None:
        records = udp.verify(vector())
        self.assertEqual(len(records), 72)
        self.assertEqual(records["send_reversal"].status, "clock")
        self.assertEqual(records["reversal_closed"].status, "closed")
        self.assertEqual(udp.expected()["rx_source"], "peer")
        self.assertEqual(records["second"].identifier, 2)
        self.assertEqual(records["first"].identifier, 1)
        self.assertLess(records["second"].after, records["first"].before)
        self.assertEqual(records["send_max"].identifier, udp.U32)
        for name, r in records.items():
            with self.subTest(name=name):
                if r.error:
                    self.assertEqual((r.raw, r.size), (0, 0))
                if r.raw:
                    self.assertIn(r.status, ("raw", "late"))

    def test_refuse_corruption(self) -> None:
        data = vector()
        lines = data.splitlines(keepends=True)
        for invalid in (
            b"",
            b"".join(lines[:-1]),
            data + lines[0],
            lines[1] + lines[0] + b"".join(lines[2:]),
            data.replace(b"tx_before raw", b"tx_before late"),
            data.replace(b"tx_before raw 9 1", b"tx_before raw 9 2"),
            data.replace(b"tx_before raw 9 1", b"tx_before raw 09 1"),
            data.replace(b" 18446744073709551615 ", b" 18446744073709551616 "),
        ):
            with self.assertRaises(udp.Disagreement):
                udp.verify(invalid)

    def test_refuse_wrong_machine(self) -> None:
        image = bytearray(80)
        image[:2] = b"MZ"
        image[60] = 64
        image[64:70] = b"PE\x00\x00\x64\xaa"
        self.assertEqual(udp.machine(bytes(image)), "ARM64")
        image[68:70] = b"\x4c\x01"
        with self.assertRaises(ValueError):
            udp.machine(bytes(image))
        with self.assertRaises(ValueError):
            udp.machine(b"not an image")

    def test_fixture_cleanup(self) -> None:
        with patch.object(udp.time, "sleep") as sleep:
            with patch.object(Path, "unlink", side_effect=[PermissionError(), None]):
                udp.retire_fixture(Path("fixture.exe"))
                sleep.assert_called_once()
            with patch.object(Path, "unlink", side_effect=PermissionError()) as remove:
                with self.assertRaises(PermissionError):
                    udp.retire_fixture(Path("fixture.exe"))
                self.assertEqual(remove.call_count, 7)

    def test_cli(self) -> None:
        with TemporaryDirectory() as folder:
            output = Path(folder) / "out.json"
            argv = ["udp_offline", "--simulate", "--output", str(output)]
            with (
                patch("sys.argv", argv + ["--run-approved-echo"]),
                patch("sys.stderr"),
                self.assertRaises(SystemExit) as refusal,
            ):
                udp.main()
            self.assertEqual(refusal.exception.code, 2)
            with patch("sys.argv", argv):
                for exc, code in ((udp.Disagreement(), 1), (OSError(), 2)):
                    with (
                        patch.object(udp, "simulate", side_effect=exc),
                        self.assertLogs(level="ERROR"),
                    ):
                        self.assertEqual(udp.main(), code)
                        self.assertFalse(output.exists())
                with patch.object(udp, "simulate", return_value={"live": False}) as sim:
                    self.assertEqual(udp.main(), 0)
                    with self.assertLogs(level="ERROR"):
                        self.assertEqual(udp.main(), 2)
                    sim.assert_called_once()
                    self.assertEqual(json.loads(output.read_bytes()), {"live": False})

    @unittest.skipUnless(udp.compiler(), "Windows MSVC required for Winsock ABI")
    def test_injected_calls_only(self) -> None:
        result = udp.simulate()
        self.assertTrue(result["native_linked"] and result["fixture_isolated"])
        self.assertFalse(result["live"] or result["qualified"])
        self.assertEqual(result["decisions"], udp.expected())
        self.assertEqual(result["cases"], len(udp.reference()))
        self.assertEqual(
            result["generated_software_qpc_ticks"],
            {"send_entry_to_tx": 1, "rx_to_receive_return": 3},
        )
