"""GC Jobs, the Government of Canada's job site (https://emploisfp-psjobs.cfp-psc.gc.ca/psrs-srfp/applicant/page2440).
Checked against the real pages on 2026-12-14 (tests/fixtures/gcjobs_*).

How the site works, and what this does (read-only, as a visitor who is not signed in):
 * The site needs a visitor session (a cookie) and builds its pages in two parts: the frame first, then the content from
   the same address with "isSecondPartOfPage=1". So a run opens the search page, makes the same "internal access" check
   the page makes, and then reads the results 20 at a time (requestedPage=2, 3, ...): "Jobs open to the public (461)".
 * Each result row gives the title, the poster number, the closing date, the department, the location(s) and the salary.
 * A job's poster (page1800?poster=<number>) has the whole posting: duties, conditions, essential and asset
   qualifications, who can apply, how to apply and the contact.
 * Some departments advertise on their own site instead: their poster only says "You will leave the GC Jobs Web site"
   with a link. That outside page is then opened (a plain download; Scrapling's browser when the page needs one; Firecrawl
   as the last resort, when the FIRECRAWL_API_KEY secret is set) and its text is used; the job's Apply link points there.
 * The site serves no robots.txt (the server closes the connection on that address), which is read as "no rules", the
   same as a missing file.
No HTTP happens in the parse functions."""
import re
import time
from datetime import date
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, cookie_session, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

HOST = "emploisfp-psjobs.cfp-psc.gc.ca"
BASE = f"https://{HOST}/psrs-srfp/applicant"
SEARCH_Q = "tab=1&title=&locationsFilter=&departments=&officialLanguage=&referenceNumber=&selectionProcessNumber="
MAX_LIST_PAGES = 100
MIN_TEXT = 300


def poster_url(pid) -> str:
    return f"{BASE}/page1800?poster={int(pid)}"


def _clean(s) -> str:
    return " ".join((s or "").replace("\xa0", " ").split())


def _closing(s):
    m = re.search(r"(\d{4}-\d{2}-\d{2})", s or "")
    return m.group(1) if m else None


def parse_results(html: str):
    """(rows, total the page states or None)."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ")
    m = re.search(r"Jobs open to the public\s*\((\d[\d,]*)\)", text)
    total = int(m.group(1).replace(",", "")) if m else None
    items = soup.find_all("li", class_="searchResult")
    if not items and total is None:
        raise ParseError("no search results and no job count in the page: GC Jobs may have changed, or the visitor "
                         "session was refused")
    rows = []
    for li in items:
        a = li.find("a", href=re.compile(r"poster=\d+"))
        if not a:
            continue
        pid = re.search(r"poster=(\d+)", a["href"]).group(1)
        cells = li.find_all("div", class_="tableCell")
        first = [_clean(s) for s in cells[0].stripped_strings] if cells else []
        second = [_clean(s) for s in cells[1].stripped_strings] if len(cells) > 1 else []
        closing_line = next((s for s in first if s.lower().startswith("closing date")), None)
        rest = [s for s in first if s != closing_line]
        salary = next((s for s in second if "$" in s), None)
        rows.append({"url": poster_url(pid), "job_id": pid, "title": _clean(a.get_text(" ")),
                     "department": rest[0] if rest else None,
                     "location": "; ".join(rest[1:]) or None,
                     "closing_date": _closing(closing_line), "closing_text": closing_line,
                     "salary_text": salary,
                     "language": next((s for s in second if "$" not in s), None)})
    return rows, total


def _fields(box) -> dict:
    """'<b>Label</b><br>value' pairs."""
    out = {}
    for b in box.find_all("b"):
        label = _clean(b.get_text())
        vals = []
        for sib in b.next_siblings:
            if getattr(sib, "name", None) == "b":
                break
            t = _clean(sib.get_text(" ") if hasattr(sib, "get_text") else str(sib))
            if t:
                vals.append(t)
        if label and vals and label not in out:
            out[label] = " ".join(vals)
    return out


def parse_poster(html: str) -> dict:
    """A GC Jobs poster. For a job advertised elsewhere: {"external_url": ...} only."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    if h1 and "will leave" in _clean(h1.get_text()).lower():
        a = next((x for x in soup.find_all("a", href=True) if x["href"].startswith("http")), None)
        if not a:
            raise ParseError("the poster sends visitors to another site but gives no link")
        return {"external_url": a["href"].replace("&#38;", "&")}
    if h1 is None:
        raise ParseError("the poster has no title: the visitor session may have expired or the layout changed")
    org = soup.find("h2", class_="pst-h2")
    closing = soup.find("h3", class_="pst-h3")
    left, right = soup.find("div", class_="left-box"), soup.find("div", class_="right-box")
    if right is None:
        raise ParseError("the poster has no posting text (right-box): the layout may have changed")
    info = _fields(left) if left else {}
    for nav in right.find_all("h2", class_="h2NoSpace"):          # "On this page" and its list of links
        ul = nav.find_next_sibling("ul")
        if ul:
            ul.decompose()
        nav.decompose()
    for a in right.select("a.wb-back-to-top"):
        a.decompose()
    closing_text = _clean(closing.get_text(" ")).replace("Closing date:", "").strip() if closing else None
    head = [f"{k}: {v}" for k, v in info.items()]
    body = html_to_text(str(right))
    return {
        "title": _clean(h1.get_text(" ")),
        "department": _clean(org.get_text(" ")) if org else None,
        "classification": info.get("Level"),
        "location": info.get("Location"),
        "salary_text": info.get("Salary"),
        "closing_date_text": closing_text,
        "text": "\n".join(([f"Closing date: {closing_text}"] if closing_text else []) + head + [body]).strip() or None,
    }


