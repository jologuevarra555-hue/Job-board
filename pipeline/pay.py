"""The pay an English posting names in its text, for employers whose hiring system gives no pay of its own.

    pay(text)      "$58,000 to $72,000 a year", "$25.51 an hour", "Up to $90,000 a year", "$3,066 to $4,079 every two weeks",
                   or "" when the text names none we are sure about.
    shown(saved)   pay a hiring system gave without a dollar sign ("CAD 80000 to 95000 per year"), with it; "" for other words.

The board works both out when it is built (pipeline/board.py), so postings saved long ago get them too. French postings: french.py.

What counts: an amount, or two that belong together, that stands with words about pay ("Salary range:", "the wage for this position
is") or with its own unit ("$28 per hour"). Bonuses, premiums, allowances, benefits, budgets and sales never count, and neither does an
amount too small or too large for its unit. Without a unit, the size tells hours from years; in between, nothing is shown.
How it was checked: docs/PUBLIC.md, "Pay"."""
import re

# --- amounts ----------------------------------------------------------------------------------------------------
GAP = "[ \u00a0\u202f\u2009]"
NUMBER = (rf"(?:\d{{2,3}}\.(?:\d{{3}},\d\d|000)|[1-9]\d{{1,2}}{GAP}\d{{3}}(?:[.,]\d\d)?|\d{{1,3}}(?:,\s?\d{{3}})+(?:\.\d{{1,2}})?|\d+(?:\.\d{{1,4}})?)"
          r"(?![\d,]*\d)")                                                    # 80.000,00 | 63.000 | 70 000 | 58,000.00 | 25.51
CAD = r"(?:\s?(?:CAD|CDN|CAN|CA|C)\b\$?)?"
DOLLAR = r"(?:(?:CAD|CDN|CAN|CA|C|USD|US)\s?)?\${1,2}\s?"
UNITS = {
    "hour": r"[/\\]\s?(?:hr|hour|h)s?\b|(?:/\s*)?(?:per|an|each|by the)\s+(?:hour|hr)\b|hourly\b|p/h\b",
    "year": r"/\s?(?:yr|year|annum)\b|(?:per|a|each)\s+(?:year|annum|yr)\b|annually\b|annual\b|yearly\b|per\s+annual\b|p\.?a\.?(?=[\s,;.)]|$)",
    "two weeks": r"/\s?bi-?\s?week(?:ly)?\b|bi-?\s?weekly\b|(?:per|every)\s+(?:two|2)\s+weeks\b|per\s+bi-?weekly\b|per\s+pay\s+period\b",
    "month": r"/\s?month\b|(?:per|a|each)\s+month\b|monthly\b",
    "other": r"/\s?(?:week|wk|day|shift|mile|km|visit|class|course|session|piece|unit|call|load|night|sq)\w*|"
             r"(?:per|a|each|every)\s+(?:week|day|diem|shift|mile|kilomet\w+|km|visit|class|course|session|piece|unit|call|load|night|game|event|"
             r"person|employee|student|child|family|term|semester|square|credit|book|trip|treatment|service|high)\b|weekly\b|daily\b|cents?\b",
}
ASIDE = r"(?:\s?\([^()\d$]{0,30}\))?"                                          # "$119,768 (minimum) - $159,433"
UNIT = re.compile(rf"{ASIDE}\+?(?:[^\S\n]*|\s*(?=/|per\b|an?\s+(?:hour|year)\b))(?:(?:CAD|CDN|USD)\b)?[^\S\n]*[,(]?[^\S\n]*(?:(?:CAD|CDN|USD)\b)?[^\S\n]*"
                  r"(?:base\s+|gross\s+)?(?:"
                  + "|".join(rf"(?P<{name.replace(' ', '_')}>{words})" for name, words in UNITS.items()) + ")", re.I)
INNER = r"(?:\s*(?:/\s?(?:hr|hour|h|yr|year)\b|per\s+(?:hour|year|annum)|an\s+hour|a\s+year|hourly|annually))?"
TO = (r"(?:\s*(?:-|–|—|−|\bto(?:\s+(?:step|level|grade)\s*\d+\s*:)?|\bthrough\b|\buntil\b|\band\b|\bet\b|\band up to\b|\bup to\b|à)\s*"
      r"|(?:[^\d$.;]{0,6}\bmid(?:point)?\b[^\d$]{0,8}\$\s?[\d,.]*\d)?[^\d$.;]{0,45}?\b(?:max(?:imum|imale)?|top)\b[^\d$.;]{0,20}?)")
