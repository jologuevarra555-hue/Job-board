"""An employer whose list had jobs and now shows none. One empty answer proves little: Broadmead Care's list was read well in one run and
came back empty in the next (2026-12-29). But an emptied list also never closed its jobs: AIG's 15 stayed on the board for a week.

So the jobs are closed when the list stays empty: READINGS readings in a row that all worked and showed no jobs, over at least
 * SURE_DAYS when the site's own list says that it holds none ("The job list shows no jobs", "None of the 281 jobs is in CA"),
 * UNSURE_DAYS when we merely found none on a page, which also happens when its layout changed. A job with a closing date still to
   come then stays until that date.
A failed reading neither counts nor starts the wait again; one job on the list does. Nothing is deleted: a job is marked "listed_now":
false, as when it leaves a list that still has others, and is open again as soon as the list shows it.
data/empty_lists.json keeps the wait; what was closed goes to the owner's dashboard for a while (to_review)."""
import re
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .storage import read_json, write_json_atomic

NOTES = Path("data") / "empty_lists.json"
READINGS, SURE_DAYS, UNSURE_DAYS, SHOWN_DAYS = 3, 1, 7, 14
# How the readers (pipeline/sources/) say that the site itself answered "none". Any other wording is the careful kind.
SURE = re.compile(r"(?:list|board|feed|competitions)\b[^.]*?\b(?:shows|showed|held|answered with|is empty|was empty|lists)\b|says there are no openings|"
                  r"says it lists 0 jobs|None of the (?:\d+ )?jobs|Every job listed is one this source skips|every place in its own list")
_lock = threading.Lock()


def _notes(root) -> dict:
    try:
        saved = read_json(Path(root) / NOTES, default=None)
    except (ValueError, OSError):
        return {}
    return {k: v for k, v in saved.items() if isinstance(v, dict) and isinstance(v.get("since"), str)} if isinstance(saved, dict) else {}


def _save(root, notes) -> None:
    write_json_atomic(Path(root) / NOTES, dict(sorted(notes.items())))


def _still_open(postings) -> list:
    return [p for p in postings if p.get("listed_now", True)]


def after_reading(root, sid, status, message, now=None) -> int:
    """To be called after each reading of an employer. Returns how many of its jobs were closed."""
    if status not in ("ok", "no_postings_found"):
        return 0
    now = now or datetime.now(timezone.utc)
    with _lock:
        notes = _notes(root)
        if status == "ok":
            if notes.pop(sid, None):
                _save(root, notes)
            return 0
        path = Path(root) / "data" / "raw" / sid / "postings.json"
        try:
            saved = read_json(path, default=None) or {}
            still_open = _still_open(saved.get("postings", []))
        except (ValueError, OSError, AttributeError):
            return 0
        if not still_open:
            return 0
        sure = bool(SURE.search(message or ""))
        old = notes.get(sid) or {}
        if old.get("closed"):                   # closed before, and since then jobs came back without a good reading: a new wait
            old = {}
        # The count stops at READINGS, so that a waiting employer does not change the file in every run
        note = {"since": old.get("since") or now.isoformat(timespec="seconds"), "readings": min(READINGS, old.get("readings", 0) + 1)}
        closed = 0
        try:
            waited = now - datetime.fromisoformat(note["since"])
        except (ValueError, TypeError):
            note, waited = {"since": now.isoformat(timespec="seconds"), "readings": 1}, timedelta(0)
        if note["readings"] >= READINGS and waited >= timedelta(days=SURE_DAYS if sure else UNSURE_DAYS):
            today = now.date().isoformat()
            for p in still_open:
                if sure or not ((p.get("structured") or {}).get("closing_date") or "") >= today:
                    p["listed_now"] = False
                    closed += 1
            if closed:
                write_json_atomic(path, saved)
            if closed == len(still_open):
                note.update(closed=today, jobs=closed, sure=sure)
        if note != notes.get(sid):
            notes[sid] = note
            _save(root, notes)
        return closed


def to_review(root, today=None) -> list:
    """What was closed lately, in the form of site_data.advice: a reader that broke looks the same as a list without jobs."""
    since = ((today or date.today()) - timedelta(days=SHOWN_DAYS)).isoformat()
    rows = [(sid, n) for sid, n in _notes(root).items() if str(n.get("closed") or "") >= since]
    if not rows:
        return []
    said = "; ".join(f"{sid}: {n.get('jobs')} on {n['closed']}{'' if n.get('sure') else ' (no jobs found on its page: look whether that is right)'}"
                     for sid, n in rows[:8])
    return [{"title": "Jobs closed because the employer's list stayed empty",
             "why": f"{said}{'; and more' if len(rows) > 8 else ''}. If an employer does have jobs on its site, ask a chat to check how it is read."}]
