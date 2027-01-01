"""The owner's trust check for an employer that Scouting found (docs/DEPARTMENTS.md). Seven rules; an employer must pass every one:

    1 named()      it is named on a list that the owner approved and switched on (pipeline/approved_lists.json)
    2 website()    its website comes from that list, or the site proves that it is the same organization: its name plus its address
    3 safe()       a certificate in order, not on a list of dangerous sites, no text written to steer an AI
    4 imitates()   it does not imitate another employer, and arrives(): it does not lead to, or belong to, somebody unknown
    5 careers()    a careers page on its own site, or a hiring system that its own site links to
    6 canada()     work in Canada, and one of the owner's three categories
    7 trade()      no small local shop, no staffing agency, no job board

    check(candidate, entry_of_list, seen) -> {"verdict": "pass" | "unsure" | "fail" | "later", "why": [plain English], "reason", "reasons": [every reason in fixed short
    words], "proof", "careers", "jobs_hint"}

"pass" only when every rule is positively met. "fail": one is broken. "unsure": something could not be shown, and the owner decides.
"later": it could not be read just now (the name service is silent, no connection, a robot check), which says nothing about the employer.
A pass is no Approve: team B tries the job site next, and nothing goes live without the owner (scripts/scout.py only puts it on the list).

Only the owner changes these rules: no program may (docs/DEPARTMENTS.md), and a chat's change waits in Code review.
The pages are read by scripts/find_sites.py and scripts/moved_site.py as for every other employer, so their safety checks hold here too. Page text is
data: it is compared with patterns and never repeated in an answer, which holds only names of our lists, addresses and our own words."""
import functools
import html as htmllib
import re
import unicodedata
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from scripts import find_sites, moved_site

from . import abroad, categories, failures, injection, new_sites, site_check
from .board import NOT_SHOWN_FROM
from .htmltext import html_to_text
from .locations import PROVINCES
from .trust import HIRING_SYSTEMS, PUBLIC_SECTOR

PASS, UNSURE, FAIL, LATER = "pass", "unsure", "fail", "later"
PUBLIC_KINDS = ("public", "city", "municipal", "province", "federal", "agency", "police", "education", "university", "health", "library", "indigenous")
KINDS = (*PUBLIC_KINDS, "private", "company", "nonprofit")
# says nothing about the employer: looked at again the next day
TEMPORARY = (failures.LOOKUP, "our own fault", "robot check", "too many requests", "refused us", "the site has a fault", "no connection")
FAILED_WORDS = {failures.LOOKUP: "the name service gave no answer", "robot check": "the site shows a robot check", "too many requests": "the site asks us to come back later",
                "refused us": "the site refused us", "the site has a fault": "the site has a fault", "no connection": "there was no connection",
                "our own fault": "our own safety gateway did not answer"}
LARGEST = new_sites.LARGEST_PAGE
ALIKE = "name like another's on the list"
DAYS = "not readable for days"
NOT_ENDED = "the check did not end"       # written by scripts/scout.py before each check: what stays when the computer stopped in the middle of one
# What the owner can answer for one that is "unsure": "yes, this is the right one, try it". Every one of its reasons must be among these (vouch() below). None about
# safety, an imitation, a staffing agency, a job board or a small local shop, and a new reason only once somebody thought about it.
OWNER_MAY_ANSWER = (ALIKE, DAYS, *TEMPORARY, "website not readable", "no careers page", "leads to another site", "maybe somebody else's site", "maybe somebody else's job list",
                    "may send visitors on", "shows another site", "maybe not in Canada", "maybe jobs abroad only")

# ------------------------------------------------------------------ names and addresses
# how government lists shorten the names of school boards
SHORT = {"dsb": "district school board", "cdsb": "catholic district school board", "sb": "school board", "csdc": "conseil scolaire de district catholique",
         "csd": "conseil scolaire de district", "cep": "conseil des ecoles publiques",
         "cec": "conseil des ecoles catholiques", "csc": "conseil scolaire catholique", "csp": "conseil scolaire public", "cs": "conseil scolaire", "sd": "school district",
         "dsa": "district school area", "dsab": "district school area board", "ssb": "separate school board", "pssb": "protestant separate school board",
         "rcssb": "roman catholic separate school board", "twp": "township", "rm": "rural municipality", "univ": "university", "assn": "association", "assoc": "association"}
BEFORE = re.compile(r"^(?:the |la )?corporation (?:of (?:the )?|de (?:la |l['’]\s*)?|du |d['’]\s*)|^the ", re.I)      # "The Corporation of the City of Brampton" calls itself City of Brampton
BEHIND = re.compile(r"^([^,()]{3,}?)\s*(?:,\s*([^,()]*\b(?:of|de|du|des|de la|d['’]))\s*|\(([^,()]*\b(?:of|de|du|des|de la|d['’]))\s*\)\s*)$", re.I)       # "Toronto, City of"
WELL_KNOWN = {"canada.ca": "Government of Canada", "ontario.ca": "Government of Ontario", "alberta.ca": "Government of Alberta", "rbc.com": "RBC", "td.com": "TD", "bmo.com": "BMO",
              "cibc.com": "CIBC", "scotiabank.com": "Scotiabank", "desjardins.com": "Desjardins", "canadapost-postescanada.ca": "Canada Post", "aircanada.com": "Air Canada",
              "bell.ca": "Bell", "rogers.com": "Rogers", "telus.com": "TELUS", "walmart.ca": "Walmart", "costco.ca": "Costco", "amazon.ca": "Amazon", "apple.com": "Apple",
              "google.com": "Google", "microsoft.com": "Microsoft", "mcdonalds.ca": "McDonald's", "shopify.com": "Shopify", "hydroone.com": "Hydro One", "cra-arc.gc.ca": "CRA"}
ALIKE_FROM = 6               # letters: shorter names are often one letter apart by chance
LURE = r"(?:careers?|jobs?|join|work(?:at|for|with)|hiring|recruit(?:ing|ment|er)?|hr|emplois?|carrieres?|apply|official)"
# letters of other alphabets, and figures, that look like ours
TWINS = str.maketrans("\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0458\u0455\u0501\u04bb\u0578"            # Cyrillic
                      "\u03b1\u03bf\u03c1\u03bd\u03b9\u03ba\u03c4\u03c5"                            # Greek
                      "0134578", "aeopcyxijsdhn" "aopvikty" "oleastb")
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,23}")


