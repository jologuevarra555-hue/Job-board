"""Employers whose jobs are on Classet (call.classet.ai/org/<employer>): Paladin Security, checked 2026-12-22, 339 jobs, all in Canada.

    {"id": "paladin", "adapter": "classet_jobs", "url": "https://call.classet.ai/org/paladin-security-group"}

 * the job list: that one page, plain HTML with every job on it: title, kind of work, town, pay;
 * a job page (/job/<name>): the same badges, "Posted Monday, 12/7/2026" (month first: the weekday confirms it) and the text. The text
   states an internal and an external closing date: the external one is the public's.
robots.txt allows both (/org/ and /job/). No HTTP happens in the parse functions."""
import re
import time
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical, same_site
from . import listed_jobs
from .listed_jobs import ParseError

DAY = r"(\d{1,2})/(\d{1,2})/(20\d\d)"
POSTED = re.compile(rf"Posted ([A-Z][a-z]+), {DAY}")
CLOSES = re.compile(rf"External closing date:\s*{DAY}", re.I)


def _t(el) -> str:
    return " ".join(el.get_text(" ").split()) if el is not None else ""


def _beside(box, icon):
    """The words next to one of the page's small drawings: "map-pin" is the town, "briefcase" the kind of work, "banknote" the pay."""
    drawn = box.select_one(f"svg.lucide-{icon}")
    return _t(drawn.parent) or None if drawn else None


def _kind(text):
    return text.replace("_", "-").capitalize() if text else None          # "full_time" in the list, "Full-time" on the page


def _day(m, d, y):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def parse_list(html: str, source) -> list:
    rows = {}
    for a in BeautifulSoup(html, "html.parser").select('a[href^="/job/"]'):
        url, title = canonical(urljoin(source["url"], a["href"])), _t(a.select_one("h2, h3"))
        if title and same_site(url, source["url"]):
            rows[url] = {"url": url, "job_id": None, "title": title, "location": _beside(a, "map-pin"),
                         "employment_status": _kind(_beside(a, "briefcase")), "salary_text": _beside(a, "banknote")}
    if not rows:
        raise ParseError("no jobs were found on the employer's page: the site may have changed")
    return list(rows.values())


def parse_job(html: str) -> dict:
    main = BeautifulSoup(html, "html.parser").select_one("main")
    title = _t(main.select_one("h1")) if main else ""
    parts = main.find_all("div", recursive=False) if main else []
    text = "\n".join(html_to_text(str(p)).strip() for p in parts[1:]).strip()        # the first part is the title and badges
    if not title or len(text) < 200:
        raise ParseError("the job's title or text was not found: the job may have just closed, or the site changed")
    head = parts[0]
    posted, closes = POSTED.search(_t(head)), CLOSES.search(text)
    posted_day = _day(*posted.groups()[1:]) if posted else None
    if posted_day and posted_day.strftime("%A") != posted[1]:                        # the order of day and month changed
        posted_day = closes = None
    closing = _day(*closes.groups()) if closes else None
    return {"title": title, "location": _beside(head, "map-pin"), "employment_status": _kind(_beside(head, "briefcase")),
            "salary_text": _beside(head, "banknote"), "posted_date": posted_day.isoformat() if posted_day else None,
            "closing_date": closing.isoformat() if closing else None,
            "closing_date_text": f"{closing:%B} {closing.day}, {closing.year}" if closing else None, "text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(source["url"], expect="html")
        rows = parse_list(got.body.decode("utf-8", errors="replace"), source)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")

    def read(row):
        return parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, limit=limit, parse_errors=(ParseError,))
