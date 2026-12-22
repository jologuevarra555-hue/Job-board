"""Build the published copy of Job Finder (GitHub Pages), so it runs without a Codespace.

    python scripts/build_site.py <output folder>

The site is the job board (pipeline/board.py, ui/board.*): every open job from every employer, with its full posting text.

    index.html              the job board
    list.html               the same page, so older links (list.html#/job/...) still open their job
    ui/                     the board's script and style
    board.json              the jobs (public job postings; the site has no passkey since 2026-12-15), without their posting
                            text, so the board can show the list quickly
    text/00.json ... 31     the posting text, {job key: text}, in TEXT_PARTS files the board fetches after the list is on
                            screen (the part of a job someone opens first); each job in board.json names its "part"
    health.json             collection health for the owner's private dashboard (pipeline/health.py): per-employer
                            status counted from the saved files, which are public in the repository anyway
"""
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import health  # noqa: E402
from pipeline.board import Refusal, build_board  # noqa: E402

# The published pages use local assets. Only configured service access is added to connect-src. No
# inline script, so even a hostile job posting that slipped through could not run code (tests/test_security.py).
CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src \'self\'; script-src \'self\'; '
       'style-src \'self\' \'unsafe-inline\'; img-src \'self\' data:; font-src \'self\'; connect-src \'self\'; '
       'object-src \'none\'; base-uri \'none\'; form-action \'none\'; upgrade-insecure-requests">\n'
       '<meta name="referrer" content="strict-origin-when-cross-origin">')
UI_FILES = ("board.js", "board.css", "range.svg", "reasons.js", "account.js", "drive.js",
            "privacy.html", "look.js", "glass.css", "sky.js", "labour.js", "critters.js",
            "dm-sans.woff2", "fraunces.woff2", "italic.woff2", "fraunces.txt", "dm-sans.txt",
            "translate.js", "translate-engine.js", "translate-engine.gz", "translate-model.gz", "translate-words.gz",
            "translate-vocab.gz", "translate.txt")
# The public Firebase web key is supplied by Pages at build time. Local builds default to guest mode.
FIREBASE_PROJECT = "easy-job-find-841d9"
FIREBASE_API_KEY = os.environ.get("FIREBASE_WEB_API_KEY", "")
REPORTS = "AKfycbwYWXWkg7W4W8SclON0r_lsHTk92C5Neoa-yiUcXCxrx5M-4BFCr7ee2PXnBNQMBl3E"  # Public Apps Script deployment ID
INBOX = "AKfycbwhO1lIgW1M5d0bPuX6edDaMtAXPdIrrc7FyzMJyZfNLuKiuWz5syCyu-jchLZy8UVs"  # Owner-only Apps Script deployment ID
# Posting text is most of the board (35 of 40 MB): it is published apart from the list, in this many files.
TEXT_PARTS = 32
FILLED = re.compile(r"this position has been filled", re.I)   # board.js skips these for the desktop preview
# The server's addresses -> the published files (all at the top of the site). Most specific first.
LINKS = [('"/ui/', '"ui/'), ('"/"', '"./"')]
LEFTOVER = re.compile(r'(?:href|src)\s*[=:]\s*"/|fetch\("/(?!api/)|url\("/')
PAGES = {   # published name: source page
    "index.html": ROOT / "ui" / "board.html",
    "list.html": ROOT / "ui" / "board.html",
}


def replace_once(text: str, old: str, new: str, name: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"build_site: expected exactly one {old!r} in {name}; the page changed, update scripts/build_site.py")
    return text.replace(old, new)


def relink(text: str) -> str:
    for old, new in LINKS:
        text = text.replace(old, new)
    return text


def design_version() -> str:
    """Invalidate the stylesheet and its dependencies together on design changes."""
    digest = hashlib.sha256()
    for name in UI_FILES:
        if name.endswith((".css", ".svg", ".woff2")) or name in ("look.js", "sky.js", "labour.js", "critters.js"):
            digest.update((ROOT / "ui" / name).read_bytes())
    return digest.hexdigest()[:16]


