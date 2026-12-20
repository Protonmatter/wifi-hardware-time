"""Check each exit and saved verdict from analyze.main in a temporary directory."""
import os
import contextlib
from functools import partial
import hashlib
import io
import json
import math
import random
import sys
import tempfile
from datetime import datetime, timezone
from fractions import Fraction as F
from pathlib import Path
from unittest import mock

WORK = Path(__file__).resolve().parent
CODE = Path(os.environ["WHT_CODE"]) if "WHT_CODE" in os.environ else Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(WORK))

import analyze                 # noqa: E402
import sim                     # noqa: E402

G = 10**9
V2 = "wht/ntp-exchange-v2"
QPC_PROFILE = {
    "declared_utc": "2026-12-16T22:48:44Z", "timescale": "qpc", "skip_acquiring": False,
    "criteria": {"quorum_coverage_min": 0.995, "span_under_1ms_min": 0.95, "span_max_ms": 2.0,
                 "voter_bias_range_max_ms": 0.5},
}
EXPECTED = {
    "complete": 0, "nocomp": 3, "nocond": 3, "condhole": 3, "noman": 3, "nohz": 3,
    "lowhz": 3, "short": 3, "early": 2, "badsha": 2, "w30": 3, "dup": 2, "few": 3,
    "fail": 1, "rowcount": 2, "swapcond": 2, "campaign": 0, "builtin": 2, "v1": 0, "v1c": 3,
}


def make_rows(seed=1, windows=36, period=10.0, asym_ns=0, v1=False):
    rng = random.Random(seed)
    hz = 10_000_000
    start_utc = int(datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc).timestamp()) * G
    c0 = F(3 * 10**13)
    rate = F(2, 10**6)

    def utc(c):
        return F(start_utc) + (c - c0) * (1 + rate)

    servers = [("time.op0.net", "10.0.0.1"), ("time.op1.org", "10.0.0.2"), ("ntp.op2.edu", "10.0.0.3"),
               ("clock.op3.net", "10.0.0.4"), ("a.op4.org", "10.0.0.5")]
    rounds = int(windows * 60 / period) + 3
    rows = []
    for rnd in range(rounds):
        for j, (name, ip) in enumerate(servers):
            cq1 = c0 + F(rnd) * F(period) * G + j * 10**8 + rng.randint(0, 10**6)
            up = F(10**6 + rng.randint(0, 50_000) + (asym_ns if j == 0 else 0))
            down = F(10**6 + rng.randint(0, 50_000))
            dwell = F(rng.randint(10_000, 40_000))
            c_in, c_out = cq1 + up, cq1 + up + dwell
            c4 = c_out + down
            t2, t3 = sim.ntp_wire(utc(c_in)), sim.ntp_wire(utc(c_out))
            q1, q4 = sim.qns(cq1, hz), sim.qns(c4, hz)
            t1 = math.floor(utc(cq1)) // 100 * 100
            t4 = math.floor(utc(c4)) // 100 * 100
            kd, kp = 300, 200
            row = dict(server=name, ip=ip, round=rnd, t1_ns=t1, ok=True, t4_ns=t4, q1_ns=q1, q4_ns=q4,
                       t2_ns=t2, t3_ns=t3, stratum=1, leap=0, refid="GPS", root_delay_s=kd / 65536,
                       root_disp_s=kp / 65536, wq1_ns=200, wq4_ns=200,
                       offset_s=((t2 - t1) + (t3 - t4)) / 2e9, delay_s=((q4 - q1) - (t3 - t2)) / 1e9)
            if v1:
                row = dict(server=name, ip=ip, round=rnd, t1_ns=t1, ok=True, stratum=1, leap=0,
                           root_delay_s=kd / 65536, root_disp_s=kp / 65536,
                           offset_s=row["offset_s"], delay_s=row["delay_s"])
            else:
                row["schema"] = V2
            rows.append(row)
    rows.sort(key=lambda r: (r.get("q1_ns", r["t1_ns"]), r["round"]))
    return rows, servers, rounds, start_utc, c0


