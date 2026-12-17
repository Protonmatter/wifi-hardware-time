"""Per-server estimates, and who runs a server.

`summarize` reduces a server's exchanges to an `Estimate`; `operator` names
the organisation behind a host name, which decides voting (one vote per
operator) and leap smearing (decided per operator).
"""
from __future__ import annotations

import ipaddress
import math
import statistics
from dataclasses import dataclass
from fractions import Fraction

from .exchange import SCHEMA, Sample

# Leap-smearing operators disagree with UTC by design around a leap second; every host they run smears.
SMEARED_OPERATORS = {"google.com", "android.com", "facebook.com", "aws.com"}
ADDRESS_OPERATOR = "address:"   # prefix of the operator of a server given as an address literal: it never votes

_THREE_LABEL = {"co.uk", "ac.uk", "gov.uk", "com.au", "edu.au", "gc.ca"}

# Added once to each causal endpoint, on top of the advertised root distance. It covers reading the
# counter (a reading is the tick before the instant; a tick is under 1 us for a counter of 1.1 MHz
# or more, 0.1 us on the recorded host), the whole-nanosecond conversions, and the packet's
# truncated fraction (about 1 ns). The frequency is checked from the manifest (`evidence`), not here.
QUANT_NS = 1_000
MIN_QPC_HZ = 1_100_000   # below this a tick is not covered by QUANT_NS


def allowance_ns(root_delay_s: float, root_disp_s: float) -> int:
    """What one causal endpoint is moved outward by, in whole ns: the advertised root distance
    (root delay / 2 + root dispersion, taken exactly and rounded up) plus QUANT_NS. Counted once
    per endpoint. A server is "right" when its stamps are within its root distance of UTC."""
    exact = Fraction(root_delay_s) / 2 + Fraction(root_disp_s)
    return math.ceil(exact * 10**9) + QUANT_NS


def endpoint(ip: str) -> str:
    """The canonical spelling of a resolved address, or "" when `ip` is not an address."""
    try:
        return str(ipaddress.ip_address(ip.strip()))
    except (ValueError, AttributeError):
        return ""


def host_key(name: str) -> str:
    """Canonical host spelling: lower case, surrounding space and one trailing dot removed."""
    name = name.strip().lower()
    return name[:-1] if name.endswith(".") else name


def _address_literal(key: str) -> str | None:
    """The canonical address when `key` is an IPv4 or IPv6 literal (IPv6 with or without brackets)."""
    core = key[1:-1] if key.startswith("[") and key.endswith("]") else key
    try:
        return str(ipaddress.ip_address(core))
    except ValueError:
        return None


def operator(server: str) -> str:
    """Who runs the server, approximated by its last two DNS labels (three under a second-level
    registry). A server given as an address literal has operator `address:<literal>`: nothing
    says who runs it, so it never votes, though it is still recorded and reported."""
    key = host_key(server)
    literal = _address_literal(key)
    if literal is not None:
        return ADDRESS_OPERATOR + literal
    labels = key.split(".")
    n = 3 if ".".join(labels[-2:]) in _THREE_LABEL else 2
    return ".".join(labels[-n:])


def smeared(server: str) -> bool:
    """True for every host of a leap-smearing operator."""
    return operator(server) in SMEARED_OPERATORS


