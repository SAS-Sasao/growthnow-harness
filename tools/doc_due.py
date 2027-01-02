#!/usr/bin/env python3
"""doc_due — 文書を書く時期の決まり。作るフェーズが来るまでは「無い」と言わず、来たら知らせ、終わるときには止める。

目録（docs/documents.yaml）に due を書いた文書だけに効く（due の無い文書の検査の強さは変えない。広げるかは後でやること 378）。
- due: [総合テスト, テスト]   フェーズの名前に当てる語。前から順に当て、最初に当たった語のフェーズを見る
- due: 段ごと                 テスト結果報告書。全体テスト計画の段ごとに、その段の名前を含むフェーズを見る

フェーズの状態（docs/00-project/phases.yaml。tools/phase_close.py）ごとの出し方:
  未着手 → 何も言わない / 実施中 → 警告 / 承認待ち・承認済 → エラー / 台帳が無い・当たるフェーズが無い → 情報

  uv run python tools/doc_due.py [--root .]
"""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402
import phase_close  # noqa: E402
import stage_report as SR  # noqa: E402
import tailor  # noqa: E402

CATALOG = "docs/documents.yaml"
PHASES = phase_close.FILE
CODE = "DU1"
BY_LEVEL = "段ごと"
SOURCES = {"DOC-O01": "docs/03-operations/operations.yaml", "DOC-O02": "docs/03-operations/ops-procedures.yaml",
           "DOC-O03": "docs/03-operations/user-manual.yaml", "DOC-O11": "docs/03-operations/handover.yaml", "DOC-T21": SR.FILE}
STATES = phase_close.STATES   # 未着手・実施中・承認待ち・承認済（進んだ順）
WEIGHT = {STATES[1]: "warn", STATES[2]: "error", STATES[3]: "error"}


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _load(root: pathlib.Path, rel: str) -> dict | None:
    """原本。無ければ None。読めない原本は、中身を文に出さずに空として扱う（誤りは spec_check の Y1 が出す）。"""
    p = root / rel
    if not p.exists():
        return None
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return {}
    return d if isinstance(d, dict) else {}


def written(root: pathlib.Path) -> set[str]:
    """中身を書いた原本のある文書。見出し（meta）だけの原本は、書いたと読まない。"""
    return {did for did, rel in SOURCES.items() if any(v for k, v in (_load(root, rel) or {}).items() if k != "meta")}


def phase_for(words: list[str], phases: list[dict]) -> dict | None:
    for w in words:
        hit = [p for p in phases if w in _s(p.get("name"))]
        if hit:
            return max(hit, key=lambda p: STATES.index(_s(p.get("status"))) if _s(p.get("status")) in STATES else 0)
    return None


def assess(catalog: dict, phases: dict | None, have: set[str], levels: list[str], judged: set[str]) -> list[tuple[str, str, str, str]]:
    """[(level, code, 文書の ID, 文)]。levels は計画の段、judged は判定を書いた段。"""
    docs = [d for d in catalog.get("documents") or [] if isinstance(d, dict) and d.get("due") and not tailor.excluded(d)]
    if not docs:
        return []
    if phases is None:
        return [("info", CODE, PHASES, f"フェーズ完了台帳が無いので、作る時期を決めた {len(docs)} 件の文書の不足を見ていない")]
    rows = [p for p in phases.get("phases") or [] if isinstance(p, dict)]
    out = []
    for d in docs:
        did, name = _s(d.get("id")), _s(d.get("name"))
        by_level = d["due"] == BY_LEVEL
        asks = [([lv], f"{name}（{lv}）") for lv in levels if lv not in judged] if by_level else \
               [] if did in have else [(d["due"] if isinstance(d["due"], list) else [d["due"]], name)]
        for words, label in asks:
            ph = phase_for([_s(w) for w in words], rows)
            if ph is None:
                out.append(("info", CODE, did, f"{label}を作るフェーズ（{'・'.join(map(_s, words))}）が、フェーズ完了台帳に無い"))
                continue
            state = _s(ph.get("status"))
            if state in WEIGHT:
                out.append((WEIGHT[state], CODE, did, f"{label}がまだ無い。作るフェーズ「{_s(ph.get('name'))}」は{state}"))
    return out


def check(root: pathlib.Path, catalog: dict | None = None) -> list[tuple[str, str, str, str]]:
    plan, doc = _load(root, SR.PLAN) or {}, _load(root, SR.FILE) or {}
    rows = lambda v: [x for x in v or [] if isinstance(x, dict)]   # noqa: E731
    return assess(catalog if catalog is not None else _load(root, CATALOG) or {}, _load(root, PHASES), written(root),
                  [_s(x.get("name")) for x in rows(plan.get("levels"))],
                  {_s(x.get("level")) for x in rows(doc.get("stages")) if _s(x.get("verdict"))})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parent.parent)
    a = ap.parse_args(argv)
    got = check(a.root, tailor.annotate(a.root, _load(a.root, CATALOG) or {}))
    for lv, code, where, msg in got:
        print(f"{ {'error': 'エラー', 'warn': '警告'}.get(lv, '情報')} {code} {where}: {msg}")
    print(f"doc_due: 指摘 {sum(g[0] != 'info' for g in got)} 件")
    return 1 if any(g[0] == "error" for g in got) else 0


if __name__ == "__main__":
    sys.exit(main())