def page(src: Path) -> str:
    """One page, ready to publish: reads the jobs from board.json, with the site's CSP."""
    s = relink(src.read_text(encoding="utf-8"))
    s = replace_once(s, '<html lang="en">', '<html lang="en" data-board="board.json">', src.name)
    s = replace_once(s, 'href="ui/board.css"', f'href="ui/board.css?v={design_version()}"', src.name)
    script_version = hashlib.sha256((ROOT / "ui" / "board.js").read_bytes()).hexdigest()[:16]
    s = replace_once(s, 'src="ui/board.js"', f'src="ui/board.js?v={script_version}"', src.name)
    s = replace_once(s, 'src="ui/look.js"', f'src="ui/look.js?v={design_version()}"', src.name)
    policy = CSP
    if FIREBASE_API_KEY:
        if not (re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", FIREBASE_PROJECT)
                and re.fullmatch(r"AIza[\w-]{35}", FIREBASE_API_KEY)):
            raise ValueError("Invalid Firebase web configuration")
        s = s.replace('data-board="board.json"', f'data-board="board.json" data-project="{FIREBASE_PROJECT}" data-api-key="{FIREBASE_API_KEY}"')
        policy = policy.replace("script-src 'self'", "script-src 'self' https://www.gstatic.com/firebasejs/ https://apis.google.com")
        policy = policy.replace("connect-src 'self'", "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com https://firestore.googleapis.com "
                                "https://www.googleapis.com/drive/v3/ https://www.googleapis.com/upload/drive/v3/")
        policy = policy.replace("object-src", f"frame-src https://{FIREBASE_PROJECT}.firebaseapp.com; object-src")
    if REPORTS or INBOX:
        if REPORTS == INBOX or not all(re.fullmatch(r"[A-Za-z0-9_-]{20,200}", v) for v in (REPORTS, INBOX)):
            raise ValueError("Two separate Apps Script deployment IDs are required")
        base = "https://script.google.com/macros/s/"
        policy = policy.replace("connect-src 'self'", "connect-src 'self' " + base + REPORTS +
                                "/exec https://script.googleusercontent.com")
        s = s.replace('data-board="board.json"', f'data-board="board.json" data-reports="{base}{REPORTS}/exec" '
                     f'data-inbox="{base}{INBOX}/exec"')
    return replace_once(s, '<meta charset="utf-8">', '<meta charset="utf-8">\n' + policy, src.name)


def split_text(data: dict, out: Path) -> dict:
    """The board as published: each job's posting text moved to text/NN.json, the job keeping its part number
    ("part") and, when its posting says it has been filled, "filled". A job always lands in the same part (by its key),
    and a part's address carries a hash of its contents, so an unchanged part is not downloaded again, and the
    published site (scripts/site_changed.py) only changes when some text does."""
    parts = [{} for _ in range(TEXT_PARTS)]
    jobs = []
    for job in data["jobs"]:
        job = dict(job)
        text = job.pop("description", None)
        if text:
            n = int(hashlib.sha256(job["key"].encode("utf-8")).hexdigest()[:8], 16) % TEXT_PARTS
            parts[n][job["key"]] = text
            job["part"] = n
            if FILLED.search(text):
                job["filled"] = True
        jobs.append(job)
    (out / "text").mkdir(exist_ok=True)
    urls = []
    for n, part in enumerate(parts):
        body = json.dumps(part, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        (out / "text" / f"{n:02d}.json").write_bytes(body)
        urls.append(f"text/{n:02d}.json?v={hashlib.sha256(body).hexdigest()[:12]}")
    return {**data, "jobs": jobs, "text": urls}


def build(out: Path) -> dict:
    try:
        data = build_board(ROOT)
    except Refusal as e:
        raise SystemExit(f"build_site: {e}")

    if out.exists():
        shutil.rmtree(out)
    (out / "ui").mkdir(parents=True)
    for name, src in PAGES.items():
        (out / name).write_text(page(src), encoding="utf-8")
    for name in UI_FILES:
        dest = out / "ui" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.suffix in (".js", ".css"):
            text = relink((ROOT / "ui" / name).read_text(encoding="utf-8")).replace('url("ui/fonts/', 'url("fonts/')
            if dest.suffix == ".css":
                version = design_version()
                for asset in UI_FILES:
                    if asset.endswith((".svg", ".woff2")):
                        text = text.replace(f'url("{asset}")', f'url("{asset}?v={version}")')
            dest.write_text(text, encoding="utf-8")
        else:
            shutil.copyfile(ROOT / "ui" / name, dest)
    for f in [*out.glob("*.html"), *(out / "ui").glob("*.js"), *(out / "ui").glob("*.css")]:
        bad = LEFTOVER.search(f.read_text(encoding="utf-8"))
        if bad:
            raise SystemExit(f"build_site: {f.relative_to(out)} still links to {bad.group(0)!r}, which breaks on GitHub Pages")
    (out / ".nojekyll").write_text("")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    labour = ROOT / "data" / "labour.json"      # Statistics Canada figures (pipeline/labour.py), when saved
    if labour.is_file():
        shutil.copyfile(labour, out / "labour.json")
    with open(out / "board.json", "w", encoding="utf-8") as f:
        json.dump(split_text(data, out), f, ensure_ascii=False, separators=(",", ":"))
    try:       # the dashboard's Collection health tab; a problem here must never stop the job board from publishing
        report = health.report(ROOT, data=data)
        (out / "health.json").write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"build_site: health.json skipped ({type(e).__name__}: {e})", file=sys.stderr)
    return data


def main(argv):
    if len(argv) not in (1, 2):           # an older workflow also passed a profile first; it is not read
        print(__doc__.split("\n\n")[1])
        return 2
    data = build(Path(argv[-1]))
    per = ", ".join(f"{s['name']} {s['count']}" for s in data["sources"])
    print(f"Built the site: {data['count']} open jobs, {data['with_text']} with posting text ({per}), {data['made']} Edmonton time.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