# the last line: "$79,640 with an annual step progression to a maximum of $101,845", "Min: $23.43 Mid: $26.72 Max: $29.48"


def _before(name: str) -> str:
    """"$70,000", "CAD $ 23.20", "$70k"."""
    return rf"{DOLLAR}(?P<{name}>{NUMBER})(?P<{name}k>\s?k\b)?"


def _after(name: str) -> str:
    """"70 000$", "92,795$"."""
    return rf"(?<![\d.,$])(?<!\$ )(?<!\d{GAP})(?P<{name}>{NUMBER})(?P<{name}k>)\s?\$"


RANGE = re.compile(rf"{_before('a')}{CAD}{INNER}{ASIDE}(?P<to>{TO})(?:{DOLLAR})?(?P<b>{NUMBER})(?P<bk>\s?k\b)?", re.I)
RANGE_AFTER = re.compile(rf"{_after('a')}{CAD}{INNER}(?P<to>{TO}){_after('b')}", re.I)
SINGLE = re.compile(_before("a") + CAD, re.I)
SINGLE_AFTER = re.compile(_after("a") + CAD, re.I)
MORE = re.compile(rf"{CAD}{ASIDE}\s*(?:-|–|—|\bto\b)\s*{DOLLAR}({NUMBER})", re.I)    # "... - $159,433 (midpoint) - $199,099 (maximum)"
STEPS = re.compile(rf"(?:\s*[,;/|]\s*(?:and\s+)?{DOLLAR}{NUMBER}){{2,}}", re.I)      # "$20.852, $21.449, $22.062": the steps of a pay scale
HALF_READ = re.compile(r"\d\s*(?:-|–|—|\bto\b)\s*$", re.I)                         # "$92,3000- $151,400": the first amount is a typing mistake
UP_TO = re.compile(r"\b(?:up to|as high as|maximum(?: of)?|max\.?)\W*$", re.I)
SHOWN = re.compile(rf"(?:CAD\s*)?({NUMBER})(?:\s*(?:-|–|to)\s*({NUMBER}))?(?:\s*(?:CAD\s*)?(?:/|per\s|(?=hourly|annual))\s*(hourly|hour|hr|h|year|yr|annum|annually))?", re.I)

# --- the words around them --------------------------------------------------------------------------------------
LABEL_AFTER = re.compile(r"[^\S\n]*(?:CAD[^\S\n]*)?(?:base\s+|annual\s+|starting\s+)?(?:salary|wage)\b", re.I)                      # "$25.35 base salary"
LABEL = re.compile(r"\bsalar(?:y|ies)\b|\bwages?\b|\bpay\b(?!\s*(?:equity|period|stub|cheque))|\bpaid\b|\bcompensation\b(?!\s+(?:board|claim))|"
                   r"\bremuneration\b|\b(?:hourly|annual|hiring|starting|base|job|market|current|target|posted)\s+(?:rate|range)s?\b|"
                   r"\brates?\s*(?:range|group)?\s*:|\brange\s+for\s+(?:this|the)\s+(?:role|position|job)\b|"
                   r"\brates?\s+of\s+pay\b|\bstipend\b|\bper\s+hour\b|\bearn(?:ings?)?\b", re.I)
