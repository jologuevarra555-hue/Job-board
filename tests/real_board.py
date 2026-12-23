"""The real job board (every saved job), built once per test run and shared by the tests that look at the whole of it.
Building it takes most of a minute, and the merge robot runs all the tests again for each save that waits."""
from functools import lru_cache
from pathlib import Path

from pipeline.board import build_board

ROOT = Path(__file__).resolve().parent.parent
_build = lru_cache(maxsize=1)(build_board)


def real_board(root=ROOT, workers=None) -> dict:
    """What build_board(ROOT) returns. For reading only: the next test gets the same one. Every processor takes a share, as
    when the site is published; tests/test_workers.py makes sure that this changes nothing."""
    assert Path(root) == ROOT, "only the project's own board is shared"
    return _build(ROOT, workers=workers)
