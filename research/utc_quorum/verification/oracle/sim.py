"""Independent synthetic-run generator and brute-force oracle for utc_quorum's QPC bound.

Nothing here imports the package's arithmetic: only the Sample dataclass is used to hand rows
to `windows.evaluate`. All physics is exact (Fractions of a ns).
"""
from __future__ import annotations

import ipaddress
import itertools
import math
import random
from dataclasses import dataclass, field
from fractions import Fraction as F

NTP_DELTA = 2_208_988_800
GIGA = 10**9
SMEARED = {"google.com", "android.com", "facebook.com", "aws.com"}
THREE = {"co.uk", "ac.uk", "gov.uk", "com.au", "edu.au", "gc.ca"}


# ---------------------------------------------------------------- quantisers (own code)
def qns(c: F, hz: int) -> int:
    """Counter reading in ns for continuous counter instant c (ns): tick floor, then ns floor."""
    ticks = math.floor(c * hz / GIGA)
    return ticks * GIGA // hz


def ntp_wire(stamp_ns: F) -> int:
    """A server stamp (exact UTC ns since 1970) truncated to NTP 32.32 and decoded to ns."""
    s = stamp_ns / GIGA
    sec = math.floor(s)
    frac = math.floor((s - sec) * 2**32)
    sec += NTP_DELTA
    return (sec - NTP_DELTA) * GIGA + ((frac * GIGA) >> 32)


# ---------------------------------------------------------------- naming (own code)
def host_key(name: str) -> str:
    name = name.strip().lower()
    return name[:-1] if name.endswith(".") else name


def is_literal(key: str) -> bool:
    core = key[1:-1] if key.startswith("[") and key.endswith("]") else key
    try:
        ipaddress.ip_address(core)
        return True
    except ValueError:
        return False


def op_of(server: str) -> str:
    key = host_key(server)
    if is_literal(key):
        return "address:" + key
    labels = key.split(".")
    n = 3 if ".".join(labels[-2:]) in THREE else 2
    return ".".join(labels[-n:])


# ---------------------------------------------------------------- generator
@dataclass
class ServerSpec:
    name: str
    ip: str
    stratum: int
    honest: bool
    bias_ns: F = F(0)
    up_ns: F = F(0)
    down_ns: F = F(0)
    k_delay: int = 0
    k_disp: int = 0
    stamp_mode: str = "random"
    dwell_mode: str = "random"
    intermittent: float = 0.0     # chance an honest server is wrong on one exchange

    def rd_ns(self) -> F:
        return (F(self.k_delay, 65536) / 2 + F(self.k_disp, 65536)) * GIGA


@dataclass
class Run:
    hz: int
    rate: F
    c0: F
    d0: F
    servers: list
    window_s: float
    rows: list = field(default_factory=list)       # dicts, Sample kwargs
    honest_ex: dict = field(default_factory=dict)  # (server, round) -> bool
    meta: dict = field(default_factory=dict)

    def truth(self, c) -> F:
        """UTC - counter at continuous counter instant c."""
        return self.d0 + self.rate * (F(c) - self.c0)

    def utc(self, c: F) -> F:
        return c + self.truth(c)


def rand_frac(rng, lo, hi) -> F:
    """Uniform-ish exact value in [lo, hi] with odd sub-ns part."""
    return F(lo) + (F(hi) - F(lo)) * F(rng.randint(0, 10**9), 10**9)


RATE_CHOICES = [F(100, 10**6), F(-100, 10**6), F(99, 10**6), F(-99, 10**6), F(0)]
HZ_CHOICES = [10_000_000, 24_000_000, 3_579_545, 1_100_000, 1_193_182, 14_318_180, 2_929_687, 19_200_000]


