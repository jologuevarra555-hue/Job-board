"""Scam and spam checks (owner's request, 2026-12-15: "make sure it's not a scam or spam site").

Two layers:

1. The site. Every source in sources.json is a real employer added by hand, starting from the employer's official
   website (scripts/find_sites.py never searches the web, so look-alike sites can't get in). check_source() makes sure
   its address is https and on the employer's own domain ("official_domain" in sources.json, else the address's own
   domain) or on a known hiring system (Workday, Taleo, SuccessFactors, ...).

2. Each job. check_job() looks at the job's links and text:
   * hide: a link that leaves the employer's site for an unknown address, or the classic signs of a job scam
     (asks the applicant for money, gift cards or cryptocurrency, says to reply on Telegram / WhatsApp / Signal,
     sends a cheque to deposit, hires without an interview, wants a SIN or bank details with the application, moves money
     through the applicant's bank account, has parcels sent on from home, pays for likes), or text written to steer an AI (pipeline/injection.py).
   * warn: weaker signs (a free e-mail address such as Gmail for applications, "earn $500 a day" style pay, a shortened
     link to apply, an address that only looks like the employer's).
   Hidden jobs are left out of the board and listed in the run summary; warned jobs show "Check before applying".

A source with "links_vetted_by_source": true (GC Jobs: the Government of Canada's own board, which links to Crown
corporations and agencies) may link anywhere; its text is still checked."""
import re
from urllib.parse import urlsplit

from . import injection

HIRING_SYSTEMS = (   # domains of hiring systems employers use for their own job postings
    "myworkdayjobs.com", "myworkdaysite.com", "taleo.net", "successfactors.com", "successfactors.eu", "sapsf.com",
    "sapsf.eu", "oraclecloud.com", "icims.com", "njoyn.com", "dayforcehcm.com", "governmentjobs.com", "ultipro.com",
    "ultipro.ca", "smartrecruiters.com", "smrtr.io", "greenhouse.io", "lever.co", "ashbyhq.com", "bamboohr.com",
    "workable.com", "applytojob.com", "adp.com", "applytoeducation.com", "csod.com", "pageuppeople.com",
    "brassring.com", "jobvite.com", "peopleadmin.com", "peopleadmin.ca", "recruitee.com", "startdate.ca",
    "phenompeople.com", "myavanti.ca", "jobs.gem.com",
)
PUBLIC_SECTOR = (".gc.ca", "canada.ca", ".gov.ab.ca", "alberta.ca", ".gov.bc.ca", ".gov.on.ca", "ontario.ca",
                 ".gouv.qc.ca", ".gov.sk.ca", ".gov.mb.ca", ".gov.ns.ca", ".gnb.ca", ".gov.nl.ca", ".gov.pe.ca")
FREE_MAIL = re.compile(r"[\w.+-]@(?:gmail|googlemail|hotmail|outlook|live|yahoo|ymail|aol|icloud|proton(?:mail)?|"
                       r"gmx|mail)\.[a-z.]+", re.I)
