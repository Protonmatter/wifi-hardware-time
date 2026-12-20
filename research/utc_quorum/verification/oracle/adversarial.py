"""Hand-built adversarial cases, each with exact physics. Run from the code directory."""
import os
import math
import sys
from fractions import Fraction as F
from pathlib import Path

CODE = Path(os.environ["WHT_CODE"]) if "WHT_CODE" in os.environ else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from utc_quorum.exchange import Sample       # noqa: E402
from utc_quorum.windows import evaluate      # noqa: E402
import sim                                   # noqa: E402

G = 10**9


class World:
    def __init__(self, hz=10_000_000, rate=F(0), c0=F(5 * 10**13), d0=F(1_797_000_000 * G) + F(1, 3)):
        self.hz, self.rate, self.c0, self.d0 = hz, rate, c0, d0
        self.honest = {}

    def truth(self, c):
        return self.d0 + self.rate * (F(c) - self.c0)

    def utc(self, c):
        return F(c) + self.truth(c)

    def ex(self, server, ip, rnd, cq1, *, d_up=F(10**6), dwell=F(0), d_down=F(10**6), e2=F(0), e3=F(0),
           bias=F(0), kd=0, kp=0, stratum=1, cq4=None, t4_override=None):
        """Exact exchange. cq1/cq4 are the continuous counter instants of the reads; the request
        leaves at cq1, the reply arrives at cq1 + d_up + dwell + d_down (= cq4 unless given)."""
        cq1 = F(cq1)
        c_in = cq1 + d_up
        c_out = c_in + dwell
        c_arr = c_out + d_down
        cq4 = c_arr if cq4 is None else F(cq4)
        assert cq4 >= c_arr
        t2s = self.utc(c_in) + bias + e2
        t3s = self.utc(c_out) + bias + e3
        t2, t3 = sim.ntp_wire(t2s), sim.ntp_wire(t3s)
        q1, q4 = sim.qns(cq1, self.hz), sim.qns(cq4, self.hz)
        t1 = math.floor(self.utc(cq1)) // 100 * 100
        t4 = math.floor(self.utc(cq4)) // 100 * 100 + 100 if t4_override is None else t4_override
        rd = (F(kd, 65536) / 2 + F(kp, 65536)) * G
        self.honest[(server, rnd)] = bias == 0 and abs(e2) <= rd and abs(e3) <= rd
        return Sample(server=server, ip=ip, round=rnd, t1_ns=t1, ok=True, t4_ns=t4, q1_ns=q1, q4_ns=q4,
                      t2_ns=t2, t3_ns=t3, stratum=stratum, root_delay_s=kd / 65536, root_disp_s=kp / 65536,
                      offset_s=((t2 - t1) + (t3 - t4)) / 2e9, delay_s=((q4 - q1) - (t3 - t2)) / 1e9)


def report_window(w, samples, window_s=60.0, label=""):
    results, _ = evaluate(samples, window_s)
    orc = sim.oracle_windows([vars(s) for s in samples], window_s)
    if not results:
        raise SystemExit(f"{label}: no complete window")
    for r, o in zip(results, orc, strict=True):
        truth = w.truth(r.x_ns)
        if not r.formed or (r.bound_lo_ns, r.bound_hi_ns) != o["region"]:
            raise SystemExit(f"{label}: missing or incorrect bound")
        correct = sum(w.honest[(s, row["round"])] for _, _, s, row in o["reps"])
        if w.hz >= 1_100_000 and correct * 2 > len(o["reps"]) and not r.bound_lo_ns <= truth <= r.bound_hi_ns:
            raise SystemExit(f"{label}: conditional containment violated")
        print(f"{label} window {r.index}: formed={r.formed} bound=[{r.bound_lo_ns}, {r.bound_hi_ns}] "
              f"oracle={o['region']} truth={float(truth):.3f}")
        if r.formed:
            print(f"   truth - lo = {float(truth - r.bound_lo_ns):.3f} ns, hi - truth = {float(r.bound_hi_ns - truth):.3f} ns,"
                  f" voters={r.bound_voters}")
        for lo, hi, s, row in o["reps"]:
            print(f"   rep {s:14} [{lo}, {hi}] honest={w.honest[(s, row['round'])]} "
                  f"truth-lo={float(truth - lo):.3f} hi-truth={float(hi - truth):.3f}")
    return results, orc


def case_mixed_operator():
    """Every operator has a correct host; 3 of 5 hosts are correct; 2 of 3 operators' NARROWEST
    host is wrong. Is the truth in the bound?"""
    w = World()
    rows = []
    hosts = [("a.op0.net", "10.0.0.1", 0, 3000),        # honest, wide (~46 ms root disp)
             ("a.op1.net", "10.0.0.2", 0, 3000),        # honest, wide
             ("b.op1.net", "10.0.0.3", 0, 0),           # wrong by +5 ms, narrow
             ("a.op2.net", "10.0.0.4", 0, 3000),        # honest, wide
             ("b.op2.net", "10.0.0.5", 0, 0)]           # wrong by +5 ms, narrow
    for rnd in range(4):
        for j, (name, ip, kd, kp) in enumerate(hosts):
            bias = F(5 * 10**6) if name.startswith("b.") else F(0)
            rows.append(w.ex(name, ip, rnd, w.c0 + rnd * 10 * G + j * 10**8, bias=bias, kd=kd, kp=kp))
    # pad a final row so one complete 60 s window exists
    rows.append(w.ex("a.op0.net", "10.0.0.1", 9, w.c0 + 61 * G, kp=3000))
    print("== mixed operator ==")
    report_window(w, rows, label="mixed")


