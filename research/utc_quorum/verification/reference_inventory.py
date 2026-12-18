"""Local reference hints only. No adapter query, network request or clock change."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import subprocess
import sys

from clock_observer.application import number, require
from clock_observer.capture import Windows, encode, write_once

# Use the inbox cmdlets and emit counts only. Never enumerate a serial device's data.
INVENTORY = r"""
$ErrorActionPreference='Stop'
$net=@(Get-NetAdapter -Physical -ErrorAction Stop)
$devices=@(Get-PnpDevice -PresentOnly -ErrorAction Stop)
$timing='\b(GPS|GNSS|PPS|NMEA|Meinberg|Orolia|Spectracom|u[- ]?blox|timecard|grandmaster)\b'
[ordered]@{
 ethernet=@($net|Where-Object {$_.InterfaceType -eq 6}).Count
 up_ethernet=@($net|Where-Object {$_.InterfaceType -eq 6 -and $_.Status -eq 'Up'}).Count
 up_wifi=@($net|Where-Object {$_.InterfaceType -eq 71 -and $_.Status -eq 'Up'}).Count
 receiver_hints=@($devices|Where-Object {$_.FriendlyName -match $timing -or $_.Class -eq 'GPS'}).Count
 ports=@([System.IO.Ports.SerialPort]::GetPortNames()).Count
 w32time=[string](Get-Service -Name W32Time -ErrorAction Stop).Status
} | ConvertTo-Json -Compress
"""


def assess(values: dict, hz: int, power: str) -> dict:
    keys = {"ethernet", "up_ethernet", "up_wifi", "receiver_hints", "ports"}
    require(
        set(values) == keys | {"w32time"}
        and all(number(values[k]) for k in keys)
        and values["up_ethernet"] <= values["ethernet"]
        and number(hz)
        and hz > 0
        and power in ("ac", "battery", "unknown")
        and values["w32time"]
        in (
            "Running",
            "Stopped",
            "Paused",
            "StartPending",
            "StopPending",
            "PausePending",
            "ContinuePending",
        ),
        "unexpected inventory result",
    )
    return dict(
        schema="wht/reference-inventory-v1",
        **values,
        qpc_hz=hz,
        power=power,
        ethernet_candidate=values["up_ethernet"] > 0,
        timestamp_capabilities=None,
        independent_path=None,
        pps_lock=None,
        physically_verified=False,
        campaign_pass=False,
        utc_error_ns=None,
    )


def inventory() -> dict:
    if os.name != "nt":
        raise OSError("Windows required")
    exe = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    process = subprocess.run(
        [str(exe), "-NoProfile", "-NonInteractive", "-Command", INVENTORY],
        timeout=30,
        capture_output=True,
        check=True,
    )
    clock = Windows()
    return assess(json.loads(process.stdout), clock.hz, clock.power() or "unknown")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    try:
        result = inventory()
        write_once(a.output, encode(result))
        return 0 if result["ethernet_candidate"] else 3
    except (
        OSError,
        KeyError,
        ValueError,
        AttributeError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        logging.error(
            "Local inventory unavailable (%s). Check Windows cmdlets and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
