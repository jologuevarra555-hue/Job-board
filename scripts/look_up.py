"""Works through the employers that are not collected yet, inside the owner's own scraper (docs/SCRAPER_PLAN.md, step 4).

    look_up.run(root, state, hours)      begun by jobs/discover.py of the scraper; it goes on where the last run stopped

Who: first the employers of sources.json that are switched off (most waited for a reader that may read them), then every employer in
the chats' lists (discover/candidates*.json and names*.json) that sources.json does not have, the ones with a known careers page first.
What, for each: its official website -> its careers page -> the hiring system or the page's own list (pipeline/new_sites.py) -> a trial
with those settings, exactly as a collection would read it, into a folder that is thrown away.
Nothing is switched on here. found.json holds what was found; scripts/add_found.py checks it and adds it to sources.json in a chat.

Everybody stays on the list until sources.json has them: who had nothing open is looked at again after some days (AGAIN), so an
employer is found as soon as it posts its first job. For a careers page without readable jobs the delivery holds its outline (outline()),
from which a chat teaches the readers a new kind of page.

A website counts as missing only after two looks on different days found no such name (CONFIRM). When the name service gave no answer, that says
nothing about the website: it is looked at again the next day. A website that sends its visitors to another one is followed only when that one
proves to be the same employer's (scripts/moved_site.py), and then waits for a person; the others are "unsure", for the owner to decide."""
import json
import re
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import abroad, failures, new_sites, normalize, own_scraper, site_check, trust, validate  # noqa: E402
from pipeline.run import RunResult, run_source  # noqa: E402
from pipeline.storage import read_json, write_json_atomic  # noqa: E402
from scripts import find_sites, moved_site  # noqa: E402

PARALLEL = 8
PAGES = 8                    # job pages opened in a trial
TRIALS = 5                   # settings tried for one employer
# days until an employer is looked at again, by what the last look showed. "found" ones wait for a chat to add them.
AGAIN = {"ready": 30, "empty": 30, "read": 30, "watch": 7, "old": 14, "abroad": 30, "failed": 4, "crashed": 7, "no careers page": 30, "no website": 60, "already on": 90,
         "unsure": 30}
FOUND = ("ready", "empty", "read")
LOOK = 4                     # raised when a look learns something new
NEEDS = {"watch": 3, "failed": 4, "crashed": 4, "no website": 4}      # who had this result in a look with an older number is looked at again
CONFIRM = 2                  # looks on different days that must find no such name before a website on our lists counts as missing
SILENT = 5                   # days without an answer from the name service before that is written over what was known
SEEN_BETTER = (failures.CERTIFICATE, failures.LOOKUP, failures.NO_NAME, "no connection", "not safe")     # what a newer scraper may see otherwise
# switched off for a reason that a trial cannot see
KEEP_OFF = re.compile(r"\b(?:describes? the one person|volunteer|job bank|permission|the owner (?:does not|said no)|board of other|not real|twice|same jobs as|replaced by)\b", re.I)
SCHOOLS_AND_PUBLIC = ("private", "company", "health", "education", "university", "municipal", "city", "province", "federal", "public", "agency", "police")


def plain(text) -> str:
    return "".join(new_sites._words(text))


def _domain(text) -> str:
    return (text or "").lower().strip().removeprefix("www.")


def settled(root: Path) -> set:
    """Those a chat found to be another employer under a second name: nothing to look for."""
    seen = read_json(root / "discover" / "looked_at.json", default=None) or {}
    return {key for key, why in seen.items() if why.startswith("same as ")}


