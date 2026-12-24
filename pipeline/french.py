"""French postings on the job board: which postings are in French, and the pay they name.

    language(title, text)    "fr" when a reader needs French for this posting; "both" when it is in English with a French
                             version or some French lines next to it; "" for all others.
    pay(text)                the pay a French posting names ("37,50 à 76,43 $/h"), in the board's own form
                             ("$37.50 to $76.43 an hour"), or "" when it names none we are sure about.

The board reads both when it is built (pipeline/board.py), so postings saved long ago get them too.
"""
import re

# --- language ---------------------------------------------------------------------------------------------------
FR = frozenset("le la les des du de et en un une pour dans sur avec par est sont que qui nous vous votre vos notre nos "
               "au aux ce cette ces être plus ou à afin ainsi selon leur leurs".split())
EN = frozenset("the of and to in a an for with on is are that who we you your our this these be more or as by at will "
               "from their have".split())
MAYBE = re.compile(r"\b(?:nous|vous|votre|pour|dans|avec|les|des)\b", re.I)      # cheap first look: most postings are English
SENTENCES = re.compile(r"\n+|(?<=[.;!?]) ")
WORD = re.compile(r"[a-zà-ÿœ]+")

TITLE_FR = re.compile(
    r"\b(?:de|du|des|et|au|aux|en|pour|le|la|les|sur|à|avec)\b|\b[dl]['’]|\((?:ne|trice|ère|euse|ve|e)\)|[·.](?:e|ne|trice|ère|euse)\b|"
    r"\b(?:adjoint|agent|analyste|associé|caissi|chargé|chef|commis|conseill|coordonnat|cuisini|direct(?:eur|rice)|expert(?:e)? en|"
    r"gérant|gestionnaire|infirmi|ingénieu|intégrat|journali|magasini|mécanicien|opérat|planificat|préposé|rédact|représentant|"
    r"souscript|spécialiste|stagiaire|superviseu|technicien|vendeu)", re.I)
TITLE_EN = re.compile(
    r"\b(?:the|of|and|for|with|to|advisor|associate|clerk|coordinator|driver|engineer|expert, |full[- ]time|inspector|instructor|"
    r"integrator|lead|manager|nurse|officer|operator|owner|part[- ]time|planner|professional|repost|representative|sales|scientist|"
    r"senior|specialist|student|supervisor|teacher|team|technician|technologist|trainee|underwriter|worker|writer)\b", re.I)


def french_share(text: str) -> tuple:
    """(share of the running text that is French, how many words of running text were counted). Lines and sentences
    are judged one by one; one without small words such as "de" or "the" (a list of skills, an address) does not count."""
    fr = en = 0
    for line in SENTENCES.split(text):
        words = WORD.findall(line.lower())
        f, e = sum(w in FR for w in words), sum(w in EN for w in words)
        if f + e < 2:
            continue
        if f >= 2 * e:
            fr += len(words)
        elif e >= 2 * f:
            en += len(words)
    return (fr / (fr + en) if fr + en else 0.0), fr + en


def french_title(title: str) -> bool:
    return bool(TITLE_FR.search(title)) and not TITLE_EN.search(title)


def language(title: str, text: str) -> str:
    if len(text) > 400 and not MAYBE.search(text):
        return ""
    share, words = french_share(text)
    if words >= 25 and (share >= 0.8 or (share >= 0.3 and french_title(title))):    # also a French job under an English introduction
        return "fr"
    if words >= 25:
        return "both" if share * words >= 8 else ""
    return "fr" if french_title(title) else ""


