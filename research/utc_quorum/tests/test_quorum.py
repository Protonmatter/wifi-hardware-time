import re, unittest
from utc_quorum.estimate import Estimate, smeared
import itertools
from utc_quorum.quorum import bound, eligible_voters, intersect, majority_region, operator, quorum_policy, radius

def E(server, stratum, off, hw, smeared=False):
    return Estimate(server=server, stratum=stratum, smeared=smeared, n=10, offset_s=off, half_width_s=hw)

class Policy(unittest.TestCase):
    def test_wrong_operator_is_outvoted(self):
        lo, hi, members = quorum_policy([E("a.nist.gov", 1, 0.0, 0.005), E("b.navy.mil", 1, 0.001, 0.006),
                                         E("c.apple.com", 1, 0.040, 0.004)])
        self.assertEqual(set(members), {"a.nist.gov", "b.navy.mil"})
        self.assertAlmostEqual(lo, -0.005)
        self.assertAlmostEqual(hi, 0.005)

    def test_many_hosts_of_one_operator_are_one_vote(self):
        self.assertIsNone(quorum_policy([E(f"{h}.nist.gov", 1, 0.0, 0.005) for h in "abc"]))

    def test_smeared_and_stratum_3_never_vote(self):
        self.assertIsNone(quorum_policy([E("a.nist.gov", 1, 0, .005), E("b.navy.mil", 1, 0, .005),
                                         E("time.google.com", 1, 0, .005, True), E("x.cloudflare.com", 3, 0, .005)]))

    def test_no_majority_overlap_declines(self):
        self.assertIsNone(quorum_policy([E("a.nist.gov", 1, 0.00, .001), E("b.navy.mil", 1, 0.01, .001),
                                         E("c.apple.com", 1, 0.02, .001)]))

    def test_touching_intervals_overlap(self):
        lo, hi, members = intersect([E("a.nist.gov", 1, 0.0, 0.001), E("b.navy.mil", 1, 0.002, 0.001)], 2)
        self.assertAlmostEqual(lo, 0.001); self.assertAlmostEqual(hi, 0.001); self.assertEqual(len(members), 2)

    def test_eligible_voters_one_tightest_per_operator(self):
        voters = eligible_voters([E("a.nist.gov", 1, 0, .005), E("b.nist.gov", 2, 0, .003),
                                  E("b.navy.mil", 1, 0, .004), E("time.google.com", 1, 0, .001, True),
                                  E("x.cloudflare.com", 3, 0, .001)])
        self.assertEqual(sorted(e.server for e in voters), ["b.navy.mil", "b.nist.gov"])

class Operator(unittest.TestCase):
    def test_operator_names(self):
        for server, want in [("time-a-b.nist.gov", "nist.gov"), ("tick.usno.navy.mil", "navy.mil"),
                             ("time.nrc.ca", "nrc.ca"), ("ntp1.npl.co.uk", "npl.co.uk"),
                             ("ntp.cam.ac.uk", "cam.ac.uk"), ("time.nmo.gov.uk", "nmo.gov.uk"),
                             ("ntp.example.com.au", "example.com.au"), ("ntp.uni.edu.au", "uni.edu.au"),
                             ("time.nrc-cnrc.gc.ca", "nrc-cnrc.gc.ca")]:
            with self.subTest(server=server):
                self.assertEqual(operator(server), want)

    def test_an_address_literal_is_its_own_operator(self):
        # I12
        self.assertEqual(operator("192.0.2.7"), "address:192.0.2.7")
        self.assertEqual(operator("2001:DB8::1"), "address:2001:db8::1")
        self.assertEqual(operator("[2001:db8::1]"), "address:2001:db8::1")

    def test_smearing_is_decided_per_operator(self):
        # I12
        for server in ("time.google.com", "time1.google.com", "time4.google.com", "time.android.com",
                       "time.facebook.com", "time2.facebook.com", "time.aws.com", "TIME1.GOOGLE.COM."):
            with self.subTest(server=server):
                self.assertTrue(smeared(server))
        for server in ("time.cloudflare.com", "time.apple.com", "time.windows.com", "time-a.nist.gov", "192.0.2.7"):
            self.assertFalse(smeared(server))

    def test_address_literals_never_vote(self):
        # I12: recorded and reported, never a voter
        ests = [E("192.0.2.7", 1, 0.0, 0.005), E("198.51.100.9", 1, 0.0, 0.005)]
        self.assertEqual(eligible_voters(ests), [])
        three = ests + [E("2001:db8::1", 1, 0.0, 0.005)]
        self.assertEqual(eligible_voters(three), [])
        self.assertIsNone(quorum_policy(three + [E("a.nist.gov", 1, 0, .005), E("b.navy.mil", 1, 0, .005)]))
        self.assertEqual(len(eligible_voters(three + [E("a.nist.gov", 1, 0, .005), E("b.navy.mil", 1, 0, .005),
                                                       E("c.apple.com", 1, 0, .005)])), 3)