def leads(root: Path) -> list:
    """The employers of the lists that sources.json does not have, by name or website (as reports/candidates.mjs does for the portal)."""
    configured = json.loads((root / "sources.json").read_text(encoding="utf-8"))["sources"]
    names = {plain(s["company"]) for s in configured}
    owners = Counter(_domain(s.get("official_domain")) for s in configured)
    homes = {d: s["id"] for s in configured if (d := _domain(s.get("official_domain"))) and owners[d] == 1}
    domains = {_domain(s.get("official_domain")) for s in configured} - {""}
    known = read_json(root / "discover" / "known_careers_pages.json", default=None) or {}
    out, done = [], settled(root)
    files = sorted(f for p in ("candidates*.json", "names*.json") for f in (root / "discover").glob(p))
    for file in files:
        for c in json.loads(file.read_text(encoding="utf-8")).get("candidates", []):
            name, domain = " ".join(c["name"].split()), _domain(c.get("domain"))
            key = plain(name)
            if not key or key in names or domain in domains:
                continue
            names.add(key)
            if domain:
                domains.add(domain)
            if f"new:{domain or key}" in done:
                continue
            start = [u for u in [known.get(domain), *(c.get("start") or [])] if u]
            out.append({"key": f"new:{domain or key}", "name": name, "domain": domain, "start": start[:3], "kind": c.get("kind") or "", "homes": homes,
                        "location": ", ".join(x for x in (c.get("city"), c.get("province")) if x), "nonprofit": file.name.startswith("names"),
                        **({"ask": c} if not domain else {}), **({"postal": c["postal"]} if c.get("postal") else {})})
    return out


def switched_off(root: Path) -> list:
    out, done = [], settled(root)
    for s in json.loads((root / "sources.json").read_text(encoding="utf-8"))["sources"]:
        note = " ".join(str(s.get(k) or "") for k in ("note", "off_note"))
        if s.get("enabled") is False and s["adapter"] != "job_bank" and not KEEP_OFF.search(note) and f"off:{s['id']}" not in done:
            out.append({"key": f"off:{s['id']}", "name": s["company"], "domain": _domain(s.get("official_domain")), "entry": s})
    return out


def _order(lead) -> tuple:
    """Easiest and largest first."""
    return (0 if "entry" in lead else 1 if lead["start"] else 2 if lead["domain"] else 3, lead.get("kind") not in SCHOOLS_AND_PUBLIC)


def sight() -> int:
    """The version of the owner's scraper: a newer one tells more faults apart. 0 outside it, and for those before 2026-12-31."""
    if not own_scraper.on():
        return 0
    from jobs import safety
    return getattr(safety, "VERSION", 0)


def rest(lead, row) -> int:
    """Days until this employer is looked at again."""
    if row.get("cause") == failures.LOOKUP or (row["status"] == "no website" and lead["domain"] and row.get("missing", 0) < CONFIRM):
        return 1
    return AGAIN.get(row["status"], 7)


def outdated(lead, row, eyes=0) -> bool:
    """Whether it had no result, in a look that knew less than today's."""
    if row["status"] == "no website" and not lead["domain"]:
        return False
    return row.get("look", 1) < NEEDS.get(row["status"], 0) or (row.get("cause") in SEEN_BETTER and row.get("sight", 0) < eyes)


def due(everybody, state, today) -> list:
    eyes = sight()

    def waits(lead):
        row = state.get(lead["key"])
        if row and row.get("asked") == today.isoformat():          # no answer today: what was known stands, tomorrow once more
            return True
        return bool(row) and not outdated(lead, row, eyes) and (today - date.fromisoformat(row["day"])).days < rest(lead, row)

    def turn(lead):
        """New ones first, then those whose failure may have been ours, then the ones whose hiring system was seen."""
        row = state.get(lead["key"])
        return 0 if not row else 1 if row["status"] != "watch" and outdated(lead, row, eyes) else 2 if row.get("systems") else 3
    return sorted((x for x in everybody if not waits(x)), key=lambda x: (turn(x), *_order(x)))


