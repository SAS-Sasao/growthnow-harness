#!/usr/bin/env bash
# check-before-push.sh の検査が通ったときだけ git push する。汎用版の作業の場所（worktree の根）で回す。
# 使い方: bash .claude/skills/harness-dev/scripts/safe-push.sh <git push の引数...>
#   検査だけ回すときは check-before-push.sh を使う（この台本は push の引数が要る）。
set -euo pipefail
[ $# -gt 0 ] || { echo "safe-push: push の引数が無い。検査だけなら check-before-push.sh を回す" >&2; exit 2; }
if ! bash "$(dirname "$0")/check-before-push.sh"; then
  echo "safe-push: push しない。直してから回し直す" >&2; exit 1
fi
git push "$@"
