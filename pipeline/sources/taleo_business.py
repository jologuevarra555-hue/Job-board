"""Oracle Taleo Business Edition careers sites (tre.tbe.taleo.net/tre01/ats/careers/v2/...): Simon Fraser University,
Oakville, Burnaby, Delta, New Westminster, St. Catharines, Edmonton Catholic Schools. Checked on real pages 2026-12-21.

 * the job list: .../v2/searchResults?org=<ORG>&cws=<n>, plain HTML, ten jobs at a time: one
   .oracletaleocwsv2-accordion-head-info block per job (the title links to viewRequisition?org=..&cws=..&rid=<number>).
   More jobs load as a visitor scrolls, from the "a.jscroll-next" link on the page. That link belongs to the visitor's
   anonymous guest session, so the list is read with the guest cookies a browser keeps (fetch.cookie_session(): in memory
   for one run, nothing signed in to), one page after another, exactly as the page's own scrolling does;
 * one job: viewRequisition?org=..&cws=..&rid=.., plain HTML with a schema.org JobPosting (title, dates, description) and
   labelled fields beside it ("Closing Date", "Pay range:", "Union/Affiliation:", ...).
sources.json gives "org" and "cws" (both in the address the employer's website links to) and "url" (the list).
The employers share one server, so they share the lane "taleo_business" and are read one after another.
No HTTP happens in the parse functions."""
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, cookie_session, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs, schema_jobs
from .listed_jobs import ParseError

BASE = "https://tre.tbe.taleo.net/tre01/ats/careers/v2/"
# Taleo keeps its customers on several servers: Banff Centre's jobs are on phe.tbe.taleo.net/phe02.
SERVER = re.compile(r"https://[a-z0-9]+\.tbe\.taleo\.net/[a-z0-9]+/ats/careers/v2/")
MAX_PAGES = 60
# Read from the page as written: an HTML parser turns "&currentTime" in this link into "\u00a4tTime" (&curren; is a sign).
NEXT = re.compile(r"""<a\b[^>]*href="([^"]+)"[^>]*class="jscroll-next\"""")
LOCATION = ("location", "office location", "work location", "job location", "location of work")
PAY = ("pay range", "salary range", "salary", "pay", "wage", "hourly rate", "rate of pay", "compensation", "pay rate")
STATUS = ("employment duration", "employment type", "job type", "status", "employment status", "position type")
DEPARTMENT = ("department", "sfu department descr", "division")


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def base(source) -> str:
    """The Taleo server this employer is on, from the job list's address in sources.json."""
    m = SERVER.match(source.get("url") or "")
    return m.group(0) if m else BASE


def list_url(source) -> str:
    return f"{base(source)}searchResults?org={source['org']}&cws={source['cws']}"


def job_url(source, rid) -> str:
    return f"{base(source)}viewRequisition?org={source['org']}&cws={source['cws']}&rid={rid}"