def make_run(seed: int, mode: str = "random") -> Run:
    rng = random.Random(seed)
    hz = rng.choice(HZ_CHOICES)
    if rng.random() < 0.6:
        rate = rng.choice(RATE_CHOICES)
    else:
        rate = F(rng.randint(-10**6, 10**6), 10**10)
    c0 = F(rng.randint(10**12, 10**15)) + F(rng.randint(1, 999), 1000)
    d0 = F(1_797_000_000 * GIGA + rng.randint(0, 10**15)) + F(rng.randint(1, 999), 997)
    window_s = rng.choice([60.0, 60.0, 60.0, 30.0, 45.5, 90.0, 17.3])
    if mode in ("three", "edge", "drag"):
        window_s = rng.choice([60.0, 30.0])

    n_ops = {"three": 3}.get(mode, rng.randint(3, 7))
    max_wrong = (n_ops - 1) // 2
    n_wrong = rng.randint(0, max_wrong)
    if mode in ("drag", "three"):
        n_wrong = max_wrong
    tlds = ["net", "org", "co.uk", "edu", "gc.ca"]
    ops = []
    for k in range(n_ops):
        tld = rng.choice(tlds)
        ops.append(f"op{k}.{tld}")
    wrong_ops = set(rng.sample(range(n_ops), n_wrong))
    servers = []
    ipn = 1
    drag_sign = rng.choice([-1, 1])
    for k, op in enumerate(ops):
        per = rng.choice([1, 1, 2, 3])
        for j in range(per):
            name = f"h{j}.{op}"
            if rng.random() < 0.05:
                name = name.upper() + "."          # case / trailing-dot spelling
            k_delay = rng.choice([0, 1, rng.randint(0, 300), rng.randint(0, 3000)])
            k_disp = rng.choice([0, 1, rng.randint(0, 300), rng.randint(0, 2000)])
            sp = ServerSpec(name=name, ip=f"10.{ipn // 250}.{ipn % 250}.{rng.randint(1, 250)}",
                            stratum=rng.choice([1, 1, 2]), honest=k not in wrong_ops,
                            k_delay=k_delay, k_disp=k_disp)
            ipn += 1
            sp.up_ns = rand_frac(rng, 200_000, rng.choice([2_000_000, 40_000_000]))
            sp.down_ns = rand_frac(rng, 200_000, rng.choice([2_000_000, 40_000_000]))
            sp.stamp_mode = rng.choice(["random", "extreme", "extreme", "zero"])
            sp.dwell_mode = rng.choice(["zero", "small", "big", "huge"])
            if not sp.honest:
                rd = sp.rd_ns()
                extra = rng.choice([F(1), F(1000), F(1001), F(2500), rand_frac(rng, 1, 10**6),
                                    rand_frac(rng, 10**6, 10**8)])
                sign = drag_sign if mode == "drag" else rng.choice([-1, 1])
                sp.bias_ns = sign * (rd + extra)
            elif rng.random() < 0.05:
                sp.intermittent = 0.3
            servers.append(sp)
    # non-voting extras sometimes
    if rng.random() < 0.3:
        servers.append(ServerSpec(name="time.google.com", ip="10.250.0.1", stratum=1, honest=False,
                                  bias_ns=F(rng.choice([-1, 1]) * 10**8), up_ns=F(1_000_000), down_ns=F(1_000_000)))
    if rng.random() < 0.2:
        servers.append(ServerSpec(name="s3.deep.org", ip="10.250.0.2", stratum=3, honest=False,
                                  bias_ns=F(5 * 10**7), up_ns=F(900_000), down_ns=F(800_000)))
    if rng.random() < 0.2:
        servers.append(ServerSpec(name="192.0.2.77", ip="192.0.2.77", stratum=1, honest=False,
                                  bias_ns=F(-7 * 10**7), up_ns=F(900_000), down_ns=F(800_000)))
    if rng.random() < 0.15:
        # alias: second name of an operator at the same address as its first host; must be excluded
        base = rng.choice([s for s in servers if not is_literal(host_key(s.name))])
        alias = ServerSpec(name="zz-alias." + op_of(base.name), ip=base.ip, stratum=1, honest=False,
                           bias_ns=F(3 * 10**8), up_ns=F(100_000), down_ns=F(100_000))
        servers.append(alias)

    run = Run(hz=hz, rate=rate, c0=c0, d0=d0, servers=servers, window_s=window_s, meta=dict(mode=mode, seed=seed))
    period = rng.choice([4.0, 5.0, 8.0, 10.0, 16.0])
    if mode == "many":
        period = 4.0
    n_windows = rng.randint(2, 6)
    n_rounds = int(n_windows * window_s / period) + 2
    spacing = F(rng.randint(20, 400)) * 10**6 / len(servers) if servers else F(0)
    c = c0 + rand_frac(rng, 0, 10**9)
    sys_off = rand_frac(rng, -5 * 10**8, 5 * 10**8)
    sys_rate = F(rng.randint(-50, 50), 10**6)
    for rnd in range(n_rounds):
        start = c + F(rnd) * F(period) * GIGA + rand_frac(rng, 0, 3 * 10**8)
        order = list(servers)
        for j, sp in enumerate(order):
            cq1 = start + j * spacing + rand_frac(rng, 0, 10**6)
            run.rows.append(exchange(run, rng, sp, rnd, cq1, sys_off, sys_rate, mode))
    run.rows.sort(key=lambda r: (r["q1_ns"], r["round"]))
    return run


