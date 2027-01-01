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
proves to be the same employer's (scripts/moved_site.py), and then waits for a person; the others are "unsure", for the owner to decide.

One turn (docs/DEPARTMENTS.md), each step guarded by itself so that a fault in one never stops the others:
what was learned is worked out anew (pipeline/learned.py, once a day) -> Scouting's turn (scripts/scout.py) -> the looks, each by the method that
pipeline/experiments.py plans for that employer -> the guard -> the experiments' share of the turn -> the weekly report. The owner's limits:
pipeline/limits.json. Every look is noted for the manager (learned.note)."""
import importlib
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
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import abroad, experiments, failures, injection, limits, new_sites, normalize, own_scraper, site_check, trust, validate  # noqa: E402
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
PRIVATE = re.compile(r"\S+@\S+|\(?\b\d{3}\)?[ .-]{1,2}\d{3}[ .-]\d{4}\b")
CONFIRM = 2                  # looks on different days that must find no such name before a website on our lists counts as missing
SILENT = 5                   # days without an answer from the name service before that is written over what was known
SEEN_BETTER = (failures.CERTIFICATE, failures.LOOKUP, failures.NO_NAME, "no connection", "not safe")     # what a newer scraper may see otherwise
# switched off for a reason that a trial cannot see
KEEP_OFF = re.compile(r"\b(?:describes? the one person|volunteer|job bank|permission|the owner (?:does not|said no)|board of other|not real|twice|same jobs as|replaced by)\b", re.I)
ELSEWHERE = ("sitemap", "usual address")     # methods that look for the careers page in other places; "reader:<name>" tries another reader on the page
ONLY_BROWSER = "only the browser shows its jobs"
SHARE = 0.5                  # of a turn, at most, for scouting and experiments each
SCHOOLS_AND_PUBLIC = ("private", "company", "health", "education", "university", "municipal", "city", "province", "federal", "public", "agency", "police")


def plain(text) -> str:
    return "".join(new_sites._words(text))


def _domain(text) -> str:
    return (text or "").lower().strip().removeprefix("www.")


def part(name):
    """Another program of the three departments, or None while it is missing or broken."""
    try:
        return importlib.import_module(name)
    except Exception:                              # noqa: BLE001 - the looks go on without it
        return None


def saved(file: Path) -> dict:
    """A file with a dictionary in it; {} when it is missing or damaged."""
    try:
        doc = read_json(file, default=None)
    except (OSError, ValueError, RecursionError):
        return {}
    return doc if isinstance(doc, dict) else {}


def choices(root: Path) -> dict:
    """{key: what the owner chose} (docs/DEPARTMENTS.md)."""
    return {key: c for key, c in saved(Path(root) / "discover" / "owner_choices.json").items() if isinstance(c, dict)}


def same_site(choice) -> str:
    """The website of which the owner said that it is really this employer's own, "" when there is none."""
    to = str(choice.get("to") or "").lower().removeprefix("www.") if choice.get("choice") == "same" else ""
    return to if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,24}", to) else ""


def settled(root: Path) -> set:
    """Nothing to look for: those a chat found to be another employer under a second name, and those the owner rejected."""
    seen = saved(Path(root) / "discover" / "looked_at.json")
    return {key for key, why in seen.items() if str(why).startswith(("same as ", "the owner said no"))} | {key for key, c in choices(root).items() if c.get("choice") == "reject"}


def heard(root: Path, out: list) -> list:
    """The same leads, those with "same": the website the owner said is really theirs."""
    said = choices(root)
    return [{**lead, "same": to} if (to := same_site(said.get(lead["key"]) or {})) and to != lead["domain"] else lead for lead in out]


