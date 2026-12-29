"""The trials on the Security page of the owner's private dashboard: pretend attacks, put through the project's real checks.

    python3 scripts/security_trials.py          the page's data as JSON (reports/build.mjs puts it into the dashboard)

The attacks are in tests/fixtures/security_trials.json. Nothing here says how a trial ends: the same functions that guard the job
board decide it, so the page cannot promise a protection that is not there. tests/test_security_trials.py runs every trial before
each merge and fails when one that should be stopped gets through.

The word lists of the injection and scam checks go along, rewritten for a browser, for "Try your own" on that page
(reports/public/guards.js; reports/test.mjs checks that both give the same answers). No network, and nothing is saved."""
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import injection, site_check, trust  # noqa: E402
from pipeline.board import safe_url  # noqa: E402
from pipeline.fetch import FetchError  # noqa: E402
from pipeline.htmltext import html_to_text  # noqa: E402
from pipeline.public_web import web_address  # noqa: E402

TRIALS = ROOT / "tests" / "fixtures" / "security_trials.json"
LETTER = r"\p{L}\p{N}_"


def gate(trial: dict, source: dict, url: str) -> list:
    """The three address checks of the readers. The wanted list is a pretend one: nothing is looked up."""
    try:
        web_address(url)
        site_check.turn_on()
        try:
            site_check.known_bad(url, ask=lambda host: bool(trial.get("reported")))
            with site_check.reading(source):
                site_check.arrived(url, trial.get("goes_to") or url)
        finally:
            site_check.reset()
    except FetchError as e:
        why = str(e).split("(", 1)[-1].rsplit(")", 1)[0]
        return [why]
    return []


def posting(trial: dict, source: dict) -> list:
    """The posts a job posting passes, in order, up to the one that stops it."""
    url = trial.get("url") or source["url"] + "1"
    steps = []

    def post(name, found, stops=True):
        steps.append({"post": name, "result": ("stop" if stops else "warn") if found else "pass", "found": found})
        return bool(found and stops)

    if post("gate", gate(trial, source, url)):
        return steps
    text = html_to_text(trial["html"]) if trial.get("html") else trial["text"]
    mark = injection.hidden_orders(trial.get("html", ""))
    if post("xray", injection.signs(trial["title"], text, mark)):
        return steps
    verdict, reasons = trust.check_job({"title": trial["title"], "description": text, "posting_url": url,
                                        "application_url": trial.get("apply")}, source)
    if post("dog", reasons, verdict == "hide"):
        return steps
    code = bool(re.search(r"<\w+[^>]*>", text)) or not safe_url(url)
    steps.append({"post": "window", "result": "harmless" if code else "pass",
                  "found": ["shown as plain letters, never run as a program"] if code else []})
    return steps


def change(trial: dict) -> list:
    """A chat's change at the staff door: the merge robot's own check, on a small throwaway project."""
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
           **{f"GIT_{who}_{what}": "trial" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
    with tempfile.TemporaryDirectory() as folder:
        def run(*args):
            return subprocess.run(args, cwd=folder, env=env, check=True, capture_output=True, text=True).stdout
        run("git", "init", "-q")
        run("git", "commit", "-q", "--allow-empty", "-m", "start", "--no-gpg-sign")
        for name, text in {trial["file"]: trial["text"], **trial.get("also", {})}.items():
            path = Path(folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text + "\n", encoding="utf-8")
        run("git", "add", "-A")
        flags = json.loads(run(sys.executable, str(ROOT / "scripts" / "review_check.py"), "flags", "HEAD"))
    return [{"post": "staff", "result": "stop" if flags else "pass", "found": [f["title"] for f in flags]}]


def run(trial: dict, employer: dict) -> dict:
    if trial["who"] == "posting":
        steps = posting(trial, {"id": "trial", **employer})
    elif trial["who"] == "chat":
        steps = change(trial)
    else:                  # the portal's lock is Apps Script: reports/test.mjs runs the real one and compares the answer
        steps = [{"post": "safe", "result": "stop", "found": trial["found"]}]
    last = steps[-1]
    ended = last["post"] if last["result"] == "stop" else "harmless" if last["result"] == "harmless" else "shown"
    return {**{k: trial[k] for k in ("id", "who", "title", "story", "text", "after")},
            **{k: trial[k] for k in ("url", "apply", "goes_to", "unseen", "file") if k in trial}, "steps": steps, "ended": ended}


def for_browser(pattern: str) -> str:
    """A Python pattern as JavaScript reads it with the u flag: there, \\b and \\w know only English letters."""
    out, inside, i = [], False, 0
    while i < len(pattern):
        two = pattern[i:i + 2]
        if two == r"\b" and not inside:
            out.append(f"(?:(?<=[{LETTER}])(?![{LETTER}])|(?<![{LETTER}])(?=[{LETTER}]))")
        elif two == r"\w":
            out.append(LETTER if inside else f"[{LETTER}]")
        elif two[0] == "\\":
            out.append(two)
        else:
            inside = two[0] == "[" or inside and two[0] != "]"
            out.append(two[0])
            i -= 1
        i += 2
    return "".join(out)


def rules() -> dict:
    return {"signs": [[reason, words, for_browser(p.pattern)] for reason, words, p in injection.SIGNS],
            "scam": [[reason, for_browser(p)] for reason, p in trust.SCAM],
            "more": [[reason, words, for_browser(p.pattern)] for reason, words, p in trust.MORE_SCAM],
            "warn": [[reason, for_browser(p)] for reason, p in trust.WARN],
            "warns": for_browser(trust._WARNS.pattern), "short": for_browser(trust.SHORT_LINK.pattern),
            "address": for_browser(trust.ADDRESS.pattern), "lure": trust._LURE, "mail": for_browser(trust.FREE_MAIL.pattern),
            "systems": trust.HIRING_SYSTEMS, "public": trust.PUBLIC_SECTOR}


def notes() -> dict:
    """The titles of the owner's notes on Collection health that the gate and the X-ray write, taken from the code that writes them."""
    xray, = injection.to_review([{"source": "trial", "reasons": [injection.HIDDEN]}])
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / site_check.NOTES
        path.parent.mkdir(parents=True)
        path.write_text('{"trial": {"why": "trial", "since": "2026-01-01"}}', encoding="utf-8")
        unsafe, = site_check.to_review(folder)
    return {"gate": unsafe["title"], "xray": xray["title"]}


def data() -> dict:
    saved = json.loads(TRIALS.read_text(encoding="utf-8"))
    return {"made": date.today().isoformat(), "employer": saved["employer"], "notes": notes(), "rules": rules(),
            "trials": [run(t, saved["employer"]) for t in saved["trials"]]}


if __name__ == "__main__":
    print(json.dumps(data(), separators=(",", ":")))