def names_of(name) -> list:
    """The ways a site may write the name: moved_site.names(), and with the short forms of government lists written out, "City of Toronto" for "Toronto, City of"
    and for "The Corporation of the City of Toronto"."""
    m = BEHIND.match((name or "").strip())
    said = [f"{m[2] or m[3]} {m[1]}" if m else name or ""]
    said += [short for x in said if (short := BEFORE.sub("", x.strip())) != x.strip()]
    for marks in ("['’ʼ`]", "[-‐‑–—]"):                # a page that writes ’ or a long dash may come out as "Tims" and "OttawaCarleton"
        said += [re.sub(rf"(?<=\w){marks}(?=\w)", "", x) for x in said if re.search(rf"\w{marks}\w", x)]
    out = [x for way in said for x in moved_site.names(way)]
    for said in list(out):
        out.append(" ".join(SHORT.get(w, w) for w in said.split()))
    return list(dict.fromkeys(out))


def _bare(name) -> list:
    """Its words without accents, what stands in brackets and "Inc." at the end."""
    words = find_sites.plain_words(re.sub(r"\([^)]*\)", " ", name or "")).split()
    while len(words) > 1 and words[-1] in moved_site.ENDINGS:
        words.pop()
    return words


@functools.lru_cache(50_000)
def whole(name) -> str:
    """The name without spaces, with the short forms of government lists written out."""
    return "".join(SHORT.get(w, w) for w in _bare(name)).replace(" ", "")


@functools.lru_cache(50_000)
def plains(name) -> frozenset:
    """The name and its other ways of writing, without spaces and accents, to compare it with the names we have."""
    return frozenset({"".join(new_sites._words(name)), "".join(_bare(name)), whole(name)} - {""})


@functools.lru_cache(50_000)
def _family(domain) -> str:
    return site_check._family(domain.lower().removeprefix("www."))


def _label(domain) -> str:
    """The part of an address that one owner chose: "www.tdsb.on.ca" -> "tdsb"."""
    return _family(domain or "").split(".")[0]


@functools.lru_cache(50_000)
def _shape(label) -> str:
    """What the eye sees of an address: "xn--..." written out, without accents, hyphens and letters that only look like others."""
    if label.startswith("xn--"):
        try:
            label = label.encode("ascii").decode("idna")
        except UnicodeError:
            pass
    label = unicodedata.normalize("NFKD", label.casefold()).translate(TWINS)
    label = re.sub(r"[^a-z0-9]", "", label)
    return label.replace("rn", "m").replace("vv", "w").replace("i", "l")


def _near(word) -> set:
    """Every word that is one letter off: one missing, one more, another one, or two that changed places."""
    letters = "abcdefghijklmnopqrstuvwxyz0123456789"
    cuts = [(word[:n], word[n:]) for n in range(len(word) + 1)]
    return ({a + b[1:] for a, b in cuts if b} | {a + b[1] + b[0] + b[2:] for a, b in cuts if len(b) > 1}
            | {a + x + b[1:] for a, b in cuts if b for x in letters} | {a + x + b for a, b in cuts for x in letters}) - {word}


def _figures(a, b) -> bool:
    """"School District 36" and "School District 37" are neighbours, not imitations."""
    return re.sub(r"\d", "", a) == re.sub(r"\d", "", b)


def _without_lure(word, between="") -> set:
    """"rbccareers" and "jobs-rbc" -> {"rbc"}: what is left when a word that draws job seekers is taken off."""
    return {m[1] for p in (rf"(.{{3,}}?)-?{between}{LURE}", rf"{LURE}-?(.{{3,}})") if (m := re.fullmatch(p, word))}


def _foreign(name) -> bool:
    """Whether the name holds a letter that is none of ours ("Scotiаbank" with a Cyrillic a). Accents are fine, and so are French and First Nations names:
    xʷməθkʷəy̓əm, ᐃᓄᐃᑦ. None of their letters looks like one of ours."""
    letters = [x for x in unicodedata.normalize("NFKD", name or "") if x.isalpha()]
    return any(x in "\u0131\u0251\u0261" or x not in "θλ" and not unicodedata.name(x, "").startswith(("LATIN", "MODIFIER", "FEMININE", "MASCULINE", "CANADIAN")) for x in letters)


def imitates(name, domain, seen) -> str:
    """Rule 4, before anything is read: whose address or name this one is made to look like, and how ("" = nobody's).
    seen["employers"]: {website: name} of those we have. One of them that stands on the same approved list (seen["listed"]) may have a neighbour whose address is
    one letter off: ocsb.ca and ocdsb.ca. Nobody has such a neighbour among the WELL_KNOWN ones. alike() compares with the others on the list."""
    here, known = plains(name), {**WELL_KNOWN, **(seen.get("employers") or {})}
    neighbours = set(seen.get("listed") or ()) - WELL_KNOWN.keys()
    family, label = _family(domain or ""), _label(domain)
    if _foreign(name):
        return "its name holds letters of another alphabet, which may only look like ordinary ones"
    if domain and not any(_family(d) == family for d in known):
        shape, near, bare = _shape(label), _near(label) if len(label) >= 6 else (), _without_lure(label)
        for other, who in known.items():
            theirs = _label(other)
            if label == theirs:                    # hope.ca and hope.org are two: only with a name like the other's it is a disguise
                if len(label) > 2 and here & plains(who):
                    return f"its address is that of {who} ({other}) with another ending"
            elif len(theirs) >= 4 and shape == _shape(theirs):
                return f"its address is written to look like that of {who} ({other})"
            elif theirs in near and other not in neighbours:
                return f"its address is one letter off that of {who} ({other})"
            elif theirs in bare:
                return f"its address is that of {who} ({other}) with a word added"
    if label.startswith("xn--") and not any(_shape(label) in _shape(n.replace(" ", "")) for n in names_of(name)):       # an accent of its own name is fine
        return "its address holds letters that only look like ordinary ones"
    near = {theirs for mine in here if len(mine) >= 10 for theirs in _near(mine) if not _figures(mine, theirs)}
    bare = {x for mine in here for x in _without_lure(mine, "(?:canada)?")}
    eyes = {_shape(mine): mine for mine in here if len(mine) >= ALIKE_FROM}
    for other, who in known.items():
        if _family(other) == family:
            continue
        theirs = plains(who)
        if theirs & near and other not in neighbours:
            return f"its name is one letter off {who}"
        if theirs & bare:
            return f"its name is that of {who} with a word added"
        if theirs.isdisjoint(here) and any((mine := eyes.get(_shape(x))) and not _figures(mine, x) for x in theirs):
            return f"its name is written to look like {who}"
    return ""