SCAM = [   # (reason shown, pattern) -> the job is hidden. Worded about the applicant, so a job ABOUT fraud, payments or
           # registration fees the employer covers is not caught (checked against every saved job, 2026-12-15).
    ("asks applicants to pay", r"\b(?:you|applicants?|candidates?)\b[^.]{0,40}\b(?:must|will need to|are required to|"
                               r"need to|have to)\b[^.]{0,20}\b(?:pay|purchase|buy)\s+(?:a |an |the |your )?(?:\$|fee|deposit|for (?:your )?"
                               r"(?:training|equipment|starter|kit|certification|background check|uniform|software))|\b(?:application|processing|"
                               r"onboarding|training) fee (?:of|is)\s*\$|\bstarter kit\b"),
    ("asks for gift cards or cryptocurrency", r"\b(?:pay|purchase|buy|send)\b[^.]{0,40}\b(?:gift ?cards?|bitcoin|"
                                              r"crypto ?currenc\w*|usdt)\b"),
    ("contact only by chat app", r"\b(?:contact|message|text|reach|apply|chat)\b[^.]{0,40}\b(?:on|via|through|by|at)\s+"
                                 r"(?:telegram|whats ?app|signal|wechat)\b"),
    ("cheque to deposit", r"\bwe will (?:send|mail|courier) you a (?:cheque|check)\b|\bdeposit the (?:cheque|check)\b"),
    ("no interview", r"\bno interviews? (?:required|needed)\b|\bhired without (?:an )?interview\b"),
]
WARN = [
    ("pay that sounds too good", r"\bearn (?:up to )?\$\s?\d[\d,]*\s*(?:\+\s*)?(?:per|a|/)\s*(?:day|week)\b|"
                                 r"\bunlimited (?:earning|income)\b|\bbe your own boss\b"),
]
# More hide signs (owner's request, 2026-12-27), in English and French. They are matched on injection._plain() text, so letters that only
# look ordinary do not get past. A sentence that warns about scams ("we will never ask you for ...") does not count: see _said().
# The words come first: without one of them the slower pattern is not tried.
_PRIVATE = (r"(?:social insurance number|sin (?:number|card)|bank(?:ing)? (?:account )?(?:login|password|details|information|number)|"
            r"(?:credit|debit) card (?:number|details|information)|num[eé]ro d.assurance sociale|(?:coordonn[eé]es|renseignements|informations) bancaires)")
