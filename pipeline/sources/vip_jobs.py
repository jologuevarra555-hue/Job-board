"""Towns whose careers site is DLGL's "VIP" (Victoriaville: recrutement.victoriaville.ca, Blainville: emplois.blainville.ca), checked
against the real pages on 2026-12-23. Neither site has a robots.txt (HTTP 404), so nothing is forbidden.

The first page ("/default", "Offres d'emploi") is drawn by script, so it is opened in a real browser (pipeline/browser.py) and scrolled,
because the table loads more rows as you go down. The table is all this reader takes: title, request number, category, competition number,
kind of work, place (Victoriaville), and the day the posting starts and ends (Blainville; Victoriaville shows only the start).
Pressing a title opens the posting without changing the address, but the posting's own "share" button names one that opens it directly:
"/rep.aspx?REQ_ID=<request number>&Language=2". That page is opened in the browser too, because its text stands in several frames;
nothing is pressed. It is also the link visitors get. A job's key is the list's address and its request number.
The University of Manitoba (viprecprod.ad.umanitoba.ca, checked 2026-12-30) has the same system in English, ten jobs a page: with
"paged" in sources.json the page numbers under the table are pressed, which the owner allowed for this site on 2026-12-30
(browser.MAY_PRESS). "job_url" names a job's own address where it is another one than "/rep.aspx".
Never requested: the sign-in ("Connexion"), profile and application pages. No HTTP happens in the parse functions."""
import re
from contextlib import ExitStack
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .. import browser
from ..fetch import FetchError, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

ROW = "tr[recno]"
NEXT_PAGE = '.pagingNumberContainer a[selected] + a[clk="1"]'         # the page number after the one that is open
MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
NOT_THE_POSTING = {"foire aux questions"}                    # a frame of the site's own menu


def _t(el):
    return " ".join(el.get_text(" ").split())


def _day(v):
    m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", v or "")
    if m:
        return f"{m[3]}-{m[2]}-{m[1]}"
    m = re.fullmatch(r"([A-Z][a-z]{2})/(\d\d)/(\d{4})", v or "")                      # Manitoba: "Dec/23/2026"
    return f"{m[3]}-{MONTHS[m[1].lower()]:02d}-{m[2]}" if m and m[1].lower() in MONTHS else None


def _place(said, province):
    """'Victoriaville' -> 'Victoriaville, QC'. Manitoba numbers its places: "Fort Garry Campus [011]" names no town (default_location is
    used), "Off Campus within Manitoba [033]" and "MANITOBA [001]" only the province, "Off Campus out of province [044]" neither."""
    if not said:
        return None
    name = re.sub(r"\s*\[\d+\]$", "", said[-1])
    if name == said[-1]:
        return f"{name}, {province}"
    return None if name.endswith("Campus") else "Manitoba" if name.lower().endswith("manitoba") else name


def _after(lines, label):
    """'No de concours : 2026-93' -> '2026-93'."""
    return next((m[1].strip() for x in lines if (m := re.search(rf"(?:{label})\s*:\s*(.+?)(?: - (?:Catégorie|Category)\b|$)", x))), None)


def parse_list(html: str, url: str, job_url: str = "/rep.aspx?REQ_ID={id}&Language=2", province: str = "QC") -> list:
    heads = {}                                       # column number -> its words, from both lines of the table's head
    table = next((t for t in BeautifulSoup(html, "html.parser").find_all("table") if re.search("Titre de l'emploi|Job Title", _t(t))), None)
    for cell in table.select("thead [colidx]") if table else ():
        heads[cell["colidx"]] = f"{heads.get(cell['colidx'], '')} {_t(cell)}".strip()

    def column(pattern):
        return next((i for i, words in heads.items() if re.search(pattern, words)), None)
    at = {"title": column("^Titre|^Job Title"), "kind": column("^Type|^Job Type"), "place": column("Emplacement|Location"),
          "posted": column("affichage|Posting Date"),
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
        number = _after(facts, "requête|Requisition No")
        if not number:
            raise ParseError(f"the job \"{title}\" has no request number: the site layout may have changed")
        if number in used:
            continue
        used.add(number)
        closing = " ".join(said["closing"]) or None
        rows.append({"url": f"{url}#{number}", "posting_url": urljoin(url, job_url.format(id=number)), "job_id": _after(facts, "concours") or number, "title": title,
                     "category": _after(facts, "Catégorie|Category"), "employment_status": " ".join(said["kind"]) or None,
                     "location": _place(said["place"], province), "posted_date": _day(" ".join(said["posted"])),
                     "closing_text": closing, "closing_date": _day(closing)})
    return rows


def parse_job(parts: list, number: str) -> dict:
    """parts: the page's HTML, then the HTML of each frame in it. The page has the facts in read-only fields, the frames the text."""
    soup = BeautifulSoup(parts[0], "html.parser")
    said = [(i.get("value") or "").strip() for i in soup.find_all("input")]
    if number not in said:
        raise ParseError(f"the page of request {number} does not show that job: it may have just closed")
    text = []
    for part in parts[1:]:
        body = BeautifulSoup(part, "html.parser").body
        t = html_to_text(str(body)) if body else ""
        if t and t.lower() not in NOT_THE_POSTING:
            text.append(t)
    end = soup.find(string=re.compile(r"^\s*Posting End Date"))     # Manitoba also says the day the work starts
    field = end.find_next("input") if end else None
    days = [d for d in map(_day, [(field.get("value") or "").strip()] if field else said) if d]        # "Fin de l'affichage", when the town says it
    return {"text": "\n".join(text) or None, "closing_date": days[0] if len(days) == 1 else None}


def fetch_source(source, out_root, *, robots_fn=default_robots, limit=None, render=None, visit=None, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    kept, url = "Saved postings were kept unchanged.", source["url"]
    if not robots_fn(url):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    try:
        shape = {k: source[k] for k in ("job_url", "province") if k in source}
        if source.get("paged"):
            if not browser.may_press(url):
                raise FetchError(f"{url}: the owner has not allowed pressing the page numbers on this site")
            seen = (render or browser.pages)(url, wait_for=ROW, next_button=NEXT_PAGE)
            rows = list({r["url"]: r for page in seen for r in parse_list(page, url, **shape)}.values())
        else:
            rows = parse_list((render or browser.pages)(url, wait_for=ROW, scroll_rows=ROW)[-1], url, **shape)
    except (FetchError, ParseError) as e:
        return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    with ExitStack() as stack:                                # one browser visit for all jobs, started by the first that needs it
        opened = []

        def read(row):
            if not robots_fn(row["posting_url"]):
                raise FetchError(f"{row['posting_url']}: blocked by robots.txt")
            if not opened:
                opened.append(stack.enter_context((visit or browser.visit)()))
            _, parts = opened[0].parts(row["posting_url"], wait_for="iframe")
            return parse_job(parts, row["url"].rpartition("#")[2])
        return listed_jobs.save(source, out_root, rows, read=read, limit=limit)
