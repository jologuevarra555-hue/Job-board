"""EasyApply careers sites (<name>.easyapply.co, by GetHired): YWCA Hamilton, Winnifred Stewart, Calgary Humane Society and
other non-profits. Written from their real pages of 2026-12-22 (tests/fixtures/easyapply_*).

 * the job list: https://<name>.easyapply.co/, plain HTML: one a.job_apply_link per job (the title; a second link says "View
   Job"), with the town and the hours as tags. A longer list goes on at /2, /3, ... (the "Next" link of ul.pagination);
 * "own_list": true in sources.json: "url" is the employer's own careers page, which links straight to each job on easyapply.co
   (YWCA Prince Albert); the title is then the job page's own.
 * "more_urls" in sources.json: more lists of the same employer, one per home (Jarlette Health Services). A list without
   jobs is fine as long as another has some; a list that cannot be read marks nothing closed;
 * one job: https://easyapply.co/job/<name-of-the-job>, which forwards to /a/<id>: plain HTML with a schema.org JobPosting
   (title, description, posted date, town, pay). Its validThrough is always 30 days after the day the page is opened: the
   system's own default, not the employer's deadline, so it is not used. A deadline is taken from the text only.
robots.txt (2026-12-22) allows both and forbids /secure/ and /auth/, where applications and sign-in are; they are never
opened. sources.json gives "url" (the list) and "also_official": ["easyapply.co"]. No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs, schema_jobs
from .listed_jobs import ParseError

JOB = re.compile(r"^https://easyapply\.co/job/[A-Za-z0-9-]+$")
OWN_LINK = re.compile(r"^https://easyapply\.co/(?:job|a)/[A-Za-z0-9-]+$")          # /a/<id>: where /job/<name> forwards to (ONE Insurance)
MAX_PAGES = 30


def _t(el) -> str:
    return " ".join(el.get_text(" ").split()) if el else ""


def parse_list(html: str, page_url: str) -> tuple:
    """([row, ...], the address of the next page or None)."""
    soup = BeautifulSoup(html, "html.parser")
    if "easyapply" not in html:
        raise ParseError("this doesn't look like an EasyApply job list: the site layout may have changed")
    rows = {}
    for a in soup.select("h5 a.job_apply_link[href]"):
        url = a["href"].strip()
        if not JOB.match(url) or not _t(a):
            continue
        tags = {(i.get("class") or [""])[-1]: _t(i.parent) for i in a.find_parent("h5").parent.select(".tag i")}
        rows.setdefault(url, {"url": url, "job_id": None, "title": _t(a), "location": tags.get("fa-map-marker") or None,
                              "employment_status": tags.get("fa-clock-o") or None})
    for a in soup.select("a.job_row.job_apply_link[href]"):        # the newer layout (Jarlette, 2026): the whole row is the link
        title, pin = a.select_one(".vega-default-link"), a.select_one("i.icon-map-marker")
        if title and JOB.match(a["href"].strip()):
            rows.setdefault(a["href"].strip(), {"url": a["href"].strip(), "job_id": None, "title": _t(title),
                                                "location": (_t(pin.parent) or None) if pin else None, "employment_status": None})
    nxt = soup.select_one('ul.pagination li:not(.disabled) a[aria-label="Next"][href]') or next(
        (a for a in soup.select("ul.pagination li:not(.disabled) a.page-link-turn[href]") if _t(a) == "»"), None)
    nxt = urljoin(page_url, nxt["href"]) if nxt else None
    if nxt and urlsplit(nxt).hostname != urlsplit(page_url).hostname:
        nxt = None
    return list(rows.values()), nxt


def parse_own_list(html: str) -> list:
    """The jobs that an employer's own careers page links to: "https://easyapply.co/job/cook-2?rcid=our_site"."""
    soup = BeautifulSoup(html, "html.parser")
    if len(_t(soup)) < 200:
        raise ParseError("the careers page has no text: the site may have changed")
    urls = (a["href"].strip().partition("?")[0] for a in soup.select("a[href]"))
    return [{"url": u, "job_id": None, "title": None} for u in dict.fromkeys(urls) if OWN_LINK.match(u)]


def _shown(html: str) -> dict:
    """A job page that takes applications but has no JobPosting data (Crisis Centre of BC, 2026-12-29): what a visitor sees, in the
    column of the title. Town and pay stand in tags. Without the application form the job may be closed: not read."""
    soup = BeautifulSoup(html, "html.parser")
    head = soup.select_one("main h1")
    box = head and head.find_parent("div", class_=re.compile(r"^col-"))
    if not box or not soup.select_one("form#job_application_form"):
        raise ParseError("no job data (JobPosting) on the page")
    pin = box.select_one(".tag i.icon-map-marker")
    title, place = _t(head), _t(pin.parent) if pin else ""
    pay = next((_t(x) for x in box.select(".tag") if "$" in _t(x)), None)
    for x in [head] + box.find_all(["script", "style", "nav", "form", "button", "noscript"]) + box.select(".tag"):
        x.decompose()
    text = html_to_text(str(box)).strip()
    if len(text) < 200:
        raise ParseError("the job's text was not found in the page: the site layout may have changed")
    return {"source_job_id": None, "title": title, "category": None, "employment_status": None, "department": None, "classification": None,
            "location": place or None, "salary_text": pay, "posted_date": None, "text": text}


def parse_job(html: str) -> dict:
    try:
        job = schema_jobs.parse_job_page(html)
    except schema_jobs.ParseError:
        job = _shown(html)
    found, _ = extract_fields(job["text"])
    job.pop("application_url", None)
    job.update(closing_date=found["closing_date"], closing_date_text=found["closing_date_text"],
               salary_text=job["salary_text"] or found["salary_text"])
    return job


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    rows, sha, asked, complete, failed = {}, None, set(), True, None
    lists = [source["url"], *source.get("more_urls", [])]
    url = lists.pop(0)
    while url and url not in asked:
        if len(asked) == MAX_PAGES:
            complete = False
            break
        asked.add(url)
        try:
            got = get(url, expect="html")
            html = got.body.decode("utf-8", errors="replace")
            page, url = (parse_own_list(html), None) if source.get("own_list") else parse_list(html, got.final_url or url)
        except (FetchError, ParseError) as e:
            complete, failed = False, failed or e        # a later page failed: keep what was read, mark nothing closed
            page, url = [], None
        else:
            sha = sha or got.sha256
        for r in page:
            rows.setdefault(r["url"], r)
        if not url and lists:
            url = lists.pop(0)
    if failed and not rows:
        kind = "parse_failed" if isinstance(failed, ParseError) else \
            "blocked_by_robots" if "robots.txt" in str(failed) else "fetch_failed"
        return RunResult(kind, f"{failed}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        return parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))

    return listed_jobs.save(source, out_root, list(rows.values()), read=read, listing_sha=sha, complete=complete, limit=limit,
                            parse_errors=(ParseError, schema_jobs.ParseError))
