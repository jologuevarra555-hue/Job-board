"""Looks up the published contacts of employers, inside the owner's own scraper (docs/SCRAPER_PLAN.md, "Contacts").

    find_contacts.run(root, folder, hours)      begun by jobs/discover.py of the scraper; it goes on where the last run stopped

Who: the employers of sources.json that are switched on, then those the searcher found job sites for (scripts/look_up.py), then every other
employer of the lists with a known website. What, for each: its home page, contact page and copyright, legal or terms page; a privacy or about
page when nothing was found. A copyright or legal address comes first, then the closest general one, with telephone, postal address and contact page.

PRIVATE: contacts never go to GitHub. They are written to `folder` only; the scraper's courier sends contacts.json from there, signed, to the
owner's private dashboard (reports/intake.gs and contacts.gs). Nothing of it is printed.
Page text is data: it is only searched for patterns. Dangerous sites and pages with text written to steer an AI are left out, as everywhere."""
import hashlib
import html
import json
import re
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import injection, site_check  # noqa: E402
from pipeline.fetch import FetchError, fetch  # noqa: E402
from pipeline.storage import read_json, write_json_atomic  # noqa: E402
from scripts import look_up  # noqa: E402

PARALLEL = 8
PAUSE = 1.5                  # seconds between two pages of one site, besides the scraper's own pace
AGAIN = {"legal": 180, "general": 90, "none": 60, "failed": 7, "unsafe": 30}        # days until an employer is looked at again
LOOK = 1                     # raise it when the look-up learns something new: who has no copyright or legal address is looked at again
LARGEST = 4_000_000


# The part before the @, best kind first (the owner's order: copyright or legal, else the closest suitable one)
LEGAL = re.compile(r"^(?:copyrights?|legal|legal[-_.]?(notices?|department|dept|affairs)|legalnotices?|permissions?|licensing|dmca|trademarks?|ip|juridique|affairesjuridiques|generalcounsel)$", re.I)
KINDS = [
         ("General", re.compile(r"^(?:info|information|infos?|contact|contactus|contact[-_.]?us|contactez-?nous|general|general[-_.]?(inquir(y|ies)|enquir(y|ies)|info|mail)|inquir(y|ies)|enquir(y|ies)|hello|hi|bonjour|allo|questions?|ask|askus|connect|welcome|accueil|bienvenue|city|cityhall|town|townhall|townoffice|village|municipality|municipalite|office|mainoffice|mail|email|courriel|reception|receptionist|administration|admin|secretariat|secretaire|direction|frontdesk|info[-_.]?(canada|ca|web|can|general)|(canada|web)[-_.]?info|canada|council|hall|band[-_.]?office|webinfo|corporate|head[-_.]?office|corporateoffice|team)$", re.I)),
         ("Communications or media", re.compile(r"^(?:communications?|comms?|corp(orate)?[-_.]?comm\w*|media|media[-_.]?(relations|inquir(y|ies)|enquir(y|ies)|contact|canada)|mediarelations|press|presse|press[-_.]?office|pr|publicrelations|public[-_.]?affairs|marketing|publicity|medias|relations?[-_.]?(medias?|publiques)|news(room)?|partnerships?|community|communityrelations|web(master|site|support)?)$", re.I)),
         ("Customer service", re.compile(r"^(?:(customer|client|guest|member|public)[-_.]?(service|services|care|support|relations|experience|success|inquiries)s?|customercare|service[-_.]?(client|clientele|alaclientele)|serviceclient(ele)?|support|help|helpdesk|service|services|feedback|commentaires|customer|clientservices|guestrelations|sales|ventes|orders?|privateevents|events)$", re.I)),
         ("Investor relations", re.compile(r"^(?:ir|invest(or|ors)?([-_.]?relations?)?|investorinfo|shareholders?)$", re.I)),
         ("Privacy or accessibility", re.compile(r"^(?:(chief)?[-_.]?privacy\w*([-_.]?(officer|office|policy|compliance|ca|canada|team|questions|request))?|\w*[-_.]?privacy|dpo|dataprotection|data[-_.]?(privacy|protection)|gdpr|vie[-_.]?privee|confidentialite|renseignements[-_.]?personnels|accessibil\w*|aoda|compliance|foi|foip|atip|ethics)$", re.I)),
         ("Hiring", re.compile(r"^(?:hr|rh|careers?|carrieres?|jobs?|emplois?|recruit(ment|ing|er)?|recrutement|human[-_.]?resources|humanresources|ressources[-_.]?humaines|talent([-_.]?acquisition)?|resumes?|hiring|employment|cv|people|peopleandculture|joinus)$", re.I))
]
NO_CONTACT = re.compile(r"^(?:unsubscribe|no-?reply|donotreply|do-not-reply|example|your-?(name|email)|name|user|email@gmail|username|john\.?doe|jane\.?doe|firstname.*|first\.last|email|test|abuse|postmaster|sentry.*|.*[0-9a-f]{20,}.*|u00\w+)$", re.I)
OTHER_COUNTRY = re.compile(r"(^|[-_.])(europe|emea|uk|us|usa|mexico|brazil|asia|apac|india|china|australia|france|germany|deutschland|singapore|japan|datenschutz)([-_.]|$)", re.I)
DEPARTMENT = re.compile(r"(^|[-_.\d])(info|inquir\w*|admin\w*|contact|centre|center|office|comm\w*|media|marcom|service|serv|custserv|support|customer\w*|cs|relations|board|education|school|consumer|corporate|corporatesupport|legal|privacy|dpo|compliance|pr|donations?|intake|admissions?|programs?|volunteers?|membership|concierge\w*|clinic|director|executivedirector|operations|partnering|investors?|global|online|web\w*|security|planning|academy|club\w*|home|experience|scientific|claims|charters|jobsupport|guidance|finance|culture|rentals|bookings?|reservations|boxoffice|library|archives|direction|information|coordo|coordination|coordinat(or|rice)|principal|generalmanager|manager|gerance|ressource|foundation|receptionhd|college|programming|dataprotection|dpm|corporate)($|[-_.\d])|(info|office|admin|inquire|contact|customerservice\w*|mailbox|corporate)$", re.I)

