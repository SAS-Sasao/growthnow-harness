#!/usr/bin/env bash
# 手元で回すテストファイルを選んで 1 行ずつ出す。汎用版の作業の場所（worktree の根）で回す。
# 使い方: bash .claude/skills/harness-dev/scripts/changed-tests.sh [基準。既定 origin/main]
#
# 出すもの:
#   1. 変えたテストファイル（payload/tests/**.py・tests/**.py）
#   2. 変えた payload/tools/<道具>.py・bin/<道具>.py を import するか、tools/<道具>.py・bin/<道具>.py・<道具>. で名指しするテストファイル
#   3. 変えたデータ（.yaml・.yml・.json）のファイル名を書いているテストファイル
# 当たるファイルが全体の 3 割を超えるときは、手元で回す意味が薄い（全件は CI が回す）。
# そのときは 1 と test_<道具>.py だけを出し、残りは CI に任せる旨を標準エラーに出す。
# 当たるテストが無いときは何も出さず、その旨を標準エラーに出して 0 で終わる。
set -euo pipefail
base=${1:-origin/main}
changed=$( (git diff --name-only "$base"...HEAD; git diff --name-only; git diff --name-only --cached) | sort -u)
mods=$(echo "$changed" | grep -E '^payload/tools/[^/]+\.py$|^bin/[^/]+\.py$' | xargs -r -n1 basename | sed 's/\.py$//' || true)
own=$(echo "$changed" | grep -E '^payload/tests/.*\.py$|^tests/.*\.py$' || true)
data=$(echo "$changed" | grep -E '\.(ya?ml|json)$' | xargs -r -n1 basename | sort -u || true)
for d in $data; do
  own="$own
$(grep -rlF "$d" payload/tests tests --include='*.py' 2>/dev/null || true)"
done
wide=$( { echo "$own"; for m in $mods; do grep -rlE "(import|from)[^#]*\b${m}\b|tools/${m}\.py|bin/${m}\.py|\b${m}\." payload/tests tests --include='*.py' 2>/dev/null || true; done; } \
  | sort -u | while read -r f; do if [ -f "$f" ]; then echo "$f"; fi; done)
total=$(find payload/tests tests -name 'test_*.py' 2>/dev/null | wc -l)
n=$(echo "$wide" | grep -c . || true)
if [ "$total" -gt 0 ] && [ $((n * 10)) -gt $((total * 3)) ]; then
  echo "changed-tests: 当たるテストが ${n}/${total} ファイルで 3 割を超える。手元は変えたテストと test_<道具>.py だけにし、残りは CI に任せる" >&2
  { echo "$own"; for m in $mods; do find payload/tests tests -name "test_${m}.py" 2>/dev/null; done; } \
    | sort -u | while read -r f; do if [ -f "$f" ]; then echo "$f"; fi; done
elif [ "$n" -eq 0 ]; then
  echo "changed-tests: 当たるテストは無い（手元で回すテストは無い。全件は CI が回す）" >&2
else
  echo "$wide"
fi
