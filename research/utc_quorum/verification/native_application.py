"""Explicit B13.1 build and bindings. Replay never imports a saved extension."""

from __future__ import annotations

from functools import partial
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from types import ModuleType

from clock_observer import application as app
from clock_observer.capture import sha, write_once

IMAGE = "_b13_reader.pyd"
SOURCE = Path(__file__).with_name("application_reader.cpp")


def source() -> bytes:
    return SOURCE.read_bytes().replace(b"\r\n", b"\n")


def digest() -> str:
    return sha(source())


class Reader:
    """Same immutable replies and single publication owner as the reference."""

    def __init__(self, board: app.Board, lib: ModuleType):
        if (
            type(board) is not app.Board
            or app.CAP != 400000
            or app.PPM != 100
            or app.VERSION != "wht/application-clock-v1"
        ):
            raise ValueError("unsupported application contract")
        self.lookup = partial(lib.lookup, board, app.Reply, app.Projection)
        self.validate = partial(lib.validate, board)


def build(folder: Path) -> tuple[ModuleType, dict]:
    if (
        os.name != "nt"
        or sys.implementation.name != "cpython"
        or sysconfig.get_config_var("Py_GIL_DISABLED")
        or sysconfig.get_config_var("Py_DEBUG")
    ):
        raise OSError("release Windows CPython with GIL required")
    cc = shutil.which(os.environ.get("WIFI_TIME_NATIVE_CC") or "cl.exe")
    inc = Path(sysconfig.get_path("include"))
    libs = Path(sys.base_prefix) / "libs"
    if not cc or Path(cc).name.lower() != "cl.exe" or not (inc / "Python.h").is_file():
        raise OSError("MSVC developer environment and matching Python headers required")
    folder.mkdir(exist_ok=False)
    cpp = source()
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)
        write_once(path / "application_reader.cpp", cpp)
        run = subprocess.run(
            [
                str(Path(cc).resolve(strict=True)),
                "/nologo",
                "/std:c++17",
                "/EHsc",
                "/W4",
                "/WX",
                "/O2",
                "/MD",
                "/LD",
                "/I" + str(inc),
                "application_reader.cpp",
                "/Fe" + IMAGE,
                "/link",
                "/LIBPATH:" + str(libs),
                "/INCREMENTAL:NO",
                "/Brepro",
            ],
            cwd=path,
            env=env,
            capture_output=True,
            timeout=60,
        )
        if run.returncode:
            raise OSError(
                "MSVC failed to build B13 reader: "
                + (run.stdout + run.stderr).decode(errors="replace")[-1600:]
            )
        binary = (path / IMAGE).read_bytes()
    target = (folder / IMAGE).absolute()
    write_once(target, binary)
    if sha(target.read_bytes()) != sha(binary) or source() != cpp:
        raise OSError("reader changed before load")
    spec = importlib.util.spec_from_file_location("_b13_reader", target)
    if spec is None or spec.loader is None:
        raise ImportError("no extension loader")
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    return lib, dict(
        compiler_version=lib.compiler,
        compiler_sha256=sha(Path(cc).read_bytes()),
        binary_sha256=sha(binary),
        source_sha256=sha(cpp),
        python=sys.implementation.cache_tag,
        architecture=sysconfig.get_platform(),
    )
