"""Build the published copy of Job Finder (GitHub Pages), so it runs without a Codespace.

    python scripts/build_site.py <output folder>

The site is the job board (pipeline/board.py, ui/board.*): every open job from every employer, with its full posting text.

    index.html              the job board
    list.html               the same page, so older links (list.html#/job/...) still open their job
    ui/                     the board's script and style
    board.json              the board and its first jobs (public job postings; the site has no passkey since 2026-12-15) as
                            columns, without their posting text, so the list shows at once
    board/001.json ...      the rest of the jobs, a few thousand to a file; newest.json is their order for "New posts"
    text/000.json ...       the posting text, {job key: text}, in many small files: the page fetches the one it needs when a
                            job is opened
    search/000.json ...     which jobs' posting text has which word: the page fetches the one it needs when someone searches
                            (all of these are made by pipeline/site_data.py, which picks the number of files and how they are
                            packed from the size of the site, anew each time)
    employers/              the letter to employers with 800,000 made-up jobs (scripts/employers_page.py), also while jobs are hidden
    showing.txt             "yes", or "no" while the owner has hidden every job (below): the private dashboard reads it
    employer-choices.txt    a fingerprint of the owner's choices per employer (below): the dashboard sees whether they are live
    health.json             collection health for the owner's private dashboard (pipeline/health.py): per-employer
                            status counted from the saved files, which are public in the repository anyway

With BOARD_HIDDEN=yes (the owner's switch on the private dashboard, kept in the repository variable JF_BOARD_HIDDEN) the site is
published without a single job, employer name or health report. The saved jobs in data/ are not touched, and collection goes on.
EMPLOYER_CHOICES (the variable JF_EMPLOYER_CHOICES) takes single employers off the board: see pipeline/employer_choices.py.
"""
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import emptied, employer_choices, health, injection, site_check  # noqa: E402
from pipeline.board import DISPLAY_ZONE, PROVINCE_NAMES, Refusal, build_board, get_today  # noqa: E402
from pipeline.site_data import advice, publish  # noqa: E402
from scripts import employers_page  # noqa: E402

# The published pages use local assets. Only configured service access is added to connect-src. No
# inline script, so even a hostile job posting that slipped through could not run code (tests/test_security.py).
CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src \'self\'; script-src \'self\'; '
       'style-src \'self\' \'unsafe-inline\'; img-src \'self\' data:; font-src \'self\'; connect-src \'self\'; '
       'object-src \'none\'; base-uri \'none\'; form-action \'none\'; upgrade-insecure-requests">\n'
       '<meta name="referrer" content="strict-origin-when-cross-origin">')
UI_FILES = ("board.js", "map.js", "mapart.js", "clusters.js", "canada.json", "map-detail.json", "towns.gz",
            "streets.js", "vector-tile.js",
            "board.css", "range.svg", "reasons.js", "account.js", "drive.js",
            "privacy.html", "look.js", "glass.css", "care.js", "smooth.js", "sky.js", "labour.js", "critters.js",
            "dm-sans.woff2", "fraunces.woff2", "italic.woff2", "fraunces.txt", "dm-sans.txt",
            "translate.js", "translate-engine.js", "translate-engine.gz", "translate-model.gz", "translate-words.gz",
            "translate-vocab.gz", "translate.txt")
# The owner's computer leaves the note of jobs that were taken down here, minutes after it saw that (branch "gone" of job-inbox)
GONE = "https://raw.githubusercontent.com/jologuevarra555-hue/job-inbox/gone/"
# The public Firebase web key is supplied by Pages at build time. Local builds default to guest mode.
FIREBASE_PROJECT = "easy-job-find-841d9"
FIREBASE_API_KEY = os.environ.get("FIREBASE_WEB_API_KEY", "")
BOARD_HIDDEN = os.environ.get("BOARD_HIDDEN", "").strip().lower() == "yes"
EMPLOYER_CHOICES = os.environ.get("EMPLOYER_CHOICES", "")
PROJECT_KB = os.environ.get("PROJECT_KB", "")            # the project's size as GitHub counts it, from publish-site.yml
REPORTS = "AKfycbwYWXWkg7W4W8SclON0r_lsHTk92C5Neoa-yiUcXCxrx5M-4BFCr7ee2PXnBNQMBl3E"  # Public Apps Script deployment ID
INBOX = "AKfycbwhO1lIgW1M5d0bPuX6edDaMtAXPdIrrc7FyzMJyZfNLuKiuWz5syCyu-jchLZy8UVs"  # Owner-only Apps Script deployment ID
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
        if name.endswith((".css", ".svg", ".woff2")) or name in ("look.js", "care.js", "smooth.js", "sky.js", "labour.js", "critters.js"):
            digest.update((ROOT / "ui" / name).read_bytes())
    return digest.hexdigest()[:16]


