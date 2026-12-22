"""Organizations that show all their jobs on one page of their own website, each in a block that opens when it is clicked,
with no page of its own per job. One reader for all of them; what differs is said in sources.json:

    {"id": "example", "company": "Example Society", "adapter": "one_page", "url": "https://example.org/careers/",
     "job_selector": ".accordion-item", "title_selector": "h4", "enabled": true}

 * "job_selector" (CSS): the block that holds one job, its title and its text.
 * "title_selector" (CSS, default: the block's first heading): the title inside that block.
 * "title_before" (CSS): the element just before the block that holds the title, when the title stands outside the block (the
   towns' "Govstack" sites: p.tab, then div.info, for each job).
 * "pages": more pages of the same kind, for an organization with one page per kind of work.
 * "title_prefix": a pattern for what stands before the title in every posting ("FMTDAD – ").
 * "skip_titles": a pattern for blocks that are not jobs ("General application"); see listed_jobs.py.
A job's address is the page's address and its title ("https://example.org/careers/#cook"), so a job keeps its record from
one run to the next; visitors open the page itself. A block that is too short to be a posting is not a job. When no block at
all is found, that counts as an empty list only if the page still says the "empty_text" given in sources.json (a pattern for
"no openings right now"); otherwise the layout may have changed, and no saved job is marked as gone.
robots.txt is honoured for every page. No HTTP happens in the parse functions."""
import re
import time
import unicodedata
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .own_pages import _place, _said, _text

MIN_TEXT = 200          # shorter than this is a notice, not a posting
APPLY = re.compile(r"apply|view (?:the |full )?(?:job|posting)|full (?:job )?(?:posting|description)", re.I)


def _slug(title: str) -> str:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "job"


def parse_page(html: str, url: str, source) -> list:
    soup = BeautifulSoup(html, "html.parser")
    rows, used = [], {}
    blocks = soup.select(source["job_selector"])
    for block in blocks:
        if source.get("title_before"):
            head = next((x for x in block.find_previous_siblings() if x.css.match(source["title_before"])), None)
        else:
            head = block.select_one(source.get("title_selector") or "h1, h2, h3, h4, h5, h6, summary")
        title = _text(head)
        if source.get("title_prefix"):
            title = re.sub(rf"^(?:{source['title_prefix']})", "", title).strip()
        if not title:
            continue
        links = [(urljoin(url, a["href"]), _text(a)) for a in block.find_all("a", href=True)]
        head.decompose()
        for x in block.find_all(["script", "style", "form", "noscript", "button"]):
            x.decompose()
        text = html_to_text(str(block)).strip()
        if len(text) < int(source.get("min_text", MIN_TEXT)):
            continue
        slug = _slug(title)
        used[slug] = used.get(slug, 0) + 1
        key = slug if used[slug] == 1 else f"{slug}-{used[slug]}"
        found, _ = extract_fields(text)
        rows.append({
            "url": f"{url}#{key}", "posting_url": url, "job_id": found.get("source_job_id") or key, "title": title, "text": text,
            "application_url": next((u for u, words in links if u.startswith("https://") and APPLY.search(words)), None),
            "location": _place(text) or _place("", re.split(r" [-–—] ", title)[-1]), "department": _said(text, "Department"),
            "employment_status": found.get("employment_status") or _said(text, "Type", "Job Type", "Employment Type", "Position Type"),
            "salary_text": found.get("salary_text"), "closing_date": found.get("closing_date"),
            "closing_text": found.get("closing_date_text")})
    if not rows and not (source.get("empty_text") and re.search(source["empty_text"], soup.get_text(" "), re.I)):
        raise ParseError(f"no job was found on {url} ({len(blocks)} blocks): the site layout may have changed")
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    rows, sha, unread = [], None, []
    try:
        for url in [source["url"], *source.get("pages", [])]:
            got = get(url, expect="html")
            sha = sha or got.sha256
            try:
                rows += parse_page(got.body.decode("utf-8", errors="replace"), url, source)
            except ParseError as e:
                unread.append(str(e))
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if unread and not rows:
        return RunResult("parse_failed", f"{unread[0]}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The page says there are no openings. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=sha, complete=not unread, limit=limit,
                            note="".join(f" {e}." for e in unread))
