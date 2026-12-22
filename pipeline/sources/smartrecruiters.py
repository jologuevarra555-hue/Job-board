"""SmartRecruiters careers sites, read from their public pages: Aecon, Indigo, Reitmans, Sodexo Canada, Videotron. Checked
against the real pages of Aecon and Sodexo on 2026-12-22 (tests/fixtures/smartrecruiters_*.html).

SmartRecruiters' data address (api.smartrecruiters.com) does not allow robots in its robots.txt, so it is not used. The public
pages have no such rule (careers. sends /robots.txt to jobs.smartrecruiters.com, which has none):
 * the job list: https://careers.smartrecruiters.com/<company>, jobs in groups by place ("Aurora, Canada", "5 jobs"), and its
   further pages /<company>/api/groups?page=1, 2, ... ("data-groups-pages" says how many there are);
 * a small employer's list has no groups and no further pages: one plain list;
 * one job: https://jobs.smartrecruiters.com/<company>/<number>-<title>, with schema.org fields written in the page.
Groups of another country are left out; a job whose group names no country is opened, and its own country decides.
"board" in sources.json is the company's name in the address. A job in English and in French with the same reference number
is shown once ("french_copies": true). robots.txt is honoured. No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import quote

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import CA_CODE, CLOSING, parse_date

CAREERS = "https://careers.smartrecruiters.com"
MAX_PAGES = 150
JOB = re.compile(r"^https://jobs\.smartrecruiters\.com/([^/?#]+)/(\d+)(?:-[^/?#]*)?$")
FRENCH = re.compile(r"\b(?:nous|vous|votre|notre|emploi|poste|équipe|avec|dans|pour|des|les)\b", re.I)


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def parse_groups(html: str, company: str) -> tuple:
    """(rows, how many jobs the groups say they hold, how many pages of groups there are or None)"""
    soup = BeautifulSoup(html, "html.parser")
    more = soup.select_one("[data-groups-pages]")
    rows, stated = [], 0
    for group in soup.select("section[data-qty]"):
        head = _s(group.select_one("h3").get_text(" ")) if group.select_one("h3") else None
        stated += int(group["data-qty"]) if str(group["data-qty"]).isdigit() else 0
        for a in group.select("a[href]"):
            m = JOB.match(a["href"].strip())
            if not m or m.group(1).lower() != company.lower():
                continue
            title, kind = a.select_one("h4"), a.select_one(".job-desc")
            ref = re.search(r" - (REF\w+)\s*$", a.get("aria-label") or "")
            rows.append({"url": f"https://jobs.smartrecruiters.com/{m.group(1)}/{m.group(2)}", "posting_url": a["href"].strip(),
                         "job_id": m.group(2), "title": _s(title.get_text(" ")) if title else None, "group": head,
                         "employment_status": _s(kind.get_text(" ")) if kind else None, "reference": ref.group(1) if ref else None})
    if more is None and not rows:
        # A small employer's page has one plain list, without groups (County of Grande Prairie, Merritt). From ten jobs on
        # there may be more than the page shows: then the count is set too high, so that no job is marked as gone.
        for a in soup.select("ul.js-openings-load li.opening-job a[href]"):
            m, title, kinds = JOB.match(a["href"].strip()), a.select_one("h4"), a.select(".job-desc")
            if m and title and m.group(1).lower() == company.lower():
                rows.append({"url": f"https://jobs.smartrecruiters.com/{m.group(1)}/{m.group(2)}", "posting_url": a["href"].strip(),
                             "job_id": m.group(2), "title": _s(title.get_text(" ")), "group": None,
                             "employment_status": _s(kinds[-1].get_text(" ")) if kinds else None, "reference": None})
        return rows, len(rows) if len(rows) < 10 else 2 * len(rows), 1 if rows else None
    pages = str(more["data-groups-pages"]) if more else ""
    return [r for r in rows if r["title"]], stated, int(pages) if pages.isdigit() else None


def country(group) -> "str | None":
    """The country a group's heading names: "Aurora, Canada" -> "Canada"; None for a heading that is not a place."""
    parts = [p.strip() for p in (group or "").split(",")]
    if len(parts) > 1 and parts[-1] in CA_CODE:                      # AECOM leaves the country out for some: "Calgary, AB"
        return "Canada"
    return parts[-1] if len(parts) > 1 and parts[-1] else None


def parse_job(html: str) -> dict:
    main = BeautifulSoup(html, "html.parser").select_one('[itemtype$="schema.org/JobPosting"]')
    if main is None:
        raise ParseError("the page carries no job: it may have been taken down, or the site changed")

    def field(name):
        el = main.select_one(f'[itemprop="{name}"]')
        return _s(el.get("content") or el.get_text(" ")) if el is not None else None
    where = field("addressCountry")
    if where and where.lower() not in ("canada", "ca"):
        raise listed_jobs.Elsewhere([where])
    text = html_to_text("".join(str(s) for s in main.select("section.job-section:not(#st-embed-map)"))) or ""
    closes = CLOSING.search(text)
    return {"title": field("title"), "location": ", ".join(filter(None, (field("addressLocality"), field("addressRegion")))) or None,
            "employment_status": field("employmentType"), "posted_date": (field("datePosted") or "")[:10] or None,
            "closing_date": parse_date(closes.group(1)) if closes else None,
            "closing_date_text": closes.group(0) if closes else None, "text": text}


def without_french_copies(rows: list) -> list:
    """The same reference number in the same place, once in English and once in French: the English one is kept."""
    groups = {}
    for r in rows:
        groups.setdefault((r.get("reference") or r["job_id"], r.get("group")), []).append(r)
    out = []
    for r in rows:
        twins = groups[(r.get("reference") or r["job_id"], r.get("group"))]
        if len(twins) == 2 and FRENCH.search(r["title"]) and not all(FRENCH.search(t["title"]) for t in twins):
            continue
        out.append(r)
    return out


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    company = source["board"]
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    base = f"{CAREERS}/{quote(company, safe='')}"
    rows, stated, pages, complete, sha, n = [], 0, 1, True, None, 0
    while n < min(pages, MAX_PAGES):
        try:
            got = get(f"{base}/api/groups?page={n}" if n else base)
            page, count, total = parse_groups(got.body.decode("utf-8", errors="replace"), company)
            if n == 0 and total is None and not page:
                raise ParseError("the page shows no list of jobs: the company may have its own careers site now")
        except (FetchError, ParseError) as e:
            if not rows:
                kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False
            break
        sha, pages, stated, n = sha or got.sha256, pages if n else (total or 1), stated + count, n + 1
        rows += page
    rows = list({r["url"]: r for r in rows}.values())
    if pages > MAX_PAGES or len(rows) < stated * 0.95:
        complete = False                 # a group can show only its first jobs: nothing is marked closed then
    rows = [r for r in rows if country(r["group"]) in (None, "Canada")]
    if not rows:
        return RunResult("no_postings_found", "The list shows no jobs in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if source.get("french_copies"):
        rows = without_french_copies(rows)
    for r in rows:
        if country(r["group"]):
            r["location"] = r["group"].rsplit(",", 1)[0].strip()
    return listed_jobs.save_in_countries(
        source, out_root, rows, wanted=["Canada"], listing_sha=sha, complete=complete, limit=limit, parse_errors=(ParseError,),
        read=lambda row: parse_job(get(row["posting_url"], expect="html").body.decode("utf-8", errors="replace")))
