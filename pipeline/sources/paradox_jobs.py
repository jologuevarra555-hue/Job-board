"""Careers sites built with Paradox (its restaurant edition is McHire): McDonald's Canada, Rexall, FedEx, GFL, Nike.
Checked against the real pages on 2026-12-22 (tests/fixtures/paradox_*). Their robots.txt files allow every page.

 * the job list: sources.json "url", then <url>/page/<n>. Each page carries its rows as data ("window.__PRELOAD_STATE__"):
   jobSearch.totalJob and jobSearch.jobs, with every job's place ("city", "stateAbbr", "country"), so jobs abroad are left out
   without opening them (sources.json "countries", default Canada).
 * one job: https://<site>/<title>/job/<number>, with standard job data (schema.org "JobPosting", read by schema_jobs).

"join_towns": true (McDonald's: about 4,800 jobs, the same few posts at every restaurant, word for word): the same post at several
restaurants of one town is shown once, and its text lists the restaurants with a link to each one's own page.
"list_hours" (default 0): a long list (McDonald's: nearly 500 pages) is read again only after so many hours; the runs between read
the job pages still waiting. The list as last read is kept in list.json next to postings.json; when a run's time ends in the
middle of it, the next run goes on from that page.
robots.txt is honoured. No HTTP happens in the parse functions."""
import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

from ..budget import exhausted
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..injection import WITHHELD
from ..storage import read_json, write_json_atomic
from ..urls import canonical
from . import listed_jobs, schema_jobs
from .schema_jobs import ParseError

STATE = re.compile(r"window\.__PRELOAD_STATE__\s*=\s*")
MAX_PAGES = 800
# how a restaurant owner's copy of an earlier ad is named: "Copy - Copy - Shift Manager" ("Copy Editor" is a job)
COPY = re.compile(r"^(?:\s*cop(?:y|ie)\s*(?:[-:–]+|\b(?:of|de)\b)\s*)+(?=\S)", re.I)


def _s(v):
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v or None


def town(name) -> "str | None":
    """'MELVILLE' and 'BroSSard' as people write them; a name already in ordinary letters is kept."""
    name = _s(name)
    if not name or re.fullmatch(r"[A-ZÀ-Ý][a-zà-ÿ'’.]+(?:[ -](?:[A-ZÀ-Ý][a-zà-ÿ'’.]*|[a-zà-ÿ]{1,3}))*", name) or re.match(r"(?:Mc|Mac|La|De|Le)[A-Z]", name):
        return name
    words = re.split(r"([ -])", name.lower())
    small = {"of", "the", "and", "on", "de", "la", "le", "du", "des", "sur", "au", "aux"}
    out = "".join(w if i and w in small else w[:1].upper() + w[1:] for i, w in enumerate(words))
    return re.sub(r"\b(Mc|L'|D'|O')([a-zà-ÿ])", lambda m: m.group(1) + m.group(2).upper(), out)


def place(loc: dict) -> "str | None":
    return ", ".join(x for x in (town(loc.get("city")), _s(loc.get("stateAbbr")) or _s(loc.get("state"))) if x) or None


def parse_list(html: str, page_url: str) -> tuple:
    """(rows of every country, how many jobs the site states)"""
    m = STATE.search(html)
    try:
        data = json.JSONDecoder().raw_decode(html, m.end())[0]["jobSearch"] if m else None
        jobs, total = (data["jobs"], int(data["totalJob"])) if data else (None, None)
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError(f"the job list's data is not as expected ({e}): the site may have changed") from e
    if not isinstance(jobs, list):
        raise ParseError("the page carries no job list data: the site may have changed")
    rows = []
    for j in jobs:
        path, title = _s(j.get("originalURL")), _s(j.get("title"))
        if not path or not title:
            raise ParseError("a job without an address or title: the site may have changed")
        places = [x for x in j.get("locations") or [] if isinstance(x, dict)]
        rows.append({
            "url": canonical(urljoin(page_url, "/" + path.lstrip("/"))), "job_id": _s(j.get("reference")) or path.rsplit("/", 1)[-1],
            "title": COPY.sub("", title), "countries": list(dict.fromkeys(c for x in places if (c := _s(x.get("country"))))),
            "places": [{"country": _s(x.get("country")), "town": place(x), "street": _s(x.get("streetAddress"))} for x in places],
            "employment_status": ", ".join(j.get("employmentType") or []) or None})
    return rows, total


def in_countries(rows, wanted) -> list:
    """The rows with a place in a wanted country, and only those places. "location" is what the board shows."""
    out, names = [], {w.casefold() for w in wanted}
    for r in rows:
        here = [p for p in r["places"] if (p["country"] or "").casefold() in names]
        if here:
            out.append(dict(r, places=here, location="; ".join(dict.fromkeys(p["town"] for p in here if p["town"])) or None))
    return out


