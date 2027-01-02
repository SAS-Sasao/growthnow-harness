#!/usr/bin/env bash
# hooks の起動口。案件の仮想環境（uv sync で作る .venv）があればその Python、無ければ python3 で動かす
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
root="${CLAUDE_PROJECT_DIR:-$(cd "$dir/../.." && pwd)}"
py="$root/.venv/bin/python"
[ -x "$py" ] || py="python3"
case "$1" in
  guard_write.py|guard_bash.py|guard_mcp.py|task_completed.py|stop_check.py|after_bash.py) ;;   # 止める役
  *) exec "$py" "$dir/$1" "${@:2}" ;;
esac
# 止める役の hook が動かなかったとき（終了コードが 0・2 以外。構文エラー・部品や Python が無い）は、通さずに 2 で止める。
# Python の標準エラーは流さない: 「ファイルが無い」の英文があると、Claude Code は 2 でも通すイベントがある（公式の説明）
code=1
if [ -f "$dir/$1" ]; then
  code=0
  { err="$("$py" "$dir/$1" "${@:2}" 2>&1 >&3 3>&-)" || code=$?; } 3>&1
fi
case "$code" in
  0) exit 0 ;;
  2) printf '%s\n' "$err" >&2; exit 2 ;;
esac
echo "hook（$1）が動かず、確かめられなかったので止めた（終了コード $code）。人を呼ぶ。人は .claude/hooks/ の変更を git diff で見て、同期の衝突や書きかけを直し、uv sync を打つ" >&2
exit 2
