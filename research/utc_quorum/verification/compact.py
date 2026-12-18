"""B9 single-call timestamp consumption and separately timed native loops."""

from __future__ import annotations

from collections.abc import Callable
import ctypes as ct
import os
from pathlib import Path
import shutil
import subprocess
import sysconfig
import tempfile

from clock_observer.capture import sha, write_once

from verification import burst
from verification.burst import Triple

HZ = 10_000_000
EPOCH = 116_444_736_000_000_000
LIMIT = (2**64 - 1) // 100
PATHS = ("python", "full", "compact")
VARIANTS = ("none", "one")
COUNT = 32
Choice = tuple[int, int, int, int, int]


def check_hz(hz: int) -> None:
    if type(hz) is not int or hz != HZ:
        raise ValueError("B9 requires a 10 MHz QPC")


def source() -> bytes:
    return (
        burst.source()
        + b"\n"
        + Path(__file__).with_suffix(".c").read_bytes().replace(b"\r\n", b"\n")
    )


def expand(raw: list[list[int]], n: int) -> list[Triple]:
    if type(n) is not int or n not in (0, 1) or len(raw) != 7 + n:
        raise ValueError("unexpected B9 length")
    result = []
    last = 0
    for a, b, w in raw:
        if not (
            type(a) is type(b) is type(w) is int
            and last <= a <= b <= LIMIT
            and EPOCH <= w <= EPOCH + LIMIT
        ):
            raise ValueError("invalid B9 word or chronology")
        result.append((a * 100, b * 100, (w - EPOCH) * 100))
        last = b
    return result


def recover(values: list[Triple]) -> list[list[int]]:
    """Python getters return ns. Require a lossless inverse on this platform."""
    if any(
        type(v) is not int or v % 100 or not 0 <= v < 2**64 for r in values for v in r
    ):
        raise ValueError("off-grid endpoint")
    return [[a // 100, b // 100, w // 100 + EPOCH] for a, b, w in values]


def choose(rows: list[Triple]) -> Choice:
    i = min(range(7), key=lambda j: rows[j][1] - rows[j][0])
    return i, rows[0][0], *rows[i]


def consume(event: int, selected: Choice) -> tuple[int, ...]:
    """Stamp a local dispatch event. Last three fields use twice-ns."""
    _, _, a, b, w = selected
    q2 = a + b
    return *selected, q2, 2 * (w + event) - q2, b - a + 400


class Compact(burst.Native):
    def __init__(self, path: Path):
        super().__init__(path)
        u = ct.c_uint
        buf = ct.POINTER(ct.c_uint64)
        self.select = self.lib.b9_select
        self.select.argtypes = [u, buf, u, buf, u, u]
        self.select.restype = u
        self.loop = self.lib.b9_loop
        self.loop.argtypes = [u, buf, u, buf, u, u, u]
        self.loop.restype = u

    def check(self) -> None:
        if self.closed:
            raise ValueError("closed B9 batch")
        check_hz(self.hz)


def build(folder: Path) -> tuple[Compact, dict]:
    """Use only the installed MSVC toolchain and the adjacent tracked source."""
    cc = shutil.which(os.environ.get("WIFI_TIME_NATIVE_CC") or "cl.exe")
    if not cc or Path(cc).name.lower() != "cl.exe" or os.name != "nt":
        raise OSError("matching MSVC developer environment required")
    folder.mkdir(exist_ok=False)
    src = source()
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)
        write_once(path / "compact.c", src)
        result = subprocess.run(
            [
                cc,
                "/nologo",
                "/W4",
                "/WX",
                "/O2",
                "/MT",
                "/LD",
                "compact.c",
                "/Fecompact.dll",
                "/link",
                "/INCREMENTAL:NO",
                "/Brepro",
            ],
            cwd=path,
            env=env,
            capture_output=True,
            timeout=60,
        )
        if result.returncode:
            raise OSError("MSVC failed to compile the B9 batch")
        image = (path / "compact.dll").read_bytes()
    dll = folder / "compact.dll"
    write_once(dll, image)
    if sha(dll.read_bytes()) != sha(image):
        raise OSError("native batch changed before load")
    native = Compact(dll)
    version = native.lib.b8_compiler
    version.argtypes = []
    version.restype = ct.c_uint
    return native, dict(
        compiler_version=version(),
        source_sha256=sha(src),
        binary_sha256=sha(image),
        architecture=sysconfig.get_platform(),
        compiler_sha256=sha(Path(cc).read_bytes()),
    )


def transaction(
    native: Compact,
    path: str,
    variant: str,
    now: Callable[[], int],
    wall: Callable[[], int],
) -> tuple[dict, list[Triple]]:
    native.check()
    if path not in PATHS:
        raise ValueError("unknown B9 path")
    n = VARIANTS.index(variant)
    raw = (ct.c_uint64 * 27)()
    out = (ct.c_uint64 * 5)()
    begin = now()
    if path == "python":
        preliminary, rows = burst.python_batch(variant, now, wall, native.sleep)
        dispatched = now()
        choice = choose(rows)
    elif path == "full":
        if native.function(n, raw, 27) != 7 + n:
            raise OSError("native read failure")
        values = [
            (burst.ticks(a, HZ), burst.ticks(b, HZ), burst.wall(w))
            for a, b, w in (raw[j : j + 3] for j in range(0, 3 * (7 + n), 3))
        ]
        preliminary, rows = values[:n], values[n:]
        dispatched = now()
        choice = choose(rows)
    else:
        if native.loop(n, raw, 27, out, 5, HZ, 1) != 1:
            raise OSError("native selection failure")
        choice = out[0], out[1], out[2], out[3], out[4]
        dispatched = now()
    result = consume(begin, choice)
    ready = now()
    words = (
        recover(preliminary + rows)
        if path == "python"
        else [raw[j : j + 3] for j in range(0, 3 * (7 + n), 3)]
    )
    decoded = expand(words, n)
    if path != "compact" and decoded != preliminary + rows:
        raise ValueError("B9 conversion mismatch")
    rows = decoded[n:]
    if not (
        begin <= decoded[0][0]
        and rows[-1][1] <= dispatched <= ready
        and result == consume(begin, choose(rows))
    ):
        raise ValueError("B9 timing or selection mismatch")
    audit = now()
    if audit < ready:
        raise ValueError("B9 counter reversed")
    return dict(
        path=path,
        variant=variant,
        begin=begin,
        dispatched=dispatched,
        ready=ready,
        audit=audit,
        raw=words,
        result=list(result),
    ), rows


def batch(native: Compact, variant: str, now: Callable[[], int]) -> dict:
    native.check()
    n = VARIANTS.index(variant)
    data = (ct.c_uint64 * (27 * COUNT))()
    out = (ct.c_uint64 * (5 * COUNT))()
    begin = now()
    count = native.loop(n, data, len(data), out, len(out), HZ, COUNT)
    end = now()
    if count != COUNT:
        raise OSError("native loop failure")
    raw = [
        [data[i + j : i + j + 3] for j in range(0, 3 * (7 + n), 3)]
        for i in range(0, len(data), 27)
    ]
    choices = [out[i : i + 5] for i in range(0, len(out), 5)]
    last = begin
    for words, selected in zip(raw, choices, strict=True):
        rows = expand(words, n)
        if not (
            last <= rows[0][0]
            and rows[-1][1] <= end
            and list(choose(rows[n:])) == selected
        ):
            raise ValueError("invalid native batch")
        last = rows[-1][1]
    return dict(variant=variant, begin=begin, end=end, raw=raw, selected=choices)
