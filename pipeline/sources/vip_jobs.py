"""Towns whose careers site is DLGL's "VIP" (Victoriaville: recrutement.victoriaville.ca, Blainville: emplois.blainville.ca), checked
against the real pages on 2026-12-23. Neither site has a robots.txt (HTTP 404), so nothing is forbidden.

The first page ("/default", "Offres d'emploi") is drawn by script, so it is opened in a real browser (pipeline/browser.py) and scrolled,
because the table loads more rows as you go down. The table is all this reader takes: title, request number, category, competition number,
kind of work, place (Victoriaville), and the day the posting starts and ends (Blainville; Victoriaville shows only the start).
A posting has no address of its own: it opens only when its title is pressed. The owner decides about that for each site, so the board
shows these jobs without their text, and the link leads to the list. A job's key is the list's address and its request number.
Never requested: the sign-in ("Connexion"), profile and application pages. No HTTP happens in the parse function."""
import re

from bs4 import BeautifulSoup

from .. import browser
from ..fetch import FetchError, robots_allows as default_robots
from . import listed_jobs
from .listed_jobs import ParseError

ROW = "tr[recno]"


def _t(el):
    return " ".join(el.get_text(" ").split())


def _day(v):
    m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", v or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def _after(lines, label):
    """'No de concours : 2026-93' -> '2026-93'."""
    return next((m[1].strip() for x in lines if (m := re.search(rf"{label}\s*:\s*(.+?)(?: - Catégorie\b|$)", x))), None)


def parse_list(html: str, url: str) -> list:
    heads = {}                                       # column number -> its words, from both lines of the table's head
    table = next((t for t in BeautifulSoup(html, "html.parser").find_all("table") if "Titre de l'emploi" in _t(t)), None)
    for cell in table.select("thead [colidx]") if table else ():
        heads[cell["colidx"]] = f"{heads.get(cell['colidx'], '')} {_t(cell)}".strip()

    def column(pattern):
        return next((i for i, words in heads.items() if re.search(pattern, words)), None)
    at = {"title": column("^Titre"), "kind": column("^Type"), "place": column("Emplacement"), "posted": column("affichage"),
          "closing": column("^Fin$")}
    if at["title"] is None or at["posted"] is None:
        raise ParseError("the table of jobs was not found: the site layout may have changed")
    rows, used = [], set()
    for tr in table.select(ROW):
        cells = {td.get("colidx"): [x for x in (_t(s) for s in td.select("span[cor]")) if x] for td in tr.find_all("td", recursive=False)}
        said = {k: cells.get(i) or [] for k, i in at.items()}
        if not said["title"]:
            continue
        title, *facts = said["title"]
        number = _after(facts, "requête")
        if not number:
            raise ParseError(f"the job \"{title}\" has no request number: the site layout may have changed")
        if number in used:
            continue
        used.add(number)
        closing = " ".join(said["closing"]) or None
        rows.append({"url": f"{url}#{number}", "posting_url": url, "job_id": _after(facts, "concours") or number, "title": title,
                     "category": _after(facts, "Catégorie"), "employment_status": " ".join(said["kind"]) or None,
                     "location": f"{said['place'][-1]}, QC" if said["place"] else None, "posted_date": _day(" ".join(said["posted"])),
                     "closing_text": closing, "closing_date": _day(closing)})
    return rows


def fetch_source(source, out_root, *, robots_fn=default_robots, limit=None, render=None, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    kept, url = "Saved postings were kept unchanged.", source["url"]
    if not robots_fn(url):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    try:
        rows = parse_list((render or browser.pages)(url, wait_for=ROW, scroll_rows=ROW)[-1], url)
    except (FetchError, ParseError) as e:
        return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    return listed_jobs.save(source, out_root, rows, read=None, limit=limit,
                            note="Only the list is read, so these jobs have no posting text.")
