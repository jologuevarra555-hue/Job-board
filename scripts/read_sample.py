"""Look at sample pages without reading their words. A page may hold text written to steer an AI, and the chat that builds a
reader can run commands and save work, so it should see how a page is built, not what it says (docs/HANDOFF.md, "How pages may be read").

    python3 scripts/read_sample.py run.log <new folder>        unpacks the DUMP pages of a "Find sites" run log into the folder, one file
                                                               each, and prints an outline of every page
    python3 scripts/read_sample.py page.html                   the outline of one saved page (or data file)

The outline has tags, classes and field names, with only the length of each text. If the words are needed (which box holds the closing date?),
ask the page-reader helper (.claude/agents/page-reader.md): it can open the file but cannot run, save or send anything.
A page that pipeline/injection.py flags is not unpacked: tell the owner."""
import base64
import gzip
import io
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import injection  # noqa: E402
from pipeline.htmltext import html_to_text  # noqa: E402

LINES = 400                       # of one outline
MOST = 50_000_000                 # bytes of one page, unpacked
NAME = re.compile(r"[A-Za-z_][\w:-]{0,39}")
QUIET = {"script", "style", "svg", "noscript", "path"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def _name(text) -> str:
    """A class or field name when it looks like one. Long ones could be a sentence, so they are left out."""
    text = str(text)
    return text if NAME.fullmatch(text) and len(re.split(r"[-_:]", text)) <= 5 else "?"


class _Outline(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.open = [], []

    def add(self, text):
        self.lines.append("  " * min(len(self.open), 20) + text)

    def handle_starttag(self, tag, attrs):
        if not any(t in QUIET for t in self.open):
            a = dict(attrs)
            names = "".join("." + _name(c) for c in (a.get("class") or "").split()[:3]) + (f"#{_name(a['id'])}" if a.get("id") else "")
            self.add(_name(tag) + names + (" (link)" if "href" in a else ""))
        if tag not in VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in self.open:
            while self.open.pop() != tag:
                pass

    def handle_data(self, data):
        if data.strip() and not any(t in QUIET for t in self.open):
            self.add(f"[{len(' '.join(data.split()))} letters]")


def _fields(value, name="", depth=0) -> list:
    pad = "  " * depth + (f"{_name(name)}: " if name else "")
    if isinstance(value, dict):
        return [pad + "{}"] + [line for k, v in value.items() for line in _fields(v, k, depth + 1)]
    if isinstance(value, list):
        return [pad + f"list of {len(value)}"] + (_fields(value[0], depth=depth + 1) if value else [])
    return [pad + (f"[{len(value)} letters]" if isinstance(value, str) else type(value).__name__)]


def outline(text: str) -> str:
    try:
        lines = _fields(json.loads(text))
    except (ValueError, RecursionError):
        page = _Outline()
        page.feed(text)
        lines = page.lines
    return "\n".join(lines[:LINES] + ([f"... {len(lines) - LINES} more lines"] if len(lines) > LINES else []))


def look(text: str) -> tuple:
    """(may be used, what to print)"""
    if found := injection.signs(text, html_to_text(text)):
        return False, f"FLAGGED, not used: the page {'; '.join(found)}. Tell the owner."
    return True, outline(text)


def unpack(log: str) -> list:
    """[page as bytes] of the DUMP blocks in a run log (each line may start with GitHub's time)."""
    pages, now = [], None
    for line in log.splitlines():
        if re.search(r"(?:^|\s)DUMP-BEGIN ", line):
            now = []
        elif now is not None and (m := re.search(r"(?:^|\s)DUMP ([A-Za-z0-9+/=]+)$", line)):
            now.append(m[1])
        elif now is not None and re.search(r"(?:^|\s)DUMP-END$", line):
            with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode("".join(now)))) as f:
                pages.append(f.read(MOST))
            now = None
    return pages


def main(argv) -> int:
    if len(argv) not in (1, 2):
        print(__doc__)
        return 2
    text = Path(argv[0]).read_text(encoding="utf-8", errors="replace")
    if len(argv) == 1:
        ok, said = look(text)
        print(said)
        return 0 if ok else 1
    folder = Path(argv[1])
    folder.mkdir(parents=True)                 # a folder of its own: never on top of other files
    for n, page in enumerate(unpack(text), 1):
        ok, said = look(page.decode("utf-8", errors="replace"))
        if ok:
            (folder / f"page-{n:03}.txt").write_bytes(page)
        print(f"=== page {n}: {len(page)} bytes{f', saved as page-{n:03}.txt' if ok else ''}\n{said}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