def _write_run(base, tag, rows, servers, rounds, start_utc, *, manifest=True, completion=True, conditions=True,
              hz=10_000_000, manifest_rounds=None, completion_rounds=None, bad_sha=False, cond_hole=False):
    d = base / tag
    d.mkdir(parents=True)
    run = d / "run.jsonl"
    run.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    if manifest:
        # revision 2.3: a manifest names its schema and its run, and the run is the file's own name
        m = dict(schema="wht/ntp-run-manifest-v1", run_id=run.stem,
                 servers=[dict(server=s, ip=ip) for s, ip in servers], rounds=manifest_rounds or rounds,
                 period_s=10.0, started_utc=datetime.fromtimestamp(start_utc // G, timezone.utc)
                 .strftime("%Y-%m-%dT%H:%M:%SZ"), capture_contract=3)
        if hz is not None:
            m["qpc_hz"] = hz
        if tag == "campaign":
            digest = hashlib.sha256(json.dumps(QPC_PROFILE, separators=(",", ":"), sort_keys=True).encode()).hexdigest()
            m["profile"] = dict(id="test/qpc-v1", sha256=digest)
        (d / "run.manifest.json").write_text(json.dumps(m), encoding="utf-8")
    if conditions:
        qs = [r["q1_ns"] for r in rows if "q1_ns" in r] or [r["t1_ns"] for r in rows]
        lo, hi = min(qs) - 10 * G, max(qs) + 70 * G
        snaps, q = [], lo
        while q <= hi:
            hole = cond_hole and (lo + 600 * G) < q < (lo + 900 * G)
            if not hole:
                snaps.append(dict(q_ns=q, t_ns=q, state="connected", link_id="abcdef123456", band="5 GHz", channel=36))
            q += 60 * G
        (d / "run.conditions.jsonl").write_text("".join(json.dumps(s) + "\n" for s in snaps), encoding="utf-8")
    if completion:
        sha = hashlib.sha256(run.read_bytes()).hexdigest()
        # revision 2.3: the record is compared field by field, so it names the run and the conditions bytes
        cond_path = d / "run.conditions.jsonl"
        cond_sha = hashlib.sha256(cond_path.read_bytes()).hexdigest() if cond_path.exists() else None
        c = dict(schema="wht/ntp-run-complete-v1", run_id=run.stem, rounds_completed=completion_rounds or rounds,
                 rows=len(rows), run_sha256=("0" * 64 if bad_sha else sha), conditions_sha256=cond_sha)
        if manifest:
            c["manifest_sha256"] = hashlib.sha256((d / "run.manifest.json").read_bytes()).hexdigest()
        (d / "run.complete.json").write_text(json.dumps(c), encoding="utf-8")
    return run


def run_cli(run, *extra, profile="test/qpc-v1", patch=True):
    out, err = io.StringIO(), io.StringIO()
    res_dir = run.parent / "results"
    argv = [str(run), "--profile", profile, *extra]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if patch:
            with mock.patch.dict(analyze.PROFILES, {"test/qpc-v1": QPC_PROFILE}):
                code = analyze.main(argv, results_dir=res_dir)
        else:
            code = analyze.main(argv, results_dir=res_dir)
    text = out.getvalue() + err.getvalue()
    tag = run.parent.name
    files = list(res_dir.glob("*.json"))
    if code != EXPECTED[tag] or len(files) != int(code != 2):
        raise SystemExit(f"{tag}: expected {EXPECTED[tag]}, got {code} with {len(files)} results")
    if files:
        result = json.loads(files[0].read_bytes())
        expected = "none" if code else "legacy replay" if tag == "v1" else "campaign"
        if (result["outcome"], result["qualification"], result["campaign_pass"]) != (
                code, expected, tag == "campaign"):
            raise SystemExit(f"{tag}: inconsistent saved verdict")
    qual = [line for line in text.splitlines() if line.startswith("qualification") or "error" in line.lower()]
    return code, qual, text


def run_cases(base):
    write_run = partial(_write_run, base)
    rows, servers, rounds, start, c0 = make_rows()
    cases = []
    cases.append(("complete evidence", write_run("complete", rows, servers, rounds, start), (), True))
    cases.append(("no completion record", write_run("nocomp", rows, servers, rounds, start, completion=False), (), True))
    cases.append(("no conditions file", write_run("nocond", rows, servers, rounds, start, conditions=False), (), True))
    cases.append(("conditions hole (no link evidence for some windows)",
                  write_run("condhole", rows, servers, rounds, start, cond_hole=True), (), True))
    cases.append(("no manifest", write_run("noman", rows, servers, rounds, start, manifest=False), (), True))
    cases.append(("manifest without qpc_hz", write_run("nohz", rows, servers, rounds, start, hz=None), (), True))
    cases.append(("manifest qpc_hz below 1.1 MHz", write_run("lowhz", rows, servers, rounds, start, hz=1_000_000), (), True))
    cases.append(("run short of declared rounds", write_run("short", rows, servers, rounds, start,
                                                            manifest_rounds=rounds + 5, completion_rounds=rounds + 5), (), True))
    cases.append(("capture closed early", write_run("early", rows, servers, rounds, start, completion_rounds=rounds - 1), (), True))
    cases.append(("completion names other bytes", write_run("badsha", rows, servers, rounds, start, bad_sha=True), (), True))
    cases.append(("window 30 s (exploratory)", write_run("w30", rows, servers, rounds, start), ("--window", "30"), True))
    dup = rows + [dict(rows[-1])]
    cases.append(("duplicate row (defect)", write_run("dup", dup, servers, rounds, start), (), True))
    short_rows = [r for r in rows if r["round"] < 100]
    cases.append(("fewer than 30 windows", write_run("few", short_rows, servers, 100, start), (), True))
    bad_rows, *_ = make_rows(asym_ns=6 * 10**6)
    cases.append(("criterion FAIL (6 ms asymmetry on one host)", write_run("fail", bad_rows, servers, rounds, start), (), True))
    cases.append(("record edited after the capture: row count", write_run("rowcount", rows, servers, rounds, start), (), True))
    rec = base / "rowcount" / "run.complete.json"
    rec.write_text(json.dumps(dict(json.loads(rec.read_text(encoding="utf-8")), rows=1)), encoding="utf-8")
    cases.append(("conditions replaced after the capture", write_run("swapcond", rows, servers, rounds, start), (), True))
    with (base / "swapcond" / "run.conditions.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n")
    cases.append(("complete evidence, judged with --campaign", write_run("campaign", rows, servers, rounds, start), ("--campaign",), True))
    cases.append(("built-in profile on a v2 run", write_run("builtin", rows, servers, rounds, start), (), False))
    v1rows, *_ = make_rows(v1=True)
    cases.append(("schema v1, no manifest, built-in profile", write_run("v1", v1rows, servers, rounds, start,
                                                                       manifest=False, completion=False, conditions=False), (), False))
    cases.append(("schema v1 with --campaign", write_run("v1c", v1rows, servers, rounds, start, manifest=False,
                                                         completion=False, conditions=False), ("--campaign",), False))
    if sorted(run.parent.name for _, run, _, _ in cases) != sorted(EXPECTED):
        raise SystemExit("case list differs from the expected outcomes")
    for label, run, extra, patch in cases:
        prof = "test/qpc-v1" if patch else "wht/utc-quorum-acceptance-v1"
        code, qual, text = run_cli(run, *extra, profile=prof, patch=patch)
        print(f"[{code}] {label}")
        for line in qual[:3]:
            print("      ", line[:300])
        if label == "complete evidence":
            print("\n".join("       | " + line for line in text.splitlines()[:12]))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run_cases(Path(temp))