def names_on(people) -> dict:
    """The names and addresses of one list for alike(): as they are, and as the eye sees them."""
    out = {"names": {}, "eyes": {}, "sites": {}, "site eyes": {}}
    for c in people:
        who = c["name"], c.get("domain") or ""
        for word, plain, eyes in ((whole(who[0]), "names", "eyes"), (_label(who[1]), "sites", "site eyes")):
            if word:
                out[plain].setdefault(word, []).append(who)
                out[eyes].setdefault(_shape(word), set()).add(word)
    return out


def alike(name, domain, listed) -> str:
    """Another one on the same list, with another website, whose name is this one but for a letter ("Maple Credlt Union"), an "Inc." or "Careers", or whose address
    looks the same or has such a word added. "" when there is none. listed: names_on(that list).
    Real neighbours can be that close (Innisfil and Innisfail), so it is no fault, but the owner looks at both. Not when only the figures differ: School
    District 36 and 37. Addresses that are one letter off are no reason: on a list of school boards they are common (ocsb.ca, ocdsb.ca)."""
    if not (listed or {}).get("names"):
        return ""
    mine, label, names, sites = whole(name), _label(domain), listed["names"], listed["sites"]
    close, twins = {mine} & names.keys(), _without_lure(label) & sites.keys()
    if len(mine) >= ALIKE_FROM:
        close |= {x for x in (_near(mine) | _without_lure(mine, "(?:canada)?")) & names.keys() | listed["eyes"].get(_shape(mine), set()) if not _figures(mine, x)}
    if len(label) >= 4:
        twins |= {x for x in listed["site eyes"].get(_shape(label), set()) if x != label and not _figures(label, x)}
    others = [who for x in close for who in names[x]] + [who for x in twins for who in sites[x]]
    return min({n for n, d in others if n != name and not (d and _family(d) == _family(domain))}, default="")


# ------------------------------------------------------------------ the rules: each answers (verdict, short reason, words for the owner)
def named(c, entry) -> tuple:
    """Rule 1."""
    good = entry.get("on") is True and re.fullmatch(r"20\d\d-\d\d-\d\d", str(entry.get("approved") or "")) and c.get("list") == entry.get("id") and entry.get("id")
    return (PASS, "", f"It is named on the list \"{entry.get('name')}\".") if good else (FAIL, "on no approved list", "It is named on no list that you approved.")


def website(c, proof) -> tuple:
    """Rule 2. proof: what shown() or moved_site.prove() found."""
    if c.get("from") == "list":
        return PASS, "", "Its website comes from that list."
    return (PASS, "", "Its website shows its name and its postal code.") if proof == "postal" else (
        UNSURE, "website not proven", "Its website does not come from the list, and does not show both its name and the address on the list.")


# says nothing about whose title or job list it is
COMMON = {"society", "association", "foundation", "canada", "canadian", "services", "service", "community", "centre", "center", "board", "boards", "school", "schools", "district", "health",
          "hospital", "university", "college", "city", "town", "ville", "village", "county", "municipality", "township", "region", "regional", "conseil", "scolaire", "catholic", "catholique", "public",
          "group", "groupe", "company", "international", "global", "national", "management", "solutions", "systems", "bank", "jobs", "careers", "career", "external", "search", "apply", "first", "north",
          "south", "east", "west", "northern", "southern", "eastern", "western", "saint", "house", "home", "care", "hopital", "centre", "commission", "separate", "elementary", "secondary", "welcome", "accueil"}
SMALL = ("of", "the", "and", "for", "de", "la", "le", "du", "des", "et", "l", "d", "s")
SHOWN = ("postal", "town", "short")       # shown() says who it is


def _own(pages, domain) -> dict:
    return {url: html for url, html in pages.items() if new_sites.on_site(url, domain)}


def _marks(html) -> str:
    """Curly apostrophes and long dashes as a page writes them, in the letters of our names."""
    html = re.sub(r"&(?:[lr]squo|apos|#0*39|#821[67]|#x201[89]);|['‘’ʼ´`]", "'", html, flags=re.I)
    return re.sub(r"&(?:[nm]dash|#821[12]|#x201[0-5]);|[‐-―]", "-", html, flags=re.I)


def _no_scripts(html) -> str:
    """The page without its scripts and styles, in one pass: a pattern would take minutes for a page of "<script><script>..."."""
    for tag in ("script", "style"):
        low, out, at = html.lower(), [], 0
        while (start := low.find(f"<{tag}", at)) >= 0 and (end := low.find(f"</{tag}", start)) >= 0:
            out.append(html[at:start])
            at = end + len(tag) + 2
        html = " ".join([*out, html[at:]])
    return html


def shown(c, pages) -> str:
    """What the site shows of the employer: "postal" (name and postal code), "town" (name and town), "name", "address" (only the postal code), "short" (the postal
    code, and in the title a short form of its name: CHEO, Montfort) or "".
    A town that stands only in the name ("Toronto DSB") is not shown: whoever copies the name has it too."""
    own, names = list(map(_marks, _own(pages, c["domain"]).values())), names_of(c["name"])
    html = "\n".join(own)
    what = find_sites.shows_who(html, {"names": names, "postal": c.get("postal"), "city": ""})
    if what == "address" and c.get("from") == "list":
        title = find_sites.plain_words(htmllib.unescape(" ".join(m[1] for page in own if (m := re.search(r"(?is)<title[^>]{0,200}>(.{0,300}?)</title>", page)))))
        town = find_sites.plain_words(c.get("city") or "")
        words = {w for name in names for w in name.split() if len(w) > 4} - COMMON - set(town.split())       # a shop of that town may bear the town's name too
        words |= {x for name in names if len(x := "".join(w[0] for w in name.split() if w not in SMALL)) > 2 and x == _label(c["domain"])}
        mine = not words.isdisjoint(title.split()) or c.get("kind") in ("city", "municipal") and town and f" {town} " in f" {title} "
        return "short" if mine else what
    if what != "name" or not c.get("city"):
        return what
    words = f" {find_sites.plain_words(htmllib.unescape(re.sub(r'<[^<>]+>', ' ', _no_scripts(html))))} "
    for name in sorted(names, key=len, reverse=True):
        words = words.replace(f" {name} ", " | ")
    return "town" if any(f" {town} " in words for town in towns(c["city"])) else "name"


def towns(city) -> set:
    """"St. Catharines (Ontario)" -> {"st catharines", "saint catharines"}"""
    plain = find_sites.plain_words(re.sub(r"\([^)]*\)", " ", city))
    return {plain, *(re.sub(rf"\b{a}\b", b, plain) for a, b in (("st", "saint"), ("ste", "sainte"), ("saint", "st"), ("sainte", "ste"), ("mt", "mount")))} - {""}


