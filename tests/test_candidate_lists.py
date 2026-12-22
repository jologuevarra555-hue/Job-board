"""scripts/find_sites.py: each chat keeps its own list of employers to look up (discover/candidates_<name>.json)."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import find_sites as fs  # noqa: E402


class CandidateLists(unittest.TestCase):
    def test_a_chat_can_keep_its_own_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, towns in (("candidates", ["Shared"]), ("candidates_towns", ["Aville", "Beeville"])):
                (Path(tmp) / f"{name}.json").write_text(json.dumps(
                    {"candidates": [{"name": t, "domain": t.lower() + ".ca"} for t in towns]}))
            seen = []
            odd = {"platforms": [], "status": "not_found", "careers_url": None}
            with mock.patch.object(fs, "find_one", lambda c: seen.append(c["name"]) or {**c, **odd}), \
                    contextlib.redirect_stdout(io.StringIO()):
                for only in ([], ["--only", "list:towns"], ["--only", "list:towns", "beeville.ca"]):
                    fs.main([f"{tmp}/candidates.json", f"{tmp}/found.json", *only])
                    seen.append("|")
        self.assertEqual(sorted("".join(seen).split("|")[1].split("ville")), ["", "A", "Bee"])
        self.assertEqual((seen[0], seen[-2:]), ("Shared", ["Beeville", "|"]))

    def test_no_employer_is_on_two_lists(self):
        seen = {}
        for f in sorted((ROOT / "discover").glob("candidates*.json")):
            for c in json.loads(f.read_text(encoding="utf-8"))["candidates"]:
                first = seen.setdefault(c["domain"], f.name)
                self.assertEqual(first, f.name, f"{c['name']} is on two lists: keep it on one")


if __name__ == "__main__":
    unittest.main()