def exchange(run: Run, rng, sp: ServerSpec, rnd: int, cq1: F, sys_off, sys_rate, mode) -> dict:
    hz = run.hz

    def sysclock(cc):
        return run.utc(cc) + sys_off + sys_rate * (cc - run.c0)

    wq1 = rng.randint(100, 3000)
    t1 = math.floor(sysclock(cq1 - wq1)) // 100 * 100
    q1 = qns(cq1, hz)
    base = dict(server=sp.name, ip=sp.ip, round=rnd, t1_ns=t1, q1_ns=q1, wq1_ns=q1 - qns(cq1 - wq1, hz))
    if rng.random() < 0.05:
        base.update(ok=False, error="timeout")
        return base
    extreme_q = rng.random() < 0.3
    tick = F(GIGA, hz)
    if extreme_q:
        cq1 = math.ceil(cq1 / tick) * tick          # q1 read exactly on a tick boundary
        q1 = qns(cq1, hz)
        base.update(q1_ns=q1, wq1_ns=q1 - qns(cq1 - wq1, hz))
    send_lat = F(0) if extreme_q else rand_frac(rng, 0, 100_000)
    c_send = cq1 + send_lat

    def jit():
        return F(0) if rng.random() < 0.3 else rand_frac(rng, 0, rng.choice([50_000, 2_000_000, 80_000_000]))

    d_up = (F(0) if extreme_q and rng.random() < 0.5 else sp.up_ns) + jit()
    d_down = (F(0) if extreme_q and rng.random() < 0.5 else sp.down_ns) + jit()
    if mode == "edge" and rng.random() < 0.2:
        d_up += F(rng.randint(5, 25)) * GIGA       # absurd path, straddles window edges
    c_srv_in = c_send + d_up
    dwell = {"zero": F(0), "small": rand_frac(rng, 0, 50_000), "big": rand_frac(rng, 0, 10**9),
             "huge": F(999_999_999) + F(1, 2), "random": rand_frac(rng, 0, 10**6)}[sp.dwell_mode]
    c_srv_out = c_srv_in + dwell
    c_arr = c_srv_out + d_down
    recv_lat = F(0) if extreme_q else rand_frac(rng, 0, 100_000)
    c_q4 = c_arr + recv_lat
    if extreme_q:
        # q4 read just before the next tick, so q4_ns sits as far below the instant as possible,
        # and the arrival (and, half the time, the server's transmit) exactly at that read
        ticks = math.floor(c_q4 * hz / GIGA) + 1
        c_q4 = ticks * tick - F(1, 10**6)
        if c_q4 < c_arr:
            c_q4 += tick
        c_arr = c_q4
        if rng.random() < 0.5:
            c_srv_out = c_arr
    q4 = qns(c_q4, hz)
    rd = sp.rd_ns()
    u2, u3 = run.utc(c_srv_in), run.utc(c_srv_out)

    def err():
        m = sp.stamp_mode
        if m == "zero":
            return F(0)
        if m == "extreme":
            return rng.choice([-rd, rd])
        return rd * F(rng.randint(-10**6, 10**6), 10**6)

    if sp.honest and not (sp.intermittent and rng.random() < sp.intermittent):
        # worst cases for each end: t2 early (upper end tight), t3 late (lower end tight)
        e2, e3 = err(), err()
        if sp.stamp_mode == "extreme" and rng.random() < 0.5:
            e2, e3 = -rd, rd
        honest = True
        t2s, t3s = u2 + e2, u3 + e3
    else:
        honest = False
        off = sp.bias_ns if sp.bias_ns else F(10**7)
        t2s, t3s = u2 + off + err(), u3 + off + err()
    t2, t3 = ntp_wire(t2s), ntp_wire(t3s)
    wq4 = rng.randint(100, 3000)
    t4 = math.floor(sysclock(c_q4 + wq4)) // 100 * 100
    if rng.random() < 0.02:
        t4 = t1 + (t3 - t2) - 1           # system clock stepped back during it: unusable
    run.honest_ex[(sp.name, rnd)] = honest
    row = dict(base, ok=True, t2_ns=t2, t3_ns=t3, t4_ns=t4, q4_ns=q4, stratum=sp.stratum, leap=0,
               root_delay_s=sp.k_delay / 65536, root_disp_s=sp.k_disp / 65536,
               wq4_ns=qns(c_q4 + wq4, hz) - q4)
    if t3 < t2 or (q4 - q1) < (t3 - t2) or t2 == 0:
        row.update(ok=False, error="rejected", t2_ns=0, t3_ns=0)
        run.honest_ex.pop((sp.name, rnd))
        return row
    row["offset_s"] = ((t2 - t1) + (t3 - t4)) / 2e9
    row["delay_s"] = ((q4 - q1) - (t3 - t2)) / 1e9
    return row


