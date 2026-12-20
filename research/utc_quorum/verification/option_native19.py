"""B14.19B. Transform pinned sources only in scratch. Never execute the client."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile

from clock_observer.capture import sha, write_once
from clock_observer.station_handoff import require
from verification import receive18, echo17_peer
from verification.udp_offline import Disagreement, compiler, machine, retire_fixture

HERE = Path(__file__).resolve().parent
PLAN = HERE.parent / "docs" / "EXPERIMENT-B14.19.md"
MODES = ("off", "rx", "tx", "both")
REQUIRED = {
    PLAN.name: "c7b91db711c7702847b1d87b51f6bb9153a9d6345bb746593f1801ba00afd267",
    "option19.hpp": "54c37d4431a270f0171b7031650d4d5c3f18ae9cd8dc41e43dbb5000011b7ea5",
    "receive18.py": "388dbb70caa56dba64f8ba8f97d8f9a04ba7af2c400dba6765068cd2f762e606",
}


def pins() -> dict[str, str]:
    result = receive18.pins()
    for path in (PLAN, HERE / "option19.hpp", Path(__file__)):
        result[path.name] = sha(path.read_bytes())
    require(REQUIRED.items() <= result.items(), "option build source drift")
    return result


def _trial(data: bytes) -> bytes:
    # Explicit tags only where TX was requested, never on the other two sockets.
    replace = receive18._replace
    data = replace(data, '#include "udp_timestamp.hpp"', '#include "option19.hpp"')
    data = replace(
        data,
        "msg.Control = {udp::tx_space,c};",
        "if constexpr (option19::tx) msg.Control = {udp::tx_space,c};",
    )
    data = replace(data, "r.control = udp::tx_space;", "r.control = msg.Control.len;")
    data = replace(
        data,
        "TIMESTAMPING_CONFIG cfg{};",
        "if constexpr (option19::mode != 0) {\n        TIMESTAMPING_CONFIG cfg{};",
    )
    data = replace(
        data, "TIMESTAMPING_FLAG_RX | TIMESTAMPING_FLAG_TX", "option19::mode"
    )
    data = replace(
        data,
        "cfg.TxTimestampsBuffered = udp::roster;",
        "cfg.TxTimestampsBuffered = option19::tx ? udp::roster : 0;",
    )
    data = replace(
        data,
        'Row r{"configure"};',
        'Row r{"configure"};\n        r.flags = cfg.Flags;\n        r.initial_bytes = cfg.TxTimestampsBuffered;',
    )
    data = replace(
        data,
        "bool complete = lookup(unsent);",
        "}\n        bool complete = !option19::tx || lookup(unsent);",
    )
    data = replace(data, "&& lookup(id) &&", "&& (!option19::tx || lookup(id)) &&")
    data = replace(
        data,
        'if (View(r.status) != "pending") return true;',
        """if (control) return View(r.status) == "unavailable" || View(r.status) == "rejected";
            if (View(r.status) != "pending") return true;""",
    )
    data = replace(
        data,
        "char c[udp::rx_space]{};",
        """char c[udp::rx_space]{};
            receive18::fill(c,id);
            option19::Buffer initial{};
            std::memcpy(initial,c,sizeof(c));""",
    )
    data = replace(
        data,
        "else r.status = udp::parse(c,r.control,r.raw);",
        """else {
                    r.status = udp::parse(c,r.control,r.raw);
                    if (r.control && (r.control != 24 || View(r.status) == "absent"))
                        r.status = "unexpected";
                }""",
    )
    return replace(
        data,
        "if (!finish(r)) return false;\n            const View status(r.status);",
        """const bool timely = finish(r);
            if (output && io.print)
                output = option19::record(id,k,msg,initial,c);
            if (!timely || !output) return false;
            const View status(r.status);""",
    )


def _fixture(data: bytes) -> bytes:
    replace = receive18._replace
    data = replace(
        data, "broken_log, max_count", "broken_log, max_count, substituted, wrong_width"
    )
    data = replace(
        data,
        "cfg->TxTimestampsBuffered == 8 &&",
        "option19::mode != 0 && cfg->TxTimestampsBuffered == (option19::tx ? 8 : 0) &&",
    )
    data = replace(
        data, "(TIMESTAMPING_FLAG_TX | TIMESTAMPING_FLAG_RX)", "option19::mode"
    )
    data = replace(
        data,
        "valid &= code == SIO_GET_TX_TIMESTAMP",
        "valid &= option19::tx && code == SIO_GET_TX_TIMESTAMP",
    )
    data = replace(
        data,
        "if (!sent) return scenario == Case::unknown ? WSAEINVAL : WSAEWOULDBLOCK;",
        """if (!sent && scenario == Case::unknown) { bytes = 8; word = 0; return 0; }
        if (!sent) return WSAEWOULDBLOCK;""",
    )
    data = replace(
        data,
        "WSACMSGHDR h{};",
        """if (!msg.Control.buf) {
            valid &= !option19::tx && !msg.Control.len && !msg.name &&
                !msg.namelen && !msg.dwFlags && msg.dwBufferCount == 1 &&
                msg.lpBuffers->len == 32;
        } else {
        WSACMSGHDR h{};""",
    )
    data = replace(data, "id == sent;", "id == sent && option19::tx;\n        }")
    data = replace(
        data,
        "++received;",
        """++received;
        for (DWORD i=0; i<udp::rx_space; ++i)
            valid &= static_cast<unsigned char>(msg.Control.buf[i]) == 0x80 + sent;""",
    )
    data = replace(
        data,
        "std::memcpy(c+WSA_CMSG_LEN(0),&value,8);",
        """auto* out = c+WSA_CMSG_LEN(0);
        if (!print || sent > 4) std::memcpy(out,&value,8);
        else if (sent == 2) std::memset(out,0,4);
        else if (sent == 3) std::memset(out,0,8);
        else if (sent == 4) std::memset(out,0x84,8);
        if (print && sent == 5) { msg.Control.len = 0; return 0; }""",
    )
    data = replace(
        data,
        "if (scenario == Case::malformed) ++msg.Control.len;",
        """if (scenario == Case::malformed) ++msg.Control.len;
        if (scenario == Case::substituted) { h.cmsg_type = SO_TIMESTAMP_ID; std::memcpy(c,&h,sizeof(h)); }
        if (scenario == Case::wrong_width) { h.cmsg_len = 20; std::memcpy(c,&h,sizeof(h)); }""",
    )
    prefix, marker, _ = data.partition(b"bool cases() {")
    require(bool(marker), "fixture marker")
    return (
        prefix
        + b"""
} // namespace
int main() {
    using namespace echo17_fixture;
    if constexpr (option19::tx) {
        Fake unexpected(Case::unknown);
        if (unexpected.run()!=1 || !unexpected.valid || unexpected.sent ||
            unexpected.closed!=1 || unexpected.cleaned!=1) return 1;
    }
    for (Case c : {Case::wrong_id,Case::flags,Case::malformed,Case::duplicate,
                   Case::substituted,Case::wrong_width,Case::short_rx,Case::empty}) {
        Fake failed(c);
        if (failed.run()!=1 || !failed.valid || failed.sent!=1 ||
            failed.received<1 || failed.closed!=1 || failed.cleaned!=1) return 1;
    }
    Fake f(Case::max_count);
    f.print = true;
    return f.run()==3 && f.valid ? 0 : 1;
}
"""
    )


def _compile(destination: Path | None, mode: str) -> dict:
    sources = pins()
    index = MODES.index(mode)
    cc = compiler()
    if cc is None or cc.name.lower() != "cl.exe":
        raise OSError("Win64 MSVC developer shell required")
    compiler_hash = sha(cc.read_bytes())
    injected = destination is None
    if not injected:
        require(compiler_hash == echo17_peer.BUILDS[0][1], "unreviewed compiler")
    stem = "echo17_fixture" if injected else "echo17_client"
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        image = work / (stem + ".exe")
        names = [
            "udp_timestamp.hpp",
            "receive18.hpp",
            "option19.hpp",
            "echo17.hpp",
            stem + ".cpp",
        ]
        if not injected:
            names.append("udp_winsock.cpp")
        for name in names:
            data = (HERE / name).read_bytes()
            require(sha(data) == sources[name], "changed input")
            if name == "echo17.hpp":
                data = _trial(data)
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
                f"/DOPTION19_MODE={index}",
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
            machine=machine(binary), compiler_sha256=compiler_hash, pins=sources
        )
        require(
            b"bcrypthash" in imports
            and sources == pins()
            and compiler_hash == sha(cc.read_bytes()),
            "input drift or imports",
        )
        if destination is not None:
            required = (b"ws2_32.dll", b"wsaioctl", b"wsasendmsg", b"wsapoll", b"sleep")
            require(
                result["machine"] == "ARM64" and all(x in imports for x in required),
                "client image",
            )
            write_once(destination / image.name, binary)
            return dict(**result, client_sha256=sha(binary))
        require(
            not any(
                x in imports
                for x in (b"ws2_32", b"wsock32", b"mswsock", b"echo17_client")
            ),
            "fixture imports",
        )
        try:
            transcript = run([str(image)])
        finally:
            retire_fixture(image)
        return dict(
            **result,
            fixture_sha256=sha(binary),
            ledger_sha256=sha(transcript),
            ledger=echo17_peer.ledger(transcript),
            live=False,
            qualified=False,
        )


def build(work: Path, mode: str) -> dict:
    """Compile and inspect the real client without executing it."""
    require(work.is_dir() and not any(work.iterdir()), "empty directory required")
    return _compile(work, mode)


def simulate(mode: str) -> dict:
    """Run only the SDK-shape injected fixture, without a Winsock import."""
    return _compile(None, mode)