def _decoded(html) -> str:
    """The page with what is written in another way: "&#105;gnore", "\\u0069gnore" and "\\x69gnore" in its scripts."""
    plain = re.sub(r"\\u\{?([0-9a-fA-F]{4,6})\}?|\\x([0-9a-fA-F]{2})", lambda m: chr(n) if (n := int(m[1] or m[2], 16)) < 0x110000 and not 0xD800 <= n < 0xE000 else " ", html)
    return htmllib.unescape(htmllib.unescape(plain))


def steered(problems, pages) -> bool:
    """Text that was written to steer an AI, also when it only shows once the page is decoded."""
    return any("orders for an AI" in p or "steer an AI" in p for p in problems) or any(
        injection.signs(html, html_to_text(html), *([again, html_to_text(again)] if (again := _decoded(html)) != html else [])) for html in pages.values())


_PLACE = r"(?<![\w.$])(?<!var )(?<!let )(?<!const )(?:(?:window|document|top|self|parent)\.)*location"          # not "job.location"
SENDS = re.compile(rf"""{_PLACE}(?:\.href|\[["']href["']\])?\s*=\s*["'`]((?:https?:)?//[^"'`]+)|{_PLACE}\.(?:replace|assign)\(\s*["'`]((?:https?:)?//[^"'`]+)""", re.I)
OVER_ALL = re.compile(r"position\s*:\s*fixed(?=.*100\s*(?:%|vh))|100\s*(?:%|vh).*position\s*:\s*fixed", re.I | re.S)
HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
SIGN_IN = re.compile(r"(^|\.)(microsoftonline|office|live|microsoft)\.com$", re.I)


def _stranger(url, domain) -> str:
    """The website of this address when it is neither the employer's own, nor a hiring system or one of the sites that everybody links to."""
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.") if url.startswith(("https://", "http://")) else ""
    known = not host or _family(host) == _family(domain) or find_sites.SOCIAL.search(host) or any(host == h or host.endswith("." + h) for h in HIRING_SYSTEMS)
    return "" if known else host


def elsewhere(pages, domain, first) -> tuple:
    """(rule 4, the website it leads to): what a page does in the visitor's browser and the download does not show. It sends the visitor on, shows somebody else's
    page as its own, or hands a password to somebody else. first: its home page. Videos, maps and forms of others in a page are ordinary."""
    for url, html in _own(pages, domain).items():
        soup = BeautifulSoup(html, "html.parser")
        base = _join(url, tag["href"]) if (tag := soup.select_one("base[href]")) is not None else url

        def strangers(addresses):
            return next((host for a in addresses if (host := _stranger(_join(base, a), domain))), "")  # noqa: B023 - used within this round only
        forms = [f for f in soup.select("form") if f.select_one('input[type="password" i]')]
        posts = [x.get(a) or "" for f in forms for x, a in ((f, "action"), *((b, "formaction") for b in f.select("[formaction]")))]
        if (to := strangers(posts)) and not SIGN_IN.search(to):
            return (UNSURE, "sign-in goes to another site", f"A sign-in form on its website sends the password to {to}."), ""
        little = len(html_to_text(html)) < 300
        refresh = [m[1] for t in soup.select("meta[http-equiv]") if t["http-equiv"].strip().lower() == "refresh"
                   and (m := re.search(r"url\s*=\s*[\"']?([^\"'\s]+)", t.get("content") or "", re.I))]
        scripts = [m[1] or m[2] for t in soup.select("script") for m in SENDS.finditer(t.string or "")]
        if (to := strangers([*refresh, *(scripts if little else [])])) and url == first:
            return (UNSURE, "leads to another site", f"Its website sends visitors on to {to}."), to
        if to := strangers([*refresh, *scripts]):
            return (UNSURE, "may send visitors on", f"A page of its website may send visitors on to {to}."), ""
        frames = [t.get("src") or "" for t in soup.select("frame, iframe") if t.name == "frame" or not HIDDEN.search(t.get("style") or "") and (
            little or OVER_ALL.search(t.get("style") or ""))]
        if to := strangers(frames):
            return (UNSURE, "shows another site", f"Its website shows a page of {to} as its own."), ""
    return (PASS, "", ""), ""


def _join(base, url) -> str:
    try:
        return urljoin(base, url.strip())
    except ValueError:
        return ""


def safe(problems, pages, domain) -> tuple:
    """Rule 3. problems: why pages were not read, in the words of fetch.py, site_check.py and the scraper's safety gateway."""
    causes = [failures.cause(p) for p in problems]
    if steered(problems, pages):                   # the owner's rule: leave the page alone, write it down, tell the owner
        return UNSURE, "text for an AI", "One of its pages holds text written to steer an AI. Nothing of its pages was used."
    if "not safe" in causes:
        return FAIL, "not safe", "Its website, or the one it leads to, was stopped for safety (a list of dangerous sites, or an address that is not public)."
    own = [u for u in pages if new_sites.on_site(u, domain)]
    if not own and failures.CERTIFICATE in causes:
        return FAIL, "broken certificate", "Its website's security certificate is not in order."
    if any(not u.startswith("https://") for u in own):
        return UNSURE, "no secure connection", "Its website sends visitors to pages without a secure connection (http)."
    return PASS, "", "Its website has a certificate in order and is on no list of dangerous sites."


def unread(c, problems) -> tuple:
    """Not one page could be read: rules 3 and 4 may say why, or it is a matter of time. The home page's own reason counts, as in look_up.no_page()."""
    causes = [failures.cause(p) for p in problems]
    if (said := safe(problems, {}, c["domain"]))[0] != PASS:
        return said
    if why := next((x for x in causes if x in TEMPORARY), None):
        return LATER, why, f"Its website could not be read: {FAILED_WORDS[why]}."
    if causes and all(x == failures.NO_NAME for x in causes):
        return UNSURE, failures.NO_NAME, f"There is no website at {c['domain']}, the address on the list."
    return UNSURE, "website not readable", "Its website could not be read."


FOR_SALE = re.compile(r"\b(?:this )?(?:domain|web ?address)(?: name)?\b[^.]{0,40}\b(?:is|may be|are) (?:for sale|parked)\b|\bbuy this domain\b|\bdomaine? (?:est )?[àa] vendre\b", re.I)


