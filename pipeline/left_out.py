"""Postings an employer's sources.json entry leaves out:
 * "skip_titles", a pattern (upper or lower case alike) for what is not a job ("General applications", a call for volunteers)
   or must not be shown (a posting that describes the one person supported).
 * "skip_talent_pools": true, for ads that collect resumes for later ("Talent Pool", "Future Opportunities", "Banque de
   candidatures") and name no job, by the title. The owner's rule of 2026-12-31 (before, all such ads were left out): "Sales
   Associate - Talent Pool" is shown, a bare "General Application" or "Join our Talent Community" is not.
   false, for every employer that is not small and local (20 open jobs or more, jobs in several provinces, or a household
   name): those are shown as well.

It is applied in three places, so that it works for every reader and as soon as it is added: normalize.py leaves such a posting
off the board even while an older saved copy still has it (Catholic Social Services, 2026-12-22: the site had been read nine
minutes before the pattern was added, and the posting stayed up for hours), and the shared savers (listed_jobs.py,
html_pages.py) neither read it nor keep its older copy."""
import re

from .new_sites import like_a_job

WORK = r"(?:coordinator|manager|specialist|advis[eo]r|director|partner|recruiter|lead|analyst|consultant|developer|engineer|support|administrator)"
# "Coordinator, Talent Pool" and "Talent Community Manager" are jobs; "Program Manager (Contract) Talent Pool" is not
TALENT_POOL = re.compile(rf"""
    (?<!coordinator,\ )(?<!specialist,\ )(?<!manager,\ )(?<!advisor,\ )(?<!director,\ )(?<!partner,\ )
        \btalent\ (?:pool|pipeline|community|network|bank)s?\b(?!\ {WORK})
  | \bpipeline\ collection\b
  | \bpool\ posting\b | \baffichage\ en\ r[ée]serve\b
  | \bfuture\ (?:new\ grad\ )?(?:opportun\w*|consideration|openings?|vacanc(?:y|ies))\b
  | \b(?:opportunit[ée]|possibilit[ée])s?(?:\ d['’]emploi)?[\ -]*futures?\b | \bfutures?\ opportunit[ée]s?\b | \boccasions?(?:\ d['’]emploi)?\ futures?\b
  | \b(?:banque|bassin)\ de\ (?:candidat(?:ure)?|talent|cv)s?\b
  | \bcandidatures?\ (?:spontan[ée]e?|ouverte|g[ée]n[ée]rale)s?\b
  | \b(?:spontaneous|unsolicited)\ appl
  | \bgeneral\ (?:interest\ )?appli?ca(?:tion|nt)s?\b(?!\ {WORK}) | \bopen\ applications?\b(?!\ {WORK})
  | \bexpressions?\ of\ interest\b | \bexpressions?\ d['’´]\ ?int[ée]r[êe]ts?\b
""", re.I | re.X)


def names_a_job(title) -> bool:
    """Whether a resume ad says for which work it is, once its own words are taken away."""
    return like_a_job(" ".join(re.sub(r"[^\w'’.-]+", " ", TALENT_POOL.sub(" ", title)).split()).strip(" -.'’"))


def left_out(source, title) -> bool:
    title = title or ""
    if source.get("skip_talent_pools") and TALENT_POOL.search(title) and not names_a_job(title):
        return True
    pattern = source.get("skip_titles")
    return bool(pattern and re.search(pattern, title, re.I))
