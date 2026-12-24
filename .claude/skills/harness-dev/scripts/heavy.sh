#!/usr/bin/env bash
# 重い処理（pytest・tools/render.py・visual_check・build_docs・docker compose）の同時の本数を、PC の余裕に合わせて絞る。
# 使い方: bash .claude/skills/harness-dev/scripts/heavy.sh <コマンド...>   終了コードは中のコマンドのもの。
#
# 置き場: 環境変数 HARNESS_LOCK_DIR（既定 ${XDG_STATE_HOME:-$HOME/.local/state}/harness-dev）。
#   同じ PC で並んで動く担当は、同じ置き場を使うこと（置き場が違うと列が分かれ、絞りが効かない）。
#   limits     "枠の数 空きメモリGB 負荷" を 1 行ずつ。条件を満たす最大の枠の数を使う。無ければ 3 3 28 と 6 5 20
#   winfree    （任意）ホスト側の空きメモリ GB を外の見張りが書く。4 未満なら始めない・6 未満なら 3 本まで。古い（6 分超）なら見ない
#   timing.tsv 待ちと実行の秒の記録（待ち ÷ 実行で列の詰まりを測る）
#
# 決め:
#   - payload の中で、ファイル・-k・::・tests/ の名指しの無い pytest（全件）は止める（終了 3）。全件は CI が回す。
#     どうしても全件が要るときだけ HEAVY_FULL=1 を付け、理由を報告に書く
#   - 数秒で終わる処理（リポジトリの根の pytest でファイルを名指ししたもの・HEAVY_FAST=1）は速い列（2 本）に並べ、長い処理の後ろで待たせない
#   - 置き場が作業場所（git の作業ツリーか .git）の中なら止める（終了 4）。担当ごとに列が分かれ、PC 全体の絞りが効かなくなるため
#   - 待つ順は来た順（queue の札。先頭の札だけが枠を取りにいく）
if [ -z "${HARNESS_LOCK_DIR:-}" ]; then
  echo "heavy.sh: 並びの置き場（HARNESS_LOCK_DIR）の指定が無い。既定の置き場を使う。ほかの担当と並ぶときは統括が渡す置き場を使う（作業場所の中に作らない）" >&2
fi
L=${HARNESS_LOCK_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/harness-dev}
inside() { case "$1/" in "$2"/*) return 0;; esac; return 1; }
if top=$(git rev-parse --show-toplevel 2>/dev/null); then
  mkdir -p "$L"; real=$(cd "$L" && pwd -P); gd=$(cd "$(git rev-parse --git-common-dir)" && pwd -P)
  if inside "$real" "$(cd "$top" && pwd -P)" || inside "$real" "$gd"; then
    echo "heavy.sh: 並びの置き場（$L）が作業場所の中にある。ほかの担当と同じ列に並ばない。統括が渡した置き場をそのまま使う（並びの置き場への書き込みは『作業場所の外を変えない』に当たらない）" >&2
    exit 4
  fi
fi
Q=$L/queue
mkdir -p "$Q"
at_root() { [ -d payload ] && [ -f harness.yaml ]; }
is_pytest() { printf '%s\n' "$@" | grep -qx pytest; }
log() { printf "%s\t%s\t%s\n" "$(date +%F_%T)" "$PWD" "$*" >> "$L/timing.tsv"; }
host_free() { if [ -f "$L/winfree" ] && [ $(( $(date +%s) - $(stat -c %Y "$L/winfree") )) -lt 360 ]; then cut -d. -f1 "$L/winfree"; fi; }

# pytest がファイル・-k・ノードを名指ししているか
narrowed() {
  local seen=0 a
  for a in "$@"; do
    [ "$a" = pytest ] && { seen=1; continue; }
    [ $seen = 1 ] || continue
    case "$a" in -k|--lf|--last-failed|*.py|*.py::*|*::*|tests/?*|*/tests/?*) return 0;; esac
  done
  return 1
}

if [ -z "${HEAVY_FULL:-}" ] && is_pytest "$@" && ! at_root && ! narrowed "$@"; then
  echo "heavy.sh: 手元で pytest の全件は回さない（全件は CI が回す）。changed-tests.sh が出したファイルか -k を名指しする。どうしても全件が要るときは HEAVY_FULL=1 を付け、理由を報告に書く" >&2
  log "止めた	-	rc=3	$(echo "$*" | cut -c1-160)"
  exit 3
fi

# 速い列は数秒で終わるものだけ（HEAVY_FAST=1 か、根の pytest でファイルを名指ししたもの）。
# 根の pytest の全件は 4〜5 分かかるので重い列に並ぶ
if [ -n "${HEAVY_FAST:-}" ] || { at_root && is_pytest "$@" && narrowed "$@"; }; then
  t0=$(date +%s)
  while :; do
    hf=$(host_free)
    if [ -z "$hf" ] || [ "$hf" -ge 4 ]; then
      for i in 1 2; do
        exec {fd}>"$L/fast.$i"
        if flock -n $fd; then
          t1=$(date +%s); "$@"; rc=$?; flock -u $fd
          log "待ち$((t1-t0))秒	実行$(( $(date +%s)-t1 ))秒	rc=$rc	速い列 $(echo "$*" | cut -c1-150)"
          exit $rc
        fi
        exec {fd}>&-
      done
    fi
    sleep 2
  done
fi

limits() { if [ -s "$L/limits" ]; then cat "$L/limits"; else printf '3 3 28\n6 5 20\n'; fi; }
ticket="$Q/$(date +%s%N).$$"; : > "$ticket"; t0=$(date +%s)
trap 'rm -f "$ticket"' EXIT
n=0
while :; do
  for t in "$Q"/*; do [ -e "$t" ] || continue; p=${t##*.}; kill -0 "$p" 2>/dev/null || rm -f "$t"; done
  head=$(ls "$Q" | sort | head -1)
  if [ "$Q/$head" = "$ticket" ]; then
    avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)
    load=$(cut -d' ' -f1 /proc/loadavg | cut -d. -f1)
    maxslot=0
    while read -r slots mem ld; do
      [ -z "$slots" ] && continue
      if [ "$avail" -ge "$mem" ] && [ "$load" -lt "$ld" ] && [ "$slots" -gt "$maxslot" ]; then maxslot=$slots; fi
    done < <(limits)
    hf=$(host_free)
    if [ -n "$hf" ]; then
      if [ "$hf" -lt 4 ]; then maxslot=0; elif [ "$hf" -lt 6 ] && [ "$maxslot" -gt 3 ]; then maxslot=3; fi
    fi
    for i in $(seq 1 "$maxslot"); do
      exec {fd}>"$L/heavy.$i"
      if flock -n $fd; then
        rm -f "$ticket"; trap - EXIT
        t1=$(date +%s); "$@"; rc=$?; flock -u $fd
        log "待ち$((t1-t0))秒	実行$(( $(date +%s)-t1 ))秒	rc=$rc	$(echo "$*" | cut -c1-160)"
        exit $rc
      fi
      exec {fd}>&-
    done
    sleep 3
  else
    sleep 5
  fi
  n=$((n+1))
  [ $((n % 60)) -eq 0 ] && echo "[heavy.sh] 空き待ち（前に $(ls "$Q" | sort | grep -n "${ticket##*/}" | cut -d: -f1) 番目・メモリ $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)GB・負荷 $(cut -d' ' -f1 /proc/loadavg)）" >&2
done
