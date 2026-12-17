"""Run the self-contained Windows timing suite without polluting root imports."""

from pathlib import Path
import subprocess
import sys
import unittest


class QuorumTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows clock bindings")
    def test_offline_suite(self):
        root = Path(__file__).resolve().parents[1] / "research" / "utc_quorum"
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-m", "unittest", "discover",
             "-s", "tests", "-t", ".", "-q"],
            cwd=root, check=True, timeout=180,
        )