class _Iv(Estimate):
    """An estimate whose interval is exactly the given floats (no rounding through midpoint and width)."""
    @property
    def lo(self): return self._lo
    @property
    def hi(self): return self._hi

def I(name, lo, hi):
    e = _Iv(server=name, stratum=1, smeared=False, n=10, offset_s=(lo + hi) / 2, half_width_s=(hi - lo) / 2)
    e._lo, e._hi = lo, hi
    return e

class Bound(unittest.TestCase):
    NESTED = [I("a.nist.gov", -.010, .010), I("b.navy.mil", -.009, .009), I("c.apple.com", .004, .005)]

    def test_nested_wrong_voter_cannot_shrink_the_bound(self):
        v = self.NESTED
        self.assertEqual(majority_region(v, 2), [(-.009, .009)])
        self.assertEqual(bound(v), (-.009, .009, 1))
        lo, hi, members = quorum_policy(v)          # the deepest overlap is unchanged
        self.assertEqual((lo, hi, len(members)), (.004, .005, 3))

    def test_two_pieces_are_both_kept(self):
        v = [I("a.nist.gov", -.010, .010), I("b.navy.mil", -.009, -.008), I("c.apple.com", .008, .009)]
        self.assertEqual(majority_region(v, 2), [(-.009, -.008), (.008, .009)])
        self.assertEqual(bound(v), (-.009, .009, 2))

    def test_touching_intervals_meet_in_a_point(self):
        v = [I("a.nist.gov", 0, .001), I("b.navy.mil", .001, .002), I("c.apple.com", .005, .006)]
        self.assertEqual(majority_region(v, 2), [(.001, .001)])

    def test_region_does_not_depend_on_order(self):
        for perm in itertools.permutations(self.NESTED):
            with self.subTest(order=[e.server for e in perm]):
                self.assertEqual(majority_region(list(perm), 2), [(-.009, .009)])
                self.assertEqual(bound(list(perm)), (-.009, .009, 1))

    def test_no_majority_gives_no_region(self):
        v = [I("a.nist.gov", 0, .001), I("b.navy.mil", .002, .003), I("c.apple.com", .004, .005)]
        self.assertEqual(majority_region(v, 2), [])
        self.assertIsNone(bound(v))
        self.assertIsNone(quorum_policy(v))

    def test_full_agreement(self):
        v = [I(n, -.001, .001) for n in ("a.nist.gov", "b.navy.mil", "c.apple.com")]
        self.assertEqual(majority_region(v, 2), [(-.001, .001)])
        self.assertEqual(bound(v), (-.001, .001, 1))

    def test_input_is_not_mutated(self):
        v = list(self.NESTED)
        majority_region(v, 2)
        self.assertEqual([e.server for e in v], ["a.nist.gov", "b.navy.mil", "c.apple.com"])

    def test_too_few_operators_gives_no_bound(self):
        self.assertIsNone(bound([I("a.nist.gov", 0, 1), I("b.nist.gov", 0, 1), I("c.navy.mil", 0, 1)]))

    def test_radius_is_measured_from_the_estimate(self):
        self.assertAlmostEqual(radius(.001, -.009, .009), .010)
        self.assertAlmostEqual(radius(-.001, -.009, .009), .010)

class Spelling(unittest.TestCase):
    def test_spelling_does_not_make_new_operators(self):
        self.assertEqual({operator(n) for n in ("one.test", "ONE.TEST", "one.test.", " One.Test ")}, {"one.test"})
        self.assertEqual(len(eligible_voters([E("one.test", 1, -1, 1), E("ONE.TEST", 1, -1, 1), E("one.test.", 1, -1, 1)])), 1)


class Inverted(unittest.TestCase):
    V = lambda self: [I("a.nist.gov", -.010, 0), I("b.navy.mil", -.009, 0), I("c.apple.com", .001, -.001)]

    def test_inverted_interval_raises_naming_the_server(self):
        with self.assertRaisesRegex(ValueError, re.escape("c.apple.com")):
            majority_region(self.V(), 2)
        with self.assertRaisesRegex(ValueError, re.escape("c.apple.com")):
            bound(self.V())
        with self.assertRaisesRegex(ValueError, re.escape("c.apple.com")):
            intersect(self.V(), 2)
