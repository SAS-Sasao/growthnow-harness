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
#   6. 新しい項目・文書・番号の一覧への載せ忘れが無い。回すのは印 @pytest.mark.listing の付いたテストだけ（足すときはテストに
#      印を付ける。この台本は直さない）。payload を変えたときは payload/tests/tools と tests/harness の、bin か tests/harness だけを
#      変えたときは tests/harness のものを回す。payload を変えたのに payload の印が 1 つも無ければ落とす。
#      目安の 30 秒（HARNESS_LISTING_SECONDS）を超えたら知らせる（止めない）。300 秒（HARNESS_LISTING_TIMEOUT）で打ち切って落とす
# 途中で止める（Ctrl+C・SIGTERM）と、回している検査も一緒に止めて、0 以外（130・143）で終わる。続きの検査へは進まない
# commit していない変更（payload・bin・tests）があれば知らせる（止めない。テストは作業中のファイルを読む）
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"   # 下のフォルダから回しても、有無で飛ばす検査が黙って抜けないようにする
top=$PWD
base=${HARNESS_BASE:-origin/main}
# 検査を 1 つ回す（$1 = 打ち切る秒）。timeout は検査を自分の組で動かすので、端末の Ctrl+C が検査に届かない。裏で回して待ち、
# 止める合図はこの台本が受けて組の全体へ渡す。検査が起こした処理が残らないよう、打ち切りと中断の後は組ごと止める
exec 3>&2   # 検査の出力をファイルへ向けている間も、止めた知らせを画面に出す
child=""
limited() {
  local rc=0
  timeout --kill-after=10 "$@" 3>&- & child=$!
  wait "$child" || rc=$?
  if [ $rc -ge 124 ]; then kill -KILL -- "-$child" 2>/dev/null || true; fi
  child=""
  return $rc
}
stop() {   # $1 = 終わりの値
  trap '' INT TERM HUP
  if [ -n "$child" ]; then
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" 2>/dev/null || true
    kill -KILL -- "-$child" 2>/dev/null || true
  fi
  echo "check-before-push: 途中で止めた。検査は終わっていない（push しない）" >&3
  exit "$1"
}
trap 'stop 129' HUP; trap 'stop 130' INT; trap 'stop 143' TERM
# fetch も中断と打ち切りの中で回す（裏で回すので端末には聞けない。認証を聞かれる形は失敗にして、手元の基準で比べる）
GIT_TERMINAL_PROMPT=0 limited "${HARNESS_FETCH_TIMEOUT:-60}" git fetch -q origin || echo "check-before-push: fetch できなかった。手元の $base で比べる" >&2
dirty=$(git status --porcelain -- payload bin tests)
if [ -n "$dirty" ]; then
  echo "check-before-push: commit していない変更がある。検査は作業中のファイルを読むので、送る中身と結果が違うことがある:" >&2
  echo "$dirty" | head -5 >&2
fi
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
  if ! limited 300 uv run python bin/build_docs.py --check >"$log" 2>&1; then
    echo "check-before-push: build_docs が古い。uv run python bin/build_docs.py で作り直す" >&2; tail -3 "$log" >&2; ng=1
  fi
elif [ -f .harness/lock.yaml ]; then
  echo "check-before-push: 案件のリポジトリ（bin/build_docs.py が無い）なので build_docs の検査は飛ばした" >&2
else
  echo "check-before-push: 汎用版でも案件でもない場所（bin/build_docs.py も .harness/lock.yaml も無い）。作業の場所に cd して回し直す" >&2; ng=1
fi
# 一覧への載せ忘れ。数分かかる blank_templates --check より前に回して、早く知らせる
# 印のあるファイルだけを渡す（全部のテストを読み込むと、それだけで時間がかかる）
marked() { grep -rl --include='test_*.py' 'pytest\.mark\.listing' "$1" 2>/dev/null | sort; }
run_listing() {   # $1 = pytest を打つフォルダ、残り = テストのファイル
  local rc=0
  cd "$1"; shift
  limited "${HARNESS_LISTING_TIMEOUT:-300}" uv run pytest -q -rfE -p no:cacheprovider -m listing "$@" >"$log" 2>&1 || rc=$?
  cd "$top"
  [ $rc -ne 0 ] || return 0
  echo "check-before-push: 一覧への載せ忘れがある（か、一覧のテストを回せなかった）。落ちたテストの文が、足す場所を書いている" >&2
  # 同じ理由は 1 回だけ出す（組み合わせで回るテストは同じ行が何十も並び、ほかのテストの理由が押し出される）
  grep -E '^(E  +[A-Za-z]*(Error|Exception)|FAILED|ERROR)' "$log" | cut -c1-400 | awk '!seen[$0]++' | head -12 >&2 || tail -5 "$log" >&2
  return 1
}
in_payload=(); in_root=()
if ! git diff --quiet "$base"...HEAD -- payload; then
  mapfile -t in_payload < <(cd payload && marked tests/tools)
  if [ ${#in_payload[@]} -eq 0 ]; then
    echo "check-before-push: payload を変えたのに、印 listing の付いたテストが 1 つも無い（payload/tests/tools。印の名前か置き場が変わった）" >&2; ng=1
  fi
fi
if ! git diff --quiet "$base"...HEAD -- payload bin tests/harness; then
  mapfile -t in_root < <(marked tests/harness)
fi
if [ $((${#in_payload[@]} + ${#in_root[@]})) -gt 0 ]; then
  limit=${HARNESS_LISTING_SECONDS:-30}; start=$SECONDS; lost=0
  if [ ${#in_payload[@]} -gt 0 ]; then run_listing payload "${in_payload[@]}" || lost=1; fi
  if [ ${#in_root[@]} -gt 0 ]; then run_listing . "${in_root[@]}" || lost=1; fi
  if [ $lost -eq 0 ]; then echo "check-before-push: 一覧への載せ忘れは無い（$((SECONDS - start)) 秒）" >&2; else ng=1; fi
  if [ $((SECONDS - start)) -gt "$limit" ]; then
    echo "check-before-push: 一覧のテストが $((SECONDS - start)) 秒かかり、目安の $limit 秒を超えた。PC が混んでいなければ、重いテストの印 listing を外して CI に任せる" >&2
  fi
fi
if [ -f payload/tools/blank_templates.py ] && git diff --name-only "$base"...HEAD | grep -qE '^payload/(templates|docs)/|blank_templates'; then
  if ! limited 580 uv --project payload run python payload/tools/blank_templates.py --check >"$log" 2>&1; then
    echo "check-before-push: blank_templates --check が 0 件でない" >&2; tail -3 "$log" >&2; ng=1
  fi
fi
if [ -f payload/tools/methods.py ]; then
  if ! limited 300 uv --project payload run python payload/tools/methods.py --check >"$log" 2>&1; then
    echo "check-before-push: methods --check が通らない" >&2; tail -5 "$log" >&2; ng=1
  fi
fi
[ $ng -eq 0 ] || { echo "check-before-push: 落ちた。直してから回し直す（push しない）" >&2; exit 1; }
echo "check-before-push: 検査は通った" >&2
