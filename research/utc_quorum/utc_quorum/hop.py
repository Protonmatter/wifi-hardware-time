"""Timing the Wi-Fi hop to the home gateway alone, and waking the radio.

If an exchange's extra delay shows up in the gateway round trip too, the cause
is the Wi-Fi hop, not the internet path. `hop_rtt` is stateless: the caller
remembers which port answered. Only a successful TCP `connect` is a timing
source: Windows retries a refused connection and reports it after about 2 s
(2,033 ms measured), which says nothing about the hop. ICMP echo covers a
gateway with no open port. The gateway address is never written anywhere.
"""
from __future__ import annotations

import ctypes
import re
import socket
import subprocess

from .exchange import qpc_ns

COMMAND_TIMEOUT_S = 3.0
DISCARD_PORT = 9
ICMP_PAYLOAD = b"quorum!!"      # 8 bytes
_REPLY_BUF = 4096               # ICMP_ECHO_REPLY + payload + 8, with room to spare
_ROUTE_ROW = re.compile(r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d{1,3}(?:\.\d{1,3}){3})\s+\S+\s+(\d+)\s*$")

_icmp = ctypes.WinDLL("iphlpapi")
_icmp.IcmpCreateFile.argtypes = []
_icmp.IcmpCreateFile.restype = ctypes.c_void_p
_icmp.IcmpSendEcho.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint16,
                               ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
_icmp.IcmpSendEcho.restype = ctypes.c_uint32
_icmp.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
_icmp.IcmpCloseHandle.restype = ctypes.c_int


def icmp_rtt(ip: str, timeout_ms: int = 500) -> float | None:
    """One ICMP echo round trip in seconds, or None for no reply or a non-zero status."""
    handle = _icmp.IcmpCreateFile()
    if not handle or handle == ctypes.c_void_p(-1).value:
        return None
    try:
        addr = int.from_bytes(socket.inet_aton(ip), "little")   # the bytes as stored
        request = ctypes.create_string_buffer(ICMP_PAYLOAD, len(ICMP_PAYLOAD))
        reply = ctypes.create_string_buffer(_REPLY_BUF)
        t0 = qpc_ns()
        n = _icmp.IcmpSendEcho(handle, addr, request, len(ICMP_PAYLOAD), None, reply, _REPLY_BUF, timeout_ms)
        t1 = qpc_ns()
        if n == 0 or int.from_bytes(reply.raw[4:8], "little") != 0:   # ICMP_ECHO_REPLY.Status
            return None
        return (t1 - t0) / 1e9
    finally:
        _icmp.IcmpCloseHandle(handle)


def hop_rtt(gateway_ip: str, ports: tuple[int, ...] = (53, 80, 443),
            timeout: float = 0.5) -> tuple[float | None, str | None]:
    """(seconds, method) for the first thing that answers; method is "tcp:<port>" or "icmp"."""
    for port in ports:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(timeout)
            t0 = qpc_ns()
            sock.connect((gateway_ip, port))
            t1 = qpc_ns()
            return (t1 - t0) / 1e9, f"tcp:{port}"
        except OSError:
            continue
        finally:
            sock.close()
    rtt = icmp_rtt(gateway_ip, max(1, int(timeout * 1000)))
    return (rtt, "icmp") if rtt is not None else (None, None)


def prewake(gateway_ip: str) -> None:
    """One zero-length UDP datagram to the gateway's discard port; never raises, not even when
    the socket cannot be created."""
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.sendto(b"", (gateway_ip, DISCARD_PORT))
    except OSError:
        pass
    finally:
        if sock is not None:
            sock.close()


def parse_default_gateway(text: str) -> str | None:
    """Gateway of the lowest-metric 0.0.0.0/0 row in `route print -4` text; On-link rows have none."""
    best: tuple[int, str] | None = None
    for line in text.splitlines():
        m = _ROUTE_ROW.match(line)
        if m and (best is None or int(m.group(2)) < best[0]):
            best = (int(m.group(2)), m.group(1))
    return best[1] if best else None


def default_gateway() -> str | None:
    """Resolve the default gateway with a read-only command. Never raises."""
    try:
        r = subprocess.run(["route", "print", "-4", "0.0.0.0"], capture_output=True, text=True,
                           timeout=COMMAND_TIMEOUT_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return parse_default_gateway(r.stdout) if r.returncode == 0 else None
    except Exception:
        return None
