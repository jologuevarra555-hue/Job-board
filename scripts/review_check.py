"""Safety checks for a chat's change before it is merged into main (run by scripts/auto-merge.sh).

Every chat saves its work to a chat/* branch and the merge robot publishes it without a person looking first. These
checks look at what the branch changes. Anything that could hurt the site, leak a key or weaken the other checks is
held back and listed on the owner's private dashboard (Code review), with a plain explanation, until the owner accepts
or rejects it there. Branches held for other reasons (a failing test, a conflict) are listed too.

The list the dashboard reads (queue.json on the review-queue branch) is signed with REVIEW_KEY, a secret that only the
GitHub Actions secrets and the dashboard know. Accept and Reject from the dashboard are signed with the same secret,
so nobody else, a chat included, can approve anything or slip a fake explanation in.

Two kinds of change always wait, however harmless they look (owner's plan, 2026-12-31; docs/DEPARTMENTS.md): a new employer that would go live,
and everything the improver made (the weekly chat of docs/IMPROVER.md). The improver explains its change in a note, which the owner sees.

    python3 scripts/review_check.py flags BASE [REF]      changes staged in git, compared with BASE: JSON list of flags. REF: the waiting branch
                                                          they come from, in full (refs/remotes/origin/chat/...): its name tells who made it
    python3 scripts/review_check.py improver BASE         the same for the improver's own save, before it is sent: exit 1 and why, when it may not go
    python3 scripts/review_check.py item BRANCH SHA KIND SUBJECT FLAGS_FILE DETAILS_FILE   one queue entry (JSON line)
    python3 scripts/review_check.py queue LINES_FILE [BRANCHES_FILE]   signed queue.json from the entries (only of branches still there)
    python3 scripts/review_check.py refresh               takes branches that are gone off the published list
    python3 scripts/review_check.py up-to-date OLD_FILE NEW_FILE   exit 0 when the published list need not be signed again
    python3 scripts/review_check.py failed-tests          from the signed queue.json given to it: its entries for failed tests (JSON lines)
    python3 scripts/review_check.py verify DECISION BRANCH SHA SIGNATURE   exit 0 when the dashboard really signed it

Standard library only. This file is part of the merge rules: a chat branch that changes it waits for the owner.
"""
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import textwrap
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = "jologuevarra555-hue/Job-board"
BRANCH_RE = re.compile(r"chat/[A-Za-z0-9._/-]{1,120}")
SHA_RE = re.compile(r"[0-9a-f]{40}")