_APPLYING = r"(?:to apply|(?:with|in|and) your (?:application|resume|cv|cover letter)|when applying|before (?:the|your) interview|pour postuler|avec votre (?:cv|candidature))"
_CHAT = r"(?:telegram|whats ?app|wechat|signal)"
_PARCELS = r"(?:packages|parcels|colis)"
_HOME = r"(?:(?:at|from|to) (?:your )?(?:own )?home|home address|chez vous|[àa] (?:votre )?domicile|de la maison)"
MORE_SCAM = [(reason, words, re.compile(pattern)) for reason, words, pattern in (
    ("asks for a SIN or bank details with the application", ("social insurance", "sin number", "sin card", "bank", "card", "assurance sociale"),
     rf"\b(?:send|provide|include|submit|e-?mail|text|envoye[rz]|fournir|fournissez|inclu(?:re|ez))\b[^.!?]{{0,80}}\b{_PRIVATE}\b[^.!?]{{0,80}}\b{_APPLYING}\b|"
     rf"\b{_APPLYING}\b[^.!?]{{0,40}}\b(?:send|provide|include|submit|e-?mail|text|envoye[rz]|fournissez|inclu(?:re|ez))\b[^.!?]{{0,80}}\b{_PRIVATE}\b"),
    ("moves money through the applicant's bank account", ("bank account", "compte"),
     r"\b(?:in|into|to|through|via|using) your (?:own |personal )*bank account\b[^.!?]{0,60}\b(?:and|then) (?:forward|transfer|send|keep|withdraw)\b|"
     r"\b(?:dans|sur|par) votre (?:propre )?compte (?:bancaire|personnel)\b[^.!?]{0,60}\b(?:transf[eé]re[rz]|envoye[rz]|garde[rz]|retire[rz])\b"),
    ("asks applicants to pay", ("transfer", "payer", "acheter", "débourser", "debourser"),
     r"\b(?:send|make|pay)\b[^.!?]{0,30}\be-?transfer\b[^.!?]{0,60}\b(?:secure|reserve|confirm|hold|guarantee) (?:your|the|this) (?:position|spot|job|place|interview)\b|"
     r"\b(?:vous|candidats?|postulants?)\b[^.!?]{0,40}\b(?:devez|devrez|doivent|devront)\b[^.!?]{0,20}\b(?:payer|acheter|d[eé]bourser)\b[^.!?]{0,20}"
     r"(?:\$|\b(?:frais|d[eé]p[oô]t|formation|[eé]quipement|trousse|mat[eé]riel|logiciel))"),
    ("asks for gift cards or cryptocurrency", ("cadeau", "bitcoin", "crypto"),
     r"\b(?:payer|acheter|achetez|envoyer|envoyez)\b[^.!?]{0,40}\b(?:cartes?[- ]cadeaux?|bitcoin|crypto ?monnaies?)\b"),
    ("has parcels sent on from home", ("packages", "parcels", "colis"),
     rf"\b(?:receiv\w+|re-?ship\w*|re-?pack\w*|recevoir|recevez|r[eé]exp[eé]di\w+)\b[^.!?]{{0,40}}\b{_PARCELS}\b[^.!?]{{0,60}}\b{_HOME}\b|"
     rf"\b{_HOME}\b[^.!?]{{0,40}}\b(?:receiv\w+|re-?ship\w*|re-?pack\w*|recevoir|recevez|r[eé]exp[eé]di\w+)\b[^.!?]{{0,40}}\b{_PARCELS}\b"),
    ("pays for likes or ratings", ("commission", "per task", "get paid"),
     r"\b(?:like|rate|liking|rating)\b[^.!?]{0,30}\b(?:products|videos|apps|hotels|posts)\b[^.!?]{0,80}\b(?:commissions?|per task|get paid)\b|"
     r"\bdaily tasks\b[^.!?]{0,60}\bearn\b[^.!?]{0,30}\bcommissions?\b"),
    ("contact only by chat app", ("telegram", "whatsapp", "whats app", "wechat", "signal"),
     rf"\b(?:add|find|join|dm) (?:us|me|our|the)\b[^.!?]{{0,60}}\b(?:on|via|through) {_CHAT}\b|"
     rf"\b(?:contactez|[eé]crivez|joignez|ajoutez|postulez)\b[^.!?]{{0,40}}\b(?:sur|par|via) {_CHAT}\b"),
    ("no interview", ("entrevue", "entretien"), r"\b(?:sans|aucune) (?:entrevue|entretien)s? (?:requise?s?|n[eé]cessaires?|d.embauche)\b"),
)]
_ASKS = r"(?:ask|request|requir|charg|accept|send|provid|includ|submit|contact|recruit|collect|pay|use|demand|exig|envoy|fourni|inclu|communiqu|recrut)"
_WARNS = re.compile(rf"\b(?:never|not|don't|won't|cannot|can't|doesn't)\b (?:\w+ ){{0,3}}?{_ASKS}|\b(?:ne |n')(?:\w+ ){{0,4}}?{_ASKS}|"
                    r"\b(?:beware|scams?|scammers?|fraud\w*|phishing|arnaques?|hame[cç]onnage)\b")
_SHORT = r"https?://(?:www\.)?(?:bit\.ly|tinyurl\.com|t\.me|wa\.me|goo\.gl|cutt\.ly|rb\.gy|is\.gd|t\.ly|shorturl\.at)/"
SHORT_LINK = re.compile(rf"\b(?:apply|application form|submit your|postule[rz]|formulaire)\b[^.!?]{{0,80}}{_SHORT}")
ADDRESS = re.compile(r"(?:https?://|@|\bwww\.)([a-z0-9-]+(?:\.[a-z0-9-]+)+)")
_LURE = r"(?:careers?|jobs?|hiring|recruit(?:ing|ment|er)?|hr|emplois?|carrieres?)"


def _said(pattern, plain: str) -> bool:
    """Whether the text says this itself, not in a sentence that warns applicants about it."""
    for m in pattern.finditer(plain):
        start = max(plain.rfind(c, 0, m.start()) for c in ".!?") + 1
        if not _WARNS.search(plain, start, m.end()):
            return True
    return False


