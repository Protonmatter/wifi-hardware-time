import tempfile, unittest
from pathlib import Path
from utc_quorum.pacing import Pacer, argument_problem, nist_refusal, reserve_run


class FakeTime:
    def __init__(self):
        self.now = 1000.0
    def clock(self):
        return self.now
    def sleep(self, s):
        self.now += s


class PacerTests(unittest.TestCase):
    def setUp(self):
        self.t = FakeTime()
        self.pacer = Pacer(4.0, clock=self.t.clock, sleep=self.t.sleep)

    def test_same_address_is_never_sent_to_twice_within_the_spacing(self):
        sends: dict[str, list[float]] = {"192.0.2.1": [], "192.0.2.2": []}
        for rnd in range(12):
            started = self.t.now
            order = list(sends) if rnd % 2 == 0 else list(reversed(list(sends)))
            for ip in order:
                self.pacer.wait(ip)
                self.pacer.sent(ip)
                sends[ip].append(self.t.now)
                self.t.sleep(0.05)
            self.t.sleep(max(0.0, 4.0 - (self.t.now - started)))
        for ip, times in sends.items():
            self.assertEqual(len(times), 12)
            gaps = [b - a for a, b in zip(times, times[1:])]
            self.assertGreaterEqual(min(gaps), 4.0, ip)

    def test_variable_delay_between_wait_and_send_cannot_shrink_the_gap(self):
        # a pre-wake sleep delays the send by 0.30 s on alternate rounds; the gap is measured between sends
        sent_at: list[float] = []
        for rnd in range(12):
            self.pacer.wait("192.0.2.1")
            self.t.sleep(0.30 if rnd % 2 == 0 else 0.0)
            self.pacer.sent("192.0.2.1")
            sent_at.append(self.t.now)
            self.t.sleep(1.0)
        gaps = [b - a for a, b in zip(sent_at, sent_at[1:])]
        self.assertGreaterEqual(min(gaps), 4.0 - 1e-9)

    def test_first_send_does_not_wait(self):
        start = self.t.now
        self.assertEqual(self.pacer.wait("192.0.2.1"), 0.0)
        self.assertEqual(self.t.now, start)

    def test_wait_returns_the_time_slept(self):
        self.pacer.wait("192.0.2.1")
        self.pacer.sent("192.0.2.1")
        self.t.sleep(1.5)
        self.assertAlmostEqual(self.pacer.wait("192.0.2.1"), 2.5)

    def test_other_addresses_do_not_delay_each_other(self):
        self.pacer.wait("192.0.2.1")
        self.pacer.sent("192.0.2.1")
        self.assertEqual(self.pacer.wait("192.0.2.2"), 0.0)

    def test_an_address_can_have_a_longer_spacing_and_never_a_shorter_one(self):
        pacer = Pacer(4.0, clock=self.t.clock, sleep=self.t.sleep)
        pacer.require("192.0.2.9", 256.0); pacer.require("192.0.2.9", 8.0); pacer.require("192.0.2.8", 1.0)
        self.assertEqual((pacer.spacing_for("192.0.2.9"), pacer.spacing_for("192.0.2.8"), pacer.spacing_for("192.0.2.1")),
                         (256.0, 4.0, 4.0))
        pacer.sent("192.0.2.9"); pacer.sent("192.0.2.8")
        self.assertAlmostEqual(pacer.wait("192.0.2.8"), 4.0)
        self.assertAlmostEqual(pacer.wait("192.0.2.9"), 252.0)


class ReserveRun(unittest.TestCase):
    def test_run_id_is_never_reused(self):
        with tempfile.TemporaryDirectory() as d:
            first = reserve_run(Path(d), "S")
            (Path(d) / "S.jsonl").write_text("precious\n", encoding="utf-8")
            second = reserve_run(Path(d), "S")
            third = reserve_run(Path(d), "S")
            self.assertEqual((first, second, third), ("S", "S-2", "S-3"))
            for name in ("S", "S-2", "S-3"):
                self.assertTrue((Path(d) / f"{name}.jsonl").exists())
            self.assertEqual((Path(d) / "S.jsonl").read_text(encoding="utf-8"), "precious\n")


class Arguments(unittest.TestCase):
    def test_bad_values_are_named_before_any_network_use(self):
        ok = dict(period=10.0, timeout=1.5, prewake_ms=0.0, rounds=14)
        self.assertIsNone(argument_problem(**ok))
        for key, bad in [("period", float("nan")), ("period", float("inf")), ("period", 0.0), ("period", -1.0),
                         ("timeout", float("nan")), ("timeout", 0.0), ("timeout", -2.0), ("timeout", float("inf")),
                         ("prewake_ms", float("nan")), ("prewake_ms", float("inf")), ("prewake_ms", -1.0),
                         ("rounds", 0), ("rounds", -3)]:
            problem = argument_problem(**{**ok, key: bad})
            self.assertIsNotNone(problem, (key, bad))
            self.assertIn(key.replace("_", "-"), problem)
            self.assertNotIn("\n", problem)

    def test_prewake_zero_means_off(self):
        self.assertIsNone(argument_problem(period=10.0, timeout=1.5, prewake_ms=0.0, rounds=1))


class NistRefusal(unittest.TestCase):
    # I6: the earlier note is now a refusal (spec decision D7)
    def test_nist_target_under_256_s_is_refused(self):
        text = ("refused: NIST asks clients to poll no faster than once per 256 s; "
                "time-a.nist.gov would be polled every 10 s (spec decision D7)")
        self.assertEqual(nist_refusal(["time.cloudflare.com", "time-a.nist.gov"], 10.0), text)

    def test_the_first_nist_name_is_named(self):
        got = nist_refusal(["time-a-b.nist.gov", "time-a.nist.gov"], 4.5)
        self.assertIn("time-a-b.nist.gov would be polled every 4.5 s", got)
        self.assertNotIn("\n", got)

    def test_no_refusal_for_other_operators_or_at_256_s(self):
        self.assertIsNone(nist_refusal(["time.cloudflare.com", "tick.usno.navy.mil"], 4.0))
        self.assertIsNone(nist_refusal(["time-a.nist.gov"], 256.0))
        self.assertIsNone(nist_refusal(["time-a.nist.gov"], 300.0))


if __name__ == "__main__":
    unittest.main()
