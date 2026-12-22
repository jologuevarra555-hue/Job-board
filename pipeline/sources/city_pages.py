"""City careers sites that are plain web pages: one list of open jobs and one page of text per job. The layouts below
were written from the real pages sampled on 2026-12-21 (tests/fixtures/city_pages_*):
 * nanaimo   (City of Nanaimo): a card per job (title, Opens, Closes, Competition, Status) with a "View Job Posting" link;
             the job page has Department / Closing Date / Competition above the text.
 * northbay  (City of North Bay): a table (Title, Posted On, Ends); each link leads to the job's page, which names a
             Posting ID, the hours, the rate and the duration.
 * saanich   (District of Saanich): a table (category, title, department, position type, closing date); the job page has
             the same facts and more (competition number, salary, posted date) as "Label: value" lines above the text.
sources.json names the layout with "layout". The fetching rules (robots.txt, waiting, what counts as closed) are
html_pages.fetch_source's, unchanged. No HTTP happens in the parse functions."""
import re
from datetime import datetime
from types import SimpleNamespace

from bs4 import BeautifulSoup

from ..htmltext import html_to_text
from ..urls import absolute, canonical, same_site
from . import html_pages

DATE = re.compile(r"\b([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (\d{4})\b")


class ParseError(Exception):
    pass


def _text(el) -> str:
    return " ".join(el.get_text(" ").split()) if el else ""


def date_in(s):
    """'Closes: Jan 04, 2027 4:30 PM' or 'January 4, 2027' -> '2027-01-04'; no date in it ('until filled') -> None."""
    m = DATE.search(s or "")
    try:
        return datetime.strptime(" ".join(m.groups()), "%b %d %Y").strftime("%Y-%m-%d") if m else None
    except ValueError:
        return None


def _row(a, base_url, **fields):
    url = canonical(absolute(base_url, a["href"]))
    if not url.startswith("https://") or not same_site(url, base_url):
        return None
    closing = fields.pop("closing_text", None) or None
    return {"url": url, "job_id": None, "title": _text(a), "category": None, "employment_status": None,
            "department": None, "closing_text": closing, "closing_date": date_in(closing), **fields}


def _unique(rows):
    seen = {}
    for r in rows:
        if r and r["title"]:
            seen.setdefault(r["url"], r)
    return list(seen.values())


def _job(title, body, **fields):
    text = html_to_text(str(body)).strip() if body else ""
    if len(text) < 200:
        raise ParseError("the job's text was not found in the page: the site layout may have changed")
    return {"source_job_id": None, "title": title or None, "category": None, "employment_status": None, "department": None,
            "classification": None, "location": None, "salary_text": None, "closing_date": None, "closing_date_text": None,
            **fields, "text": text}


def _label(text, *names):
    """The value after 'Label:' in the job's own text, on the same line or the next one."""
    for name in names:
        m = re.search(rf"(?mi)^[*\s]*{re.escape(name)}\s*:[*\s]*([^\n]+)", text)
        if m:
            return m.group(1).strip(" *") or None
    return None


# --- City of Nanaimo

def nanaimo_listing(html, base_url):
    cards = BeautifulSoup(html, "html.parser").select(".grid-container .grid-item")
    if not cards:
        raise ParseError("the job cards were not found: the page layout may have changed")
    rows = []
    for card in cards:
        h, link = card.find("h3"), card.select_one('a.readmore[href*="/job-postings/"]')
        if not h or not link:
            continue
        said = {k.strip(): v.strip() for k, _, v in (_text(d).partition(":") for d in card.select(".time, .date"))}
        number = said.get("Competition")
        row = _row(link, base_url, closing_text=said.get("Closes"), job_id=number if number not in (None, "", "N/A") else None)
        if row:
            row["title"] = _text(h)
        rows.append(row)
    return _unique(rows)


def nanaimo_job(html, url):
    main = BeautifulSoup(html, "html.parser").select_one("main#content .maincontent")
    heads = main.find_all("h1") if main else []
    if len(heads) < 2:                       # "City Employment", then the job's own title
        raise ParseError("the job's title was not found in the page: the site layout may have changed")
    body = heads[-1].parent
    title = _text(heads[-1])
    text = html_to_text(str(body))
    closing = _label(text, "Closing Date")
    return _job(title, body, department=_label(text, "Department"), closing_date=date_in(closing), closing_date_text=closing)


# --- City of North Bay

def northbay_listing(html, base_url):
    links = BeautifulSoup(html, "html.parser").select('tr a[href*="/current-employment-opportunities/"]')
    if not links:
        raise ParseError("the job table was not found: the page layout may have changed")
    rows = []
    for a in links:
        cells = [_text(td) for td in a.find_parent("tr").find_all("td")]
        rows.append(_row(a, base_url, closing_text=cells[2] if len(cells) > 2 else None))
    return _unique(rows)


def northbay_job(html, url):
    soup = BeautifulSoup(html, "html.parser")
    number = soup.find(string=re.compile(r"Posting ID"))
    body = number.find_parent("div") if number else None
    if body is None:
        raise ParseError("the Posting ID was not found in the page: the site layout may have changed")
    text = html_to_text(str(body))
    # the title comes from the list: the page has it only as a bold line
    return _job(None, body, source_job_id=re.sub(r".*Posting ID:?\s*", "", _text(number.parent)) or None,
                employment_status=_label(text, "Duration"), salary_text=_label(text, "Hourly Rate", "Salary", "Salary Range"))


# --- District of Saanich

def saanich_listing(html, base_url):
    table = BeautifulSoup(html, "html.parser").select_one("table.jobs-table")
    if table is None:
        raise ParseError("the job table was not found: the page layout may have changed")
    rows = []
    for tr in table.select("tbody tr"):
        a = tr.select_one(".jobs-title a[href]")
        cell = lambda name: _text(tr.select_one(f".jobs-{name}")) or None
        if a:
            rows.append(_row(a, base_url, closing_text=cell("closing"), category=cell("category"),
                             department=cell("department"), employment_status=cell("type")))
    return _unique(rows)


def saanich_job(html, url):
    body = BeautifulSoup(html, "html.parser").select_one("#jobs-detail")
    if body is None:
        raise ParseError("the job details were not found in the page: the site layout may have changed")
    said = {_text(p.select_one(".opportunities-detail-title")).rstrip(": "): _text(p.select_one(".opportunities-detail-value"))
            for p in body.select(".opportunities-detail-wrapper")}
    closing = said.get("Closing Date") or None
    return _job(said.get("Job Title"), body, source_job_id=said.get("Competition Number") or None,
                category=said.get("Category") or None, department=said.get("Department") or None,
                employment_status=said.get("Position Type") or None, salary_text=said.get("Salary") or None,
                closing_date=date_in(closing), closing_date_text=closing)


LAYOUTS = {"nanaimo": (nanaimo_listing, nanaimo_job), "northbay": (northbay_listing, northbay_job),
           "saanich": (saanich_listing, saanich_job)}


def fetch_source(source, out_root, **kw):
    listing, job = LAYOUTS[source["layout"]]
    return html_pages.fetch_source(SimpleNamespace(parse_listing=listing, parse_job_page=job, ParseError=ParseError),
                                   source, out_root, **kw)
