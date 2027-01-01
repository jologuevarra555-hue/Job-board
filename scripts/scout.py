"""Employer Scouting (docs/DEPARTMENTS.md, department 1): finds employers we do not have on the lists that the owner approved
(pipeline/approved_lists.json), and puts those that pass the trust check (pipeline/employer_check.py) in front of team B.

    turn(root, folder, minutes)        on the owner's computer, in the searcher's turn: reads one list that is due, then checks employers one by one
    pending(folder)                    those that passed, as leads for scripts/look_up.py
    report(folder)                     the block "scouted" of found.json
    accept_rows(root, rows)            on GitHub, when the owner approves: every row is looked up on its list once more
    python3 scripts/scout.py --list ID --dry        for a chat: how a list is read (its columns, how many employers, the first five names)

A list is read about once a month. Left out are those we have or know: sources.json, the chats' lists, what a chat or the owner left out, compared
by name and by website. The order is simple: first those whose website stands on the list, then the largest (number of staff or schools when the
list tells it, otherwise the size of their town). A fail rests 6 months, an unsure one 30 days, one that could not be read a day.
At most limits()["scouting"]["most"] that passed wait at the same time; the owner sets that number (pipeline/limits.json).

/work/found/scouted.json is this program's memory: {"lists": {id: {"name", "read", "employers", "tried", "problem"}}, "rows": {key: what the check said}}.
The employers of a list stand beside it in scouted_<id>.json, so that the list is not read again for each turn. Only organizations' names, websites
and towns are taken from a list, never the people it names. What a list says is data: nothing in it is followed or run."""
import argparse
import csv
import io
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bs4 import BeautifulSoup  # noqa: E402

from pipeline import employer_check, failures, gazetteer, injection, limits, new_sites, own_scraper, site_check  # noqa: E402
from pipeline.fetch import FetchError, fetch  # noqa: E402
from pipeline.locations import PROVINCES  # noqa: E402
from pipeline.storage import write_json_atomic  # noqa: E402
from scripts import find_sites, moved_site  # noqa: E402

MONTH = 30                   # days until a list is read again
AGAIN = {"fail": 182, "unsure": 30, "later": 1}
PATIENCE = 5                 # days in a row that an employer could not be read before it is the owner's to look at
LARGEST = 40_000_000
PAUSE = 10                   # seconds between two requests to a publisher (inside the scraper its own pace holds)
MOST_SHOWN = 3000            # rows of each kind in found.json. The robot knows only these, so one that is not shown cannot be approved
TRY_LATER = "try later: "     # how accept_rows() begins a reason that says nothing about the employer


class Fault(Exception):
    """Why a list could not be used, in plain English."""


class NotNow(Fault):
    """A reason that says nothing about the employer: the same may go well in an hour."""


# ------------------------------------------------------------------ reading a list
def approved_lists(root) -> dict:
    """{id: entry} of every list in the file, approved or not. A damaged file holds none."""
    try:
        entries = json.loads((Path(root) / "pipeline" / "approved_lists.json").read_text(encoding="utf-8"))["lists"]
        return {e["id"]: e for e in entries if isinstance(e, dict) and re.fullmatch(r"[a-z0-9-]{2,40}", str(e.get("id") or ""))}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def in_use(entry) -> bool:
    """Approved by the owner (with a date) and switched on."""
    return employer_check.named({"list": entry.get("id")}, entry)[0] == employer_check.PASS


def allowed(url, entry) -> bool:
    """Whether this address is the publisher's own: https, on one of the entry's hosts."""
    try:
        at = urlsplit(str(url))
        hosts = entry.get("hosts") or [urlsplit(str(entry.get("page"))).hostname]
        return at.scheme == "https" and "@" not in at.netloc and any(new_sites.on_site(str(url), h) for h in hosts)
    except ValueError:
        return False


def _download(url, entry) -> bytes:
    """The list is public data made for programs, and the owner approved it by name, so its robots.txt is not asked
    (the owner's rule of 2026-12-24: "How pages may be read" in docs/HANDOFF.md)."""
    with site_check.reading(None):
        got = fetch(url, timeout=60, retries=1, max_bytes=LARGEST)
    if not allowed(got.final_url, entry):
        raise Fault("the publisher sent us on to another website")
    return got.body


