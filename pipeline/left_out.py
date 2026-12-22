"""Postings an employer's sources.json entry leaves out: "skip_titles", a pattern (upper or lower case alike) for what is not a
job ("General applications", a call for volunteers) or must not be shown (a posting that describes the one person supported).

It is applied in three places, so that it works for every reader and as soon as it is added: normalize.py leaves such a posting
off the board even while an older saved copy still has it (Catholic Social Services, 2026-12-22: the site had been read nine
minutes before the pattern was added, and the posting stayed up for hours), and the shared savers (listed_jobs.py,
html_pages.py) neither read it nor keep its older copy."""
import re


def left_out(source, title) -> bool:
    pattern = source.get("skip_titles")
    return bool(pattern and re.search(pattern, title or "", re.I))
