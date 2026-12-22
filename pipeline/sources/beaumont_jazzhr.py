"""City of Beaumont (https://cityofbeaumont.applytojob.com/apply), a JazzHR careers site. Checked against the real pages saved
on 2026-11-29 (tests/fixtures/beaumont_*).

The owner approved a narrow exception (2026-11-29): on JazzHR every address starts with /apply, including the public job
description pages, which Job Finder otherwise never opens. Exactly two kinds of address are read here:
 * the job list, https://cityofbeaumont.applytojob.com/apply (one <li class="list-group-item"> per job: title link,
   location, department);
 * a job's public description page, https://cityofbeaumont.applytojob.com/apply/<job code>/<title-slug>, which carries a
   schema.org JobPosting (title, description, employment type, location).
Nothing deeper (/apply/<code>/<slug>/..., application steps, uploads, sign-in) is ever requested, and nothing is submitted:
job_link() only accepts the two forms above, and only GET requests are made (see html_pages.py).

The JobPosting's validThrough is JazzHR's automatic listing expiry (90 days after posting), not the employer's deadline,
so it is not used as a closing date; a closing date is taken only from the posting text itself.
No HTTP happens here."""
import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..htmltext import html_to_text
from ..urls import absolute, canonical
from . import html_pages

HOST = "cityofbeaumont.applytojob.com"      # the first JazzHR site; others (Parkland County, Iqaluit) use the same reader
JOB_PATH = re.compile(r"^/apply/([A-Za-z0-9]{6,20})/([A-Za-z0-9-]+)/?$")


class ParseError(Exception):
    pass


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_link(href, base_url):
    """(url, job code) for a public job description page, else None. Only /apply/<code>/<slug> is accepted: never the job
    list itself, never anything below a job page (application steps), never another host. The host is the JazzHR site the
    page was read from (sources.json "url"), so one reader serves every employer on JazzHR."""
    host = site_host(base_url)
    url = canonical(absolute(base_url, href))
    s = urlsplit(url)
    m = JOB_PATH.match(s.path)
    if s.netloc != host or not m or s.query:
        return None
    return f"https://{host}/apply/{m.group(1)}/{m.group(2)}", m.group(1)


def site_host(url) -> str:
    """The employer's own <name>.applytojob.com host from the address being read; anything else falls back to HOST."""
    netloc = urlsplit(url or "").netloc.lower()
    return netloc if re.fullmatch(r"[a-z0-9-]+\.applytojob\.com", netloc) else HOST


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    box = soup.find("div", class_="jobs-list")
    if box is None:
        raise ParseError("the job list (jobs-list) was not found: the page layout may have changed")
    rows, seen = [], set()
    for li in box.find_all("li", class_="list-group-item"):
        a = li.find("a", href=True)
        got = job_link(a["href"], base_url) if a else None
        if not got or got[0] in seen:
            continue
        seen.add(got[0])
        info = [_clean(x.get_text(" ")) for x in li.select("ul.list-group-item-text > li")]
        rows.append({"url": got[0], "job_id": got[1], "title": _clean(a.get_text(" ")),
                     "location": info[0] if info else None, "category": info[1] if len(info) > 1 else None,
                     "department": info[1] if len(info) > 1 else None,
                     "closing_text": None, "closing_date": None})
    return rows


EMPLOYMENT = {"FULL_TIME": "Full-time", "PART_TIME": "Part-time", "CONTRACTOR": "Contract", "TEMPORARY": "Temporary",
              "INTERN": "Intern", "VOLUNTEER": "Volunteer", "PER_DIEM": "Per diem", "OTHER": None}


def _job_posting(soup):
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "", strict=False)
        except ValueError:
            continue
        for d in data if isinstance(data, list) else [data]:
            if isinstance(d, dict) and d.get("@type") == "JobPosting":
                return d
    return None


def _shown_on_page(soup):
    """The same facts from the page as people see it. JazzHR leaves the JobPosting out of some public pages (ten of
    WoodGreen's fourteen on 2026-12-22), which show the title, place, type and full text all the same."""
    title, body = soup.select_one(".job-header h2"), soup.select_one("#job-description")
    if title is None or body is None or len(_clean(body.get_text(" "))) < 200:
        return None
    said = {d.get("title"): _clean(d.get_text(" ")) for d in soup.select(".job-attributes-container > div[title]")}
    place = re.sub(r",? Canada$", "", said.get("Location") or "")
    return {"title": _clean(title.get_text(" ")), "description": str(body), "employmentType": said.get("Type"),
            "jobLocation": {"address": {"addressLocality": place}}}


def parse_job_page(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    jp = _job_posting(soup)
    if not jp or not jp.get("title") or not jp.get("description"):
        jp = _shown_on_page(soup)
    if not jp:
        raise ParseError("no job data (JobPosting) in the page: the site layout may have changed")
    text = html_to_text(jp["description"])
    found, _ = extract_fields(text)              # salary and any closing date stated in the posting itself
    addr = ((jp.get("jobLocation") or {}).get("address") or {}) if isinstance(jp.get("jobLocation"), dict) else {}
    place = ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressRegion")) if x) or None
    etype = jp.get("employmentType")
    etype = EMPLOYMENT.get(etype, _clean(str(etype)).title() if etype else None) if not isinstance(etype, list) else \
        ", ".join(filter(None, (EMPLOYMENT.get(e, e) for e in etype)))
    m = JOB_PATH.match(urlsplit(url).path)
    return {
        "source_job_id": m.group(1) if m else None,
        "title": _clean(jp["title"]),
        "category": None,
        "employment_status": etype or None,
        "department": None,
        "classification": None,
        "location": place,
        "salary_text": found.get("salary_text"),
        "posted_date": jp.get("datePosted"),
        "closing_date": found.get("closing_date"),
        "closing_date_text": found.get("closing_date_text"),
        "text": text or None,
    }


def fetch_source(source, out_root, **kw):
    import sys
    return html_pages.fetch_source(sys.modules[__name__], source, out_root, **kw)