def leads(root: Path, folder=None) -> list:
    """The employers of the lists that sources.json does not have, by name or website (as reports/candidates.mjs does for the portal).
    folder: the searcher's own on the owner's computer; then also those that passed Scouting's trust check there."""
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
    for lead in scouted(folder, root) if folder else ():
        key, domain = plain(lead["name"]), _domain(lead["domain"])
        if key and domain and key not in names and domain not in domains and lead["key"] not in done:
            names.add(key)
            domains.add(domain)
            out.append({"location": "", "kind": "", "nonprofit": False, **lead, "domain": domain, "start": list(lead.get("start") or [])[:3], "homes": homes, "scouted": True})
    return heard(root, out)


def scouted(folder, root) -> list:
    """Employers that Scouting found on an approved list and that passed the trust check."""
    try:
        return [x for x in part("scripts.scout").pending(folder, root) if all(isinstance(x.get(k), str) for k in ("key", "name", "domain"))]
    except Exception:                              # noqa: BLE001 - the chats' lists go on without it
        return []


def switched_off(root: Path) -> list:
    out, done = [], settled(root)
    for s in json.loads((root / "sources.json").read_text(encoding="utf-8"))["sources"]:
        note = " ".join(str(s.get(k) or "") for k in ("note", "off_note"))
        if s.get("enabled") is False and s["adapter"] != "job_bank" and not KEEP_OFF.search(note) and f"off:{s['id']}" not in done:
            out.append({"key": f"off:{s['id']}", "name": s["company"], "domain": _domain(s.get("official_domain")), "entry": s})
    return heard(root, out)


def _order(lead) -> tuple:
    """Those that Scouting found first: they passed its trust check, and there are few. Then the easiest and largest."""
    return (not lead.get("scouted"), 0 if "entry" in lead else 1 if lead["start"] else 2 if lead["domain"] else 3, lead.get("kind") not in SCHOOLS_AND_PUBLIC)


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
    if row.get("stopped") and (row.get("look", 1) < LOOK or row.get("sight", 0) < eyes):
        return True
    return row.get("look", 1) < NEEDS.get(row["status"], 0) or (row.get("cause") in SEEN_BETTER and row.get("sight", 0) < eyes)


def due(everybody, state, today, know=None, rules=None, hour=None) -> list:
    """Who is looked at now. know, rules, hour: what was learned, limits()["experiments"] and the hour of the day, for the method of the next look."""
    eyes = sight()

    def waits(lead):
        row = state.get(lead["key"])
        if row and row.get("asked") == today.isoformat():          # no answer today: what was known stands, tomorrow once more
            return True
        if not row or outdated(lead, row, eyes) or (lead.get("same") and row.get("same") != lead["same"]):      # the owner named another website
            return False
        method, days = experiments.plan(row, look=LOOK, sight=eyes, know=know, rules=rules, hour=hour)
        if method == experiments.OTHER_HOUR and not experiments.another_hour(row, hour):
            return True
        return (today - date.fromisoformat(row["day"])).days < (rest(lead, row) if days is None else days)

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
        said["flags"] = [PRIVATE.sub("...", f) for f in said["flags"]]
        said["sample"] = [[PRIVATE.sub("...", " ".join(j["title"].split()))[:110], " ".join(str(j["location"] or "").split())[:60], len(j["text"]), j["closes"]] for j in shown]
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


def other_reader(name, settings, result, pages, domain) -> list:
    """For the method "reader:<name>": the settings with which that reader reads the careers page, [(settings, the official page that led there)]."""
    found = [x for x in settings if x[0]["adapter"] == name]
    own = [u for u in pages if u != result["pages"][0] or len(pages) == 1]
    for url in sorted((u for u in own if new_sites.on_site(u, domain) and u.startswith("https://")), key=lambda u: u != result["careers_url"])[:2] if not found else ():
        if name == "wp_job_feed":
            found.append(({"adapter": name, "url": url}, url))
        elif name == "schema_jobs":
            from pipeline.sources.schema_jobs import guess_job_path
            links = [urljoin(url, h) for h, _ in find_sites.LINK.findall(pages[url])]
            if path := guess_job_path([u for u in links if urlsplit(u).hostname == urlsplit(url).hostname]):
                found.append(({"adapter": name, "url": url, "job_path": path}, url))
    return found


