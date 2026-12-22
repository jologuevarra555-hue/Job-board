"""NOT USED since 2026-12-22: the owner does not want jobs from Job Bank. Do not switch it on (docs/HANDOFF.md, "Where jobs may
come from"; tests/test_job_bank.py checks it).

Job Bank (www.jobbank.gc.ca), the Government of Canada's public job board, for employers whose own careers site may not
be read or cannot be reached. The employers' jobs are there because they post them on Job Bank themselves, or because
Job Bank republishes CivicJobs.ca (municipal jobs in B.C. and elsewhere). Not every job of an employer is there.
Its robots.txt allows every page and asks for 5 seconds between requests (checked 2026-12-22).

 * the list: /jobsearch/jobsearch?empl=<name>&fprov=<province>, an <article> per job (title, date, employer, place, pay,
   where the posting came from) and the number of results. The search also finds similar names, so "employer" in
   sources.json is a pattern the employer's name must match in full;
 * one job: /jobsearch/jobposting/<n>, with schema.org properties (title, description, address, pay, validThrough) and,
   for a republished posting, the employer's own title and the link to the full posting. A posting made on Job Bank itself
   has its details in headed sections (some employers write very little there: Thunder Bay) and often a "Learn more about
   this job" link to the employer's own posting.
Jobs Job Bank copied from private boards (indeed.com, ...) are left out unless "partners" in sources.json names them.

How it is read: Job Bank's firewall does not answer GitHub's computers (connection dropped, 2026-12-21 and -22), so the
pages are read through Firecrawl, within firecrawl.py's monthly ceiling, and an employer's list at most once every
"min_hours" (default 22; owner's decision 2026-12-22). Without a Firecrawl key nothing is read, so the New employers
workflow, which has none, leaves these employers to Collect jobs (NEEDS_FIRECRAWL). No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .. import firecrawl, trust
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..storage import read_json
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import parse_date

HOST = "www.jobbank.gc.ca"
PER_PAGE = 25
MAX_LIST_PAGES = 4
PARTNERS = ("Job Bank", "CivicJobs.ca")
NEEDS_FIRECRAWL = True
CUT_AT = 3900                       # Job Bank stops a republished text at about 4,000 characters, mid-sentence


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def job_url(number) -> str:
    return f"https://{HOST}/jobsearch/jobposting/{int(number)}"


def parse_listing(html: str) -> tuple:
    """(rows, number of results Job Bank states)."""
    page = BeautifulSoup(html, "html.parser")
    count = page.select_one("#results-count")
    if count is None or not re.fullmatch(r"[\d,]+", _t(count)):
        raise ParseError("this is not a Job Bank result list: the page layout may have changed")
    rows = []
    for art in page.select('article[id^="article-"]'):
        number = art["id"].removeprefix("article-")
        title, who = _t(art.select_one(".noctitle")), _t(art.select_one(".business"))
        if not number.isdigit() or not title or not who:
            continue
        place = art.select_one(".location")
        for hidden in place.select(".wb-inv") if place else []:
            hidden.decompose()
        rows.append({"url": job_url(number), "job_id": number, "title": title[:1].upper() + title[1:], "employer": who,
                     "location": _t(place) or None, "posted_date": parse_date(_t(art.select_one(".date"))),
                     "salary_text": re.sub(r"^Salary\s*", "", _t(art.select_one(".salary"))) or None,
                     "partner": _t(art.select_one(".source .job-source"))})
    total = int(_t(count).replace(",", ""))
    if total and not rows:
        raise ParseError("Job Bank says there are jobs, but none could be read: the page layout may have changed")
    return rows, total


def parse_job_page(html: str) -> dict:
    main = BeautifulSoup(html, "html.parser").select_one("main")
    text = _t(main.select_one('[property="description"]')) if main else ""
    heading = _t(main.select_one('h1 [property="title"]')) if main else ""
    if not text or not heading:
        raise ParseError("the job's text was not found on Job Bank: the page layout may have changed")
    title = heading[:1].upper() + heading[1:]
    # a republished posting: "Title posted on CivicJobs.ca - Chief Building Official" is the employer's own title
    own = re.search(r"Title posted on [^\n]{2,40}? [-–] (.{2,200}?) Posted on ", _t(main))
    if own:
        title = own.group(1).strip()
    link = main.select_one("a#externalJobLink[href]")
    republished = bool(own or link)
    link = link or main.select_one(".external-job a[href]")
    link = link["href"].strip() if link else ""
    if not link.startswith("https://") or not urlsplit(link).path.strip("/"):
        link = ""                                     # nothing, or only the employer's home page
    if not republished:
        sections = "\n\n".join(html_to_text(str(x)).strip() for x in main.select(".job-posting-detail-requirements"))
        text = sections or text
    elif link and len(text) >= CUT_AT and text[-1] not in ".!?":
        text = f"{text}…\n\nJob Bank shows only the first part of this posting. The full posting: {link}"
    city, region = (_t(main.select_one(f'[property="{p}"]')) for p in ("addressLocality", "addressRegion"))
    pay = _t(main.select_one('[property="baseSalary"] [property="value"]'))
    pay = re.sub(r"\b(?:YEAR|HOUR|MONTH|WEEK|DAY)\s+(?=[a-z])", "", re.sub(r"\$\s+", "$", pay)).strip()
    until = _t(main.select_one('[property="validThrough"]'))
    # The republished posting seen (2026-12-22) was "advertised until" exactly a month after posting, which looks like Job
    # Bank's own default, not the employer's deadline: so only a posting made on Job Bank itself gives a closing date.
    closing = None if republished else parse_date(until)
    return {"title": title, "location": ", ".join(x for x in (city, region) if x) or None, "salary_text": pay or None,
            "employment_status": _t(main.select_one('[property="employmentType"]')) or None,
            "closing_date": closing, "closing_date_text": f"Advertised until {closing}" if closing else None,
            "application_url": link or None, "text": text}


def _through_firecrawl(url, **kw):
    if not firecrawl.api_key():
        raise FetchError(f"{url}: Job Bank is read through Firecrawl, and FIRECRAWL_API_KEY is not set")
    return firecrawl.scrape(url, raw=True, wait_ms=0)


def _robots_through_firecrawl(url):
    return default_robots(url, fetch_fn=_through_firecrawl)


def _recent(source, out_root, now):
    """The saved jobs, when this employer's list was read less than min_hours ago."""
    saved = read_json(Path(out_root) / "raw" / source["id"] / "postings.json", default=None) or {}
    try:
        age = datetime.fromisoformat(now) - datetime.fromisoformat(saved["retrieved_at"])
    except (KeyError, TypeError, ValueError):
        return None
    return saved.get("postings", []) if age < timedelta(hours=float(source.get("min_hours", 22))) else None


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0, now=None):
    from ..run import RunResult
    saved = _recent(source, out_root, now or utcnow())
    if saved is not None:
        return RunResult("ok", "Job Bank was read less than a day ago; saved postings kept.", saved)
    if fetch_fn is default_fetch:
        fetch_fn, robots_fn = _through_firecrawl, _robots_through_firecrawl
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 5))))
    if urlsplit(source["url"]).hostname != HOST:
        return RunResult("fetch_failed", f"{source['url']} is not a Job Bank address")
    partners = tuple(source.get("partners", PARTNERS))
    found, complete, sha = {}, True, None
    for n in range(1, MAX_LIST_PAGES + 1):
        try:
            page = get(source["url"] + (f"&page={n}" if n > 1 else ""))
            rows, total = parse_listing(page.body.decode("utf-8", errors="replace"))
        except (FetchError, ParseError) as e:
            if n == 1:
                kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False
            break
        sha = sha or page.sha256
        new = [r for r in rows if r["url"] not in found]
        found.update((r["url"], r) for r in new)
        if not new or len(found) >= total:
            break
    else:
        complete = False
    rows = [r for r in found.values() if re.fullmatch(source["employer"], r["employer"], re.I) and r["partner"] in partners]

    def read(row):
        job = parse_job_page(get(row["url"]).body.decode("utf-8", errors="replace"))
        if job["application_url"] and not trust.trusted_host(trust.host_of(job["application_url"]), source):
            job["application_url"] = None             # an address we don't know: the job stays, without that link
        return job

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit,
                            note="" if rows else f"{source['company']} has no jobs on Job Bank right now.")