def file_of(entry, get) -> str:
    """The address of the file: the newest one of the wanted format in the publisher's catalogue (CKAN), or "url"."""
    if not entry.get("package"):
        if not allowed(entry.get("url"), entry):
            raise Fault("the entry names no file on the publisher's own website")
        return entry["url"]
    ask = f"{entry.get('api')}{quote(str(entry['package']))}"
    if not allowed(ask, entry):
        raise Fault("the catalogue is not on the publisher's own website")
    try:
        files = json.loads(get(ask))["result"]["resources"]
        files = [{**f, "url": re.sub(r"^http:", "https:", str(f.get("url") or ""))} for f in files if isinstance(f, dict)]
        files = [f for f in files if entry.get("format") in str(f.get("format") or "").lower() and allowed(f["url"], entry)]
    except (ValueError, KeyError, TypeError):
        raise Fault("the publisher's catalogue has another form than expected") from None
    wanted = str(entry.get("prefer") or "").lower()

    def rank(f):
        said = " ".join(str(f.get(k) or "") for k in ("name", "language", "url")).lower()
        return bool(wanted) and wanted in said, not re.search(r"fran[cç]ais|french", said), str(f.get("last_modified") or f.get("created") or "")
    if not files:
        raise Fault(f"the publisher's catalogue names no {entry.get('format')} file")
    return max(files, key=rank)["url"]


def as_text(body: bytes) -> str:
    """UTF-8, UTF-16 (with or without its mark) or the letters of older Windows programs."""
    if body.startswith((b"\xff\xfe", b"\xfe\xff")):
        return body.decode("utf-16", errors="replace")
    if body[:400].count(b"\0") > len(body[:400]) // 4:
        return body.decode("utf-16-le" if body[1:2] == b"\0" else "utf-16-be", errors="replace")
    try:
        return body.decode("utf-8-sig")
    except UnicodeDecodeError:
        return body.decode("cp1252", errors="replace")


# the columns, by the words in the header: the first pattern that fits a column wins over the later ones
FIELDS = {"name": (r"board name|name of (?:the )?(?:school )?board|nom du conseil|^(?:school )?board$", r"(?:district|division|authority)(?: name)?$|nom (?:du|de la) (?:district|division)",
                   r"(?:organi[sz]ation|employer|company|charity|institution|agency|municipality|hospital|legal|account)(?:'s)?(?: legal)? name|raison sociale",
                   r"^(?:name|nom|employer|organi[sz]ation)$",
                   r"\bname\b|\bnom\b"),
          "website": (r"board web ?site", r"web ?site|site web|web ?page|home ?page|web address|\burl\b|internet|\bwww\b"),
          "city": (r"^(?:board )?(?:city|town|ville|municipalit[ey])$", r"\b(?:city|town|ville|municipalit[ey])\b"),
          "province": (r"^prov(?:ince)?\b", r"\bprov(?:ince)?\b"),
          "postal": (r"postal ?code|code postal", r"\bpostal\b"),
          "size": (r"employees|\bstaff\b|number of schools|enrol?l?ment|number of students|effectif",)}
# an address or a name that is not the employer's own of today
NOT_ITS_OWN = re.compile(r"\b(?:vendor|supplier|provider|developer|designer|webmaster|host(?:ed|ing)?|previous|former(?:ly)?|old|past|archived?|ancien(?:ne)?|precedent[es]?|fournisseur)\b", re.I)
PERSON = re.compile(r"(?:job |position )?(?:title|position|role)|titre|poste|fonction|salutation|first name|last name|surname|given name|prenom|nom de famille")
PEOPLE = re.compile(r"principal|director|superinten|chair|contact|first|last|trustee|secretar|treasurer|person|directeur|president|e-?mail|courriel|"
                    r"number of (?!schools|students|staff|employees)|language|type|phone|fax", re.I)


def _head(text) -> str:
    text = unicodedata.normalize("NFKD", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(text))).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[_\-/|:]+", " ", text).split())


def columns_of(row, said=None) -> dict:
    """{field: number of the column} of a header. said: names that the entry gives itself ("columns"). A school's own column does not count for its board."""
    heads, out = [_head(x) for x in row], {}
    for field, patterns in FIELDS.items():
        if (named := _head((said or {}).get(field) or "")) and named in heads:
            out[field] = heads.index(named)
            continue
        for pattern in patterns:
            at = next((n for n, h in enumerate(heads) if n not in out.values() and len(h) < 60 and re.search(pattern, h) and not NOT_ITS_OWN.search(h)
                       and not PEOPLE.search(h if field == "name" else h.replace("contact", ""))
                       and not ("school" in h and not re.search(r"board|district|division|authority|number of", h))), None)
            if at is not None:
                out[field] = at
                break
    return out