# ------------------------------------------------------------------ one employer
def trial(entry, run=run_source) -> dict:
    """What a collection with these settings gives: the verdict (new_sites.verdict) and some of the jobs."""
    box = Path(tempfile.mkdtemp())
    try:
        source = {**entry, "enabled": True, "max_pages_per_run": min(PAGES, entry.get("max_pages_per_run") or PAGES)}
        try:
            result = run(source, box)
        except (KeyError, TypeError, ValueError) as e:                      # old settings that no longer fit their reader
            result = RunResult("fetch_failed", f"{type(e).__name__}: {e}")
        raw = read_json(box / "raw" / entry["id"] / "postings.json", default=None) or {}
        jobs = []
        for p in raw.get("postings", []):
            try:
                j = normalize.build_job(p, source, raw)
                bad = validate.validate_job(j)
                jobs.append({"title": j.get("title") or "", "location": j.get("location"), "text": p.get("document_text") or "", "closes": j.get("closing_date"),
                             "abroad": bool(abroad.abroad(j.get("location"))), "trusted": not bad and trust.check_job(j, source)[0] != "hide",
                             "listed": p.get("listed_now", True)})
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        own = entry["adapter"] in ("own_pages", "one_page", "pdf_list", "schema_jobs", "wp_job_feed") and new_sites.on_site(entry["url"], entry["official_domain"])
        said = new_sites.verdict(result.status, jobs, own, find_sites.about_one_person, url=entry["url"])
        shown = sorted((j for j in jobs if j["listed"]), key=lambda j: not j["text"])[:10]
        said["sample"] = [[" ".join(j["title"].split())[:110], " ".join(str(j["location"] or "").split())[:60], len(j["text"]), j["closes"]] for j in shown]
        if said["verdict"] in ("failed", "nothing"):
            said["why"] = " ".join(str(result.message).split())[:200]
        return said
    finally:
        shutil.rmtree(box, ignore_errors=True)


def _in_canada(entry) -> dict:
    """The same settings, asking for the jobs in Canada only. {} when this system has no such setting."""
    more = new_sites.CANADA_ONLY.get(entry["adapter"])
    if not more or any(k in entry for k in more):
        return {}
    if entry["adapter"] == "workday":
        named = [f for f in find_sites.canada_filters(entry) if isinstance(f, tuple) and len(f) == 3]
        return {"applied_facets": {named[0][0]: [named[0][1]]}, "applied_facets_note": "Canada only: it lists jobs in several countries."} if named else {}
    return more


RANK = {"ready": 0, "read": 1, "empty": 2, "old": 3, "abroad": 4, "nothing": 5, "failed": 6}


def best_of(entries, run=run_source) -> "tuple | None":
    """(verdict, entry) of the settings that work best. The first with jobs ends the search."""
    best = None
    for entry in entries[:TRIALS]:
        said = trial(entry, run)
        if (said["abroad"] or any(f.startswith("places") for f in said["flags"])) and (more := _in_canada(entry)):
            again = trial({**entry, **more}, run)
            if RANK[again["verdict"]] <= RANK[said["verdict"]]:
                said, entry = again, {**entry, **more}
        if best is None or RANK[said["verdict"]] < RANK[best[0]["verdict"]]:
            best = said, entry
        if said["verdict"] in ("ready", "read"):
            break
    return best


def settings_from(result, pages, domain) -> list:
    """[(settings, the official page that led there)], the hiring systems first."""
    careers = {u: h for u, h in pages.items() if u != result["pages"][0]} if len(pages) > 1 else pages
    own = [u for u in careers if new_sites.on_site(u, domain)]
    texts = [result.get("careers_url") or "", *(p["evidence"] for p in result["platforms"]), *result["links"], *careers.values()]
    # "found_on" is always a page of the employer's own: the last one read before its hiring system
    from_page = next((u for u in reversed(own) if u == result.get("found_on")), own[0] if own else result.get("found_on") or f"https://{domain}/")
    out = [(s, from_page) for s in new_sites.systems(texts)]
    for url in own + [u for u in careers if u not in own and u == result.get("careers_url")]:
        out += [(s, from_page) for s in new_sites.page_systems(careers[url], url)]
    for url in own:
        out += [(s, url) for s in new_sites.own_page_settings(careers[url], url, domain)]
    seen = set()
    return [x for x in out if not (json.dumps(x[0], sort_keys=True) in seen or seen.add(json.dumps(x[0], sort_keys=True)))]


