"""Careers sites made by DirectEmployers (<company>.jobs, here stantec.jobs), checked against the real pages on 2026-12-22.
Its job pages are empty without a browser; the page's own script then asks for one small data file per job, which is what is
read here. robots.txt of stantec.jobs allows its pages; the host of the data files has none (HTTP 404). Requested:
 * the sitemap (as in schema_jobs.py): every job's address, /<town>/<title>/<32-character id>/job/;
 * one job: https://microsites.dejobs.org/<data_folder>/data/<ID>.json: {"title_exact", "reqid", "html_description",
   "country_short": "CAN", "date_new", ...}.
One job is listed once for each of its towns (up to 17 addresses) with the same "reqid". The text of each names the main town and
its own: "Primary Location: Canada | AB | Calgary", "Other Locations: Canada | ON | Markham". The job is shown once, with the
towns of all its addresses read so far; those are remembered and not read again (listed_jobs.save_in_countries,
one_per_requisition). One address of each title is read first, so that every job is there early while its copies are being read.
sources.json: "sitemap_url", "job_path", "job_pattern" (towns in Canada), "data_folder". No HTTP happens in parse_job."""
import json
import re
import time

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..locations import PROVINCES
from . import listed_jobs, schema_jobs
from .listed_jobs import Elsewhere, ParseError

DATA = "https://microsites.dejobs.org"
JOB = re.compile(r"/([^/]+)/([0-9a-f]{32})/job/?$", re.I)
PLACES = re.compile(r"^(?:Primary Location|Other Locations?|Emplacement principal|Autres? emplacements?)\s*:\s*(.+)$", re.M | re.I)
KIND = re.compile(r"^(?:Employee Status|Statut de l['’]employé|Schedule|Horaire)\s*:\s*(.+)$", re.M | re.I)
TAGS = re.compile(r"(?:\n\s*#[\w-]+)+\s*$")           # "#fr", "#additional": the company's own labels under the text


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def place(code, town):
    """'Calgary, AB'; a town that is only the province's name means the whole province: 'AB'. "Quebec, QC" is the city."""
    whole = not town or (code != "QC" and town.lower() == PROVINCES.get(code, "").lower())
    return code if whole else f"{town}, {code}"


def places(text: str) -> list:
    """The towns in Canada the posting names: 'Canada | AB | Calgary' -> 'Calgary, AB'."""
    out = []
    for line in PLACES.findall(text):
        for one in re.split(r"[;,]\s*(?=[A-Z][\w .]+\|)", line):
            parts = [p.strip() for p in one.split("|") if p.strip()]
            if len(parts) > 1 and parts[0].lower() == "canada":
                out.append(place(parts[1], parts[2] if len(parts) > 2 else None))
    return out


def parse_job(body: bytes) -> dict:
    try:
        j = json.loads(body.decode("utf-8"))
    except ValueError as e:
        raise ParseError(f"the job's data file is not readable: {e}") from e
    if not isinstance(j, dict):
        raise ParseError("the job's data file holds something else than one job: the site may have changed")
    text = html_to_text(j.get("html_description") or "").strip()
    title = _s(j.get("title_exact") or j.get("title"))
    if not (title and text and _s(j.get("reqid"))):
        raise ParseError("the job's title, number or text is missing from its data file")
    if j.get("country_short") != "CAN":
        raise Elsewhere([_s(j.get("country_short")) or "unknown"])
    french = bool(re.search(r"^\s*#fr\s*$", text, re.M | re.I))
    text = TAGS.sub("", text).strip()
    code = _s(j.get("state_short"))
    here = [place(code, _s(j.get("city_exact")))] if code else []
    found, _ = extract_fields(text)
    posted = re.match(r"\d{4}-\d\d-\d\d", j.get("date_new") or "")
    where = "; ".join(dict.fromkeys(places(text) + here)) or None
    return {"title": title, "location": where, "own_location": where, "requisition": _s(j["reqid"]),
            "source_job_id": _s(j["reqid"]), "language": "fr" if french else "en",
            "employment_status": ", ".join(KIND.findall(text)) or None, "salary_text": found.get("salary_text"),
            "posted_date": posted.group(0) if posted else None, "text": text}


def rows_from(addresses: list) -> list:
    """One row per address; the first address of each title comes before the other addresses of the same titles."""
    first, more, seen = [], [], set()
    for url in addresses:
        m = JOB.search(url)
        if not m:
            continue
        title = m.group(1).lower()
        (more if title in seen else first).append(
            {"url": url, "job_id": m.group(2).upper(), "title": title.replace("-", " ").capitalize(), "title_from_address": True})
        seen.add(title)
    return first + more


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        entries, _ = schema_jobs.list_jobs(source, fetch_fn, robots_fn)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except schema_jobs.ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    rows = rows_from([url for url, _ in entries])
    if not rows:
        return RunResult("no_postings_found", "No job addresses were found. Not treating that as 'all closed'. Saved postings were kept.")
    if len(rows) > int(source.get("max_jobs", 4000)):
        return RunResult("parse_failed", f"{len(rows)} addresses listed, more than the safety limit. Nothing was changed.")

    def read(row):
        return parse_job(get(f"{DATA}/{source['data_folder']}/data/{row['job_id']}.json").body)
    return listed_jobs.save_in_countries(source, out_root, rows, read=read, wanted=["Canada"], one_per_requisition=True, limit=limit)