def read_outside_page(url, fetch_fn) -> str:
    """The posting text on a department's own site: a plain download first; when that gives too little text (a page built
    in the browser), the free Scrapling browser, then Firecrawl as the last resort (when its key is set)."""
    from .schema_jobs import parse_job_page as schema_page
    problem = None
    try:
        got = fetch_fn(url)
        html = got.body.decode("utf-8", errors="replace")
        try:
            text = schema_page(html).get("text") or ""
        except Exception:
            soup = BeautifulSoup(html, "html.parser")
            for tag in soup.select("script, style, noscript, nav, header, footer"):
                tag.decompose()
            text = html_to_text(str(soup.find("main") or soup.body or soup))
        if len(text) >= MIN_TEXT:
            return text
        problem = "the department's page has almost no text without a browser"
    except FetchError as e:
        problem = str(e)
    from .. import firecrawl, scrapling_fetch
    if scrapling_fetch.backup_on():       # free first: the same page in a browser on GitHub's runner
        try:
            text = scrapling_fetch.render_backup(url).body.decode("utf-8")
            if len(text) >= MIN_TEXT:
                return text
            problem = f"{problem}; Scrapling: the page has almost no text even in a browser"
        except FetchError as e:
            problem = f"{problem}; Scrapling: {e}"
    if firecrawl.api_key():               # last resort: uses one of Firecrawl's monthly pages
        try:
            return firecrawl.scrape(url).body.decode("utf-8")
        except FetchError as e:
            problem = f"{problem}; Firecrawl: {e}"
    raise FetchError(f"posting on the department's site could not be read ({problem})")


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult
    if fetch_fn is default_fetch:
        fetch_fn = cookie_session()          # the site needs its visitor session cookie

    no_robots_file = set()       # hosts whose /robots.txt never answers: asked once per run, not before every request

    def robots(url):
        host = urlsplit(url).netloc
        if host in no_robots_file:
            return True
        try:
            return robots_fn(url)
        except FetchError:
            if host == HOST:
                no_robots_file.add(host)       # this server never answers /robots.txt: no rules (see above)
                return True
            raise

    get = listed_jobs.polite(fetch_fn, robots, sleep, max(delay, float(source.get("crawl_delay", 0))))
    rows, total, complete, sha = [], None, True, None
    try:
        get(f"{BASE}/page2440?{SEARCH_Q}")
        get(f"{BASE}/page2440?{SEARCH_Q}&ajaxSetInternalAccess=1")
        first = get(f"{BASE}/page2440?{SEARCH_Q}&isSecondPartOfPage=1&isInitialNetworkCheck=1")
        rows, total = parse_results(first.body.decode("utf-8", errors="replace"))
        sha = first.sha256
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    for n in range(2, MAX_LIST_PAGES + 1):
        if (total is not None and len(rows) >= total) or (limit and len(rows) >= limit):
            break
        try:
            page = get(f"{BASE}/page2440?requestedPage={n}&fromPage=1&tab=1&log=false&isSecondPartOfPage=1")
            more, _ = parse_results(page.body.decode("utf-8", errors="replace"))
        except (FetchError, ParseError):
            complete = False
            break
        new = [r for r in more if r["url"] not in {x["url"] for x in rows}]
        if not new:
            break
        rows.extend(new)
    if not rows:
        return RunResult("no_postings_found", "GC Jobs showed no jobs. Not treating that as 'all closed'. Saved "
                                              "postings were kept unchanged.")
    if total and len(rows) < total * 0.95:
        complete = False

    def read(row):
        page = get(f"{row['url']}&isSecondPartOfPage=1")
        job = parse_poster(page.body.decode("utf-8", errors="replace"))
        outside = job.pop("external_url", None)
        if outside:
            outside = canonical(outside) if outside.startswith("http") else outside
            job["application_url"] = outside
            text = read_outside_page(outside, lambda u: get(u))
            job["text"] = "\n".join(filter(None, [
                f"Closing date: {row.get('closing_date')}" if row.get("closing_date") else None,
                f"Department: {row.get('department')}" if row.get("department") else None,
                f"Location: {row.get('location')}" if row.get("location") else None,
                f"Salary: {row.get('salary_text')}" if row.get("salary_text") else None,
                f"This job is advertised on the department's own site: {outside}", "", text]))
        return job

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit)
