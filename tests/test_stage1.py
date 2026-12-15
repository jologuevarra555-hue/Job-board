"""Stage 1 tests.

IMPORTANT: apart from test_real_fixture, these use small hand-made HTML/PDF snippets. They check
that the code behaves correctly (section fencing, safe failure handling, no duplicates). They are
NOT evidence that the live vpd.ca page parses; that is what the live run and the fixture test are for.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import storage
from pipeline.fetch import Fetched, FetchError
from pipeline.run import run_source
from pipeline.sources import vpd_civilian as vpd

BASE = "https://vpd.ca/join-us/civilian-careers/"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "vpd-civilian_listing.html"

HTML = """
<nav><h5><a href="/join-us/civilian-careers/">Civilian Careers</a></h5></nav>
<h2>Why Join the VPD?</h2><a href="/wp-content/uploads/2021/05/brochure.pdf">Brochure</a>
<h2>Current Job Opportunities</h2>
<h3>Temporary / Casual</h3>
<p><a href="/wp-content/uploads/2026/10/role-a.pdf">Role  A</a></p>
<p><a href="https://vpd.ca/wp-content/uploads/2026/10/role-b.pdf?utm_source=x#top">Role B</a></p>
<p><a href="/wp-content/uploads/2026/10/role-a.pdf">Role A again</a></p>
<p><a href="https://elsewhere.example/other.pdf">Not ours</a></p>
<p><a href="/join-us/">Not a pdf</a></p>
<h3>Permanent</h3>
<h4><a href="/wp-content/uploads/2026/09/role-c.pdf">Role C</a></h4>
<h2>Meet Some of Our Civilian Professionals</h2>
<a href="/wp-content/uploads/2021/05/profile.pdf">Profile PDF</a>
"""


def make_pdf(text: str) -> bytes:
    """A tiny valid one-page PDF containing `text` (empty text = a blank page)."""
    stream = f"BT /F1 12 Tf 10 50 Td ({text}) Tj ET" if text else ""
    objs = [
        "<</Type/Catalog/Pages 2 0 R>>",
        "<</Type/Pages/Kids[3 0 R]/Count 1>>",
        "<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        f"<</Length {len(stream)}>>\nstream\n{stream}\nendstream",
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def fetched(url, body, ctype):
    return Fetched(url, url, 200, ctype, body, "sha-" + str(len(body)), "2026-10-13T00:00:00+00:00")


class ParserLogic(unittest.TestCase):
    def test_sections_fencing_and_urls(self):
        refs = vpd.parse_listing(HTML, BASE)
        self.assertEqual([(r.title, r.section) for r in refs],
                         [("Role A", "Temporary / Casual"), ("Role B", "Temporary / Casual"), ("Role C", "Permanent")])
        self.assertEqual(refs[1].url, "https://vpd.ca/wp-content/uploads/2026/10/role-b.pdf")  # tracking + fragment removed
        self.assertEqual(refs[0].url, "https://vpd.ca/wp-content/uploads/2026/10/role-a.pdf")

    def test_missing_section_is_an_error_not_an_empty_list(self):
        with self.assertRaises(vpd.ParseError):
            vpd.parse_listing("<h2>Something else</h2><a href='/a.pdf'>A</a>", BASE)


class PdfText(unittest.TestCase):
    def test_text_pdf(self):
        text, pages = vpd.pdf_to_text(make_pdf("Clerk Reviewer closes 2026-11-01"))
        self.assertEqual((text, pages), ("Clerk Reviewer closes 2026-11-01", 1))

    def test_blank_pdf_gives_none_not_a_guess(self):
        self.assertEqual(vpd.pdf_to_text(make_pdf("")), (None, 1))

    def test_damaged_pdf_raises(self):
        with self.assertRaises(vpd.ExtractError):
            vpd.pdf_to_text(b"%PDF-1.4 this is not really a pdf")


class Storage(unittest.TestCase):
    def test_failed_write_keeps_original_and_leaves_no_temp_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            storage.write_json_atomic(p, {"ok": 1})
            with self.assertRaises(TypeError):
                storage.write_json_atomic(p, {"bad": object()})
            self.assertEqual(json.loads(p.read_text()), {"ok": 1})
            self.assertEqual([f.name for f in Path(d).iterdir()], ["x.json"])


class RunSafety(unittest.TestCase):
    source = {"id": "t", "company": "Test Dept", "adapter": "vpd_civilian", "url": BASE}

    def world(self, html=HTML, pdfs=None):
        pdfs = pdfs if pdfs is not None else {
            "role-a": make_pdf("Role A text"), "role-b": make_pdf("Role B text"), "role-c": make_pdf("Role C text")}
        def fake(url, expect=None, **kw):
            if url == BASE:
                if html is None:
                    raise FetchError("boom", status=503)
                return fetched(url, html.encode(), "text/html")
            key = url.rsplit("/", 1)[1][:-4]
            if pdfs.get(key) is None:
                raise FetchError(f"{url}: HTTP 500", status=500)
            return fetched(url, pdfs[key], "application/pdf")
        return fake

    def run_it(self, d, **kw):
        return run_source(self.source, d, fetch_fn=self.world(**kw), robots_fn=lambda u: True, sleep=lambda s: None)

    def saved(self, d):
        return json.loads((Path(d) / "raw" / "t" / "postings.json").read_text())["postings"]

    def test_first_run_and_repeat_run_make_no_duplicates(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(self.run_it(d).ok)
            first = self.saved(d)
            self.assertEqual(len(first), 3)
            self.assertEqual(first[0]["document_text"], "Role A text")
            self.assertIsNone(first[0]["source_job_id"])           # not invented
            self.assertIsNone(first[0]["application_url"])
            self.assertTrue(self.run_it(d).ok)
            again = self.saved(d)
            self.assertEqual([p["canonical_url"] for p in again], [p["canonical_url"] for p in first])
            self.assertEqual(again[0]["first_seen"], first[0]["first_seen"])

    def test_failed_fetch_preserves_existing_file_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_it(d)
            f = Path(d) / "raw" / "t" / "postings.json"
            before = f.read_bytes()
            r = self.run_it(d, html=None)
            self.assertEqual(r.status, "fetch_failed")
            self.assertEqual(f.read_bytes(), before)

    def test_parse_failure_and_empty_listing_preserve_existing(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_it(d)
            f = Path(d) / "raw" / "t" / "postings.json"
            before = f.read_bytes()
            self.assertEqual(self.run_it(d, html="<h2>Redesigned</h2>").status, "parse_failed")
            self.assertEqual(self.run_it(d, html="<h2>Current Job Opportunities</h2><p>None right now</p>").status,
                             "no_postings_found")
            self.assertEqual(f.read_bytes(), before)

    def test_one_failed_document_keeps_its_previous_text(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_it(d)
            r = self.run_it(d, pdfs={"role-a": None, "role-b": make_pdf("Role B v2"), "role-c": make_pdf("Role C text")})
            self.assertTrue(r.ok)
            a = {p["title"]: p for p in self.saved(d)}
            self.assertEqual(a["Role A"]["document_text"], "Role A text")
            self.assertIn("HTTP 500", a["Role A"]["retrieval_error"])
            self.assertEqual(a["Role B"]["document_text"], "Role B v2")

    def test_posting_removed_from_page_is_marked_not_deleted(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_it(d)
            smaller = HTML.replace('<h4><a href="/wp-content/uploads/2026/09/role-c.pdf">Role C</a></h4>', "")
            self.assertTrue(self.run_it(d, html=smaller).ok)
            by = {p["title"]: p for p in self.saved(d)}
            self.assertEqual(len(by), 3)
            self.assertFalse(by["Role C"]["listed_now"])
            self.assertTrue(by["Role A"]["listed_now"])


@unittest.skipUnless(FIXTURE.exists(), "no real-page fixture yet: run `python -m pipeline.cli fixture vpd-civilian`")
class RealFixture(unittest.TestCase):
    def test_real_fixture(self):
        refs = vpd.parse_listing(FIXTURE.read_text(encoding="utf-8"), BASE)
        self.assertGreaterEqual(len(refs), 1)
        for r in refs:
            self.assertTrue(r.url.startswith("https://vpd.ca/") and r.url.lower().endswith(".pdf"), r.url)
            self.assertTrue(r.title)


if __name__ == "__main__":
    unittest.main(verbosity=2)
