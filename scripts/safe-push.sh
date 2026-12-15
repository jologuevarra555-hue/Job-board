#!/usr/bin/env bash
# Save for Job Finder. Chats NEVER push to main directly.
# Usage: scripts/safe-push.sh "what changed"
# It saves your work to its own branch (chat/...). A GitHub Action (scripts/auto-merge.sh)
# merges it into main one at a time, numbers the build and runs the tests.
# Several chats can do this at the same time without cancelling each other.
set -u
MSG="${1:-}"
[ -z "$MSG" ] && { echo "Usage: scripts/safe-push.sh \"what changed\""; exit 1; }
cd "$(git rev-parse --show-toplevel)" || exit 1

# every commit is made as the owner, with no extra attribution lines
git config user.name  "jologuevarra555-hue"
git config user.email "316733398+jologuevarra555-hue@users.noreply.github.com"

# never save private data: private/ and local/ are in .gitignore, this is a second guard
git -c advice.addIgnoredFile=false add -A -- . ':!*__pycache__*' ':!*.pyc' ':!private/**' ':!local/**' ':!e2e-output/**'
if ! git diff --cached --quiet; then git commit -q -m "wip: $MSG" || exit 1; fi
git fetch -q origin main || { echo "Could not reach GitHub"; exit 1; }
if [ "$(git rev-list --count origin/main..HEAD)" = "0" ]; then echo "Nothing new to push."; exit 0; fi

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

BR="chat/$(date +%m%d-%H%M%S)-$RANDOM"
MINE=$(git rev-parse HEAD)
git push -q origin "HEAD:refs/heads/$BR" || { echo "Push failed"; exit 4; }
echo "Saved to $BR. GitHub is testing it and merging it into main..."

for i in $(seq 1 150); do   # wait up to ~12 minutes (one test run takes about 4; a red main needs a second)
  sleep 5
  # Ask GitHub itself whether the branch is still waiting: a fresh clone (git clone --depth 1) tracks only main, so a
  # local origin/chat/... ref never exists and must not be read as "merged". Exit code 2 = the branch is gone.
  git ls-remote -q --exit-code origin "refs/heads/$BR" >/dev/null 2>&1
  [ $? -eq 2 ] || continue
  sleep 4; git fetch -q origin main 2>/dev/null       # let main finish updating
  # builds are squashed, so the saved commit itself is never in main: look for the build that names this branch
  if git log origin/main -n 200 --format=%b | grep -qxF "From $BR" || git merge-base --is-ancestor "$MINE" origin/main 2>/dev/null; then
    N=$(git log origin/main --format=%s | grep -io '^build [0-9]*' | grep -o '[0-9]*' | sort -n | tail -1)
    git reset -q --hard origin/main                     # only now: main holds this work
    echo "MERGED into main (latest is Build $N)."; exit 0
  fi
  echo "STOP: $BR is gone from GitHub but main does not contain this work. Your copy here was left as it is."
  echo "Check the Auto merge run in the Actions tab."; exit 5
done
echo "Still waiting: $BR is queued. It merges automatically; if it never does, check the Actions tab (a red run = conflict or failed test)."; exit 0
