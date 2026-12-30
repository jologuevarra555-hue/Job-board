"""Which employers the owner shows: the choices made on the private dashboard ("Show or hide jobs", list of employers).

They are kept in the repository variable JF_EMPLOYER_CHOICES, which Publish site passes on as EMPLOYER_CHOICES:

    {"rest": "show", "except": ["acme", "@example.ca", "=cityofsomewhere"]}

"rest" is what happens to every employer that is not listed, those added later included; "except" are the employers that get the
opposite. An employer is written as its id in sources.json, or, while it is only planned, as the domain of its official site or
(without one) its name. So a choice made for a planned employer still holds on the day its jobs are collected.
The dashboard writes the same three forms (reports/public/employers.js).

Only what is published changes. Collection goes on, so a hidden employer is up to date when it is shown again.
"""
import hashlib
import json
import re
import unicodedata

ENTRY = re.compile(r"[a-z0-9][a-z0-9-]*|@[a-z0-9.-]+|=[a-z0-9]+")


def plain(name: str) -> str:
    """A name without accents, spaces and signs, as the dashboard writes it."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFD", name or "").lower())


def parse(text: str):
    """(rest, except) from the variable; nothing set shows everybody. Raises ValueError when it cannot be read: guessing could show an
    employer that said no."""
    if not text.strip():
        return "show", frozenset()
    saved = json.loads(text)
    if not isinstance(saved, dict) or saved.get("rest") not in ("show", "hide") or not isinstance(saved.get("except"), list) \
            or not all(isinstance(e, str) and ENTRY.fullmatch(e) for e in saved["except"]):
        raise ValueError("not a list of employer choices")
    return saved["rest"], frozenset(saved["except"])


def shown_ids(sources: list, choices) -> set:
    """The ids of the sources visitors may see. An employer with more than one job site is one employer: a choice counts for all of them."""
    rest, others = choices
    named = set()
    for s in sources:
        domain, name = re.sub(r"^www\.", "", (s.get("official_domain") or "").lower()), plain(s.get("company"))
        if {s["id"], "@" + domain, "=" + name} & others:
            named |= {s["id"], "=" + name if name else ""}
    return {s["id"] for s in sources if (rest == "show") != bool({s["id"], "=" + plain(s.get("company"))} & named)}


def only_shown(board: dict, sources: list, choices) -> dict:
    """A copy of the board (pipeline/board.py) without the jobs, names and towns of the employers the owner hides."""
    known = {s["id"]: s for s in sources}
    others = [{"id": s["id"], "company": s["name"]} for s in board["sources"] if s["id"] not in known]
    ids = shown_ids(sources + others, choices) & {s["id"] for s in board["sources"]}
    if len(ids) == len(board["sources"]):
        return board
    jobs = [j for j in board["jobs"] if j["source"] in ids]
    places = {p for j in jobs for p in j["places"]}
    out = {**board, "jobs": jobs, "count": len(jobs), "with_text": sum(1 for j in jobs if j["description"]),
           "sources": [s for s in board["sources"] if s["id"] in ids], "unsorted": [s for s in board["unsorted"] if s in ids],
           "locations": [p for p in board["locations"] if p in places]}
    if not jobs:                      # the page then says that postings are hidden for now, not that there are none
        out["paused"] = True
    return out


def fingerprint(text: str) -> str:
    """Published with the site, so the dashboard can tell whether visitors see the latest choices yet."""
    return hashlib.sha256(text.strip().encode()).hexdigest()