# --- pay --------------------------------------------------------------------------------------------------------
SPACE = "[ \u00a0\u202f\u2009]"
NUMBER = rf"(?<![\d.,])(?:\d{{1,3}}(?:(?:{SPACE}|[,'’])\d{{3}})+(?:[.,]\d{{1,2}})?|\d+(?:{SPACE}?[.,]\d{{1,4}})?)(?!\d)"
HOUR = r"\s*(?:/|\(?\bper\b|\(?\bpar\b|\(?\bde\b)?\s*(?:l\s*['’¿])?\s*(?:heures?\b|hour\b|hre?s?\b|h\b)"
YEAR = r"\s*(?:/|\(?\bper\b|\(?\bpar\b)\s*(?:ann[ée]e\b|an\b|year\b)|\s*/?\(?annuel(?:lement)?\b"
UNIT = rf"(?P<hour>{HOUR})|(?P<year>{YEAR})"
OTHER_UNIT = re.compile(r"\s*(?:/|par|de|la|chaque|aux)?\s*(?:la\s+)?(?:semaines?|jours?|mois|km|kilom|nuits?|quarts?|pieds?|personnes?|appels?)\b", re.I)
DOLLAR = rf"{SPACE}?\$(?:{SPACE}?CAD?\b)?"
TO = rf"{SPACE}*(?:à|et|a|-|–|—|jusqu['’]à|et où le maximum est de){SPACE}*"
RANGE = re.compile(rf"(?P<a>{NUMBER})(?:{DOLLAR}(?:{HOUR}|{YEAR})?)?{TO}\$?{SPACE}?(?P<b>{NUMBER}){DOLLAR}(?:{UNIT})?", re.I)
FIRST = rf"(?:CAD?{SPACE}?)?\${{1,2}}{SPACE}?"
DOLLAR_FIRST = re.compile(rf"{FIRST}(?P<a>{NUMBER})(?:{SPACE}?CAD?\b)?(?:{HOUR}|{YEAR})?{SPACE}*(?:to|and|à|et|a|-|–|—){SPACE}*{FIRST}(?P<b>{NUMBER})(?:{UNIT})?", re.I)
SINGLE = re.compile(rf"(?P<a>{NUMBER}){DOLLAR}(?:{UNIT})?", re.I)
SINGLE_FIRST = re.compile(rf"{FIRST}(?P<a>{NUMBER})(?!{SPACE}?\$)(?:{UNIT})?", re.I)
LABEL = re.compile(r"salaire|salarial|rémunération|taux horaire|taux de base|échelle|traitement (?:annuel|salarial)|traitement\s*:|minimum annuel|groupe de traitement|compensation|\bpaie\b|"
                   r"\bpay\b|salary|\bwage", re.I)
# A $ amount that is something else: a bonus, a referral, an allowance, a purchase, a turnover.
NOT_PAY = re.compile(r"\bprimes?\b|\bboni|bonus|référencement|recommandation|allocation|rembours|\brabais|crédit|bourse|assurance|"
                     r"cotis|\bREER\b|ventes?\b|chiffre d|budget|supplément|majoration|don de|montant forfaitaire|jusqu['’]à\s*$", re.I)
NOT_AMOUNT = re.compile(r"\s*(?:M|G|k|millions?|milliards?|de (?:prime|bonus|rabais|plus))\b|\s*,\s*\$", re.I)
STEPS = re.compile(r"\$\s?[\d.,]+,\s*$")                                       # "$42.98, $44.48, $45.99": one step of a pay scale
LIMITS = {"hour": (15, 250), "year": (25_000, 600_000)}


def _number(text: str) -> float:
    text = re.sub(rf"{SPACE}|['’]", "", text)
    if m := re.fullmatch(r"(\d{1,3}(?:,\d{3})+)(?:[.,](\d{1,2}))?", text):       # 58,000 or 54,800.00
        return float(m[1].replace(",", "") + "." + (m[2] or "0"))
    return float(text.replace(",", "."))


def _money(value: float) -> str:
    return f"${value:,.0f}" if value >= 1000 and value == int(value) else f"${value:,.2f}"


def _amounts(text: str):
    """Every amount or range of amounts, as (match, low, high or None). A number that cannot belong to the range ("Classe 6 – 50 036 $ à
    76 979 $") is passed over and the search goes on after it."""
    for pattern in (RANGE, DOLLAR_FIRST, SINGLE, SINGLE_FIRST):
        at = 0
        while m := pattern.search(text, at):
            low, high = _number(m["a"]), _number(m["b"]) if "b" in pattern.groupindex else None
            if high is not None and not low <= high <= 4 * low:
                at = m.start("b")
                continue
            at = m.end()
            yield m, low, high


def pay(text: str) -> str:
    best = None
    for m, low, high in _amounts(text):
        before, after = text[max(0, m.start() - 90):m.start()], text[m.end():m.end() + 30]
        unit = "hour" if m["hour"] else "year" if m["year"] else None
        stated, label = bool(unit), bool(LABEL.search(before))
        if NOT_PAY.search(before[-45:].rpartition("\n")[2]) or NOT_AMOUNT.match(after) or STEPS.search(before) or not unit and OTHER_UNIT.match(after):
            continue
        top = high or low
        if not unit and label:
            unit = next((u for u, (least, most) in LIMITS.items() if least <= low <= top <= most), None)
        if not unit or not LIMITS[unit][0] <= low <= top <= LIMITS[unit][1] or (high is None and not (label or m["hour"])):
            continue
        rank = (high is None, not stated, not label, m.start())     # a range with its unit near the word "salaire" is best
        if best is None or rank < best[0]:
            best = rank, low, high, unit
    if not best:
        return ""
    _, low, high, unit = best
    amount = _money(low) if high in (None, low) else f"{_money(low)} to {_money(high)}"
    return f"{amount} {'an hour' if unit == 'hour' else 'a year'}"
