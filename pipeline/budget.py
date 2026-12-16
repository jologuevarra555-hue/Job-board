"""A collection deadline local to each worker. Standalone collectors have no deadline."""
from contextvars import ContextVar

deadline = ContextVar("collection_deadline", default=None)


def exhausted():
    bound = deadline.get()
    if bound is None:
        return False
    clock, end = bound
    return clock() >= end
