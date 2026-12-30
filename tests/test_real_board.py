import unittest
from unittest.mock import patch

from tests import real_board


class SharedBoard(unittest.TestCase):
    def test_what_one_test_adds_is_not_there_for_the_next(self):
        with patch.object(real_board, "_build", lambda root, workers=None, _one={"jobs": []}: _one):
            real_board.real_board()["fit"] = 1
            self.assertEqual(real_board.real_board(), {"jobs": []})