def page(src: Path, services=True) -> str:
    """One page, ready to publish: reads the jobs from board.json, with the site's CSP. Without services: no sign-in, no reports."""
    s = relink(src.read_text(encoding="utf-8"))
    s = replace_once(s, '<html lang="en">', '<html lang="en" data-board="board.json">', src.name)
    s = replace_once(s, 'href="ui/board.css"', f'href="ui/board.css?v={design_version()}"', src.name)
    script_version = hashlib.sha256((ROOT / "ui" / "board.js").read_bytes()).hexdigest()[:16]
    s = replace_once(s, 'src="ui/board.js"', f'src="ui/board.js?v={script_version}"', src.name)
    s = replace_once(s, 'src="ui/look.js"', f'src="ui/look.js?v={design_version()}"', src.name)
    policy = CSP
    if services:                                 # the jobs that were taken down since this was published (ui/board.js, takeDown)
        s = s.replace('data-board="board.json"', f'data-board="board.json" data-gone="{GONE}gone.json"')
        policy = policy.replace("connect-src 'self'", "connect-src 'self' " + GONE)
    if FIREBASE_API_KEY and services:
        if not (re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", FIREBASE_PROJECT)
                and re.fullmatch(r"AIza[\w-]{35}", FIREBASE_API_KEY)):
            raise ValueError("Invalid Firebase web configuration")
        s = s.replace('data-board="board.json"', f'data-board="board.json" data-project="{FIREBASE_PROJECT}" data-api-key="{FIREBASE_API_KEY}"')
        policy = policy.replace("script-src 'self'", "script-src 'self' https://www.gstatic.com/firebasejs/ https://apis.google.com "
                                "https://accounts.google.com/gsi/client")
        policy = policy.replace("style-src 'self'", "style-src 'self' https://accounts.google.com/gsi/style")
        policy = policy.replace("connect-src 'self'", "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com https://firestore.googleapis.com "
                                "https://www.googleapis.com/drive/v3/ https://www.googleapis.com/upload/drive/v3/ https://accounts.google.com/gsi/")
        policy = policy.replace("object-src", f"frame-src https://{FIREBASE_PROJECT}.firebaseapp.com https://accounts.google.com/gsi/; object-src")
    if (REPORTS or INBOX) and services:
        if REPORTS == INBOX or not all(re.fullmatch(r"[A-Za-z0-9_-]{20,200}", v) for v in (REPORTS, INBOX)):
            raise ValueError("Two separate Apps Script deployment IDs are required")
        base = "https://script.google.com/macros/s/"
        policy = policy.replace("connect-src 'self'", "connect-src 'self' " + base + REPORTS +
                                "/exec https://script.googleusercontent.com")
        s = s.replace('data-board="board.json"', f'data-board="board.json" data-reports="{base}{REPORTS}/exec" '
                     f'data-inbox="{base}{INBOX}/exec"')
    return replace_once(s, '<meta charset="utf-8">', '<meta charset="utf-8">\n' + policy, src.name)


def minutes_allowed(root: Path = ROOT) -> int:
    """How long GitHub lets the Publish site workflow run (its timeout-minutes), read from the workflow itself so the warning below
    always goes with the real timer."""
    try:
        return int(re.search(r"^    timeout-minutes: (\d+)", (root / ".github/workflows/publish-site.yml").read_text(encoding="utf-8"), re.M)[1])
    except (OSError, TypeError):
        return 10


def slow(seconds: float, allowed: int) -> list:
    """The note for the owner when building takes more than 60% of the time it gets, in the form of site_data.advice."""
    if seconds <= allowed * 60 * .6:
        return []
    return [{"title": "Publishing the site is getting slow",
             "why": f"It takes {seconds / 60:.0f} of the {allowed} minutes GitHub gives it. Past that, the site stops being updated (it stays "
                    "online). Ask a chat to raise timeout-minutes in publish-site.yml; it is free, and GitHub allows up to 360."}]


def history(kilobytes: str) -> list:
    """The note for the owner when the project with all its old versions passes 700 of the 1,000 MB GitHub recommends for a project
    that publishes a site. The workflow passes the size GitHub itself counts (PROJECT_KB); without it there is no note."""
    if not kilobytes.isdigit() or int(kilobytes) < 700_000:
        return []
    return [{"title": "The project's history is getting large",
             "why": f"GitHub counts {int(kilobytes) // 1000:,} MB with every old version, and recommends up to 1,000 MB. Nothing stops at "
                    "that point. Ask a chat to stop keeping old copies of the job lists (data/normalized and data/matches), which can "
                    "be worked out again at any time."}]


