#!/usr/bin/env bash
set -eu
cd "$(git rev-parse --show-toplevel)"
git fetch -q --prune origin '+refs/heads/main:refs/remotes/origin/main' '+refs/heads/chat/*:refs/remotes/origin/chat/*'
git merge-base --is-ancestor origin/main HEAD || { echo "Start from current main in a fresh checkout."; exit 1; }
git for-each-ref --format='%(refname)' refs/remotes/origin/chat/ | while read -r ref; do
  git log -1 --format='%h %s' "$ref"
  echo "$ref"
  git diff --name-only "origin/main...$ref" || exit 1
done
hook=$(git rev-parse --git-path hooks/pre-push)
if [ ! -e "$hook" ] && [ ! -L "$hook" ] && ! git config --get core.hooksPath >/dev/null; then
  mkdir -p "$(dirname "$hook")"
  (set -C; cat > "$hook" <<'HOOK'
#!/bin/sh
while read -r localref localsha ref old; do
  case "$ref" in
    refs/heads/main) echo "Direct main push blocked. Use scripts/safe-push.sh." >&2; exit 1 ;;
    refs/heads/chat/*)
      case "$old" in *[!0]*) echo "Queue branch already exists." >&2; exit 1 ;; esac
      python3 scripts/check_overlap.py origin/main "$localsha" || exit 1 ;;
  esac
done
HOOK
  )
  chmod +x "$hook"
fi