def look_alike(plain: str, source: dict) -> str:
    """An address in the text made to look like the employer's: its name with "careers", "jobs" or "hr" stuck on, on another domain."""
    name = official_domain(source).split(".")[0]
    if len(name) < 4:
        return ""
    fake = re.compile(rf"(?:{re.escape(name)}-?{_LURE}|{_LURE}-?{re.escape(name)})")
    for host in ADDRESS.findall(plain):
        if any(fake.fullmatch(part) for part in host.split(".")[-3:-1]) and not trusted_host(host, source):
            return host
    return ""


def host_of(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def _under(host: str, domain: str) -> bool:
    domain = domain.lower().lstrip(".")
    return host == domain or host.endswith("." + domain)


def official_domain(source: dict) -> str:
    """The employer's own domain: "official_domain" in sources.json, else the last two parts of the source address."""
    if source.get("official_domain"):
        return source["official_domain"].lower()
    parts = host_of(source.get("url", "")).split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else ""


def trusted_host(host: str, source: dict) -> bool:
    if not host:
        return True
    if _under(host, official_domain(source)):
        return True
    if any(_under(host, d) for d in HIRING_SYSTEMS + tuple(source.get("also_official", ()))):
        return True
    return any(host.endswith(s) if s.startswith(".") else _under(host, s) for s in PUBLIC_SECTOR)


def check_source(source: dict) -> list:
    """Problems with a source's own address (an empty list means fine)."""
    url = source.get("url", "")
    problems = []
    if not source.get("official_domain"):
        problems.append('it has no "official_domain" (the employer\'s own website) in sources.json')
    if not url.startswith("https://"):
        problems.append("its address is not https")
    if not trusted_host(host_of(url), source):
        problems.append(f"{host_of(url)} is not the employer's own website or a known hiring system")
    return problems


def check_job(job: dict, source: dict) -> tuple:
    """(verdict, reasons): verdict is "ok", "warn" or "hide"."""
    hide, warn = [], []
    if not source.get("links_vetted_by_source"):
        for key in ("posting_url", "application_url"):
            raw = re.sub(r"[\x00-\x20\x7f]", "", str(job.get(key) or ""))     # browsers ignore these in a scheme
            if re.match(r"(?i)[a-z][a-z0-9+.-]*:", raw) and not re.match(r"(?i)https?:", raw):
                hide.append(f"its {key.replace('_', ' ')} is not a web address (it could run code when clicked)")
                continue
            h = host_of(job.get(key))
            if h and not trusted_host(h, source):
                hide.append(f"its link goes to {h}, not the employer's site")
    text = " ".join(str(job.get(k) or "") for k in ("title", "description", "salary_text", "application_email"))
    for reason, pat in SCAM:
        if re.search(pat, text, re.I):
            hide.append(reason)
    plain = injection._plain(text)
    hide += [reason for reason, words, pattern in MORE_SCAM
             if reason not in hide and any(w in plain for w in words) and _said(pattern, plain)]
    if job.get("title") == injection.WITHHELD and not job.get("withheld"):
        hide.append("its title was withheld and has not been read again")
    hide += job.get("withheld") or injection.signs(*(job.get(k) for k in ("title", "description", "salary_text", "location", "division", "unit",
                                                   "employment_status", "closing_date_text", "listing_section")))
    for reason, pat in WARN:
        if re.search(pat, text, re.I):
            warn.append(reason)
    if FREE_MAIL.search(job.get("application_email") or "") or FREE_MAIL.search(job.get("description") or ""):
        warn.append("applications go to a free e-mail address")
    if "://" in plain and SHORT_LINK.search(plain):
        warn.append("the link to apply is shortened, so it hides where it goes")
    if fake := look_alike(plain, source):
        warn.append(f"{fake} looks like the employer's address but is not one we know")
    if hide:
        return "hide", hide
    return ("warn", warn) if warn else ("ok", [])
