import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bar_audit import audit

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "bars.csv"

    def write(self, rows, header="timestamp,open,high,low,close,volume"):
        self.path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")

    def run_audit(self, rows, **kwargs):
        self.write(rows)
        return audit(self.path, 60, **kwargs)

    def test_clean(self):
        result = self.run_audit([
            "2025-01-01T00:00:00Z,1,2,1,2,0",
            "2025-01-01T00:01:00Z,2,3,1,2,1"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["value_valid_rows"], 2)
        self.assertEqual(len(result["input_sha256"]), 64)

    def test_gap_and_off_grid(self):
        result = self.run_audit([
            "2025-01-01T00:00:00Z,1,2,1,2,0",
            "2025-01-01T00:03:30Z,1,2,1,2,0"])
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["potential_missing_slots"], 3)
        self.assertEqual(result["issue_counts"]["irregular_spacing"], 1)

    def test_exact_aligned_gap(self):
        result = self.run_audit([
            "2025-01-01T00:00:00Z,1,2,1,2,0",
            "2025-01-01T00:03:00Z,1,2,1,2,0"])
        self.assertEqual(result["potential_missing_slots"], 2)

    def test_timezone_duplicate(self):
        result = self.run_audit([
            "2025-01-01T00:00:00Z,1,2,1,2,0",
            "2025-01-01T05:30:00+05:30,1.0,2,1,2,0",
            "2025-01-01T00:00:00Z,1,3,1,2,0"])
        self.assertEqual(result["issue_counts"]["duplicate_timestamp"], 2)
        self.assertEqual(result["issue_counts"]["conflicting_duplicate"], 1)

    def test_bad_values_order_and_examples(self):
        result = self.run_audit([
            "2025-01-01T00:02:00Z,1,0,1,2,-1",
            "2025-01-01T00:01:00Z,NaN,2,1,2,0",
            "2025-01-01T00:00:00Z,Infinity,2,1,2,0"], max_examples=1)
        self.assertEqual(result["issue_counts"]["invalid_ohlc"], 1)
        self.assertEqual(result["issue_counts"]["invalid_volume"], 1)
        self.assertEqual(result["issue_counts"]["invalid_price"], 2)
        self.assertEqual(result["issue_counts"]["out_of_order"], 2)
        self.assertEqual(len(result["examples"]["invalid_price"]), 1)

    def test_naive_timestamp_policy(self):
        row = "2025-01-01T00:00:00,1,2,1,2,0"
        self.assertEqual(self.run_audit([row])["status"], "error")
        self.assertEqual(self.run_audit([row], assume_utc=True)["status"], "ok")

    def test_date_only_rejected(self):
        result = self.run_audit(["2025-01-01,1,2,1,2,0"], assume_utc=True)
        self.assertEqual(result["issue_counts"]["invalid_timestamp"], 1)

    def test_optional_volume(self):
        self.write(["2025-01-01T00:00:00Z,1,2,1,2"],
                   "timestamp,open,high,low,close")
        self.assertEqual(audit(self.path, 60)["status"], "ok")

    def test_malformed_row(self):
        result = self.run_audit(["2025-01-01T00:00:00Z,1,2"])
        self.assertEqual(result["issue_counts"]["malformed_row"], 1)

    def test_missing_header(self):
        self.write(["1"], "foo")
        with self.assertRaises(ValueError):
            audit(self.path, 60)

    def test_empty_data(self):
        self.write([])
        self.assertEqual(audit(self.path, 60)["status"], "error")

    def test_bad_arguments(self):
        self.write([])
        for interval in [0, -1]:
            with self.assertRaises(ValueError):
                audit(self.path, interval)

    def test_cli(self):
        self.write(["2025-01-01T00:00:00Z,1,2,1,2,0"])
        cmd = [sys.executable, str(Path(__file__).resolve().parents[1] / "bar_audit.py"),
               str(self.path), "--interval-seconds", "60"]
        output = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(output.returncode, 0)
        self.assertEqual(json.loads(output.stdout)["status"], "ok")

if __name__ == "__main__":
    unittest.main()