def as_new(lead) -> dict:
    """A switched-off employer as if it had no job site yet."""
    old = lead["entry"]
    return {"key": lead["key"], "name": lead["name"], "domain": old.get("official_domain") or "", "start": [], "location": old.get("default_location") or "",
            "kind": old.get("category") or ""}


def moved(lead, run, method=experiments.USUAL) -> "dict | None":
    """The new job site of a switched-off employer whose old one no longer answers or lists nothing readable. None when none works."""
    old = lead["entry"]
    if not old.get("official_domain"):
        return None
    got = _look({**as_new(lead), "start": [old["url"]] if method.startswith("reader:") else []}, run, method)
    if got["status"] not in FOUND or (got["entry"]["url"] == old["url"] and got["entry"]["adapter"] == old["adapter"]):
        return None
    return {**got, "id": old["id"]}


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
            host = urlsplit(urljoin(url, (tag.get("src") or tag.get("href") or "").strip())).hostname
        except ValueError:
            continue
        if host and host != here and not find_sites.SOCIAL.search(host) and host not in others:
            others.append(host)
    for tag in soup.select("script, style, nav, header, footer, noscript"):
        tag.decompose()

    def words(tag):
        text = " ".join(tag.get_text(" ").split())
        return "" if re.search(r"@|\d{3}\W{0,2}\d{4}", text) else text[:70]

    links = [f"{said} -> {a['href'].strip()[:90]}" for a in soup.select("a[href]") if (said := words(a)) and not re.match(r"\s*(?:mailto|tel|javascript):|#", a["href"], re.I) and "@" not in unquote(a["href"])]
    if injection.signs(soup.get_text(" ")):
        return {"headings": ["(page withheld: text written to steer an AI)"], "links": [], "sites": [], "letters": 0}
    return {"headings": list(dict.fromkeys(filter(None, map(words, soup.select("h1, h2, h3, h4, h5, h6, summary, strong")))))[:14],
            "links": list(dict.fromkeys(links))[:14], "sites": others[:10], "letters": len(" ".join(soup.get_text(" ").split()))}


def _shown(said) -> tuple:
    """The jobs of a trial, to compare two of them."""
    return said["jobs"], sorted(s[0] for s in said["sample"])


def look(lead, run=run_source, method=experiments.USUAL) -> dict:
    """What is known about one employer after this look: {"status", "url", "entry", ...}. method: a word of docs/DEPARTMENTS.md."""
    with own_scraper.by(method):
        row = (owners_site(lead, run, method) if lead.get("same") else None) or _look(lead, run, method)
    if lead.get("doubt"):                          # Scouting found its website by its name, for example: the owner must read that before an Approve
        row["doubt"] = str(lead["doubt"])[:200]
    settings = row.get("entry") or ({**lead["entry"], **(row.get("settings") or {})} if "entry" in lead else None)
    if method == "browser" and row["status"] in ("ready", "read") and settings and "read_with" not in settings:
        plain_way, seen = trial(settings, run), row["trial"]                     # a collection downloads first: does it see the jobs too?
        if plain_way["verdict"] not in FOUND or 2 * plain_way["jobs"] < seen["jobs"]:
            (row["entry"] if row.get("entry") else row.setdefault("settings", {}))["read_with"] = "browser"
            again = trial({**settings, "read_with": "browser"}, run)             # exactly as a collection will read it from now on
            if again["verdict"] not in FOUND or _shown(again) != _shown(seen):
                row["status"] = "read"
                seen["flags"] = [*seen["flags"], ONLY_BROWSER]
    return row


def owners_site(lead, run, method) -> "dict | None":
    """The owner said that lead["same"] is really this employer's own website: it is tried as that, with all the usual checks. None when it cannot be one
    employer's own, or when it does not help a switched-off one."""
    if moved_site.SHARED.search(lead["same"]) or find_sites.SOCIAL.search(lead["same"]):
        return None
    row = on_new_site(as_new(lead) if "entry" in lead else lead, {"from": lead["domain"], "to": lead["same"], "proof": "owner"}, run, method)
    if "entry" not in lead:
        return row
    return {**row, "id": lead["entry"]["id"]} if row["status"] in FOUND else None


