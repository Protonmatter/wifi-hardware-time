"""Fixed B8 burst primitives. The live runner builds the local source itself."""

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

VARIANTS = ("none", "one", "two", "qpc", "one1", "qpc1", "one5", "qpc5")
PATHS = ("python", "native")
Triple = tuple[int, int, int]
Batch = tuple[list[Triple], list[Triple]]


def source() -> bytes:
    # Normalize checkout line endings before hashing and compiling.
    return Path(__file__).with_suffix(".c").read_bytes().replace(b"\r\n", b"\n")


def resolve(key: str) -> tuple[int, int, bool]:
    if key not in VARIANTS:
        raise ValueError("unknown preliminary operation")
    n = 0 if key == "none" else 2 if key == "two" else 1
    return n, int(key[-1]) if key[-1].isdigit() else 0, key.startswith("qpc")


def ticks(raw: int, hz: int) -> int:
    return raw * 1_000_000_000 // hz


def wall(raw: int) -> int:
    return (raw - 116_444_736_000_000_000) * 100


def python_batch(
    key: str,
    now: Callable[[], int],
    read: Callable[[], int],
    sleep: Callable[[int], None],
) -> Batch:
    n, delay, counter = resolve(key)

    def take(fn: Callable[[], int]) -> Triple:
        a = now()
        w = fn()
        return a, now(), w

    preliminary = [take(now if counter else read) for _ in range(n)]
    if delay:
        sleep(delay)
    return preliminary, [take(read) for _ in range(7)]


class Native:
    """A process-local handle to the freshly built fixed ABI."""

    def __init__(self, path: Path):
        from utc_quorum.exchange import QPC_HZ

        self.hz = QPC_HZ
        self.lib = ct.CDLL(str(path.resolve()), winmode=0x800)
        self.function = self.lib.b8_read
        self.function.argtypes = [ct.c_uint, ct.POINTER(ct.c_uint64), ct.c_uint]
        self.function.restype = ct.c_uint
        self.sleep = ct.WinDLL("kernel32").Sleep
        self.sleep.argtypes = [ct.c_uint32]
        self.sleep.restype = None
        self.closed = False

    def close(self) -> None:
        if not self.closed:
            release = ct.WinDLL("kernel32").FreeLibrary
            release.argtypes = [ct.c_void_p]
            release.restype = ct.c_int
            if not release(self.lib._handle):
                raise OSError("cannot release native batch")
            self.closed = True

    def batch(self, key: str, hz: int) -> Batch:
        n, _, counter = resolve(key)
        if self.closed or hz != self.hz or hz <= 0:
            raise ValueError("wrong native counter or closed handle")
        data = (ct.c_uint64 * 27)()
        count = self.function(VARIANTS.index(key), data, len(data))
        if count != n + 7:
            raise OSError("native clock failure")
        rows = []
        for i in range(count):
            a, b, w = data[3 * i : 3 * i + 3]
            rows.append(
                (
                    ticks(a, hz),
                    ticks(b, hz),
                    ticks(w, hz) if i < n and counter else wall(w),
                )
            )
        return rows[:n], rows[n:]


def build(folder: Path) -> tuple[Native, dict]:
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
        write_once(path / "burst.c", src)
        result = subprocess.run(
            [
                cc,
                "/nologo",
                "/W4",
                "/WX",
                "/O2",
                "/MT",
                "/LD",
                "burst.c",
                "/Feburst.dll",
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
            raise OSError("MSVC failed to compile the fixed batch")
        image = (path / "burst.dll").read_bytes()
    dll = folder / "burst.dll"
    write_once(dll, image)
    if sha(dll.read_bytes()) != sha(image):
        raise OSError("native batch changed before load")
    native = Native(dll)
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
