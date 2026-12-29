"""Field extraction from posting text: plain pattern matching. No AI, no network.

Rule: a field is filled only when the text actually says it. Otherwise it stays None,
so nothing is ever guessed. Each filled field also records HOW it was found
("label" = a 'SALARY:' style line, "pattern" = found by shape, "prose" = found in a sentence)."""
import re
from datetime import date

# Labels we use. Anything else written as "ALL CAPS:" is still recognised as a label, but only as a
# boundary, so an unknown label (DURATION, SHIFT, ...) can never leak into the field before it.
KNOWN_NAMES = (r"COMP(?:ETITION)?\.?\s*END\s*DATE|(?<!INTERNAL\s)CLOSING\s*DATE|(?:(?:INTERNAL|EXTERNAL)\s+)?COMPETITION|TITLE|CLASSIFICATION|DEPARTMENT|"
               r"DIVISION|SECTION|STATUS|HOURS\s+OF\s+WORK|SALARY|LOCATION|DURATION")
# "Internal Closing Date" (Baycrest) is the last day for the employer's own staff, not for the public, so it is not read as the closing date.
# A label may follow a letter only when it starts with a capital ("...AnalystCOMPETITION:"), which is how
# some extractors run lines together. "Relocation:" or "Subtitle:" therefore do not count as labels.
_START = r"(?:(?<![A-Za-z])|(?<=[a-z])(?=[A-Z]))"
KNOWN_RE = re.compile(_START + rf"(?i:({KNOWN_NAMES}))\s*:\s*")
OTHER_RE = re.compile(_START + r"([A-Z][A-Z0-9 .&/'\u2019()\n-]{2,60}?)\s*:\s*")
HEADER_WINDOW = 6000   # labelled fields live at the top of a posting
MAX_VALUE = 200


def _collapse(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" \t\r\n;,")


def norm_key(raw: str) -> str:
    k = re.sub(r"[\s.]+", " ", raw.upper()).strip(" :")
    k = re.sub(r"^(?:INTERNAL|EXTERNAL) (?=COMPETITION$)", "", k)      # Frontenac: "Internal Competition: FMT-26-139"
    return "COMP END DATE" if re.fullmatch(r"COMP(?:ETITION)? END DATE", k) else k


def scan_labels(text: str) -> list:
    """Every 'LABEL: value' in the header area, in order: [{'key', 'known', 'value'}].
    Works when each label is on its own line, when lines wrap, and when the extraction ran several
    labels together on one line. A value ends where the next label of ANY kind starts."""
    head = text[:HEADER_WINDOW]
    marks = [(m.start(), m.end(), norm_key(m.group(1)), True) for m in KNOWN_RE.finditer(head)]
    for m in OTHER_RE.finditer(head):
        if any(m.start() < ke and ks < m.end() for ks, ke, _, _ in marks):
            continue                       # that span is already a known label
        key = norm_key(m.group(1))
        if sum(c.isalpha() for c in key) >= 3:
            marks.append((m.start(), m.end(), key, False))
    marks.sort()
    out = []
    for i, (_, label_end, key, known) in enumerate(marks):
        stop = marks[i + 1][0] if i + 1 < len(marks) else len(head)
        value = head[label_end:stop]
        blank = re.search(r"\n[ \t]*\n", value)
        if blank:
            value = value[:blank.start()]
        if len(value) > MAX_VALUE:
            value = value.split("\n")[0][:MAX_VALUE]
        out.append({"key": key, "known": known, "value": _collapse(value)})
    return out


def read_labels(text: str) -> dict:
    """The first non-empty value of each KNOWN label."""
    out = {}
    for item in scan_labels(text):
        if item["known"] and item["value"] and item["key"] not in out:
            out[item["key"]] = item["value"]
    return out