def moved(lead, run) -> "dict | None":
    """The new job site of a switched-off employer whose old one no longer answers or lists nothing readable. None when none works."""
    old = lead["entry"]
    if not old.get("official_domain"):
        return None
    got = look({"key": lead["key"], "name": lead["name"], "domain": old["official_domain"], "start": [], "location": old.get("default_location") or "",
                "kind": old.get("category") or ""}, run)
    return {**got, "id": old["id"]} if got["status"] in ("ready", "read", "empty") and got["entry"]["url"] != old["url"] else None


def outline(pages, url) -> dict:
    """What a careers page without readable jobs is made of, for a chat that teaches the readers: its headings, its links and the other
    sites it loads things from. Short, and without anybody's address or telephone number."""
    html = pages.get(url)
    if not html:
        return {}
    soup, here = BeautifulSoup(html, "html.parser"), urlsplit(url).hostname
    others = []
    for tag in soup.select("iframe[src], script[src], a[href]"):
        try:
            host = urlsplit(urljoin(url, (tag.get("src") or tag["href"]).strip())).hostname
        except ValueError:
            continue
        if host and host != here and not find_sites.SOCIAL.search(host) and host not in others:
            others.append(host)
    for tag in soup.select("script, style, nav, header, footer, noscript"):
        tag.decompose()

    def words(tag):
        text = " ".join(tag.get_text(" ").split())
        return "" if re.search(r"@|\d{3}\W{0,2}\d{4}", text) else text[:70]

    links = [f"{said} -> {a['href'].strip()[:90]}" for a in soup.select("a[href]") if (said := words(a)) and not re.match(r"\s*(?:mailto|tel|javascript):|#", a["href"], re.I)]
    return {"headings": list(dict.fromkeys(filter(None, map(words, soup.select("h1, h2, h3, h4, h5, h6, summary, strong")))))[:14],
            "links": list(dict.fromkeys(links))[:14], "sites": others[:10], "letters": len(" ".join(soup.get_text(" ").split()))}


def look(lead, run=run_source) -> dict:
    """What is known about one employer after this look: {"status", "url", "entry", ...}."""
    if "entry" in lead:
        said, entry = best_of([lead["entry"]], run)
        kind = said["verdict"] if said["verdict"] != "nothing" else "watch"
        if kind in ("failed", "watch") and (new := moved(lead, run)):
            return new
        return {"status": kind, "url": entry["url"], "id": entry["id"], "settings": {k: v for k, v in entry.items() if lead["entry"].get(k) != v}, "trial": said}
    proof = ""
    with site_check.reading({"id": new_sites.make_id(lead), "company": lead["name"], "official_domain": lead["domain"]}):
        if not lead["domain"]:
            asked = {**lead["ask"], "maybe": []}
            with site_check.reading(None):         # every address is somebody else's until the page proves whose it is
                got = find_sites.own_site(asked)
            if not got and asked.get("again"):
                return {"status": "failed", "cause": failures.LOOKUP, "why": "the name service gave no answer for some of the addresses to try"}
            if not got:
                return {"status": "no website", "maybe": asked["maybe"][:3]}
            lead, proof = {**lead, "domain": got[0]}, got[1]
            if same := lead.get("homes", {}).get(_domain(got[0])):      # known under a shorter name
                return {"status": "already on", "domain": got[0], "id": same}
    with site_check.reading({"id": new_sites.make_id(lead), "company": lead["name"], "official_domain": lead["domain"]}):
        pages = {}
        result = find_sites.find({"name": lead["name"], "domain": lead["domain"], "start": lead["start"]}, keep=pages)
    if not pages:
        return no_page(lead, result["problems"], run)
    if not result["careers_url"]:
        return {"status": "no careers page", "domain": lead["domain"]}
    town = new_sites.town_of(pages.values(), lead["location"])
    entries = [new_sites.entry_for(lead, s, page, town) for s, page in settings_from(result, pages, lead["domain"])]
    seen = {"url": result["careers_url"], "domain": lead["domain"], **({"proof": proof} if proof else {}),
            "systems": sorted({p["platform"] for p in result["platforms"]})}
    best = best_of(entries, run)
    if not best:
        return {"status": "watch", **seen, "outline": outline(pages, result["careers_url"])}
    said, entry = best
    if said["verdict"] in FOUND and not new_sites.belongs(entry, lead["name"], lead["domain"]):
        said["flags"] = [*said["flags"], "another name on the board"]
        said["verdict"] = "read"
    kind = said["verdict"] if said["verdict"] != "nothing" else "watch"
    return {"status": kind, **seen, **({"entry": entry} if kind != "watch" else {"outline": outline(pages, result["careers_url"])}), "trial": said}