def header(rows, said=None) -> tuple:
    """(number of the header's row, its columns): titles and notes may stand above it."""
    best = (0, {})
    for n, row in enumerate(rows[:25]):
        found = columns_of(row, said)
        if "name" in found and len(found) > len(best[1]):
            best = n, found
    if len(best[1]) < 2:
        raise Fault("no header with a name and a website, town or postal code was found")
    return best


def rows_of(body: bytes, form: str, said=None) -> list:
    text = as_text(body)
    if form == "json":
        try:
            todo = [json.loads(text)]
        except ValueError:
            raise Fault("the file is not in order (JSON)") from None
        while todo:                                # the first list of records, wherever it stands
            v = todo.pop(0)
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                heads = list(dict.fromkeys(k for x in v for k in x))
                return [heads, *([x.get(k) for k in heads] for x in v)]
            todo += v.values() if isinstance(v, dict) else v[:50] if isinstance(v, list) else []
        raise Fault("the file holds no list of records")
    if form == "html":
        tables = [[_cells(tr) for tr in t.select("tr")] for t in BeautifulSoup(text, "html.parser").select("table")]
        good = [t for t in tables if any("name" in columns_of(r, said) for r in t[:25])]
        if not good:
            raise Fault("the page holds no table with names")
        return _with_links(max(good, key=len))
    if re.match(r"\s*(?:<!doctype|<html|\{|%PDF|PK\x03)", text, re.I):
        raise Fault("the publisher sent a page or another kind of file instead of the list")
    best = []
    for mark in ",\t;|":
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=mark))
            width = len(header(rows, said)[1])
        except (csv.Error, Fault):
            continue
        if not best or width > best[0]:
            best = [width, rows]
    if not best:
        raise Fault("no header with a name and a website, town or postal code was found")
    return best[1]


def _cells(tr) -> list:
    return [(" ".join(td.get_text(" ").split()), (td.select_one('a[href^="http"]') or {}).get("href") or "") for td in tr.select("th, td")]


def _with_links(table) -> list:
    """Cells as words. On many pages the name itself is the link to the employer's website: that becomes a column of its own."""
    rows = [[words for words, _ in row] for row in table]
    at, found = header(rows)
    if "website" in found:
        return [[link or words if n == found["website"] else words for n, (words, link) in enumerate(row)] if i > at else rows[i] for i, row in enumerate(table)]
    return [[*rows[i], "Website"] if i == at else [*rows[i], *[""] * (len(rows[at]) - len(rows[i])), row[found["name"]][1] if len(row) > found["name"] else ""]
            for i, row in enumerate(table)]


def site_of(text) -> str:
    """"HTTP://www.Board.on.ca/careers/" -> "board.on.ca"; "" for an e-mail address, a page on a site that many share, or anything else."""
    text = " ".join(str(text or "").split())
    m = re.search(r"(?<![@\w.-])(?:https?:/?/?)?((?:[^\W_](?:[\w-]*[^\W_])?\.)+[^\W\d_][\w-]{1,23})(?![\w@])", text, re.I)
    if not m:
        return ""
    try:
        host = m[1].lower().encode("idna").decode("ascii").removeprefix("www.")
    except UnicodeError:
        return ""
    return host if employer_check.DOMAIN.fullmatch(host) and not moved_site.SHARED.search(host) and not find_sites.SOCIAL.search(host) else ""


def _usual(values) -> str:
    """What more than half of the rows of one employer say (a list may have a row for each school of a board)."""
    values = [v for v in values if v]
    best = Counter(values).most_common(1)
    return best[0][0] if best and best[0][1] * 2 > len(values) else ""


def _clean(cell) -> str:
    """A cell as words, without signs that nobody sees (a letter of no width, a change of the writing's direction)."""
    return " ".join("".join(x for x in str("" if cell is None else cell) if unicodedata.category(x) != "Cf").split())


