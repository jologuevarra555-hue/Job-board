"""The page for employers, published at /employers/: a letter that asks to list their jobs, with a working example of Job Finder in it.

scripts/build_site.py adds it to every build, also while the owner hides the real jobs. To look at it alone:

    python scripts/employers_page.py <output folder>

The example is the real job board (ui/board.*) with 800,000 made-up SAMPLE jobs across Canada, which sample.js makes in the visitor's
browser. None of the real jobs are in it. The sources are in ui/employers/:

    index.html, letter.css, letter.js    the letter
    map-*.webp                           pictures of the example's map, for light and dark, wide screens and phones
    sample.js                            makes the jobs, and explains what sign-in and links would do on the real site
    samples.json                         the made-up kinds of employers and the jobs they offer
    towns.json                           the towns, and each one's share of the jobs (from the real board, 2026-12-29, evened out)
"""
import gzip
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "ui" / "employers"

MAPS = ("map-light.webp", "map-dark.webp", "map-phone-light.webp", "map-phone-dark.webp")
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
        if text.count(old) != 1:
            raise ValueError(f"expected exactly one {old!r} in {path.name}; the page changed, update scripts/employers_page.py")
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def add(write_board, out: Path, labour: Path):
    """Write the page into the folder out. write_board is the one in scripts/build_site.py."""
    if out.exists():
        shutil.rmtree(out)
    example, ui = out / "example", out / "example" / "ui"
    write_board(example, services=False)                              # nothing is sent from the example, and nobody signs in
    for extra in [example / "list.html", *(f for f in ui.iterdir() if f.name.startswith(NOT_NEEDED))]:
        extra.unlink()
    edit(example / "index.html", ('<script src="ui/look.js', '<script src="sample.js"></script>\n<script src="ui/look.js'))
    edit(ui / "board.js", *BOARD)
    # The real board hides itself inside another page, to protect signed-in visitors. The example has no sign-in, and the letter shows it
    # in a frame.
    edit(ui / "look.js", ("if (window.top !== window.self) {", "if (false) {"))
    (ui / "towns.json").write_bytes(gzip.decompress((ui / "towns.gz").read_bytes()))
    (ui / "towns.gz").unlink()
    if labour.is_file():
        shutil.copyfile(labour, example / "labour.json")
    for name in ("sample.js", "samples.json", "towns.json"):
        shutil.copyfile(SOURCE / name, example / name)
    for name in ("index.html", "letter.css", "letter.js", *MAPS):
        shutil.copyfile(SOURCE / name, out / name)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.path.insert(0, str(ROOT))
    from scripts import build_site
    add(build_site.write_board, Path(sys.argv[1]), ROOT / "data" / "labour.json")
    print(f"Built the page for employers in {sys.argv[1]}")
