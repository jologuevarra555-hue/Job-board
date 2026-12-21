"""pipeline/labour.py with Statistics Canada's answers faked (no network)."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline import labour


def member(i, name):
    return {"memberId": i, "memberNameEn": name}


GEO = {"dimensionPositionId": 1, "dimensionNameEn": "Geography",
       "member": [member(1, "Canada"), member(2, "Newfoundland and Labrador"), member(10, "Alberta"),
                  member(99, "Atlantic region")]}
LFS = {"cubeTitleEn": "Labour force characteristics, monthly, seasonally adjusted", "releaseTime": "2026-12-04T08:30",
       "dimension": [GEO,
                     {"dimensionPositionId": 2, "dimensionNameEn": "Labour force characteristics",
                      "member": [member(1, "Population"), member(7, "Unemployment rate"),
                                 member(8, "Participation rate"), member(9, "Employment rate")]},
                     {"dimensionPositionId": 3, "dimensionNameEn": "Gender",
                      "member": [member(2, "Men+"), member(1, "Total - Gender")]},
                     {"dimensionPositionId": 4, "dimensionNameEn": "Age group",
                      "member": [member(1, "15 years and over"), member(2, "15 to 24 years")]},
                     {"dimensionPositionId": 5, "dimensionNameEn": "Statistics",
                      "member": [member(1, "Estimate"), member(2, "Standard error of estimate")]},
                     {"dimensionPositionId": 6, "dimensionNameEn": "Data type",
                      "member": [member(2, "Unadjusted"), member(1, "Seasonally adjusted")]}]}
JV = {"cubeTitleEn": "Job vacancies, monthly", "releaseTime": "2026-11-20T08:30",
      "dimension": [GEO,
                    {"dimensionPositionId": 2, "dimensionNameEn": "Statistics",
                     "member": [member(1, "Job vacancies"), member(2, "Payroll employees"),
                                member(3, "Job vacancy rate"), member(4, "Average offered hourly wage")]}]}


def fake(call_log=None, fail=False):
    def call(method, payload):
        if call_log is not None:
            call_log.append((method, payload))
        if fail:
            raise labour.LabourError("down")
        if method == "getCubeMetadata":
            return [{"status": "SUCCESS", "object": LFS if payload[0]["productId"] == 14100287 else JV}]
        out = []
        for q in payload:
            ids = q["coordinate"].split(".")
            base = (6.4 if ids[0] == "1" else 7.1) + (0 if ids[1] in ("1", "7") else int(ids[1]) * 10)
            out.append({"status": "SUCCESS", "object": {
                "coordinate": q["coordinate"].replace(".0", "") + ".0.0",     # written differently, same series
                "vectorDataPoint": [{"refPer": "2026-11-01", "value": base}, {"refPer": "2026-10-01", "value": base + .3},
                                    {"refPer": "2026-09-01", "value": None}]}})
        return out[::-1]                        # Statistics Canada does not answer in the order asked
    return call


class LabourTest(unittest.TestCase):
    def test_coordinates_pick_members_by_name(self):
        coords = labour.coordinates(LFS, labour.TABLES[0])
        self.assertIn(("CA", "unemployment_rate", "1.7.1.1.1.1.0.0.0.0"), coords)
        self.assertIn(("AB", "employment_rate", "10.9.1.1.1.1.0.0.0.0"), coords)
        self.assertFalse(any(c.startswith("99.") for _, _, c in coords))   # regions that are not provinces

    def test_missing_measure_is_an_error_not_a_swap(self):
        broken = json.loads(json.dumps(LFS))
        broken["dimension"][1]["member"] = [m for m in broken["dimension"][1]["member"] if m["memberId"] != 7]
        with self.assertRaises(labour.LabourError):
            labour.coordinates(broken, labour.TABLES[0])

    def test_collect_shapes_the_figures(self):
        log = []
        d = labour.collect(fake(log), robots=lambda url: True,
                           now=datetime(2026, 12, 21, tzinfo=timezone.utc))
        self.assertEqual([a["code"] for a in d["areas"]], ["CA", "NL", "AB"])
        ca = d["figures"]["CA"]["unemployment_rate"]
        self.assertEqual(ca["history"], [["2026-10", 6.7], ["2026-11", 6.4]])   # sorted, empty months dropped
        self.assertEqual(ca["unit"], "%")
        self.assertIn("offered_wage", d["figures"]["AB"])
        self.assertEqual(d["figures"]["AB"]["unemployment_rate"]["history"][-1], ["2026-11", 7.1])  # not another's
        self.assertEqual(d["figures"]["AB"]["employment_rate"]["history"][-1], ["2026-11", 97.1])
        self.assertEqual(d["figures"]["CA"]["vacancy_rate"]["history"][-1], ["2026-11", 36.4])
        self.assertEqual(d["figures"]["CA"]["offered_wage"]["every"], "quarter")
        self.assertEqual(d["tables"][0]["released"], "2026-12-04")
        self.assertEqual(sum(m == "getDataFromCubePidCoordAndLatestNPeriods" for m, _ in log), 3)  # one per table

    def test_robots_refusal_fetches_nothing(self):
        log = []
        with self.assertRaises(labour.LabourError):
            labour.collect(fake(log), robots=lambda url: False)
        self.assertEqual(log, [])

    def test_update_keeps_saved_copy_on_failure_and_waits_when_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "labour.json"
            self.assertEqual(labour.update(path, call=fake(), robots=lambda u: True), "updated")
            saved = path.read_text()
            self.assertEqual(labour.update(path, if_due=True, call=fake(fail=True), robots=lambda u: True), "skipped")
            old = json.loads(saved)
            old["retrieved_at"] = (datetime.now(timezone.utc) - timedelta(hours=13)).strftime("%Y-%m-%dT%H:%M:%SZ")
            path.write_text(json.dumps(old))
            r = labour.update(path, if_due=True, call=fake(fail=True), robots=lambda u: True)
            self.assertTrue(r.startswith("failed"))
            self.assertEqual(json.loads(path.read_text())["figures"], old["figures"])


if __name__ == "__main__":
    unittest.main()
