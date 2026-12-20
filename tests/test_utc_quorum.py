"""Run the self-contained Windows timing suite without polluting root imports."""

from pathlib import Path
import subprocess
import sys
import unittest


class QuorumTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "included in the Windows timing suite")
    def test_portable_station_handoff(self):
        root = Path(__file__).resolve().parents[1] / "research" / "utc_quorum"
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-m", "unittest",
             "tests.test_station_handoff", "tests.test_handoff_native",
             "tests.test_notification", "tests.test_notification_native",
             "tests.test_clock_closure", "tests.test_clock_archive",
             "tests.test_source_discrimination", "tests.test_scan_archive",
             "tests.test_scan_envelopes", "tests.test_arrival_screen",
             "tests.test_evidence_stages", "tests.test_current_projection",
             "tests.test_joint_fit", "tests.test_joint_replay",
             "tests.test_correction_motion", "tests.test_lag_events",
             "tests.test_phase_reference", "tests.test_counter_worlds",
             "tests.test_placement_states", "tests.test_case_timeline",
             "tests.test_short_protocol", "tests.test_forensic_study",
             "tests.test_placement_range", "tests.test_ordered_edges",
             "tests.test_ordered_transfer", "tests.test_ordered_study",
             "tests.test_producer_audit", "tests.test_progression",
             "tests.test_rate_vertices", "tests.test_packet_reference",
             "tests.test_station_holdover", "tests.test_progression_study",
             "tests.test_udp_evidence", "tests.test_udp_offline",
             "tests.test_recent_anchors", "tests.test_slew_limits", "tests.test_anchor_study",
             "tests.test_echo_evidence", "tests.test_echo17_peer", "tests.test_echo17_native",
             "tests.test_native18", "tests.test_validation18", "tests.test_lag18",
             "tests.test_event_evidence18", "tests.test_loopback18", "tests.test_receive18",
             "tests.test_receive_study18",
             "tests.test_board19", "tests.test_handoff_native19", "tests.test_readers19",
             "tests.test_ingress19", "tests.test_capability19", "tests.test_option19",
             "tests.test_option19_native", "tests.test_physical19", "tests.test_design19",
             "tests.test_stream20", "tests.test_native20", "tests.test_ordering20",
             "tests.test_corrections20", "tests.test_design20", "tests.test_delayed20",
             "tests.test_lease21", "tests.test_native21", "tests.test_labels21",
             "tests.test_translation21", "tests.test_delays21", "tests.test_target21",
             "tests.test_authority22", "tests.test_authority_native22",
             "tests.test_labels22", "tests.test_label_native22", "tests.test_holdout22",
             "tests.test_sensitivity22", "tests.test_commit23", "tests.test_commit_native23",
             "tests.test_cutoff23", "tests.test_placement23", "tests.test_pace23",
             "tests.test_pace_native23", "tests.test_interior23",
             "tests.test_intent24", "tests.test_intent_native24", "tests.test_pace24",
             "tests.test_pace_native24", "tests.test_readiness24", "tests.test_orders24",
             "tests.test_receiver25", "tests.test_hybrid25",
             "tests.test_dependency26", "tests.test_scan26",
             "tests.test_finality27", "tests.test_frontier27", "-q"],
            cwd=root, check=True, timeout=120,
        )

    @unittest.skipUnless(sys.platform == "win32", "Windows clock bindings")
    def test_pinned_synthetic_rehearsal(self):
        repository = Path(__file__).resolve().parents[1]
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-m", "verification.rehearse",
             "--wht", str(repository)],
            cwd=repository / "research" / "utc_quorum", check=True, timeout=120,
        )

    @unittest.skipUnless(sys.platform == "win32", "Windows clock bindings")
    def test_offline_suite(self):
        root = Path(__file__).resolve().parents[1] / "research" / "utc_quorum"
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-m", "unittest", "discover",
             "-s", "tests", "-t", ".", "-q"],
            cwd=root, check=True, timeout=180,
        )
