"""Combined Forces Special Enforcement Unit - BC (https://cfseu.bc.ca/category/civilian-jobs/). Checked against the real site
on 2026-12-14 (tests/fixtures/cfseu_posts.json).

The site is WordPress. Its civilian jobs are the posts in the "Civilian Jobs" category, and WordPress publishes those posts
as public data (/wp-json/wp/v2/posts?categories=<id>): one request returns every job with its full text, so no job page is
opened. The category's number is in sources.json ("category_id").
If that data answer is not readable (on 2026-12-15 the site sent GitHub's servers something else), the ordinary pages are
read instead: the category page lists the jobs (articles marked category-civilian-jobs) and each job page has the posting
in div.entry-content. The deadline is in the title or the text
("Expires December 26, 2026", "Closing date: ..."), read by the same rules as every other posting.
No HTTP happens in parse_posts."""
import html
import json
import re
import time
from urllib.parse import urlsplit

from .. import firecrawl, scrapling_fetch
from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

HOST = "cfseu.bc.ca"
EXPIRES = re.compile(r"\bExpires\s+([A-Z][a-z]+\.? \d{1,2},? \d{4})", re.I)


def api_url(category_id) -> str:
    return (f"https://{HOST}/wp-json/wp/v2/posts?categories={int(category_id)}&per_page=100"
            "&_fields=id,date,link,title,content")


def _clean(s) -> str:
    return " ".join(html.unescape(s or "").split())


def parse_posts(body: bytes) -> list:
    try:
        posts = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError as e:
        start = " ".join(body[:120].decode("utf-8", errors="replace").split())
        raise ParseError(f"the CFSEU-BC job data is not readable ({e}); the site sent: {start!r}") from e
    if not isinstance(posts, list):
        raise ParseError("the CFSEU-BC job data is not a list of posts: the site may have changed")
    rows = []
    for p in posts:
        try:
            title = _clean(html_to_text(p["title"]["rendered"]))
            url = canonical(p["link"])
            body_html = p["content"]["rendered"]
        except (KeyError, TypeError) as e:
            raise ParseError(f"a CFSEU-BC post is missing its title, address or text ({e})") from e
        text = html_to_text(body_html) or None
        found, _ = extract_fields(f"{title}\n{text or ''}")
        closing, closing_text = found.get("closing_date"), found.get("closing_date_text")
        m = EXPIRES.search(title)
        if m and not closing:
            from .goa_successfactors import parse_long_date
            closing, closing_text = parse_long_date(m.group(1).replace(".", "")), m.group(0)
        title = re.sub(r"\s*[-–—]\s*Expires\b.*$", "", title, flags=re.I).strip() or title
        rows.append({"url": url, "job_id": str(p.get("id") or ""), "title": title, "location": None,
                     "salary_text": found.get("salary_text"), "posted_date": (p.get("date") or "")[:10] or None,
                     "closing_date": closing, "closing_text": closing_text, "text": text})
    return rows


def parse_category_page(html_text: str) -> list:
    """The jobs on the category page: [{"url", "title"}]."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html_text, "html.parser")
    rows, seen = [], set()
    for art in soup.find_all("article", class_="category-civilian-jobs"):
        a = art.select_one("h2 a[href], h3 a[href]")
        if not a:
            continue
        url = canonical(a["href"])
        if urlsplit(url).netloc.removeprefix("www.") != HOST or url in seen:
            continue
        seen.add(url)
        rows.append({"url": url, "title": _clean(a.get_text(" "))})
    if not rows and not soup.find("body", class_=re.compile("category")):
        raise ParseError("the civilian jobs page is not the category page (perhaps a security check page)")
    return rows


def parse_post_page(html_text: str, row: dict) -> dict:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html_text, "html.parser")
    body = soup.select_one(".entry-content")
    if body is None:
        raise ParseError("the job page has no posting text (entry-content)")
    title = row["title"]
    text = html_to_text(str(body)) or None
    found, _ = extract_fields(f"{title}\n{text or ''}")
    closing, closing_text = found.get("closing_date"), found.get("closing_date_text")
    m = EXPIRES.search(title)
    if m and not closing:
        from .goa_successfactors import parse_long_date
        closing, closing_text = parse_long_date(m.group(1).replace(".", "")), m.group(0)
    return {"title": re.sub(r"\s*[-–—]\s*Expires\b.*$", "", title, flags=re.I).strip() or title,
            "salary_text": found.get("salary_text"), "closing_date": closing, "closing_date_text": closing_text,
            "text": text}


def unwrap_json(body: bytes) -> bytes:
    """A browser shows a data address as a page with the data inside <pre>; give back just the data."""
    s = body.decode("utf-8", errors="replace").strip()
    if s[:1] in "[{":
        return s.encode()
    m = re.search(r"<pre[^>]*>(.*?)</pre>", s, re.S | re.I)
    return html.unescape(m.group(1)).encode() if m else body


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0, scrape_fn=None):
    from ..run import RunResult
    url = api_url(source.get("category_id", 764))
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    try:
        got = get(url)
        rows = parse_posts(got.body)
        return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit,
                                note="" if rows else "No civilian jobs are posted right now.")
    except (FetchError, ParseError) as e:
        first_problem = str(e)
    # The site's host sometimes answers GitHub's servers with a robot check (seen 2026-12-16). Scrapling's browser then
    # reads the same public data (free); Firecrawl only if that fails too (one page a day, within the free plan's
    # monthly ceiling in firecrawl.py).
    if scrape_fn is None and scrapling_fetch.backup_on() and robots_fn(url):
        try:
            got = scrapling_fetch.render_backup(url, raw=True)
            rows = parse_posts(unwrap_json(got.body))
            return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit,
                                    note="(read through Scrapling)" if rows else "No civilian jobs are posted right now.")
        except (FetchError, ParseError) as e:
            first_problem += f"; through Scrapling: {e}"
    scrape_fn = scrape_fn or (firecrawl.scrape if firecrawl.api_key() else None)
    if scrape_fn and robots_fn(url):
        try:
            got = scrape_fn(url, raw=True)
            rows = parse_posts(unwrap_json(got.body))
            return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit,
                                    note="(read through Firecrawl)" if rows else "No civilian jobs are posted right now.")
        except (FetchError, ParseError) as e:
            first_problem += f"; through Firecrawl: {e}"
    try:                                   # the ordinary pages instead
        page = get(source["url"], expect="html")
        rows = parse_category_page(page.body.decode("utf-8", errors="replace"))
    except FetchError as e:
        return RunResult("fetch_failed", f"{first_problem}; the jobs page failed too: {e}. Saved postings were kept.")
    except ParseError as e:
        return RunResult("parse_failed", f"{first_problem}; the jobs page: {e}. Saved postings were kept.")
    for r in rows:
        r["job_id"] = r["url"].rstrip("/").rsplit("/", 1)[-1][:80]

    def read(row):
        return parse_post_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), row)

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=page.sha256, limit=limit,
                            note="(read from the ordinary pages: the data feed was not readable)")