HOURLY = re.compile(r"\bhourly\b|\bper hour\b|/\s?h(?:ou)?r\b", re.I)
YEARLY = re.compile(r"\bannual(?:ly|ized)?\b|\bper (?:year|annum)\b|\byearly\b", re.I)
TWO_WEEKLY = re.compile(r"\bbi-?\s?weekly\b", re.I)
AND_BENEFITS = re.compile(r"\s*(?:&|\band\b|\+|/|,)\s*(?:benefits?|incentives?|bonus(?:es)?|perks|rewards)\b", re.I)     # the heading "Pay & Benefits"
# An amount after these words is something else than the pay
NOT_PAY = re.compile(r"\bbonus|\bincentive|\breferr|\ballowance|\bpremiums?\b|\breimburs|\bRRSP|\bTFSA|\bbenefits?\b|\bcoverage|\bspending|\binsur|\bdonat|"
                     r"\brevenue|\bbudget|\bsales\b|\bfund(?:s|ed|ing|rais\w*)?\b|\binvest|\bdiscount|\bdifferentials?\b|\bscholar|\btuition|\bfees?\b|\bdeposit|"
                     r"\bgift|\bvalued?\b|\bworth\b|\bcontribut|\bsign(?:ing)?[- ]on\b|\bretention|\brelocation|\bcommissions?\b|\btips\b|\bOTE\b|\bon[- ]target\b|"
                     r"\bin lieu\b|\bsaving|\bsubsid|\bcredits?\b|\basset|\bcapital|\bloans?\b|\bdebt|\bcosts?(?:\s+(?:of|is|are|up to))?\W*$|\bcharge|\bfine\b|\bovertime|\bshift\b(?=[^.:]{0,12}$)|"
                     r"\bover\s*$|\bmore than\s*$|\bexceed|\bsuperannuation|\bboots?\b|\buniform|\bwellness|\bmeals?\b|\bper diem|\bincrease[sd]?\s+(?:of|by)\b|"
                     r"\badditional\b|\bextra\b|\bplus\s*$|\+\s*$|\b(?:training|production)\W*$", re.I)
AFTER_NOT_PAY = re.compile(r"[^\S\n]*(?:CAD[^\S\n]*)?(?:million|billion|M\b|MM\b|B\b|bn\b|above\b|more\b|less\b|(?:(?!(?:plus|and|with|or|per|an?|base|annually|hourly)\b)\w+[ -]){0,2}"
                           r"(?:bonus|premium|allowance|reimburse\w*|signing|sign-on|referral|gift|credit|coverage|differential|RRSP|in lieu|incentive|"
                           r"spending|discount|budget|deposit|fee))\b", re.I)
LIMITS = {"hour": (15, 250), "year": (25_000, 600_000), "two weeks": (1_000, 15_000), "month": (2_000, 40_000)}
SAID = {"hour": "an hour", "year": "a year", "two weeks": "every two weeks", "month": "a month"}
US = re.compile(r"\bUSD\b|\bUS\s?\$|\bU\.S\. dollars", re.I)
COUNTRY = re.compile(r"(?P<us>\bUnited States\b|\bUSD?\b|\bU\.S\.)|\bCanad|\bCAD?\b")       # which country the amounts below are for


def _value(text: str) -> float:
    if re.fullmatch(r"\d+\.(?:\d{3},\d\d|000)", text):                         # "80.000,00", "63.000"
        text = text.replace(".", "").replace(",", ".")
    text = re.sub(rf"(?<={GAP}\d{{3}}),(?=\d\d$)", ".", text)                  # "88 240,00"
    return float(re.sub(rf"[,\s]|{GAP}", "", text))


def _number(m, name) -> float:
    return _value(m[name]) * (1000 if m[name + "k"] else 1)


def _money(value: float) -> str:
    return f"${value:,.0f}" if value >= 1000 and value == int(value) else f"${value:,.2f}"


def _windows(text: str):
    """The parts of the text around its dollar signs. The rest of a long posting is not looked at."""
    parts = []
    for m in re.finditer(r"\$", text):
        start, end = max(0, m.start() - 90), min(len(text), m.start() + 90)
        if parts and start <= parts[-1][1]:
            parts[-1][1] = end
        else:
            parts.append([start, end])
    return parts


def _together(text: str, m, low: float, high: float) -> bool:
    if m["to"].strip().lower() in ("and", "et") and not re.search(
            r"\b(?:between|from|range\w*|of|is)\W*(?:\w+\W+){0,3}$", text[max(0, m.start() - 60):m.start()], re.I):
        return False
    return low <= high <= 4 * low