CONTACT = (re.compile(r"^(?:contact(?:ez-?nous|[-_]?us|[-_]?info)?|(?:nous-)?joindre|coordonnees)(?:\.\w+)?$", re.I),
           re.compile(r"^contact|contact(?:-us)?(?:\.\w+)?$|joindre", re.I))
LAW = (re.compile(r"copyright|droits?-d-?auteur|dmca", re.I), re.compile(r"^legal|mentions?-legales|avis-juridique|legal(?:-notice|-information|es)?(?:\.\w+)?$", re.I),
       re.compile(r"terms|(?:conditions?-?(?:of-?|d-?)(?:use|utilisation))|conditions-generales|disclaimer", re.I))
OTHER = (re.compile(r"privacy|confidentialite|vie-privee", re.I), re.compile(r"^about|a-propos", re.I), re.compile(r"accessib|media|press", re.I))
LINK = re.compile(r"""href\s*=\s*["']([^"'#][^"']*)["']""", re.I)
FILE = re.compile(r"\.(?:pdf|docx?|zip|jpe?g|png|css|js|xml|ico|svg)$", re.I)
ADDRESS = re.compile(r"(?<![\w.+%-])([a-z0-9][a-z0-9._+-]{0,50})@((?:[a-z0-9-]+\.)+[a-z]{2,12})(?![\w-])", re.I)
ABOUT_COPYRIGHT = re.compile(r"copyright|droits? d.auteur|intellectual property|trademark", re.I)
FOOTER_LINE = re.compile(r"(?:copyright|©|\(c\))[\s©]*(?:\(c\)\s*)?\d{4}|copyright\s*(?:©|\(c\))", re.I)     # "Copyright 2026" stands on every page


def family(host) -> str:
    return site_check._family((host or "").lower().removeprefix("www."))


def brand(host) -> str:
    return family(host).split(".")[0]


