"""標準の成果物一覧と、汎用版の目録を照合する。行き先の無い成果物があれば落とす。

客先に渡す・引き継ぐ文書の抜けに、人に言われる前に気づくための検査である。見る相手は汎用版の目録だけで、
案件ごとに作る・作らないを選ぶのはテーラリング（payload/tools/tailor.py）が受け持つ。

表（bin/standard-deliverables.yaml）の 1 行は、出典の成果物 1 つと行き先を持つ。
- to: 目録の文書（DOC-P01）か、その章（DOC-P01#3）
- later: 後でやること（docs/backlog.md）の番号。番号が済んだのに文書を指していなければ落ちる
- out: 対象外にする理由

使い方:

    uv run python bin/standard_deliverables.py check   # 抜けがあれば 1 で終わる
    uv run python bin/standard_deliverables.py show    # 行き先ごとの数と、文書がまだ無い行
"""
from __future__ import annotations

import argparse
import collections
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "payload" / "tools"))
import source_yaml as yaml  # noqa: E402
TABLE = "bin/standard-deliverables.yaml"
CATALOG = "payload/docs/documents.yaml"
BACKLOG = "docs/backlog.md"
BACKLOG_ROW = re.compile(r"^\|\s*(\d+)\s*\|(.*)\|\s*$", re.M)
DONE = ("済", "対応")


def backlog_states(text: str) -> dict[int, str]:
    """番号 → 状態（表の最後の列）。同じ番号が後の節の表にもあるので、最初の表の行を正とする。"""
    out: dict[int, str] = {}
    for m in BACKLOG_ROW.finditer(text):
        out.setdefault(int(m.group(1)), m.group(2).split("|")[-1].strip())
    return out


def _doc_problem(ref: str, docs: dict[str, dict]) -> str:
    did, _, part = str(ref).partition("#")
    d = docs.get(did)
    if d is None:
        return f"{did} が目録に無い"
    if d.get("status") == "廃止":
        return f"{did} は廃止の文書"
    if part and part not in {str(p.get("part")) for p in d.get("parts") or []}:
        return f"{did} に章 {part} が無い"
    return ""


def check(table: dict, catalog: dict, backlog: str) -> list[str]:
    docs = {str(d.get("id")): d for d in catalog.get("documents") or []}
    states = backlog_states(backlog)
    rows = table.get("items") or []
    out = []
    want = (table.get("source") or {}).get("rows")
    if want != len(rows):
        out.append(f"出典の {want} 行に対して、表は {len(rows)} 行（行を消さずに、対象外の理由を書く）")
    for key in ("id", "name", "loc"):
        for v, n in collections.Counter(str(r.get(key)) for r in rows).items():
            if n > 1:
                out.append(f"{key} の「{v}」が {n} 行で重なっている")
    for r in rows:
        head = f"{r.get('id')} {r.get('name')}（{r.get('loc')}）: "
        to, later = r.get("to") or [], r.get("later") or []
        if not (to or later or str(r.get("out") or "").strip()):
            out.append(head + "行き先が無い（目録の文書・後でやることの番号・対象外の理由のどれかを書く）")
        out += [head + p for p in (_doc_problem(t, docs) for t in to) if p]
        for n in later:
            if n not in states:
                out.append(head + f"{n} が後でやることに無い")
            elif not to and states[n].startswith(DONE):
                out.append(head + f"{n} は済んでいるのに、作った文書を指していない")
    return out


def kind(r: dict) -> str:
    if r.get("to"):
        return "一部は文書がある" if r.get("later") else "文書がある"
    return "後でやる" if r.get("later") else "対象外"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "show"])
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    a = ap.parse_args(argv)
    load = lambda rel: yaml.safe_load((a.root / rel).read_text(encoding="utf-8")) or {}   # noqa: E731
    table = load(TABLE)
    rows = table.get("items") or []
    if a.cmd == "show":
        for k, n in collections.Counter(map(kind, rows)).most_common():
            print(f"{k}: {n} 行")
        for r in rows:
            if r.get("later"):
                print(f"- {r['name']} → {'・'.join(map(str, r['later']))}" + (f"（{r['note']}）" if r.get("note") else ""))
        return 0
    bad = check(table, load(CATALOG), (a.root / BACKLOG).read_text(encoding="utf-8"))
    print("\n".join(bad + [f"標準の成果物一覧との照合: {len(rows)} 行、指摘 {len(bad)} 件"]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