def parse_list(html: str, page_url: str, source) -> tuple:
    """([row, ...], the address of the next ten jobs or None)."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for a in soup.select(".oracletaleocwsv2-accordion-head-info a.viewJobLink[href]"):
        rid = (parse_qs(urlsplit(a["href"]).query).get("rid") or [""])[0]
        if rid.isdigit() and _t(a):
            rows.append({"url": job_url(source, rid), "job_id": rid, "title": _t(a)})
    more = NEXT.search(html)
    if not rows and not more and "oracletaleocwsv2" not in html:
        raise ParseError("this doesn't look like a Taleo Business job list: the site layout may have changed")
    nxt = urljoin(page_url, more.group(1).replace("&amp;", "&")) if more and rows else None
    if nxt and urlsplit(nxt).hostname != urlsplit(base(source)).hostname:
        nxt = None
    return rows, nxt


def closing_day(valid_through):
    """Taleo writes the moment a posting ends in UTC, midnight at the employer: "2027-01-11 08:00:00.0" is the end of
    January 10 in British Columbia (the page says "Closing Date January 10, 2027")."""
    m = re.match(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})", str(valid_through or ""))
    if not m:
        return None
    try:
        return (datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}") - timedelta(hours=12)).date().isoformat()
    except ValueError:
        return None


def fields(soup) -> dict:
    """The labelled lines of a job page, in page order: {"Closing Date": "January 10, 2027", "Pay range": ...}."""
    out = {}
    for box in soup.select(".oracletaleocwsv2-job-description .row > div"):
        lab, val = box.select_one("span"), box.select_one("strong")
        if _t(lab) and _t(val):
            out.setdefault(_t(lab).rstrip(": "), _t(val))
    for box in soup.select(".cws-V2-reqfield"):
        cells = box.select(".cws-V2-reqfieldcell")
        if len(cells) == 2 and _t(cells[0]) and _t(cells[1]):
            out.setdefault(_t(cells[0]).rstrip(": "), _t(cells[1]))
    return out


def short_day(written):
    """'1/8/27' -> '2027-01-08': the month comes first where Taleo writes the year in two digits (BC Securities Commission's text
    says "by January 8, 2027"). '03/01/2027' is left alone: Kawartha Lakes writes the day first."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d\d)", written or "")
    try:
        return date(2000 + int(m[3]), int(m[1]), int(m[2])).isoformat() if m else None
    except ValueError:
        return None


def shown(soup) -> dict:
    """The title and text as the page shows them, for an employer whose pages carry no job data: Doane Grant Thornton, and BC
    Securities Commission, whose text has no name of its own and stands in the column beside the box with the title."""
    title = soup.select_one(".oracletaleocwsv2-job-description > strong")
    body = soup.select_one('[name="cwsJobDescription"]') or soup.select_one("div:has(> .oracletaleocwsv2-job-description) ~ div section")
    return {"title": _t(title), "description": str(body)} if title and len(_t(body)) >= 200 else {}


def parse_job(html: str) -> dict:
    posts = [p for p in schema_jobs.find_postings(html) if p.get("title")]
    soup = BeautifulSoup(html, "html.parser")
    j = posts[0] if posts else shown(soup)
    if not j.get("title"):
        raise ParseError("no job data on the page: the job may have just closed, or the site layout changed")
    found = fields(soup)
    low = {k.lower(): v for k, v in found.items()}
    first = lambda names: next((low[n] for n in names if low.get(n)), None)   # noqa: E731
    text = "\n".join([f"{k}: {v}" for k, v in found.items()] + [html_to_text(j.get("description") or "")]).strip()
    closing = closing_day(j.get("validThrough")) or (None if posts else short_day(low.get("closing date")))
    return {
        "title": " ".join(str(j["title"]).split()),
        "location": first(LOCATION) or schema_jobs._place(j.get("jobLocation")),
        "department": first(DEPARTMENT),
        "employment_status": first(STATUS) or schema_jobs._s(j.get("employmentType")),
        "salary_text": first(PAY),
        "posted_date": schema_jobs._date(j.get("datePosted")),
        "closing_date": closing,
        "closing_date_text": low.get("closing date") or closing,
        "text": text or None,
    }


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    if fetch_fn is default_fetch:
        fetch_fn = cookie_session()  # tests pass their own downloader; real runs keep guest cookies for this run only
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    rows, seen, sha, complete, url = [], set(), None, True, list_url(source)
    for n in range(MAX_PAGES):
        try:
            got = get(url, expect="html")
            page, nxt = parse_list(got.body.decode("utf-8", errors="replace"), url, source)
        except (FetchError, ParseError) as e:
            if n == 0:
                kind = "parse_failed" if isinstance(e, ParseError) else \
                    "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False                 # a later page failed: keep what was read, mark nothing closed
            break
        sha = sha or got.sha256
        new = [r for r in page if r["url"] not in seen]
        seen.update(r["url"] for r in new)
        rows += new
        if not nxt:
            break
        if not new:                          # the same jobs again: the guest session was lost, so the list is not whole
            complete = False
            break
        url = nxt
    else:
        complete = False
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        return parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit,
                            parse_errors=(ParseError,))
