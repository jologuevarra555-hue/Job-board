"""Legislative Assembly of Alberta (https://www.assembly.ab.ca/about/careers/current-opportunities). Checked against the
real page on 2026-12-14 (tests/fixtures/assembly_current.html), when it said "there are no open job opportunities at the
LAO at this time".

The page is plain HTML. Under the "Current Opportunities" heading the left column holds either that sentence or the open
jobs as links (to a posting page or a PDF); the right column lists "Opportunities in Constituency Offices", whose links
are jobs too (an empty list there is hidden). Every link in those two places, except e-mail and outside links, is read as
a job; a PDF posting is read with the same PDF reader as the Vancouver Police postings.

Because no job was open on the day this was written, the layout of a real job link is a guess: when the page shows
neither job links nor the "no open job opportunities" sentence, the run stops with an explanation instead of reporting
that every job closed. No HTTP happens in parse_listing or parse_job_page."""
import re
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, canonical
from . import listed_jobs
from .listed_jobs import ParseError

HOST = "www.assembly.ab.ca"
NONE_OPEN = re.compile(r"no open job opportunit", re.I)
NOT_JOBS = re.compile(r"/about/careers(/(choose-the-lao|current-opportunities|page-program))?/?$|/members|mla", re.I)


def _clean(s) -> str:
    return " ".join((s or "").split())


def _job_link(a, base_url):
    href = a.get("href") or ""
    if href.startswith(("mailto:", "tel:", "#", "javascript:")):
        return None
    url = canonical(absolute(base_url, href))
    s = urlsplit(url)
    if s.netloc != HOST or NOT_JOBS.search(s.path):
        return None
    return url


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    head = next((h for h in soup.find_all("h2") if _clean(h.get_text()).lower() == "current opportunities"), None)
    if head is None:
        raise ParseError('the "Current Opportunities" heading was not found: the page layout may have changed')
    box = head.find_parent("div", attrs={"data-sf-element": "Container"}) or head.find_parent("div")
    rows, seen = [], set()
    for col in box.find_all("div", attrs={"data-sf-element": re.compile(r"^Column")}):
        for hidden in col.select(".d-none"):
            hidden.decompose()
        for a in col.find_all("a", href=True):
            url = _job_link(a, base_url)
            title = _clean(a.get_text(" "))
            if not url or not title or url in seen:
                continue
            seen.add(url)
            section = a.find_previous(["h3", "h4"])
            rows.append({"url": url, "job_id": urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1][:80], "title": title,
                         "department": _clean(section.get_text()) if section and section.find_parent(
                             "div", attrs={"data-sf-element": re.compile(r"^Column")}) is col else None})
    if not rows and not NONE_OPEN.search(box.get_text(" ")):
        raise ParseError("the page shows no job links and does not say that no jobs are open: the layout may have changed")
    return rows


def parse_job_page(body: bytes, content_type: str, url: str) -> dict:
    if body.startswith(b"%PDF-"):
        from .vpd_civilian import pdf_to_text
        text, _ = pdf_to_text(body)
        if not text:
            raise ParseError("the posting is a PDF without readable text (perhaps a scan)")
        return {"text": text}
    soup = BeautifulSoup(body.decode("utf-8", errors="replace"), "html.parser")
    for tag in soup.select("nav, header, footer, script, style, noscript"):
        tag.decompose()
    main = soup.find("main") or soup.find(id=re.compile("main", re.I)) or soup.body or soup
    h1 = main.find("h1")
    text = html_to_text(str(main))
    if not text:
        raise ParseError("the posting page has no text")
    return {"title": _clean(h1.get_text()) if h1 else None, "text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    try:
        page = get(source["url"], expect="html")
        rows = parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or source["url"])
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")

    def read(row):
        got = get(row["url"])
        return parse_job_page(got.body, got.content_type, row["url"])

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=page.sha256, limit=limit,
                            note="" if rows else "The Assembly has no open jobs right now.")