def write_interface(out: Path, showing=True):
    """Render the current pages and assets alongside the generated job files."""
    write_board(out)
    (out / "showing.txt").write_text("yes\n" if showing else "no\n", encoding="ascii")
    (out / "employer-choices.txt").write_text(employer_choices.fingerprint(EMPLOYER_CHOICES) + "\n", encoding="ascii")
    (out / ".nojekyll").write_text("")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    try:       # a problem with this page must never stop the job board from publishing (tests/test_site.py builds it before every merge)
        labour = ROOT / "data" / "labour.json"          # not downloaded when saved job files are used again: then it is among those
        employers_page.add(write_board, out / "employers", labour if labour.is_file() else out / "labour.json")
    except (Exception, SystemExit) as e:  # noqa: BLE001
        shutil.rmtree(out / "employers", ignore_errors=True)
        print(f"::warning title=The page for employers is missing::{type(e).__name__}: {e}")


def write_board(out: Path, services=True):
    (out / "ui").mkdir(parents=True)
    for name, src in PAGES.items():
        (out / name).write_text(page(src, services), encoding="utf-8")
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


def hidden_board() -> dict:
    """The board while the owner hides every job: the shape of build_board, with nothing in it. ui/board.js says so on the page."""
    return {"kind": "board", "paused": True, "made": datetime.now(ZoneInfo(DISPLAY_ZONE)).strftime("%Y-%m-%d %H:%M"),
            "today": get_today(None, ROOT).isoformat(), "count": 0, "with_text": 0, "sources": [], "unsorted": [],
            "provinces": PROVINCE_NAMES, "locations": [], "jobs": [], "hidden": []}


def build_hidden(out: Path) -> dict:
    if out.exists():
        shutil.rmtree(out)
    write_interface(out, showing=False)
    labour = ROOT / "data" / "labour.json"
    if labour.is_file():
        shutil.copyfile(labour, out / "labour.json")
    data = hidden_board()
    data["fit"] = publish(data, out)
    return data


def build(out: Path) -> dict:
    began = time.monotonic()
    try:
        choices = employer_choices.parse(EMPLOYER_CHOICES)
    except ValueError as e:       # stop: the site stays as it is, and nobody the owner hid comes back by accident
        raise SystemExit(f"build_site: the owner's choices per employer (JF_EMPLOYER_CHOICES) could not be read ({e}). Nothing was published.")
    try:
        data = build_board(ROOT, workers=None)
    except Refusal as e:
        raise SystemExit(f"build_site: {e}")

    if out.exists():
        shutil.rmtree(out)
    write_interface(out)
    labour = ROOT / "data" / "labour.json"      # Statistics Canada figures (pipeline/labour.py), when saved
    if labour.is_file():
        shutil.copyfile(labour, out / "labour.json")
    everything = data                                # collection health also covers the employers visitors do not see
    data = employer_choices.only_shown(data, json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))["sources"], choices)
    data = {**data, "fit": publish(data, out)}       # a copy: the board itself stays as it came, or building it again would publish "fit"
    try:       # the dashboard's Collection health tab; a problem here must never stop the job board from publishing
        report = health.report(ROOT, data=everything)
        report["recommendations"][:0] = (injection.to_review(data["hidden"]) + site_check.to_review(ROOT) + emptied.to_review(ROOT) + advice(data["fit"])
                                           + slow(time.monotonic() - began, minutes_allowed())
                                           + history(PROJECT_KB))
        (out / "health.json").write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"build_site: health.json skipped ({type(e).__name__}: {e})", file=sys.stderr)
    return data


def main(argv):
    if len(argv) not in (1, 2):           # an older workflow also passed a profile first; it is not read
        print(__doc__.split("\n\n")[1])
        return 2
    if BOARD_HIDDEN:
        build_hidden(Path(argv[-1]))
        print("Built the site with every job hidden (the owner's switch on the private dashboard, JF_BOARD_HIDDEN).")
        return 0
    began = time.monotonic()
    data = build(Path(argv[-1]))
    took, fit = time.monotonic() - began, data["fit"]
    per = ", ".join(f"{s['name']} {s['count']}" for s in data["sources"])
    print(f"Built the site: {data['count']} open jobs, {data['with_text']} with posting text ({per}), {data['made']} Edmonton time.")
    print(f"Set up for {fit['jobs']:,} jobs: the list in {fit['listFiles']} files, posting text in {fit['textFiles']}, "
          f"search in {fit['searchFiles']}{', all packed' if fit['packed'] else ''} ({fit['splitWords']} large groups of words split up). "
          f"{fit['size'] // 10**6} MB of the {fit['limit'] // 10**6} MB GitHub allows; room for about {int(fit['roomFor']):,} jobs. "
          f"Took {took:.0f} seconds.")
    if data["unsorted"]:
        print("Shown as private in Job Lens, but on no list that says so (pipeline/categories.py): " + ", ".join(data["unsorted"]))
    for note in injection.to_review(data["hidden"]) + site_check.to_review(ROOT) + emptied.to_review(ROOT) + advice(fit) + slow(took, minutes_allowed()) + history(PROJECT_KB):
        print(f"::warning title={note['title']}::{note['why']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
