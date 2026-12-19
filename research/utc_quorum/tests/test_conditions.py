import json, unittest
from unittest import mock
from utc_quorum.conditions import (_run, clock_steps, decode_output, gap_spans, gaps, invalid_windows, link_events,
                                   link_id, link_spans, parse_powercfg, parse_w32tm, parse_wlan)
from utc_quorum.exchange import SCHEMA, SCHEMA_V1, Sample

WLAN = """
    Name                   : Wi-Fi
    State                  : connected
    SSID                   : ExampleNet
    AP BSSID               : aa:bb:cc:dd:ee:01
            BSSID: aa:bb:cc:dd:ee:02,  Band: 5 GHz,  Channel: 161
    Band                   : 6 GHz
    Channel                : 53
    Radio type             : 802.11be
    Rssi                   : -46
"""
WLAN_TWO = """There are 2 interfaces on the system:

    Name                   : Wi-Fi 2
    State                  : disconnected

    Name                   : Wi-Fi
    State                  : connected
    SSID                   : ExampleNet
    AP BSSID               : aa:bb:cc:dd:ee:01
         Colocated APs: 1
            BSSID: aa:bb:cc:dd:ee:02,  Band: 5 GHz,  Channel: 161
    Band                   : 6 GHz
    Channel                : 53
    Radio type             : 802.11be
    Rssi                   : -46
"""
WLAN_NONE = """
    Name                   : Wi-Fi 2
    State                  : disconnected

    Name                   : Wi-Fi
    State                  : disconnected
"""
S = 1_000_000_000


def smp(t1, q1, schema=SCHEMA, ok=True):
    return Sample(server="x", ip="1.2.3.4", round=0, t1_ns=t1, ok=ok, schema=schema, q1_ns=q1)


