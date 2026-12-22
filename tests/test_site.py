"""The published site (scripts/build_site.py): the job board, every open job as board.json, its posting text in text/."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.real_board import real_board

ROOT = Path(__file__).resolve().parent.parent


class PublishedSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)
        cls.tmp = Path(tempfile.mkdtemp())
        cls.out = cls.tmp / "site"
        with patch.object(cls.mod, "build_board", real_board):
            cls.data = cls.mod.build(cls.out)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_reporting_and_google_login_coexist(self):
        from unittest.mock import patch
        with patch.object(self.mod, "FIREBASE_API_KEY", "AIza" + "a" * 35):
            for source in self.mod.PAGES.values():
                html = self.mod.page(source)
                self.assertIn('data-project="easy-job-find-841d9"', html)
                self.assertIn("https://firestore.googleapis.com", html)
                base = "https://script.google.com/macros/s/"
                self.assertIn(f'data-reports="{base}{self.mod.REPORTS}/exec"', html)
                self.assertIn(f'data-inbox="{base}{self.mod.INBOX}/exec"', html)
                self.assertIn("https://script.googleusercontent.com", html)
                self.assertNotEqual(self.mod.REPORTS, self.mod.INBOX)

    def test_settings_contains_account_and_support(self):
        for page in self.mod.PAGES:
            html = (self.out / page).read_text(encoding="utf-8")
            settings = html.split('<dialog id="preferences"', 1)[1].split("</dialog>", 1)[0]
            for control in ('id="login"', 'id="syncStatus"', 'href="mailto:', 'id="siteIssue"', 'id="erase"', 'id="storageOpen"'):
                self.assertEqual(html.count(control), 1)
                self.assertIn(control, settings)
            self.assertIn('href="ui/privacy.html"', settings)
            choice = html.split('<dialog id="storage"', 1)[1].split("</dialog>", 1)[0]     # Google Drive or Job Finder
            for control in ('id="useDrive"', 'id="useOurs"', 'href="ui/privacy.html"'):
                self.assertIn(control, choice)
            self.assertIn('src="ui/board.js?v=', html)

    def test_the_privacy_page_is_published_and_runs_nothing(self):
        page = (self.out / "ui" / "privacy.html").read_text(encoding="utf-8")
        for said in ("Delete my data", "easyjobfind.support@gmail.com", "email address", "outside Canada"):
            self.assertIn(said, page)
        self.assertNotIn("<script", page)

    def test_google_drive_addresses_survive_publishing(self):
        # publishing rewrites "/" inside scripts to "./" (LINKS), which would break an address built from it
        source = (self.mod.ROOT / "ui" / "drive.js").read_text(encoding="utf-8")
        self.assertEqual((self.out / "ui" / "drive.js").read_text(encoding="utf-8"), source)
        from unittest.mock import patch
        with patch.object(self.mod, "FIREBASE_API_KEY", "AIza" + "a" * 35):
            html = self.mod.page(self.mod.PAGES["index.html"])
        self.assertIn("https://www.googleapis.com/drive/v3/ https://www.googleapis.com/upload/drive/v3/", html)

    def test_pages_and_files(self):
        for name in ("index.html", "list.html", "ui/board.js", "ui/board.css", "ui/range.svg", "ui/dm-sans.woff2",
                     "ui/fraunces.woff2", "ui/italic.woff2", "board.json"):
            self.assertTrue((self.out / name).is_file(), name)
        for gone in ("classic.html", "ui/universe.js", "ui/explore.js", "ui/locked.js", "results.lock.json"):
            self.assertFalse((self.out / gone).exists(), gone)
        # Statistics Canada's figures are published only once the job collection has saved them
        labour = ["labour.json"] if (self.mod.ROOT / "data" / "labour.json").is_file() else []
        self.assertEqual(sorted(p.name for p in self.out.glob("*.json")), sorted(["board.json", "health.json"] + labour))
        self.assertEqual(sorted(p.name for p in (self.out / "text").glob("*.json")),
                         [f"{n:02d}.json" for n in range(self.mod.TEXT_PARTS)])
        for page in ("index.html", "list.html"):
            s = (self.out / page).read_text()
            self.assertIn("Content-Security-Policy", s)
            self.assertIn('name="robots" content="noindex', s)
            self.assertIn('data-board="board.json"', s)
            self.assertNotRegex(s, r'(?:href|src)="/')       # GitHub Pages serves the site under /<repo>/

    def test_design_cache_version(self):
        version = self.mod.design_version()
        for page in self.mod.PAGES:
            html = (self.out / page).read_text(encoding="utf-8")
            self.assertIn(f'href="ui/board.css?v={version}"', html)
        css = (self.out / "ui/board.css").read_text(encoding="utf-8")
        for asset in ("range.svg", "dm-sans.woff2", "fraunces.woff2", "italic.woff2"):
            self.assertIn(f'url("{asset}?v={version}")', css)

    def test_board_json_is_the_board_without_matching(self):
        got = json.loads((self.out / "board.json").read_text(encoding="utf-8"))
        self.assertEqual(got["kind"], "board")
        self.assertEqual(got["count"], self.data["count"])
        self.assertEqual([j["key"] for j in got["jobs"]], [j["key"] for j in self.data["jobs"]])
        for j in got["jobs"]:
            self.assertFalse({"tier", "essential", "relevance"} & set(j), j["key"])
        self.assertGreater(got["with_text"], 0)
        self.assertEqual(sum(s["count"] for s in got["sources"]), got["count"])

    def test_posting_text_is_published_apart_from_the_list(self):
        """board.json stays small: each job names the part of text/ that holds its posting text, which is all there."""
        got = json.loads((self.out / "board.json").read_text(encoding="utf-8"))
        self.assertEqual(len(got["text"]), self.mod.TEXT_PARTS)
        for n, url in enumerate(got["text"]):
            self.assertRegex(url, rf"^text/{n:02d}\.json\?v=[0-9a-f]{{12}}$")
        parts = [json.loads((self.out / "text" / f"{n:02d}.json").read_text(encoding="utf-8")) for n in range(self.mod.TEXT_PARTS)]
        original = {j["key"]: j for j in self.data["jobs"]}
        for j in got["jobs"]:
            self.assertNotIn("description", j)
            text = original[j["key"]].get("description")
            if text:
                self.assertEqual(parts[j["part"]][j["key"]], text)
            else:
                self.assertNotIn("part", j)
        self.assertEqual(sum(map(len, parts)), got["with_text"])
        # a job keeps its part from one build to the next, so unchanged parts keep their address
        (self.tmp / "again").mkdir(exist_ok=True)
        again = self.mod.split_text(self.data, self.tmp / "again")
        self.assertEqual(again["text"], got["text"])


if __name__ == "__main__":
    unittest.main()