# ------------------------------------------------------------------ dates
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december"]
_MON = (r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
        r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
RE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
RE_MDY = re.compile(rf"\b{_MON}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
RE_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MON}\.?,?\s+(\d{{4}})\b", re.I)
RE_NO_YEAR = re.compile(rf"\b{_MON}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*,?\s*\d{{4}})", re.I)


def _month(name: str) -> int:
    return next(i for i, m in enumerate(_MONTHS, 1) if m.startswith(name[:3].lower()))


def find_date(s: str):
    """(iso_date, matched_text). A date with no year gives (None, text): the year is never guessed."""
    for rx, order in ((RE_ISO, "ymd"), (RE_MDY, "mdy"), (RE_DMY, "dmy")):
        for m in rx.finditer(s):
            try:
                if order == "ymd":
                    d = date(int(m[1]), int(m[2]), int(m[3]))
                elif order == "mdy":
                    d = date(int(m[3]), _month(m[1]), int(m[2]))
                else:
                    d = date(int(m[3]), _month(m[2]), int(m[1]))
            except ValueError:
                continue
            return d.isoformat(), m.group(0)
    m = RE_NO_YEAR.search(s)
    return (None, m.group(0)) if m else (None, None)


CLOSE_LABELS = ("COMP END DATE", "CLOSING DATE")
CLOSE_WORDS = re.compile(r"((?<!internal\s)closing\s+(?:date|on)|posting\s+closes?|closes?(?:\s+on)?|(?<!internal\s)deadline|no\s+later\s+than|"
                         r"received\s+by|submit[^\n]{0,100}?\bby\b)", re.I)
OPEN_RE = re.compile(r"(open\s+until\s+filled|until\s+filled|continuous(?:ly)?\s+(?:posting|recruitment))", re.I)
# right after "Closing date:", so that a later date (the first interviews, the end of a contract) is not taken for the deadline
FILLED = re.compile(r"[\s:*\-–—.|]*((?:(?:remains?\s+)?open\s+)?until\s+(?:(?:the\s+)?(?:position|role|vacancy|posting)\s+(?:is|has\s+been)\s+)?"
                    r"(?:filled|a\s+suitable\s+candidate(?:\s+is\s+found)?))", re.I)


# French deadlines. The day must have its year. "Au plus tard le", "avant le" and "jusqu'au" also stand before the first day of work or the end of
# a contract, so they count only in a sentence that asks for the application.
_MOIS = ("janvier", "f[ée]vrier", "mars", "avril", "mai", "juin", "juillet", "ao[ûu]t", "septembre", "octobre", "novembre", "d[ée]cembre")
_JOUR = rf"(?:(?:lun|mar|mercre|jeu|vendre|same)di\s+|dimanche\s+)?(\d{{1,2}})(?:\s?er)?\s+({'|'.join(_MOIS)})\.?,?\s+(20\d\d)\b"
_SAME = r"(?:(?!\n\s*\n|[.!?;]\s+(?:[A-ZÀ-Ý]|$)|(?i:\b(?:dur[ée]e|contrat|mandat|entr[ée]e\s+en)\b))[\s\S])"
FR_CLOSE = re.compile(
    rf"(?i:\bdate\s+(?:limite|de\s+fermeture|de\s+cl[ôo]ture)\b(?!\s+(?:d['’]inscription|de\s+remise|de\s+livraison|du\s+(?:contrat|mandat|projet))))"
    rf"{_SAME}{{0,120}}?(?i:{_JOUR})"
    rf"|(?i:\b(?:postul\w+|candidatures?|curriculum|c\.?\s?v\.?|cv|dossiers?|int[ée]ress[ée]\S*))(?!\w){_SAME}{{0,260}}?"
    rf"(?i:\b(?:au\s+plus\s+tard|avant|jusqu['’]au|d['’]ici)\s+(?:le\s+)?{_JOUR})")


def french_closing(text: str):
    """(iso_date, text as written) of the last day to apply in a French posting, or (None, None)."""
    for m in FR_CLOSE.finditer(text):
        first = 1 if m[1] else 4
        day, month, year = m.group(first, first + 1, first + 2)
        try:
            iso = date(int(year), next(i for i, x in enumerate(_MOIS, 1) if re.fullmatch(x, month, re.I)), int(day)).isoformat()
        except ValueError:
            continue
        return iso, _collapse(text[m.start(first):m.end()])
    return None, None


def extract_closing(text: str, labels: dict):
    """Returns (iso_date or None, text as written or None, method or None)."""
    for key in CLOSE_LABELS:
        v = labels.get(key)
        if v:
            if filled := FILLED.match(v):
                return None, _collapse(filled.group(1)).capitalize(), "label"
            iso, raw = find_date(v)
            if iso:
                return iso, raw, "label"
            if OPEN_RE.search(v):
                return None, _collapse(OPEN_RE.search(v).group(0)).capitalize(), "label"
            return None, raw or v[:60], "label"
    year_less = None
    for m in CLOSE_WORDS.finditer(text):
        after = text[m.end(): m.end() + 140]
        if filled := FILLED.match(after):
            return None, _collapse(filled.group(1)).capitalize(), "prose"
        iso, raw = find_date(after)
        if iso:
            return iso, raw, "prose"
        year_less = year_less or raw
    iso, raw = french_closing(text)
    if iso:
        return iso, raw, "prose"
    m = OPEN_RE.search(text)
    if m:
        return None, _collapse(m.group(0)).capitalize(), "prose"
    if year_less:
        return None, year_less, "prose"
    return None, None, None


# ------------------------------------------------------------------ pay, email, id
PAY_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d{2})?(?:\s*(?:-|–|—|to)\s*\$?\s?\d[\d,]*(?:\.\d{2})?)?\s*"
                    r"(?:per\s+(?:hour|year|annum|month|week)|/\s*(?:hr|hour|yr|year|month)|hourly|annually|a\s+year|an\s+hour)",
                    re.I)