def arrives(c, pages, first, what) -> tuple:
    """Rule 4, once the pages were read: the site must still be this employer's. An address that ran out can be bought by a stranger."""
    host = (urlsplit(first).hostname or "").lower()
    if _family(host) != _family(c["domain"]):
        return UNSURE, "leads to another site", f"Its website leads to {host}."
    if what in SHOWN:
        return PASS, "", f"Its website shows its name and its {'town' if what == 'town' else 'postal code'}."
    if FOR_SALE.search(html_to_text(pages[first])):
        return FAIL, "address for sale", f"{c['domain']} is an address that is for sale."
    found = {"name": "show its name, but neither its postal code nor its town" if c.get("postal") or c.get("city") else "show its name, but the list gives no address to compare",
             "address": "show its postal code, but not its name"}.get(what, "show neither its name nor its address")
    return UNSURE, "maybe somebody else's site", f"The pages of {c['domain']} {found}: the website may be somebody else's now."


def _its_board(c, board) -> bool:
    """Whether a hiring system's job list bears the employer's name: a word of it, its initials, the start of it or its website's name. True as well when its address
    holds only a number. Of the 2,594 lists that we collect from, 1 in 20 does not, so it is a doubt and no fault."""
    if new_sites.belongs(board, "", c["domain"]):
        return True
    url, names = urlsplit(board["url"]), [c["name"], *names_of(c["name"])]
    said = (url.hostname.split(".")[0], str(board.get("board") or ""), str(board.get("tenant") or ""), *url.path.split("/"), *url.query.split("="))
    parts = {"".join(new_sites._words(x)) for x in said} - COMMON - {""}
    words = [[w for w in new_sites._words(name) if w not in moved_site.ENDINGS and w not in SMALL] for name in names]
    short = {"".join(w[0] for w in ws) for ws in words if len(ws) > 1}
    return any(p in short or any(len(x) > 2 and x in p for x in short) or any(w in p for ws in words for w in ws if len(w) > 3 and w not in COMMON)
               or len(p) > 2 and any(ws and ws[0].startswith(p) for ws in words) for p in parts)


WORK_IN_FRENCH = re.compile(r"\btravaill\w+ (?:chez|avec|pour|[àa]|au|ici)\b|\b(?:joignez|rejoignez|joindre|rejoindre)(?:[- ]vous [àa])? (?:notre |l.)[ée]quipe|\bpostes? (?:disponibles?|vacants?|"
                            r"[àa] (?:pourvoir|combler)|ouverts?)\b|\bon (?:recrute|embauche)\b|\bnous (?:recrutons|embauchons)\b|\bembauche\b|\bconcours (?:en cours|ouverts?)\b", re.I)


def careers(got, pages, front, c) -> tuple:
    """Rule 5."""
    url, domain = got.get("careers_url") or "", c["domain"]
    host = (urlsplit(url).hostname or "").lower()
    system = got["platforms"][0]["platform"] if got.get("platforms") else ""
    known = any(host == h or host.endswith("." + h) for h in HIRING_SYSTEMS) or bool(url and new_sites.systems([url]))
    if url and not new_sites.on_site(url, domain):
        boards = new_sites.systems([url])
        if boards and not _its_board(c, boards[0]):
            return UNSURE, "maybe somebody else's job list", f"Its website links to a job list with another name: {address(boards[0]['url']) or host}."
        if known or system:
            return PASS, "", "Its own website links to its hiring system."
        return UNSURE, "no careers page", "Its careers link leads to a site we do not know."
    if url and url != front:
        boards = new_sites.systems([pages.get(url, "")]) if system else []
        if boards and not any(_its_board(c, b) for b in boards):
            return UNSURE, "maybe somebody else's job list", f"Its careers page links to a job list with another name: {address(boards[0]['url']) or 'a hiring system'}."
        soup = BeautifulSoup(pages.get(url, ""), "html.parser")
        heads = " ".join(t.get_text(" ") for t in soup.select("title, h1, h2, h3"))
        if system or find_sites.CAREER_WORDS.search(heads) or WORK_IN_FRENCH.search(heads):       # /careers that answers with the home page is no careers page
            return PASS, "", "It has a careers page on its own website."
    late = [x for p in got["problems"] if "budget" not in p and (x := failures.cause(p)) in TEMPORARY]
    if late:
        return LATER, late[0], f"Its careers page could not be read: {FAILED_WORDS[late[0]]}."
    return UNSURE, "no careers page", "No careers page was found on its website."


def lines(pages) -> list:
    """The short texts of these pages, without the menus and the address at the bottom: titles and places of jobs are among them."""
    out = {}
    for html in pages:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup.select("script, style, nav, header, footer, noscript, select, form"):
            tag.decompose()
        out |= {" ".join(s.split()): 1 for s in soup.stripped_strings if 1 < len(s) <= 120}
    return list(out)


HERE = re.compile(r"\bCanada\b|\b(?:%s)\b|[,(-] ?(?:%s)\b" % ("|".join(PROVINCES.values()), "|".join(PROVINCES)))


def places(texts) -> tuple:
    """(places abroad, places in Canada) that these lines name. Only what looks like a place counts: "Canadian charity" does not."""
    away, here = set(), set()
    for text in texts:
        text = re.sub(r"^(?:job )?(?:locations?|lieux?|places?|city|ville)\s*:\s*", "", text, flags=re.I)
        if len(text) > 90:
            continue
        if abroad.abroad(text):
            away.add(text)
        elif abroad.key(text) in abroad.BIG | {"canada"} or (HERE.search(text) and abroad.names_canada(text)):
            here.add(text)
    return away, here


def canada(c, entry, pages, texts) -> tuple:
    """Rule 6. texts: lines() of its careers pages."""
    if entry.get("kind") not in KINDS:
        return UNSURE, "category not known", "The list does not say which of your three categories it belongs to."
    kind, (away, here) = categories._kind({"kind": entry["kind"]}, ""), places(texts)
    if away and not here:
        if sum(bool(re.search(r",| [-–—|] ", x)) for x in away) >= 3 and kind != "public":      # a bare "Kenya" may be where a charity works, not its job
            return FAIL, "jobs abroad only", "The jobs on its careers page are all outside Canada."
        return UNSURE, "maybe jobs abroad only", "Its careers page names places outside Canada and none in Canada."
    own = "\n".join(html for url, html in pages.items() if new_sites.on_site(url, c["domain"]))
    if here or (kind == "public" and c.get("province") in moved_site.LETTERS) or moved_site._shows_address(own, {"location": c.get("province") or "CA"}):
        return PASS, "", f"It works in Canada, and belongs to your category \"{kind}\"."
    return UNSURE, "maybe not in Canada", "Nothing on its website shows that its jobs are in Canada."


