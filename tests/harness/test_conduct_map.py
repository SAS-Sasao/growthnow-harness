"""統括の振る舞いの源と、配る進め方（conduct.md・root-lead.md）の対応表の検査（bin/conduct_map.py。backlog 346）。

源（人の手元の決まり・記憶・改善の台帳・指摘の台帳）の各行が、進め方の行（L・R）か当てない理由を持たないと落ちる。
源は非公開なので、対応表は人の手元に置き、汎用版には道具だけを置く。"""
from __future__ import annotations

import pathlib
import re

import yaml

import conduct_map as CM

CONDUCT = "payload/.claude/skills/lead/references/conduct.md"
ROOT_LEAD = ".claude/rules/root-lead.md"


def put(p: pathlib.Path, text: str) -> pathlib.Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def world(tmp_path):
    h = tmp_path / "harness"
    put(h / CONDUCT, "# 進め方\n\n## L1 承認の範囲\n\n- 決め。止める: なし\n\n## L12 担当の回し方\n\n- 決め。止める: なし\n")
    put(h / ROOT_LEAD, "# 根の統括\n\n## R1 版\n\n- 決め。止める: なし\n")
    home = tmp_path / "home"
    put(home / "rules.md", "# 決まり\n\n前書きの文。\n\n## 1. 言葉\n\n- 日本語で返す\n- 未確認と書く\n  - 字下げの続き\n> 引用は数えない\n\n| 表 | 見出し |\n|---|---|\n| a | b |\n\n```\n- コードの中は数えない\n```\n- → [リンクだけの行](x.md)\n")
    put(home / "kaizen.md", "# 台帳\n\n1. 気づいたら 1 行起こす\n\n| # | 問題 |\n|---|---|\n| K1 | 待ちが長い |\n| K2 | 枠が少ない |\n\n## K45 直列に並べた\n- 実測: 3 本\n- 対策: 並べる\n\n| K46 | 12-24 20:1x | 番号がぶつかる | 道具で取る |\n")
    put(home / "ledger.yaml", yaml.safe_dump({"items": [{"id": "FB-0001", "said": "作業名で報告して"}]}, allow_unicode=True))
    put(home / "mem/a.md", "---\nname: a\ndescription: 画像は開いて見せる\nmetadata:\n  type: feedback\n---\n本文\n")
    put(home / "mem/b.md", "---\nname: b\ndescription: 案件の状態\nmetadata:\n  type: project\n---\n本文\n")
    put(home / "mem/MEMORY.md", "- [a](a.md)\n")
    sources = [{"label": "G", "path": str(home / "rules.md"), "kind": "md"},
               {"label": "K", "path": str(home / "kaizen.md"), "kind": "kaizen"},
               {"label": "F", "path": str(home / "ledger.yaml"), "kind": "ledger"},
               {"label": "M", "path": str(home / "mem"), "kind": "memory"}]
    return h, home, sources


def write_map(home, sources, rules):
    return put(home / "map.yaml", yaml.safe_dump({"conduct": CONDUCT, "root": ROOT_LEAD, "sources": sources, "rules": rules},
                                                 allow_unicode=True, sort_keys=False))


def test_源の行を拾う(tmp_path):
    _, _, sources = world(tmp_path)
    got = {s["label"]: [r.text for r in CM.extract(s)] for s in sources}
    assert got["G"] == ["前書きの文。", "日本語で返す", "未確認と書く 字下げの続き"]
    assert got["K"] == ["気づいたら 1 行起こす", "K1 待ちが長い", "K2 枠が少ない", "K45 直列に並べた 実測: 3 本 対策: 並べる", "K46 番号がぶつかる"]
    assert got["F"] == ["作業名で報告して"]
    assert got["M"] == ["画像は開いて見せる"]
    keys = [r.key for s in sources for r in CM.extract(s)]
    assert len(keys) == len(set(keys)) and "F-FB-0001" in keys and "M-a.md" in keys and "K-K1" in keys


def test_全部の行に行き先があれば通り_無い行と古い行と無い行き先を出す(tmp_path):
    h, home, sources = world(tmp_path)
    rows = [{"key": r.key, "text": r.text, "to": ["L1"], "why": ""} for s in sources for r in CM.extract(s)]
    assert CM.check(write_map(home, sources, rows), h) == []
    rows[0]["to"], rows[1]["to"], rows[1]["why"] = ["L9"], [], ""
    rows[2]["to"], rows[2]["why"] = [], "この PC の道具の話で、統括の進め方でない"
    rows[3]["to"] = ["R1", "L12"]
    gone = rows.pop(4)
    rows.append({"key": "G-00000000", "text": "消えた行", "to": ["L1"], "why": ""})
    fails = "\n".join(CM.check(write_map(home, sources, rows), h))
    assert "L9" in fails and rows[1]["key"] in fails and rows[2]["key"] not in fails and rows[3]["key"] not in fails
    assert gone["key"] in fails and "G-00000000" in fails


def test_sync_は無い行を空の行き先で足し_古い行を残して知らせる(tmp_path):
    h, home, sources = world(tmp_path)
    m = write_map(home, sources, [{"key": "G-00000000", "text": "消えた行", "to": ["L1"], "why": ""}])
    added, stale = CM.sync(m)
    data = yaml.safe_load(m.read_text(encoding="utf-8"))
    assert added == sum(len(CM.extract(s)) for s in sources) and stale == ["G-00000000"]
    assert all(r["to"] == [] and r["why"] == "" for r in data["rules"][1:])
    assert CM.check(m, h), "足した行は行き先が空なので、埋めるまで落ちる"


def test_汎用版の根の統括は_配る進め方を写さずに読む():
    root = pathlib.Path(__file__).resolve().parents[2]
    claude = (root / "CLAUDE.md").read_text(encoding="utf-8")
    assert "@" + CONDUCT in claude and "@" + ROOT_LEAD in claude
    rl = (root / ROOT_LEAD).read_text(encoding="utf-8")
    conduct = (root / CONDUCT).read_text(encoding="utf-8")
    rules = [ln for ln in rl.splitlines() if ln.startswith("- ")]
    assert len(rules) >= 10 and all("止める:" in ln for ln in rules)
    copied = [ln for ln in rules if ln in conduct.splitlines()]
    assert copied == [], "根の決まりに進め方の行を写さない（正は payload の conduct.md）"
    for want in ("版", "マージ", "同期", "worktree", "担当"):
        assert want in rl, want
    for bad in ("/" + "home/", "/" + "tmp/", "@" + "gmail"):
        assert bad not in rl, bad
    tests = {p.name: p.read_text(encoding="utf-8") for d in ("tests", "payload/tests") for p in (root / d).rglob("test_*.py")}
    for f, name in re.findall(r"(test_\w+\.py)::(test_[^\s`（）()・、。|]+)", rl):
        assert f in tests and f"def {name}(" in tests[f], f"{f}::{name}"
