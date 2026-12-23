"""Government of New Brunswick (https://www.ere.gnb.ca/competition.aspx, "Open Competitions"), checked against the real page of
2026-12-22. The site has no robots.txt (HTTP 404), so nothing is forbidden.

One plain table (dgCompetition) lists every open competition: title, competition number, department code, place, closing date.
That table is all this reader takes. A posting has no address of its own: it opens only when its title is pressed in the list, which
sends the page's form back. The owner decides about that for each site, so the board shows these jobs without their text, and the
link leads to the list. A job's key is the list's address and its competition number.
Never requested: CompetitionStatus.aspx (closed competitions back to 2015) and the sign-in pages.
The department codes ("DTI") are left out: the page that explained them is gone (HTTP 404). No HTTP happens in the parse functions."""
import re
import time

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from . import listed_jobs
from .listed_jobs import ParseError

COLUMNS = {"title": "competition title", "number": "competition no.", "place": "location", "closing": "closing date"}
# "Fredericton Bus Repair Facility", "Robinsonville Division": the town is what stands before these words
WORKPLACE = re.compile(r"\s+(?:(?:heavy|bus)\s+)?(?:repair facility|division|district)$", re.I)
ANYWHERE = re.compile(r"\b(?:various|multiple|flexible)\b|^(?:new brunswick|nb)$", re.I)


def _t(el):
    return " ".join(el.get_text(" ").split())


def place(written: str) -> str:
    """'Tide Head Repair Facility' -> 'Tide Head, NB'. "Various locations" names no town: the province is all that is known."""
    if not written or ANYWHERE.search(written):
        return "New Brunswick"
    return f"{WORKPLACE.sub('', written)}, NB"


def parse_list(html: str, url: str) -> list:
    table = BeautifulSoup(html, "html.parser").select_one("table#dgCompetition")
    lines = [[_t(c) for c in tr.find_all(["td", "th"], recursive=False)] for tr in table.find_all("tr")] if table else []
    heads = [h.lower() for h in lines[0]] if lines else []
    if not all(name in heads for name in COLUMNS.values()):
        raise ParseError("the table of open competitions was not found: the site layout may have changed")
    at = {k: heads.index(name) for k, name in COLUMNS.items()}
    rows, used = [], set()
    for cells in lines[1:]:
        if len(cells) != len(heads):
            continue                                      # the table's own page numbers, should it ever have them
        title, number, where, closing = (cells[at[k]] for k in COLUMNS)
        if not title:
            continue
        said = number if re.search(r"\d", number) else ""                      # "N/A"
        key = base = re.sub(r"[^a-z0-9]+", "-", (said or title).lower()).strip("-")
        n = 1
        while key in used:
            n += 1
            key = f"{base}-{n}"
        used.add(key)
        rows.append({"url": f"{url}#{key}", "posting_url": url, "job_id": said or None, "title": title, "location": place(where),
                     "closing_text": closing or None,
                     "closing_date": extract_fields(f"Closing date: {closing}")[0]["closing_date"] if closing else None})
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    try:
        got = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)(source["url"], expect="html")
        rows = parse_list(got.body.decode("utf-8", errors="replace"), source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The list of open competitions was empty. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, read=None, listing_sha=got.sha256, limit=limit,
                            note="Only the list is read, so these jobs have no posting text.")