def _look(lead, run, method) -> dict:
    if "entry" in lead and (method in ELSEWHERE or method.startswith("reader:")):
        return moved(lead, run, method) or {"status": "failed", "url": lead["entry"]["url"], "id": lead["entry"]["id"], "why": "this method found no other job site"}
    if "entry" in lead:
        said, entry = best_of([lead["entry"]], run)
        kind = said["verdict"] if said["verdict"] != "nothing" else "watch"
        if kind in ("failed", "watch") and (new := moved(lead, run, method)):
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
        result = find_sites.find({"name": lead["name"], "domain": lead["domain"], "start": lead["start"], "location": lead["location"]}, keep=pages, method=method)
    if not pages:
        return no_page(lead, result["problems"], run, method)
    if not result["careers_url"]:
        return {"status": "no careers page", "domain": lead["domain"]}
    town = new_sites.town_of(pages.values(), lead["location"])
    settings = settings_from(result, pages, lead["domain"])
    if method.startswith("reader:"):
        settings = other_reader(method[7:], settings, result, pages, lead["domain"])
    entries = [new_sites.entry_for(lead, s, page, town) for s, page in settings]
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


def no_page(lead, problems, run, method=experiments.USUAL) -> dict:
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
    if "proof" not in new and new["to"] not in lead.get("homes", {}):
        return {**row, "status": "unsure", "why": f"its website now leads to {new['to']}: {new['why']}", "moved": new}
    return on_new_site(lead, new, run, method)


def on_new_site(lead, new, run, method) -> dict:
    """new: {"from", "to", "proof"}: what a look at the website it moved to shows."""
    if same := lead.get("homes", {}).get(new["to"]):          # taken over by, or another name of, an employer we have
        return {"status": "already on", "domain": new["to"], "id": same, "moved": new}
    row = _look({**lead, "domain": new["to"], "start": [], "was": lead["domain"]}, run, method) | {"moved": new}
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
    began = saved(folder / f"recheck{LOOK}.json")
    if not all(k in began for k in ("begun", "before", "was")):
        return {}
    now = {}
    for key, was in began["was"].items():
        row = state.get(key) or {}
        now.setdefault(was, Counter())[row["status"] if row.get("look", 1) >= LOOK else "not yet"] += 1
    return {"begun": began["begun"], "before": began["before"], "now": {was: dict(n.most_common()) for was, n in now.items()}}


def report(everybody, state) -> dict:
    counts = Counter(state[x["key"]]["status"] if x["key"] in state else "not looked at yet" for x in everybody)
    return {"employers": len(everybody), **dict(counts.most_common())}


def rechecking(folder: Path, everybody, state) -> int:
    """How many employers still wait for the second look that begin_recheck() wrote down. Those that left our lists meanwhile do not count."""
    here, was = {x["key"] for x in everybody}, saved(folder / f"recheck{LOOK}.json").get("was") or {}
    return sum(key in here and key in state and state[key].get("look", 1) < LOOK for key in was)


def fingerprint(row) -> str:
    """The "print" of docs/DEPARTMENTS.md, by the program that checks it after the owner's yes. "" while that cannot tell: then nothing can be approved by mistake."""
    try:
        from scripts import add_found              # here, because it needs this file itself
        return add_found.fingerprint(row)
    except Exception:                              # noqa: BLE001 - what was found is saved all the same
        return ""


def _of_learned(name, *args, otherwise=None, **more):
    """An answer of pipeline/learned.py, or `otherwise` while it is missing or cannot tell."""
    try:
        return getattr(experiments.learned, name)(*args, **more)
    except Exception:                              # noqa: BLE001 - remembering is a help, never a condition
        return otherwise


