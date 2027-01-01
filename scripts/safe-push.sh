#!/usr/bin/env bash
# Save for Job Finder. Chats NEVER push to main directly.
# Usage: scripts/safe-push.sh "what changed"
# It saves your work to its own branch (chat/...). A GitHub Action (scripts/auto-merge.sh)
# merges it into main one at a time, numbers the build and runs the tests.
# Several chats can do this at the same time without cancelling each other.
#
# scripts/safe-push.sh --improver "what changed" is for the weekly improver only (docs/IMPROVER.md). Its branch is named chat/improve-...,
# which always waits for the owner, and it must bring its note: docs/improvements/<date>-<short-name>.md.
set -u
IMPROVER=""; MSG=""
for word in "$@"; do
  if [ "$word" = "--improver" ]; then IMPROVER="improve-"; else MSG="${MSG:-$word}"; fi
done
[ -z "$MSG" ] && { echo "Usage: scripts/safe-push.sh [--improver] \"what changed\""; exit 1; }
cd "$(git rev-parse --show-toplevel)" || exit 1

# every commit is made as the owner, with no extra attribution lines
git config user.name  "jologuevarra555-hue"
git config user.email "316733398+jologuevarra555-hue@users.noreply.github.com"

# never save private data: private/ and local/ are in .gitignore, this is a second guard
git -c advice.addIgnoredFile=false add -A -- . ':!*__pycache__*' ':!*.pyc' ':!private/**' ':!local/**' ':!e2e-output/**'
if ! git diff --cached --quiet; then git commit -q -m "wip: $MSG" || exit 1; fi
git fetch -q origin main || { echo "Could not reach GitHub"; exit 1; }
if [ "$(git rev-list --count origin/main..HEAD)" = "0" ]; then echo "Nothing new to push."; exit 0; fi

python3 scripts/check_overlap.py origin/main HEAD || exit 2
# sources.json (the employer list) is combined employer by employer, so chats adding different ones don't clash
git config merge.employers.driver "python3 scripts/check_overlap.py merge %O %A %B"
ATTR=$(git rev-parse --git-path info/attributes)
grep -qs 'merge=employers' "$ATTR" || { mkdir -p "$(dirname "$ATTR")"; echo "/sources.json merge=employers" >>"$ATTR"; }

# bring everyone else's latest work under mine, so my branch starts from the newest main
if ! git merge -q --no-edit origin/main >/tmp/merge.err 2>&1; then
  echo "CONFLICT: another chat changed the same lines. Files:"
  git diff --name-only --diff-filter=U
  echo "Fix them (keep BOTH sides' work), then: git add <file> && git commit --no-edit, and run this script again."
  exit 2
fi

# quick local check (the server runs the full test suite)
python3 -m compileall -q pipeline scripts tests >/tmp/compile.out 2>&1 || { tail -15 /tmp/compile.out; echo "STOP: a Python file has a syntax error. Not pushed."; exit 3; }
for f in ui/*.js scripts/*.js; do
  [ -f "$f" ] || continue
  command -v node >/dev/null || break
  node --check "$f" 2>/tmp/js.err || { cat /tmp/js.err; echo "STOP: $f has a syntax error. Not pushed."; exit 3; }
done

# The improver: one good note, and nothing that only the owner changes. The merge robot checks this again and holds the save anyway.
if [ -n "$IMPROVER" ] && ! python3 scripts/review_check.py improver origin/main; then
  echo "STOP: not pushed. Put back what the improver may not change (suggest it in the note instead), complete the note, and run this script again."
  echo "Never save the improver's work without --improver."; exit 6
fi

BR="chat/$IMPROVER$(date +%m%d-%H%M%S)-$RANDOM-$RANDOM"
MINE=$(git rev-parse HEAD) || exit 1
git push -q origin "$MINE:refs/heads/$BR" || { echo "Push failed"; exit 4; }
if [ -n "$IMPROVER" ]; then
  echo "Saved to $BR. It waits for the owner (private dashboard > Code review), who sees the note. Nothing on the site has changed."; exit 0
fi
echo "Saved to $BR. GitHub is testing it and merging it into main..."

for i in $(seq 1 150); do
  sleep 5
  git ls-remote -q --exit-code origin "refs/heads/$BR" >/dev/null 2>&1
  [ $? -eq 2 ] || continue
  git fetch -q origin main || continue
  if git log origin/main -n 200 --format=%b | grep -qxF "From $BR" || git merge-base --is-ancestor "$MINE" origin/main; then
    N=$(git log origin/main --format=%s | grep -io '^build [0-9]*' | grep -o '[0-9]*' | sort -n | tail -1)
    echo "MERGED into main (latest is Build $N). Local checkout preserved. Start fresh for your next task."; exit 0
  fi
  echo "STOP: $BR disappeared without a confirmed build. Local work preserved."; exit 5
done
echo "Still waiting: $BR is queued. It merges automatically unless the safety checks hold it for the owner's review"
echo "(private dashboard > Code review), or a test fails or it conflicts (a red run in the Actions tab). Do not try to get"
echo "around a hold: tell the owner what the change does and why, so they can accept it."; exit 0
