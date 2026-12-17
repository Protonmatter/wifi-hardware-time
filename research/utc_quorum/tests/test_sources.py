"""Second review, finding B: a vote must come from an independent destination.

Three host names that resolve to one address are one source, whatever their names say about who
runs them. Positive controls sit beside every refusal: the same run with distinct addresses votes.
"""
import dataclasses
import unittest

from tests.test_endpoint_bound import ADDRESS, S, MS, exchange
from utc_quorum.exchange import Sample
from utc_quorum.sources import MOVED, SHARED, UNKNOWN, exclusions
from utc_quorum.windows import evaluate


def row(server, ip, rnd=0):
    return Sample(server=server, ip=ip, round=rnd, t1_ns=10**18 + rnd, ok=True, stratum=1)


def run(hosts=("a.nist.gov", "b.navy.mil", "c.apple.com"), minutes=8):
    return [exchange(server, rnd, S + 10 * rnd * S + i * 300 * MS, (10 + 4 * i) * MS, ppm=20)
            for rnd in range(minutes * 6 + 1) for i, server in enumerate(hosts)]


def at(rows, **address):
    """The rows with the named servers moved to the given addresses (keys with _ for dots)."""
    table = {k.replace("_", "."): v for k, v in address.items()}
    return [dataclasses.replace(r, ip=table.get(r.server, r.ip)) for r in rows]


class Exclusions(unittest.TestCase):
    def test_distinct_addresses_are_all_independent(self):
        self.assertEqual(exclusions(run()), {})

    def test_one_address_under_three_operators_names_excludes_all_three(self):
        rows = [row("v0.test", "192.0.2.1"), row("v1.example", "192.0.2.1"), row("v2.invalid", "192.0.2.1")]
        self.assertEqual(exclusions(rows), {"v0.test": SHARED, "v1.example": SHARED, "v2.invalid": SHARED})

    def test_two_names_of_one_operator_at_one_address_count_once(self):
        rows = [row("time-b.nist.gov", "192.0.2.1"), row("time-a.nist.gov", "192.0.2.1"), row("b.navy.mil", "192.0.2.2")]
        self.assertEqual(exclusions(rows), {"time-b.nist.gov": "alias of time-a.nist.gov (same address, same operator)"})
        self.assertEqual(exclusions(rows[::-1]), exclusions(rows))          # the order of the rows does not matter

    def test_an_address_that_is_not_an_address_is_unknown(self):
        for bad in ("", "not-an-address", "192.0.2", "192.0.2.300"):
            with self.subTest(ip=bad):
                self.assertEqual(exclusions([row("a.nist.gov", bad), row("b.navy.mil", "192.0.2.2")]), {"a.nist.gov": UNKNOWN})

    def test_a_server_seen_at_two_addresses_is_excluded(self):
        rows = [row("a.nist.gov", "192.0.2.1", 0), row("a.nist.gov", "192.0.2.9", 1), row("b.navy.mil", "192.0.2.2")]
        self.assertEqual(exclusions(rows), {"a.nist.gov": MOVED})

    def test_spelling_does_not_hide_a_shared_address(self):
        rows = [row("a.nist.gov", "2001:DB8::1"), row("b.navy.mil", "2001:db8:0:0:0:0:0:1"), row("c.apple.com", " 192.0.2.5 ")]
        self.assertEqual(exclusions(rows), {"a.nist.gov": SHARED, "b.navy.mil": SHARED})

    def test_an_address_literal_sharing_a_named_host_s_address_excludes_both(self):
        # nothing says who runs a literal, so it cannot confirm the name's claim: fail closed
        rows = [row("192.0.2.1", "192.0.2.1"), row("a.nist.gov", "192.0.2.1"), row("b.navy.mil", "192.0.2.2")]
        self.assertEqual(exclusions(rows), {"192.0.2.1": SHARED, "a.nist.gov": SHARED})

    def test_a_smearing_operator_s_name_at_a_voter_s_address_excludes_both(self):
        rows = [row("time.google.com", "192.0.2.1"), row("a.nist.gov", "192.0.2.1")]
        self.assertEqual(exclusions(rows), {"time.google.com": SHARED, "a.nist.gov": SHARED})


