import os
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from tests import real_board


class SharedBoard(unittest.TestCase):
    def test_what_one_test_adds_is_not_there_for_the_next(self):
        with patch.object(real_board, "_build", lambda root, workers=None, _one={"jobs": []}: _one):
            real_board.real_board()["fit"] = 1
            self.assertEqual(real_board.real_board(), {"jobs": []})

    @unittest.skipUnless(find_spec("fcntl"), "Linux and Mac only")
    def test_test_files_run_apart_share_one_board(self):
        """scripts/run_tests.py: the second program reads what the first one built, and gets the same board."""
        built = []

        def build(root, workers=None):
            built.append(root)
            return {"jobs": [{"title": "Clerk", "date": None}], "count": 1}
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"JF_TEST_SHARED": folder}), \
                patch.object(real_board, "build_board", build):
            first, second = (real_board._build.__wrapped__(real_board.ROOT) for _ in range(2))        # past this program's own memory
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["board.lock", "board.pickle"])
        self.assertEqual((first, len(built)), (second, 1))
        with patch.dict(os.environ, {"JF_TEST_SHARED": ""}), patch.object(real_board, "build_board", build):
            real_board._build.__wrapped__(real_board.ROOT)
        self.assertEqual(len(built), 2)