class Conditions(unittest.TestCase):
    def test_parse_keeps_no_identifier(self):
        got = parse_wlan(WLAN, "salt")
        self.assertEqual(got, dict(state="connected", band="6 GHz", channel=53, radio="802.11be", rssi=-46,
                                   link_id=link_id(["AP BSSID=aa:bb:cc:dd:ee:01", "BSSID=aa:bb:cc:dd:ee:02"], "salt")))
        self.assertNotIn("ExampleNet", json.dumps(got)); self.assertNotIn("aa:bb", json.dumps(got))

    def test_role_swap_changes_the_link_identity(self):
        # same two addresses, roles exchanged, in the connected block -> different link_id
        swapped = WLAN_TWO.replace("ee:01", "ee:XX").replace("ee:02", "ee:01").replace("ee:XX", "ee:02")
        self.assertNotEqual(parse_wlan(swapped, "salt")["link_id"], parse_wlan(WLAN_TWO, "salt")["link_id"])
        self.assertEqual(parse_wlan(WLAN_TWO.replace("aa:bb:cc:dd:ee", "AA:BB:CC:DD:EE"), "salt")["link_id"],
                         parse_wlan(WLAN_TWO, "salt")["link_id"])   # address case does not matter

    def test_parse_uses_the_connected_interface(self):
        self.assertEqual(parse_wlan(WLAN_TWO, "salt"), parse_wlan(WLAN, "salt"))

    def test_parse_with_no_connected_interface_uses_first_and_fills_none(self):
        got = parse_wlan(WLAN_NONE, "salt")
        self.assertEqual(got, dict(state="disconnected", band=None, channel=None, radio=None, rssi=None,
                                   link_id=None))        # third review: nothing to identify is no identity



    def test_parse_garbage_values_become_none(self):
        got = parse_wlan("Name : W\nState : connected\nChannel : n/a\nRssi : high\n", "s")
        self.assertIsNone(got["channel"]); self.assertIsNone(got["rssi"]); self.assertEqual(got["state"], "connected")
        self.assertEqual(parse_wlan("", "s")["state"], None)

    def test_link_id_is_stable_ordered_and_salted(self):
        # Revision 2 (P15): entries are hashed in the order reported, so a role swap is a change.
        a = link_id(["AP BSSID=aa:bb:cc:dd:ee:01", "BSSID=aa:bb:cc:dd:ee:02"], "s")
        self.assertEqual(a, link_id(["AP BSSID=aa:bb:cc:dd:ee:01", "BSSID=aa:bb:cc:dd:ee:02"], "s"))
        self.assertNotEqual(a, link_id(["BSSID=aa:bb:cc:dd:ee:02", "AP BSSID=aa:bb:cc:dd:ee:01"], "s"))
        self.assertNotEqual(a, link_id(["AP BSSID=aa:bb:cc:dd:ee:01", "BSSID=aa:bb:cc:dd:ee:02"], "t"))
        self.assertEqual(len(a), 12)

    def test_link_change_is_an_event(self):
        snaps = [dict(t_ns=0, link_id="A", band="6 GHz", channel=53), dict(t_ns=60 * S, link_id="A", band="6 GHz", channel=53),
                 dict(t_ns=120 * S, link_id="B", band="5 GHz", channel=161)]
        self.assertEqual(link_events(snaps), [(120 * S, "link_changed")])

    def test_link_events_state_change_and_time_key(self):
        snaps = [dict(t_ns=1, q_ns=10, state="connected", link_id="A", band="6 GHz", channel=53),
                 dict(t_ns=2, q_ns=20, state="disconnected", link_id="A", band="6 GHz", channel=53),
                 dict(t_ns=3, q_ns=30, state="disconnected", link_id="A", band="6 GHz", channel=53)]
        self.assertEqual(link_events(snaps), [(2, "link_changed")])
        self.assertEqual(link_events(snaps, time_key="q_ns"), [(20, "link_changed")])

    def test_gap_marks_window(self):
        events = gaps([0, 10 * S, 20 * S, 70 * S], period_s=10.0)
        self.assertEqual(events, [(70 * S, "gap")])
        self.assertEqual(invalid_windows(events, t0_ns=0, window_s=60.0), {1: "gap"})

    def test_gap_invalidates_every_window_it_overlaps(self):
        # samples at 0, 10, 20 s then 130 s, period 10 s, 60 s windows from t0 = 0
        times = [0, 10 * S, 20 * S, 130 * S]
        self.assertEqual(gap_spans(times, 10.0), [(20 * S, 130 * S)])
        self.assertEqual(invalid_windows([], 0, 60.0, spans=gap_spans(times, 10.0)), {0: "gap", 1: "gap", 2: "gap"})
        # a point event keeps its reason inside a span
        self.assertEqual(invalid_windows([(70 * S, "link_changed")], 0, 60.0, spans=gap_spans(times, 10.0)),
                         {0: "gap", 1: "link_changed", 2: "gap"})
        self.assertEqual(gap_spans([0, 10 * S, 40 * S], 10.0), [])   # exactly 3 periods is not a gap

    def test_link_spans_run_from_the_earlier_snapshot_to_the_later(self):
        snaps = [dict(t_ns=0, link_id="A"), dict(t_ns=60 * S, link_id="A"), dict(t_ns=200 * S, link_id="B")]
        self.assertEqual(link_spans(snaps), [(60 * S, 200 * S, "link_changed")])
        self.assertEqual(invalid_windows([], 0, 60.0, spans=link_spans(snaps)),
                         {1: "link_changed", 2: "link_changed", 3: "link_changed"})

    def test_spans_carry_their_reason_and_compete_by_start(self):
        spans = [(130 * S, 250 * S, "link_changed"), (20 * S, 130 * S)]
        # windows 0-1 gap only; 2 both, the gap started first; 3-4 link only
        self.assertEqual(invalid_windows([], 0, 60.0, spans=spans),
                         {0: "gap", 1: "gap", 2: "gap", 3: "link_changed", 4: "link_changed"})
        # a point event keeps its window whatever spans cover it; two point events: the earliest
        self.assertEqual(invalid_windows([(150 * S, "clock_step"), (140 * S, "link_changed")], 0, 60.0, spans=spans),
                         {0: "gap", 1: "gap", 2: "link_changed", 3: "link_changed", 4: "link_changed"})

    def test_command_output_is_decoded_whatever_its_bytes(self):
        # I4: a non-ASCII network name must not make the snapshot unreadable; the name is never kept
        utf8 = "    Name : Wi-Fi\r\n    State : connected\r\n    SSID : Caf\u00e9-\u00fc\r\n".encode("utf-8")
        self.assertEqual(decode_output(utf8), "    Name : Wi-Fi\n    State : connected\n    SSID : Caf\u00e9-\u00fc\n")
        cp = b"    Name : Wi-Fi\r\n    State : connected\r\n    SSID : Caf\x82\xff\r\n"     # not UTF-8
        text = decode_output(cp)
        self.assertIsInstance(text, str)
        self.assertEqual(parse_wlan(text, "s")["state"], "connected")
        done = mock.Mock(returncode=0, stdout=cp)
        with mock.patch("utc_quorum.conditions.subprocess.run", return_value=done) as run:
            self.assertEqual(_run(["netsh"]), text)
        self.assertNotIn("text", run.call_args.kwargs)        # bytes in, decoded here
        self.assertNotIn("Caf", json.dumps(parse_wlan(text, "s")))

    def test_step_inside_one_exchange_is_found(self):
        # t4 - t1 = 20 ms, q4 - q1 = 10 ms -> one clock_step event at that sample's q1_ns
        s = Sample(server="x", ip="1.2.3.4", round=0, t1_ns=1000 * S, t4_ns=1000 * S + 20_000_000, ok=True,
                   schema=SCHEMA, q1_ns=10 * S, q4_ns=10 * S + 10_000_000)
        self.assertEqual(clock_steps([s]), [(10 * S, "clock_step")])
        self.assertEqual(clock_steps([s], limit_s=0.02), [])
        # a later sample that both jumps against the previous one and steps inside itself is reported once
        later = Sample(server="x", ip="1.2.3.4", round=1, t1_ns=1010 * S + 10_000_000, t4_ns=1010 * S + 30_000_000,
                       ok=True, schema=SCHEMA, q1_ns=20 * S, q4_ns=20 * S + 10_000_000)
        self.assertEqual(clock_steps([s, later]), [(10 * S, "clock_step"), (20 * S, "clock_step")])

    def test_clock_step_is_reported_at_the_later_qpc_time(self):
        a, b, c = smp(1000 * S, 10 * S), smp(1010 * S, 20 * S), smp(1020 * S + 50_000_000, 30 * S)
        self.assertEqual(clock_steps([a, b, c]), [(30 * S, "clock_step")])
        self.assertEqual(clock_steps([a, b]), [])   # steady clock: no step
        self.assertEqual(clock_steps([a, b, c], limit_s=0.1), [])

    def test_clock_steps_ignore_v1_and_use_failed_samples(self):
        v1 = smp(1000 * S, 0, schema=SCHEMA_V1)
        a, b = smp(1000 * S, 10 * S), smp(1010 * S + 20_000_000, 20 * S, ok=False)
        self.assertEqual(clock_steps([v1, a, b], limit_s=0.005), [(20 * S, "clock_step")])
        self.assertEqual(clock_steps([v1, a]), [])

    def test_powercfg_picks_index_by_power_source(self):
        text = "x\n    Current AC Power Setting Index: 0x00000000\n    Current DC Power Setting Index: 0x00000002\n"
        self.assertEqual(parse_powercfg(text, "ac"), 0)
        self.assertEqual(parse_powercfg(text, "battery"), 2)
        self.assertIsNone(parse_powercfg("nothing", "ac")); self.assertIsNone(parse_powercfg(text, None))

    def test_w32tm_source_and_poll(self):
        text = "Stratum: 2\nSource: time-a.nist.gov,0x9 \nPoll Interval: 6 (64s)\n"
        self.assertEqual(parse_w32tm(text), ("time-a.nist.gov,0x9", 64))
        self.assertEqual(parse_w32tm("junk"), (None, None))

    def test_w32tm_address_source_is_not_kept(self):
        # M: an address literal becomes the word "address"; host names and other sources are kept
        for source in ("192.0.2.7", "192.0.2.7,0x9", "2001:db8::1", "2001:db8::1,0x8", "[2001:db8::1]", "fe80::1%12"):
            with self.subTest(source=source):
                got = parse_w32tm(f"Source: {source}\nPoll Interval: 6 (64s)\n")
                self.assertEqual(got, ("address", 64))
        for source in ("time.windows.com,0x9", "Local CMOS Clock", "VM IC Time Synchronization Provider"):
            self.assertEqual(parse_w32tm(f"Source: {source}\n")[0], source)