# ---------------------------------------------------------------- oracle
def exclusions(rows) -> set:
    cands = {r["server"] for r in rows if r["ok"] and 1 <= r.get("stratum", 0) <= 2}
    seen = {}
    for r in rows:
        if r["server"] in cands:
            try:
                a = str(ipaddress.ip_address(r["ip"].strip()))
            except ValueError:
                a = ""
            seen.setdefault(r["server"], set()).add(a)
    out = set()
    at = {}
    for s, addrs in seen.items():
        if "" in addrs or len(addrs) > 1:
            out.add(s)
        for a in addrs - {""}:
            at.setdefault(a, []).append(s)
    for names in at.values():
        if len({op_of(n) for n in names}) > 1:
            out.update(names)
        else:
            first = min(names, key=lambda n: (host_key(n), n))
            out.update(n for n in names if n != first)
    return out


def E_ns(rd_s: float, disp_s: float) -> int:
    return math.ceil((F(rd_s) / 2 + F(disp_s)) * GIGA) + 1000


def grow(dx: int) -> int:
    # ceil(|dx| * 100 / 1e6), via Fraction to stay independent of the package's integer trick
    return math.ceil(F(abs(dx) * 100, 10**6))


def oracle_windows(rows, window_s):
    """Yield dict per complete window: x_ns, reps [(lo, hi, server, row)], region (lo, hi) or None, pieces."""
    width = round(window_s * 1e9)
    first = min(r["q1_ns"] for r in rows)
    last = max(r["q1_ns"] for r in rows)
    n = (last - first) // width
    excl = exclusions(rows)
    wins = [[] for _ in range(n)]
    for r in rows:
        i = (r["q1_ns"] - first) // width
        if i < n:
            wins[i].append(r)
    out = []
    for i, w in enumerate(wins):
        x = first + i * width + width // 2
        per = {}
        for r in w:
            per.setdefault(r["server"], []).append(r)
        cands = []
        for s, rs in per.items():
            good = [r for r in rs if r["ok"] and (r["t4_ns"] - r["t1_ns"]) >= (r["t3_ns"] - r["t2_ns"])]
            if len(good) < 3:
                continue
            # Compare the difference of the two endpoint offsets. Break ties
            # chronologically, independent of the order of serialized rows.
            r = min(good, key=lambda a: (a["t2_ns"] - a["q1_ns"] - a["t3_ns"] + a["q4_ns"],
                                         a["q1_ns"], a["round"], a.get("iface", "")))
            op = op_of(s)
            if (s in excl or op in SMEARED or r["stratum"] > 2 or op.startswith("address:")):
                continue
            E = E_ns(r["root_delay_s"], r["root_disp_s"])
            lo = r["t3_ns"] - r["q4_ns"] - E - grow(x - r["q4_ns"])
            hi = r["t2_ns"] - r["q1_ns"] + E + grow(x - r["q1_ns"])
            cands.append((lo, hi, s, r))
        chosen = {}
        for lo, hi, s, r in sorted(cands, key=lambda c: (host_key(c[2]), c[2])):
            op = op_of(s)
            if op not in chosen or hi - lo < chosen[op][1] - chosen[op][0]:
                chosen[op] = (lo, hi, s, r)
        reps = list(chosen.values())
        region = None
        pieces = 0
        if len(reps) >= 3:
            m = len(reps) // 2 + 1
            segs = []
            for sub in itertools.combinations(reps, m):
                a = max(c[0] for c in sub)
                b = min(c[1] for c in sub)
                if a <= b:
                    segs.append((a, b))
            if segs:
                region = (min(a for a, _ in segs), max(b for _, b in segs))
                segs.sort()
                cur = None
                for a, b in segs:
                    if cur is None or a > cur[1]:
                        pieces += 1
                        cur = [a, b]
                    else:
                        cur[1] = max(cur[1], b)
        out.append(dict(index=i, x_ns=x, reps=reps, region=region, pieces=pieces))
    return out