CODE = (".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".gs", ".html", ".htm", ".yml", ".yaml", ".css", ".toml")
SKIP = ("data/", "tests/fixtures/")                            # job text and saved pages, not code ...
PROGRAM = (".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".gs", ".pth", ".so")   # ... but a program there is code: it can be imported
RULE_FILES = ("scripts/review_check.py", "tests/test_review_check.py", "pipeline/security_scan.py",
              "tests/test_security.py", "tests/test_safefetch.py")   # they contain the risky words on purpose
HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")

# --- what each warning means, in very easy words ----------------------------------------------------------------
# The owner is not a programmer and asked for words a young child could follow (2026-12-31). So: short sentences, no
# computer words, one idea each. "check" is one question, and "yes" is always the safe answer to it.
RULES = {
    "secrets": dict(
        level="danger", title="It touches a secret password",
        why="Passwords are like house keys. This change goes near one. A bad change could steal it.",
        check="Did you ask a chat to build something that needs a password or a key?",
        advice="Ask a chat to look at it before you say yes."),
    "run_code": dict(
        level="danger", title="It could let a stranger give orders",
        why="This change can turn plain words into orders for the computer. A stranger could write bad orders.",
        check="Did a chat look at this and tell you it is safe?",
        advice="Say no. A chat can almost always build it in a safer way."),
    "new_site": dict(
        level="danger", title="It talks to a new website",
        why="Your site only talks to a few friends it knows. This change adds a new one. It could be a stranger.",
        check="Do you know this new website, and did you ask for it?",
        advice="Say yes only if you know the website."),
    "tests_removed": dict(
        level="danger", title="It takes away some safety checks",
        why="Safety checks look for mistakes before anything goes on your site. This change takes some away.",
        check="Did a chat tell you why these checks can go?",
        advice="Ask a chat to look at it before you say yes."),
    "security_files": dict(
        level="check", title="It changes a lock",
        why="Some parts keep your site safe, like locks on a door. This change touches one. That can be fine, "
            "but a mistake could leave the door open.",
        check="Did you ask a chat for this change?",
        advice="Say yes if you asked for it."),
    "instructions": dict(
        level="check", title="It changes the rules for the chats",
        why="All your chats follow the same rules. This change writes a new rule or changes an old one.",
        check="Did you ask a chat to change the rules?",
        advice="Say yes if you asked for it."),
    "packages": dict(
        level="check", title="It brings in something made by other people",
        why="This change adds a piece that strangers made. Most are fine. Some are fake.",
        check="Did a chat tell you what the new piece is and why it is needed?",
        advice="Say yes if you know why it is needed."),
    "hidden": dict(
        level="danger", title="It has hidden writing",
        why="Some of the writing cannot be seen or read. People hide writing when they do not want you to know "
            "what it does.",
        check="Did a chat look at this and tell you it is safe?",
        advice="Say no. A chat can do it again without hidden writing."),
    "disguised": dict(
        level="danger", title="Something in it wears a mask",
        why="One of the files has a strange name, or secretly points to another place. That can be a trick.",
        check="Did a chat look at this and tell you it is safe?",
        advice="Say no. A chat can do it again with normal names."),
    "binary": dict(
        level="check", title="It adds a file the robot cannot read",
        why="It may be just a picture or a style of letters. The robot cannot look inside to be sure.",
        check="Did you ask for a new picture or new letters?",
        advice="Say yes if you asked for it."),
    "new_employer": dict(                                   # how many and which: new_employers_words()
        level="check", title="It puts new employers on your site",
        why="No new employer goes on your site without your yes.",
        check="Do you know these employers, and do you want them on your site?",
        advice="Say yes if you want them. You can also ask a chat who they are."),
    "improver": dict(
        level="check", title="The weekly helper made this",
        why="Once a week a helper tries to repair one thing. It can never say yes to its own work. Only you can.",
        check="Did you read the helper's note, and does it make sense to you?",
        advice="Say yes if the note shows that it works better than before."),
    "improver_no_note": dict(
        level="danger", title="The helper did not explain itself",
        why="Every change by the helper needs a note for you. Here the note is missing or not complete.",
        check="Did a chat look at this and tell you what it does?",
        advice="Say no. The helper can do it again with a good note."),
    "improver_lock": dict(
        level="danger", title="The helper touched a lock",
        why="The helper may not change the locks, the rules or the old checks. It may not add an employer to your site. "
            "This time it did one of these.",
        check="Did a chat look at this and tell you it is safe?",
        advice="Say no. The helper may only ask you for such a change, in its note."),
}

KINDS = {
    "flagged": ("A chat wants to change something",
                "The robot stopped it to ask you first. Nothing on your site has changed."),
    "rules": ("A chat wants to change the robot's rules",
              "The robot checks all new work. This would change how it checks, so only you can say yes. "
              "Nothing on your site has changed."),
    "workflow": ("A chat wants to change a robot",
                 "Only you can do this one, on GitHub. Ask a chat to help you. Nothing on your site has changed."),
    "tests": ("This change has a mistake in it",
              "The robot ran a test and the test failed. So it did not go on your site. Your site is fine. "
              "A chat can fix it."),
    "conflict": ("Two changes bumped into each other",
                 "Another chat changed the same spot first. Your site is fine. A chat can fix it."),
    "overlap": ("Two chats are working on the same thing",
                "Their work has to be put together first. Your site is fine. A chat can fix it."),
    "other": ("The robot could not check this one",
              "Something went wrong while it was looking. Your site is fine. A chat can find out why."),
}
CAN_ACCEPT = {"flagged", "rules"}

SECRET = re.compile(
    r"GITHUB_TOKEN|GH_TOKEN|ACTIONS_(?:RUNTIME|ID_TOKEN|CACHE)|extraheader|\.git/config|\.git-credentials|\.ssh/|"
    r"\.netrc|credential\.helper|REVIEW_KEY|secrets\.[A-Za-z_]+|"
    r"(?:environ|getenv|process\.env)\W{0,4}\w*(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY)", re.I)
RUN = re.compile(
    r"\beval\s*\(|\bexec\s*\(|os\.system\s*\(|os\.popen\s*\(|shell\s*=\s*True|pickle\.loads?\s*\(|marshal\.loads|"
    r"__import__\s*\(|new\s+Function\s*\(|child_process|\.innerHTML\s*=|\.outerHTML\s*=|insertAdjacentHTML|"
    r"document\.write\s*\(|set(?:Timeout|Interval)\s*\(\s*[\"'`]|import\s*\(\s*[\"'`]https?:|"
    r"(?:curl|wget)\b[^|\n]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b|base64\s+(?:-d|--decode)[^|\n]*\|\s*(?:ba)?sh\b")
URL = re.compile(r"https?://([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
# Tests may set a pretend key, but have no business with the keys that can change the project.
PROJECT_KEYS = re.compile(r"GITHUB_TOKEN|GH_TOKEN|ACTIONS_(?:RUNTIME|ID_TOKEN|CACHE)|extraheader|includeIf|\.git/config|"
                          r"git-credentials|\.netrc|credential\.helper|REVIEW_KEY", re.I)
FACING = ("ui/", "reports/", "scripts/build_site.py")              # loaded by visitors' browsers or the dashboard
SECURITY_FILES = (
    "pipeline/security_scan.py", "pipeline/safefetch.py", "pipeline/trust.py", "pipeline/injection.py",
    "pipeline/approved_pages.json", "pipeline/public_web.py", "firestore.rules",
    "tests/test_security.py", "tests/test_public_web.py", ".gitignore",
    "ui/account.js", "ui/drive.js",                                      # visitors' sign-in and their saved data
    "pipeline/site_check.py", "tests/test_site_check.py", "pipeline/fetch.py", "pipeline/browser.py",
    "pipeline/scrapling_fetch.py", "pipeline/own_scraper.py", "pipeline/anyway.py",   # how pages are read
    # the three departments (docs/DEPARTMENTS.md): the owner's limits and lists, the trust check, what the manager remembers and tries, what goes on
    "pipeline/limits.json", "pipeline/limits.py", "pipeline/approved_lists.json", "pipeline/employer_check.py",
    "pipeline/learned.py", "pipeline/experiments.py", "scripts/scout.py", "scripts/moved_site.py",
    "scripts/decide_employers.py", "scripts/add_found.py", "discover/owner_choices.json",
    "scripts/save_data.py", "scripts/take_in.py",                         # they run where the key is that saves to main
)
OWN_HOSTS = ("jologuevarra555-hue.github.io", "github.com", "www.w3.org")
LINK_ONLY = re.compile(r"<a\s[^>]*href=", re.I)                     # a link the visitor clicks, not something loaded
INSTRUCTIONS = ("CLAUDE.md", "AGENTS.md", ".mcp.json", "scripts/safe-push.sh", "scripts/session-start.sh", "docs/IMPROVER.md")
INSTRUCTION_DIRS = (".claude/", ".agents/", ".devcontainer/", ".github/", ".vscode/")
PACKAGES = re.compile(r"(^|/)(requirements[^/]*\.txt|package(-lock)?\.json|pyproject\.toml|Pipfile(\.lock)?|"
                      r"poetry\.lock|yarn\.lock|pnpm-lock\.yaml|setup\.py|setup\.cfg)$")
INSTALL = re.compile(r"\b(pip3?|npm|npx|yarn|pnpm|apt(-get)?|brew|gem|cargo)\s+(install|add|i)\b")
NAME = re.compile(r"[^\W_][\w .,&()+@'’-]*(?:/[\w.][\w .,&()+@'’-]*)*|\.[\w][\w./-]*")          # letters of any language, no control characters or quotes
MERGE_RULES = ("scripts/auto-merge.sh", "scripts/check_overlap.py", "scripts/review_check.py", "scripts/run_tests.py")     # as in auto-merge.sh
# The improver (docs/IMPROVER.md) saves as chat/improve-..., with a note for the owner. These files decide what it gets to see.
IMPROVER, NOTES = "chat/improve-", "docs/improvements/"
IMPROVER_EYES = ("scripts/needs_code.py", "scripts/read_sample.py")
NOTE = re.compile(r"docs/improvements/\d{4}-\d\d-\d\d-[a-z0-9-]{1,60}\.md")
NOTE_PARTS = ("What changes", "Which employers it helps", "Results before and after")
PROBLEM = re.compile(r"^Problem:[ \t]*([^|\n]{1,60}?)[ \t]*\|[ \t]*([^|\n]{1,40}?)[ \t]*$", re.M)       # as scripts/needs_code.py --pick prints it
TEST_DEF = re.compile(r"^\s*(async\s+)?def\s+test_\w+|^\s*test\s*\(\s*[\"'`]")


def git(*args: str) -> str:
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def changes(base: str) -> dict:
    """What the staged change does to each file: added and removed lines (with line numbers) and binary files."""
    files: dict = {}
    for line in filter(None, git("diff", "--cached", "--numstat", "-z", "--no-renames", base).split("\0")):
        added, removed, path = line.split("\t", 2)
        files[path] = {"added": [], "removed": [], "binary": added == "-" and removed == "-", "link": False, "new": False}
    rows = git("diff", "--cached", "--raw", "-z", "--no-renames", base).split("\0")
    for about, path in zip(rows[::2], rows[1::2]):
        files[path]["link"] = about.split()[1] in ("120000", "160000")        # a symbolic link, or another project (submodule)
        files[path]["new"] = about.split()[4] == "A"
    path, number, header = None, 0, False
    for line in git("diff", "--cached", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "-U0", base).split("\n"):
        if line.startswith("diff --git"):
            path, header = None, True
        elif header and line.startswith("--- "):
            path = line[6:].rstrip("\t") if line.startswith("--- a/") else None      # kept for a deleted file
        elif header and line.startswith("+++ "):
            if line.startswith("+++ b/"):
                path = line[6:].rstrip("\t")                # git ends a name with spaces in it with a tab
        elif line.startswith("@@"):
            header = False
            m = re.search(r"\+(\d+)", line)
            number = int(m.group(1)) if m else 0
        elif header:
            continue
        elif path in files and line.startswith("+"):
            files[path]["added"].append((number, line[1:]))
            number += 1
        elif path in files and line.startswith("-"):
            files[path]["removed"].append((0, line[1:]))
    return files


def known_hosts(base: str) -> set:
    try:
        text = git("grep", "-hoE", r"https?://[A-Za-z0-9.-]+", base, "--", *FACING)
    except subprocess.CalledProcessError:
        return set()
    return {u.split("://", 1)[1].lower() for u in text.split()}


def show(text: str) -> str:
    text = HIDDEN.sub(lambda m: f"<U+{ord(m.group()):04X}>", text)
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text).strip()
    return text if len(text) <= 160 else text[:157] + "..."


def employers(version: str) -> list | None:
    """The employers in one version of sources.json ("HEAD:", or ":" for what is staged). [] without that file, None when it cannot be read."""
    try:
        text = git("show", f"{version}sources.json")
    except subprocess.CalledProcessError:
        return []
    try:
        return [r for r in json.loads(text)["sources"] if isinstance(r, dict)]
    except (ValueError, KeyError, TypeError):
        return None


def new_employers(base: str) -> list | None:
    """The employers that this change puts live: added and not switched off, switched on, or put in the place of another one that was on
    (another name and another website under the same id). None when the list cannot be read."""
    rows, before = employers(":"), {str(r.get("id")): r for r in employers(f"{base}:") or []}
    if rows is None:
        return None

    def was_on(row):
        old = before.get(str(row.get("id")))
        return old is not None and old.get("enabled", True) is True and (
            old.get("company") == row.get("company") or bool(row.get("official_domain")) and old.get("official_domain") == row["official_domain"])
    return [r for r in rows if r.get("enabled", True) is not False and not was_on(r)]


def employer_name(row: dict, most: int) -> str:
    """A name from the list as the owner gets to see it: one short line without quotes, so it cannot pass for the robot's own words."""
    name = " ".join(re.sub(r"[^\w .,&()+'’/-]", " ", show(str(row.get("company") or row.get("id") or "no name"))).split())
    return name if len(name) <= most else name[:most - 3].rstrip() + "..."


def new_employers_words(new: list) -> str:
    """How many and which. All the names are in the evidence."""
    names = ", ".join(f'"{employer_name(r, 28)}"' for r in new[:3])
    return (f"{RULES['new_employer']['why']} This change puts {len(new)} on it: {names}"
            + (f" and {len(new) - 3} more." if len(new) > 3 else "."))


def by_improver(files: dict, base: str, ref: str) -> bool:
    """Whether the improver made this, or a part of it. Its branch says so, and so does a new note, also when the work was saved under an
    ordinary name. Work of a waiting improver branch may also be inside another chat's save: then it would go in together with that one."""
    start, _, name = ref.partition("chat/")
    if f"chat/{name}".startswith(IMPROVER) or any(p.startswith(NOTES) and f["new"] for p, f in files.items()):
        return True
    inside = git("for-each-ref", "--format=%(refname)", "--merged", ref, "--no-merged", base, f"{start}chat/").split() if name else []
    return any(r.startswith(start + IMPROVER) for r in inside)


def read_note(text: str) -> tuple:
    """({heading: text}, what is wrong with it or "") of an improver's note: a "Problem:" line and the three headings, each with words under it."""
    parts = {m[1].strip().lower(): m[2] for m in re.finditer(r"^##[ \t]+([^\n]+?)[ \t]*$\n?(.*?)(?=^##[ \t]|\Z)", text.replace("\r\n", "\n"), re.M | re.S)}
    said = {h: " ".join(HIDDEN.sub("", re.sub(r"[\x00-\x1f\x7f]", " ", parts.get(h.lower(), ""))).split())[:900] for h in NOTE_PARTS}
    missing = [h for h in NOTE_PARTS if not re.search(r"\w", said[h])]
    return said, (f"nothing under: {', '.join(missing)}" if missing else "" if PROBLEM.search(text) else "no line \"Problem: cause | system\"")


def note_problem(files: dict) -> tuple:
    """(the note's file, what is wrong with it or "")"""
    notes = sorted(p for p, f in files.items() if f["new"] and NOTE.fullmatch(p))
    if len(notes) != 1:
        return NOTES, f"{len(notes) or 'no'} new notes (docs/improvements/2027-01-04-short-name.md), and there must be one"
    return notes[0], read_note(git("show", f":{notes[0]}"))[1]


def check(base: str, ref: str = "", improver: bool | None = None) -> list:
    """The flags of what is staged. ref: the branch it comes from, when there is one. improver: whether the improver made it, when that is known."""
    files = changes(base)
    hosts = known_hosts(base)
    found: dict = {}
    words: dict = {}
    improver = by_improver(files, base, ref) if improver is None else improver

    def flag(rule: str, path: str, number: int = 0, text: str = "") -> None:
        evidence = found.setdefault(rule, [])
        if len(evidence) < 6 and not any(e["file"] == path and e["line"] == number for e in evidence):
            evidence.append({"file": path, "line": number, "text": show(text)})
        if improver and rule in ("security_files", "instructions"):
            flag("improver_lock", path)

    removed_tests = added_tests = 0
    for path, f in files.items():
        if path.startswith("tests/"):
            removed_tests += sum(bool(TEST_DEF.search(t)) for _, t in f["removed"])
            added_tests += sum(bool(TEST_DEF.search(t)) for _, t in f["added"])
        # the improver's own tests go in new files: one more line can switch an old test off
        if improver and (path in MERGE_RULES + IMPROVER_EYES or path.startswith(("tests/", "e2e/")) and not f["new"]):
            flag("improver_lock", path)
        if f["link"] or not NAME.fullmatch(path):
            flag("disguised", path)
        if path.rpartition("/")[2] == ".gitattributes":        # can leave files out of the tests, or hide what changed in them
            flag("security_files", path)
        if path.startswith(SKIP) and not path.endswith(PROGRAM):
            continue
        if path in INSTRUCTIONS or path.startswith(INSTRUCTION_DIRS):
            flag("instructions", path)
        is_test = path.startswith("tests/") or ".test." in path or path.endswith(("/test.mjs", "_test.py"))
        if path in SECURITY_FILES or (path.startswith("reports/") and not path.endswith(".md")) or (
                path == "scripts/build_site.py" and any("CSP" in t or "policy" in t or "-src" in t
                                                        for _, t in f["added"] + f["removed"])):
            flag("security_files", path)
        if PACKAGES.search(path):
            flag("packages", path, *(f["added"][0] if f["added"] else (0, "")))
        if f["binary"]:
            flag("binary", path)
            continue
        is_code = path.endswith(CODE) or path.startswith("scripts/")
        for number, text in f["added"]:
            if HIDDEN.search(text) or (is_code and len(text) > 2000):
                flag("hidden", path, number, text)
            if is_code and is_test and path not in RULE_FILES and PROJECT_KEYS.search(text):
                flag("secrets", path, number, text)
            if not is_code or path in RULE_FILES or is_test:       # tests run in a sealed container
                continue
            if SECRET.search(text):
                flag("secrets", path, number, text)
            if RUN.search(text):
                flag("run_code", path, number, text)
            if INSTALL.search(text) and path.endswith((".sh", ".yml", ".yaml", ".py", ".mjs", ".js")):
                flag("packages", path, number, text)
            if path.startswith(FACING) and not (LINK_ONLY.search(text) and "src=" not in text):
                for host in URL.findall(text):
                    host = host.lower()
                    if host not in hosts and host not in OWN_HOSTS and not host.endswith((".example", "example.com",
                                                                                          "example.org")):
                        flag("new_site", path, number, text)
    if removed_tests > added_tests:
        found["tests_removed"] = [{"file": "tests/", "line": 0,
                                   "text": f"{removed_tests} tests removed, {added_tests} added"}]
    new = new_employers(base) if "sources.json" in files else []
    if new is None:
        flag("new_employer", "sources.json", 0, "The employer list cannot be read.")
    elif new:
        words["new_employer"] = new_employers_words(new)
        found["new_employer"] = [{"file": "sources.json", "line": 0, "text": f"{len(new)} new on the site:"}] + [
            {"file": "sources.json", "line": 0, "text": show(f"{employer_name(r, 70)} ({r.get('official_domain') or 'no website'})")} for r in new[:200]]
    if improver:
        note, wrong = note_problem(files)
        flag("improver", note)
        if wrong:
            flag("improver_no_note", note, 0, wrong)
        if new != []:
            flag("improver_lock", "sources.json", 0, "puts employers on the site")
    order = list(RULES)
    return [{"id": rule, **{k: RULES[rule][k] for k in ("level", "title", "why", "check", "advice")}, **({"why": words[rule]} if rule in words else {}),
             "evidence": evidence} for rule, evidence in sorted(found.items(), key=lambda kv: order.index(kv[0]))]


def improver_problems(base: str) -> list:
    """Why the improver may not send what is staged: no good note, or something only the owner changes. The merge robot looks again."""
    return [f"{f['title']}: {e['file']} {e['text']}".rstrip() for f in check(base, improver=True) if f["id"] in ("improver_no_note", "improver_lock")
            for e in f["evidence"]]


def note_of(sha: str, changed: list) -> dict:
    """{"note": ...} for the dashboard, when the change holds an improver's note: {"file", "parts": [[heading, text], ...]}. The improver wrote it."""
    file = next((p for p in changed if NOTE.fullmatch(p)), None)
    try:
        said = read_note(git("show", f"{sha}:{file}"))[0] if file else {}
    except subprocess.CalledProcessError:                # the note was taken away
        said = {}
    parts = [[heading, text] for heading, text in said.items() if text]
    return {"note": {"file": file, "parts": parts}} if parts else {}


def item(branch: str, sha: str, kind: str, subject: str, flags: list, details: list) -> dict:
    title, summary = KINDS.get(kind, KINDS["other"])
    try:
        changed = git("diff", "--name-only", "--no-renames", f"origin/main...{sha}").split()
    except subprocess.CalledProcessError:
        changed = []
    note = note_of(sha, changed)
    if note:                                             # also among the details, for a chat that looks at the list
        details = [*details, *(line for heading, text in note["note"]["parts"] for line in textwrap.wrap(f"{heading}: {text}", 150))]
    return {"branch": branch, "sha": sha, "kind": kind if kind in KINDS else "other", "title": title,
            "summary": summary, "subject": show(subject)[:200], "flags": flags,
            "details": [show(d) for d in details[:30]], "files": changed[:40], "more_files": max(0, len(changed) - 40),
            "can_accept": kind in CAN_ACCEPT, "can_reject": True, **note,
            "changes_url": f"https://github.com/{REPO}/compare/main...{sha}",
            "pr_url": f"https://github.com/{REPO}/compare/main...{branch}?expand=1"}


def signature(message: str, key: str | None = None) -> str:
    key = os.environ.get("REVIEW_KEY", "") if key is None else key
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest() if key else ""


def queue(items: list) -> str:
    payload = json.dumps({"made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "items": items},
                         ensure_ascii=True, separators=(",", ":"))
    return json.dumps({"payload": payload, "signature": signature("queue|" + payload)}, indent=1) + "\n"


def still_there(items: list, branches) -> list:
    return [i for i in items if i["branch"] in branches]


def refresh(tries: int = 5) -> str:
    """Take branches that are gone (just rejected) off the published list, without waiting for the merge robot, which can be busy
    for a long time (2026-12-29: rejected changes stayed on the dashboard, as if the button did not work). Returns what was done.
    A list that REVIEW_KEY did not sign is never touched: signing it here would make a forged list look real."""
    def run(*args, **more):
        return subprocess.run(["git", "-c", "user.name=jologuevarra555-hue", "-c",
                               "user.email=316733398+jologuevarra555-hue@users.noreply.github.com", *args],
                              check=True, capture_output=True, text=True, encoding="utf-8", **more).stdout
    for _ in range(tries):
        run("fetch", "-q", "--depth=1", "origin", "+refs/heads/review-queue:refs/remotes/origin/review-queue")
        old = run("rev-parse", "refs/remotes/origin/review-queue").strip()
        try:
            was = json.loads(run("show", f"{old}:queue.json"))
            good = signature("queue|" + was["payload"])
            if not good or not hmac.compare_digest(good, was["signature"]):
                return "The review list is not signed with this key, so it was left alone."
            items = json.loads(was["payload"])["items"]
        except (ValueError, KeyError, TypeError):
            return "The review list could not be read, so it was left alone."
        branches = {line.split("refs/heads/", 1)[1] for line in run("ls-remote", "origin", "refs/heads/chat/*").splitlines()}
        left = still_there(items, branches)
        if len(left) == len(items):
            return "The review list is up to date."
        blob = run("hash-object", "-w", "--stdin", input=queue(left)).strip()
        tree = run("mktree", input=f"100644 blob {blob}\tqueue.json\n").strip()
        new = run("commit-tree", tree, "-p", old, "-m", f"Review queue: {len(left)} waiting").strip()
        try:
            run("push", "-q", "origin", f"{new}:refs/heads/review-queue")
            return f"Took {len(items) - len(left)} off the review list; {len(left)} left."
        except subprocess.CalledProcessError:         # the robot or another decision was first: look again
            time.sleep(1)
    return "The review list kept changing; the merge robot will update it."


def up_to_date(old: str, new: str) -> bool:
    """Whether the published list (old) already says this and carries a signature of the key in use now. After the owner makes a new
    REVIEW_KEY the same list must be signed again, or the dashboard refuses it (2026-12-27)."""
    try:
        was, now = json.loads(old), json.loads(new)
        good = signature("queue|" + was["payload"])
        return bool(good) and hmac.compare_digest(good, was["signature"]) \
            and json.loads(was["payload"])["items"] == json.loads(now["payload"])["items"]
    except (ValueError, KeyError, TypeError):
        return False


def failed_tests(text: str) -> list:
    """The entries of a published list for branches whose tests failed. None from a list that REVIEW_KEY did not sign."""
    try:
        was = json.loads(text)
        good = signature("queue|" + was["payload"])
        if not good or not hmac.compare_digest(good, was["signature"]):
            return []
        return [i for i in json.loads(was["payload"])["items"] if i["kind"] == "tests"]
    except (ValueError, KeyError, TypeError):
        return []


def verify(decision: str, branch: str, sha: str, given: str) -> bool:
    key = os.environ.get("REVIEW_KEY", "")
    if len(key) < 32 or decision not in ("accept", "reject") or not BRANCH_RE.fullmatch(branch) \
            or not SHA_RE.fullmatch(sha) or ".." in branch:
        return False
    return hmac.compare_digest(signature(f"decision|{decision}|{branch}|{sha}", key), given.strip().lower())


def _read_json(path: str, default):
    if path in ("", "-") or not os.path.exists(path):
        return default
    text = open(path, encoding="utf-8", errors="replace").read()
    try:
        return json.loads(text) if text.strip() else default
    except json.JSONDecodeError:
        return text.splitlines()


def main(argv: list) -> int:
    if argv[:1] == ["flags"] and len(argv) in (2, 3):
        print(json.dumps(check(*argv[1:])))
    elif argv[:1] == ["improver"] and len(argv) == 2:
        problems = improver_problems(argv[1])
        print("\n".join(problems) or "The note is complete and nothing the owner guards was touched.")
        return 1 if problems else 0
    elif argv[:1] == ["item"] and len(argv) == 7:
        _, branch, sha, kind, subject, flags, details = argv
        details_value = _read_json(details, [])
        print(json.dumps(item(branch, sha, kind, subject, _read_json(flags, []),
                              details_value if isinstance(details_value, list) else [str(details_value)])))
    elif argv[:1] == ["queue"] and len(argv) in (2, 3):
        lines = open(argv[1], encoding="utf-8").read().splitlines() if os.path.exists(argv[1]) else []
        items = [json.loads(line) for line in lines if line.strip()]
        if len(argv) == 3:
            items = still_there(items, Path(argv[2]).read_text(encoding="utf-8").split())
        sys.stdout.write(queue(items))
    elif argv == ["failed-tests"]:
        for entry in failed_tests(sys.stdin.read()):
            print(json.dumps(entry))
    elif argv == ["refresh"]:
        print(refresh())
    elif argv[:1] == ["up-to-date"] and len(argv) == 3:
        return 0 if up_to_date(*(Path(p).read_text(encoding="utf-8") for p in argv[1:])) else 1
    elif argv[:1] == ["verify"] and len(argv) == 5:
        if verify(*argv[1:]):
            return 0
        print("The decision is not signed by the dashboard (or REVIEW_KEY is missing). Nothing was changed.")
        return 1
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
