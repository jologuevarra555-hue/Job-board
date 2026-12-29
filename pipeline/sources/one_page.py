"""Organizations that show all their jobs on one page of their own website, each in a block that opens when it is clicked,
with no page of its own per job. One reader for all of them; what differs is said in sources.json:

    {"id": "example", "company": "Example Society", "adapter": "one_page", "url": "https://example.org/careers/",
     "job_selector": ".accordion-item", "title_selector": "h4", "enabled": true}

 * "job_selector" (CSS): the block that holds one job, its title and its text.
 * "title_selector" (CSS, default: the block's first heading): the title inside that block.
 * "title_before" (CSS): the element just before the block that holds the title, when the title stands outside the block (the
   towns' "Govstack" sites: p.tab, then div.info, for each job).
 * "heading_selector" (CSS), instead of "job_selector": for a page that is one long text. Each such heading starts a job, and the
   job's text runs to the next one. "until" (CSS): what ends the last job ("How to apply" for all of them, a contact form).
 * "skip_text": a pattern for blocks whose text says the job is gone ("(POSITION FILLED)").
 * "pages": more pages of the same kind, for an organization with one page per kind of work.
 * "title_prefix": a pattern for what stands before the title in every posting ("FMTDAD – "); "title_suffix": for what stands
   after it (Vancouver Hospice Society: "Registered Nurse · $41.42/hour based on experience").
 * "place_pattern": a pattern for the words of the text that name the town (Troy Life & Fire Safety; as in own_pages.py).
 * "skip_titles": a pattern for blocks that are not jobs ("General application"); see listed_jobs.py.
A block that holds only a link to its posting ("View Posting") is a job too: that PDF or Word file is read (pdf_list.py).
A job's address is the page's address and its title ("https://example.org/careers/#cook"), so a job keeps its record from
one run to the next; visitors open the page itself. A block that is too short to be a posting is not a job. When no block at
all is found, that counts as an empty list only if the page still says the "empty_text" given in sources.json (a pattern for
"no openings right now"); otherwise the layout may have changed, and no saved job is marked as gone.
robots.txt is honoured for every page. No HTTP happens in the parse functions."""
import copy
import re
import time
import unicodedata
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from ..extract import extract_fields, find_date
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import same_site
from . import listed_jobs
from .listed_jobs import ParseError
from .own_pages import _place, _said, _text, place_of_part, says
from .pdf_list import parse_document

MIN_TEXT = 200          # shorter than this is a notice, not a posting
END_DATE = re.compile(r"^Posting End Date\s*:\s*([^\n]{6,40})$", re.I | re.M)      # Conservation Halton
SKIP_LINK = re.compile(r"(?:skip|jump) to |aller au |passer au ", re.I)
APPLY = re.compile(r"apply|view (?:the |full )?(?:job|posting)|full (?:job )?(?:posting|description)", re.I)


def _slug(title: str) -> str:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "job"


def _drop_menus(soup, marks: set) -> None:
    """Takes out the site's own menu, header and footer: on a page with one job, that job's text is the whole page. One that holds a job stays."""
    outside = [x for x in soup.find_all(["header", "footer"]) if not x.find_parent(["main", "article", "section"])]
    links = [a for a in soup.select('a[href^="#"]') if SKIP_LINK.match(_text(a))]
    for x in soup.find_all("nav") + outside + links:
        if id(x) not in marks and not any(id(y) in marks for y in x.find_all(True)):
            x.extract()


def split_at_headings(soup, source) -> list:
    """(title, block) for each heading: what stands between it and the next one, however deep each of them is nested."""
    ends = soup.select(source["until"]) if source.get("until") else []
    heads = [h for h in soup.select(source["heading_selector"]) if _text(h)]
    marks = {id(x) for x in heads + ends}
    _drop_menus(soup, marks)

    def holds_mark(el):
        return id(el) in marks or (isinstance(el, Tag) and any(id(x) in marks for x in el.find_all(True)))
    out = []
    for h in heads:
        top = h
        while top.parent is not None and top.parent.name not in ("body", "html", "[document]") and not any(
                id(x) in marks and x is not h for x in top.parent.find_all(True)):
            top = top.parent
        block = soup.new_tag("div")
        parts = [top] if top is not h else []
        for el in top.next_siblings:
            if holds_mark(el):
                break
            parts.append(el)
        title = _text(h)
        for el in parts:
            block.append(copy.copy(el))
        for x in block.find_all(h.name):                      # the title itself, inside its own wrapper
            if _text(x) == title:
                x.decompose()
                break
        if out and len(_text(out[-1][1])) < 40:               # two headings in a row: "Service Coordinator", "New Outlook Program"
            title = f"{out.pop()[0]} – {title}"
        out.append((title, block))
    return out


