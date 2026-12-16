import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from trial.run import interval, run, END


class Adaptive(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(interval(10, True, False), (2, 0))
        self.assertEqual(interval(10, False, True), (2, 0))
        self.assertEqual([interval(n, False, False)[0] for n in (0, 2, 6)], [6, 24, 48])

    def test_trial(self):
        from pipeline.sources import workday as wd
        from pipeline.fetch import FetchError, Fetched
        calls = []

        def answer(url, *args, **kwargs):
            calls.append(url)
            self.assertEqual(kwargs["retries"], 0)
            if url.endswith("/robots.txt"):
                data = b"User-agent: *\nAllow: /\n"
            elif args:
                data = json.dumps({"total": 1, "jobPostings": [
                    {"title": "Sample", "externalPath": "/job/office_R1"}]}).encode()
            else:
                raise FetchError("rate limited", status=429, retry_after="43200")
            return Fetched(url, url, 200, "application/json", data, "sha", wd.utcnow())

        source = dict(id="example", adapter="workday", slow=True, host="example.wd3.myworkdayjobs.com",
                      tenant="example", site="Careers", url="https://example.wd3.myworkdayjobs.com/Careers",
                      company="Example")
        from trial import run as module
        actual = module.read
        def read(path):
            return {"sources": [source]} if path.name == "sources.json" else actual(path)
        with tempfile.TemporaryDirectory() as tmp, patch.object(module, "read", read), \
                patch.object(wd, "post_json", answer), patch.object(wd, "PACERS", {}), \
                patch.object(wd, "_Gate", wraps=wd._Gate) as gate:
            original = gate._mock_wraps
            gate.side_effect = lambda pacer, gap, clock, sleep: original(pacer, gap, clock, lambda n: None)
            root = Path(tmp)
            run(root, wd, answer, now=lambda: END - 85000)
            self.assertEqual(len(calls), 3)
            info = actual(root / "timing.json")["employers"]["example"]
            self.assertEqual((info["requests"], info["new"], info["descriptions"], info["limited"]), (3, 1, 0, 1))
            run(root, wd, answer, now=lambda: END - 84000)
            run(root, wd, answer, now=lambda: END + 5)
            self.assertEqual(len(calls), 3)
