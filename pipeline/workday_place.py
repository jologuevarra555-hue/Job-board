"""The town in a Workday job's own address, for a job whose page is not read yet.

Workday lists often say no place at all, or only "2 Locations"; the job page names them, but Workday answers slowly, so hundreds
of jobs wait for it. Their address says where the first one is: "/job/Toronto-Ontario/Analyst_R1", "/job/CAN-Ontario-Waterloo-
500-King-Street-North/...", "/job/Toronto-40-King-St-W-Corp/...". pipeline/locations.py asks here only when nothing else names a
town. The address must name a Canadian province, or start with a city that cannot be mistaken; "/job/Houston-1301-Fannin/" stays unknown."""
import re
from urllib.parse import unquote

from .locations import resolve

PROVINCES = {"Ontario": "ON", "Quebec": "QC", "British Columbia": "BC", "Alberta": "AB", "Manitoba": "MB", "Saskatchewan": "SK",
             "Nova Scotia": "NS", "New Brunswick": "NB", "Newfoundland and Labrador": "NL", "Newfoundland": "NL", "Prince Edward Island": "PE",
             "Yukon": "YT", "Northwest Territories": "NT", "Nunavut": "NU"}
CITIES = ("Toronto", "Mississauga", "Markham", "Brampton", "Ottawa", "Montreal", "Vancouver", "Burnaby", "Calgary", "Edmonton", "Winnipeg",
          "Regina", "Saskatoon", "Quebec City", "Levis")
ABROAD = re.compile(r"\b(?:United|USA?|UK|GB|WA|Washington|IL|Illinois|KY|Kentucky)\b")
LOST = {"Montral": "Montreal", "Qubec": "Quebec", "Lvis": "Levis", "Trois Rivires": "Trois Rivieres"}      # Workday leaves accented letters out
_NAMES = "|".join([*PROVINCES, *PROVINCES.values()])


def _town(name: str, province: str):
    code = PROVINCES.get(province, province)
    found = resolve("", f"{name}, {code}", "")[0]
    return f"{found[code][0]}, {code}" if list(found) == [code] and len(found[code]) == 1 else None


def place(url: str):
    """"Toronto, ON", or None when the address does not name a Canadian town for certain."""
    m = re.search(r"/job/([^/]+)/[^/]+/?$", url or "")
    words = re.sub(r"[-_,\s]+", " ", unquote(m[1])).strip() if m else ""
    for lost, name in LOST.items():
        words = re.sub(rf"\b{lost}\b", name, words)
    if not words or ABROAD.search(words):
        return None
    words = re.sub(r"^(?:Canada|CAN|CA) | (?:Canada|CAN|CA)$", "", words)
    if m := re.match(rf"(.+?) ({_NAMES})$", words):                    # "ParaMed Cornwall Ontario": the town is what stands last
        name = m[1].split()
        return next(filter(None, (_town(" ".join(name[i:]), m[2]) for i in range(len(name)))), None)
    if m := re.match(rf"({_NAMES}) ([^\d]+?)(?: \d.*)?$", words):       # "Ontario Waterloo 500 King Street North"
        return _town(m[2], m[1])
    if m := re.match(rf"({'|'.join(CITIES)})\b(?! [A-Z]{{2}}\b)", words):
        found = resolve("", m[1], "")[0]
        return "; ".join(f"{towns[0]}, {code}" for code, towns in found.items()) or None
    return None