def _title(el) -> str:
    """"Support Worker (Click to Expand)" is about the button, not the job."""
    return re.sub(r"\s*\((?:click|tap|press)\b[^)]*\)\s*$", "", _text(el), flags=re.I)


def blocks_of(soup, source) -> list:
    if source.get("heading_selector"):
        return split_at_headings(soup, source)
    out = []
    for block in soup.select(source["job_selector"]):
        if source.get("title_before"):               # the block's own first heading belongs to the job's text
            out.append((_title(next((x for x in block.find_previous_siblings() if x.css.match(source["title_before"])), None)), block))
            continue
        head = block.select_one(source.get("title_selector") or "h1, h2, h3, h4, h5, h6, summary")
        title = _title(head)
        if title:
            head.decompose()
        out.append((title, block))
    return out


def parse_page(html: str, url: str, source) -> list:
    soup = BeautifulSoup(html, "html.parser")
    for x in soup.find_all("svg"):                            # a drawn arrow has a name too: "Accordion toggle open button"
        x.decompose()
    rows, used, words = [], {}, len(_text(soup))
    blocks = blocks_of(soup, source)
    for title, block in blocks:
        if source.get("title_prefix"):
            title = re.sub(rf"^(?:{source['title_prefix']})", "", title or "").strip()
        if source.get("title_suffix"):
            title = re.sub(rf"(?:{source['title_suffix']})$", "", title or "").strip() or title
        if not title:
            continue
        links = [(urljoin(url, a["href"]), _text(a)) for a in block.find_all("a", href=True)]
        for x in block.find_all(["script", "style", "form", "noscript", "button"]):
            x.decompose()
        text = html_to_text(str(block)).strip()
        if source.get("skip_text") and re.search(source["skip_text"], text, re.I):
            continue
        if len(text) < int(source.get("min_text", MIN_TEXT)):
            document = next((u for u, words in links if same_site(u, url) and APPLY.search(words)), None)
            if document:
                rows.append({"url": document, "posting_url": document, "title": title, "job_id": None})
            continue
        slug = _slug(title)
        used[slug] = used.get(slug, 0) + 1
        key = slug if used[slug] == 1 else f"{slug}-{used[slug]}"
        found, _ = extract_fields(text)
        if not found.get("closing_date") and (m := END_DATE.search(text)) and (day := find_date(m[1])[0]):
            found.update(closing_date=day, closing_date_text=m[0])
        named = source.get("place_pattern") and re.search(source["place_pattern"], text, re.M)
        rows.append({
            "url": f"{url}#{key}", "posting_url": url, "job_id": found.get("source_job_id") or key, "title": title, "text": text,
            # "no_form_links": the form is on another company's site (Conservation Halton), so the job opens on the employer's own page.
            "application_url": next((u for u, words in links if u.startswith("https://") and APPLY.search(words)
                                     and not source.get("no_form_links")), None),
            "location": _place(text, named[0].strip() if named else None) or place_of_part(re.split(r" [-–—] ", title)[-1]), "department": _said(text, "Department"),
            "employment_status": found.get("employment_status") or _said(text, "Type", "Job Type", "Employment Type", "Position Type"),
            "salary_text": found.get("salary_text"), "closing_date": found.get("closing_date"),
            "closing_text": found.get("closing_date_text")})
    if not rows and not (source.get("empty_text") and re.search(source["empty_text"], soup.get_text(" "), re.I)):
        check = f", or it is a robot check: the page has no text ({says(soup)})" if words < 200 else ""
        raise ParseError(f"no job was found on {url} ({len(blocks)} blocks): the site layout may have changed{check}")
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
    return listed_jobs.save(source, out_root, rows, read=lambda r: parse_document(get(r["url"]).body, r), listing_sha=sha, complete=not unread, limit=limit,
                            note="".join(f" {e}." for e in unread))