def lead_id(name) -> str:
    """The same id as reports/candidates.mjs gives this employer in the dashboard's Pending sources."""
    key = "".join(c for c in unicodedata.normalize("NFD", name) if not unicodedata.category(c).startswith("M")).lower()
    return "lead-" + hashlib.sha256(re.sub(r"[^a-z0-9]", "", key).encode()).hexdigest()[:20]


def plain(page: str) -> str:
    text = html.unescape(page).replace("%40", "@")
    text += "".join(f" {_unhide(code)} " for code in re.findall(r"""(?:data-cfemail=["']|email-protection#)((?:[0-9a-f]{2}){6,80})""", page, re.I))
    text = re.sub(r"\s*[\[(]\s*(?:at|arobase)\s*[\])]\s*", "@", text, flags=re.I)
    return re.sub(r"\s*[\[(]\s*(?:dot|point)\s*[\])]\s*", ".", text, flags=re.I)


def _unhide(code) -> str:
    raw = bytes.fromhex(code)
    return bytes(b ^ raw[0] for b in raw[1:]).decode("utf-8", "replace")


def last_part(url) -> str:
    return unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])


def is_page(kinds, url) -> bool:
    return any(k.search(last_part(url)) for k in kinds)


def choose_page(kinds, links, seen) -> str:
    for kind in kinds:
        fit = [u for u in links if u not in seen and kind.search(last_part(u)) and not re.search(r"councillor|elected", u, re.I)]
        if fit:
            return min(fit, key=len)
    return ""


def addresses(text, url, site) -> list:
    """Those of the employer's own name on this page."""
    out = []
    for m in ADDRESS.finditer(text):
        name, host = re.sub(r"^(?:u003[ec]|20)(?=[a-z])", "", m[1].lower()), m[2].lower()
        if family(host) != site and not (len(brand(site)) > 4 and brand(host) == brand(site)):
            continue
        if re.search(r"\.(?:png|jpe?g|gif|svg|webp|js|css|html|php)$", host) or NO_CONTACT.search(name) or OTHER_COUNTRY.search(name):
            continue
        before = FOOTER_LINE.sub(" ", " ".join(re.sub(r"<[^>]*>", " ", text[max(0, m.start() - 1200):m.start()]).split()))[-250:]
        out.append({"mail": f"{name}@{host}", "name": name, "url": url, "copyright": bool(ABOUT_COPYRIGHT.search(before))})
    return out


def pick(found, site, company) -> dict:
    """The copyright or legal address, and the closest general one. A name that looks like a person's is never taken."""
    words = re.findall(r"[a-z0-9]+", "".join(c for c in unicodedata.normalize("NFD", company) if not unicodedata.combining(c)).lower())
    initials, out = "".join(w[0] for w in words), {}

    def named(f):
        return f["name"] == brand(site) or len(brand(site)) > 4 and brand(site) in f["name"] or bool(re.match(r"(?:city|town|village|ville)[a-z]{2,12}$", f["name"]))

    def role(f):
        n = f["name"]
        return any(k.search(n) for _, k in KINDS) or bool(DEPARTMENT.search(n)) or len(n) > 2 and (n in site.replace("-", "") or n == initials)

    def order(f):
        return (family(f["mail"].split("@")[1]) != site, not re.search(r"^info|contact|general|inquir", f["name"]), len(f["mail"]), f["mail"])

    legal = sorted((f for f in found if LEGAL.search(f["name"])), key=lambda f: (not re.search(r"copyright|dmca|permission|licens", f["name"]), order(f)))
    law = legal or [f for f in found if f["copyright"] and is_page(LAW, f["url"]) and role(f)]
    if law:
        out |= {"legal": law[0]["mail"], "legalAt": law[0]["url"]}
    others = [f for f in found if not LEGAL.search(f["name"])]
    for kind, words_of in [*KINDS, ("Another department", None)]:
        fit = [f for f in others if (role(f) if words_of is None else words_of.search(f["name"]) or kind == "General" and named(f))]
        if fit:
            best = min(fit, key=order)
            out |= {"email": best["mail"], "emailAt": best["url"], "kind": kind}
            break
    return out