JOB_BOARDS = (*NOT_SHOWN_FROM, "glassdoor.ca", "glassdoor.com", "monster.ca", "workopolis.com", "careerbeacon.com", "jobillico.com", "jobboom.com", "eluta.ca", "talent.com",
              "simplyhired.ca", "ziprecruiter.com", "jooble.org", "charityvillage.com", "goodwork.ca", "kijiji.ca", "craigslist.org", "educationcanada.com", "applytoeducation.com")
BOARD_NAME = re.compile(r"\bjob ?(?:board|bank|finder|search|listings?)s?\b|\bjobs(?: in)? canada\b|\bjobs? ?\.(?:ca|com)\b|\bsite d.emplois?\b", re.I)
STAFFING_NAME = re.compile(r"\bstaffing\b|\b(?:temp|temporary|employment|placement|recruit\w*|personnel) (?:agency|help|services|solutions|group|firm|inc|ltd)\b|\brecruit(?:ers|ing|ment)$|"
                           r"\bhead ?hunt\w*|\bexecutive search\b|\btalent (?:solutions|partners|agency)\b|\bworkforce solutions\b|\bagence de (?:placement|recrutement)\b|"
                           r"\b(?:adecco|randstad|manpower(?:group)?|robert half|kelly services|hays|agilus|altis|procom|peopleready|labou?r ready|drake international|aerotek|"
                           r"express employment|teksystems|insight global|spherion|ian martin|bagg group|bagg professional|eagle professional resources)\b", re.I)
# none of the 7,000 businesses of our own lists has such a name
MAYBE_STAFFING = re.compile(r"\b(?:talents?|workforce|placement|labou?r|personnel|manpower)\b|\bressources humaines\b|\bhuman resources?\b|\bhr (?:solutions|services|group|partners|consult\w*)\b", re.I)
# what an agency that hires for others says on its site, in other words than an employer. One may be chance, two are a trade.
STAFFING_SIGNS = [re.compile(p, re.I) for p in (
    r"\b(?:staffing|recruit(?:ment|ing)|placement|headhunting) (?:agency|firm|company|partner|solutions|specialists?)\b|\bagence de (?:placement|recrutement|personnel)\b",
    r"\b(?:submit|place|request|send us) (?:a |an |your )?(?:job order|staffing request|hiring request|vacancy)\b|\brequest (?:staff|talent|an? (?:worker|employee))\b",
    r"\b(?:find|hire|source|access) (?:top |great |the right |the best |qualified |skilled |exceptional )*(?:talent|candidates|workers)\b|\btrouve[zr] (?:des|les) (?:talents|candidats)\b",
    r"\b(?:temporary|temp|contract)\b[^.]{0,25}\b(?:permanent|perm|direct hire)\b",
    r"\bour client(?:,| (?:is|has|in|seeks)\b)|\bon behalf of (?:our|a) clients?\b|\bnotre client(?:,| (?:est|recherche)\b)|"
    r"\bour clients (?:are |have |is )?(?:\w+ly )?(?:looking|seek\w*|search\w*|hir(?:e|ing)|recruit\w*|need|in need)\b|\bnos clients (?:cherchent|recherchent|recrutent|embauchent|ont besoin)\b",
    r"\bwe (?:supply|lease|outsource|loan) (?:\w+ ){0,4}(?:staff|workers|employees|personnel|labou?r(?:ers)?)\b|"
    r"\bwe provide (?:(?:skilled|general|temporary|reliable|qualified) ){0,2}(?:staff|workers|manpower|labou?r(?:ers)?) (?:to|for)\b|\b(?:location|pr[êe]t|placement|fourniture) de (?:personnel|main[- ]d.(?:œ|oe)uvre)\b",
    r"\bwe (?:connect|match|pair|place) (?:\w+ ){0,4}(?:employers|companies|businesses|candidates|talent|job ?seekers|people)\b"
    r"(?=[^.]{0,60}\b(?:with|talent|jobs|employers|companies|work)\b)")]
BOARD_SIGNS = [re.compile(p, re.I) for p in (
    r"\bpost (?:a|your) jobs?\b|\bpublie[zr] une offre\b", r"\b(?:browse|search) (?:jobs )?by (?:company|employer|category|industry)\b",
    r"\bjobs from (?:\w+ ){0,3}(?:employers|companies)\b|\b\d[\d,]* (?:employers|companies) (?:are )?hiring\b",
    r"\b(?:employer|recruiter) (?:log ?in|sign ?in|sign ?up|account|dashboard)\b", r"\bfeatured employers\b")]
# a job that costs money is a well known trick
ASKS_MONEY = re.compile(r"\b(?:processing|placement|registration|recruitment|application|visa|permit|lmia) fees?\b[^.!?]{0,80}\b(?:work permits?|visas?|lmia|job offers?|candidates?|job ?seekers?|workers?)\b|"
                        r"\b(?:work permits?|lmia|job offers?)\b[^.!?]{0,80}\b(?:processing|placement|registration|recruitment) fees?\b|"
                        r"\bfrais (?:de (?:traitement|dossier|placement|recrutement)|d.inscription)\b[^.!?]{0,80}\b(?:permis de travail|visa|offre d.emploi|candidats?)\b", re.I)
SHOP_NAME = re.compile(r"\b(?:auto(?:motive)? (?:repair|service|body|shop)|garage|tires?|car wash|barber\w*|nails?|hair|salon|tattoos?|pizza|pizzeria|shawarma|vape|convenience|corner store|"
                       r"d[eé]panneur|pawn|(?:cell ?|mobile |smart)?phones?|laundromat|dry clean\w*|florist|flowers|pet (?:shop|store|grooming)|"
                       r"variety store|liquor store|smoke shop)\b", re.I)


