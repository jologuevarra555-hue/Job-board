import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import cli


class Holds(unittest.TestCase):
    def test_collection_paused_for_id_or_future_domain(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = [{"id": "one", "official_domain": "test.ca"},
                    {"id": "two", "official_domain": "www.example.ca", "slow": True}]
            (root / "sources.json").write_text(json.dumps({"sources": data}))
            with patch.dict(os.environ, JF_SOURCE_HOLDS='["one","@example.ca"]'):
                self.assertEqual(list(cli.load_sources(root).values()), data)
                with patch.object(cli, "run_source") as run:
                    rows, ok, failed = cli.fetch_enabled(root)
                    self.assertEqual([r[2] for r in rows], ["paused", "paused"])
                    self.assertFalse(ok or failed)
                    cli.fetch_enabled(root, only_new=True)
                    cli.fetch_enabled(root, only_slow=True)
                    run.assert_not_called()
            with patch.dict(os.environ, JF_SOURCE_HOLDS='{}'):
                with self.assertRaises(ValueError):
                    cli.collection_sources(root)
            with patch.dict(os.environ, JF_SOURCE_HOLDS='[]'):
                self.assertEqual(list(cli.collection_sources(root).values()), data)
