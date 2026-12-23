"""Employers whose careers site runs on Teamtailor (Browns Shoes, Sollio Agriculture): the site offers its whole list as one feed,
<careers site>/jobs.rss, linked from its own jobs page. The feed carries each job's title, posting text, date, department and
places, so no job page is opened.

    {"id": "example", "company": "Example", "adapter": "teamtailor", "url": "https://careers.example.com/jobs", "enabled": true}

 * A place is the town and, from its postal code, the province ("Richmond Hill, ON"); without a postal code the town as written.
 * Only places in Canada are kept, and a job without one is left out: some of these employers also hire abroad.
No HTTP happens in parse_feed, only in fetch_source."""
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import POSTAL_PROVINCE

TT = "{https://teamtailor.com/locations}"
CANADA = ("canada", "ca", "can")
MOST = 200          # a feed this long may have been cut off: then nothing is marked no longer listed


def _t(el, name):
    return " ".join((el.findtext(name) or "").split()) or None


def _place(where):
    """"Richmond Hill, ON" for a place in Canada, None for one abroad."""
    town, code, country = _t(where, TT + "city"), _t(where, TT + "zip") or "", (_t(where, TT + "country") or "").lower()
    canadian = re.fullmatch(r"([ABCEGHJ-NPRSTVY])\d[A-Z] ?\d[A-Z]\d", code, re.I)
    if country not in CANADA and (country or not canadian):
        return None
    province = POSTAL_PROVINCE[canadian[1].upper()] if canadian else "Canada"
    return f"{town}, {province}" if town and not re.search(rf",\s*{province}$", town) else town or "Canada"


def parse_feed(xml: bytes) -> list:
    try:
        feed = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ParseError(f"the job feed is not readable ({e}): the site may have changed") from e
    if feed.tag != "rss" or feed.find("channel") is None:
        raise ParseError("the address did not give a job feed: the site may have changed")
    rows = []
    for item in feed.iter("item"):
        url, title = _t(item, "link"), _t(item, "title")
        if not url or not title:
            continue
        spots = item.findall(f"{TT}locations/{TT}location")
        here = list(dict.fromkeys(p for x in spots if (p := _place(x))))
        if spots and not here:
            continue
        try:
            posted = parsedate_to_datetime(_t(item, "pubDate") or "").date().isoformat()
        except ValueError:
            posted = None
        rows.append({"url": url, "job_id": (re.search(r"/jobs/(\d+)", url) or [None, None])[1], "title": title,
                     "location": "; ".join(here) or ("Remote" if _t(item, "remoteStatus") == "fully" else None),
                     "department": _t(item, TT + "department"), "posted_date": posted,
                     "text": html_to_text(item.findtext("description") or "") or None})
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    try:
        got = get(source["url"].rstrip("/") + ".rss")
        rows = parse_feed(got.body)
        listed = got.body.count(b"<item>")
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job feed shows no jobs in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, complete=listed < MOST, limit=limit)
