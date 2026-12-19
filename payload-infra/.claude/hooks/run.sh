#!/usr/bin/env bash
# hooks の起動口。案件の仮想環境（uv sync で作る .venv）があればその Python、無ければ python3 で動かす
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
root="${CLAUDE_PROJECT_DIR:-$(cd "$dir/../.." && pwd)}"
py="$root/.venv/bin/python"
[ -x "$py" ] || py="python3"
exec "$py" "$dir/$1" "${@:2}"