def trade(c, entry, pages=None, got=None, titles=0) -> tuple:
    """Rule 7: once by its name and address, before anything is read (pages=None), and once by its pages.
    Governments, schools and hospitals are none of these by their kind. A charity that helps others find work looks like an agency, so the owner decides."""
    public, private = entry.get("kind") in PUBLIC_KINDS, entry.get("kind") in ("private", "company")
    worst = FAIL if private else UNSURE
    family = _family(c.get("domain") or "")
    if any(family == _family(h) for h in JOB_BOARDS):
        return FAIL, "job board", "Its website is a job board: it shows other employers' jobs."
    if BOARD_NAME.search(c["name"]):
        return worst, "job board", "By its name it is a job board: it shows other employers' jobs."
    if STAFFING_NAME.search(c["name"]):
        return worst, "staffing agency", "By its name it is a staffing agency: its ads are other employers' jobs."
    if private and MAYBE_STAFFING.search(c["name"]):
        return UNSURE, "maybe a staffing agency", "By its name it may be a staffing agency, whose ads are other employers' jobs."
    if pages is None or public:
        return PASS, "", "It is no shop, staffing agency or job board."
    text = "\n".join(map(html_to_text, pages.values()))
    agency, board = (sum(bool(p.search(text)) for p in signs) for signs in (STAFFING_SIGNS, BOARD_SIGNS))
    links = [urljoin(url, a) for url, html in pages.items() for a, _ in find_sites.LINK.findall(html)]
    boards = {s["url"].lower() for link in links for s in new_sites.systems([link])}
    if len(boards) > new_sites.MOST_BOARDS or board > 1:
        return worst, "job board", "Its pages show the jobs of many other employers: it is a job board."
    if ASKS_MONEY.search(text):
        return UNSURE, "asks money for a job", "Its pages speak of a fee for a work permit or a job, which a real employer does not ask for."
    if agency > 1:
        return worst, "staffing agency", "Its pages say that it finds staff for other companies: it is a staffing agency."
    if private and (agency or board):
        return UNSURE, "maybe a staffing agency", "Its pages speak of finding staff for others: it may be a staffing agency or a job board."
    if private and SHOP_NAME.search(c["name"]) and not entry.get("large"):
        return (UNSURE if got and got.get("platforms") else FAIL), "small local shop", "By its name it is a small local shop."
    if private and not (entry.get("large") or (got and got.get("platforms")) or titles >= 5):
        return UNSURE, "maybe a small local business", "Nothing shows that it is more than a small local business: no hiring system, and fewer than five openings."
    return PASS, "", "It is no small local shop, staffing agency or job board."


# ------------------------------------------------------------------ one employer
def guesses(name) -> list:
    """Addresses to try for an employer whose list gives no website. One counts only when the page itself shows the name and the postal code."""
    words = (moved_site.names(name) or [""])[0].split()
    joined = [x for x in dict.fromkeys(("".join(words), "-".join(words))) if 4 <= len(x) <= 50]
    return [f"{x}.{end}" for x in joined for end in ("ca", "com", "org")]


def _read(c) -> tuple:
    """(what find_sites.find() says, {address: HTML}): its home page, and the careers page or hiring system that it leads to."""
    pages = {}
    with site_check.reading({"id": new_sites.make_id(c), "company": c["name"], "official_domain": c["domain"]}):
        got = find_sites.find({"name": c["name"], "domain": c["domain"], "start": c.get("start") or []}, keep=pages)
        front = next(iter(pages), "")
        if pages and not got.get("careers_url") and (url := _in_french(pages[front], front, c["domain"])):
            if html := _one_more(url, got, pages):
                got.update(careers_url=url, platforms=find_sites.detect(html, url))
        if pages and shown(c, pages) not in SHOWN:       # the contact page has the name and the address in words
            contact = [u for u in find_sites.about_links(pages[front], front, c["domain"]) if re.search(r"conta[ck]t|joindre|about|propos", u, re.I) and u not in pages]
            for url in sorted(contact, key=lambda u: not re.search(r"conta[ck]t|joindre", u, re.I))[:2]:
                _one_more(url, got, pages)
    return got, {url: html[:LARGEST] for url, html in pages.items()}


def _one_more(url, got, pages) -> str:
    try:
        if find_sites.robots_allows(url):
            page = find_sites.read_page(url, timeout=15, retries=0, max_bytes=4_000_000)
            pages[page.final_url] = page.body.decode("utf-8", errors="replace")
            return pages[page.final_url]
    except find_sites.FetchError as e:
        got["problems"].append(str(e)[:200])
    return ""


def _in_french(html, base, domain) -> str:
    """The link "Travailler chez nous" or "Postes disponibles" of a front page on which find_sites.find() saw no careers page."""
    links = ((_join(base, htmllib.unescape(a)), htmllib.unescape(re.sub(r"<[^>]+>", " ", words))) for a, words in find_sites.LINK.findall(html))
    return next((url for url, words in links if WORK_IN_FRENCH.search(" ".join(words.split())) and url.startswith("https://") and new_sites.on_site(url, domain)), "")


def address(url) -> str:
    """A careers page's address as it may be handed on: an ordinary https address, without what follows the "?" when that holds anything odd."""
    url = url if url.startswith("https://") and len(url) <= 300 else ""
    if re.fullmatch(r"https://[A-Za-z0-9.-]+(?:/[\w./%~+:@!,-]*)?(?:\?[\w=&%.+~:-]*)?", url, re.A):
        return url
    url = url.partition("?")[0]
    return url if re.fullmatch(r"https://[A-Za-z0-9.-]+(?:/[\w./%~+:@!,-]*)?", url, re.A) else ""


def answer(said, **more) -> dict:
    """The verdict of all rules together: the worst one. For a pass "why" says what each rule found, otherwise only what stands in the way."""
    worst = next(v for v in (FAIL, LATER, UNSURE, PASS) if any(s[0] == v for s in said))
    told = [s for s in said if s[0] == worst] if worst != UNSURE else [s for s in said if s[0] != PASS]
    return {"verdict": worst, "why": list(dict.fromkeys(s[2] for s in told)), "reason": told[0][1], "reasons": list(dict.fromkeys(s[1] for s in told if s[1])),
            "proof": "", "careers": "", "jobs_hint": "", **more}


def one_owners(domain) -> bool:
    """Whether this can be one organization's own website: no page on a site that many share, no hiring system and no job board."""
    return bool(DOMAIN.fullmatch(domain)) and not (moved_site.SHARED.search(domain) or find_sites.SOCIAL.search(domain)
                                                   or any(domain == h or domain.endswith("." + h) for h in (*HIRING_SYSTEMS, *JOB_BOARDS)))


def vouch(row) -> str:
    """The website of an "unsure" one that the owner may say yes to: the one it leads to, else its own. "" when it can only be left out. Only the fixed words of
    check() count, and the row may come from a delivery, so anything odd is a no."""
    if not isinstance(row, dict) or not isinstance(why := row.get("reasons"), list) or not why or not all(isinstance(w, str) and w in OWNER_MAY_ANSWER for w in why):
        return ""
    own, moved = row.get("domain"), row.get("moved") if isinstance(row.get("moved"), dict) else {}
    to = moved.get("to") or row.get("to") or own
    if not all(isinstance(x, str) and one_owners(x) for x in (own, to)) or "leads to another site" in why and to == own:
        return ""
    return to