class AccessPointIdentity(unittest.TestCase):
    """Third review, P0: a link identity is a hash of the associated access point's address.
    When that address was not read there is no identity: a hash of the salt alone is the same in
    every snapshot, and read as proof that the link never changed."""

    AP = "    AP BSSID               : aa:bb:cc:dd:ee:01\n"

    def variant(self, replacement):
        self.assertEqual(WLAN.count(self.AP), 1)
        return WLAN.replace(self.AP, replacement)

    def test_control_the_associated_access_point_gives_an_identity(self):
        self.assertEqual(parse_wlan(WLAN, "salt")["link_id"],
                         link_id(["AP BSSID=aa:bb:cc:dd:ee:01", "BSSID=aa:bb:cc:dd:ee:02"], "salt"))

    def test_control_the_older_field_name_gives_an_identity(self):
        # before the colocated-AP list existed the same field was printed as "BSSID"
        got = parse_wlan("Name : Wi-Fi\nState : connected\n    BSSID                  : aa:bb:cc:dd:ee:01\n", "salt")
        self.assertEqual(got["link_id"], link_id(["BSSID=aa:bb:cc:dd:ee:01"], "salt"))

    def test_the_access_point_line_is_the_association_whatever_else_is_listed(self):
        # a second radio listed alone on its own line: the first frozen review suite's listing
        listing = "Name : Wi-Fi\nState : connected\nAP BSSID : 02:00:00:00:00:0{}\nBSSID : 02:00:00:00:00:0{}\n"
        one, swapped = parse_wlan(listing.format(1, 2), "s")["link_id"], parse_wlan(listing.format(2, 1), "s")["link_id"]
        self.assertEqual(one, link_id(["AP BSSID=02:00:00:00:00:01", "BSSID=02:00:00:00:00:02"], "s"))
        self.assertNotEqual(one, swapped)
        self.assertEqual(link_events([dict(t_ns=1, link_id=one), dict(t_ns=2, link_id=swapped)]), [(2, "link_changed")])

    def test_two_candidate_lines_and_no_access_point_line_identify_nothing(self):
        listing = "Name : Wi-Fi\nState : connected\nBSSID : 02:00:00:00:00:01\nBSSID : 02:00:00:00:00:02\n"
        self.assertIsNone(parse_wlan(listing, "s")["link_id"])
        two = "Name : Wi-Fi\nState : connected\nAP BSSID : 02:00:00:00:00:01\nAP BSSID : 02:00:00:00:00:02\n"
        self.assertIsNone(parse_wlan(two, "s")["link_id"])

    def test_no_access_point_line(self):
        got = parse_wlan(self.variant(""), "salt")
        self.assertEqual((got["state"], got["band"], got["channel"]), ("connected", "6 GHz", 53))   # the rest is still read
        self.assertIsNone(got["link_id"])

    def test_colocated_access_points_alone_are_not_the_association(self):
        # the list of other radios in the same device is still there; the associated one is not
        self.assertIn("BSSID: aa:bb:cc:dd:ee:02", self.variant(""))
        self.assertIsNone(parse_wlan(self.variant(""), "salt")["link_id"])

    def test_a_redacted_or_unreadable_address(self):
        for shown in ("", "(hidden)", "xx:xx:xx:xx:xx:xx", "aa:bb:cc:dd:ee", "aa:bb:cc:dd:ee:01:02", "00:00:00:00:00:00"):
            with self.subTest(shown=shown):
                self.assertIsNone(parse_wlan(self.variant(f"    AP BSSID               : {shown}\n"), "salt")["link_id"])

    # The next five were found by an independent checker after the rule above was built.

    def test_a_listing_with_no_interface_names_identifies_nothing(self):
        # without "Name" lines the interfaces cannot be told apart: the connected one has no
        # address, and the line that has one belongs to an adapter that is not connected
        merged = "State : connected\nSSID : home\n\nState : disconnected\nBSSID : aa:bb:cc:dd:ee:07\n"
        got = parse_wlan(merged, "salt")
        self.assertEqual(got["state"], "connected")
        self.assertIsNone(got["link_id"])

    def test_an_access_point_line_that_cannot_be_read_is_not_replaced_by_another_line(self):
        # the field is there and empty; a colocated radio printed on a line of its own is not it
        listing = ("Name : Wi-Fi\nState : connected\nAP BSSID :\nColocated APs :\n"
                   "    BSSID : aa:bb:cc:dd:ee:02\n    Band : 6 GHz\n")
        self.assertIsNone(parse_wlan(listing, "salt")["link_id"])
        hidden = "Name : Wi-Fi\nState : connected\nAP BSSID : (hidden)\nBSSID : aa:bb:cc:dd:ee:02\n"
        self.assertIsNone(parse_wlan(hidden, "salt")["link_id"])

    def test_a_colocated_list_printed_one_field_a_line_is_not_the_association(self):
        listing = "Name : Wi-Fi\nState : connected\nColocated APs : 1\n    BSSID : aa:bb:cc:dd:ee:02\n"
        self.assertIsNone(parse_wlan(listing, "salt")["link_id"])

    def test_two_connected_interfaces_however_the_state_is_spelled(self):
        one = "Name : Wi-Fi\nState : connected\nAP BSSID : aa:bb:cc:dd:ee:01\n"
        for other in ("Name : Wi-Fi 2\nState : Connected\nAP BSSID : aa:bb:cc:dd:ee:09\n",
                      "Name : Wi-Fi 2\nState : CONNECTED \nAP BSSID : aa:bb:cc:dd:ee:09\n"):
            with self.subTest(other=other):
                self.assertIsNotNone(parse_wlan(one, "salt")["link_id"])                 # control
                self.assertIsNone(parse_wlan(one + "\n" + other, "salt")["link_id"])
                self.assertIsNone(parse_wlan(other + "\n" + one, "salt")["link_id"])
        # a connected adapter listed before the first "Name" line is still a second one
        self.assertIsNone(parse_wlan("State : connected\nAP BSSID : aa:bb:cc:dd:ee:09\n\n" + one, "salt")["link_id"])
        # and one block that reports two states is not one interface
        self.assertIsNone(parse_wlan(one + "State : disconnected\n", "salt")["link_id"])

    def test_the_placeholder_for_a_withheld_address_is_not_an_address(self):
        for shown in ("02:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
            with self.subTest(shown=shown):
                self.assertIsNone(parse_wlan(self.variant(f"    AP BSSID               : {shown}\n"), "salt")["link_id"])
        # one digit away it is an address like any other
        self.assertIsNotNone(parse_wlan(self.variant("    AP BSSID               : 02:00:00:00:00:01\n"), "salt")["link_id"])

    def test_a_field_name_this_parser_does_not_know(self):
        # a localised listing: an address is there, under a name that is not the access point field
        self.assertIsNone(parse_wlan(self.variant("    Punto de acceso        : aa:bb:cc:dd:ee:01\n"), "salt")["link_id"])

    def test_two_connected_interfaces_do_not_say_which_carries_the_traffic(self):
        second = WLAN.replace("Name                   : Wi-Fi", "Name                   : Wi-Fi 2").replace("ee:01", "ee:09")
        got = parse_wlan(WLAN + second, "salt")
        self.assertEqual(got["state"], "connected")
        self.assertIsNone(got["link_id"])

    def test_no_snapshot_field_holds_an_address_whatever_the_listing(self):
        for text in (WLAN, self.variant(""), self.variant("    Punto de acceso        : aa:bb:cc:dd:ee:01\n")):
            self.assertNotIn("aa:bb", json.dumps(parse_wlan(text, "salt")))


if __name__ == "__main__":
    unittest.main()
