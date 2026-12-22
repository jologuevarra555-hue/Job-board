"""Sources with "browser_identity": true are read with an ordinary browser's name; all others keep the honest name."""
import unittest
from unittest import mock

from pipeline import fetch, run


class BrowserIdentity(unittest.TestCase):
    def test_only_marked_sources_switch(self):
        seen = {}

        class Adapter:
            @staticmethod
            def fetch_source(source, out_root, *, fetch_fn, robots_fn, **kw):
                seen[source["id"]] = (fetch_fn, robots_fn)
                return run.RunResult("ok")

        with mock.patch.dict(run.ADAPTERS, {"t": Adapter}):
            run.run_source({"id": "plain", "adapter": "t"}, "/tmp")
            run.run_source({"id": "browser", "adapter": "t", "browser_identity": True}, "/tmp")
        self.assertIs(seen["plain"][0], fetch.fetch)
        self.assertIs(seen["browser"][0], fetch.browser_fetch)
        self.assertIs(seen["browser"][1], fetch.browser_robots_allows)

    def test_robots_rules_for_everyone_still_apply(self):
        body = b"User-agent: *\nDisallow: /private/\n"
        got = fetch.Fetched("u", "u", 200, "text/plain", body, "", "")
        fetch._robots_cache.clear()
        with mock.patch.object(fetch, "browser_fetch", return_value=got):
            self.assertTrue(fetch.browser_robots_allows("https://ex.test/jobs/1"))
            self.assertFalse(fetch.browser_robots_allows("https://ex.test/private/x"))
        fetch._robots_cache.clear()

    def test_browser_headers(self):
        req = {}

        class R:
            status = 200
            headers = type("H", (), {"get_content_type": lambda self: "text/html", "get": lambda self, name: None})()
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n): return b"<html></html>"
            def geturl(self): return "https://ex.test/"

        def fake(r, timeout):
            req.update(r.headers)
            return R()
        with mock.patch.object(fetch, "urlopen", fake):
            fetch.browser_fetch("https://ex.test/")
        self.assertIn("Mozilla/5.0", req["User-agent"])
        with mock.patch.object(fetch, "urlopen", fake):
            fetch.fetch("https://ex.test/")
        self.assertTrue(req["User-agent"].startswith("job-pipeline/"))


if __name__ == "__main__":
    unittest.main()
