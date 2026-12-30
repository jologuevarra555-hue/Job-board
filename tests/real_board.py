"""The real job board (every saved job), built once per test run and shared by the tests that look at the whole of it.
Building it takes most of a minute, and the merge robot runs all the tests again for each save that waits."""
import os
import pickle
from functools import lru_cache
from pathlib import Path

from pipeline.board import build_board

ROOT = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def _build(root, workers=None):
    """scripts/run_tests.py runs every test file as a program of its own. It names an empty folder for this run (JF_TEST_SHARED): the first
    test that needs the board builds it there with every processor, and the others wait and read that same board. Until 2026-12-30 three
    test files each built it at the same time, which took most of the 13 minutes a merge waited for its tests."""
    folder = os.environ.get("JF_TEST_SHARED")
    if not folder:
        return build_board(root, workers=workers)
    import fcntl                                                # Linux and Mac; run_tests.py names no folder without it
    saved = Path(folder) / "board.pickle"
    with open(Path(folder) / "board.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)                        # let go by itself, also when the program holding it stops
        if not saved.exists():
            board = build_board(root, workers=workers)
            part = saved.with_suffix(".part")
            part.write_bytes(pickle.dumps(board, pickle.HIGHEST_PROTOCOL))
            part.rename(saved)                                  # a half-written board is never read
            return board
    return pickle.loads(saved.read_bytes())


def real_board(root=ROOT, workers=None) -> dict:
    """What build_board(ROOT) returns. For reading only: the next test gets the same jobs, in a dictionary of its own, because
    build_site.build adds "fit" to the one it gets. With all tests in one process (Collect jobs) that made test_site.py fail after
    test_health.py, and no jobs were collected from 2026-12-29 16:05 on. Every processor takes a share, as
    when the site is published; tests/test_workers.py makes sure that this changes nothing."""
    assert Path(root) == ROOT, "only the project's own board is shared"
    return dict(_build(ROOT, workers=workers))
