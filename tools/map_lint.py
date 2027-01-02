#!/usr/bin/env python3
"""map_lint — 成果物の関連の図（tools/doc_map.py）の更新漏れを見る（spec_check の N7。統括 2026-12-25）。

  python tools/map_lint.py            # 目録（docs/documents.yaml）の漏れを一覧で出す。0 件なら 0 で終わる

見るもの:
- 図に箱が出るのに、線（feeds の受け渡し）が 1 本も無い文書。「共通」の列（フェーズをまたぐ文書）は線を引かない作りなので見ない
- map: false で、含める相手の箱（map_with・each.list）も、図に出さない理由（map_reason）も無い文書
廃止・補足資料・テーラリングで作らない文書は図に出ないので見ない。線は中身を本当に受け渡すものだけ書く（検査を通すための線は
引かない）。受け渡しが無ければ map_reason に理由を書く。
"""
from __future__ import annotations

import argparse
import pathlib
import sys

import source_yaml as yaml

import doc_map

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG = "docs/documents.yaml"


def findings(catalog: dict) -> list[tuple[str, str]]:
    """[(文書の ID, 文)]。"""
    docs = [d for d in (catalog or {}).get("documents") or [] if isinstance(d, dict) and d.get("id")]
    m = doc_map.model(catalog or {}, [])
    linked = {e["from"] for e in m["edges"]} | {e["to"] for e in m["edges"]}
    out: list[tuple[str, str]] = []
    for i in m["order"]:
        if m["docs"][i].get("input") or i in m["cross"] or i in linked:
            continue
        out.append((i, f"{m['docs'][i]['name']} は関連の図に箱が出るのに、線が 1 本も無い。受け渡す相手を feeds に書くか、"
                       "図に出さないなら map: false と map_reason（理由）を書く"))
    for d in docs:
        if d.get("map") is not False or d.get("status") == "廃止" or d.get("supplement"):
            continue
        if doc_map._partners(d) or str(d.get("map_reason") or "").strip():
            continue
        out.append((str(d["id"]), f"{d.get('name', d['id'])} は map: false なのに、含める相手の箱（map_with・each.list）も "
                                  "map_reason（図に出さない理由）も無い"))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    p = pathlib.Path(a.root) / CATALOG
    got = findings(yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    for i, msg in got:
        print(f"N7 {i}: {msg}")
    print(f"map_lint: {len(got)} 件")
    return 1 if got else 0


if __name__ == "__main__":
    sys.exit(main())
