"""Build the example site for employers: a short letter that asks to list their jobs, with a working example of Job Finder in it.

    python mock/build.py <output folder>

The example is the real job board (ui/board.*, built the way scripts/build_site.py builds it) with 800,000 made-up SAMPLE jobs across
Canada, which sample.js makes in the visitor's browser. Nothing here is published by the Publish site workflow.

    index.html, letter.css, letter.js    the letter
    example/                             the job board
        sample.js                        makes the jobs, and explains what sign-in and links would do on the real site
        samples.json                     the made-up kinds of employers and the jobs they offer
        towns.json                       the towns, and each one's share of the jobs (from the real board, 2026-12-29, evened out)
"""
import gzip
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import build_site as site  # noqa: E402

NOT_NEEDED = ("translate", "account.js", "drive.js", "reasons.js")        # no French postings, sign-in or reports here
BOARD = [   # what the example's copy of board.js does differently: each must be found exactly once, so a change there is noticed here
    ('"ui/towns.gz", {}, true', '"ui/towns.json", {}, false'),            # some hosts turn packed files away
    ("  function unpack(c, board) {\n", "  function unpack(c, board) {\n    if (c.make) return c.make;\n"),
    ("const wordsOf = j => j._s ??= [", "const wordsOf = j => ["),        # 800,000 kept texts would fill a phone's memory
    ("    warmUp();\n", ""),
    ("`${state.data.open} open jobs from ${state.data.sources.length} employers`",
     '`${state.data.open.toLocaleString("en-CA")} SAMPLE jobs from ${state.data.sources.length.toLocaleString("en-CA")} SAMPLE employers`'),
    ('"1 job" : `${list.length} jobs`)', '"1 job" : `${list.length.toLocaleString("en-CA")} jobs`)'),
]


def edit(path: Path, *changes):
    text = path.read_text(encoding="utf-8")
    for old, new in changes:
        text = site.replace_once(text, old, new, path.name)
    path.write_text(text, encoding="utf-8")


def build(out: Path):
    if out.exists():
        shutil.rmtree(out)
    example, ui = out / "example", out / "example" / "ui"
    site.write_interface(example)
    for extra in [example / "list.html", example / ".nojekyll", example / "robots.txt",
                  *(f for f in ui.iterdir() if f.name.startswith(NOT_NEEDED))]:
        extra.unlink()
    page = (example / "index.html").read_text(encoding="utf-8")
    page = re.sub(r' data-(?:reports|inbox)="[^"]*"', "", page)                                  # nothing is sent from the example
    page = re.sub(r" https://script\.google(?:usercontent)?\.com[^ ;]*", "", page)
    (example / "index.html").write_text(page, encoding="utf-8")
    edit(example / "index.html", ('<script src="ui/look.js', '<script src="sample.js"></script>\n<script src="ui/look.js'))
    edit(ui / "board.js", *BOARD)
    # The real board hides itself inside another page, to protect signed-in visitors. The example has no sign-in, and the letter shows it
    # in a frame.
    edit(ui / "look.js", ("if (window.top !== window.self) {", "if (false) {"))
    (ui / "towns.json").write_bytes(gzip.decompress((ui / "towns.gz").read_bytes()))
    (ui / "towns.gz").unlink()
    shutil.copyfile(ROOT / "data" / "labour.json", example / "labour.json")
    for name in ("sample.js", "samples.json", "towns.json"):
        shutil.copyfile(HERE / name, example / name)
    for name in ("index.html", "letter.css", "letter.js"):
        shutil.copyfile(HERE / name, out / name)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]))
    print(f"Built the example site in {sys.argv[1]}")
