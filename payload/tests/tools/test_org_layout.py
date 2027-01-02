"""体制図の並べ方（tools/org_layout.py）と、それを使うステークホルダーの関係図（オーナー指摘 100、2026-12-20）。"""
import re

import pytest

import diagrams as dg
import org_layout as O
from test_diagrams import _check_fig, _links, _texts

SHS = [
    {"id": "SH-01", "role": "営業", "dept": "営業本部", "side": "発注元"},
    {"id": "SH-06", "role": "情報システム部（発注の窓口）", "dept": "情報システム部", "side": "発注元"},
    {"id": "SH-07", "role": "経営層の担当役員（決裁者）", "dept": "経営層", "side": "発注元"},
    {"id": "SH-08", "role": "医療機関の担当者", "dept": "医療機関", "side": "発注元の取引先"},
    {"id": "SH-09", "role": "病院の担当者", "dept": "病院", "side": "発注元の取引先"},
    {"id": "SH-16", "role": "開発側の PM", "dept": "開発部", "side": "開発側"},
    {"id": "SH-17", "role": "開発側の要件定義チーム", "dept": "開発部", "side": "開発側"},
    {"id": "SH-30", "role": "営業部長", "dept": "営業本部", "side": "発注元", "level": "決裁"},
]


def test_側は原本の_side_だけ_無ければ推さずに所属が未記入_段は原本の記載が先で無ければ役割から推す():
    # 独立レビュー T2（2026-12-25）: 部署の文字（会社名・医療機関など）から側を推さない。ハーネスに特定の会社名を持たない
    m = {g["side"]: g for g in O.org_model(SHS)}
    assert list(m) == ["発注元", "開発側", "発注元の取引先"]
    assert [[p["id"] for p in lv] for lv in m["発注元"]["levels"]] == [["SH-07", "SH-30"], ["SH-06"], ["SH-01"]]
    assert [[p["id"] for p in lv] for lv in m["開発側"]["levels"]] == [[], ["SH-16"], ["SH-17"]]
    assert m["発注元の取引先"]["ext"] and not m["発注元"]["ext"]
    assert dg.side_of(SHS[3]) == O.side_of(SHS[3]) == "発注元の取引先"   # 体制図と関係図で同じ推し方
    assert O.side_of({"role": "いまのパッケージの保守の会社", "side": "関係する外部"}) == "関係する外部"   # 社外は 2 つの側の外の帯
    assert O.side_of({"role": "開発側の PM", "dept": "GrowthNow"}) == O.side_of({"role": "x", "dept": "病院"}) == O.UNSIDED == "所属が未記入"
    assert [g["side"] for g in O.org_model(SHS + [{"id": "SH-40", "role": "倉庫"}])][-1] == O.UNSIDED   # 未記入は最後の群
    # 段の推し方はエスカレーションの図（pj_manage.esc_tier）と同じ。前の名前（決裁・実務）も受ける
    assert [O.tier_of(r) for r in ("ステアリング会議の議長", "経営層", "発注元の PM", "窓口", "営業")] == [0, 0, 1, 1, 2]
    assert O.level_of({"level": "実務", "role": "経営層"}) == 2 and O.LEVEL_NAMES[O.level_of({"level": "決裁"})] == "決める人"
    assert O.level_of({"level": "窓口・PM"}) == 1 and O.LEVEL_NAMES[1] == "窓口と PM"
    assert O.INNER_SIDES == ("発注元", "開発側") and O.SIDES[2:] == O.EXT_SIDES


def test_関係図は会議を線にせず箱の番号の札_同じ組のやり取りは_1_本_側の全員へは枠へ_1_本():
    data = {"stakeholders": {"items": SHS,
                             "meetings": [{"name": "定例", "frequency": "週 1 回", "attendees": ["SH-06", "SH-16", "SH-17"]},
                                          {"name": "ステアリング会議", "frequency": "月 1 回", "attendees": ["SH-07", "SH-16"]}],
                             "communication": [{"what": "問合せ一覧の送付", "from": "SH-16", "to": "SH-06"},
                                               {"what": "要件の承認の依頼", "from": "SH-16", "to": ["SH-06", "SH-07"]},
                                               {"what": "医療機関への確認", "from": "SH-06", "to": ["SH-08", "SH-09"]},
                                               {"what": "議事録", "from": "SH-17", "to": "各会議の出席者"}]}}
    html = dg.render_figure("stakeholders", data, doc_id="T")
    svg = _check_fig(html)[0]
    paths = [e for e in svg.iter() if e.tag.endswith("path") and "marker-end" in e.attrib]
    assert len(paths) == 3   # SH-16→SH-06（1・2）・SH-16→SH-07（2）・SH-06→取引先の枠（3）。宛先が人でない 4 は線にしない
    texts = _texts(svg)
    assert "1・2" in texts and "決める人" in texts and "窓口と PM" in texts and "担当" in texts
    assert "#id-SH-01" in _links(svg)
    assert not re.search(r"SH-\\d", texts)            # 人は呼び名だけ
    assert "宛先が人でないやり取り（4）" in html
    assert "どの会議・やり取りにも出てこない人: 営業・営業部長" in html


@pytest.mark.parametrize("count", ["TBD", "未定"])
def test_人数が未定の行は_TBD_人と書かない(count):
    assert O.count_text({"count": count}) == "人数未定"


def test_箱の中の人の名前は_名字と名前の間で改行しない():
    items = [{"id": "SH-01", "side": "発注元", "role": "経営層", "name": "架空 花子", "level": "決める人"},
             {"id": "SH-02", "side": "開発側", "role": "開発側の PM", "name": "架空 太郎", "level": "窓口"}]
    chart = O.org_chart(items, [], [])
    boxes = [b for _, levels in chart["sides"] for row in levels for b in row]
    names = [t for b in boxes for k, t in (x[:2] for x in O.org_box_text(b)) if k == "name"]
    assert names and all(" " not in t and "\u00a0" in t for t in names), names
