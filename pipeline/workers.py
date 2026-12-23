"""Sharing long work between all of the computer's processors, so publishing keeps up as the board grows
(GitHub gives the Publish site workflow 10 minutes and four processors).

    spread(work, items, shared)     [work(item, shared) for item in items], in the same order

The helper processes are copies of this one ("fork"), so they see the items without anything being sent to them; only the
answers travel back. Where that is not possible (Windows), or for a few items, the work is simply done here."""
import gc
import multiprocessing
import os

FEW = 2000                 # below this many items, starting helpers takes longer than the work
_job = None                # what the helpers work on: (work, items, shared)


def _some(span):
    work, items, shared = _job
    return [work(item, shared) for item in items[span[0]:span[1]]]


def spread(work, items: list, shared=None, workers=None, few=FEW) -> list:
    global _job
    workers = workers or os.cpu_count() or 1
    if workers < 2 or len(items) < max(few, 2) or "fork" not in multiprocessing.get_all_start_methods():
        return [work(item, shared) for item in items]
    size = max(1, min(500, len(items) // (workers * 4)))
    spans = [(at, at + size) for at in range(0, len(items), size)]
    _job = (work, items, shared)
    gc.freeze()            # the copies then share this memory instead of each getting their own
    try:
        with multiprocessing.get_context("fork").Pool(workers) as pool:
            return [answer for part in pool.imap(_some, spans) for answer in part]
    finally:
        _job = None
        gc.unfreeze()
