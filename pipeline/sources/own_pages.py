"""Organizations that list their jobs on their own website: a careers page with a link to one page of text per job, and no
hiring system or standard job data behind it. One reader for all of them; what differs is said in sources.json:

    {"id": "example", "company": "Example Society", "adapter": "own_pages", "url": "https://example.org/careers/",
     "job_path": "^/jobs/[a-z0-9-]+/?$", "text_selector": "article .entry-content", "enabled": true}

 * "job_path": a pattern for the path of a job page's address. Only links on the careers page, to the same site, whose path
   matches are read; an application form ("/apply") never is.
 * "link_selector" (CSS): when job pages have no address of their own kind ("/finance-manager"): only these links are jobs.
 * "text_selector" (CSS): the part of the job page that holds the posting. Without it: the page's <main> or <article>.
 * "title_selector" (CSS, default "h1"): the job's title on its page. The links often say only "Learn more". A page
   without it: the page's <title>, up to the " | " before the organization's name.
 * "location_selector" (CSS): where the page shows the job's town, for an organization with work in several (PHS: Vancouver
   and Victoria). Without it: a "Location" or "Province" line in the text, when that names a town or province.
 * "title_prefix": a pattern cut from the start of titles ("Careers: ").
 * "skip_titles": a pattern for links that are not jobs (a call for board members).
A link to a page that is gone (HTTP 404) is left out: people could not open that job either.
The day a job was posted is the page's own publication date, where it states one. The job's text gives the pay, closing date
and hours where it states them (pipeline/extract.py). A page whose text is not found is reported, never guessed at.
The fetching rules (robots.txt, waiting, what counts as closed) are html_pages.fetch_source's, unchanged. No HTTP happens in the parse functions."""
import re
from datetime import date
from types import SimpleNamespace
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..htmltext import html_to_text
from ..locations import resolve
from ..urls import absolute, canonical, same_site
from . import html_pages

NEVER = re.compile(r"/(?:apply|login|sign-?in)\b", re.I)
# a line with only the pay (Collage)
PAY_LINE = re.compile(r"^\$[\d,.]+ ?[-–] ?\$[\d,.]+(?: CAD)? per (?:year|hour)$", re.I | re.M)
VAGUE = re.compile(r"(?:learn|read|find out) more|apply(?: now\b.*)?|(?:view|see)(?: (?:the|full|job))* ?(?:details|posting|job|description)?|"
                   r"more (?:info|information|details)|details", re.I)
MIN_TEXT = 200          # shorter than this is a menu or a notice, not a posting


class ParseError(Exception):
    pass


def _text(el) -> str:
    return " ".join(el.get_text(" ").split()) if el else ""


def _said(text, *names):
    """The value of a "Location: Edmonton, AB" line, or of a line that says only "Location" (the next line then)."""
    for name in names:
        m = re.search(rf"(?mi)^[*\s]*{re.escape(name)}[*\s]*(?::[*\s]*|\n\s*)([^\n]+)", text)
        if m and len(m.group(1)) <= 100:
            return m.group(1).strip(" *") or None
    return None


def _place(text, shown=None):
    """The place the page shows ("location_selector"), else what a "Location" or "Province" line says, when it names a
    town or province: "In person." or a shelter's name is left to pipeline/locations.py."""
    for said in (shown, _said(text, "Location", "Work Location"), _said(text, "Province")):
        if said and resolve("", said, "")[0]:
            return said
    return None


