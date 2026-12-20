"""B14.18B RX prefill. Compile the client, execute only the isolated fake."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile

from clock_observer.capture import sha, write_once
from verification import echo17_native as old
from verification.udp_offline import Disagreement, compiler, machine, retire_fixture

HERE = Path(__file__).resolve().parent
PLAN = HERE.parent / "docs" / "RECEIVE-B14.18B.md"
LEDGER = {
    False: "a3bd87dc672b73c475e2e95b882e2ccdc5c1585e23ec82d943f59491b230bb25",
    True: "c9d2df893b142a40d4dd9b03f6dfc6a3ed3e7f2b9e7702c48c22c04371b78eea",
}
EXPECTED = {
    PLAN.name: "8eb48abfefc5e2ad24ddc65587be5d9d8f8e5a9d819af7188ad1063e3c7295d1",
    "receive18.hpp": "fc73e92934369b543152ebb497ef8e71668e84ff76f5dfbdac4bfb306c6c3ec2",
    "echo17_native.py": "e5ef59c921d5109c1a354ee226324a1f8b95c8691c6fe74405149cce1c019997",
    "udp_offline.py": "1370f1c082c0c1b7321028dc7de03d11337c0b38f6c29b72f5926e9e504dc28f",
}


def pins() -> dict[str, str]:
    result = old.pins()
    for path in (PLAN, HERE / "receive18.hpp", HERE / "udp_offline.py", Path(__file__)):
        result[path.name] = sha(path.read_bytes())
    if not EXPECTED.items() <= result.items():
        raise ValueError("unexpected supplemental source")
    return result


def _replace(data: bytes, match: str, replacement: str) -> bytes:
    needle = match.encode("ascii")
    if data.count(needle) != 1:
        raise ValueError("missing or ambiguous B14.17B insertion point")
    return data.replace(needle, replacement.encode("ascii"))


def _trial(data: bytes, odd: bool) -> bytes:
    # Only the build copy changes. Keep the original send log, first lookup
    # bracket, backoff, receive brackets, deadline and cleanup.
    data = _replace(data, '#include "udp_timestamp.hpp"', '#include "receive18.hpp"')
    data = _replace(
        data,
        "complete = submit(id,payload) && lookup(id) && receive(id,payload);",
        "complete = submit(id,payload);\n"
        f"            if (complete && id % 2 == {int(odd)}) io.pause(10);\n"
        "            complete = complete && lookup(id) && receive(id,payload);",
    )
    data = _replace(
        data,
        "char c[udp::rx_space]{};",
        "char c[udp::rx_space]{};\n"
        "            const UINT64 initial = receive18::fill(c,id);",
    )
    return _replace(
        data,
        "if (!finish(r)) return false;\n            const View status(r.status);",
        "const bool timely = finish(r);\n"
        "            if (output && io.print)\n"
        "                output = receive18::record(id,k,msg.Control.len,initial,c);\n"
        "            if (!timely || !output) return false;\n"
        "            const View status(r.status);",
    )


def _fixture(data: bytes) -> bytes:
    # Preserve the 33 original trials. In --ledger only, generate eight
    # controls including a header-only write, four bytes and an equal rewrite.
    data = _replace(data, "Fake f(Case::normal);", "Fake f(Case::max_count);")
    data = _replace(
        data,
        "++received;",
        "++received;\n"
        "        for (DWORD i = 0; i < udp::rx_space; ++i)\n"
        "            valid &= static_cast<unsigned char>(msg.Control.buf[i]) == 0x80 + sent;",
    )
    return _replace(
        data,
        "std::memcpy(c+WSA_CMSG_LEN(0),&value,8);",
        "auto* out = c+WSA_CMSG_LEN(0);\n"
        "        if (!print || sent > 4) std::memcpy(out,&value,8);\n"
        "        else if (sent == 2) std::memset(out,0,4);\n"
        "        else if (sent == 3) std::memset(out,0,8);\n"
        "        else if (sent == 4) std::memset(out,0x84,8);",
    )


def _compile(destination: Path | None, odd: bool) -> dict:
    if type(odd) is not bool:
        raise ValueError("delay parity")
    sources = pins()
    cc = compiler()
    if cc is None or cc.name.lower() != "cl.exe":
        raise OSError("Win64 MSVC developer shell required")
    injected = destination is None
    stem = "echo17_fixture" if injected else "echo17_client"
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        image = work / (stem + ".exe")
        names = ["udp_timestamp.hpp", "receive18.hpp", "echo17.hpp", stem + ".cpp"]
        if not injected:
            names.append("udp_winsock.cpp")
        for name in names:
            data = (HERE / name).read_bytes()
            if sha(data) != sources[name]:
                raise ValueError("changed build input")
            if name == "echo17.hpp":
                data = _trial(data, odd)
            if name == "echo17_fixture.cpp":
                data = _fixture(data)
            write_once(work / name, data)

        def run(args: list[str]) -> bytes:
            result = subprocess.run(
                args,
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=90,
            )
            if result.returncode:
                if args[0] == str(image):
                    raise Disagreement("injected fixture failed")
                raise OSError(f"{Path(args[0]).name} failed ({result.returncode})")
            return result.stdout

        libraries = ["bcrypt.lib"] if injected else ["ws2_32.lib", "bcrypt.lib"]
        run(
            [
                str(cc),
                "/nologo",
                "/std:c++17",
                "/W4",
                "/WX",
                "/EHsc",
                "/O2",
                "/GR-",
                "/MD",
                "/Brepro",
                stem + ".cpp",
                *libraries,
                "/link",
                "/INCREMENTAL:NO",
                "/Brepro",
                "/OUT:" + image.name,
            ]
        )
        binary = image.read_bytes()
        imports = run(
            [str(cc.with_name("dumpbin.exe")), "/imports", image.name]
        ).lower()
        result: dict = dict(
            machine=machine(binary), compiler_sha256=sha(cc.read_bytes()), pins=sources
        )
        if b"bcrypthash" not in imports or sources != pins():
            raise ValueError("unexpected imports or changed inputs")
        if destination is not None:
            required = (b"ws2_32.dll", b"wsaioctl", b"wsasendmsg", b"wsapoll", b"sleep")
            if any(term not in imports for term in required):
                raise ValueError("client imports")
            write_once(destination / image.name, binary)
            return dict(**result, client_sha256=sha(binary))
        if any(
            x in imports for x in (b"ws2_32", b"wsock32", b"mswsock", b"echo17_client")
        ):
            raise ValueError("fixture imports")
        try:
            if run([str(image)]) != b"33 trials and argument controls passed\r\n":
                raise Disagreement("fixture roster")
            transcript = run([str(image), "--ledger"])
        finally:
            retire_fixture(image)
        if sha(transcript) != LEDGER[odd]:
            raise Disagreement("supplementary fixture ledger")
        return dict(
            **result,
            fixture_sha256=sha(binary),
            ledger_sha256=sha(transcript),
            ledger=[json.loads(line) for line in transcript.splitlines()],
            live=False,
            qualified=False,
        )


def build(work: Path, odd: bool) -> dict:
    """Write one client image into an existing empty private directory. Never run it."""
    if not work.is_dir() or any(work.iterdir()):
        raise ValueError("empty build destination required")
    return _compile(work, odd)


def simulate(odd: bool) -> dict:
    """Build only a generated SDK-shape fake without the client or Winsock bridge."""
    return _compile(None, odd)