def save(folder: Path, everybody, state, clock=lambda: datetime.now(timezone.utc), know=None, more=None) -> dict:
    """Writes what is known. know: what was learned. more: the blocks of the other departments (blocks())."""
    here = {x["key"] for x in everybody}
    names = {x["key"]: x["name"] for x in everybody}
    listed = {x["key"] for x in everybody if x["domain"]}
    write_json_atomic(folder / "state.json", state)
    found = {k: {"name": names[k], **row, "rank": _of_learned("rank", row, know or {}, otherwise=0), "warnings": [*([row["doubt"]] if row.get("doubt") else []), *_of_learned("warnings", row, know or {}, otherwise=[])],
                 "print": fingerprint(row)} for k, row in state.items() if k in here and row["status"] in FOUND}
    kept = ("status", "url", "why", "cause", "tried", "moved", "missing", "systems", "maybe", "settings", "entry", "trial", "outline")
    others = {k: {"name": names[k], **{f: row[f] for f in kept if row.get(f)}} for k, row in state.items()
              if k in here and row["status"] not in (*FOUND, "no careers page") and (row["status"] != "no website" or k in listed)}
    causes = Counter(row.get("cause") or "not noted yet" for k, row in state.items() if k in here and row["status"] == "failed")
    doc = {"made": clock().isoformat(timespec="seconds"), "counts": report(everybody, state), "causes": dict(causes.most_common()),
           "recheck": rechecked(folder, state), "found": found, "others": others, **(more or {})}
    write_json_atomic(folder / "found.json", doc)
    return doc


def blocks(root: Path, folder: Path, where, everybody, state, rules, guarded) -> dict:
    """What the departments say in found.json (docs/DEPARTMENTS.md), but for the weekly report, which is made from the rest. One that cannot be made is left out."""
    here = {x["key"] for x in everybody}
    made = {"scouted": guarded("the block of Scouting", lambda: part("scripts.scout").report(folder, root)),
            "learned": guarded("the block of what was learned", lambda: experiments.learned.summary(where)) if where else None,
            "experiments": guarded("the block of the experiments", lambda: experiments.summary(where)) if where else None,
            "needs_code": guarded("the list \"needs new code\"", lambda: experiments.needs_code(folder, state, here, rules["experiments"]))}
    return {k: v for k, v in made.items() if v is not None}


def load_state(folder: Path) -> dict:
    """What is known of each employer. A copy is made at the beginning of every turn; it is used when the file itself is damaged. A row without a status or a day
    is as good as none."""
    def rows(file):
        doc = read_json(file, default=None) or {}
        return {k: r for k, r in doc.items() if isinstance(r, dict) and isinstance(r.get("status"), str) and re.fullmatch(r"\d{4}-\d\d-\d\d", str(r.get("day")))}
    file, copy = folder / "state.json", folder / "state.before.json"
    try:
        state = rows(file)
    except (OSError, ValueError, RecursionError, AttributeError):
        try:
            return rows(copy)
        except (OSError, ValueError, RecursionError, AttributeError):
            return {}
    if state:
        try:
            shutil.copyfile(file, copy.with_suffix(".new"))
            copy.with_suffix(".new").replace(copy)
        except OSError:                            # no room for a copy: the looks matter more
            pass
    return state


def take(state, lead, row, method=experiments.USUAL, *, today, eyes=0, hour=None, rules=None, know=None) -> dict:
    """Writes down in `state` what a look showed, and gives back what is known of the employer now."""
    old = state.get(lead["key"]) or {}
    if row["status"] == "failed" and not row.get("cause"):
        row["cause"] = failures.cause(row.get("why") or (row.get("trial") or {}).get("why") or "")
    if row.get("cause") == failures.LOOKUP and old and old["status"] != "failed" and old.get("silent", 0) < SILENT:
        now = {**old, "silent": old.get("silent", 0) + 1, "asked": today.isoformat()}       # what was known stays, and it stays due
    else:
        now = experiments.settle(old, {**row, "day": today.isoformat(), "look": LOOK, **({"sight": eyes} if eyes else {})}, method, rules=rules, hour=hour, know=know)
    if now["status"] == "no website" and lead["domain"] and "silent" not in now:
        now["missing"] = old.get("missing", 0) + (old.get("day") != now["day"] or "missing" not in old)
    if "entry" in lead and "entry" not in now:
        now["system"] = lead["entry"]["adapter"]
    if lead.get("same") and now["day"] == today.isoformat():
        now["same"] = lead["same"]                 # this word of the owner was heard, and that website answered or failed
    if now.get("stopped"):
        now["name"] = lead["name"]                 # for the list "needs new code"
    state[lead["key"]] = now
    return now


