#!/usr/bin/env bash
# 画面を通す試験（tests/e2e/）の前に、アプリを起こして見本データを入れる。毎晩の実行と手元で使う。
#   bash tools/stacks/e2e-up.sh            案件の台本 docker/e2e-up.sh があればそれを打つ。無ければ作り方の定義の入口で起こす
#   bash tools/stacks/e2e-up.sh --check    起こし方があるかだけを見る。無ければ 1 で終わる
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
if [ -f docker/e2e-up.sh ]; then
  if [ "${1:-}" = --check ]; then exit 0; fi
  exec bash docker/e2e-up.sh
fi
if uv run python tools/stacks/outside.py up "$@"; then exit 0; fi
echo "画面の試験の前にアプリを起こせない。作り方の定義に entry.start（と見本データの entry.seed）を書くか、起こして見本データを入れ、画面が応えるまで待つ台本 docker/e2e-up.sh を置く（担当 env-engineer）" >&2
exit 1