def employers_of(rows, entry) -> tuple:
    """([candidate], {field: the header's words}): one for each employer, in the form that employer_check.check() takes. A row with text written to steer an AI
    in any of its cells is left out, and told in "left out" beside the columns. Fault for a list of people."""
    at, found = header(rows, entry.get("columns"))
    heads = [_head(x) for x in rows[at]]
    if heads[found["name"]] in ("name", "nom", "full name") and any(PERSON.fullmatch(h) for h in heads):
        raise Fault("it seems to be a list of people, not of employers")
    groups, steering = {}, 0
    for row in rows[at + 1:]:
        said = {f: _clean(row[n]) if n < len(row) else "" for f, n in found.items()}
        name = said["name"]
        if injection.signs(*(x for x in map(_clean, row) if len(x) > 11)):
            steering += 1
            continue
        if not 3 < len(name) <= 160 or re.search(r"[<>{}\x00-\x1f]|https?:|&(?:#|lt;|gt;)|^[=+@-]", name) or not re.search(r"[^\W\d_]{3}", name):      # "=..." is a spreadsheet's formula
            continue
        groups.setdefault("".join(new_sites._words(name)), []).append(said)
    codes = {**{_head(v): k for k, v in PROVINCES.items()}, **{k.lower(): k for k in PROVINCES}}
    out = {}
    for plain, said in groups.items():
        sites = sorted({x for s in said if (x := site_of(s.get("website")))}, key=len)
        torn = len({employer_check._family(x) for x in sites}) > 1           # one of them may be a stranger's, and nobody can tell which
        domain = "" if torn else _usual([site_of(s.get("website")) for s in said])
        postal = re.sub(r"[\s-]", "", _usual([s.get("postal") for s in said])).upper()
        sizes = [int(n) for s in said if (n := re.sub(r"[ ,]", "", s.get("size") or "")).isdigit()]
        city = _usual([s.get("city") for s in said])[:60]
        c = {"key": f"new:{domain or plain}", "name": said[0]["name"], "domain": domain, "city": city.title() if city.isupper() else city,
             "province": codes.get(_head(_usual([s.get("province") for s in said]))) or entry.get("province") or "",
             "postal": f"{postal[:3]} {postal[3:]}" if re.fullmatch(r"(?:[A-Z]\d){3}", postal) else "", "kind": entry.get("kind") or "", "list": entry["id"],
             "size": max(sizes, default=0) or (len(said) if len(said) > 1 else 0), **({"sites": sites[:5]} if torn else {})}
        out.setdefault(c["key"], c)
    return list(out.values()), {**{f: " ".join(str(rows[at][n]).split())[:60] for f, n in found.items()},
                                **({"left out": f"{steering} row{'s' * (steering > 1)} with text written to steer an AI"} if steering else {})}


def read_list(entry, read=None) -> tuple:
    """(candidates, columns) of the list as it stands now. read(url) -> bytes replaces the download in tests. Fault when it cannot be used."""
    asked = []

    def get(url):
        if asked and read is None and not own_scraper.on():
            time.sleep(PAUSE)
        asked.append(url)
        try:
            body = read(url) if read else _download(url, entry)
        except FetchError as e:
            raise Fault(f"it could not be read ({failures.cause(str(e))})") from None
        return body.encode("utf-8") if isinstance(body, str) else body
    people, columns = employers_of(rows_of(get(file_of(entry, get)), entry.get("format"), entry.get("columns")), entry)
    if not people:
        raise Fault("no employers were found in it")
    return people, columns


