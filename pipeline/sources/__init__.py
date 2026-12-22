"""The readers, by the name sources.json gives them in "adapter": the name of the reader's own file in this folder.

A new reader is only a new file here with a fetch_source (or parse_listing) function. There is no list to add it to, so
chats that add readers at the same time don't change the same file.
"""
from importlib import import_module
from pkgutil import iter_modules

_FILES = {m.name: import_module(f"{__name__}.{m.name}") for m in iter_modules(__path__)}
ADAPTERS = {name: m for name, m in _FILES.items() if hasattr(m, "fetch_source") or hasattr(m, "parse_listing")}
