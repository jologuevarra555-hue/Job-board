"""Chat 5's governments, agencies, police and towns: what their job sites do that the others did not (2026-12-22)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.locations import resolve
from pipeline.sources import camh_oracle, hiring_platform as hp, listed_jobs

FIX = Path(__file__).parent / "fixtures"
NOW = "2026-12-22T12:00:00+00:00"


class PublicEmployers(unittest.TestCase):
    def test_places(self):
        for source, written, expected in [
                ("pho", "Toronto-661 University", {"ON": ["Toronto"]}),
                ("portcolborne", "City Hall; Operations Centre", {"ON": ["Port Colborne"]}),
                ("historymuseum", "Canadian Museum of History", {"QC": ["Gatineau"]}),
                ("deltapolice", "Delta Police Department", {"BC": ["Delta"]}),
                ("exo", "Montréal - Siège social, CA-QC", {"QC": ["Montréal"]}),
                ("legalaidon", "Ontario", {"ON": []}),
                ("sha", "Melfort, SK", {"SK": ["Melfort"]}),
                ("saugeenshores", "Port Elgin, Ontario", {"ON": ["Port Elgin"]})]:
            self.assertEqual(resolve(source, written, ""), (expected, False), written)

    def test_a_list_longer_than_the_limit_closes_nothing(self):
        """Saskatchewan Health Authority lists more jobs than the reader's limit."""
        def fetch(url, **kw):
            start = int(url.split("offset=")[1].split(",")[0]) if "offset=" in url else None
            if start is None:
                raise AssertionError("no job page is read here")
            rows = [{"Id": str(n), "Title": f"Nurse {n}", "PrimaryLocation": "Regina, SK"} for n in range(start, start + 100)]
            body = json.dumps({"items": [{"TotalJobsCount": 250, "requisitionList": rows}]}).encode()
            return Fetched(url, url, 200, "application/json", body, "sha", NOW)
        saved = []
        whole = camh_oracle.listed_jobs.save
        camh_oracle.listed_jobs.save = lambda source, root, rows, **kw: saved.append((len(rows), kw["complete"]))
        try:
            for limit in (200, 6000):
                camh_oracle.fetch_source({"id": "sha", "host": "h", "max_jobs": limit}, "x", fetch_fn=fetch,
                                         robots_fn=lambda u: True, sleep=lambda s: None)
        finally:
            camh_oracle.listed_jobs.save = whole
        self.assertEqual(saved, [(200, False), (300, True)])

    def test_closing_date_under_the_title(self):
        """Saugeen Shores' HiringPlatform list has the closing date where Barrie has the kind of job."""
        page = (FIX / "hiring_platform_barrie_list.html").read_text(encoding="utf-8")
        page = page.replace("Co-op Student - 2 vacancies", "Closing Date: January 22, 2027 at 4:30 pm EST")
        first = hp.parse_listing(page, "https://saugeenshores.hiringplatform.ca/list/careers")[0]
        self.assertEqual((first["employment_status"], first["closing_date"]), (None, "2027-01-22"))

    def test_posts_for_the_employers_own_staff_are_left_out(self):
        """Lethbridge Police lists courses and assignments for its own officers beside the open jobs."""
        rows = [{"url": f"https://x.ca/{n}", "job_id": str(n), "title": t, "text": "text"} for n, t in enumerate(
            ("Experienced Police Officer", "26-31T Mentorship Program (INTERNAL APPLICANTS ONLY)"))]
        with tempfile.TemporaryDirectory() as tmp:
            listed_jobs.save({"id": "x", "company": "X", "url": "https://x.ca", "skip_titles": "internal applicants only"}, tmp, rows)
            saved = json.loads((Path(tmp) / "raw" / "x" / "postings.json").read_text(encoding="utf-8"))
        self.assertEqual([p["title"] for p in saved["postings"]], ["Experienced Police Officer"])


if __name__ == "__main__":
    unittest.main()
