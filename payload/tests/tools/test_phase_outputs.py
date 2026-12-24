"""成果物に出るフェーズの並びが原本と同じであること（オーナー 2026-12-25「フェーズの単位の切り出しができていない個所ありそうだ」）。

PJ 計画書の開発計画の工程の表（大日程が無いときの既定）・目録から作る WBS の行の工程・成果物定義書の承認する会議体の引き方が、
フェーズの原本（tools/wbs_phases.py の load_phases）の順と名前で出る。原本を変えれば一緒に変わる。
"""
import deliverable_spec as DS
import pj_manage
import wbs_catalog
import wbs_phases as P
import wbs_plan as W


def _names():
    return P.targets(P.load_phases())


def test_開発計画の工程の表の既定は原本のフェーズの順():
    got = [r["stage"] for r in pj_manage.dev_default("stages", {})["items"]]
    names = _names()
    assert got == [n for n in names if n in got]
    assert {"要件定義", "基本設計", "詳細設計", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト", "移行"} <= set(got)


def test_開発計画の工程の表は内部結合と外部結合で中身を分ける():
    inner, outer = pj_manage._stage_row("内部結合テスト"), pj_manage._stage_row("外部結合テスト")
    assert inner["work"] != outer["work"]
    assert "内部" in inner["work"] and "外部のシステム" in outer["work"]
    assert "内部結合テスト" in outer["entry"] and "外部結合テスト" in pj_manage._stage_row("総合テスト")["entry"]
    assert "発注元" in pj_manage._stage_row("受入テスト")["work"]


def test_目録から作る行の工程と成果物定義書の承認の引き方は同じ表():
    assert wbs_catalog.KIND_OF_STAGE == DS.KIND_OF_STAGE
    assert set(wbs_catalog.KIND_OF_STAGE.values()) <= set(_names())
    assert set(DS.PHASE_WORDS) - {"PJ管理"} <= set(_names())


def test_工程の表の名前はどれも原本にある():
    names = set(_names())
    assert set(W.KINDS) <= names
