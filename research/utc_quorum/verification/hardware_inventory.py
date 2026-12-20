"""Read-only ARM64 package hints for B14.1, never active timing capabilities."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
import json
import logging
import os
from pathlib import Path
import re
import subprocess

from clock_observer.application import number, require
from clock_observer.capture import encode, sha, write_once
from clock_observer.placement_evidence import _bytes


@dataclass(frozen=True)
class Profile:
    model: str
    image: str


PROFILES = {
    "rtucx22arm64": Profile(r"USB\VID_0BDA&PID_8156&REV_3111", "rtucx22arm64.sys"),
    "axusbeth": Profile(r"USB\VID_0B95&PID_1790&REV_0200", "axusbeth.sys"),
    "mlx5": Profile(r"PCI\VEN_15B3&DEV_101D", "mlx5.sys"),
}

# Only built-in profiles go into the script. Never emit instance IDs or paths.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$store = Join-Path $env:SystemRoot 'System32\DriverStore\FileRepository'
$infs = Get-ChildItem (Join-Path $env:SystemRoot INF) -File -Filter '*.inf'
$net = @(Get-PnpDevice -Class Net)
$result = foreach ($p in $profiles) {
    $name = $p.name
    foreach ($folder in (Get-ChildItem $store -Directory -Filter "$name.inf_arm64_*")) {
        if ($folder.Name -notmatch ('^' + $name + '\.inf_arm64_[a-f0-9]{16}$')) {throw 'store layout'}
        $row = [ordered]@{name=$name; folder=$folder.Name; present=0; absent=0}
        $inf = Get-Item -LiteralPath (Join-Path $folder.FullName "$name.inf")
        $sys = Join-Path $folder.FullName $p.image
        $row.inf = (Get-FileHash -LiteralPath $inf.FullName).Hash
        $row.image = (Get-FileHash -LiteralPath $sys).Hash
        $sig = Get-AuthenticodeSignature -LiteralPath $sys
        $row.status = [string]$sig.Status
        $row.kind = [string]$sig.SignatureType
        $matchesInf = @($infs | Where-Object {
            $_.Length -eq $inf.Length -and (Get-FileHash -LiteralPath $_.FullName).Hash -eq $row.inf
        })
        $row.published = $matchesInf.Count
        $prefix = ($p.model -split '&REV_')[0]
        foreach ($dev in $net) {
            if (-not $dev.InstanceId.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) {continue}
            $keys = 'DEVPKEY_Device_IsPresent','DEVPKEY_Device_MatchingDeviceId','DEVPKEY_Device_DriverInfPath'
            $props = @{}
            Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName $keys | ForEach-Object {
                $props[$_.KeyName] = $_.Data
            }
            if ($props[$keys[1]] -ne $p.model -or $props[$keys[2]] -notin $matchesInf.Name) {continue}
            if ($props[$keys[0]] -isnot [bool]) {throw 'presence unknown'}
            if ($props[$keys[0]]) {$row.present++} else {$row.absent++}
        }
        [pscustomobject]$row
    }
}
ConvertTo-Json -InputObject @($result) -Compress
"""


def one(values: list[str]) -> str:
    require(len(values) == 1 and bool(values[0]), "missing or ambiguous INF link")
    return values[0]