def run(root: Path, folder: Path, hours: float, *, say=print, look_at=look, today=None, parallel=PARALLEL, where=None, rules=None, clock=time.monotonic,
        now=lambda: datetime.now(timezone.utc)) -> int:
    """One turn of so many hours: see the top of this file. Returns how many employers it looked at, Scouting's and the experiments' looks included.
    where: the folder of what was learned (pipeline/learned.py says it otherwise; None outside the owner's computer: then nothing is learned or tried)."""
    begun, folder = clock(), Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    today, end = today or date.today(), begun + hours * 3600
    rules, where, eyes = rules or limits.limits(), where or _of_learned("folder"), sight()

    def guarded(what, do, otherwise=None):
        try:
            return do()
        except Exception as e:                     # noqa: BLE001 - a fault in one step never stops the others
            say(f"Not this time: {what} ({type(e).__name__}).")
            return otherwise

    state, done, lock = load_state(folder), [0], threading.Lock()
    desk = guarded("the manager", lambda: experiments.Desk(where, rules, today=today, say=say, clock=clock)) or experiments.Desk(None, rules, today=today, say=say, clock=clock)
    guarded("learning from the attempts", lambda: desk.study(root))
    plans, checked = rules["scouting"], 0
    if plans["on"] and plans["minutes"] and (scout := part("scripts.scout")):
        minutes = min(plans["minutes"], hours * 60 * SHARE)
        checked = guarded("Scouting", lambda: int(scout.turn(root, folder, minutes, say, today, None) or 0), 0)
    everybody = switched_off(root) + leads(root, folder)
    begin_recheck(folder, everybody, state, today)
    last = {k: v for k, v in saved(folder / "found.json").items() if k == "report"}            # the weekly report stays until there is a newer one
    more = last | blocks(root, folder, where, everybody, state, rules, guarded)

    def ask(lead, method, ordinary=True):
        """One look, written down and noted. Gives back what it showed."""
        began, old = clock(), state.get(lead["key"])
        if old and old.get("at") and method in (experiments.USUAL, experiments.OTHER_HOUR) and "entry" not in lead:
            lead = {**lead, "start": list(dict.fromkeys([old["at"], *lead["start"]]))[:3]}
        try:
            row = look_at(lead) if method in (experiments.USUAL, experiments.OTHER_HOUR) else look_at(lead, method=method)
        except Exception as e:                     # noqa: BLE001 - one odd site never stops the others
            row = {"status": "crashed", "why": f"{type(e).__name__}: {e}"[:200]}
        with lock:
            known = take(state, lead, row, method, today=today, eyes=eyes, hour=now().hour, rules=rules["experiments"], know=desk.know)
            done[0] += 1
            jobs = (row.get("trial") or {}).get("jobs")
            said = row["status"] if "silent" not in known else "no answer"
            say(f"{done[0]:>6} of {len(todo)}  {said:<16}{lead['name'][:60]}" + (f" ({jobs} jobs)" if jobs else "") + (f" [{method}]" if method != experiments.USUAL else ""))
            if done[0] % 25 == 0:
                save(folder, everybody, state, know=desk.know, more=more)
            if ordinary:
                guarded("counting for the guard", lambda: desk.saw(old, row, method))
        if where and row["status"] != "already on":
            site = lead["domain"] or row.get("domain") or (lead.get("entry") or {}).get("official_domain")
            system = (lead.get("entry") or {}).get("adapter") or experiments.system_of(old)      # as known before: a look that fails cannot name one, one that finds can
            _of_learned("note", "searcher", lead["key"], _domain(site), system, method, experiments.result_of(row), cause=row.get("cause") or experiments.cause_of(row), jobs=jobs or 0,
                        seconds=round(clock() - began, 1), where=where)
        return row

    def method_for(lead):
        return experiments.plan(state.get(lead["key"]), look=LOOK, sight=eyes, know=desk.know, rules=rules["experiments"], hour=now().hour)[0]

    def looks(some, workers) -> list:
        """What these looks showed. The slow ones and those that need the browser first (there is one browser) go one after another, beside the others."""
        rows, one_by_one, others = [], [], []
        for lead in some:
            (one_by_one if (method := method_for(lead)) in ("slow", "browser") else others).append((lead, method))

        def several(pairs):
            for lead, method in pairs:
                if clock() > until:
                    return
                if row := guarded(f"the look at {lead['name'][:60]}", lambda: ask(lead, method)):
                    rows.append(row)
        with ThreadPoolExecutor(max(1, workers)) as pool:
            list(pool.map(several, [*([one_by_one] if one_by_one and workers > 1 else []), *([x] for x in others), *([one_by_one] if one_by_one and workers == 1 else [])]))
        return rows

    waiting = rechecking(folder, everybody, state)
    trying = guarded("choosing an experiment", lambda: desk.next(everybody, state, LOOK, eyes)) if not waiting else None
    apart = set(trying["employers"]) if trying and trying["kind"] == "method" else set()       # these are looked at by the experiment in this turn
    todo = [x for x in due(everybody, state, today, desk.know, rules["experiments"], now().hour) if x["key"] not in apart]
    until = end - (min(rules["experiments"]["minutes"] * 60, (end - clock()) * SHARE) if apart else 0)
    say(f"{len(everybody)} employers are not collected yet; {len(todo)} to look at now.")
    save(folder, everybody, state, know=desk.know, more=more)
    crew, test = guarded("the number of workers", lambda: desk.crew(parallel, ready=not waiting)) or (parallel, None)
    left = todo
    while test and len(left) >= experiments.BLOCK and clock() < until:
        (side, workers), some, left, began = desk.side(test), left[:experiments.BLOCK], left[experiments.BLOCK:], clock()
        rows = looks(some, workers)
        if len(rows) == len(some):                 # a block that the end of the turn cut short says nothing
            bad, silent = (sum(pick(r) for r in rows) for pick in (lambda r: r["status"] in ("failed", "crashed"), lambda r: r.get("cause") in experiments.OFFLINE))
            guarded("comparing numbers of workers", lambda: desk.block(test, side, len(rows), bad, clock() - began, silent))
            crew, test = guarded("the number of workers", lambda: desk.crew(parallel, ready=False)) or (crew, None)
    looks(left, crew)
    guarded("the guard", lambda: desk.judge(root))
    if not rechecking(folder, everybody, state):
        guarded("the experiments", lambda: desk.share(everybody, state, lambda lead, method: ask(lead, method, ordinary=False), look=LOOK, sight=eyes,
                                                      seconds=end - clock(), workers=min(4, crew)))
    more = last | blocks(root, folder, where, everybody, state, rules, guarded)
    doc = save(folder, everybody, state, know=desk.know, more=more)
    if (weekly := part("scripts.weekly_report")) and (said := guarded("the weekly report", lambda: weekly.build(folder, doc, root=root, today=today))):
        write_json_atomic(folder / "found.json", {**doc, "report": said})
    say("So far: " + ", ".join(f"{n} {what}" for what, n in report(everybody, state).items()))
    return done[0] + checked


def next_due(root: Path, folder: Path, today=None) -> int:
    """Days until somebody is due again."""
    state, today = read_json(folder / "state.json", default=None) or {}, today or date.today()
    days = [AGAIN.get(r["status"], 7) - (today - date.fromisoformat(r["day"])).days for r in state.values()]
    return max(0, min(days, default=0))