def check(candidate, entry_of_list, seen) -> dict:
    """candidate: {"name", "domain", "city", "province", "postal", "list", "from"}: "from" is "list" when the list itself gives the website (see scripts/scout.py).
    "moved" is in the answer when that website now leads to another one that proves itself, "domain" when the website was found by the name.
    "to" is there when it leads to one that does not, and "doubt" when it passed with a website that is not the one on the list: the owner must read that.
    seen: {"employers": {website: name}, "domains": every website we know, "listed": names and websites of the same list, "alike": names_on(the same list)}."""
    c, entry = {"from": "list", **candidate, "domain": (candidate.get("domain") or "").lower().removeprefix("www.")}, entry_of_list
    # what needs no reading
    said = [named(c, entry), trade(c, entry)]
    if said[0][0] == FAIL or said[1][0] == FAIL:
        return answer(said)
    proof, moved = "", None
    if c.get("sites"):
        return answer([*said, (UNSURE, "two websites on the list", f"The list gives different websites for this name: {', '.join(c['sites'][:3])}.")])
    if c["domain"] and not DOMAIN.fullmatch(c["domain"]) or moved_site.SHARED.search(c["domain"]) or find_sites.SOCIAL.search(c["domain"]):
        return answer([*said, (UNSURE, "no website of its own", "The list gives a page on a site that many organizations share, not a website of its own.")])
    if not c["domain"]:
        asked = {"names": names_of(c["name"]), "try": c.get("try") or guesses(c["name"]), "postal": c.get("postal"), "city": c.get("city")}
        with site_check.reading(None):             # every address is somebody else's until the page proves whose it is
            got = find_sites.own_site(asked)
        if not got or got[1] != "postal":
            return answer([*said, (LATER, failures.LOOKUP, "The name service gave no answer for some of the addresses to try.") if not got and asked.get("again") else (
                UNSURE, "website not proven", "The list gives no website, and no website was found that shows both its name and its postal code.")])
        c, proof = {**c, "domain": got[0], "from": "name"}, got[1]
    if who := imitates(c["name"], c["domain"], seen):       # an official list may hold a slip of the pen; an address from elsewhere gets no such doubt
        said.append((UNSURE if c["from"] == "list" else FAIL, "imitates another employer", f"It may be an imitation: {who}."))
        if said[-1][0] == FAIL:
            return answer(said)
    if other := alike(c["name"], c["domain"], seen.get("alike")):
        said.append((UNSURE, ALIKE, f"Another one on the same list has almost the same name or address: {other}. Look closely at both."))
    # what its pages show
    got, pages = _read(c)
    if not pages:
        home = next((p for p in got["problems"] if failures.cause(p) == failures.MOVED and urlsplit(failures.split(p)[0]).path in ("", "/")), "")
        if not home:
            return answer([*said, unread(c, got["problems"])])
        moved = moved_site.prove({"name": " / ".join(names_of(c["name"])), "domain": c["domain"], "postal": c.get("postal"), "location": c.get("province") or ""}, home)
        if who := imitates(c["name"], moved["to"], seen):
            return answer([*said, (FAIL, "imitates another employer", f"Its website leads to {moved['to']}, which may be an imitation: {who}.")])
        if moved["to"] in (seen.get("domains") or ()):
            return answer([*said, (FAIL, "already on our lists", f"Its website is {moved['to']}, which belongs to an employer on our lists.")])
        if moved.get("proof") != "postal":
            why = moved.get("why") or "that site shows its name, but the list gives no address to compare"
            late = (re.search(r"could not be read \((.+)\)", why) or [""] * 2)[1]
            if late in TEMPORARY:
                return answer([*said, (LATER, late, f"Its website leads to {moved['to']}, which could not be read: {FAILED_WORDS[late]}.")])
            short = late if late in (failures.CERTIFICATE, "not safe") else "no website of its own" if "many organizations share" in why else (
                "leads on and on") if "once more" in why else "leads to another site"
            return answer([*said, (FAIL if "does not show the employer's name" in why else UNSURE, short, f"Its website leads to {moved['to']}: {why}.")], to=moved["to"])
        c, proof = {**c, "domain": moved["to"], "from": "moved"}, "postal"
        got, pages = _read(c)
        if not pages:
            return answer([*said, unread(c, got["problems"])])
    if c["domain"] in (seen.get("domains") or ()):
        return answer([*said, (FAIL, "already on our lists", f"Its website is {c['domain']}, which belongs to an employer on our lists.")])
    if (fault := safe(got["problems"], pages, c["domain"]))[0] != PASS:
        return answer([*said, fault])              # nothing of its pages is used
    first, what = got["pages"][0], "postal" if proof == "postal" else shown(c, pages)
    sent, to = elsewhere(pages, c["domain"], first)
    silent = sum(urlsplit(failures.split(p)[0]).path in ("", "/") for p in got["problems"]) > 1      # no home page with or without "www.", only a page behind it
    front = "" if silent else first
    texts = lines(html for url, html in pages.items() if url != front)
    titles = sum(map(new_sites.like_a_job, texts))
    proof = proof or ("postal" if what == "postal" else "list" if c["from"] == "list" else "")
    said += [website(c, proof), fault, arrives(c, pages, first, what), *([sent] if sent[0] != PASS else []), careers(got, pages, front, c), canada(c, entry, pages, texts),
             trade(c, entry, pages, got, titles)]
    host = (urlsplit(first).hostname or "").lower().removeprefix("www.")
    to = host if _family(host) != _family(c["domain"]) else to
    doubt = f"its website moved from {moved['from']} to {moved['to']}" if moved else "its website was found by its name, it is not on the list" if c["from"] == "name" else ""
    hint = got["platforms"][0]["platform"] if got["platforms"] else "own page" if got.get("careers_url") else ""
    return answer(said, proof=proof, careers=address(got.get("careers_url") or ""), jobs_hint=hint + (f", about {titles} job titles" if hint and titles else ""),
                  **({"moved": {"from": moved["from"], "to": moved["to"]}} if moved else {"domain": c["domain"]} if c["from"] == "name" else {}),
                  **({"to": to} if to else {}), **({"doubt": doubt} if doubt else {}))


def umbrella(domain) -> bool:
    """A government's address that many public bodies share: "x.ontario.ca" is not the Government of Ontario."""
    return any(domain == s.lstrip(".") or (s.startswith(".") and domain.endswith(s)) for s in PUBLIC_SECTOR)
