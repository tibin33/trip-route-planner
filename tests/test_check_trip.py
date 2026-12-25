import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_trip import audit, FORMAT


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "references/example.json").read_text(encoding="utf-8"))
        self.rows = next(iter(self.data["chains"].values()))

    def test_normal_and_replacement_cost(self):
        report, errors = audit(self.data)
        self.assertFalse(errors)
        self.assertIn("第 90 分钟", report[1])
        self.assertIn("465.00", report[3])
        self.assertIn("525.00", report[-1])

    def test_earlier(self):
        report, errors = audit(self.data, earlier=30)
        self.assertIn("第 60 分钟", report[1])
        self.assertIn("30 分钟", errors[0])
        self.assertEqual(audit(self.data, last="185"), (report, errors))

    def test_cap(self):
        self.data["deadlines"][0]["cap"] = 80
        self.assertIn("10 分钟", audit(self.data)[1][0])

    def test_arrival_and_missing_time(self):
        self.rows[-1][0] -= 5
        self.assertIn("缺 5 分钟", audit(self.data)[1][0])
        self.rows[-1][0] += 10
        self.assertIn("5 分钟", audit(self.data)[1][0])

    def test_overnight(self):
        base = datetime.combine(datetime.now().date(), datetime.min.time()) - timedelta(minutes=50)
        for row in self.rows:
            row[0] = (base + timedelta(minutes=row[0])).strftime(FORMAT)
        self.data["deadlines"][0]["last"] = (base + timedelta(minutes=215)).strftime(FORMAT)
        self.assertFalse(audit(self.data)[1])
        self.assertTrue(audit(self.data, earlier=1)[1])

    def test_strict_budget(self):
        self.data["budget"]["limit"] = 470
        self.assertTrue(audit(self.data)[1])

    def test_invalid_input(self):
        self.rows[1][1] = self.rows[0][1]
        with self.assertRaises(ValueError):
            audit(self.data)

    def test_multiple_limits(self):
        limits = self.data["deadlines"]
        limits.append(dict(limits[0], last=200))
        self.assertIn("15 分钟", audit(self.data)[1][0])
        with self.assertRaises(ValueError):
            audit(self.data, earlier=1)


if __name__ == "__main__":
    unittest.main()