def no_page(lead, problems, run) -> dict:
    """Not one page of the employer's website could be read. Every reason is kept: the home page's own comes first, the later ones are guessed addresses."""
    causes = [failures.cause(p) for p in problems]
    at = next((n for n, p in enumerate(problems) if causes[n] == failures.MOVED and urlsplit(failures.split(p)[0]).path in ("", "/")), None)
    if at is None:
        at = next((n for n, c in enumerate(causes) if c not in (failures.NO_NAME, failures.LOOKUP)), None)
    if at is None:
        at = causes.index(failures.LOOKUP) if failures.LOOKUP in causes else 0
    why = causes[at] if causes else ""
    row = {"status": "no website" if why == failures.NO_NAME else "failed", "cause": why, "why": " ".join((problems or [""])[at].split())[:200],
           "tried": [" ".join(p.split())[:160] for p in problems[:6]], "domain": lead["domain"]}
    home = (problems or [""])[at]
    if why != failures.MOVED or "was" in lead:                # "was": we followed it once already
        return row
    new = moved_site.prove(lead, home)
    if same := lead.get("homes", {}).get(new["to"]):          # taken over by, or another name of, an employer we have
        return {"status": "already on", "domain": new["to"], "id": same, "moved": new}
    if "proof" not in new:
        return {**row, "status": "unsure", "why": f"its website now leads to {new['to']}: {new['why']}", "moved": new}
    row = look({**lead, "domain": new["to"], "start": [], "was": lead["domain"]}, run) | {"moved": new}
    if row["status"] in FOUND:                               # never without a person's look
        row["status"] = "read"
        row["trial"]["flags"] = [*row["trial"]["flags"], f"its website moved from {new['from']} to {new['to']}"]
    return row


# ------------------------------------------------------------------ the whole list
def begin_recheck(folder: Path, everybody, state, today) -> None:
    """Writes down once who had no result before the looks of number LOOK, so that the difference can be told afterwards."""
    file = folder / f"recheck{LOOK}.json"
    was = {x["key"]: row["status"] for x in everybody if (row := state.get(x["key"])) and row["status"] != "watch" and outdated(x, row)}
    if was and not file.exists():
        write_json_atomic(file, {"begun": today.isoformat(), "before": report(everybody, state), "was": was})


def rechecked(folder: Path, state) -> dict:
    """What became of them: {"failed": {"ready": 12, "failed": 300, "not yet": 80}, "no website": {...}}."""
    saved = read_json(folder / f"recheck{LOOK}.json", default=None)
    if not saved:
        return {}
    now = {}
    for key, was in saved["was"].items():
        row = state.get(key) or {}
        now.setdefault(was, Counter())[row["status"] if row.get("look", 1) >= LOOK else "not yet"] += 1
    return {"begun": saved["begun"], "before": saved["before"], "now": {was: dict(n.most_common()) for was, n in now.items()}}


def report(everybody, state) -> dict:
    counts = Counter(state[x["key"]]["status"] if x["key"] in state else "not looked at yet" for x in everybody)
    return {"employers": len(everybody), **dict(counts.most_common())}


