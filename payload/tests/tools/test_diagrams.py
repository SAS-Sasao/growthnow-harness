import pathlib
import re
import xml.etree.ElementTree as ET

import pytest

import diagrams as dg

TRIAL = pathlib.Path("/home/toyoki05/growthnow-trial-app")


def _svgs(html: str) -> list[ET.Element]:
    """figure の中の svg を XML として読む（読めなければ失敗）。"""
    out = []
    for m in re.finditer(r"(?ms)^<svg .*?^</svg>", html):
        out.append(ET.fromstring(m.group(0)))
    return out


def _check_fig(html: str) -> list[ET.Element]:
    assert '<figure class="fig"' in html, html[:300]
    svgs = _svgs(html)
    assert svgs, "svg が行頭に無い"
    for s in svgs:
        assert s.get("role") == "img"
        assert s.get("aria-label")
        assert "width:100%" in s.get("style") and "max-width:" in s.get("style")
    assert "http://" not in html.replace('xmlns="http://www.w3.org/2000/svg"', "")
    assert "https://" not in html
    return svgs


def _links(svg: ET.Element) -> list[str]:
    return [a.get("href") for a in svg.iter("a")]


# ── 合成の原本 ─────────────────────────────────────────────
def _bp(n_steps: int) -> dict:
    by = ["人", "システム", "TBD", "人（範囲の外）"]
    return {
        "business-requirements": {
            "processes": [{"id": "BP-01", "name": "受注"}, {"id": "BP-02", "name": "手順なし"}],
            "items": [
                {"id": f"BR-{i:03d}", "title": f"要件 {i}", "process": "BP-01", "target_roles": ["SH-01"],
                 "rules": [f"ルール {i}"], "inquiry": [f"INQ-{i:03d}"],
                 "system_scope": [{"step": f"手順 {i}-{k} とても長い作業の名前を書いて折り返しを確かめる",
                                   "by": by[(i + k) % 4]} for k in range(3)]}
                for i in range(1, n_steps // 3 + 1)
            ],
        },
        "stakeholders": {"items": [{"id": "SH-01", "role": "営業事務", "dept": "営業部", "count": 3}]},
        "functional-requirements": {"items": [
            {"id": "FN-001", "name": "受注の登録", "kind": "機能", "br": ["BR-001"], "inputs": ["医療機関", "商品"],
             "outputs": ["受注番号"], "exceptions": ["与信を超えたら止める"]},
            {"id": "FN-002", "name": "受注の一覧", "kind": "帳票", "br": ["BR-001"]},
            {"id": "FN-003", "name": "倉庫管理のシステムへの出荷の指示の連携", "kind": "外部IF", "br": ["BR-002"]},
        ]},
    }


@pytest.mark.parametrize("n,blocks", [(3, 1), (12, 2), (60, 6)])
def test_業務フローは横幅に収まる限り1段で描き超えるときだけ段に分ける(n, blocks):
    data = _bp(n)
    html = dg.render_figure("swimlane", data, doc_id="T", of="BP-01", purpose="誰が何をするか", detail="表 3.2")
    svg = _check_fig(html)[0]
    assert "この図で分かること: 誰が何をするか" in html
    hrefs = _links(svg)
    for k in range(1, n + 1):
        assert f"#id-BP-01-S{k:02d}" in hrefs   # 箱の番号 = 表の番号
    assert "#id-BR-001" in hrefs
    assert f"{blocks} 段に分けて" in svg.get("aria-label")   # 横に 1300 まで広げ、それでも超えるときだけ段に分ける
    w = float(svg.get("viewBox").split()[2])
    assert w <= 1300 and (n > 3 or w == 980)
    # flow が無いときは、開始・終了を「不明」で置き、分岐は推さない
    t = re.sub(r"\s", "", _texts(svg))
    assert "開始（きっかけ不明）" in t and "終了（結果不明）" in t
    assert "開始・終了・分岐は原本に無い" in html


def test_業務フローの表の番号と図の箱が一致する():
    data = _bp(12)
    rows = dg.flow_table(data, "BP-01")
    assert [r["no"] for r in rows] == list(range(1, 13))
    html = dg.render_figure("swimlane", data, doc_id="T", of="BP-01")
    fig_ids = sorted(set(re.findall(r'href="#(id-BP-01-S\d+)"', html)))
    tbl = dg.flow_table_html(data, "BP-01")
    row_ids = re.findall(r'<tr id="(id-BP-01-S\d+)"', tbl)
    assert fig_ids == sorted(row_ids)
    # BR 単位の値は同じ BR の先頭の行にだけ（rowspan）
    assert rows[0]["span"] == 3 and rows[1]["span"] == 0
    assert any("FN-001" in v for v in rows[0]["fn"]) and any("FN-002" in v for v in rows[0]["outputs"])
    assert 'rowspan="3"' in tbl and 'href="#id-INQ-001"' in tbl
    assert any("担当が未定" in b for r in rows for b in r["branch"])
    assert "誰が（組織・役割）" in tbl and "何で（手段・FN）" in tbl


def test_業務フローに_flow_があれば手順ごとの値を使う():
    data = _bp(3)
    data["business-requirements"]["processes"][0]["flow"] = [
        {"step": "注文を受ける", "by": "SH-01", "input": "注文書", "fn": "FN-001"},
        {"step": "与信を見る", "by": "システム", "kind": "判断", "branch": "超えたら承認へ", "inquiry": "INQ-005"},
    ]
    rows = dg.flow_table(data, "BP-01")
    assert [r["level"] for r in rows] == ["step", "step"]
    assert rows[0]["fn"] == ["FN-001"] and rows[1]["branch"] == ["超えたら承認へ"]
    html = dg.render_figure("swimlane", data, doc_id="T", of="BP-01")
    _check_fig(html)
    assert "BP-01</a> の flow から" in html


def test_手順の無い業務は1行の理由を出す():
    html = dg.render_figure("swimlane", _bp(3), doc_id="T", of="BP-02")
    assert html.startswith('<p class="fig-missing">') and html.count("\n") == 1


def test_元の_YAML_が無ければ1行の理由():
    for k in dg.KINDS:
        html = dg.render_figure(k, {}, doc_id="T")
        assert html.startswith('<p class="fig-missing">'), k
    assert "知らない図の種類" in dg.render_figure("nope", {}, doc_id="T")


def _texts(svg: ET.Element) -> str:
    return "".join("".join(t.itertext()) for t in svg.iter("{http://www.w3.org/2000/svg}text")) + \
        "".join("".join(t.itertext()) for t in svg.iter("text"))


def test_箱の文字は切らずに全文を出し長い文は注記する():
    data = _bp(3)
    long = "とても長い役割の名前" * 8
    data["stakeholders"]["items"][0]["role"] = long
    html = dg.render_figure("org", data, doc_id="T")
    svg = _check_fig(html)[0]
    assert "…" not in html
    assert long in re.sub(r"\s", "", _texts(svg))           # 全文が折り返して入っている
    assert "短い名前（label）が無い長い文" in html and "SH-01" in html


def test_短い名前_label_があれば図はそれを出し全文は_title_に置く():
    data = _bp(3)
    long = "医療機関からの注文を受け付けて受注として登録する営業事務の担当"
    data["stakeholders"]["items"][0].update(role=long, label="営業事務")
    html = dg.render_figure("org", data, doc_id="T")
    svg = _check_fig(html)[0]
    assert "営業事務" in _texts(svg) and long not in re.sub(r"\s", "", _texts(svg))
    assert f"<title>{long}</title>" in html
    assert "短い名前（label）が無い長い文" not in html


def test_図で省いたものは詳細の表を示す():
    data = {"architecture": {"items": [{"id": f"AR-{i:02d}", "layer": "アプリ", "choice": f"部品 {i}"} for i in range(1, 8)]}}
    html = dg.render_figure("architecture", data, doc_id="T", detail="表 2.1")
    _check_fig(html)
    assert "図で省いたもの" in html and "詳細は表 2.1" in html


def _flow_sample() -> dict:
    """見本の業務: 分岐 2 つ（うち 1 つは差し戻し）、終了 2 つ。"""
    return {
        "stakeholders": {"items": [
            {"id": "SH-02", "role": "営業事務", "dept": "営業部", "side": "発注元"},
            {"id": "SH-19", "role": "与信の承認者", "dept": "営業部", "side": "発注元"},
            {"id": "SH-08", "role": "医療機関の担当者", "org": "医療機関", "side": "発注元の取引先"}]},
        "architecture": {"items": [{"id": "AR-05", "layer": "アプリ", "choice": "業務アプリ"},
                                   {"id": "AR-09", "layer": "外部 IF", "choice": "倉庫管理のシステムと CSV で連携"}]},
        "functional-requirements": {"items": [
            {"id": "FN-001", "kind": "画面", "name": "受注の登録"},
            {"id": "FN-013", "kind": "外部IF", "name": "倉庫管理のシステムへの出荷の指示"}]},
        "business-requirements": {"processes": [{
            "id": "BP-90", "name": "与信を確かめて受注する", "trigger": "FAX で注文が届く",
            "outcomes": [{"id": "OC-1", "result": "受注が確定する"}, {"id": "OC-2", "result": "受注を断る"}],
            "flow": [
                {"id": "BP-90-S01", "kind": "start", "actor": "SH-08"},
                {"id": "BP-90-S02", "kind": "task", "actor": "SH-02", "means": "screen", "fn": "FN-001", "step": "注文を登録する"},
                {"id": "BP-90-S03", "kind": "decision", "actor": "AR-05", "step": "与信の限度を超えるか",
                 "branch": [{"when": "超えない", "to": "S05"}, {"when": "超える", "to": "S04"}]},
                {"id": "BP-90-S04", "kind": "decision", "actor": "SH-19", "step": "承認するか",
                 "branch": [{"when": "承認する", "to": "S05"}, {"when": "差し戻す", "to": "S02"}, {"when": "断る", "to": "OC-2"}]},
                {"id": "BP-90-S05", "kind": "external", "actor": "AR-09", "means": "external", "fn": "FN-013",
                 "step": "出荷の指示を送る", "next": "OC-1"},
            ]}]},
    }


def test_flow_の開始_終了_分岐_差し戻しを描く():
    data = _flow_sample()
    m = dg.flow_model(data, "BP-90")
    kinds = [n["kind"] for n in m["nodes"]]
    assert kinds.count("start") == 1 and kinds.count("end") == 2 and kinds.count("decision") == 2
    keys = {(e["a"], e["b"]) for e in m["edges"]}
    assert ("S4", "S2") in keys                                   # 差し戻し
    html = dg.render_figure("swimlane", data, doc_id="T", of="BP-90")
    svg = _check_fig(html)[0]
    t = _texts(svg)
    for s_ in ("開始: FAX で注文が届く", "受注が確定する", "受注を断る", "超えない", "超える", "承認する", "差し戻す", "断る"):
        assert s_ in t, s_
    assert "開始・終了・分岐は原本に無い" not in html
    rows = dg.flow_table(data, "BP-90")
    assert "差し戻す → 2" in rows[3]["branch"] and "超える → 4" in rows[2]["branch"]


def test_レーンは社外_社内_システム_外部の順で手段と_FN_を出す():
    data = _flow_sample()
    m = dg.flow_model(data, "BP-90")
    lanes = {n["key"]: n["lane"]["type"] for n in m["nodes"]}
    assert lanes["S1"] == "user_ext" and lanes["S2"] == "user" and lanes["S3"] == "system" and lanes["S5"] == "external"
    html = dg.render_figure("swimlane", data, doc_id="T", of="BP-90")
    t = _texts(_check_fig(html)[0])
    order = [t.index(x) for x in ("医療機関の担当者", "営業事務", "システムの処理", "倉庫管理のシステム")]
    assert order == sorted(order)
    assert "画面 FN-001" in t
    rows = dg.flow_table(data, "BP-90")
    assert rows[1]["who"].startswith("営業部・営業事務") and rows[1]["how"] == "画面 FN-001"
    # actor の無い手順は「未定」のレーンに置き、数を注記する
    data["business-requirements"]["processes"][0]["flow"][1].pop("actor")
    html = dg.render_figure("swimlane", data, doc_id="T", of="BP-90")
    assert "担当（actor）の無い手順 1 件" in html


def test_形の語彙を_shapes_yaml_から読み全部描ける():
    sh = dg.shapes()
    assert set(dg.SHAPE_KINDS) <= set(sh["shapes"]) and set(dg.MEANS) <= set(sh["means"])
    for k in dg.SHAPE_KINDS:
        ET.fromstring(f'<g xmlns="http://www.w3.org/2000/svg">{dg.shape_svg(k, 0, 0, 100, 50)}{dg.shape_mark(k, 0, 0, 100, 50)}</g>')
    for g in ("user", "user_ext", "screen", "gear", "hand", "paper", "phone", "fax", "email", "external", "unknown"):
        ET.fromstring(f'<g xmlns="http://www.w3.org/2000/svg">{dg.glyph(g, 0, 0, 16)}</g>')


def test_AR_の形は_kind_か推定で決め推したことを注記する():
    data = {"architecture": {"items": [{"id": "AR-01", "layer": "アプリ", "choice": "業務アプリ", "kind": "app"},
                                       {"id": "AR-02", "layer": "DB", "choice": "PostgreSQL"}]}}
    assert dg.ar_kind(data["architecture"]["items"][0]) == ("app", False)
    assert dg.ar_kind(data["architecture"]["items"][1]) == ("db", True)
    html = dg.render_figure("architecture", data, doc_id="T")
    _check_fig(html)
    assert "形（kind）は推定" in html and "AR-02" in html


def test_見積に費用_costs_があれば初期と月額と総額を出す():
    data = {"estimate": {"method": {"unit": "人日", "day_rate": 50000},
                         "items": [{"id": "ES-01", "wbs": "1", "effort_days": 10}],
                         "costs": [
                             {"id": "CT-01", "category": "クラウド利用料", "env": "本番", "kind": "月額", "unit_price": 1000,
                              "quantity": 2, "amount": 2000, "status": "仮"},
                             {"id": "CT-02", "category": "保守運用", "env": "本番", "kind": "年額", "amount": 120000, "status": "確定"},
                             {"id": "CT-03", "category": "その他", "env": "本番", "kind": "初期", "amount": 30000},
                             {"id": "CT-04", "category": "クラウド利用料", "env": "PoC", "kind": "月額", "amount": "TBD"}]}}
    html = dg.render_figure("estimate", data, doc_id="T")
    _check_fig(html)
    assert "(b) 費用" in html and "(c) 5 年の総額" in html
    # 総額 = 初期 30,000 + 開発 10 × 50,000 + 月額 (2,000 + 10,000) × 12 × 5
    assert "1,250,000 円" in html
    assert "CT-04" in html                           # 金額の無い行は足さずに注記
    data["estimate"].pop("costs")
    html = dg.render_figure("estimate", data, doc_id="T")
    assert "クラウド利用料などの費用が原本に無い" in html


@pytest.mark.parametrize("n", [1, 22, 60])
def test_関係図は人数が増えても描ける(n):
    shs = [{"id": f"SH-{i:02d}", "role": f"役割 {i}", "dept": "GrowthNow" if i % 5 == 0 else "営業部"} for i in range(1, n + 1)]
    data = {"stakeholders": {"items": shs,
                             "meetings": [{"name": "定例", "frequency": "週 1 回", "attendees": [s["id"] for s in shs[:5]]}],
                             "communication": [{"what": "議事録", "from": "SH-01", "to": "各会議の出席者"}]}}
    svg = _check_fig(dg.render_figure("stakeholders", data, doc_id="T"))[0]
    assert "#id-SH-01" in _links(svg)


def test_影響力と関心が無ければ足す項目を示す():
    data = {"stakeholders": {"items": [{"id": "SH-01", "role": "営業"}]}}
    html = dg.render_figure("influence", data, doc_id="T")
    assert "fig-missing" in html and "influence・interest" in html
    data["stakeholders"]["items"].append({"id": "SH-02", "role": "経営", "influence": "高", "interest": "中"})
    html = dg.render_figure("influence", data, doc_id="T")
    svg = _check_fig(html)[0]
    assert "#id-SH-02" in _links(svg) and "SH-01" in html


def test_技術の名前からアイコンを探す():
    hits = [ic["name"] for ic in dg.find_tech("TBD（案: Python + FastAPI。DB は PostgreSQL）")]
    assert hits == ["Python", "FastAPI", "PostgreSQL"]
    assert dg.find_tech("PostgreSQLite") == []          # 語の途中は当てない
    assert "Microsoft Azure" in dg.unknown_tech("候補は AWS・Microsoft Azure")
    for ic in dg.icons()["icons"]:
        assert (dg.ICON_DIR / ic["file"]).exists(), ic["file"]
    svg = dg.icon_svg(dg.find_tech("Python")[0], 0, 0, 20, dim=True)
    assert 'opacity="0.42"' in svg and "stroke-dasharray" in svg


def test_アーキテクチャ図に技術のアイコンを出し対応の無い語を注記する():
    data = {"architecture": {"items": [
        {"id": "AR-01", "layer": "アプリ", "choice": "Python と FastAPI で API を作る"},
        {"id": "AR-02", "layer": "DB", "choice": "TBD（案: PostgreSQL）"},
        {"id": "AR-03", "layer": "基盤", "choice": "Microsoft Azure か AWS"},
    ]}}
    html = dg.render_figure("architecture", data, doc_id="T")
    _check_fig(html)
    assert html.count('<g opacity="0.42">') >= 1          # 案のままの AR のアイコンは薄く
    assert "Microsoft Azure" in html and "icons.yaml" in html


@pytest.mark.parametrize("kind,data", [
    ("scope", {"scope": {"in_scope": [{"item": f"対象 {i}", "source": [f"RQ-{i:03d}"]} for i in range(30)],
                         "out_of_scope": [{"item": "仕入", "reason": "別の案件"}],
                         "items": [{"id": f"Q-{i:02d}", "text": "未決"} for i in range(1, 25)]}}),
    ("risks", {"risks": {"items": [{"id": f"RK-{i:02d}", "text": "r", "impact": "高中低"[i % 3],
                                    "likelihood": "高中低"[i // 3 % 3]} for i in range(40)]}}),
    ("rfp", {"rfp-items": {"items": [{"id": f"RFP-{i:03d}", "kind": "要求",
                                      "route": {"to": ["RQ-001"]} if i % 2 else {"out_of_scope": "x"}} for i in range(1, 130)]}}),
    ("estimate", {"estimate": {"items": [{"id": f"ES-{i:02d}", "wbs": f"{i % 4 + 1}.{i}", "effort_days": i if i % 3 else "TBD"}
                                         for i in range(1, 30)]}}),
])
def test_件数が多くても描ける(kind, data):
    _check_fig(dg.render_figure(kind, data, doc_id="T"))


def test_線表は日付が無ければ工数の比で描く():
    data = {"plan": {"schedule": [{"wbs": "1", "task": "要件"}, {"wbs": "1.1", "task": "a"},
                                  {"wbs": "1.2", "task": "b", "after": "1.1"}, {"wbs": "2", "task": "設計", "after": "1"},
                                  {"wbs": "2.1", "task": "c", "gate": "spec/v1"}]},
            "estimate": {"items": [{"id": "ES-01", "wbs": "1.1", "effort_days": 5}, {"id": "ES-02", "wbs": "1.2", "effort_days": "TBD"}]}}
    html = dg.render_figure("gantt", data, doc_id="T")
    _check_fig(html)
    assert "#id-WBS-1.1" in html


@pytest.mark.skipif(not (TRIAL / "docs").exists(), reason="試しのリポジトリが無い")
def test_試しの原本で全部の図が描ける():
    data = dg.load_data(TRIAL)
    for k in dg.KINDS:
        html = dg.render_figure(k, data, doc_id="TRIAL")
        if k == "influence":
            assert "fig-missing" in html      # 原本に influence・interest が無い
            continue
        assert "fig-missing" not in html, (k, html[:200])
        assert "…" not in html, k                # 図の中の文字は切らない
        _check_fig(html)
    for bp in dg._items(data["business-requirements"], "processes"):
        if bp.get("id") in ("BP-01", "BP-02"):
            n = len(dg.flow_table(data, bp["id"]))
            assert n and f"id-{bp['id']}-S{n:02d}" in dg.render_figure("swimlane", data, doc_id="T", of=bp["id"])


def _phased_sample() -> dict:
    data = _flow_sample()
    bp = data["business-requirements"]["processes"][0]
    bp["phases"] = [{"id": "PH-01", "name": "受注"}, {"id": "PH-02", "name": "与信"}, {"id": "PH-03", "name": "出荷"}]
    fl = bp["flow"]
    fl[1]["phase"] = "PH-01"
    fl[2]["phase"] = "PH-02"     # S04 は書かない → 直前（与信）を受け継ぐ
    fl[4]["phase"] = "出荷"       # 名前でもよい
    fl.insert(2, {"id": "BP-90-S06", "phase": "PH-01", "kind": "task", "actor": "SH-02", "step": "受注の控えを残す"})
    return data


def test_業務の区分の帯は_phases_の順に並べ_同じ区分の手順を続けて置く():
    data = _phased_sample()
    m = dg.flow_model(data, "BP-90")
    assert m["phases"] == ["受注", "与信", "出荷"]
    seq = [n["phase"] for n in m["nodes"]]
    assert seq == sorted(seq)                                   # 区分の順に左から右
    by_no = {n["no"]: n["phase_name"] for n in m["nodes"] if n["no"] is not None}
    assert by_no[4] == "与信"                                    # phase の無い手順は直前の区分
    assert by_no[6] == "受注"                                    # 後ろに書いても同じ区分の手順と並ぶ
    svg = _check_fig(dg.render_figure("swimlane", data, doc_id="T", of="BP-90"))[0]
    t = _texts(svg)
    band = t[t.index("業務の区分"):]
    assert band.index("受注") < band.index("与信") < band.index("出荷")
    assert "業務の区分は 受注→与信→出荷" in svg.get("aria-label")
    # 手順の表にも同じ値の「業務の区分」
    rows = dg.flow_table(data, "BP-90")
    assert {r["no"]: r["phase"] for r in rows}[4] == "与信"
    assert "<th>業務の区分</th>" in dg.flow_table_html(data, "BP-90")


def test_phases_が無いときは帯に業務の名前を出し注記する():
    data = _flow_sample()
    html = dg.render_figure("swimlane", data, doc_id="T", of="BP-90")
    svg = _check_fig(html)[0]
    assert "BP-90与信を確かめて受注する" in re.sub(r"\s", "", _texts(svg))
    assert "業務の区分（phases）は原本に無い" in html
    assert all(r["phase"] == "BP-90 与信を確かめて受注する" for r in dg.flow_table(data, "BP-90"))


def test_業務の全体の流れは業務を並べ_つながりが無ければ注記する():
    data = _bp(6)
    data["business-requirements"]["processes"].append({"id": "BP-03", "name": "請求", "order": 0})
    html = dg.render_figure("process_map", data, doc_id="T")
    svg = _check_fig(html)[0]
    hrefs = _links(svg)
    assert {"#id-BP-01", "#id-BP-02", "#id-BP-03"} <= set(hrefs)
    t = _texts(svg)
    assert t.index("BP-03") < t.index("BP-01") < t.index("BP-02")   # order があればその順
    assert "つながり（next_process）は原本に無い" in html
    assert "BP-02" in re.sub(r"<[^>]+>", "", html).split("手順の無い業務:")[1]
    assert re.sub(r"pmap\d+", "", dg.render_figure("swimlane", data, doc_id="T", of="all")) == re.sub(r"pmap\d+", "", html)   # swimlane の of: all でも同じ


def test_業務の全体の流れは_next_process_を実線でつなぐ():
    data = _bp(6)
    ps = data["business-requirements"]["processes"]
    ps.append({"id": "BP-03", "name": "請求"})
    ps[0]["next_process"] = ["BP-03"]
    html = dg.render_figure("process_map", data, doc_id="T")
    svg = _check_fig(html)[0]
    plain = re.sub(r"<[^>]+>", "", html)
    assert "実線の矢印は原本の next_process" in plain and "BP-02）は並び順の次へ点線" in plain
    assert "つながり（next_process）は原本に無い" not in html


def test_試しの原本で業務の全体の流れを描ける():
    root = pathlib.Path("/home/toyoki05/growthnow-trial-app")
    if not root.exists():
        pytest.skip("試しの原本が無い")
    data = dg.load_data(root)
    html = dg.render_figure("process_map", data, doc_id="DOC-R01")
    svg = _check_fig(html)[0]
    assert all(f"#id-BP-{i:02d}" in _links(svg) for i in range(1, 10))
    assert "つながり（next_process）は原本に無い" in html and "…" not in html


def _ms_sample() -> dict:
    return {"plan": {
        "schedule": [{"wbs": str(i), "task": f"工程 {i}"} for i in range(1, 7)],
        "milestones": [{"name": "要件の承認", "date": "2027-05", "gate": "req/v1"},
                       {"name": "設計の承認", "date": "TBD", "gate": "spec/v1"},
                       {"name": "キックオフ", "date": "2026-12-10"}, {"name": "稼働", "date": "2027-12"}],
        "master_schedule": {"from": "2026-12", "to": "2027-12", "phases": [
            {"id": "PH-1", "name": "要件定義", "start": "2026-12", "end": "2027-05", "gate": "req/v1"},
            {"id": "PH-2", "name": "設計", "start": "2027-06", "end": "TBD", "gate": "spec/v1", "status": "仮",
             "inquiry": "INQ-027"},
            {"id": "PH-3", "name": "実装", "start": "2027-08", "end": "2027-10", "status": "仮"},
            {"id": "PH-4", "name": "テスト", "start": "2027-10", "end": "2027-12", "gate": "受入"},
            {"id": "PH-5", "name": "移行", "start": "2027-11", "end": "2027-12"},
            {"id": "PH-6", "name": "稼働後の支え", "start": "2027-12", "end": "2027-12"}]}}}


def test_大日程は月の列に矢羽根で描き_未決と関門と里程標と今月を出す():
    import datetime
    html = dg.render_figure("master_schedule", _ms_sample(), doc_id="T", today=datetime.date(2026, 12, 19),
                            purpose="フェーズごとの大日程", detail="下の WBS の表")
    svg = _check_fig(html)[0]
    t = _texts(svg)
    assert "2026 年" in t and "2027 年" in t and t.count("月") >= 13
    assert "13 か月" in svg.get("aria-label")
    hrefs = _links(svg)
    assert all(f"#id-PH-{i}" in hrefs for i in range(1, 7))
    assert "未決" in t and "req/v1 要件の承認" in t and "spec/v1 設計の承認" in t and "今月" in t
    assert "キックオフ（2026-12）" in t and "稼働（2027-12）" in t
    assert "INQ-027" in re.sub(r"<[^>]+>", "", html)
    assert "日付が TBD の里程標（図に出していない）: 設計の承認" in html
    assert 'stroke-dasharray="5 4"' in svg_str(html)           # 未決の端は破線
    assert "大日程は WBS から作った" not in html


def svg_str(html: str) -> str:
    return html[html.index("<svg"):html.index("</svg>")]


def test_大日程は_master_schedule_が無ければ_WBS_の一番上の階層から作る():
    data = {"plan": {"schedule": [
        {"wbs": "1", "task": "要件定義", "start": "TBD", "end": "TBD"},
        {"wbs": "1.1", "task": "関門 1: 要件の承認（タグ req/v1）", "start": "TBD", "end": "TBD", "gate": "req/v1",
         "inquiry": ["INQ-033"]},
        {"wbs": "2", "task": "設計", "start": "TBD", "end": "TBD"}]}}
    html = dg.render_figure("master_schedule", data, doc_id="T")
    svg = _check_fig(html)[0]
    assert "大日程は WBS から作った" in html
    assert "期間は未決。矢羽根は並びの順に等幅で置いた" in html
    assert {"#id-WBS-1", "#id-WBS-2"} <= set(_links(svg))
    assert "req/v1 要件の承認" in _texts(svg)
    assert "大日程" in dg.render_figure("master_schedule", {}, doc_id="T") and "fig-missing" in dg.render_figure(
        "master_schedule", {}, doc_id="T")


def test_試しの原本で大日程を描ける():
    root = pathlib.Path("/home/toyoki05/growthnow-trial-app")
    if not root.exists():
        pytest.skip("試しの原本が無い")
    html = dg.render_figure("master_schedule", dg.load_data(root), doc_id="DOC-P01")
    svg = _check_fig(html)[0]
    t = _texts(svg)
    assert "稼働（2028-01）" in t and "2027 年" in t and "2028 年" in t
    assert "大日程は WBS から作った" in html and "…" not in html
