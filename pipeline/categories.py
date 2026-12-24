"""Which of the owner's three categories an employer belongs to: "public", "private" or "nonprofit" (docs/HANDOFF.md, "The
three categories"). Job Lens has a section for each.

Nothing has to be filled in for a new employer: the lists the chats look employers up from (discover/candidates*.json) say
what each one is. First come first served:
    1. "category" in the employer's own entry in sources.json, for one that is sorted wrongly;
    2. DECIDED below;
    3. the lists, by the employer's name, then by its website;
    4. its name or website, when that can only be a government's, a school's or the police's.
Anything else counts as private, and the build of the site names it (scripts/build_site.py).
"""
import json
import re
from pathlib import Path

from .trust import PUBLIC_SECTOR

CATEGORIES = ("public", "private", "nonprofit")
# Employers on no list, or on one that only says "company". Hospitals, universities and Crown corporations are public (the
# owner, 2026-12-22). Canadian Blood Services is public, Hydro One and Purolator are private (the owner, 2026-12-24).
DECIDED = {
    "public": """ATB Financial|Alberta Electric System Operator (AESO)|Alberta Investment Management|Calgary Board of Education|
        Canada Post|Covenant Health|Edmonton Catholic Schools|Edmonton Public Schools|ENMAX|EPCOR|Hydro-Québec|
        Ontario Power Generation|SaskPower|WCB Alberta|Alberta Health Services|Canadian Blood Services|
        CAMH (Centre for Addiction and Mental Health)|CFSEU-BC (Combined Forces Special Enforcement Unit)|
        Government of Canada (GC Jobs)|Toronto Hydro|Vancouver Police Department|Legislative Assembly of Alberta|AGLC""",
    "private": """Hydro One|Purolator|AECOM Canada|Bier Markt|East Side Mario's|Kelseys|Montana's|Nestlé Canada|Nutrien|
        Olive Garden Canada|Sandman Hotel Group|Teck Resources|The Burger's Priest|The Landing Group|
        Omterra (Siemens Energy)|Keewatin Air|Carson Air|Custom Helicopters|WesTower Communications|Rogers & Lantic Sugar|ML Arteka|
        Savaria (with Garaventa Lift)|Connecting Care (Points West Living)|Nors (Strongco)|Groupe Proxim""",
    "nonprofit": """Abiona Centre|Bissell Centre|Hamilton Child and Family Supports|Kindred|
        Sunbeam Community & Developmental Services|Vibrant Community Health|YMCA of Southwestern New Brunswick|YWCA BC|
        Right To Food|The Nature Trust of British Columbia""",
}
PUBLIC_NAME = re.compile(r"(?:city|town|township|village|county|district|municipality|region|regional municipality|government|"
                         r"municipal district|regional district|resort municipality) of |(?:ville|municipalité|gouvernement) d|"
                         r".*\b(?:police|county|school (?:board|division|district)|health authority|regional district|"
                         r"public library)\b", re.I)


def _plain(name) -> str:
    return re.sub(r"\W", "", str(name or "").casefold())


_DECIDED = {_plain(name): kind for kind, names in DECIDED.items() for name in names.split("|")}


def _kind(entry: dict, file: str) -> str:
    kind = entry.get("kind")
    if kind == "nonprofit" or not kind and "nonprofit" in file:
        return "nonprofit"
    return "private" if kind in ("private", "company") or not kind and "private" in file else "public"


def read_lists(root) -> tuple:
    """({name: category}, {website: category}) of the lists. The first list to name an employer counts."""
    names, sites = {}, {}
    for path in sorted((Path(root) / "discover").glob("candidates*.json")):
        try:
            entries = json.loads(path.read_text(encoding="utf-8")).get("candidates", [])
        except (OSError, ValueError, AttributeError):
            continue                       # a list that cannot be read must not stop the site
        for entry in entries:
            kind = _kind(entry, path.name)
            names.setdefault(_plain(entry.get("name")), kind)
            if entry.get("domain"):
                sites.setdefault(entry["domain"].lower(), kind)
    return names, sites


def category(source: dict, lists: tuple):
    """The category of an entry of sources.json, or None when nothing says what it is."""
    names, sites = lists
    name, site = str(source.get("company") or ""), str(source.get("official_domain") or "").lower()
    own = source.get("category")
    if own in CATEGORIES:
        return own
    found = _DECIDED.get(_plain(name)) or names.get(_plain(name)) or sites.get(site)
    if found:
        return found
    government = any(site.endswith(s) if s.startswith(".") else site == s or site.endswith("." + s) for s in PUBLIC_SECTOR)
    return "public" if government or PUBLIC_NAME.match(name) else None