def _is_pay(line: str) -> bool:
    """A line whose only amounts are yearly ones under $5,000 is a benefit ("$2,000 annually in mental health services",
    "Bilingualism Bonus of $800 per year"), not what the job pays."""
    hits = [m.group(0) for m in PAY_RE.finditer(line)]
    if any(not re.search(r"year|annum|annual|/\s*yr", h, re.I) for h in hits):
        return True
    return bool(hits) and max(float(n.replace(",", "")) for n in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)", line)) >= 5000


def extract_salary(text: str, labels: dict):
    v = labels.get("SALARY")
    if v:
        return v, "label"
    lines = [_collapse(l) for l in text.splitlines() if l.strip()]
    found, i = [], 0
    while i < len(lines):
        one = lines[i]
        two = one + " " + lines[i + 1] if i + 1 < len(lines) else None
        if len(one) <= 160 and _is_pay(one):
            hit, step = one, 1
        elif two and "$" in one and len(two) <= 200 and _is_pay(two):   # "$40.34 to" / "$47.62 per hour"
            hit, step = two, 2
        else:
            i += 1
            continue
        if hit not in found:
            found.append(hit)
        i += step
    return ("; ".join(found[:3]), "pattern") if found else (None, None)


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def extract_email(text: str):
    found = []
    for line in text.splitlines():
        likely = bool(re.search(r"apply|submit|resume|application|e-?mail", line, re.I))
        for e in EMAIL_RE.findall(line):
            found.append((e.lower().rstrip("."), likely))
    pool = [e for e, likely in found if likely] or [e for e, _ in found]
    return pool[0] if pool else None


def extract_job_id(labels: dict):
    v = labels.get("COMPETITION")
    if not v:
        return None
    v = re.sub(r"\s*-\s*", "-", v.strip().lstrip("#").strip())
    m = re.match(r"[A-Za-z0-9][A-Za-z0-9-]*", v)
    return m.group(0) if m and re.search(r"\d", m.group(0)) and len(m.group(0)) >= 3 else None


# ------------------------------------------------------------------ everything together
def extract_fields(text):
    """Returns (fields, by). `fields` always has every key (None when not stated)."""
    text = text or ""
    labels = read_labels(text) if text else {}
    salary, salary_by = extract_salary(text, labels)
    close_iso, close_text, close_by = extract_closing(text, labels)
    job_id = extract_job_id(labels)
    email = extract_email(text)
    fields = {
        "source_job_id": job_id,
        "employment_status": labels.get("STATUS"),
        "division": labels.get("DIVISION"),
        "unit": labels.get("SECTION"),
        "document_location": labels.get("LOCATION"),
        "salary_text": salary,
        "closing_date": close_iso,
        "closing_date_text": close_text,
        "application_email": email,
    }
    by = {}
    for k in ("source_job_id", "employment_status", "division", "unit", "document_location"):
        if fields[k]:
            by[k] = "label"
    if salary:
        by["salary_text"] = salary_by
    if close_text or close_iso:
        by["closing_date"] = close_by
    if email:
        by["application_email"] = "pattern"
    return fields, by


_LABELISH = re.compile(r"\b[A-Z][A-Z ]{3,}:")


def check_fields(fields: dict) -> list:
    """Names of extracted fields whose value looks wrong: very long, or containing another 'LABEL:'.
    These are reported as warnings so a human looks at them; nothing is changed or guessed."""
    bad = []
    for k in ("source_job_id", "employment_status", "division", "unit", "salary_text"):
        v = fields.get(k)
        if v and (len(v) > 120 or _LABELISH.search(v)):
            bad.append(k)
    return bad