def _amounts(text: str):
    """(start, end, low, high or None) of each amount, two that belong together first; an amount is given once."""
    taken, windows = [], _windows(text)
    for pattern in (RANGE, RANGE_AFTER, SINGLE, SINGLE_AFTER):
        two = "b" in pattern.groupindex
        for m in (m for start, end in windows for m in pattern.finditer(text, start, end)):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            low, high, end = _number(m, "a"), _number(m, "b") if two else None, m.end()
            if two:
                if m["bk"] and not m["ak"] and low < 1000:                     # "$70 - 80k"
                    low *= 1000
                if not _together(text, m, low, high):
                    continue
                more = MORE.match(text, end)
                if more and high < _value(more[1]) <= 4 * low:
                    high, end = _value(more[1]), more.end()
            elif steps := STEPS.match(text, end):
                values = [low, *(_value(x) for x in re.findall(rf"\$\s?({NUMBER})", steps[0]))]
                if values == sorted(values) and values[-1] <= 4 * low:
                    high, end = values[-1], steps.end()
            taken.append((m.start(), end))
            yield m.start(), end, low, high if high != low else None


def _unit(text: str, end: int, line: str, low: float, top: float):
    """(unit, whether the text says it). None when neither the words nor the size tell."""
    if m := UNIT.match(text, end):
        name = m.lastgroup.replace("_", " ")
        return (None if name == "other" else name), True
    for unit, words in (("two weeks", TWO_WEEKLY), ("hour", HOURLY), ("year", YEARLY)):
        if words.search(line) and LIMITS[unit][0] <= low <= top <= LIMITS[unit][1]:
            return unit, True
    return next((u for u in ("hour", "year") if LIMITS[u][0] <= low <= top <= LIMITS[u][1]), None), False


def _heading(before: str) -> str:
    """The words an amount belongs to: what stands before it on its line, or with nothing there the heading above it. Remarks in
    brackets are left out, and so is a full sentence on the line above ("... or performance-based bonus opportunities.")."""
    lines = [x for x in before.split("\n") if len(x.strip(" \t•·-*|:")) > 1]
    if not lines or (lines[-1] != before.rpartition("\n")[2] and re.search(r"[.!?]\s*$", lines[-1])):
        return ""
    return re.sub(r"\([^()]*\)", " ", lines[-1])


def _something_else(clause: str) -> bool:
    """Whether the words before an amount say it is not the pay. Words in front of "salary" or "wage" belong to the job
    ("Sales Associate wage: $18"), so only those after it are looked at."""
    labels = list(LABEL.finditer(clause))
    rest = clause[labels[-1].end():] if labels else clause
    heading = AND_BENEFITS.match(rest) if labels else None
    return bool(NOT_PAY.search((rest[heading.end():] if heading else rest)[-60:]))


def pay(text: str) -> str:
    best = None
    for start, end, low, high in _amounts(text):
        top, before = high or low, text[max(0, start - 400):start]
        near = _heading(before)
        if (_something_else(re.split(r"[.;!?]\s", near)[-1]) or AFTER_NOT_PAY.match(text, end)
                or high is None and HALF_READ.search(before)):
            continue
        unit, stated = _unit(text, end, near, low, top)
        if not unit or not LIMITS[unit][0] <= low <= top <= LIMITS[unit][1]:
            continue
        label = bool(LABEL.search(near) or LABEL.search(before[-80:]) or LABEL_AFTER.match(text, end))
        if not label and not (stated and (high or unit == "hour")) and not (high and LABEL.search(before)):
            continue
        american = bool(US.search(text[max(0, start - 5):end + 12]))
        countries = list(COUNTRY.finditer(before))
        abroad = american or bool(countries and countries[-1]["us"]) and not re.search(r"\bCAD?\b", text[start:end + 5])
        rank = (american, abroad, not label, high is None, unit not in ("hour", "year"), not stated, start)
        if best is None or rank < best[0]:
            up_to = "Up to " if high is None and UP_TO.search(before) else ""
            best = rank, up_to, low, high, unit, " (US dollars)" if american else ""
    if not best:
        return ""
    _, up_to, low, high, unit, dollars = best
    amount = _money(low) if high is None else f"{_money(low)} to {_money(high)}"
    return f"{up_to}{amount} {SAID[unit]}{dollars}"


def shown(saved: str) -> str:
    m = SHOWN.fullmatch(saved.strip())
    if not m:
        return ""
    low, high = _value(m[1]), _value(m[2]) if m[2] else None
    if not any(least <= low <= (high or low) <= most for least, most in LIMITS.values()):
        return ""
    amount = _money(low) if high in (None, low) else f"{_money(low)} to {_money(high)}"
    return amount + (f" per {'hour' if m[3][0].lower() == 'h' else 'year'}" if m[3] else "")
