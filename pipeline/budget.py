"""A collection deadline local to each worker. Standalone collectors have no deadline."""
import time
from contextlib import contextmanager
from contextvars import ContextVar

deadline = ContextVar("collection_deadline", default=None)


def exhausted():
    bound = deadline.get()
    if bound is None:
        return False
    clock, end = bound
    return clock() >= end


@contextmanager
def at_most(seconds):
    """No more than so many seconds for what is read inside, and never more than was left."""
    clock, end = deadline.get() or (time.monotonic, float("inf"))
    token = deadline.set((clock, min(end, clock() + seconds)))
    try:
        yield
    finally:
        deadline.reset(token)
