"""知見の索引を語で引く（方法の洗い出しの最初に、手元か公開の蓄えから実務の記事の候補を得る）。

索引は 1 件 1 行の JSON Lines（欄: date・kind・title・url・source・section・theme・summary。ほかの欄は読み飛ばす）。
源は、索引のファイルのパス・http(s) の URL・リポジトリの写しのフォルダ（その下の docs/knowledge/index.jsonl を読む。
クラウドの環境に読むだけのリポジトリとして付けた物など）のどれか。次の順で 1 つ目に見つかったものを使う。
  1. 引数 --source（複数可）
  2. 環境変数 HARNESS_KNOWLEDGE_SOURCES（空白かカンマで区切る）
  3. 案件の project.yaml の knowledge.sources（name と index。相対のパスは project.yaml の置き場から。配る既定は空）
源は読むだけで、書き込み・commit・push をしない。
源が無いか、どれにも届かないときは 2 で終わる（「引かなかった」を黙って済ませない）。

使い方:
  uv run python tools/knowledge.py search リスク 管理 [--any] [--kind digest] [--since 2026-06-01] [--limit 20] [--json]
                                          [--allowed-domains 許可の一覧のファイル] [--body]
  uv run python tools/knowledge.py sources

出すのは「日付・種別・題・URL・印」のタブ区切り。印は --allowed-domains に無い域（クラウドで取れない見込み）と、
--body で本文にだけ当たった行（源がリポジトリの写しのとき、1 行だけが指す文書の本文も引く。索引は見出しまでしか持たない）。
索引の要約は索引のための 1 行で、出典にしない。当たった記事は URL の原文を取り（curl）、読んでから使う。
Python の標準ライブラリだけで動く。
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import pathlib
import re
import sys
import time
import urllib.request
from urllib.parse import urlsplit

ENV_SOURCES = "HARNESS_KNOWLEDGE_SOURCES"
ENV_ALLOWED = "HARNESS_ALLOWED_DOMAINS_FILE"
FIELDS = ("date", "kind", "title", "url", "source", "section", "theme", "summary", "doc")
INDEX_IN_REPO = "docs/knowledge/index.jsonl"   # 源をリポジトリの写し（フォルダ）で渡したときの索引の置き場
SEARCHED = ("title", "summary", "theme", "section", "source", "kind")
CACHE_SECONDS = 6 * 3600
USER_AGENT = "growthnow-knowledge-search/1"
NOTE = ("索引の要約は出典にしない。当たった記事は URL の原文を curl で取り、読んでから使う（読んでいなければ未確認と書く）。"
        "源は読むだけ（源のリポジトリの写しに書き込み・commit・push をしない）")


def sources_from_project(path: pathlib.Path) -> list[tuple[str, str]]:
    """project.yaml の knowledge.sources を読む（標準ライブラリだけで読むため、この節の形だけを見る）。

    形: knowledge: の下の sources: に `- name: 名前` と `index: パスか URL` の組を並べる。`sources: []` は空。
    """
    if not path.exists():
        return []
    out: list[tuple[str, str]] = []
    in_k = in_s = False
    name = ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            in_k, in_s = line.startswith("knowledge:"), False
            continue
        if not in_k:
            continue
        s = line.strip()
        if s.startswith("sources:"):
            in_s = s[len("sources:"):].strip() not in ("[]",)
            continue
        if not in_s:
            continue
        m = re.match(r"^-?\s*(name|index):\s*(.*)$", s)
        if not m:
            continue
        val = m[2].strip().strip("\"'")
        if m[1] == "name":
            name = val
        elif val:
            out.append((name or val, val))
            name = ""
    return out


def resolve_sources(args_sources: list[str] | None, cwd: pathlib.Path) -> tuple[list[tuple[str, str]], str]:
    if args_sources:
        return [(s, s) for s in args_sources], "引数 --source"
    env = os.environ.get(ENV_SOURCES, "").strip()
    if env:
        return [(s, s) for s in re.split(r"[\s,]+", env) if s], f"環境変数 {ENV_SOURCES}"
    found = [(n, loc if re.match(r"^https?://", loc) or pathlib.Path(loc).is_absolute() else str((cwd / loc).resolve()))
             for n, loc in sources_from_project(cwd / "project.yaml")]   # 相対のパスは project.yaml の置き場から
    return found, "project.yaml の knowledge.sources"


def _cache_path(loc: str) -> pathlib.Path | None:
    base = os.environ.get("HARNESS_SCRATCH_DIR")
    if not base:
        return None
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", loc)[-150:]
    return pathlib.Path(base) / "knowledge-cache" / safe


def local_index(loc: str) -> tuple[pathlib.Path, pathlib.Path | None]:
    """手元の源の索引のファイルと、行の doc を読む根（リポジトリの写し）を返す。"""
    p = pathlib.Path(loc)
    if p.is_dir():
        idx = p / INDEX_IN_REPO
        if not idx.exists():
            raise FileNotFoundError(f"{INDEX_IN_REPO} が無い（環境にリポジトリを付け忘れていないか、索引を作る前の版か）")
        return idx, p
    root = p.parents[2] if p.as_posix().endswith(INDEX_IN_REPO) else None
    return p, root


def read_source(loc: str) -> str:
    """源の中身を文字列で返す。届かなければ OSError か ValueError を上げる。"""
    if not re.match(r"^https?://", loc):
        return local_index(loc)[0].read_text(encoding="utf-8")
    cache = _cache_path(loc)
    if cache and cache.exists() and time.time() - cache.stat().st_mtime < CACHE_SECONDS:
        return cache.read_text(encoding="utf-8")
    req = urllib.request.Request(loc, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310（http(s) だけを通す）
        data = r.read()
        if r.headers.get("Content-Encoding", "") == "gzip" or data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
    text = data.decode("utf-8")
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(text, encoding="utf-8")
    return text


def parse_rows(text: str) -> tuple[list[dict], int]:
    rows, bad = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            bad += 1
            continue
        if not isinstance(r, dict) or not r.get("url") or not r.get("title"):
            bad += 1
            continue
        rows.append({k: str(r.get(k, "") or "") for k in FIELDS})
    return rows, bad


def load(sources: list[tuple[str, str]]) -> tuple[list[tuple[str, list[dict], int, pathlib.Path | None]], list[str]]:
    """源ごとに（名前・行・読めない行の数・本文を読む根）。根は手元のリポジトリの写しのときだけ。"""
    loaded, failed = [], []
    for name, loc in sources:
        try:
            rows, bad = parse_rows(read_source(loc))
            root = None if re.match(r"^https?://", loc) else local_index(loc)[1]
        except (OSError, ValueError, UnicodeDecodeError) as e:
            failed.append(f"{name}（{type(e).__name__}: {e}）")
            continue
        loaded.append((name, rows, bad, root))
    return loaded, failed


def body_hit(root: pathlib.Path, doc: str, words: list[str], any_word: bool) -> bool:
    """行の doc が指す本文に語が在るか。根の外は読まない。"""
    p = (root / doc).resolve()
    if not doc or root.resolve() not in p.parents or not p.is_file():
        return False
    text = p.read_text(encoding="utf-8", errors="ignore").lower()
    hits = [w for w in words if w in text]
    return bool(hits) and (any_word or len(hits) == len(words))


def read_allowed(path: str | None) -> list[str] | None:
    if not path:
        return None
    out = []
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        s = line.split("#", 1)[0].strip()
        if s:
            out.append(s.lower())
    return out


def host_allowed(url: str, allowed: list[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    for a in allowed:
        if a.startswith("*.") and (host == a[2:] or host.endswith(a[1:])):
            return True
        if host == a:
            return True
    return False


def score(row: dict, words: list[str], any_word: bool) -> int:
    hay = {k: row[k].lower() for k in SEARCHED}
    hits = [w for w in words if any(w in v for v in hay.values())]
    if not hits or (not any_word and len(hits) < len(words)):
        return 0
    return sum(3 if w in hay["title"] else 1 for w in hits)


def cmd_search(a, loaded) -> int:
    words = [w.lower() for w in a.words]
    allowed = read_allowed(a.allowed_domains or os.environ.get(ENV_ALLOWED))
    hits = []
    seen = set()
    in_body: set[str] = set()
    for _, rows, _, root in loaded:
        # 本文を引くのは、1 行だけが指す文書（解析・設計の文書など）。日ごとのまとめのように多くの行が指す文書は、
        # 本文に語が在っても、どの行の話か分からないので数えない
        per_doc: dict[str, int] = {}
        for r in rows:
            per_doc[r["doc"]] = per_doc.get(r["doc"], 0) + 1
        for r in rows:
            if a.kind and r["kind"] not in a.kind.split(","):
                continue
            if a.since and r["date"] < a.since:
                continue
            sc = score(r, words, a.any)
            if not sc and a.body and root and per_doc.get(r["doc"]) == 1 and body_hit(root, r["doc"], words, a.any):
                sc = 1
                in_body.add(r["url"])
            if sc and r["url"] not in seen:
                seen.add(r["url"])
                hits.append((sc, r))
    hits.sort(key=lambda x: x[1]["date"], reverse=True)   # 同じ点の中は新しい日付を先に（安定な並べ替えの 2 回）
    hits.sort(key=lambda x: x[0], reverse=True)          # 点の高い順
    shown = hits[: a.limit]
    for _, r in shown:
        if a.json:
            print(json.dumps(r, ensure_ascii=False))
            continue
        marks = ["本文に当たった（題・要約には無い）"] if r["url"] in in_body else []
        if allowed is not None and not host_allowed(r["url"], allowed):
            marks.append(f"許可の一覧に無い域（{urlsplit(r['url']).hostname}）")
        mark = "・".join(marks)
        print("\t".join([r["date"], r["kind"], r["title"], r["url"], mark]))
    print(f"知見の索引: {len(hits)} 件中 {len(shown)} 件を出した（語: {' '.join(a.words)}{'・どれか' if a.any else '・すべて'}）。{NOTE}", file=sys.stderr)
    return 0


def cmd_sources(a, loaded) -> int:
    for name, rows, bad, _ in loaded:
        dates = sorted(r["date"] for r in rows if r["date"])
        kinds = {}
        for r in rows:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        span = f"{dates[0]}〜{dates[-1]}" if dates else "日付なし"
        print(f"{name}: {len(rows)} 行（{span}。{'・'.join(f'{k} {v}' for k, v in sorted(kinds.items()))}）" + (f" 読めない行 {bad}" if bad else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="語で引く")
    s.add_argument("words", nargs="+")
    s.add_argument("--any", action="store_true", help="どれかの語を含む行（既定はすべての語）")
    s.add_argument("--kind", help="種別で絞る（カンマ区切り。例: digest,analysis）")
    s.add_argument("--since", help="この日付より後（YYYY-MM-DD）")
    s.add_argument("--limit", type=int, default=30)
    s.add_argument("--json", action="store_true", help="行を JSON のまま出す")
    s.add_argument("--body", action="store_true", help="源がリポジトリの写しのとき、1 行だけが指す文書の本文も引く")
    s.add_argument("--allowed-domains", help=f"許可の一覧（1 行 1 域。*. で下位の域）。無ければ環境変数 {ENV_ALLOWED}")
    s.add_argument("--source", action="append")
    o = sub.add_parser("sources", help="源ごとの行数と日付の幅")
    o.add_argument("--source", action="append")
    a = ap.parse_args(argv)
    sources, where = resolve_sources(a.source, pathlib.Path.cwd())
    if not sources:
        print(f"知見の索引: 源が無い（{where} も、引数 --source も、環境変数 {ENV_SOURCES} も空）。"
              "案件の project.yaml の knowledge.sources に索引のパスか URL を足すか、環境変数で渡す。"
              "引けなかったことを報告に書く", file=sys.stderr)
        return 2
    loaded, failed = load(sources)
    for f in failed:
        print(f"知見の索引: 源に届かない: {f}", file=sys.stderr)
    if not loaded:
        print("知見の索引: どの源にも届かない。引けなかったことを報告に書く", file=sys.stderr)
        return 2
    bad = sum(b for _, _, b, _ in loaded)
    if bad:
        print(f"知見の索引: 読めない行 {bad}（JSON でない・url か title が無い）。残りで引く", file=sys.stderr)
    return cmd_search(a, loaded) if a.cmd == "search" else cmd_sources(a, loaded)


if __name__ == "__main__":
    sys.exit(main())
