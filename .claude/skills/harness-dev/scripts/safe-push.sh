#!/usr/bin/env bash
# push の前に軽い検査を回し、1 つでも落ちたら push しない。汎用版の作業の場所（worktree の根）で回す。
# 使い方: bash .claude/skills/harness-dev/scripts/safe-push.sh [git push の引数...]
#   引数が無ければ検査だけ回して終わる（push しない）。
#
# 見るもの（基準は origin/main。HARNESS_BASE で変えられる）:
#   1. 足した行に衝突の印（<<<<<<< ======= >>>>>>>）が無い
#   2. 足した行に公開してはいけない文字が無い: 手元のパス（ホームや一時の置き場の絶対パス）・メールアドレス、
#      と HARNESS_PRIVATE_WORDS_FILE（1 行 1 語。リポジトリの外に置く）に書いた語（個人名・社内の呼び名など）
#   3. bin/build_docs.py があれば --check が通る（docs の md と HTML の食い違いが無い）
#   4. 雛形の元（payload/templates・payload/docs）を変えたときは blank_templates.py --check が通る
#   5. payload/tools/methods.py があれば --check が通る（方法の台帳）
set -euo pipefail
base=${HARNESS_BASE:-origin/main}
git fetch -q origin || echo "safe-push: fetch できなかった。手元の $base で比べる" >&2
ng=0
log=$(mktemp)
trap 'rm -f "$log"' EXIT
added=$(git diff "$base"...HEAD | grep -E '^\+' | grep -vE '^\+\+\+ ' || true)
if echo "$added" | grep -qE '^\+(<<<<<<<|=======$|>>>>>>>)'; then
  echo "safe-push: 衝突の印が残っている" >&2; ng=1
fi
# 手元のパスの形は、この台本そのものが引っかからないように切って組む
# 絶対パスの頭だけを見る（.claude/state の下の tmp のような、相対のパスの中の tmp は数えない）
home_pat='(^|[^A-Za-z0-9_./-])/'"home"'/[a-z]'; tmp_pat='(^|[^A-Za-z0-9_./-])/'"tmp"'/[a-zA-Z]'; mail_pat='[A-Za-z0-9._%+-]+@(gmail|yahoo|outlook|hotmail|icloud)\.'
if echo "$added" | grep -E "$home_pat|$tmp_pat|$mail_pat" >/dev/null; then
  echo "safe-push: 公開してはいけない文字（手元のパス・メール）がある:" >&2
  echo "$added" | grep -nE "$home_pat|$tmp_pat|$mail_pat" | head -5 >&2; ng=1
fi
if [ -n "${HARNESS_PRIVATE_WORDS_FILE:-}" ] && [ -s "$HARNESS_PRIVATE_WORDS_FILE" ]; then
  if echo "$added" | grep -qF -f "$HARNESS_PRIVATE_WORDS_FILE"; then
    echo "safe-push: 公開しない語の一覧（HARNESS_PRIVATE_WORDS_FILE）の語がある" >&2; ng=1
  fi
fi
if [ -f bin/build_docs.py ]; then
  if ! uv run python bin/build_docs.py --check >"$log" 2>&1; then
    echo "safe-push: build_docs が古い。uv run python bin/build_docs.py で作り直す" >&2; tail -3 "$log" >&2; ng=1
  fi
fi
if [ -f payload/tools/blank_templates.py ] && git diff --name-only "$base"...HEAD | grep -qE '^payload/(templates|docs)/|blank_templates'; then
  if ! timeout 580 uv --project payload run python payload/tools/blank_templates.py --check >"$log" 2>&1; then
    echo "safe-push: blank_templates --check が 0 件でない" >&2; tail -3 "$log" >&2; ng=1
  fi
fi
if [ -f payload/tools/methods.py ]; then
  if ! uv --project payload run python payload/tools/methods.py --check >"$log" 2>&1; then
    echo "safe-push: methods --check が通らない" >&2; tail -5 "$log" >&2; ng=1
  fi
fi
[ $ng -eq 0 ] || { echo "safe-push: push しない。直してから回し直す" >&2; exit 1; }
echo "safe-push: 検査は通った" >&2
[ $# -eq 0 ] || git push "$@"
