"""The job board in the Codespace (pipeline/web.py): the page, its files and its data, served only to its own address."""
import json
import tempfile
import threading
import unittest
from datetime import date
from http.client import HTTPConnection
from pathlib import Path

from pipeline import board, web


def job(key, title, source="alberta", closing="2026-12-20", listed=True, location="Edmonton", text="Duties\nDo the work."):
    return {"job_key": key, "source_id": source, "title": title, "company": "Employer", "location": location,
            "closing_date": closing, "listed_now": listed, "description": text, "posting_url": key}


def make_root():
    root = Path(tempfile.mkdtemp())
    (root / "data" / "normalized").mkdir(parents=True)
    jobs = [job("a/1", "Senior Policy Advisor"), job("a/2", "Closed Job", closing="2026-10-01"),
            job("a/3", "Gone Job", listed=False),
            job("e/4", "Edmonton Analyst", source="edmonton", location="TD Tower, 10088 102 Avenue NW, Edmonton, T5J 2Z1")]
    (root / "data" / "normalized" / "jobs.json").write_text(json.dumps({"jobs": jobs}))
    return root


class Places(unittest.TestCase):
    def test_towns_are_read_from_the_location_wording(self):
        self.assertEqual(board.split_places("Calgary, Edmonton or Red Deer", "alberta"), ["Calgary", "Edmonton", "Red Deer"])
        self.assertEqual(board.split_places("Edmonton (Calgary may also be considered)", "alberta"), ["Edmonton"])
        self.assertEqual(board.split_places("Edmonton - John E. Brownlee Building", "alberta"), ["Edmonton"])
        self.assertEqual(board.split_places("Various Locations across Alberta", "alberta"), [board.VARIOUS])
        self.assertEqual(board.split_places("Lac La Biche, AB", "alberta"), ["Lac La Biche"])

    def test_address_sources_give_their_city(self):
        self.assertEqual(board.split_places("TD Tower, 10088 102 Avenue NW, Edmonton, T5J 2Z1", "edmonton"), ["Edmonton"])
        self.assertEqual(board.split_places("3585 Graveley Street, Vancouver", "vpd-civilian"), ["Vancouver"])


class Hosts(unittest.TestCase):
    def test_only_its_own_names(self):
        for ok in ("127.0.0.1:8000", "localhost:8000", "[::1]:8000"):
            self.assertTrue(web.allowed_host(ok), ok)
        for bad in ("evil.example:8000", "", "127.0.0.1.evil.example"):
            self.assertFalse(web.allowed_host(bad), bad)

    def test_ui_files_only_from_ui(self):
        self.assertIsNotNone(web.ui_file("board.js"))
        for bad in ("../pipeline/web.py", "locked.js.bak", ".hidden.js", "nope.js", "board.html"):
            self.assertIsNone(web.ui_file(bad), bad)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = make_root()
        cls.httpd = web.serve(cls.root, "127.0.0.1", 0, today=date(2026, 11, 3))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def get(self, path, host=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path, headers={"Host": host or f"127.0.0.1:{self.port}"})
        r = c.getresponse()
        return r.status, r.getheader("Content-Type"), r.read()

    def test_the_board_page_and_its_files(self):
        for path in ("/", "/board", "/list"):
            code, ctype, body = self.get(path)
            self.assertEqual((code, ctype), (200, "text/html; charset=utf-8"), path)
            self.assertIn(b"/ui/board.js", body)
        self.assertEqual(self.get("/ui/board.js")[0], 200)
        self.assertEqual(self.get("/ui/board.css")[1], "text/css; charset=utf-8")

    def test_only_the_street_worker_can_request_external_tiles(self):
        for path in ("/", "/ui/map.js", "/ui/streets.js", "/ui/vector-tile.js"):
            c = HTTPConnection("127.0.0.1", self.port, timeout=10)
            c.request("GET", path)
            with c.getresponse() as response:
                self.assertEqual(response.status, 200)
                policy = response.getheader("Content-Security-Policy")
                self.assertEqual("https://tiles.openfreemap.org/planet" in policy, path == "/ui/streets.js")
                self.assertIn("script-src 'self';", policy)
            c.close()

    def test_the_data_has_open_listed_jobs_only(self):
        code, _, body = self.get("/api/board")
        d = json.loads(body)
        self.assertEqual(code, 200)
        self.assertEqual([j["title"] for j in d["jobs"]], ["Edmonton Analyst", "Senior Policy Advisor"])
        self.assertEqual(d["jobs"][0]["places"], ["Edmonton"])
        self.assertEqual(d["jobs"][0]["description"], "Duties\nDo the work.")

    def test_another_name_is_refused(self):
        self.assertEqual(self.get("/api/board", host="evil.example")[0], 403)
        self.assertEqual(self.get("/", host="evil.example")[0], 403)

    def test_old_addresses_are_gone(self):
        for path in ("/api/jobs", "/explore", "/api/refresh", "/api/sources"):
            self.assertEqual(self.get(path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
