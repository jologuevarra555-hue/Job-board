"""The published site (scripts/build_site.py): the job board, every open job as board.json, its posting text in text/ and the
word lists in search/. The files themselves (pipeline/site_data.py) are tested in tests/test_site_data.py."""
import gzip
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import site_data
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
        cls.board = json.loads((cls.out / "board.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_the_note_of_jobs_taken_down_may_only_come_from_one_folder(self):
        for source in self.mod.PAGES.values():
            html, plain = self.mod.page(source), self.mod.page(source, services=False)
            folder = "https://raw.githubusercontent.com/jologuevarra555-hue/job-inbox/gone/"
            self.assertIn(f'data-gone="{folder}gone.json"', html)
            self.assertRegex(html, "connect-src 'self'[^;]* " + folder + "[ ;]")
            self.assertNotIn("raw.githubusercontent.com", plain)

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

    def test_google_identity_client_is_limited_to_sign_in_pages(self):
        for source in self.mod.PAGES.values():
            with patch.object(self.mod, "FIREBASE_API_KEY", ""):
                self.assertNotIn("https://accounts.google.com", self.mod.page(source))
            with patch.object(self.mod, "FIREBASE_API_KEY", "AIza" + "a" * 35):
                page = self.mod.page(source)
                for directive, path in (("script", "client"), ("style", "style"), ("connect", ""), ("frame", "")):
                    allowed = page.split(directive + "-src ", 1)[1].split(";", 1)[0].split()
                    self.assertIn("https://accounts.google.com/gsi/" + path, allowed)
                    self.assertNotIn("https://accounts.google.com", allowed)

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
                     "ui/fraunces.woff2", "ui/italic.woff2", "ui/streets.js", "ui/vector-tile.js", "board.json"):
            self.assertTrue((self.out / name).is_file(), name)
        for gone in ("classic.html", "ui/universe.js", "ui/explore.js", "ui/locked.js", "results.lock.json"):
            self.assertFalse((self.out / gone).exists(), gone)
        # Statistics Canada's figures are published only once the job collection has saved them
        labour = ["labour.json"] if (self.mod.ROOT / "data" / "labour.json").is_file() else []
        self.assertEqual(sorted(p.name for p in self.out.glob("*.json")), sorted(["board.json", "health.json", "newest.json"] + labour))
        for folder, first, parts in (("board", 1, self.board["parts"]), ("text", 0, self.board["text"]),
                                     ("search", 0, range(self.board["search"]["parts"]))):
            self.assertEqual(sorted(p.name for p in (self.out / folder).iterdir()), [f"{n:03x}.json" for n in range(first, len(parts) + first)])
        for page in ("index.html", "list.html"):
            s = (self.out / page).read_text()
            self.assertIn("Content-Security-Policy", s)
            self.assertIn('name="robots" content="noindex', s)
            self.assertIn('data-board="board.json"', s)
            self.assertNotRegex(s, r'(?:href|src)="/')       # GitHub Pages serves the site under /<repo>/

    def test_hiding_every_job_leaves_none_in_the_published_files(self):
        """The owner's switch (JF_BOARD_HIDDEN) must take the jobs away, not cover them: nobody can download them either."""
        self.assertEqual((self.out / "showing.txt").read_text(), "yes\n")
        out = self.tmp / "hidden"
        shutil.copytree(self.out, out)                               # a full site in the way is replaced
        with patch.object(self.mod, "BOARD_HIDDEN", True), patch.object(self.mod, "build_board", side_effect=AssertionError):
            self.assertEqual(self.mod.main(["build_site", str(out)]), 0)
        self.assertEqual((out / "showing.txt").read_text(), "no\n")
        self.assertFalse((out / "health.json").exists())             # it names every employer
        board = json.loads((out / "board.json").read_text(encoding="utf-8"))
        self.assertTrue(board["paused"])
        self.assertEqual([board["count"], board["sources"], board["parts"]], [0, [], []])
        self.assertEqual(sorted(set(self.board) - set(board) - {"byline", "fit"}), [])      # the page finds every part it reads ("fit" is the build's own report)
        texts = [json.loads(p.read_text(encoding="utf-8")) for p in (out / "text").glob("*.json")]
        self.assertFalse(any(texts))
        self.assertTrue((out / "employers" / "index.html").is_file())
        published = "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.json")
                            if not {"ui", "employers"} & set(p.relative_to(out).parts) and p.name != "labour.json")
        self.assertNotIn("http", published)
        for source in self.data["sources"]:
            self.assertNotIn(json.dumps(source["name"], ensure_ascii=False), published)

    def test_the_page_for_employers_shows_only_made_up_jobs(self):
        page = self.out / "employers"
        for name in ("index.html", "letter.css", "letter.js", "example/map-only.js", "example/map-only.css", "example/index.html", "example/sample.js", "example/samples.json",
                     "example/towns.json", "example/ui/board.js", "example/ui/towns.json"):
            self.assertTrue((page / name).is_file(), name)
        for gone in ("example/board.json", "example/board", "example/text", "example/search", "example/ui/account.js"):
            self.assertFalse((page / gone).exists(), gone)
        letter = (page / "index.html").read_text(encoding="utf-8")
        self.assertIn("Content-Security-Policy", letter)
        self.assertNotIn("www.easyjobfind.ca", letter)               # the owner's wish: the letter does not send employers to the board
        with tempfile.TemporaryDirectory() as temp, patch.object(self.mod, "FIREBASE_API_KEY", "AIza" + "a" * 35):
            self.mod.write_interface(Path(temp) / "site", showing=False)                    # there while every job is hidden, too
            example = (Path(temp) / "site/employers/example/index.html").read_text(encoding="utf-8")
        for service in ("data-project", "data-reports", "data-inbox", "google"):            # no sign-in and nothing sent
            self.assertNotIn(service, example)

    def test_the_publish_workflow_obeys_the_switch_every_time(self):
        flow = (ROOT / ".github/workflows/publish-site.yml").read_text(encoding="utf-8")
        self.assertIn("BOARD_HIDDEN: ${{ vars.JF_BOARD_HIDDEN }}", flow)
        cache = flow.split("- name: Restore matching job files", 1)[1].split("- name:", 1)[0]
        self.assertIn("if: vars.JF_BOARD_HIDDEN != 'yes'", cache)    # saved jobs are not put back, nor an empty board saved

    def test_design_cache_version(self):
        version = self.mod.design_version()
        for page in self.mod.PAGES:
            html = (self.out / page).read_text(encoding="utf-8")
            self.assertIn(f'href="ui/board.css?v={version}"', html)
        css = (self.out / "ui/board.css").read_text(encoding="utf-8")
        for asset in ("range.svg", "dm-sans.woff2", "fraunces.woff2", "italic.woff2"):
            self.assertIn(f'url("{asset}?v={version}")', css)

    def test_board_json_is_the_board_without_matching(self):
        got = self.board
        self.assertEqual(got["kind"], "board")
        self.assertEqual(got["count"], self.data["count"])
        keys = []
        for part in [got] + [json.loads((self.out / "board" / f"{n:03x}.json").read_text(encoding="utf-8")) for n, _ in enumerate(got["parts"], 1)]:
            starts, which = part["columns"]["key"][0]
            keys += [starts[n] + end for n, end in zip(which, part["columns"]["key"][1])]
            self.assertEqual(part["stamp"], got["stamp"])
            self.assertFalse({"tier", "essential", "relevance", "description"} & set(part["columns"]))
        self.assertEqual(keys, [j["key"] for j in self.data["jobs"]])
        self.assertGreater(got["with_text"], 0)
        self.assertEqual(sum(s["count"] for s in got["sources"]), got["count"])

    def test_the_list_stays_small_enough_to_load_at_once(self):
        """Every visitor downloads board.json before the first job shows, however many jobs there are, and the rest of the list
        after it: keep that far below what the text takes. It travels packed: 257 KB with 4,695 employers (measured on 2027-01-01), 348 KB with twice as many."""
        first = (self.out / "board.json").read_bytes()
        self.assertLess(len(gzip.compress(first)), 400_000)
        self.assertLess(len(first), 2_000_000)
        for part in (self.out / "board").iterdir():
            self.assertLess(part.stat().st_size, 300 * site_data.LIST_JOBS)

    def test_the_build_says_how_the_site_was_set_up(self):
        fit = self.data["fit"]
        self.assertEqual((fit["jobs"], fit["textFiles"], fit["searchFiles"]), (self.data["count"], len(self.board["text"]), self.board["search"]["parts"]))
        self.assertGreater(fit["roomFor"], fit["jobs"])
        report = json.loads((self.out / "health.json").read_text(encoding="utf-8"))
        self.assertFalse([r for r in report["recommendations"] if "room" in r["title"]])
        flagged = {"title": "x", "source": "here", "url": "https://jobs.here.ca/1", "reasons": ["asks an AI to run a command"]}

        def with_a_flagged_page(*a, **k):
            board = real_board(*a, **k)
            return {**board, "hidden": [*board["hidden"], flagged]}
        with patch.object(self.mod, "advice", lambda fit: [{"title": "The site is running out of room", "why": "It is full."}]), \
                patch.object(self.mod, "build_board", with_a_flagged_page):
            self.mod.build(self.tmp / "full")
        report = json.loads((self.tmp / "full" / "health.json").read_text(encoding="utf-8"))
        self.assertIn("here https://jobs.here.ca/1", report["recommendations"][0]["why"])            # pipeline/injection.py
        # today's data may add its own notes in between: unsafe job sites (site_check.py), lists that stayed empty (emptied.py)
        self.assertIn("The site is running out of room", [r["title"] for r in report["recommendations"][1:4]])

    def test_the_owner_hears_in_time_that_publishing_gets_slow(self):
        """The warning follows the timer in the workflow file, so raising one raises the other."""
        root = self.tmp / "timer"
        (root / ".github/workflows").mkdir(parents=True)
        self.assertEqual(self.mod.minutes_allowed(root), 10)                      # no workflow file: GitHub's old setting
        (root / ".github/workflows/publish-site.yml").write_text("jobs:\n  build:\n    timeout-minutes: 30\n  deploy:\n    timeout-minutes: 5\n")
        self.assertEqual(self.mod.minutes_allowed(root), 30)
        self.assertGreaterEqual(self.mod.minutes_allowed(), 10)
        self.assertEqual(self.mod.slow(17 * 60, 30), [])
        self.assertIn("19 of the 30 minutes", self.mod.slow(19 * 60, 30)[0]["why"])

    def test_the_owner_hears_in_time_that_the_history_gets_large(self):
        for quiet in ("", "307672", "not a number"):
            self.assertEqual(self.mod.history(quiet), [])
        self.assertIn("812 MB", self.mod.history("812345")[0]["why"])

    def test_posting_text_is_published_apart_from_the_list(self):
        """Every job's posting text is in the file of text/ that its key picks, and board.json knows each file's version."""
        got = self.board
        for version in got["text"]:
            self.assertRegex(version, r"^[0-9a-f]{8}$")
        count = len(got["text"])
        parts = [json.loads((self.out / "text" / f"{n:03x}.json").read_text(encoding="utf-8")) for n in range(count)]
        for j in self.data["jobs"]:
            if j.get("description"):
                self.assertEqual(parts[site_data.part_of(j["key"], count)][j["key"]], j["description"])
        self.assertEqual(sum(map(len, parts)), got["with_text"])
        self.assertFalse(got["packed"])


if __name__ == "__main__":
    unittest.main()