def save(folder: Path, everybody, state, clock=lambda: datetime.now(timezone.utc)) -> None:
    here = {x["key"] for x in everybody}
    names = {x["key"]: x["name"] for x in everybody}
    listed = {x["key"] for x in everybody if x["domain"]}
    write_json_atomic(folder / "state.json", state)
    found = {k: {"name": names[k], **row} for k, row in state.items() if k in here and row["status"] in FOUND}
    kept = ("status", "url", "why", "cause", "tried", "moved", "missing", "systems", "maybe", "settings", "entry", "trial", "outline")
    others = {k: {"name": names[k], **{f: row[f] for f in kept if row.get(f)}} for k, row in state.items()
              if k in here and row["status"] not in (*FOUND, "no careers page") and (row["status"] != "no website" or k in listed)}
    causes = Counter(row.get("cause") or "not noted yet" for k, row in state.items() if k in here and row["status"] == "failed")
    write_json_atomic(folder / "found.json", {"made": clock().isoformat(timespec="seconds"), "counts": report(everybody, state), "causes": dict(causes.most_common()),
                                              "recheck": rechecked(folder, state), "found": found, "others": others})


def run(root: Path, folder: Path, hours: float, *, say=print, look_at=look, today=None, parallel=PARALLEL) -> int:
    """Looks at everybody who is due, for so many hours. Returns how many it looked at."""
    folder.mkdir(parents=True, exist_ok=True)
    today = today or date.today()
    state = read_json(folder / "state.json", default=None) or {}
    everybody = switched_off(root) + leads(root)
    begin_recheck(folder, everybody, state, today)
    eyes = sight()
    todo, end, lock, done = due(everybody, state, today), time.monotonic() + hours * 3600, threading.Lock(), [0]
    say(f"{len(everybody)} employers are not collected yet; {len(todo)} to look at now.")
    save(folder, everybody, state)

    def one(lead):
        if time.monotonic() > end:
            return
        try:
            row = look_at(lead)
        except Exception as e:                     # noqa: BLE001 - one odd site never stops the others
            row = {"status": "crashed", "why": f"{type(e).__name__}: {e}"[:200]}
        if row["status"] == "failed" and not row.get("cause"):
            row["cause"] = failures.cause(row.get("why") or (row.get("trial") or {}).get("why") or "")
        with lock:
            old = state.get(lead["key"]) or {}
            if row.get("cause") == failures.LOOKUP and old and old["status"] != "failed" and old.get("silent", 0) < SILENT:
                row = {**old, "silent": old.get("silent", 0) + 1, "asked": today.isoformat()}       # what was known stays, and it stays due
            else:
                row |= {"day": today.isoformat(), "look": LOOK, **({"sight": eyes} if eyes else {})}
            if row["status"] == "no website" and lead["domain"] and "silent" not in row:
                row["missing"] = old.get("missing", 0) + (old.get("day") != row["day"] or "missing" not in old)
            state[lead["key"]] = row
            done[0] += 1
            jobs = (row.get("trial") or {}).get("jobs")
            said = row["status"] if "silent" not in row else "no answer"
            say(f"{done[0]:>6} of {len(todo)}  {said:<16}{lead['name'][:60]}" + (f" ({jobs} jobs)" if jobs else ""))
            if done[0] % 25 == 0:
                save(folder, everybody, state)

    with ThreadPoolExecutor(parallel) as pool:
        list(pool.map(one, todo))
    save(folder, everybody, state)
    say("So far: " + ", ".join(f"{n} {what}" for what, n in report(everybody, state).items()))
    return done[0]


def next_due(root: Path, folder: Path, today=None) -> int:
    """Days until somebody is due again."""
    state, today = read_json(folder / "state.json", default=None) or {}, today or date.today()
    days = [AGAIN.get(r["status"], 7) - (today - date.fromisoformat(r["day"])).days for r in state.values()]
    return max(0, min(days, default=0))
