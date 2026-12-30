"""The real job board (every saved job), built once per test run and shared by the tests that look at the whole of it.
Building it takes most of a minute, and the merge robot runs all the tests again for each save that waits."""
from functools import lru_cache
from pathlib import Path

from pipeline.board import build_board

ROOT = Path(__file__).resolve().parent.parent
_build = lru_cache(maxsize=1)(build_board)


def real_board(root=ROOT, workers=None) -> dict:
    """What build_board(ROOT) returns. For reading only: the next test gets the same jobs, in a dictionary of its own, because
    build_site.build adds "fit" to the one it gets. With all tests in one process (Collect jobs) that made test_site.py fail after
    test_health.py, and no jobs were collected from 2026-12-29 16:05 on. Every processor takes a share, as
    when the site is published; tests/test_workers.py makes sure that this changes nothing."""
    assert Path(root) == ROOT, "only the project's own board is shared"
    return dict(_build(ROOT, workers=workers))
