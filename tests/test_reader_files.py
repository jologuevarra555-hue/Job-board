"""Readers are found by their file name (pipeline/sources/__init__.py): nothing to register."""
import json
import unittest
from pathlib import Path

from pipeline.sources import ADAPTERS, listed_jobs, schema_jobs

ROOT = Path(__file__).resolve().parent.parent


class ReaderFiles(unittest.TestCase):
    def test_every_reader_is_found_under_the_name_of_its_file(self):
        self.assertIs(ADAPTERS["schema_jobs"], schema_jobs)
        self.assertNotIn("listed_jobs", ADAPTERS)                       # shared code, not a reader
        self.assertIsNotNone(listed_jobs.save)
        for name, module in ADAPTERS.items():
            self.assertEqual(Path(module.__file__).stem, name)
        used = {s["adapter"] for s in json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))["sources"]}
        self.assertEqual(used - set(ADAPTERS), set())


if __name__ == "__main__":
    unittest.main()