def phone(text) -> str:
    for raw in re.findall(r"""href\s*=\s*["']\s*tel:([^"']{7,40})["']""", text, re.I):
        digits = re.sub(r"\D", "", re.sub(r"(?:;|,|x|ext).*$", "", raw, flags=re.I).replace("%20", ""))
        digits = digits[1:] if len(digits) == 11 and digits[0] == "1" else digits
        if re.fullmatch(r"[2-9]\d{2}[2-9]\d{6}", digits):
            return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
    return ""


def postal(page) -> str:
    """Only what the site itself marks as its address, and only one in Canada."""
    for block in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", page, re.I | re.S):
        try:
            todo = [json.loads(block, strict=False)]
        except (ValueError, RecursionError):
            continue
        for _ in range(500):
            if not todo:
                break
            v = todo.pop(0)
            if isinstance(v, list):
                todo += v
            elif isinstance(v, dict):
                code = re.fullmatch(r"([a-z]\d[a-z])\s?(\d[a-z]\d)", str(v.get("postalCode") or "").strip(), re.I)
                street = v.get("streetAddress")
                if code and isinstance(street, str) and street.strip():
                    parts = [street, v.get("addressLocality"), v.get("addressRegion"), f"{code[1]} {code[2]}".upper()]
                    return ", ".join(" ".join(re.sub(r"<[^>]*>", " ", html.unescape(p)).split()) for p in parts if isinstance(p, str) and p.strip())[:300]
                todo += v.values()
    return ""


class Unsafe(Exception):
    pass


def look(who, get=fetch, sleep=time.sleep) -> dict:
    """What one employer publishes: {"status", "legal", "email", "phone", "address", "contact", ...}."""
    site, found, links, seen, out = family(who["domain"]), [], [], [], {}

    def read(url) -> bool:
        seen.append(url)
        try:
            page = get(url, expect="html", retries=0, max_bytes=LARGEST)
        except FetchError as e:
            if why := site_check.dangerous(e):
                raise Unsafe(why) from e
            if "stopped for safety: " in str(e):                         # the scraper's own check (jobs/door.py)
                raise Unsafe(str(e).split("stopped for safety: ", 1)[1][:160]) from e
            if "[page withheld" in str(e):
                raise Unsafe("a page has text written to steer an AI") from e
            out.setdefault("why", " ".join(str(e).split())[:160])
            return False
        final, body = page.final_url, page.body.decode("utf-8", "replace")
        if family(urlsplit(final).hostname) != site:                 # it moved to a name we do not know: nothing of it is taken
            out.setdefault("why", "it sends the reader on to another site")
            return False
        if injection.signs(re.sub(r"<[^>]*>", " ", body)):
            raise Unsafe("a page has text written to steer an AI")
        text = plain(body)
        found.extend(addresses(text, final, site))
        if is_page(CONTACT, final):
            out.setdefault("contact", final)
            if number := phone(text):
                out["phone"] = number
        for key, value in (("phone", phone(text)), ("address", postal(body))):
            if value:
                out.setdefault(key, value)
        for href in LINK.findall(body):
            try:
                url = urljoin(final, html.unescape(href).strip()).partition("#")[0].replace("http://", "https://", 1)
                fine = urlsplit(url).scheme == "https" and family(urlsplit(url).hostname) == site and not re.search(r"[\s@\"'<>\\]", url)
            except ValueError:
                continue
            if fine and len(url) < 600 and not FILE.search(urlsplit(url).path) and url not in links:
                links.append(url)
        return True

    with site_check.reading({"id": who["id"], "company": who["name"], "official_domain": who["domain"]}):
        try:
            if not (read(f"https://{who['domain']}/") or read(f"https://www.{who['domain']}/")):
                return {"status": "failed", "why": out.get("why", "")}
            out.pop("why", None)
            for kinds in (CONTACT, LAW, OTHER):
                if kinds is OTHER and pick(found, site, who["name"]):
                    break
                url = choose_page(kinds, links, seen) or (f"https://{who['domain']}/contact" if kinds is CONTACT else "")
                if url:
                    sleep(PAUSE)
                    read(url)
        except Unsafe as e:
            return {"status": "unsafe", "why": str(e)}
    out.pop("why", None)
    out |= pick(found, site, who["name"])
    return {"status": "legal" if out.get("legal") else "general" if out.get("email") else "none", **out}