def parse_listing(html: str, base_url: str, source) -> list:
    soup = BeautifulSoup(html, "html.parser")
    path, skip = re.compile(source["job_path"]), re.compile(source.get("skip_titles") or r"(?!)", re.I)
    rows = {}
    for a in soup.select(source["link_selector"]) if source.get("link_selector") else soup.find_all("a", href=True):
        if not a.get("href"):
            continue
        url = canonical(absolute(base_url, a["href"].strip()).partition("#")[0])
        where = urlsplit(url)
        if not url.startswith("https://") or not same_site(url, base_url) or where.query:
            continue
        if not path.search(where.path) or NEVER.search(where.path) or url == canonical(base_url):
            continue
        row = rows.setdefault(url, {"url": url, "job_id": None, "title": "", "category": None, "employment_status": None,
                                    "department": None, "closing_text": None, "closing_date": None})
        said = _text(a)
        if said and not VAGUE.fullmatch(said) and len(said) > len(row["title"]):
            row["title"] = said
    if not rows and len(_text(soup)) < 200:
        raise ParseError("the careers page has no text: the site may have changed")
    for r in rows.values():                      # a link that says only "Learn more": the address names the job
        r["title"] = r["title"] or urlsplit(r["url"]).path.rstrip("/").split("/")[-1].replace("-", " ").capitalize()
    return [r for r in rows.values() if not skip.search(r["title"])]


def _posted(html):
    """The day the page was published, which most website systems state for search engines. Not used when the page was still
    being changed four months later: then it is an old page used again for a new posting (PHS: published 2024, changed 2026)."""
    def day(name, key):
        m = re.search(rf'property="article:{name}"[^>]*content="(\d{{4}}-\d\d-\d\d)', html) or \
            re.search(rf'"{key}"\s*:\s*"(\d{{4}}-\d\d-\d\d)', html)
        try:
            return date.fromisoformat(m[1]) if m else None
        except ValueError:
            return None
    published, changed = day("published_time", "datePublished"), day("modified_time", "dateModified")
    return published.isoformat() if published and (changed is None or (changed - published).days <= 120) else None


def parse_job_page(html: str, url: str, source) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title = _text(soup.select_one(source.get("title_selector") or "h1")) or re.split(r" [|–] ", _text(soup.title))[0]
    place = _text(soup.select_one(source["location_selector"])) if source.get("location_selector") else None
    if source.get("title_prefix"):
        title = re.sub(rf"^(?:{source['title_prefix']})", "", title).strip()
    if not place:                                         # Collage: "Full Time . Sudbury, ON . $60,000"
        place = next((_text(x) for x in soup.select(".ATS-commitment-and-location span") if any(resolve("", _text(x), "")[0].values())), None)
    for dot in soup.select(".ATS-bullet-point"):          # Collage: a drawn dot between "Full Time", "Remote" and the pay
        dot.replace_with(soup.new_tag("br"))
    body = soup.select(source["text_selector"]) if source.get("text_selector") else [soup.find("main") or soup.find("article")]
    for b in filter(None, body):
        for x in b.find_all(["script", "style", "nav", "form", "header", "footer", "noscript"]) + b.select(".author-block"):
            x.decompose()                                 # .author-block: about the employee who wrote the page (Greenpeace)
    text = "\n".join(filter(None, (html_to_text(str(b)).strip() for b in body if b))).strip()
    if len(text) < MIN_TEXT:
        raise ParseError("the job's text was not found in the page: the site layout may have changed")
    found, _ = extract_fields(text)
    status = found.get("employment_status") or ""
    if re.fullmatch(r"(?:open|closed|active)\b.*", status, re.I):            # the posting's status, not the job's
        status = ""
    return {"source_job_id": found.get("source_job_id"), "title": title or None, "category": None,
            "employment_status": status or _said(text, "Type", "Job Type", "Employment Type", "Position Type", "Status", "Job Status"),
            "department": _said(text, "Department"), "classification": None, "location": _place(text, place),
            "salary_text": found.get("salary_text") or (m[0].strip() if (m := PAY_LINE.search(text)) else None),
            "posted_date": _posted(html), "closing_date": found.get("closing_date"),
            "closing_date_text": found.get("closing_date_text"), "text": text}


def fetch_source(source, out_root, **kw):
    site = SimpleNamespace(ParseError=ParseError, DROP_MISSING=True, parse_listing=lambda html, base: parse_listing(html, base, source),
                           parse_job_page=lambda html, url: parse_job_page(html, url, source))
    return html_pages.fetch_source(site, source, out_root, **kw)
