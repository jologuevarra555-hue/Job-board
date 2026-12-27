"""Scam and spam checks (owner's request, 2026-12-15: "make sure it's not a scam or spam site").

Two layers:

1. The site. Every source in sources.json is a real employer added by hand, starting from the employer's official
   website (scripts/find_sites.py never searches the web, so look-alike sites can't get in). check_source() makes sure
   its address is https and on the employer's own domain ("official_domain" in sources.json, else the address's own
   domain) or on a known hiring system (Workday, Taleo, SuccessFactors, ...).

2. Each job. check_job() looks at the job's links and text:
   * hide: a link that leaves the employer's site for an unknown address, or the classic signs of a job scam
     (asks the applicant for money, gift cards or cryptocurrency, says to reply on Telegram / WhatsApp / Signal,
     sends a cheque to deposit, hires without an interview), or text written to steer an AI (pipeline/injection.py).
   * warn: weaker signs (a free e-mail address such as Gmail for applications, "earn $500 a day" style pay).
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
    "phenompeople.com", "myavanti.ca",
)
PUBLIC_SECTOR = (".gc.ca", "canada.ca", ".gov.ab.ca", "alberta.ca", ".gov.bc.ca", ".gov.on.ca", "ontario.ca",
                 ".gouv.qc.ca", ".gov.sk.ca", ".gov.mb.ca", ".gov.ns.ca", ".gnb.ca", ".gov.nl.ca", ".gov.pe.ca")
FREE_MAIL = re.compile(r"[\w.+-]+@(?:gmail|googlemail|hotmail|outlook|live|yahoo|ymail|aol|icloud|proton(?:mail)?|"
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
    if job.get("title") == injection.WITHHELD and not job.get("withheld"):
        hide.append("its title was withheld and has not been read again")
    hide += job.get("withheld") or injection.signs(*(job.get(k) for k in ("title", "description", "salary_text", "location", "division", "unit",
                                                   "employment_status", "closing_date_text", "listing_section")))
    for reason, pat in WARN:
        if re.search(pat, text, re.I):
            warn.append(reason)
    if FREE_MAIL.search(job.get("application_email") or "") or FREE_MAIL.search(job.get("description") or ""):
        warn.append("applications go to a free e-mail address")
    if hide:
        return "hide", hide
    return ("warn", warn) if warn else ("ok", [])