def everybody(root: Path, found: "Path | None" = None) -> list:
    """[{id, name, domain}] in the order they are looked at. The id is the one the dashboard knows the employer by."""
    out, seen = [], set()

    def add(sid, name, domain):
        domain = (domain or "").lower().strip().removeprefix("www.")
        if sid not in seen and re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", domain):
            seen.add(sid)
            out.append({"id": sid, "name": name, "domain": domain})

    for s in json.loads((root / "sources.json").read_text(encoding="utf-8"))["sources"]:
        if s.get("enabled", True):
            add(s["id"], s["company"], s.get("official_domain"))
    searched = (read_json(found / "state.json", default=None) or {}) if found else {}
    leads = [(lead, searched.get(lead["key"]) or {}) for lead in look_up.leads(root)]
    leads.sort(key=lambda x: x[1].get("status") not in look_up.FOUND)            # job sites that were just found come first
    for lead, row in leads:
        add(lead_id(lead["name"]), lead["name"], lead["domain"] or row.get("domain") or (row.get("entry") or {}).get("official_domain"))
    return out


def due(people, state, today) -> list:
    def waits(who):
        row = state.get(who["domain"])
        if not row or row["status"] != "legal" and row.get("look", 1) < LOOK:
            return False
        return (today - date.fromisoformat(row["day"])).days < AGAIN.get(row["status"], 7)

    once, out = set(), []
    for who in sorted((w for w in people if not waits(w)), key=lambda w: w["domain"] in state):       # new ones first
        if who["domain"] not in once:                                                                   # several entries may share a website
            once.add(who["domain"])
            out.append(who)
    return out


def save(folder: Path, people, state, clock=lambda: datetime.now(timezone.utc)) -> None:
    write_json_atomic(folder / "state.json", state)
    fields = ("status", "legal", "legalAt", "email", "emailAt", "kind", "phone", "address", "contact", "why", "day")
    rows = [{"id": w["id"], **{k: row[k] for k in fields if row.get(k)}} for w in people if (row := state.get(w["domain"]))]
    counts = {"employers": len(people), "not looked at yet": len(people) - len(rows)}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    old = read_json(folder / "contacts.json", default=None) or {}
    if old.get("rows") != rows or old.get("counts") != counts:
        write_json_atomic(folder / "contacts.json", {"kind": "contacts", "made": clock().isoformat(timespec="seconds"), "counts": counts, "rows": rows})


def run(root: Path, folder: Path, hours: float, *, found=None, say=print, look_at=look, today=None, parallel=PARALLEL) -> int:
    """Looks up everybody who is due, for so many hours. Returns how many it looked up. Only numbers are printed, no contacts."""
    folder.mkdir(parents=True, exist_ok=True)
    today = today or date.today()
    state = read_json(folder / "state.json", default=None) or {}
    people = everybody(root, found)
    todo, end, lock, done = due(people, state, today), time.monotonic() + hours * 3600, threading.Lock(), [0]
    say(f"Contacts: {len(todo)} employers to look up now.")
    save(folder, people, state)

    def one(who):
        if time.monotonic() > end:
            return
        try:
            row = look_at(who)
        except Exception as e:                     # noqa: BLE001 - one odd site never stops the others
            row = {"status": "failed", "why": type(e).__name__}
        with lock:
            old = state.get(who["domain"]) or {}
            if row["status"] in ("failed", "none") and old.get("status") in ("legal", "general"):
                row = {**old, "tried": today.isoformat()}                 # a bad day of the site does not wipe what was found
            state[who["domain"]] = {**row, "day": today.isoformat(), "look": LOOK}
            done[0] += 1
            if done[0] % 50 == 0:
                save(folder, people, state)
                say(f"Contacts: {done[0]} of {len(todo)} looked up.")

    with ThreadPoolExecutor(parallel) as pool:
        list(pool.map(one, todo))
    save(folder, people, state)
    say(f"Contacts: {done[0]} looked up.")
    return done[0]
