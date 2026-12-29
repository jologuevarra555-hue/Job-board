"""Employers whose job site is the older Avanti (<name>.myavanti.ca/careers): Bruce County, written from its real pages of 2026-12-29. robots.txt says no
to automatic readers, so they are read only with "read_anyway" (the owner's rule, pipeline/anyway.py). avanti_plus.py reads Avanti's newer job
board, and avanti_listing.py an employer's own page that lists such jobs.

 * the list is drawn by script: the page asks its own system once for every open job ("/careers/Job/Jobs"), with number, title, department and last
   day. So the list page is opened in a real browser (pipeline/browser.py) and that answer is read; nothing is pressed, typed or signed in to;
 * a job's page (/careers/Job/Details/2026-161) is an ordinary page: its text stands in #jobDescriptions, the first day in #jobDetails.
The town stands at the end of the title ("Registered Nurse - Casual - Gateway Haven - Wiarton, ON"). sources.json gives "url"
(https://<name>.myavanti.ca/careers). No HTTP happens in the parse functions."""
import json
import re
import time
from contextlib import ExitStack
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .. import browser
from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .avanti_listing import parse_date
from .listed_jobs import ParseError

LIST = "/Job/Jobs"
TOWN = re.compile(r"([A-Z].*?),? (ON|AB|BC|SK|MB|NS|NB|PE|NL|QC|YT|NT|NU)")
HOURS = re.compile(r"\s[-–]\s*((?:Temporary |Permanent |Regular )?(?:Full[ -]Time|Part[ -]Time)|Casual|Contract|Seasonal|Student)\s*(?=[-–])", re.I)


def _s(v) -> str:
    return " ".join(str(v or "").split())


def parse_list(answers, site: str) -> list:
    found = [text for address, text in answers if LIST in address]
    if not found:
        raise ParseError("the page did not ask for its job list: the site may have changed")
    try:
        jobs = json.loads(found[-1]).get("items")
    except (ValueError, AttributeError) as e:
        raise ParseError(f"the site's answer is not the data expected ({e}): the site may have changed") from e
    if not isinstance(jobs, list):
        raise ParseError("the site's answer has no list of jobs: the site may have changed")
    s, rows = urlsplit(site), []
    for j in jobs:
        number, title = _s(j.get("Job")), _s(j.get("Title"))
        if not re.fullmatch(r"[\w-]+", number) or not title:
            raise ParseError("a job in the list has no number or title: the site may have changed")
        page = f"https://{s.netloc}{s.path.rstrip('/')}/Job/Details/{number}"
        town, hours = TOWN.fullmatch(re.split(r"\s[-–]\s", title)[-1].strip()), HOURS.search(title)
        rows.append({"url": page, "posting_url": page, "job_id": number, "title": title, "department": _s(j.get("Location")) or None,
                     "location": f"{town[1]}, {town[2]}" if town else None, "employment_status": hours[1] if hours else None,
                     "closing_date": parse_date(j.get("ClosingDate")), "closing_text": _s(j.get("ClosingDate")) or None})
    return rows


def parse_job(html: str, number: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    box, button = soup.select_one("#jobDescriptions"), soup.select_one("#applyButton")
    if box is None:
        raise ParseError("the job was not found in the page: it may have just closed, or the site layout changed")
    if button is not None and not (button.get("href") or "").rstrip("/").endswith(f"/{number}"):
        raise ParseError(f"the page is for another job than {number}")
    text = html_to_text(str(box)).strip()
    side = {_s(h.get_text()): _s(d.get_text(" ")) for h in soup.select("#jobDetails h3") if (d := h.find_next_sibling("div"))}
    return {"text": text if len(text) > 100 else None, "posted_date": parse_date(side.get("Opening Date")),
            "salary_text": extract_fields(text)[0]["salary_text"]}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0, visit=None):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    if not robots_fn(source["url"]):
        return RunResult("blocked_by_robots", f"robots.txt does not allow reading this careers site. {kept}")
    with ExitStack() as stack:
        try:
            rows = parse_list(stack.enter_context((visit or browser.visit)()).answers(source["url"], LIST), source["url"])
        except (FetchError, ParseError) as e:
            return RunResult("parse_failed" if isinstance(e, ParseError) else "fetch_failed", f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    return listed_jobs.save(source, out_root, rows, limit=limit, parse_errors=(ParseError,),
                            read=lambda row: parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), row["job_id"]))