# ------------------------------------------------------------------ whom we have
def _json(path) -> dict:
    """{} for a file that is missing or damaged."""
    try:
        got = json.loads(Path(path).read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def we_have(root, left_out=True) -> dict:
    """{"names": plain names, "domains": websites, "employers": {website: name}} of everybody in sources.json and on the chats' lists, and
    (left_out) of those a chat or the owner left out. "employers" are only the ones of sources.json: nobody may imitate them."""
    root, names, domains, employers = Path(root), set(), set(), {}

    def add(name, domain):
        names.update(employer_check.plains(name or ""))
        if domain := str(domain or "").strip().lower().removeprefix("www."):
            domains.add(domain)
    sources = _json(root / "sources.json").get("sources")
    if not isinstance(sources, list):              # without it everybody would look new
        raise Fault("sources.json could not be read")
    for s in sources:
        add(s.get("company"), s.get("official_domain"))
        if s.get("official_domain"):
            employers.setdefault(s["official_domain"].lower().removeprefix("www."), s.get("company") or "")
    for file in sorted(f for p in ("candidates*.json", "names*.json") for f in (root / "discover").glob(p)):
        for c in _json(file).get("candidates") or []:
            if isinstance(c, dict):
                add(c.get("name"), c.get("domain"))
    if left_out:
        for key in _json(root / "discover" / "looked_at.json"):
            said = key.partition(":")[2]
            (domains if "." in said else names).add(said)
        for key, row in _json(root / "discover" / "owner_choices.json").items():
            if isinstance(row, dict) and row.get("choice") == "reject":
                add(row.get("name"), row.get("domain"))
                said = key.partition(":")[2]
                (domains if "." in said else names).add(said)
    return {"names": names, "domains": domains, "employers": employers}


def is_known(c, have) -> bool:
    """By name, by website, or because its website is a part of an employer's that we have ("nursing.ubc.ca"), a government's aside."""
    if not employer_check.plains(c["name"]).isdisjoint(have.get("names") or ()):
        return True
    domain = c.get("domain") or ""
    parts = domain.split(".")
    above = {".".join(parts[n:]) for n in range(1, len(parts) - 1)}
    return bool(domain) and (domain in (have.get("domains") or ()) or any(up in (have.get("employers") or ()) and not employer_check.umbrella(up) for up in above))


def seen_by(have, people) -> dict:
    """What employer_check.check() needs to know of the others. The employers of one list do not imitate each other."""
    listed = {c["domain"] for c in people if c["domain"]} | {n for c in people for n in employer_check.plains(c["name"])}
    return {"employers": have.get("employers") or {}, "domains": have.get("domains") or set(), "listed": listed, "alike": employer_check.names_on(people)}


def order(c) -> tuple:
    """Who is checked first: a website on the list, then the largest. Without a number the size of the town stands for it."""
    spots = gazetteer.SPOTS.get(gazetteer.key(c.get("city") or "")) or {}
    here = spots.get(c.get("province")) or []
    return not c.get("domain"), -(c.get("size") or 0), -(here[0].weight if here else 0), c["name"]


# ------------------------------------------------------------------ the memory
def load(folder) -> dict:
    """scouted.json, without anything that is out of order. A file that cannot be read is kept aside, and Scouting begins afresh."""
    path = Path(folder) / "scouted.json"
    got = _json(path)
    if not got and path.exists():
        try:
            path.replace(path.with_name("scouted.broken.json"))
        except OSError:
            pass
    rows = got.get("rows") if isinstance(got.get("rows"), dict) else {}
    lists = got.get("lists") if isinstance(got.get("lists"), dict) else {}
    return {"lists": {k: v for k, v in lists.items() if isinstance(v, dict)},
            "rows": {k: {"domain": "", **r} for k, r in rows.items() if isinstance(r, dict) and r.get("verdict") in ("pass", *AGAIN) and isinstance(r.get("name"), str)
                     and isinstance(r.get("domain", ""), str) and _days(r.get("day"), date.today()) is not None}}


def _days(day, today) -> "int | None":
    try:
        return (today - date.fromisoformat(day)).days
    except (TypeError, ValueError):
        return None


def _people(folder, list_id) -> list:
    return [c for c in _json(Path(folder) / f"scouted_{list_id}.json").get("employers") or [] if isinstance(c, dict) and c.get("name") and c.get("key") and c.get("list") == list_id]


def read_one(root, folder, state, today, say, read=None) -> None:
    """Reads one approved list that is due. What was known of it stays when it cannot be read, has shrunk by half or grown to more than double: then it is tried
    again tomorrow."""
    for list_id, entry in approved_lists(root).items():
        was = state["lists"].get(list_id) or {}
        age, tried = _days(was.get("read"), today), was.get("tried")
        if not in_use(entry) or tried == today.isoformat() or (age is not None and 0 <= age < MONTH and _people(folder, list_id)):
            continue
        now = {"name": entry.get("name") or list_id, "read": was.get("read") or "", "employers": was.get("employers") or 0, "tried": today.isoformat()}
        try:
            people, columns = read_list(entry, read)
            if len(people) * 2 < now["employers"]:
                raise Fault(f"it holds only {len(people)} employers instead of {now['employers']}")
            if 0 < now["employers"] * 2 < len(people):
                raise Fault(f"it holds {len(people)} employers instead of {now['employers']}, more than double")
            write_json_atomic(Path(folder) / f"scouted_{list_id}.json", {"read": today.isoformat(), "employers": people})
            now |= {"read": today.isoformat(), "employers": len(people)}
            say(f"Scouting: the list \"{now['name']}\" holds {len(people)} employers.")
            if "left out" in columns:
                now["problem"] = f"left out: {columns['left out']}"
                say(f"Scouting: the list \"{now['name']}\", {now['problem']}.")
        except Exception as e:                     # noqa: BLE001 - a list in an odd form never stops the searcher
            now["problem"] = str(e) if isinstance(e, Fault) else f"it has another form than expected ({type(e).__name__})"
            say(f"Scouting: the list \"{now['name']}\" was not used: {now['problem']}.")
        state["lists"][list_id] = now
        return


def turn(root, folder, minutes, say=print, today=None, known=None, *, read=None, check=employer_check.check) -> int:
    """Checks employers one after another, for so many minutes at most. known: what we_have(root) gives. read and check are replaced in tests.
    Returns how many were checked."""
    root, folder, today = Path(root), Path(folder), today or date.today()
    limit = limits.limits(root / "pipeline" / "limits.json")["scouting"]
    minutes = min(minutes, limit["minutes"])
    if not limit["on"] or minutes <= 0 or not limit["most"]:
        return 0
    end = time.monotonic() + minutes * 60
    lists = {k: e for k, e in approved_lists(root).items() if in_use(e)}
    if not lists:
        say("Scouting: no list is approved and switched on, so nobody new is looked for.")
        return 0
    try:
        have = we_have(root) if known is None else known
    except Fault as e:
        say(f"Scouting: {e}, so nobody new is looked for.")
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    state, done = load(folder), 0
    rows = state["rows"]
    for row in rows.values():                      # approved, added by a chat or left out meanwhile: no longer waiting
        if row["verdict"] == "pass" and is_known(row, have):
            row["settled"] = True
    read_one(root, folder, state, today, say, read)
    people = {k: _people(folder, k) for k in lists}
    seen = {k: seen_by(have, those) for k, those in people.items()}
    todo = {c["key"]: c for those in people.values() for c in those if _due(rows.get(c["key"]), today) and not is_known(c, have)}
    write_json_atomic(folder / "scouted.json", state)
    # whoever stopped the program in the middle of a check comes last, so that the others get their turn first
    for c in sorted(todo.values(), key=lambda c: ((rows.get(c["key"]) or {}).get("reason") == employer_check.NOT_ENDED, *order(c))):
        if sum(waits(r, lists) for r in rows.values()) >= limit["most"]:
            say(f"Scouting: {limit['most']} employers that passed wait already, as many as you allow.")
            break
        if time.monotonic() > end:
            break
        old = rows.get(c["key"]) or {}             # written before the check: when a page stops the program, it is not looked at again today
        rows[c["key"]] = row_of(c, {"verdict": "later", "why": ["The program stopped while it looked at its website."], "reason": employer_check.NOT_ENDED,
                                    "reasons": [employer_check.NOT_ENDED]}, old, today)
        write_json_atomic(folder / "scouted.json", state)
        try:
            said = check({**c, "from": "list" if c["domain"] else ""}, lists[c["list"]], seen[c["list"]])
        except Exception as e:                     # noqa: BLE001 - one odd site never stops the others
            said = {"verdict": "later", "why": [f"The check stopped with a fault of its own ({type(e).__name__})."], "reason": "our own fault"}
        rows[c["key"]] = row_of(c, said, old, today)
        done += 1
        write_json_atomic(folder / "scouted.json", state)
        say(f"Scouting: {rows[c['key']]['verdict']:<7}{c['name'][:60]}" + (f" ({said['reason']})" if said.get("reason") else ""))
    return done


def _due(row, today) -> bool:
    if not row:
        return True
    age = _days(row.get("day"), today)
    return row["verdict"] != "pass" and (age is None or age < 0 or age >= AGAIN[row["verdict"]])


def row_of(c, said, old, today) -> dict:
    """What is remembered of one check. Who could not be read on PATIENCE days in a row is for the owner to look at."""
    row = {k: c.get(k) or "" for k in ("name", "domain", "city", "province", "postal", "kind", "list")}
    row |= {"verdict": said["verdict"], "day": today.isoformat(), **{k: said[k] for k in ("domain", "why", "reason", "reasons", "proof", "careers", "jobs_hint", "moved", "to", "doubt") if said.get(k)}}
    if said["verdict"] == "later":
        row["tries"] = old.get("tries", 0) + 1 if old.get("verdict") == "later" else 1
        if row["tries"] >= PATIENCE:
            row |= {"verdict": "unsure", "why": [f"It could not be read on {row['tries']} days.", *row.get("why", [])], "reasons": [employer_check.DAYS, *row.get("reasons", [])]}
    return row


def waits(row, lists) -> bool:
    """Whether it passed and nobody decided yet. Not when its list was switched off since."""
    return row["verdict"] == "pass" and not row.get("settled") and row.get("list") in lists


def _in_use_here(root) -> dict:
    return {k: e for k, e in approved_lists(root).items() if in_use(e)}


def _open(folder, root) -> dict:
    """The rows nobody decided about: not those that we have by now or that were left out, also while turn() does not run. {} when nobody can tell."""
    try:
        have = we_have(root)
    except Fault:
        return {}
    return {key: row for key, row in load(folder)["rows"].items() if not is_known(row, have)}


def pending(folder, root=ROOT) -> list:
    """Those that passed, in the form of look_up.leads(), so that team B tries them next. look_up.py leaves out the keys it has already.
    "doubt": its website is not the one on the list (found by its name, or moved). scripts/look_up.py shows that to the owner with the find."""
    lists = _in_use_here(root)
    return [{**lead_of(_key(key, row), row), **({"doubt": str(row["doubt"])} if row.get("doubt") else {}), "start": [row["careers"]] if row.get("careers") and new_sites.on_site(row["careers"], row["domain"]) else []}
            for key, row in _open(folder, root).items() if waits(row, lists) and row.get("domain")]


def _key(key, row) -> str:
    """A website that was found by the name makes the key, as in look_up.leads()."""
    return f"new:{row['domain']}" if row.get("domain") else key


def lead_of(key, c) -> dict:
    """A lead as look_up.leads() makes them; "city", "province" and "list" are for discover/candidates_scouted.json."""
    return {"key": key, "name": c["name"], "domain": c["domain"], "start": [], "kind": c.get("kind") or "",
            "location": ", ".join(x for x in (c.get("city"), c.get("province")) if x), "city": c.get("city") or "", "province": c.get("province") or "",
            "nonprofit": c.get("kind") == "nonprofit", "scouted": True, "list": c.get("list") or "",
            **({"postal": c["postal"]} if c.get("postal") else {})}


def report(folder, root=ROOT) -> dict:
    """The block "scouted" of found.json (docs/DEPARTMENTS.md). found.json is public: organizations only, and our own words."""
    state, lists = load(folder), _in_use_here(root)
    shown = ("name", "domain", "city", "province", "kind", "list", "day", "proof", "careers", "jobs_hint", "moved", "doubt")
    out = {"lists": {k: {f: v.get(f) for f in ("name", "read", "employers", "problem") if v.get(f) not in (None, "")} for k, v in state["lists"].items()}, "passed": [], "unsure": []}
    for key, row in _open(folder, root).items():
        said = {"key": _key(key, row), **{f: row[f] for f in shown if row.get(f)}}
        if waits(row, lists) and len(out["passed"]) < MOST_SHOWN:
            out["passed"].append(said)
        elif row["verdict"] == "unsure" and len(out["unsure"]) < MOST_SHOWN:
            out["unsure"].append({**said, **({"to": row["to"]} if row.get("to") else {}), "why": row.get("why") or [], "reasons": row.get("reasons") or [], "vouch": vouch(row)})
    return {**out, "failed": dict(Counter(r.get("reason") or "no reason noted" for r in state["rows"].values() if r["verdict"] == "fail").most_common())}


# ------------------------------------------------------------------ on GitHub, when the owner approves
def vouch(row) -> str:
    """For a row of report()["unsure"]: the website that the owner may say "yes, try it" to, or "" when it can only be left out (employer_check.OWNER_MAY_ANSWER)."""
    return employer_check.vouch(row)


def _proven_again(c, entry, seen, domain, vouched) -> dict:
    """The list gives no website, and Scouting found one by the name: the site must prove itself here once more."""
    try:
        said = employer_check.check({**c, "from": ""}, entry, seen)
    except Exception as e:                         # noqa: BLE001 - one odd site never stops the others
        raise NotNow(f"its website could not be checked ({type(e).__name__})") from None
    if said["verdict"] == employer_check.LATER:
        raise NotNow(" ".join(said["why"])[:150])
    fine = said["verdict"] == employer_check.PASS or vouched and said["verdict"] == employer_check.UNSURE and vouch({"domain": domain, **said})
    if not fine or said.get("domain") != domain:
        raise Fault("its website did not prove itself again: " + " ".join(said["why"])[:150])
    return {**c, "domain": domain}


def accept_rows(root, rows, read=None, vouched=False) -> tuple:
    """(leads, {key: why it was refused}) for rows that the owner approved. Nothing in them is believed: each list is downloaded again, and the
    employer must stand on it with that name and that website. The lead is made from the list, not from the row.
    A reason that begins with TRY_LATER says nothing about the employer (the list or its website could not be read just now). Any other one is a no.
    vouched: the owner said "yes, try it" to these, which Scouting was not sure of. That answers the doubts of vouch(), and no other rule. When its website leads
    to another one, the lead keeps the website on the list: the owner's "same" in discover/owner_choices.json tells scripts/look_up.py to try the other."""
    rows = list(rows.values() if isinstance(rows, dict) else rows or [])
    lists, got, leads, refused = approved_lists(root), {}, {}, {}
    try:
        have = we_have(root, left_out=False)
    except Fault as e:
        return [], {str(r.get("key") if isinstance(r, dict) else "a row without a key")[:300]: f"{TRY_LATER}{e}" for r in rows}
    for row in rows:
        said = {k: row.get(k) if isinstance(row, dict) and isinstance(row.get(k), str) and len(row[k]) <= 300 else "" for k in ("key", "name", "domain", "list", "careers")}
        key = said["key"] or "a row without a key"
        try:
            if vouched and not (to := vouch(row)):
                raise Fault("for the reason that is shown it can only be left out")
            entry = lists.get(said["list"])
            if not entry or not in_use(entry):
                raise Fault("it is on no list that is approved and switched on")
            if entry["id"] not in got:
                try:
                    people = read_list(entry, read)[0]
                    got[entry["id"]] = people, seen_by(have, people)
                except Exception as e:             # noqa: BLE001 - one list in an odd form never stops the others
                    got[entry["id"]] = e
            if isinstance(got[entry["id"]], Exception):
                e = got[entry["id"]]
                raise NotNow(f"its list could not be read again: {e if isinstance(e, Fault) else type(e).__name__}")
            people, seen = got[entry["id"]]
            c = next((x for x in people if employer_check.plains(x["name"]) == employer_check.plains(said["name"])), None)
            if not c:
                raise Fault("its name is not on the list")
            domain = said["domain"].lower().removeprefix("www.")
            if is_known(c, have) or key in leads:
                raise Fault("we have this employer already")
            if employer_check.trade(c, entry)[0] != employer_check.PASS:
                raise Fault("by its name it is a job board or a staffing agency")
            if not vouched and (other := employer_check.alike(c["name"], c["domain"], seen["alike"])):
                raise Fault(f"another one on the same list has almost the same name or address: {other}")
            if not c["domain"]:
                c = _proven_again(c, entry, seen, domain, vouched)
            if c["domain"] != domain:
                raise Fault("the list gives another website for it")
            if key != f"new:{domain}":
                raise Fault("its key does not fit its website")
            for site in dict.fromkeys([domain, *([to] if vouched else [])]):
                if is_known({**c, "domain": site}, have):
                    raise Fault("its website belongs to an employer that we have already")
                if who := employer_check.imitates(c["name"], site, seen):
                    raise Fault(f"it may be an imitation: {who}")
            start = employer_check.address(said["careers"])
            leads[key] = {**lead_of(key, c), "start": [start] if start and new_sites.on_site(start, domain) else []}
        except Fault as e:
            refused.setdefault(key, f"{TRY_LATER if isinstance(e, NotNow) else ''}{e}")
    return list(leads.values()), {k: why for k, why in refused.items() if k not in leads}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Employer Scouting: how an approved list is read. No website of an employer is opened.")
    ap.add_argument("--list", help="the id of a list in pipeline/approved_lists.json")
    ap.add_argument("--dry", action="store_true", help="only show how it is read (the only thing this command does)")
    ap.add_argument("--file", help="read this copy of the list instead of downloading it")
    a = ap.parse_args(argv)
    lists = approved_lists(ROOT)
    if a.list not in lists:
        for k, e in lists.items():
            print(f"{k:<24}{'in use' if in_use(e) else 'switched off' if not e.get('on') else 'waits for your approval':<26}{e.get('name')}")
        return 0 if not a.list else 1
    entry = lists[a.list]
    try:
        if a.file:
            people, columns = employers_of(rows_of(Path(a.file).read_bytes(), entry.get("format"), entry.get("columns")), entry)
        else:
            people, columns = read_list(entry)
    except (Fault, OSError) as e:
        print(f"The list \"{entry.get('name')}\" cannot be used: {e}.")
        return 1
    have = we_have(ROOT)
    print(f"{entry.get('name')}: {len(people)} employers, {sum(bool(c['domain']) for c in people)} with a website, {sum(not is_known(c, have) for c in people)} that we do not have.")
    print("Columns found:", ", ".join(f"{field} = \"{said}\"" for field, said in columns.items()))
    print("The first five:", "; ".join(c["name"] for c in people[:5]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
