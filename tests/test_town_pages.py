"""Towns and counties that list jobs on their own website: postings as PDF files, and CivicPlus' Jobs.aspx (chat 5, 2026-12-22)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import civicplus, own_pages

NOW = "2026-12-22T12:00:00+00:00"
HOME = "https://www.town.ca/careers/"


def pdf(*lines):
    """A PDF with these lines of text."""
    said = " ".join(f"({x}) Tj T*" for x in lines)
    stream = f"BT /F1 12 Tf 14 TL 40 700 Td {said} ET"
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
             f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, starts = "%PDF-1.4\n", []
    for n, p in enumerate(parts, 1):
        starts.append(len(out))
        out += f"{n} 0 obj\n{p}\nendobj\n"
    at = len(out)
    out += "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{s:010d} 00000 n \n" for s in starts)
    return (out + f"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n{at}\n%%EOF\n").encode("latin-1")


class PdfPostings(unittest.TestCase):
    SRC = {"id": "town", "company": "Town", "url": HOME, "job_path": r"^/media/.*\.pdf$"}

    def titles(self, page, **more):
        return [r["title"] for r in own_pages.parse_listing(f"<main>{page}</main>" + "<p>Town careers</p>" * 20, HOME, {**self.SRC, **more})]

    def test_titles(self):
        for page, expected in [
                ('<a href="/media/a1/planner.pdf?sfvrsn=3a1e">Planner II (PDF)</a>', ["Planner II"]),
                ('<a href="/media/a1/x.pdf">Job Posting – Custodian Worker</a>', ["Custodian Worker"]),
                ('<h3>Deputy Clerk</h3><a href="/media/a1/dc.pdf">Full Job Description</a>', ["Deputy Clerk"]),
                ('<table><tr><td>Lifeguard</td><td>Dec 30</td><td><a href="/media/b/l.pdf">View</a></td></tr></table>', ["Lifeguard"]),
                # a heading over several files is the page's, not a job's: the files' names then
                ('<h3>Public Works</h3><a href="/media/a1/2026-54-truck-driver-external-job-posting-july-2026.pdf">Posting</a>'
                 '<a href="/media/a2/2026-55-mechanic-job-posting.pdf">Posting</a>', ["Truck driver", "Mechanic"]),
                # the posting and its job description: one job
                ('<h3>Mechanic</h3><a href="/media/a/mechanic-posting.pdf">Posting</a> <a href="/media/a/mechanic-job-description.pdf">'
                 'Job Description</a>', ["Mechanic"]),
                ('<a href="/media/a/e.pdf">Employment Application Form</a><a href="/media/a/cupe-agreement.pdf">CUPE Agreement</a>'
                 '<a href="/media/a/p.pdf">Hiring Policy</a><a href="/media/a/b.pdf">By-law Officer</a>', ["By-law Officer"])]:
            self.assertEqual(self.titles(page), expected)
        page = '<h3>Fire Department</h3><a href="/media/a1/clerk-summer-student-summary.pdf">Posting</a>'
        self.assertEqual(self.titles(page), ["Fire Department"])
        self.assertEqual(self.titles(page, pdf_titles="file"), ["Clerk summer student"])

    def test_the_text_of_a_pdf(self):
        text = ["The Town is hiring a Planner to review applications & plans.", "Salary: $40.10 - $45.20 per hour",
                "Closing Date: January 15, 2027"] + ["You will meet residents and write reports for council."] * 4
        listing = '<main><a href="/media/a1/planner.pdf?v=2">Planner II</a> <a href="/media/a1/scan.pdf">Clerk</a></main>' + "<p>Town</p>" * 60
        asked = []

        def fetch(url, **kw):
            asked.append((url, kw.get("expect")))
            body = pdf(*text) if "planner" in url else pdf("") if "scan" in url else listing.encode()
            return Fetched(url, url, 200, "text/html", body, "sha", NOW)
        with tempfile.TemporaryDirectory() as tmp:
            own_pages.fetch_source(self.SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            saved = json.loads((Path(tmp) / "raw" / "town" / "postings.json").read_text(encoding="utf-8"))["postings"]
        self.assertIn(("https://www.town.ca/media/a1/planner.pdf", "pdf"), asked)
        self.assertEqual([p["title"] for p in saved], ["Planner II", "Clerk"])
        self.assertIn("review applications & plans", json.dumps(saved[0], ensure_ascii=False))
        self.assertIn("the PDF has no text", json.dumps(saved[1]))              # a scan: listed by its title, its text not guessed at
        self.assertEqual(saved[0]["structured"]["closing_date"], "2027-01-15")


if __name__ == "__main__":
    unittest.main()