def join_towns(rows, saved=()) -> list:
    """One row for the same post in one town. Its address is one already on the board when there is one, else the lowest,
    so that it does not change from run to run."""
    groups = {}
    for r in rows:
        name = re.sub(r"[^\w]+", " ", r["title"].casefold()).strip()
        where = r["url"] if r["title"] == WITHHELD else r["location"] or r["url"]       # two withheld titles are not the same post
        groups.setdefault((name, where.casefold()), []).append(r)
    out = []
    for same in groups.values():
        one = min(same, key=lambda r: (r["url"] not in saved, r["job_id"], r["url"]))
        out.append(dict(one, everywhere=sorted({(r["places"][0]["street"] or r["location"] or "", r["url"]) for r in same})))
    return out


def with_restaurants(text: str, row: dict) -> str:
    spots = row.get("everywhere") or []
    if len(spots) < 2:
        return f"{text}\nAddress: {spots[0][0]}" if spots and spots[0][0] else text
    return "\n".join([text, f"Open at {len(spots)} restaurants in {row['location']}:"] + [f"{street}: {url}" for street, url in spots])


def read_list(source, get, start=1, already=0) -> tuple:
    """(rows, total, complete, sha, next page) of the whole list, every country. "next page" is None unless the run's time ended
    first; reading then goes on there next time (start, and already = how many rows the pages before it had)."""
    base, rows, seen, total, sha = source["url"].rstrip("/"), [], set(), None, None
    for page in range(start, MAX_PAGES + 1):
        try:
            if page > 1 and exhausted():
                return rows, total, False, sha, page
            got = get(base if page == 1 else f"{base}/page/{page}", expect="html")
            new, stated = parse_list(got.body.decode("utf-8", errors="replace"), base)
        except (FetchError, ParseError) as e:
            if page == start and (start == 1 or not (isinstance(e, ParseError) or "HTTP 404" in str(e))):
                raise                               # going on at a page that is not there any more: the list ended before it
            return rows, total, False, sha, None   # a later page failed: keep what was read, mark nothing closed
        sha, total = sha or got.sha256, stated if total is None else total
        unseen = [r for r in new if r["url"] not in seen]
        rows += unseen
        seen.update(r["url"] for r in new)
        if not unseen or already + len(rows) >= total:      # a site that ignores the page number would show page 1 for ever
            break
    return rows, total, already + len(rows) >= (total or 0) * 0.95, sha, None


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    out_dir = Path(out_root) / "raw" / source["id"]
    kept, hours, now = read_json(out_dir / "list.json", default=None) or {}, float(source.get("list_hours", 0)), utcnow()
    fresh = bool(kept.get("rows")) and hours and \
        datetime.fromisoformat(now) - datetime.fromisoformat(kept["read_at"]) < timedelta(hours=hours)
    more = kept if fresh and kept.get("next_page") else {}
    if fresh and not more:
        rows, complete, sha = kept["rows"], kept["complete"], kept.get("sha")
    else:
        try:
            rows, _, complete, sha, after = read_list(source, get, more.get("next_page", 1), more.get("listed", 0))
        except (FetchError, ParseError) as e:
            kind = ("parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e)
                    else "fetch_failed")
            return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
        wanted = source.get("countries") or ["Canada"]
        rows, everywhere = in_countries(rows, wanted), len(rows) + more.get("listed", 0)
        if more:
            before = {r["url"] for r in more["rows"]}
            rows, sha = more["rows"] + [r for r in rows if r["url"] not in before], more.get("sha") or sha
        if not rows:
            return RunResult("no_postings_found", f"None of the {everywhere} jobs listed is in {', '.join(wanted)}. Not treating "
                                                  "that as 'all closed'. Saved postings were kept unchanged.")
        if hours:
            write_json_atomic(out_dir / "list.json", {"read_at": more.get("read_at", now), "complete": complete, "sha": sha,
                                                        "next_page": after, "listed": everywhere, "rows": rows})
    if source.get("join_towns"):
        old = {p["canonical_url"] for p in (read_json(out_dir / "postings.json", default=None) or {}).get("postings", [])}
        rows = join_towns(rows, old)

    def read(row):
        job = schema_jobs.parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"),
                                         source.get("text_selector"), source.get("automatic_deadline_days"))
        job.pop("source_job_id", None)
        job.update(title=COPY.sub("", job["title"]), location=row["location"] or job["location"],
                   text=with_restaurants(job["text"], row) if job["text"] else None)
        return job

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit,
                            parse_errors=(ParseError,))
