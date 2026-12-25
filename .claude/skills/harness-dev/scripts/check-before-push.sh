#!/usr/bin/env bash
# push の前の軽い検査。1 つでも落ちたら終了 1。push はしない（push は safe-push.sh が、この検査の後に打つ）。
# 汎用版の作業の場所（worktree）か、案件のリポジトリの clone で回す。テストの後に続けて回してよい（書き換えも送り出しもしない）。
# 使い方: bash .claude/skills/harness-dev/scripts/check-before-push.sh
#
# 見るもの（基準は origin/main。HARNESS_BASE で変えられる）:
#   1. 足した行に衝突の印（<<<<<<< ======= >>>>>>>）が無い
#   2. 足した行に公開してはいけない文字が無い: 手元のパス（ホームや一時の置き場の絶対パス）・メールアドレス、
#      と HARNESS_PRIVATE_WORDS_FILE（1 行 1 語。リポジトリの外に置く）に書いた語（個人名・社内の呼び名など）
#   3. bin/build_docs.py があれば --check が通る（docs の md と HTML の食い違いが無い）。無くて .harness/lock.yaml がある
#      案件のリポジトリは飛ばしたと出す。どちらも無い場所（cd し忘れて別のリポジトリにいる）は落とす
#   4. 雛形の元（payload/templates・payload/docs）を変えたときは blank_templates.py --check が通る
#   5. payload/tools/methods.py があれば --check が通る（方法の台帳）
#   6. payload を変えたときは、新しい項目・文書・番号の一覧への載せ忘れが無い。回すのは印 @pytest.mark.listing の付いたテストだけ
#      （足すときはテストに印を付ける。この台本は直さない）。目安の 30 秒（HARNESS_LISTING_SECONDS）を超えたら知らせる（止めない）
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"   # 下のフォルダから回しても、有無で飛ばす検査が黙って抜けないようにする
base=${HARNESS_BASE:-origin/main}
git fetch -q origin || echo "check-before-push: fetch できなかった。手元の $base で比べる" >&2
ng=0
log=$(mktemp)
trap 'rm -f "$log"' EXIT
added=$(git diff "$base"...HEAD | grep -E '^\+' | grep -vE '^\+\+\+ ' || true)
if echo "$added" | grep -qE '^\+(<<<<<<<|=======$|>>>>>>>)'; then
  echo "check-before-push: 衝突の印が残っている" >&2; ng=1
fi
# 手元のパスの形は、この台本そのものが引っかからないように切って組む
# 絶対パスの頭だけを見る（.claude/state の下の tmp のような、相対のパスの中の tmp は数えない）
home_pat='(^|[^A-Za-z0-9_./-])/'"home"'/[a-z]'; tmp_pat='(^|[^A-Za-z0-9_./-])/'"tmp"'/[a-zA-Z]'; mail_pat='[A-Za-z0-9._%+-]+@(gmail|yahoo|outlook|hotmail|icloud)\.'
if echo "$added" | grep -E "$home_pat|$tmp_pat|$mail_pat" >/dev/null; then
  echo "check-before-push: 公開してはいけない文字（手元のパス・メール）がある:" >&2
  echo "$added" | grep -nE "$home_pat|$tmp_pat|$mail_pat" | head -5 >&2; ng=1
fi
if [ -n "${HARNESS_PRIVATE_WORDS_FILE:-}" ] && [ -s "$HARNESS_PRIVATE_WORDS_FILE" ]; then
  if echo "$added" | grep -qF -f "$HARNESS_PRIVATE_WORDS_FILE"; then
    echo "check-before-push: 公開しない語の一覧（HARNESS_PRIVATE_WORDS_FILE）の語がある" >&2; ng=1
  fi
fi
if [ -f bin/build_docs.py ]; then
  if ! uv run python bin/build_docs.py --check >"$log" 2>&1; then
    echo "check-before-push: build_docs が古い。uv run python bin/build_docs.py で作り直す" >&2; tail -3 "$log" >&2; ng=1
  fi
elif [ -f .harness/lock.yaml ]; then
  echo "check-before-push: 案件のリポジトリ（bin/build_docs.py が無い）なので build_docs の検査は飛ばした" >&2
else
  echo "check-before-push: 汎用版でも案件でもない場所（bin/build_docs.py も .harness/lock.yaml も無い）。作業の場所に cd して回し直す" >&2; ng=1
fi
if [ -f payload/tools/blank_templates.py ] && git diff --name-only "$base"...HEAD | grep -qE '^payload/(templates|docs)/|blank_templates'; then
  if ! timeout 580 uv --project payload run python payload/tools/blank_templates.py --check >"$log" 2>&1; then
    echo "check-before-push: blank_templates --check が 0 件でない" >&2; tail -3 "$log" >&2; ng=1
  fi
fi
if [ -f payload/tools/methods.py ]; then
  if ! uv --project payload run python payload/tools/methods.py --check >"$log" 2>&1; then
    echo "check-before-push: methods --check が通らない" >&2; tail -5 "$log" >&2; ng=1
  fi
fi
if ! git diff --quiet "$base"...HEAD -- payload; then
  # 印のあるファイルだけを渡す（全部のテストを読み込むと、それだけで時間がかかる）
  mapfile -t listing < <(cd payload && grep -rl --include='test_*.py' 'pytest\.mark\.listing' tests/tools 2>/dev/null | sort)
  if [ ${#listing[@]} -gt 0 ]; then
    limit=${HARNESS_LISTING_SECONDS:-30}; start=$SECONDS
    if ! (cd payload && timeout 300 uv run pytest -q -rfE -p no:cacheprovider -m listing "${listing[@]}") >"$log" 2>&1; then
      echo "check-before-push: 一覧への載せ忘れがある（か、一覧のテストを回せなかった）。落ちたテストの文が、足す場所を書いている" >&2
      grep -E '^(E  +[A-Za-z]*(Error|Exception)|FAILED|ERROR)' "$log" | cut -c1-400 | head -12 >&2 || tail -5 "$log" >&2
      ng=1
    else
      echo "check-before-push: 一覧への載せ忘れは無い（$((SECONDS - start)) 秒）" >&2
    fi
    if [ $((SECONDS - start)) -gt "$limit" ]; then
      echo "check-before-push: 一覧のテストが $((SECONDS - start)) 秒かかり、目安の $limit 秒を超えた。PC が混んでいなければ、重いテストの印 listing を外して CI に任せる" >&2
    fi
  fi
fi
[ $ng -eq 0 ] || { echo "check-before-push: 落ちた。直してから回し直す（push しない）" >&2; exit 1; }
echo "check-before-push: 検査は通った" >&2