def declaration(text: str, profile: Profile) -> dict:
    """Read the simple literal directives in the selected packages, not SetupAPI."""
    sections: dict[str, list[str]] = {}
    lines: list[str] = []
    for raw in text.lower().splitlines():
        line = raw.partition(";")[0].strip()
        if line.startswith("[") and line.endswith("]"):
            key = line[1:-1].strip()
            require(key not in sections, "duplicate section")
            lines = sections[key] = []
        elif line:
            lines.append(line)

    def entries(section: str) -> list[str]:
        require(section in sections, "missing section")
        return sections[section]

    def values(section: str, key: str) -> list[str]:
        result = []
        for row in entries(section):
            k, sep, v = row.partition("=")
            require(
                not row.endswith("\\") and k.strip() not in ("include", "needs"),
                "unsupported layout",
            )
            if sep and (not key or k.strip() == key):
                result.append(v.strip())
        return result

    def split(row: str) -> list[str]:
        return [c.strip().strip('"') for c in row.split(",")]

    models = []
    for manufacturer in values("manufacturer", ""):
        name, *arches = split(manufacturer)
        for arch in arches:
            if arch not in ("ntarm64.10.0", "ntarm64.10.0...22000"):
                continue
            for row in values(name + "." + arch, ""):
                install, *ids = split(row)
                for i, token in enumerate(ids):
                    if token == profile.model.lower():
                        models.append((install, "compatible" if i else "hardware"))
    require(len(models) == 1, "model match")
    base, slot = models[0]
    section = one([x for x in (base, base + ".nt", base + ".ntarm64") if x in sections])
    svc = split(one(values(section + ".services", "addservice")))
    require(len(svc) >= 3 and bool(svc[0]) and svc[1] == "2", "associated service")
    binary = one(values(svc[2], "servicebinary"))
    require(
        binary in ("%12%\\" + profile.image, "%13%\\" + profile.image), "image link"
    )
    version = split(one(values("version", "driverver")))[-1]
    require(bool(re.fullmatch(r"\d+(?:\.\d+){3}", version)), "version")

    actions: set[str] = set()
    param = r"ndi\params\*ptphardwaretimestamp"
    for action in ("addreg", "delreg"):
        for group in values(section, action):
            for ref in split(group):
                for line in entries(ref):
                    parts = split(line)
                    require(
                        not line.endswith("\\")
                        and not any("%" in p for p in parts[:3]),
                        "indirect or continued registry entry",
                    )
                    if "*ptphardwaretimestamp" not in line:
                        continue
                    require(parts[0] == "hkr" and len(parts) >= 2, "registry row")
                    if action == "delreg":
                        require(
                            parts[1:] in ([param], ["", "*ptphardwaretimestamp"]),
                            "delete",
                        )
                        actions.add("remove-only")
                    elif parts[1:3] in (
                        [param, "default"],
                        ["", "*ptphardwaretimestamp"],
                    ):
                        require(len(parts) == 5 and parts[4] in ("0", "1"), "default")
                        flag = parts[3]
                        if flag == "%reg_sz%":
                            flag = one(values("strings", "reg_sz"))
                        require(
                            flag in ("0", "0x00000000"), "unsupported registry flag"
                        )
                        actions.add("default-off" if parts[4] == "0" else "default-on")
                    else:
                        require(
                            parts[1] in (param, param + "\\enum"), "unknown setting"
                        )
    require(len(actions) <= 1, "conflicting registry actions")
    return dict(
        driver_ver=version,
        slot=slot,
        install=section,
        ptp=next(iter(actions), "unseen"),
    )


def native(data: bytes, status: str, kind: str) -> bool:
    """PE machine field plus Windows signature status. No image is loaded."""
    offset = int.from_bytes(data[60:64], "little")
    return (
        data.startswith(b"MZ")
        and 64 <= offset <= len(data) - 24
        and data[offset : offset + 6] == b"PE\0\0\x64\xaa"
        and status == "Valid"
        and kind in ("Catalog", "Authenticode")
    )


def inspect(item: dict, root: Path) -> dict:
    name = item["name"]
    p = PROFILES[name]
    require(
        bool(re.fullmatch(name + r"\.inf_arm64_[a-f0-9]{16}", item["folder"])),
        "package",
    )
    folder = root / item["folder"]
    inf = _bytes(folder / (name + ".inf"), 2_000_000)
    sys = _bytes(folder / p.image, 16_000_000)
    require(
        type(item["published"]) is int
        and item["published"] == 1
        and sha(inf) == item["inf"].lower()
        and sha(sys) == item["image"].lower()
        and native(sys, item["status"], item["kind"])
        and number(item["present"])
        and number(item["absent"]),
        "unverified image, package or binding",
    )
    return dict(
        state="staged",
        machine="aa64",
        signature=item["kind"],
        inf_sha256=sha(inf),
        image_sha256=sha(sys),
        present=item["present"],
        absent=item["absent"],
        **declaration(inf.decode("utf-16"), p),
    )


def scan(items: list[dict], root: Path) -> dict:
    groups = defaultdict(list)
    for item in items:
        require(item["name"] in PROFILES, "unexpected profile")
        groups[item["name"]].append(item)
    packages = {}
    for name in PROFILES:
        group = groups[name]
        if len(group) != 1:
            packages[name] = dict(state="ambiguous" if group else "absent")
            continue
        try:
            packages[name] = inspect(group[0], root)
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            packages[name] = dict(state="unverified")
    return dict(
        schema="wht/hardware-packages-v1",
        packages=packages,
        timestamp_capabilities=None,
        physically_verified=False,
        procurement="hold",
    )


def inventory() -> dict:
    if os.name != "nt":
        raise OSError("Windows required")
    system = Path(os.environ["SystemRoot"]) / "System32"
    exe = system / "WindowsPowerShell/v1.0/powershell.exe"
    profiles = [dict(name=k, **asdict(p)) for k, p in PROFILES.items()]
    script = (
        '$env:PSModulePath = "$PSHOME\\Modules"\n'
        "$profiles = ConvertFrom-Json '" + json.dumps(profiles) + "'\n" + SCRIPT
    )
    output = subprocess.run(
        [str(exe), "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=30,
        check=True,
        capture_output=True,
    )
    return scan(json.loads(output.stdout), system / "DriverStore/FileRepository")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = inventory()
        write_once(args.output, encode(result))
        return (
            0 if all(p["state"] == "staged" for p in result["packages"].values()) else 3
        )
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        logging.error(
            "Package scan failed (%s). Check Windows cmdlets and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