@dataclass
class Estimate:
    """One server's best evidence from a run: its minimum-delay exchange."""
    server: str
    stratum: int
    smeared: bool
    n: int
    offset_s: float       # midpoint at minimum delay
    half_width_s: float   # v2: ((t4 - t1) - (t3 - t2))/2 + root distance, wall pair; v1 (legacy_width): delay/2 + root distance
    delay_min_s: float = 0.0
    delay_med_s: float = 0.0
    offset_spread_s: float = 0.0  # p95 - p5 of all midpoints: what "intermittent" looks like
    slope: float = 0.0            # d(offset)/d(delay): +0.5 uplink jitter, -0.5 downlink
    x_ns: int = 0                 # QPC instant of the selected exchange (v2 only, else 0)
    o_ns: int = 0                 # server UTC minus QPC at that instant (v2 only, else 0)
    half_width_qpc_s: float = 0.0  # the same width from the QPC pair q1, q4
    legacy_width: bool = False     # schema v1: width is delay/2 + root distance as recorded
    # The causal interval's two ends, each with the counter instant it was observed at (v2 only):
    #   UTC - QPC >= lower_ns at q_lower_ns (= t3 - q4 - allowance, at q4)
    #   UTC - QPC <= upper_ns at q_upper_ns (= t2 - q1 + allowance, at q1)
    # None for an estimate stated directly at x_ns (o_ns +/- half_width_qpc_s, both ends at x_ns).
    lower_ns: int | None = None
    upper_ns: int | None = None
    q_lower_ns: int = 0
    q_upper_ns: int = 0
    address: str = ""              # canonical resolved endpoint of the selected exchange ("" unknown)
    independent: bool = True       # False: `sources` found this server is not an independent source; it never votes

    @property
    def lo(self) -> float:
        return self.offset_s - self.half_width_s

    @property
    def hi(self) -> float:
        return self.offset_s + self.half_width_s


def usable(samples: list[Sample]) -> list[Sample]:
    """The exchanges `summarize` considers. A v2 exchange whose wall pair is shorter than the
    server's processing time saw the system clock step backwards; it supports no system-clock
    interval, so it counts as failed."""
    return [s for s in samples if s.ok and not (s.schema == SCHEMA and (s.t4_ns - s.t1_ns) < (s.t3_ns - s.t2_ns))]


def _selection_key(s: Sample) -> tuple[int | float, int, int, str]:
    """Smallest measured delay, earliest send, then the unique remaining slot fields.

    A run has one schema. QPC delays have exact integer timestamps and v1 only a recorded float.
    """
    if s.schema == SCHEMA:
        return (s.q4_ns - s.q1_ns) - (s.t3_ns - s.t2_ns), s.q1_ns, s.round, s.iface
    return s.delay_s, s.t1_ns, s.round, s.iface


def selected(samples: list[Sample], min_good: int = 3) -> Sample | None:
    """The exchange `summarize` selects, or None when it would decline."""
    good = usable(samples)
    return min(good, key=_selection_key) if len(good) >= min_good else None


def summarize(server: str, samples: list[Sample], min_good: int = 3) -> Estimate | None:
    good = usable(samples)
    if len(good) < min_good:
        return None
    best = min(good, key=_selection_key)
    offs = sorted(s.offset_s for s in good)
    delays = [s.delay_s for s in good]

    def p(q: float) -> float:
        return offs[min(len(offs) - 1, int(q * len(offs)))]
    try:
        slope = statistics.linear_regression(delays, [s.offset_s for s in good]).slope
    except statistics.StatisticsError:
        slope = float("nan")
    root_distance = best.root_delay_s / 2 + best.root_disp_s
    x = o = 0
    lower = upper = None
    if best.schema == SCHEMA:
        allowance = allowance_ns(best.root_delay_s, best.root_disp_s)
        lower = best.t3_ns - best.q4_ns - allowance     # holds at q4: the reply left the server no earlier than t3
        upper = best.t2_ns - best.q1_ns + allowance     # holds at q1: the request reached the server no later than t2
        x = (best.q1_ns + best.q4_ns) // 2
        o = (best.t2_ns + best.t3_ns) // 2 - x
        # One clock pair per interval: each width comes from the same readings as its ends.
        proc = best.t3_ns - best.t2_ns
        half = ((best.t4_ns - best.t1_ns) - proc) / 2e9 + root_distance
        half_qpc = ((best.q4_ns - best.q1_ns) - proc) / 2e9 + root_distance
        legacy = False
    else:
        half = half_qpc = best.delay_s / 2 + root_distance
        legacy = True
    return Estimate(server, best.stratum, smeared(server), len(good), best.offset_s,
                    half, best.delay_s, statistics.median(delays), p(0.95) - p(0.05), slope, x, o,
                    half_qpc, legacy, lower_ns=lower, upper_ns=upper,
                    q_lower_ns=best.q4_ns if lower is not None else 0,
                    q_upper_ns=best.q1_ns if upper is not None else 0, address=endpoint(best.ip))
