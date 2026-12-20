import socket, unittest
from unittest.mock import patch
from utc_quorum.hop import default_gateway, hop_rtt, icmp_rtt, parse_default_gateway, prewake

ROUTE = """===========================================================================
Interface List
  7...aa bb cc dd ee ff ......Wi-Fi
  1...........................Software Loopback Interface 1
===========================================================================

IPv4 Route Table
===========================================================================
Active Routes:
Network Destination        Netmask          Gateway       Interface  Metric
          0.0.0.0          0.0.0.0     198.51.100.1    198.51.100.20     35
          0.0.0.0          0.0.0.0      203.0.113.1     203.0.113.9     25
        127.0.0.0        255.0.0.0         On-link         127.0.0.1    331
===========================================================================
"""


class Hop(unittest.TestCase):
    def test_open_port_is_timed(self):
        with socket.create_server(("127.0.0.1", 0)) as srv:
            port = srv.getsockname()[1]
            rtt, method = hop_rtt("127.0.0.1", ports=(port,))
        self.assertEqual(method, f"tcp:{port}"); self.assertTrue(0 < rtt < 0.5)

    def test_refused_or_silent_ports_fall_back_to_icmp(self):
        # Windows reports a refusal only after about 2 s, so a refused port is never a timing source
        for failure in (ConnectionRefusedError, TimeoutError):
            with patch("socket.socket.connect", side_effect=failure), patch("utc_quorum.hop.icmp_rtt", return_value=0.002):
                self.assertEqual(hop_rtt("192.0.2.1", ports=(53, 80), timeout=0.01), (0.002, "icmp"))

    def test_nothing_answers_gives_none(self):
        with patch("socket.socket.connect", side_effect=TimeoutError), patch("utc_quorum.hop.icmp_rtt", return_value=None):
            self.assertEqual(hop_rtt("192.0.2.1", ports=(53,), timeout=0.01), (None, None))

    def test_no_ports_goes_straight_to_icmp(self):
        with patch("socket.socket.connect") as connect, patch("utc_quorum.hop.icmp_rtt", return_value=0.003):
            self.assertEqual(hop_rtt("192.0.2.1", ports=()), (0.003, "icmp"))
        connect.assert_not_called()

    def test_icmp_times_the_loopback(self):
        self.assertTrue(0 < icmp_rtt("127.0.0.1") < 0.5)

    def _icmp_with(self, replies, status):
        def send(handle, addr, request, size, opts, reply, reply_size, timeout_ms):
            reply[4:8] = status.to_bytes(4, "little")
            return replies
        with patch("utc_quorum.hop._icmp") as api:
            api.IcmpCreateFile.return_value = 1234
            api.IcmpSendEcho.side_effect = send
            result = icmp_rtt("192.0.2.1", timeout_ms=50)
        api.IcmpCloseHandle.assert_called_once_with(1234)
        return result

    def test_icmp_zero_replies_is_none(self):
        self.assertIsNone(self._icmp_with(0, 0))

    def test_icmp_nonzero_status_is_none(self):
        self.assertIsNone(self._icmp_with(1, 11010))   # IP_REQ_TIMED_OUT

    def test_icmp_success_is_a_float_and_handle_closed(self):
        rtt = self._icmp_with(1, 0)
        self.assertIsInstance(rtt, float); self.assertGreaterEqual(rtt, 0)

    def test_prewake_sends_one_datagram_to_the_discard_port(self):
        with patch("socket.socket.sendto") as sendto:
            prewake("192.0.2.1")
        sendto.assert_called_once(); self.assertEqual(sendto.call_args[0][1], ("192.0.2.1", 9))

    def test_prewake_never_raises(self):
        with patch("socket.socket.sendto", side_effect=OSError):
            prewake("192.0.2.1")
        with patch("utc_quorum.hop.socket.socket", side_effect=OSError):     # no socket at all
            prewake("192.0.2.1")


class Gateway(unittest.TestCase):
    def test_lowest_metric_default_route_wins(self):
        self.assertEqual(parse_default_gateway(ROUTE), "203.0.113.1")

    def test_on_link_or_missing_default_is_none(self):
        self.assertIsNone(parse_default_gateway("0.0.0.0 0.0.0.0 On-link 10.0.0.2 281\n"))
        self.assertIsNone(parse_default_gateway(""))

    def test_failed_command_is_none(self):
        with patch("utc_quorum.hop.subprocess.run", side_effect=OSError):
            self.assertIsNone(default_gateway())
