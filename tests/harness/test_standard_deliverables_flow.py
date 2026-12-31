"""標準の成果物一覧と目録の照合のシナリオ（外の輪。backlog 219・225）。

見る相手は汎用版の目録だけである。案件ごとに作る・作らないを選ぶのはテーラリングの受け持ちで、ここでは見ない。
1 本ずつの振る舞いは test_standard_deliverables.py（内の輪）で確かめる。
"""
from __future__ import annotations

import pathlib

import standard_deliverables as SD
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_シナリオ_標準の成果物一覧の全行に行き先があり_無い行があると検査が落ちる(tmp_path, capsys):
    # Given 汎用版の目録・後でやること・標準の成果物一覧（出典の全行）
    table = yaml.safe_load((ROOT / SD.TABLE).read_text(encoding="utf-8"))
    assert len(table["items"]) == table["source"]["rows"] == 39
    # When 照合すると Then 行き先の無い行は無い
    assert SD.main(["check", "--root", str(ROOT)]) == 0
    # When 1 行の行き先を消すと Then その行の名前を出して落ちる
    for rel in (SD.CATALOG, SD.BACKLOG):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text((ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
    row = next(r for r in table["items"] if r["name"] == "テスト結果報告書")
    for k in ("to", "later", "out"):
        row.pop(k, None)
    (tmp_path / SD.TABLE).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / SD.TABLE).write_text(yaml.safe_dump(table, allow_unicode=True), encoding="utf-8")
    capsys.readouterr()
    assert SD.main(["check", "--root", str(tmp_path)]) == 1
    assert "テスト結果報告書" in capsys.readouterr().out