def case_low_hz(hz):
    """Honest servers with zero root distance, reply arriving just before a tick, server transmit
    at that arrival. The lower end then relies on QUANT_NS covering a whole tick."""
    w = World(hz=hz, rate=F(-100, 10**6), d0=F(1_797_000_000 * G))
    tick = F(G, hz)
    rows = []
    names = [("a.op0.net", "10.0.0.1"), ("a.op1.net", "10.0.0.2"), ("a.op2.net", "10.0.0.3")]
    for rnd in range(4):
        for j, (name, ip) in enumerate(names):
            cq1 = w.c0 + rnd * 10 * G + j * 10**8
            c_arr_target = math.floor((cq1 + 2 * 10**6) / tick + 1) * tick - F(1, 10**6)
            # server transmits at arrival (d_down = 0), stamps exact UTC, so t3 = UTC(c_arr)
            # truncation of t3 only helps the lower end; choose d0 so UTC(c_arr) is on an NTP boundary? not needed
            d_up = c_arr_target - cq1
            rows.append(w.ex(name, ip, rnd, cq1, d_up=d_up, dwell=F(0), d_down=F(0)))
    rows.append(w.ex("a.op0.net", "10.0.0.1", 9, w.c0 + 61 * G))
    print(f"== low counter frequency {hz} Hz ==")
    report_window(w, rows, label=f"hz={hz}")


def case_tie():
    """Two hosts of one operator with identical conservative widths at different positions:
    the tie must go to the host_key-first name regardless of input order or case."""
    w = World(d0=F(1_797_000_000 * G))
    out = []
    for order in (0, 1):
        rows = []
        hosts = [("B.op0.net", "10.0.0.1", F(0)), ("a.op0.net", "10.0.0.2", F(2000)),
                 ("a.op1.net", "10.0.0.3", F(0)), ("a.op2.net", "10.0.0.4", F(0))]
        if order:
            hosts.reverse()
        for rnd in range(4):
            for j, (name, ip, shift) in enumerate(hosts):
                # identical exchange geometry for B.op0 and a.op0, a.op0 shifted by 2000 ns in t2/t3 (bias, within
                # nothing: it is just a different position with the same width)
                slot = {"B.op0.net": 0, "a.op0.net": 0, "a.op1.net": 1, "a.op2.net": 2}[name]
                rows.append(w.ex(name, ip, rnd, w.c0 + rnd * 10 * G + slot * 10**8, bias=shift))
        rows.append(w.ex("a.op1.net", "10.0.0.3", 9, w.c0 + 61 * G))
        res, orc = report_window(w, rows, label=f"tie order {order}")
        out.append((res[0].bound_voters, res[0].bound_lo_ns, res[0].bound_hi_ns))
    print("== tie ==", out)
    if out[0] != out[1] or "a.op0.net" not in out[0][0]:
        raise SystemExit("operator tie changed the result")


def case_clock_step():
    """Same QPC and server data; only t4 differs in one exchange (system clock stepped back).
    Docstring: stepping the system clock cannot change the bound."""
    res = []
    for step in (False, True):
        w = World()
        rows = []
        names = [("a.op0.net", "10.0.0.1"), ("a.op1.net", "10.0.0.2"), ("a.op2.net", "10.0.0.3")]
        for rnd in range(4):
            for j, (name, ip) in enumerate(names):
                d_up = F(10**6) - (F(5 * 10**5) if (rnd == 1 and j == 0) else 0)   # rnd 1 op0: smallest delay
                kwargs = {}
                if step and rnd == 1 and j == 0:
                    kwargs["t4_override"] = 1   # wall clock read after a backward step
                rows.append(w.ex(name, ip, rnd, w.c0 + rnd * 10 * G + j * 10**8, d_up=d_up, **kwargs))
        rows.append(w.ex("a.op0.net", "10.0.0.1", 9, w.c0 + 61 * G))
        r, _ = evaluate(rows, 60.0)
        res.append((r[0].formed, r[0].bound_lo_ns, r[0].bound_hi_ns))
    print("== clock step changes bound? ==", res)


def case_ntp_truncation():
    """Largest loss of a stamp through NTP 32.32 truncation and from_ntp, in ns."""
    worst = F(0)
    unit = F(G, 2**32)
    base = F(1_797_000_000 * G)
    for k in range(1, 5000):
        s = base + k * unit * 7 + unit - F(1, 10**12) + F(k % 997)
        loss = s - sim.ntp_wire(s)
        worst = max(worst, loss)
    print("== NTP stamp loss: max", float(worst), "ns")
    if worst >= 1 + unit:
        raise SystemExit("timestamp conversion loss exceeded the two truncations")


if __name__ == "__main__":
    case_mixed_operator()
    case_low_hz(1_100_000)
    case_low_hz(999_999)
    case_low_hz(32_768)
    case_tie()
    case_clock_step()
    case_ntp_truncation()
