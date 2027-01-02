#!/usr/bin/env bash
# visual-check の道具（LibreOffice・日本語のフォント）を CI に入れる。使い方: bash tools/ci_apt.sh office|fonts|screen
# 時間の大半はパッケージの取得で、取得先が遅いと 1 回が 1 時間かかる。取得は時間の上限を付けて 3 回まで試し
# （途中まで取った分は次の回が続きから取る）、入れる段（dpkg）は途中で止めない。
# 取ったパッケージは $APT_CACHE（既定 ~/apt-visual）に置き、workflow が actions/cache で次の回に使う。
set -euo pipefail
case "${1:-}" in
  office) pkgs=(libreoffice-writer libreoffice-calc libreoffice-impress fonts-noto-cjk) ;;
  fonts) pkgs=(fonts-noto-cjk) ;;
  screen) pkgs=(fonts-noto-cjk fonts-morisawa-bizud-gothic) ;;   # 画面の試験。Windows の利用者の PC にある BIZ UD ゴシックが無いと、字の幅と箱の高さが変わる
  *) echo "使い方: ci_apt.sh office|fonts|screen" >&2; exit 2 ;;
esac
dir=${APT_CACHE:-$HOME/apt-visual}
mkdir -p "$dir/partial"
opts=(-o "Dir::Cache::Archives=$dir" -o Acquire::Retries=3 -o Acquire::http::Timeout=30 -o DPkg::Lock::Timeout=60)

retry() {   # retry 上限の秒 コマンド...
  local limit=$1 i
  shift
  for i in 1 2 3; do
    sudo timeout -k 10 "$limit" "$@" && return 0
    echo "::warning::取得が ${limit} 秒で終わらないか失敗した（${i} 回目。3 回まで再試行する）"
  done
  return 1
}

retry "${APT_UPDATE_LIMIT:-120}" apt-get "${opts[@]}" update
retry "${APT_DOWNLOAD_LIMIT:-240}" apt-get "${opts[@]}" install -y --no-install-recommends --download-only "${pkgs[@]}"
sudo apt-get "${opts[@]}" install -y --no-install-recommends "${pkgs[@]}"
sudo apt-get "${opts[@]}" autoclean   # もう配られていない版の .deb を消す（置き場が週ごとに膨らまないように）
sudo chown -R "$(id -u):$(id -g)" "$dir"   # actions/cache が読めるようにする