class NonVoters(unittest.TestCase):
    """A name that can never vote cannot double an address's votes, so it excludes nobody. (The
    first review's frozen check adds a stratum 3 monitor that copies a voter's rows, address
    included, and requires every window to stay as it was.)"""

    def run_of(self, *rows):
        return [exchange(server, rnd, (10 + 10 * rnd) * S, 10 * MS) for server, rnd in rows]

    def test_a_monitor_above_the_voting_stratum_at_a_voters_address_excludes_nobody(self):
        rows = self.run_of(("a.nist.gov", 0), ("b.navy.mil", 1))
        monitor = dataclasses.replace(rows[0], server="monitor.example.org", stratum=3, round=5)
        self.assertEqual(exclusions(rows + [monitor]), {})

    def test_a_name_that_never_answered_excludes_nobody(self):
        rows = self.run_of(("a.nist.gov", 0), ("b.navy.mil", 1))
        silent = dataclasses.replace(rows[0], server="silent.example.org", ok=False, error="TimeoutError", round=5)
        self.assertEqual(exclusions(rows + [silent]), {})

    def test_one_voting_stratum_reply_makes_it_a_candidate_again(self):
        rows = self.run_of(("a.nist.gov", 0), ("b.navy.mil", 1))
        other = [dataclasses.replace(rows[0], server="other.example.org", stratum=3, round=5),
                 dataclasses.replace(rows[0], server="other.example.org", stratum=2, round=6)]
        self.assertEqual(exclusions(rows + other), {"a.nist.gov": SHARED, "other.example.org": SHARED})

    def test_a_smearing_name_at_a_voters_address_still_excludes_the_voter(self):
        # it never votes, but it says what that address serves
        rows = self.run_of(("a.nist.gov", 0), ("b.navy.mil", 1))
        smear = dataclasses.replace(rows[0], server="time.google.com", round=5)
        self.assertEqual(exclusions(rows + [smear])["a.nist.gov"], SHARED)


class Voting(unittest.TestCase):
    def test_control_three_operators_at_three_addresses_form_a_quorum(self):
        results, _ = evaluate(run())
        self.assertTrue(all(r.formed and r.voters == 3 for r in results))

    def test_three_names_at_one_address_never_form_a_quorum(self):
        # the control above with only the address column changed
        shared = at(run(), b_navy_mil=ADDRESS["a.nist.gov"], c_apple_com=ADDRESS["a.nist.gov"])
        results, _ = evaluate(shared)
        self.assertEqual(len(results), 8)
        self.assertTrue(all(not r.formed and r.voters == 0 for r in results))

    def test_an_alias_cannot_move_the_result_or_the_rate(self):
        base, _ = evaluate(run())
        # a second nist.gov name at a.nist.gov's own address, 2 ms off and drifting: it must count for nothing
        alias = [dataclasses.replace(exchange("a2.nist.gov", rnd, S + 10 * rnd * S + 700 * MS, 3 * MS, ppm=20, bias=2 * MS + 40_000 * rnd),
                                     ip=ADDRESS["a.nist.gov"]) for rnd in range(49)]
        both, _ = evaluate(sorted(run() + alias, key=lambda s: s.q1_ns))
        for a, b in zip(base, both):
            self.assertEqual((a.rate, a.rate_err, a.o_ns, a.members, a.bound_lo_ns, a.bound_hi_ns, a.voters),
                             (b.rate, b.rate_err, b.o_ns, b.members, b.bound_lo_ns, b.bound_hi_ns, b.voters))

    def test_control_the_same_second_host_at_its_own_address_does_count(self):
        # the alias above, at its own address: the tighter host now stands for nist.gov, so the result changes
        base, _ = evaluate(run())
        second = [exchange("a2.nist.gov", rnd, S + 10 * rnd * S + 700 * MS, 3 * MS, ppm=20, bias=2 * MS) for rnd in range(49)]
        both, _ = evaluate(sorted(run() + second, key=lambda s: s.q1_ns))
        self.assertTrue(any(a.o_ns != b.o_ns or a.bound_voters != b.bound_voters for a, b in zip(base, both)))
        self.assertTrue(all("a2.nist.gov" in b.bound_voters for b in both))

    def test_an_unknown_address_does_not_vote(self):
        results, _ = evaluate(at(run(), c_apple_com=""))
        self.assertTrue(all(r.voters == 2 and not r.formed for r in results))


if __name__ == "__main__":
    unittest.main()
