"""Build only the trusted B11 source in an exclusive private directory."""

from __future__ import annotations

import ctypes as ct
import os
from pathlib import Path
import shutil
import subprocess
import sysconfig
import tempfile

from clock_observer.capture import sha, write_once
from verification import compact


def source() -> bytes:
    return (
        compact.source()
        + b"\n"
        + Path(__file__).with_name("lookup.c").read_bytes().replace(b"\r\n", b"\n")
    )


class Native(compact.Compact):
    def __init__(self, path: Path):
        super().__init__(path)
        self.delta = self.lib.b11_delta
        self.delta.argtypes = [ct.c_uint64] * 5 + [ct.POINTER(ct.c_uint64)]
        self.delta.restype = ct.c_uint

    def project(self, event: int, a: int, b: int, nominal: int, adjusted: int) -> int:
        self.check()
        if not all(
            type(v) is int and 0 <= v < 2**64 for v in (event, a, b, nominal, adjusted)
        ):
            raise ValueError("invalid fixed-width input")
        value = ct.c_uint64()
        if not self.delta(event, a, b, nominal, adjusted, ct.byref(value)):
            raise ValueError("B11 native projection refused")
        return value.value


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
        write_once(path / "lookup.c", src)
        result = subprocess.run(
            [
                cc,
                "/nologo",
                "/W4",
                "/WX",
                "/O2",
                "/MT",
                "/LD",
                "lookup.c",
                "/Felookup.dll",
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
            raise OSError("MSVC failed to compile the B11 provider")
        image = (path / "lookup.dll").read_bytes()
    dll = folder / "lookup.dll"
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
