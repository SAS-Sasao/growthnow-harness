"""bin/standard_deliverables.py（標準の成果物一覧と目録の照合。内の輪）。"""
from __future__ import annotations

import pathlib

import pytest
import standard_deliverables as SD
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG = {"documents": [{"id": "DOC-P01", "name": "PJ 計画書", "parts": [{"part": "3", "name": "見積もり"}]},
                         {"id": "DOC-R03", "name": "前の文書", "status": "廃止"}]}
BACKLOG = "| 番号 | 内容 | 状態 |\n|---|---|---|\n| 206 | 報告書の型 | 未着手（段 3） |\n| 86 | 障害 | 済（0.7.4） |\n| 90 | 別 | 対応（未リリース） |\n"


def check(*rows, count=None):
    table = {"source": {"title": "出典", "rows": len(rows) if count is None else count}, "items": list(rows)}
    return SD.check(table, CATALOG, BACKLOG)


def row(**kw):
    return {"id": "SD-01", "name": "計画書", "loc": "表 3 の 1 行目", **kw}


@pytest.mark.parametrize("to", [["DOC-P01"], ["DOC-P01#3"]])
def test_目録の文書か章を指す行は通る(to):
    assert check(row(to=to)) == []


def test_後でやることの番号だけの行は_番号が残っていれば通る():
    assert check(row(later=[206])) == []


def test_対象外は理由があれば通る():
    assert check(row(out="官公庁の契約だけの書式")) == []
    assert "行き先が無い" in check(row(out="  "))[0]


@pytest.mark.parametrize("kw, word", [
    ({}, "行き先が無い"),
    ({"to": ["DOC-Z99"]}, "目録に無い"),
    ({"to": ["DOC-R03"]}, "廃止"),
    ({"to": ["DOC-P01#9"]}, "章 9 が無い"),
    ({"later": [999]}, "後でやることに無い"),
    ({"later": [86]}, "済んでいる"),
    ({"later": [90]}, "済んでいる"),
])
def test_行き先が効かない行は落ちる(kw, word):
    got = check(row(**kw))
    assert len(got) == 1 and word in got[0] and "計画書" in got[0]


def test_文書を指した行に済んだ番号が残っていてもよい():
    assert check(row(to=["DOC-P01"], later=[86])) == []


def test_行を消すと出典の行数と合わずに落ちる():
    assert any("39" in m and "1" in m for m in check(row(to=["DOC-P01"]), count=39))


def test_番号と名前の重なりは落ちる():
    assert any("重なって" in m for m in check(row(to=["DOC-P01"]), row(to=["DOC-P01"])))


def test_出典の文面を写さない():
    """公開の手引きの文面を丸写ししない。名前は短い項目名、場所は「表 3 の N 行目」だけを持つ。"""
    table = yaml.safe_load((ROOT / SD.TABLE).read_text(encoding="utf-8"))
    for i, r in enumerate(table["items"], 1):
        assert set(r) <= {"id", "name", "loc", "to", "later", "out", "note"}
        assert len(r["name"]) <= 30, r["name"]
        assert r["loc"] == f"表 3 の {i} 行目"


def test_一覧は工程でなく行き先ごとの数を出す(capsys):
    assert SD.main(["show", "--root", str(ROOT)]) == 0
    out = capsys.readouterr().out
    assert "文書がある" in out and "後でやる" in out and "対象外" in out
