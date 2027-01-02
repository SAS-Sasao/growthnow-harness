"""システム化業務フロー（tools/system_flow.py）: 誰が・どのシステムを使って・何をするかの図と対の表。

手順と画面・機能・データの対応、全体（業務の単位）と業務ごと（手順の粒度）の配置、線が箱の文字を横切らないこと、
PowerPoint・Excel・HTML への出し方。
"""
import random
import pathlib
import re
import zipfile

import business_overview as BO
import design_books as DB
import diagrams as dg
import figure_lint as FL
import pytest
import render
import render_slides as rs
import spec_check
import system_flow as sf
import yaml
from openpyxl import load_workbook
from pptx import Presentation
from test_render import make

ROOT = pathlib.Path(__file__).resolve().parents[2]
STAKEHOLDERS = """
items:
  - {id: SH-01, role: 医療機関の担当者, dept: 医療機関, side: 社外}
  - {id: SH-02, role: 営業事務, dept: 業務課, side: 社内}
  - {id: SH-03, role: 経理の担当, dept: 経理部, side: 社内}
"""
BUSINESS = """
overview: {system: 販売管理システム}
processes:
  - id: BP-01
    name: 受注
    trigger: 注文が届く
    next_process: [BP-02]
    outcomes: [{id: OC-1, label: 受注が確定する}]
    flow:
      - {id: BP-01-S01, kind: start, actor: SH-01, step: 医療機関が注文する, means: paper}
      - {id: BP-01-S02, kind: decision, actor: SH-01, step: 注文の経路を選ぶ, label: 注文の経路,
         branch: [{when: Web, to: S03}, {when: 電話, to: S04}]}
      - {id: BP-01-S03, actor: SH-01, step: 画面から注文を出す, label: Web で注文を出す, means: screen, fn: [FN-001], next: S05}
      - {id: BP-01-S04, actor: SH-02, step: 電話の注文を登録する, means: screen, fn: [FN-002], next: S05}
      - {id: BP-01-S05, actor: system, step: 与信の限度を超えるか, kind: decision, fn: [FN-003],
         branch: [{when: 超える, to: S06}, {when: 超えない, to: S07}]}
      - {id: BP-01-S06, actor: SH-03, step: 与信の超過を承認する, means: screen, fn: [FN-004], next: S07}
      - {id: BP-01-S07, actor: system, step: 受注を確定する, fn: [FN-005], means: auto, next: OC-1}
  - id: BP-02
    name: 出荷指示
    trigger: 受注が確定する
    outcomes: [{id: OC-2, label: 出荷する}]
    flow:
      - {id: BP-02-S01, actor: system, step: 出荷の指示を倉庫へ送る, means: auto, fn: [FN-006], next: OC-2}
  - id: BP-09
    name: 全体（受注から出荷までのつなぎ）
    on_overview: false
    on_overview_note: ほかの業務のつなぎ
    flow:
      - {id: BP-09-S01, actor: SH-02, step: 全体をつなぐ}
"""
FUNCTIONAL = """
items:
  - {id: FN-001, name: Web の注文, kind: 機能}
  - {id: FN-002, name: 受注の登録, kind: 機能}
  - {id: FN-003, name: 与信の確認, kind: 機能}
  - {id: FN-004, name: 与信の承認, kind: 機能}
  - {id: FN-005, name: 受注の確定, kind: 機能}
  - {id: FN-006, name: 出荷の指示の連携, kind: 外部IF}
screens:
  - {id: SC-01, name: Web 注文, users: [SH-01], functions: [FN-001], bp: [BP-01]}
  - {id: SC-02, name: 受注登録, users: [SH-02], functions: [FN-002, FN-005], bp: [BP-01]}
  - {id: SC-03, name: 保留の承認, users: [SH-03], functions: [FN-004], bp: [BP-01]}
"""
DATA_MODEL = """
items:
  - {id: CE-001, name: 受注, fn: [FN-001, FN-002, FN-005]}
  - {id: CE-002, name: 与信限度, fn: [FN-003, FN-004]}
  - {id: CE-003, name: 出荷指示, fn: [FN-006]}
"""
SOURCES = {"business-requirements": BUSINESS, "stakeholders": STAKEHOLDERS, "functional-requirements": FUNCTIONAL, "data-model": DATA_MODEL}
BR_PATH = "docs/01-requirements/02-business"
SYS_PATH = "docs/01-requirements/03-system"
FILES = {f"{BR_PATH}/business-requirements.yaml": BUSINESS, f"{BR_PATH}/stakeholders.yaml": STAKEHOLDERS,
         f"{SYS_PATH}/functional-requirements.yaml": FUNCTIONAL, f"{SYS_PATH}/data-model.yaml": DATA_MODEL}


def data() -> dict:
    d = {k: yaml.safe_load(v) for k, v in SOURCES.items()}
    dg.set_people(d)
    return d


def step(model: dict, bp: str, no: int) -> dict:
    return next(n for n in model["nodes"] if n["bp"] == bp and n["no"] == no)


# ---------------------------------------------------------------- 原本の対応
def test_手順の機能から画面とデータをたどる():
    d = data()
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    reg = step(m, "BP-01", 4)
    assert (reg["screen"], reg["func"], reg["data"]) == (["受注登録"], ["受注の登録"], ["受注"])
    auto = step(m, "BP-01", 7)   # システムの手順は画面を使わない
    assert auto["lane"] == sf.SYS and auto["screen"] == [] and auto["data"] == ["受注"]


def test_原本に書いた画面とデータを優先する():
    d = data()
    flow = d["business-requirements"]["processes"][0]["flow"]
    flow[3]["screen"] = ["SC-01"]
    flow[3]["data"] = []
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    assert step(m, "BP-01", 4)["screen"] == ["Web 注文"] and step(m, "BP-01", 4)["data"] == []


def test_設計の画面とCRUDを使う():
    d = data()
    d["screens"] = {"items": [{"id": "SC-02", "name": "受注の入力", "fn": ["FN-002"]}]}
    d["crud"] = {"items": [{"fn": "FN-002", "entity": "マスタ", "ops": "R"}, {"fn": "FN-002", "entity": "受注", "ops": "CR"}]}
    m = sf.detail_model(d, sf.Refs(d, "design", [{"id": "EN-001", "name": "受注"}]), "BP-01")
    reg = step(m, "BP-01", 4)
    assert reg["screen"] == ["受注の入力"] and (reg["data"], reg["read"]) == (["受注 C"], ["マスタ", "受注"])   # 書く表と読む表を分ける


# ---------------------------------------------------------------- 全体と業務ごと
def test_全体の図は業務ごとの段で_つなぎの業務は除く():
    d = data()
    m = sf.overview_model(d, sf.Refs(d))
    assert [n for _, n in m["bands"]] == ["受注", "出荷指示"]
    assert ("BP-01", "BP-02", "") in m["edges"]
    rows = sf.table_rows(d, m)
    who = next(r for r in rows if r["bp"] == "受注")["who"]
    assert [x.split(": ")[0] for x in who.split("／")] == ["医療機関の担当者", "営業事務", "経理の担当"], who
    d["business-requirements"]["processes"][1].update(on_overview=False, on_overview_note="移行のときだけ")
    m = sf.overview_model(d, sf.Refs(d))
    assert [n for _, n in m["bands"]] == ["受注"] and not any("注文の経路" in t for n in m["nodes"] for t in n["texts"])
    html = dg.render_figure("system_flow", d, doc_id="DOC-R02")
    assert "全体図に描かない業務" in html and "出荷指示（移行のときだけ）" in html
    assert "業務全体を見渡すときは" in html and "DOC-R01" in html.split("業務全体を見渡すときは")[1].split("</p>")[0], html


def test_作るシステムの呼び名は業務全体図と同じ所から取る():
    d = data()
    assert "販売管理システム" in sf.layout(sf.overview_model(d, sf.Refs(d)))[0]["lane_names"]
    del d["business-requirements"]["overview"]
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    assert "この案件で作るシステム" in [h[2] for h in sf.layout(m)[0]["heads"]]
    assert "この案件で作るシステム" in {r["who"] for r in sf.table_rows(d, m)}
    assert "この案件で作るシステム" in sf.layout(sf.overview_model(d, sf.Refs(d)))[0]["lane_names"]


def _with_partners() -> dict:
    d = data()
    d["business-requirements"]["overview"]["parties"] = [{"name": "銀行", "kind": "org"}]
    d["business-requirements"]["items"] = [{"id": "BR-001", "process": "BP-01"}, {"id": "BR-002", "process": "BP-02"}]
    d["functional-requirements"]["items"] += [
        {"id": "FN-011", "name": "会計システムへの仕訳の送信", "kind": "外部IF", "br": ["BR-001"]},
        {"id": "FN-012", "name": "銀行からの入金の明細の取込", "kind": "外部IF", "br": ["BR-001"]},
        {"id": "FN-013", "name": "出荷の実績の連携（倉庫管理システム）", "kind": "外部IF", "br": ["BR-002"]},
        {"id": "FN-014", "name": "注文の取込", "kind": "外部IF", "br": ["BR-001"]}]
    dg.set_people(d)
    return d


def test_外部IFの相手を箱にして向きの分かるものだけ矢じりを付ける():
    d = _with_partners()
    pages = sf.layout(sf.overview_model(d, sf.Refs(d)))
    assert len(pages) == 1
    p = pages[0]
    boxes = {s["id"]: "".join(s["lines"]) for s in p["shapes"] if s["shape"] == "ext"}
    for name in ("会計システム", "銀行", "倉庫管理システム"):
        assert any(name in t for t in boxes.values()), (name, boxes)
    got = {}
    for ln in p["lines"]:
        for e, way in (("to", "out"), ("from", "in")):
            if ln[e] in boxes:
                name = next(n for n in ("会計システム", "銀行", "倉庫管理システム") if n in boxes[ln[e]])
                got[name] = (way, ln["noarrow"], ln["kind"])
    assert got["会計システム"][::2] == ("out", "info") and got["銀行"][::2] == ("in", "info"), got
    assert not got["会計システム"][1] and got["倉庫管理システム"][1]   # 向きの記載が無い相手だけ、矢じりを付けない


def test_送ると受けるの両方がある外部のシステムは_両端に矢じりを付ける():
    d = _with_partners()
    d["functional-requirements"]["items"] += [
        {"id": "FN-015", "name": "倉庫管理システムへの出荷指示の送信", "kind": "外部IF", "br": ["BR-002"]},
        {"id": "FN-016", "name": "倉庫管理システムからの出荷実績の取込", "kind": "外部IF", "br": ["BR-002"]}]
    d["functional-requirements"]["items"] = [f for f in d["functional-requirements"]["items"] if f["id"] != "FN-013"]
    dg.set_people(d)
    m = sf.overview_model(d, sf.Refs(d))
    p, = sf.layout(m, sf.OVERVIEW_H)
    name = {s["id"]: "".join(s["lines"]) for s in p["shapes"]}
    ln, = [x for x in p["lines"] if "倉庫管理システム" in name[x["from"]] + name[x["to"]]]
    assert ln["both"] and not ln["noarrow"]
    assert not any("矢じりの無い" in x for x in m["notes"])
    f = dg.Fig("system_flow", "DOC-R02")
    sf._svg_line(f, ln)
    assert "marker-start" in f.parts[-1] and "marker-end" in f.parts[-1]
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    s = prs.slides.add_slide(prs.slide_layouts[6])
    sf.draw_pptx(rs, s, p, rs.MARGIN, rs.BODY_TOP)
    parts = [x for x in s.shapes if x.name.startswith(f"線:{ln['from']}→{ln['to']}")]   # 折れる線は、直線の部品に分けて描く
    assert parts[0]._element.xpath(".//a:headEnd") and parts[-1]._element.xpath(".//a:tailEnd")
    assert sum(len(x._element.xpath(".//a:headEnd | .//a:tailEnd")) for x in parts) == 2
    book = sf.Drawing("222222", "1F4E79", "E3EAF1", "999999", "BIZ UDPゴシック")
    book.line((0, 0), (10, 0), arrow=True, head=True)
    assert book.xml().count("<a:headEnd") == 1


def test_手順が使う外部IFは業務の図にも相手を出す():
    d = _with_partners()
    d["business-requirements"]["processes"][0]["flow"][-1]["fn"] = ["FN-005", "FN-011"]
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    pages = sf.layout(m)
    assert "会計システム" in {h[2] for p in pages for h in p["heads"]}
    assert any("会計システム" in r["ext"] for r in sf.table_rows(d, m))
    for p in pages:
        assert FL.lint(p["shapes"], p["lines"], p["labels"], {k for k, _ in p["legend"]}, p["entries"], p["right"]) == []


def test_題の数え方は業務全体図と同じ():
    d = _people(n_in=1, n_ext=0, main_steps=12)
    dg.set_people(d)
    assert "（12 の業務）" in dict(sf.overview_model(d, sf.Refs(d))["title"])["範囲"]


def test_分けた業務は機能を使う手順に絞る():
    d = data()
    m = sf.detail_model(d, sf.Refs(d), "BP-01", {"FN-004"})
    assert [n["no"] for n in m["nodes"] if n["no"]] == [5, 6]
    assert sf.detail_model(d, sf.Refs(d), "BP-01", {"FN-999"}) is None


def crossings(page: dict) -> list:
    """線分が、両端でない箱の文字の所（少し内側。ひし形は中の半分）を通るもの。"""
    out = []
    for ln in page["lines"]:
        for p, q in zip(ln["pts"], ln["pts"][1:]):
            for s in page["shapes"]:
                if s["id"] in (ln["from"], ln["to"]):
                    continue
                x, y, w, h = s["x"], s["y"], s["w"], s["h"]
                r = (x + w / 4, y + h / 4, x + 3 * w / 4, y + 3 * h / 4) if s["shape"] == "decision" else (x + 3, y + 3, x + w - 3, y + h - 3)
                if rs._cross((p, q), r):
                    out.append((ln["from"], ln["to"], s["id"]))
    return out


def pages_of(of, max_h=None):
    d = data()
    m = sf.detail_model(d, sf.Refs(d), of) if of else sf.overview_model(d, sf.Refs(d))
    return sf.layout(m, max_h)


@pytest.mark.parametrize("of,max_h", [(None, None), ("BP-01", None), ("BP-01", 330.0), (None, 260.0)])
def test_線は箱の文字を横切らず_図は幅に収まる(of, max_h):
    for page in pages_of(of, max_h):
        assert crossings(page) == []
        assert page["w"] <= sf.MAX_W + 0.5
        ids = [s["id"] for s in page["shapes"]]
        assert len(ids) == len(set(ids))
        for ln in page["lines"]:
            assert ln["from"] in ids and ln["to"] in ids


def test_高さが足りなければ段に分け_続きの印でつなぐ():
    pages = pages_of("BP-01", 330.0)
    assert len(pages) > 1
    conns = [s["lines"][0] for p in pages for s in p["shapes"] if s["shape"] == "conn"]
    assert conns and all(conns.count(c) >= 2 for c in conns)   # 出る側と入る側。同じ行き先へ 2 本あれば、出る側が 2 つになる


def test_形と線の種類は凡例に出る():
    page = pages_of("BP-01")[0]
    kinds = {k for k, _ in page["legend"]}
    assert {"start", "end", "work", "syswork", "func", "screen", "data", "decision", "flow", "info"} <= kinds
    assert [h[2] for h in page["heads"]][-1] == "販売管理システム"
    assert [v for _, v in page["title"]][0] == "受注"


def test_列が多くても業務の図は担当の名前の列を全部残す():
    d = data()
    sh = d["stakeholders"]["items"]
    flow = d["business-requirements"]["processes"][1]["flow"]
    for i in range(10, 16):
        sh.append({"id": f"SH-{i}", "role": f"部署の担当{i}", "dept": "本社", "side": "社内"})
        flow.insert(0, {"id": f"BP-02-S{i}", "actor": f"SH-{i}", "step": f"確認する{i}"})
    dg.set_people(d)
    page = sf.layout(sf.detail_model(d, sf.Refs(d), "BP-02"))[0]
    heads = [h[2] for h in page["heads"]]
    assert {f"部署の担当{i}" for i in range(10, 16)} <= set(heads), heads
    assert not any("その他" in h for h in heads)


# ---------------------------------------------------------------- 出力
def test_図の種類に登録されている():
    import spec_check
    assert "system_flow" in dg.KINDS and "system_flow" in spec_check.FIG_KINDS
    html = dg.render_figure("system_flow", data(), doc_id="DOC-R02")
    assert "情報の流れ" in html and "販売管理システム" in html
    assert "Web 注文" in html and "与信限度" in html and "画面の操作と登録するデータは" in html   # 全体には画面とデータの名前まで（どの操作でどのテーブルに書くかは基本設計の図）
    assert "Web 注文" in dg.render_figure("system_flow", data(), doc_id="DOC-D03", of="BP-01")


def test_要件定義書のHTMLは図と対の表だけを出す(tmp_path):
    root = make(tmp_path, FILES)
    res = render.render(root, root / "deliverables", today="2026-01-01", office_fit="off")
    assert not res["errors"]
    html = next((root / "deliverables").rglob("DOC-R02_*.html")).read_text(encoding="utf-8")
    sec = html[html.index('<h2 id="p1.1">'):html.index('<h2 id="p2">')]
    assert "<svg" in sec and "図の対の表" in sec and "processes" not in sec


def test_PowerPointの線は致命の指摘が無い():
    d = data()
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    for of in (None, "BP-01"):
        m = sf.detail_model(d, sf.Refs(d), of) if of else sf.overview_model(d, sf.Refs(d))
        for page in sf.layout(m, 340.0):
            s = prs.slides.add_slide(prs.slide_layouts[6])
            sf.draw_pptx(rs, s, page, rs.MARGIN, rs.BODY_TOP)
    bad = [x for s in prs.slides for x in rs.line_crossings(s) + rs.line_overlaps(s) if x["fatal"]]
    assert bad == []


def test_スライドに図と対の表の枚が出る(tmp_path):
    root = make(tmp_path, FILES)
    m = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2] / "templates/slides/r02.yaml").read_text(encoding="utf-8"))
    sec = next(x for x in m["slides"] if x["type"] == "system_flow")
    assert (root / sec["source"]).exists()
    m = {**m, "slides": [sec]}
    mp = root / "r02.yaml"
    mp.write_text(yaml.safe_dump(m, allow_unicode=True), encoding="utf-8")
    res = rs.render(root, root / "out", mapping_path=mp)
    titles = [s.shapes.title.text for s in Presentation(res["path"]).slides if s.shapes.title is not None]
    assert any("システム化業務フロー" in t and "2 つの業務で" in t for t in titles)
    assert any("対の表" in t for t in titles)


def test_基本設計書のExcelに図形と対の表のシートがある(tmp_path):
    root = make(tmp_path, {**FILES, "docs/02-design/01-functions/functions.yaml": """
        meta: {title: 機能一覧, renders_to: [{doc: DOC-D11, part: "1"}]}
        items:
          - {id: FN-001, name: Web の注文, business: 受注}
          - id: FN-002
            name: 受注の登録
            business: 受注
            backend:
              steps:
                - {kind: 更新, what: 受注を作る, entity: 受注, op: C}
          - {id: FN-003, name: 与信の確認, business: 受注}
          - {id: FN-004, name: 与信の承認, business: 受注}
          - {id: FN-005, name: 受注の確定, business: 受注}
          - {id: FN-006, name: 出荷の指示の連携, business: 出荷指示}
    """, "docs/02-design/01-functions/system-flows.yaml": """
        meta: {title: システム化業務フローの操作, renders_to: [{doc: DOC-D03, part: "1"}]}
        items:
          - step: BP-01-S04
            actions: [{screen: SC-02, operation: 登録, fn: FN-002}]
    """})
    render.render(root, root / "deliverables", today="2026-01-01", office_fit="off")
    book = next(p for p in (root / "deliverables").glob("30-設計/31-基本設計/*基本設計書/*受注*.xlsx"))
    wb = load_workbook(book)
    name = next(n for n in wb.sheetnames if "システム化業務フロー" in n)
    ws = wb[name]
    cells = [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert {"操作・起動", "書くテーブル（C・U・D）", "読むテーブル"} <= set(cells)
    assert any("受注登録「登録」" in c for c in cells), cells
    assert any(c.startswith("受注") and c.endswith(" C") for c in cells), cells
    z = zipfile.ZipFile(book)
    xml = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("xl/drawings/drawing"))
    assert 'name="線:' in xml and "受注登録" in xml
    assert DB.toc_mismatches(book) == []


def test_手順の画面とデータの参照を検査する(tmp_path):
    import spec_check
    root = make(tmp_path, {**FILES, f"{BR_PATH}/business-requirements.yaml": BUSINESS.replace(
        "means: screen, fn: [FN-002], next: S05}", "means: screen, fn: [FN-002], next: S05, screen: [SC-09], data: [CE-001, 受注, 受注票]}")})
    rep = spec_check.Report()
    spec_check.check_flows(spec_check.Repo(root, rep), rep)
    msgs = [str(x) for x in rep.errors if "screen" in str(x) or "data" in str(x)]
    assert len(msgs) == 2 and "SC-09" in msgs[0] and "受注票" in msgs[1]   # データモデルの名前（受注）は良い


# 図形の接続点の番号 → 辺（PowerPoint の presetShapeDefinitions の cxnLst の順）
SITES = {"can": {1: "top", 2: "left", 3: "bottom", 4: "right"}, "ellipse": {0: "top", 2: "left", 4: "bottom", 6: "right"}}


def test_円柱と丸に貼る線の接続点は_線の端の辺を指す():
    d = data()
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    for of in (None, "BP-01"):
        m = sf.detail_model(d, sf.Refs(d), of) if of else sf.overview_model(d, sf.Refs(d))
        for page in sf.layout(m, 340.0):
            sf.draw_pptx(rs, prs.slides.add_slide(prs.slide_layouts[6]), page, rs.MARGIN, rs.BODY_TOP)
    seen = set()
    for s in prs.slides:
        by_id = {sh.shape_id: sh for sh in s.shapes}
        for c in s.shapes:
            x = c._element
            for el in x.iter():
                tag = el.tag.rsplit("}", 1)[-1]
                if tag not in ("stCxn", "endCxn"):
                    continue
                sh = by_id[int(el.get("id"))]
                geom = sh._element.spPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom")
                prst = geom.get("prst") if geom is not None else ""
                if prst not in SITES:
                    continue
                px, py = (c.begin_x, c.begin_y) if tag == "stCxn" else (c.end_x, c.end_y)
                at = {"top": (sh.left + sh.width // 2, sh.top), "bottom": (sh.left + sh.width // 2, sh.top + sh.height),
                      "left": (sh.left, sh.top + sh.height // 2), "right": (sh.left + sh.width, sh.top + sh.height // 2)}
                side = SITES[prst][int(el.get("idx"))]
                assert abs(px - at[side][0]) < 200 and abs(py - at[side][1]) < 200, (c.name, tag, side)
                seen.add(prst)
    assert seen == {"can", "ellipse"}


def test_頁をまたぐ続きの丸は重ならず_行き先が同じなら同じ字():
    d = data()
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    hit = 0
    for max_h in range(120, 420, 20):
        pages = sf.layout(m, float(max_h))
        letters = {}
        for p in pages:
            conns = [s for s in p["shapes"] if s["shape"] == "conn"]
            for i, a in enumerate(conns):
                for b in conns[i + 1:]:
                    assert abs(a["x"] - b["x"]) >= a["w"] or abs(a["y"] - b["y"]) >= a["h"], (max_h, p["page"], a["id"], b["id"])
            hit += len(conns) > 1
            for ln in p["lines"]:
                for s in conns:
                    if ln["from"] == s["id"]:     # 行き先 → 字
                        letters.setdefault(ln["to"], set()).add(s["lines"][0])
        assert all(len(v) == 1 for v in letters.values()), letters
    assert hit


def test_条件の札はPowerPointの枠の余白を引いても1行に入る幅():
    d = data()
    dg.set_people(d)
    labels = [lb for p in sf.layout(sf.detail_model(d, sf.Refs(d), "BP-01")) for lb in p["labels"]]
    assert labels
    for lb in labels:
        text = sum(1.0 if ord(c) > 255 else 0.7 for c in lb["text"]) * sf.PT
        assert lb["w"] - rs.Inches(0.04) * 2 / 12700 >= text + 3, lb


def test_分岐が3本で頁をまたいでも線は札に重ならない():
    d = data()
    s2 = d["business-requirements"]["processes"][0]["flow"][1]
    s2["branch"] = [{"when": "Web", "to": "S03"}, {"when": "電話・FAX", "to": "S04"}, {"when": "EDI", "to": "S05"}]
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    for max_h in (150.0, 200.0, 260.0, 345.0):
        for page in sf.layout(m, max_h):
            sf.draw_pptx(rs, prs.slides.add_slide(prs.slide_layouts[6]), page, rs.MARGIN, rs.BODY_TOP)
    bad = [x for s_ in prs.slides for x in rs.line_crossings(s_) + rs.line_overlaps(s_) if x["fatal"]]
    assert bad == []


def test_条件の札は図の枠の下へ出ない():
    d = data()
    s2 = d["business-requirements"]["processes"][0]["flow"][1]
    s2["branch"] = [{"when": "Web", "to": "S03"}, {"when": "電話・FAX", "to": "S04"}, {"when": "EDI", "to": "S05"}]
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    for max_h in (150.0, 200.0, 260.0, 345.0, 600.0):
        for page in sf.layout(m, max_h):
            for lb in page["labels"]:
                assert lb["y"] + lb["h"] <= page["h"], (max_h, lb)


def test_システム化業務フローの道具が変わればスライドは作り直しになる(monkeypatch):
    mp = pathlib.Path(__file__).resolve().parents[2] / "templates/slides/r02.yaml"
    base = rs.generator_digest(mp)
    orig = rs.FP.reachable

    def changed(*a, **k):
        used = dict(orig(*a, **k))
        used["system_flow"] = used.get("system_flow", "") + "# 変えた"
        return used
    monkeypatch.setattr(rs.FP, "reachable", changed)
    assert rs.generator_digest(mp) != base


def _people(n_in: int, n_ext: int, main_steps: int = 3) -> dict:
    """社内の担当 n_in 人・社外の担当 n_ext 人。社内の 1 人目は 3 つの業務に出る。"""
    persons = [(f"IN{i}", f"社内{i}", "社内") for i in range(n_in)] + [(f"EX{i}", f"社外{i}", "関係する外部") for i in range(n_ext)]
    procs = [{"id": f"BP-{i:02d}", "name": f"業務{i}", "flow": []} for i in range(1, main_steps + 1)]
    for p in procs:
        p["flow"].append({"id": p["id"] + "-S01", "actor": "IN0", "step": "登録する"})
    for i, (sid, _, _) in enumerate(persons[1:], 2):
        procs[0]["flow"].append({"id": f"BP-01-S{i:02d}", "actor": sid, "step": "確認する"})
    return {"business-requirements": {"processes": procs},
            "stakeholders": {"items": [{"id": s, "role": r, "side": side} for s, r, side in persons]}}


def _overview(data: dict, max_h: float | None = 345.0, max_w: float | None = None) -> list[dict]:
    dg.set_people(data)
    return sf.layout(sf.overview_model(data, sf.Refs(data, "req")), max_h, max_w or sf.MAX_W)


def _cross(a, b, s, m=0.5) -> bool:
    """縦か横の線分 a-b が、箱 s の中を通るか。"""
    x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
    return x0 < s["x"] + s["w"] - m and x1 > s["x"] + m and y0 < s["y"] + s["h"] - m and y1 > s["y"] + m


def _sound(p: dict, max_h: float = sf.OVERVIEW_H) -> None:
    """全体の図の 1 枚: はみ出し・重なり・線が箱を横切る・字の大きさ・箱に字が入る。"""
    assert p["w"] <= sf.MAX_W + sf.FIT and p["h"] <= max_h + sf.FIT, (p["w"], p["h"])
    assert p["pt"] >= 9.0
    t = p["table"]
    for s in p["shapes"]:
        assert t["x"][0] <= s["x"] and s["x"] + s["w"] <= t["x"][-1] and t["y"][0] <= s["y"] and s["y"] + s["h"] <= t["y"][-1] + 0.1, s
        assert len(s["lines"]) * p["lh"] <= s["h"] and all(rs.text_width_em(x) * p["pt"] <= s["w"] for x in s["lines"]), s
        assert sum(a <= s["x"] and s["x"] + s["w"] <= b for a, b in zip(t["x"], t["x"][1:])) == 1, s   # 1 つの列の中
        assert sum(a <= s["y"] and s["y"] + s["h"] <= b + 0.1 for a, b in zip(t["y"], t["y"][1:])) == 1, s   # 1 つの段の中
    for ln in p["lines"]:
        for a, b in zip(ln["pts"], ln["pts"][1:]):
            assert abs(a[0] - b[0]) < 0.1 or abs(a[1] - b[1]) < 0.1, ln
            assert not [s["id"] for s in p["shapes"] if _cross(a, b, s)], ln
            assert t["x"][0] <= min(a[0], b[0]) and max(a[0], b[0]) <= t["x"][-1] and max(a[1], b[1]) <= t["y"][-1], ln
    assert FL.lint(p["shapes"], p["lines"], p["labels"], {k for k, _ in p["legend"]}, p["entries"], p["right"]) == []


def _head(p: dict) -> list[str]:
    return ["".join(c["lines"]) for c in p["table"]["heads"]]


def test_全体の図は_業務と社外と部署と画面と機能とデータと外部の列を_1枚に並べる():
    d = _with_partners()
    p, = _overview(d, sf.OVERVIEW_H)
    _sound(p)
    assert _head(p) == ["業務", "医療機関医療機関の担当者", "業務課営業事務", "経理部経理の担当", "販売管理システム", "画面", "機能", "データ", "外部のシステム"], _head(p)
    at = {s["id"]: s for s in p["shapes"]}
    x = p["table"]["x"]
    assert p["table"]["strong_x"] == [x[4], x[7]]   # 作るシステムの左右の境
    names = {s["shape"]: "".join("".join(q["lines"]) for q in p["shapes"] if q["shape"] == s["shape"]) for s in p["shapes"]}
    for k, want in (("screen", ["Web 注文", "受注登録", "保留の承認"]), ("func", ["Web の注文", "受注の登録", "与信の確認", "与信の承認", "受注の確定", "出荷の指示の連携"]),
                    ("data", ["受注", "与信限度", "出荷指示"]), ("ext", ["会計システム", "銀行", "倉庫管理システム"])):
        assert all(w in names[k] for w in want), (k, names[k])
    assert not any("注文の経路" in t or "医療機関が注文する" in t for t in names.values())   # 分かれ目ときっかけの名前は出さない
    assert at["biz-BP-01"]["y"] < at["biz-BP-02"]["y"]


def test_全体の図は_同じ本部の担当を1列にまとめ_誰か分からない作業だけ担当の名前を頭に書く():
    d = data()
    d["stakeholders"]["items"] = [{"id": "SH-01", "role": "医療機関の担当者", "dept": "医療機関", "side": "社外"},
                                  {"id": "SH-02", "role": "営業事務", "dept": "営業本部の業務課", "side": "社内"},
                                  {"id": "SH-03", "role": "営業", "dept": "営業本部", "side": "社内"}, {"id": "SH-04", "role": "商品部", "dept": "商品部", "side": "社内"}]
    d["business-requirements"]["processes"][1]["flow"].append({"id": "BP-02-S02", "actor": "SH-04", "step": "商品を確かめる"})
    p, = _overview(d, sf.OVERVIEW_H)
    _sound(p)
    assert _head(p)[1:4] == ["医療機関医療機関の担当者", "営業本部営業事務・営業", "商品部"], _head(p)
    work = ["".join(s["lines"]) for s in p["shapes"] if s["shape"] == "syswork"]
    assert "営業事務: 電話の注文を登録する" in work and "営業: 与信の超過を承認する" in work and "商品を確かめる" in work, work


def test_全体の図の線は_画面を使う作業だけが画面へ引き_情報の流れは点線():
    d = _with_partners()
    d["business-requirements"]["processes"][0]["flow"].insert(5, {"id": "BP-01-S20", "actor": "SH-02", "step": "控えを郵送する"})
    p, = _overview(d, sf.OVERVIEW_H)
    _sound(p)
    at = {s["id"]: s for s in p["shapes"]}
    mail = next(s["id"] for s in p["shapes"] if "控えを郵送する" in "".join(s["lines"]))
    assert not [x for x in p["lines"] if mail in (x["from"], x["to"])]
    used = [x for x in p["lines"] if at[x["to"]]["shape"] == "screen"]
    assert len(used) == 3 and all(x["kind"] == "work" and at[x["from"]]["shape"] == "syswork" for x in used)
    kinds = {(at[x["from"]]["shape"], at[x["to"]]["shape"]): x["kind"] for x in p["lines"]}
    assert kinds[("screen", "func")] == kinds[("func", "data")] == "info" and kinds[("biz", "biz")] == "work"
    assert all(x["kind"] == "info" for x in p["lines"] if "ext" in (at[x["from"]]["shape"], at[x["to"]]["shape"]))


def test_全体の図は_語の途中で折らない幅を先に取る():
    d = yaml.safe_load(yaml.safe_dump(_with_partners(), allow_unicode=True).replace("会計システム", "医療機関の EDI"))
    d["functional-requirements"]["items"] += [{"id": f"FN-9{i:02d}", "name": f"受注の取込{i}", "kind": "機能"} for i in range(12)]
    for b in d["business-requirements"]["processes"]:   # 機能が多く、幅を機能の列へ回したくなる案件
        b["flow"].append({"id": f"{b['id']}-S90", "actor": "system", "step": "取り込む", "fn": [f"FN-9{i:02d}" for i in range(12)]})
    p, = _overview(d, None, 600.0)
    box = next(s for s in p["shapes"] if s["shape"] == "ext" and "EDI" in "".join(s["lines"]))
    assert box["lines"][0].startswith("医療機関"), box["lines"]


def test_HTML_の全体の図は_狭い頁でも字を縮めず_広い頁では大きく出す():
    html_ = dg.fig_system_flow(data(), doc_id="DOC-R02")
    lo, hi = (float(re.search(rf"{k}-width:([\d.]+)px", html_).group(1)) for k in ("min", "max"))
    w = float(re.search(r'viewBox="0 0 (\d+)', html_).group(1))
    assert lo == w and hi >= w * 1.3
    assert "拡大" in html_


def test_スライドの全体の図は_業務と見出しの2行目も太字():
    d = data()
    d["business-requirements"]["processes"][1]["name"] = "出荷指示・出荷実績・配送の確認"
    p, = _overview(d, None, 560.0)
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    s = prs.slides.add_slide(prs.slide_layouts[6])
    sf.draw_pptx(rs, s, p, rs.MARGIN, rs.BODY_TOP)
    box = next(x for x in s.shapes if x.name.endswith("biz-BP-02"))
    assert len(box.text_frame.paragraphs) > 1 and all(r.font.bold for q in box.text_frame.paragraphs for r in q.runs)


def test_全体の図は_続く業務を上に随時の業務を下に置き_濃い線で分ける():
    d = data()
    procs = d["business-requirements"]["processes"]
    procs.insert(1, {"id": "BP-03", "name": "マスタの管理", "flow": [{"id": "BP-03-S01", "actor": "SH-02", "step": "登録する"}]})
    p, = _overview(d, sf.OVERVIEW_H)
    _sound(p)
    order = [s["id"] for s in sorted((s for s in p["shapes"] if s["shape"] == "biz"), key=lambda s: s["y"])]
    assert order == ["biz-BP-01", "biz-BP-02", "biz-BP-03"] and p["table"]["strong_y"] == [p["table"]["y"][2]]
    assert sf.overview_lead(sf.overview_model(d, sf.Refs(d, "req"))) == "上の 2 段は受注から出荷指示まで続く流れ、下の 1 段は随時行う業務。"
    procs.pop(1)
    p, = _overview(d, sf.OVERVIEW_H)
    assert p["table"]["strong_y"] == []


def test_全体の図は_高さの余りを段に配る():
    p, = _overview(data(), sf.OVERVIEW_H)
    _sound(p)
    q, = _overview(data(), None)
    hs = lambda x: [b - a for a, b in zip(x["table"]["y"], x["table"]["y"][1:])]   # noqa: E731
    assert all(a >= b for a, b in zip(hs(p), hs(q))) and sum(hs(p)) > sum(hs(q))


@pytest.mark.parametrize("n", [10, 14])
def test_全体の図は_入らないときは縮めず2枚に分け_続きの印でつなぐ(n):
    d = _people(n_in=6, n_ext=3, main_steps=n)
    procs = d["business-requirements"]["processes"]
    for i, b in enumerate(procs):
        b["flow"].append({"id": f"{b['id']}-S90", "actor": "system", "step": "まとめて処理する", "fn": [f"FN-{i}{j}0" for j in range(1, 7)]})
        b["next_process"] = [procs[i + 1]["id"]] if i + 1 < n else []
    d["functional-requirements"] = {"items": [{"id": f"FN-{i}{j}0", "name": f"業務{i}の長い名前の機能その{j}", "kind": "機能"} for i in range(n) for j in range(1, 7)]}
    pages = _overview(d, sf.OVERVIEW_H)
    assert len(pages) >= 2
    for p in pages:
        _sound(p)
    assert [s["id"] for p in pages for s in p["shapes"] if s["shape"] == "biz"] == [f"biz-{b['id']}" for b in procs]
    text = "".join("".join(s["lines"]) for p in pages for s in p["shapes"] if s["shape"] == "func")
    assert all(f"業務{i}の長い名前の機能その{j}" in text for i in range(n) for j in range(1, 7)) and "ほか" not in text
    out = ["".join(s["lines"]) for s in pages[0]["shapes"] if s["shape"] == "conn"]
    assert out == ["A"] and "A" in ["".join(s["lines"]) for s in pages[1]["shapes"] if s["shape"] == "conn"]
    assert ("conn", "続きの記号") in pages[0]["legend"]


# ---------------------------------------------------------------- 1 枚に入らない案件の分け方（後でやること 584）
def _large(flows: int = 2, free: int = 4, depts: int = 0, steps: int = 4, fns: int = 9) -> dict:
    """続く流れ flows 本（各 steps 業務。原本の並びは流れどうしが混ざる）と、随時の業務 free 件。depts は、1 つの業務にだけ出る部署の数。
    fns は 1 つの業務の機能の数（9 なら、4〜5 業務で 1 枚が埋まる）。"""
    fn = lambda k: [f"FN-{k}{j}" for j in range(fns)]   # noqa: E731
    procs = [{"id": f"BP-{f}{s}", "name": f"流れ{f}の業務{s}", "next_process": [f"BP-{f}{s + 1}"] if s + 1 < steps else [],
              "flow": [{"id": f"BP-{f}{s}-S01", "actor": "SH-01", "step": "注文の内容を登録する", "fn": fn(f"{f}{s}")}]}
             for s in range(steps) for f in range(flows)]
    procs += [{"id": f"BP-9{i}", "name": f"随時の業務{i}", "flow": [{"id": f"BP-9{i}-S01", "actor": "SH-02", "step": "台帳を直す", "fn": fn(f"9{i}")}]} for i in range(free)]
    items = [{"id": "SH-01", "role": "営業", "side": "発注元", "dept": "営業部"}, {"id": "SH-02", "role": "経理", "side": "発注元", "dept": "経理部"}]
    for i in range(depts):
        items.append({"id": f"SH-5{i}", "role": f"第{i}管理部", "side": "発注元", "dept": f"第{i}管理部"})
        procs[i % len(procs)]["flow"].append({"id": f"{procs[i % len(procs)]['id']}-S5{i}", "actor": f"SH-5{i}", "step": f"書類{i}を確かめる"})
    fns = [{"id": x, "name": f"{x[3:]}の長い名前のとても大切な機能", "kind": "機能"} for p in procs for q in p["flow"] for x in q.get("fn", [])]
    return {"business-requirements": {"processes": procs}, "stakeholders": {"items": items}, "functional-requirements": {"items": fns}}


FIRST_MERGED = 9   # _large の部署がこの数になると、列が図の幅を超える


def _biz(p: dict) -> list[str]:
    return [s["id"].removeprefix("biz-") for s in sorted((s for s in p["shapes"] if s["shape"] == "biz"), key=lambda s: s["y"])]


def _cols(p: dict) -> list[tuple]:
    return [("".join(h["lines"]), round(h["x"], 1), round(h["w"], 1)) for h in p["table"]["heads"]]


def test_分けた全体の図は_つながる業務のまとまりを1枚に入れ_どの枚も同じ列と幅にする():
    pages = _overview(_large(), sf.OVERVIEW_H)
    for p in pages:
        _sound(p)
    assert [_biz(p) for p in pages] == [[f"BP-0{s}" for s in range(4)], [f"BP-1{s}" for s in range(4)], [f"BP-9{i}" for i in range(4)]]
    assert all(_cols(p) == _cols(pages[0]) for p in pages)   # 使わない部署の列も空のまま残す
    assert "経理部" in "".join(c[0] for c in _cols(pages[0]))
    assert not [s for p in pages for s in p["shapes"] if s["shape"] == "conn"]   # 流れの途中で切れない


def test_1つの流れが1枚に入らないときだけ_途中で分けて続きの印でつなぐ():
    pages = _overview(_large(flows=1, free=2, steps=12), sf.OVERVIEW_H)
    assert len(pages) >= 2 and [b for p in pages for b in _biz(p)] == [*(f"BP-0{s}" for s in range(12)), "BP-90", "BP-91"]
    for p in pages:
        _sound(p)
    assert all(_cols(p) == _cols(pages[0]) for p in pages)
    assert ["".join(s["lines"]) for s in pages[0]["shapes"] if s["shape"] == "conn"] == ["A"]


def test_随時の業務は_枚が増えるときだけ続く流れの下に入れる():
    free = lambda p: [b.startswith("BP-9") for b in _biz(p)]   # noqa: E731
    apart = _overview(_large(), sf.OVERVIEW_H)
    assert all(len(set(free(p))) == 1 for p in apart)   # 分けても枚の数が同じなら混ぜない
    pages = _overview(_large(flows=2, free=1), sf.OVERVIEW_H)
    mixed = [p for p in pages if len(set(free(p))) == 2]
    assert len(pages) == 2 and len(mixed) == 1
    for p in mixed:   # 混ざる枚では、続く流れが上、随時の業務が下
        assert free(p) == sorted(free(p)) and p["table"]["strong_y"]
    for p in pages:
        _sound(p)


def test_1つの業務だけの部署は_列が図の幅を超えるときだけ_そのほかの部署にまとめる():
    names = lambda p: [c[0] for c in _cols(p)]   # noqa: E731
    few = _overview(_large(depts=2), sf.OVERVIEW_H)
    assert len(few) > 1 and "そのほかの部署" not in names(few[0]) and {"第0管理部", "第1管理部"} <= set(names(few[0]))
    pages = _overview(_large(depts=12), sf.OVERVIEW_H)
    assert len(pages) > 1
    for p in pages:
        _sound(p)
        assert names(p).count("そのほかの部署") == 1 and not [n for n in names(p) if n.endswith("管理部")] and {"営業部営業", "経理部経理"} <= set(names(p))   # 2 つ以上の業務に出る部署は残す
    text = ["".join(s["lines"]) for p in pages for s in p["shapes"] if s["shape"] == "syswork"]
    assert all(f"第{i}管理部:書類{i}を確かめる" in [x.replace(" ", "") for x in text] for i in range(12)), text   # 部署の名前は箱の頭に残る


def test_1枚に収まる案件で部署をまとめるのは_箱の幅が下限を割るときだけ():
    for depts, merged in ((5, False), (14, True)):
        p, = _overview(_large(flows=1, free=0, depts=depts, steps=2, fns=2), sf.OVERVIEW_H)
        _sound(p)
        assert ("そのほかの部署" in [c[0] for c in _cols(p)]) is merged
        assert min(s["w"] for s in p["shapes"]) >= sf.O_MIN - 0.1


def test_まとめた列の箱の頭には_担当の名前だけでなく部署の名前も残す():
    d = _large(depts=12)
    for x in d["stakeholders"]["items"]:
        if x["id"] == "SH-50":
            x["role"] = "検査の係"
    pages = _overview(d, sf.OVERVIEW_H)
    text = "".join("".join(s["lines"]) for p in pages for s in p["shapes"] if s["shape"] == "syswork")
    assert "第0管理部" in text and "検査の係" in text


def test_分けた枚の題と文は_その枚の中身を言う():
    def words(d):
        dg.set_people(d)
        m = sf.overview_model(d, sf.Refs(d, "req"))
        return [sf.page_words(m, p) for p in sf.layout(m, sf.OVERVIEW_H)]
    assert words(_large()) == [("流れ0の業務0〜流れ0の業務3", "この枚の 4 段は、1 つの続く流れ。"), ("流れ1の業務0〜流れ1の業務3", "この枚の 4 段は、1 つの続く流れ。"),
                               ("随時の業務0など 4 業務", "この枚の 4 段は、随時行う業務。")]
    cut = words(_large(flows=1, free=0, steps=12))
    assert cut[0][1].endswith("次の枚へ続く流れ。") and cut[-1][1].endswith("前の枚の続き。")
    assert all(rs.text_width_em(t) <= 21 for t, _ in words(_large(flows=3, free=6, steps=3)))


def _shared(n: int, times: int = 2, singles: int = 0, bps: int = 10, fns: int = 6) -> dict:
    """業務 bps 件の案件。n 個の部署がそれぞれ times 件の業務に出て、singles 個の部署は最後の業務だけに出る。"""
    d = _large(flows=1, free=bps - 1, steps=1, fns=fns)
    procs = d["business-requirements"]["processes"]
    procs[-1]["name"] = "棚卸"
    procs[1]["flow"].append({"id": f"{procs[1]['id']}-S69", "actor": "SH-01", "step": "注文を確かめる"})   # 営業部も 2 つの業務に出る
    for i in range(n + singles):
        d["stakeholders"]["items"].append({"id": f"SH-6{i}", "role": f"第{i}管理部", "side": "発注元", "dept": f"第{i}管理部"})
        for k in range(times if i < n else 1):
            q = procs[(i + k) % (len(procs) - 1)] if i < n else procs[-1]
            q["flow"].append({"id": f"{q['id']}-S6{i}", "actor": f"SH-6{i}", "step": f"書類{i}を確かめて台帳に書き、承認する人へ渡す"})
    return d


def _words(d: dict) -> list[tuple[str, str]]:
    dg.set_people(d)
    m = sf.overview_model(d, sf.Refs(d, "req"))
    return [sf.page_words(m, p) for p in sf.layout(m, sf.OVERVIEW_H)]


def _names_of(p: dict) -> list[str]:
    return [c[0] for c in _cols(p)]


def _merged(d: dict) -> bool:
    return "そのほかの部署" in _names_of(_overview(d, sf.OVERVIEW_H)[0])


def test_まとめた列の箱が1枚に入らない業務は_次の枚に続け_図は枠からはみ出さない():
    d = _shared(8, times=3, singles=16)
    pages = _overview(d, sf.OVERVIEW_H)
    for p in pages:
        _sound(p)
    assert all(_cols(p) == _cols(pages[0]) for p in pages) and "そのほかの部署" in _names_of(pages[0])
    parts = [p for p in pages if any("棚卸" in "".join(s["lines"]) for s in p["shapes"] if s["shape"] == "biz")]
    names = ["".join(s["lines"]) for p in parts for s in p["shapes"] if s["shape"] == "biz" and "棚卸" in "".join(s["lines"])]
    assert len(names) >= 2 and names == ["棚卸", *["棚卸（続き）"] * (len(names) - 1)]
    for shape in ("func",):   # システムの側の箱は、続きの枚にも同じ物を置く
        got = [["".join(s["lines"]) for s in p["shapes"] if s["shape"] == shape and "BP-98" in s["id"]] for p in parts]
        assert got[0] and all(g == got[0] for g in got)
    text = "".join("".join(s["lines"]) for p in parts for s in p["shapes"] if s["shape"] == "syswork")
    assert all(text.count(f"書類{i}を確かめて") == 1 for i in range(8, 24)), text   # 作業は抜けず、重ならない
    words = _words(d)
    assert any("棚卸（続き）" in t for t, _ in words) and any("次の枚へ続く" in s for _, s in words)
    got = sf.overview_problems(d)
    assert len(got) == 1 and "1 枚に入らない業務: 棚卸" in got[0] and "そのほかの部署" in got[0], got   # 助言は原因の列を言う


def test_機能が多すぎる業務も_次の枚に続け_名前は抜けない():
    d = _big()
    pages = _overview(d, sf.OVERVIEW_H)
    for p in pages:
        _sound(p)
    text = "・".join("・".join(s["lines"]) for p in pages for s in p["shapes"] if s["shape"] == "func").replace("・", "")
    assert all(f"とても長い名前の機能その{j}" in text for j in range(100, 240))
    assert "機能" in sf.overview_problems(d)[0]


@pytest.mark.parametrize("n", [16, 24, 30])
def test_列が多すぎるときは_出る業務の少ない部署からまとめ_箱の幅の下限を守る(n):
    d = _shared(n)
    for q in d["business-requirements"]["processes"][:5]:   # 第0管理部だけは 5 つ以上の業務に出る
        q["flow"].append({"id": f"{q['id']}-S70", "actor": "SH-60", "step": "帳簿を確かめる"})
    pages = _overview(d, sf.OVERVIEW_H)
    for p in pages:
        _sound(p)
        assert min(s["w"] for s in p["shapes"] if s["shape"] != "conn") >= sf.O_MIN - 0.1
    assert "そのほかの部署" in _names_of(pages[0]) and "第0管理部" in _names_of(pages[0])
    text = "".join("".join(s["lines"]) for p in pages for s in p["shapes"] if s["shape"] == "syswork")
    assert all(f"第{i}管理部" in text + "".join(_names_of(pages[0])) for i in range(n))


def test_別々の流れが1枚に入るときは_流れの数を言い_1つの続く流れと言わない():
    got = _words(_large(flows=4, free=0, steps=2))
    assert got == [("流れ0の業務0など 4 業務", "この枚の 4 段は、2 つの流れ。"), ("流れ2の業務0など 4 業務", "この枚の 4 段は、2 つの流れ。")], got


def test_流れと随時の業務が混ざる枚も_流れの数を言う():
    d = _large(flows=4, free=1, steps=2)
    got = [s for _, s in _words(d) if "随時" in s and "流れ" in s]
    assert got and all("2 つの流れ" in s for s in got), _words(d)


def test_前にも次にも続く枚は_両方を言い_戻る線だけの枚は続きと言わない():
    d = _large(flows=1, free=0, steps=14)
    says = [s for _, s in _words(d)]
    assert len(says) >= 3 and says[0].endswith("次の枚へ続く流れ。") and says[-1].endswith("前の枚の続き。")
    assert all("前の枚から次の枚へ続く" in s for s in says[1:-1])
    d["business-requirements"]["processes"][-1]["next_process"] = ["BP-00"]   # 最後の業務から最初の業務へ戻る
    assert [s for _, s in _words(d)] == says


def test_続きの文は_文の枠の1行に入る():
    for d in (_large(flows=1, free=3, steps=14), _large(flows=4, free=3, steps=2), _shared(8, times=3, singles=16), _large(flows=3, free=6, steps=3)):
        for title, say in _words(d):
            assert rs.text_width_em(say) * rs.LEAD_PT <= sf.O_LEAD_W - 8, say
            assert rs.text_width_em(title) <= sf.O_TITLE_MAX, title


def test_1つの業務から別々の枚へ続く丸は_重ならない():
    d = _large(flows=1, free=0, steps=16)
    d["business-requirements"]["processes"][0]["next_process"] = ["BP-01", "BP-07", "BP-012"]
    d["business-requirements"]["processes"][2]["next_process"] = ["BP-03", "BP-08", "BP-013"]
    pages = _overview(d, sf.OVERVIEW_H)
    seen = 0
    for p in pages:
        _sound(p)
        marks = [s for s in p["shapes"] if s["shape"] == "conn"]
        seen = max(seen, sum(s["id"].endswith("-BP-00") for s in marks))
        for i, a in enumerate(marks):
            assert not [b["id"] for b in marks[i + 1:] if abs(a["x"] - b["x"]) < a["w"] and abs(a["y"] - b["y"]) < a["h"]], a
    assert seen == 2


def test_別々の流れの飛び越す矢印が1枚に2本あっても_箱を横切らない():
    d = _large(flows=4, free=0, steps=3, fns=6)
    for q in d["business-requirements"]["processes"]:
        if q["id"].endswith("0"):
            q["next_process"].append(q["id"][:-1] + "2")
    pages = _overview(d, sf.OVERVIEW_H)
    assert max(sum(ln["from_side"] == "left" for ln in p["lines"]) for p in pages) >= 2
    for p in pages:
        _sound(p)


def test_まとめ始めるのは_列が図の幅を超えるところから():
    """幅の上限（888pt）より 1 列分手前まで、部署は 1 列ずつ残る。"""
    first = next(k for k in range(2, 14) if _merged(_large(depts=k)))
    assert first == FIRST_MERGED
    for singles, same in ((1, True), (2, False)):   # 1 つの業務だけの部署が 1 つだけなら、まとめても列は減らない
        d = _shared(3, singles=singles)
        dg.set_people(d)
        cols, cells = sf._o_cells(sf.overview_model(d, sf.Refs(d, "req")))
        assert (sf._merge_minor(cols, cells) == (cols, cells)) is same


def test_2つの業務に出る部署は_まとめない():
    d = _large(depts=12)
    procs = d["business-requirements"]["processes"]
    procs[5]["flow"].append({"id": "BP-X-S50", "actor": "SH-50", "step": "もう 1 度確かめる"})   # 第0管理部は、2 つの業務だけに出る
    names = _names_of(_overview(d, sf.OVERVIEW_H)[0])
    assert "第0管理部" in names and "そのほかの部署" in names and "第1管理部" not in names


def test_まとめた列の箱の右に_縦の線とつながって見えない余白を空ける():
    for p in _overview(_large(depts=12), sf.OVERVIEW_H):
        h = next(h for h in p["table"]["heads"] if "".join(h["lines"]) == "そのほかの部署")
        got = {round(h["x"] + h["w"] - s["x"] - s["w"], 1) for s in p["shapes"] if h["x"] <= s["x"] < h["x"] + h["w"]}
        assert got <= {16.0}


def test_業務が21あっても_図の配置がすぐ終わる():
    import time
    t0 = time.process_time()
    pages = _overview(_large(flows=3, free=9), sf.OVERVIEW_H)
    assert time.process_time() - t0 < 20 and sum(len(_biz(p)) for p in pages) == 21


def _deck_of(tmp_path, d: dict) -> pathlib.Path:
    """d の案件の、システム化業務フローの枚だけのスライド。"""
    root = make(tmp_path, FILES)
    for stem, rel in (("business-requirements", "docs/01-requirements/02-business/business-requirements.yaml"), ("stakeholders", "docs/01-requirements/02-business/stakeholders.yaml"),
                      ("functional-requirements", "docs/01-requirements/03-system/functional-requirements.yaml")):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(yaml.safe_dump(d[stem], allow_unicode=True), encoding="utf-8")
    m = yaml.safe_load((ROOT / "templates/slides/r02.yaml").read_text(encoding="utf-8"))
    mp = root / "r02.yaml"
    mp.write_text(yaml.safe_dump({**m, "slides": [next(x for x in m["slides"] if x["type"] == "system_flow")]}, allow_unicode=True), encoding="utf-8")
    return pathlib.Path(rs.render(root, root / "out", mapping_path=mp)["path"])


def test_続きの丸と続きの段がある枚も_崩れの検査に通る(tmp_path):
    for k, d in enumerate((_large(flows=1, free=0, steps=12), _shared(8, times=3, singles=16))):
        (tmp_path / str(k)).mkdir()
        path = _deck_of(tmp_path / str(k), d)
        figs = [n for n, s in enumerate(Presentation(path).slides, 1) if any(x.name.startswith("システム化業務フロー:") for x in s.shapes)]
        assert len(figs) > 1 and [x for x in rs.check_pptx(path, toc=False) if x["slide"] in figs] == []


def test_スライドの分けた枚は_番号と業務の名前を題にし_文と凡例が重ならない(tmp_path):
    d = _large()
    prs = Presentation(_deck_of(tmp_path, d))
    figs = [s for s in prs.slides if any(x.name.startswith("システム化業務フロー:") for x in s.shapes)]
    plain = lambda x: x.text_frame.text.replace("\x0b", "")   # noqa: E731
    assert [plain(s.shapes.title) for s in figs] == ["システム化業務フロー（1/3）: 流れ0の業務0〜流れ0の業務3", "システム化業務フロー（2/3）: 流れ1の業務0〜流れ1の業務3",
                                                     "システム化業務フロー（3/3）: 随時の業務0など 4 業務"]
    leads = [[x for x in s.shapes if x.name == "冒頭の文"] for s in figs]
    assert [[plain(x) for x in ls] for ls in leads] == [["この枚の 4 段は、1 つの続く流れ。"], [], ["この枚の 4 段は、随時行う業務。"]]   # 前の枚と同じ文は繰り返さない（slide_points.py）
    keys = [[(x.name, x.left, x.top) for x in s.shapes if x.name.startswith("凡例:")] for s in figs]
    assert keys[0] and min(k[1] for k in keys[0]) >= leads[0][0].left + leads[0][0].width - 12700
    d = {**d, "data-model": yaml.safe_load(FILES["docs/01-requirements/03-system/data-model.yaml"])}
    dg.set_people(d)
    for s, k, p in zip(figs, keys, sf.layout(sf.overview_model(d, sf.Refs(d, "req")), sf.OVERVIEW_H)):   # どの枚も、文の長さでなく決まった文の幅の右に置く
        x0 = min(x.left for x in s.shapes if x.name.startswith("システム化業務フロー:"))
        want = sf.legend_right(p["legend"], p["right"], sf.O_LEAD_W + 4)["items"][0][0]
        assert abs((min(q[1] for q in k) - x0) / 12700 - want) < 4, (min(q[1] for q in k) - x0) / 12700


def test_印の種類が多い分けた枚の凡例は_文の長さでなく決まった幅の右に置く(tmp_path, monkeypatch):
    monkeypatch.setattr(sf, "O_LEGEND", [(k, t + "の印の説明文1") for k, t in sf.O_LEGEND])   # 凡例が長く、間を詰めないと入らない
    d = _large()
    figs = [s for s in Presentation(_deck_of(tmp_path, d)).slides if any(x.name.startswith("システム化業務フロー:") for x in s.shapes)]
    assert len(figs) > 1
    d = {**d, "data-model": yaml.safe_load(FILES["docs/01-requirements/03-system/data-model.yaml"])}
    dg.set_people(d)
    tight = []
    at = lambda p, w: [x for x, _ in sf.legend_right(p["legend"], p["right"], w)["items"]]   # noqa: E731
    for s, p in zip(figs, sf.layout(sf.overview_model(d, sf.Refs(d, "req")), sf.OVERVIEW_H)):
        want = at(p, sf.O_LEAD_W + 4)
        tight.append(want[0] - at(p, 0)[0] > 8)
        marks = sorted(x.left for x in s.shapes if x.name.startswith("凡例:") and x.has_text_frame and x.text_frame.text.strip())
        gaps = [(b - a) / 12700 for a, b in zip(marks, marks[1:])]
        assert gaps == pytest.approx([b - a for a, b in zip(want, want[1:])], abs=1.0)
    assert any(tight)   # 間を詰めた枚がある（無ければ、この試験は何も見ていない）


def test_全体の図の凡例は上部の文の右に1行で置く():
    d = data()
    dg.set_people(d)
    m = sf.overview_model(d, sf.Refs(d, "req"))
    p, = sf.layout(m, sf.OVERVIEW_H, sf.MAX_W, lead_w=360.0)
    ys, xs = {y for _, y in p["legend_at"]["items"]}, [x for x, _ in p["legend_at"]["items"]]
    assert len(ys) == 1 and min(xs) >= 360.0 and max(ys) < p["table"]["y0"]
    k, t = p["legend"][-1]
    assert max(xs) + 18 + rs.text_width_em(t) * p["pt"] <= p["right"]


def test_スライドは_上部の文と図が1枚に入り_9ptを下回らない(tmp_path):
    root = make(tmp_path, FILES)
    m = yaml.safe_load((ROOT / "templates/slides/r02.yaml").read_text(encoding="utf-8"))
    sec = next(x for x in m["slides"] if x["type"] == "system_flow")
    assert "DOC-D03" in sec["detail"]   # 詳しい流れの場所
    mp = root / "r02.yaml"
    mp.write_text(yaml.safe_dump({**m, "slides": [sec]}, allow_unicode=True), encoding="utf-8")
    res = rs.render(root, root / "out", mapping_path=mp)
    prs = Presentation(res["path"])
    s = next(s for s in prs.slides if any(x.name.startswith("システム化業務フロー:") for x in s.shapes))
    lead = next(x for x in s.shapes if x.name == "冒頭の文")
    assert lead.top == rs.BODY_TOP and lead.text_frame.text == "受注から出荷指示まで続く流れである。"
    foot = min(x.top for x in s.shapes if x.name in ("フッタ", "ページ"))
    box = [x for x in s.shapes if ":" in x.name]
    assert max(x.top + x.height for x in box) <= foot and max(x.left + x.width for x in box) <= prs.slide_width - rs.MARGIN + 12700
    legend = [x for x in s.shapes if x.name.startswith("凡例:")]
    assert legend and all(x.top + x.height <= lead.top + lead.height + 25400 and x.left >= lead.left + lead.width - 12700 for x in legend)
    sizes = [r.font.size.pt for x in s.shapes if x.has_text_frame for q in x.text_frame.paragraphs for r in q.runs if r.font.size]
    assert min(sizes) >= 9.0
    bad = [x for x in rs.check_pptx(pathlib.Path(res["path"]), toc=False) if x["slide"] == list(prs.slides).index(s) + 1]
    assert bad == [], bad


def test_全体の図で業務が抜けるときと1段が1枚に入らないときは知らせる():
    d = _people(n_in=2, n_ext=1, main_steps=6)
    d["business-requirements"]["processes"].append({"id": "BP-90", "name": "棚卸", "flow": []})   # 流れがまだ無くても業務は抜けない
    dg.set_people(d)
    assert sf.overview_problems(d) == []
    p, = sf.layout(sf.overview_model(d, sf.Refs(d, "req")), sf.OVERVIEW_H)
    assert ["棚卸"] in [s["lines"] for s in p["shapes"] if s["id"] == "biz-BP-90"]
    assert any("手順の記載が無い業務: 棚卸" in x for x in sf.overview_model(d, sf.Refs(d, "req"))["notes"])
    got = sf.overview_problems(_big())
    assert len(got) == 1 and "1 枚に入らない" in got[0], got


def _big() -> dict:
    """1 つの業務の機能が多すぎて、1 段が 1 枚に入らない案件。"""
    d = _people(n_in=2, n_ext=1, main_steps=2)
    d["business-requirements"]["processes"][0]["flow"].append({"id": "BP-01-S90", "actor": "system", "step": "まとめて処理する", "fn": [f"FN-{j}" for j in range(100, 240)]})
    d["functional-requirements"] = {"items": [{"id": f"FN-{j}", "name": f"とても長い名前の機能その{j}", "kind": "機能"} for j in range(100, 240)]}
    dg.set_people(d)
    return d


def test_要件の図の機能は_言い換えでなく機能の名前で書き_括弧の中は省く():
    d = data()
    items = {f["id"]: f for f in d["functional-requirements"]["items"]}
    items["FN-002"].update(name="受注登録（営業事務）", label="営業事務による受注の登録")
    items["FN-003"].update(name="与信限度確認", label="与信の限度との比べ")
    items["FN-004"].update(name="承認（与信）")
    items["FN-005"].update(name="承認（受注）")   # 括弧を省くと同じ名前になる機能は、見分けが付くように省かない
    m = sf.overview_model(d, sf.Refs(d, "req"))
    assert {"受注登録", "与信限度確認", "承認（与信）", "承認（受注）"} <= set(sf.overview_cells(m)["BP-01"]["funcs"])
    assert "与信限度確認" in "".join(r["func"] for r in sf.table_rows(d, m))


def test_きっかけの行は担当の作業に入れない():
    d = data()
    m = sf.overview_model(d, sf.Refs(d, "req"))
    texts = [t for n in m["nodes"] for t in n["texts"]]
    assert "Web で注文を出す" in texts and not any("医療機関が注文する" in t for t in texts)
    d["business-requirements"]["processes"][0]["flow"][0].update(means="screen", fn=["FN-001"])   # きっかけでも、画面を使う作業なら残す
    m = sf.overview_model(d, sf.Refs(d, "req"))
    assert any("医療機関が注文する" in t for n in m["nodes"] for t in n["texts"])


# ---------------------------------------------------------------- 図の決まり（tools/figure_lint.py）と読み手の区別
def rich() -> dict:
    """帳票・機能の無い開始の手順・3 本の分岐・隣でない業務への流れを持つ原本。"""
    d = data()
    d["functional-requirements"]["items"].append({"id": "FN-007", "name": "受注の控え", "kind": "帳票"})
    bp1, bp2 = d["business-requirements"]["processes"][:2]
    bp1["flow"][1]["branch"] = [{"when": "Web", "to": "S03"}, {"when": "電話・FAX", "to": "S04"}, {"when": "EDI", "to": "S05"}]
    bp1["flow"][6]["fn"] = ["FN-005", "FN-007"]
    bp2["flow"].insert(0, {"id": "BP-02-S00", "kind": "start", "actor": "system", "step": "締め日になる", "next": "S01"})
    d["business-requirements"]["processes"].insert(2, {"id": "BP-03", "name": "請求", "next_process": ["BP-01"],
                                                       "flow": [{"id": "BP-03-S01", "actor": "SH-03", "step": "請求する"}]})
    bp1["next_process"] = ["BP-02", "BP-03"]
    dg.set_people(d)
    return d


def test_全体の図の欠けを検査の番号で知らせる():
    big = _big()

    class Repo:
        req = {f"{k}.yaml": v for k, v in big.items()}

        def r(self, name):
            return self.req.get(name)

        def rp(self, name):
            return name

    rep = spec_check.Report()
    spec_check.check_system_flow(Repo(), rep)
    assert [i["code"] for i in rep.items] == ["SF1"] and "1 枚に入らない" in rep.items[0]["msg"], rep.items


def _design_data() -> tuple[dict, list[dict], dict]:
    d = data()
    d["functions"] = {"items": [{"id": "FN-002", "name": "受注の登録", "backend": {"steps": [
        {"kind": "更新", "what": "受注を作る", "entity": "受注", "op": "C"}]}}]}
    d["screens"] = {"items": [{"id": "SC-02", "name": "受注登録", "fn": ["FN-002"]}]}
    d["crud"] = {"items": [{"fn": "FN-002", "entity": "受注", "ops": "CR"}]}
    d["system-flows"] = {"items": [{"step": "BP-01-S04", "actions": [{"screen": "SC-02", "operation": "登録", "fn": "FN-002"}]}]}
    dg.set_people(d)
    return d, [{"id": "EN-001", "name": "受注", "table": "orders"}], {"SC-02": {"events": [{"trigger": "登録のボタン"}]}}


def test_基本設計の図は画面の操作と書くテーブルを出し_表は読むテーブルも出す():
    d, ents, _ = _design_data()
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    boxes = ["".join(s["lines"]) for p in sf.layout(m) for s in p["shapes"]]
    assert any("受注登録「登録」" in t for t in boxes), boxes
    assert any("受注 C" in t for t in boxes) and not any("orders" in t for t in boxes), boxes   # 物理の名前は下の表
    row = next(r for r in sf.table_rows(d, m) if "「登録」" in r["screen"])
    assert (row["data"], row["read"]) == ("受注（orders） C", "受注（orders）")


def test_基本設計の図は業務の表を1行ずつ出し_記録の表は数にする():
    d, ents, _ = _design_data()
    d["functions"]["items"][0]["backend"]["steps"] += [{"kind": "更新", "entity": "受付記録", "op": "C"}, {"kind": "更新", "entity": "送信待ち", "op": "C"}]
    d["data-model"]["items"][0]["uses"] = [{"process": "BP-01", "ops": "CRU"}]
    d["data-model"]["items"].append({"id": "CE-009", "name": "操作の記録", "uses": [{"process": "BP-09", "ops": "CR"}]})   # 全体の図に出る業務のどれも使わない
    ents[0]["concept"] = "CE-001"
    ents += [{"id": "EN-008", "name": "受付記録", "table": "idempotency_log", "concept": "CE-009"},
             {"id": "EN-009", "name": "送信待ち", "table": "outbound_queue", "concept": "CE-009"}]
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    can = next(s["lines"] for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "data" and "BP-01-" in s["id"] and "受注 C" in s["lines"])
    assert can == ["受注 C", "ほか 記録用 2"], can
    row = next(r for r in sf.table_rows(d, m) if "「登録」" in r["screen"])
    assert all(x in row["data"] for x in ("受注（orders） C", "受付記録（idempotency_log） C", "送信待ち（outbound_queue） C")), row["data"]   # 表は省かない


def test_基本設計のシートは_印刷しても字が9ptを下回らず_図が頁からはみ出さない(tmp_path):
    import doc_layout as DL
    d, ents, _ = _design_data()
    root = make(tmp_path, FILES)
    (root / "docs/02-design/01-functions").mkdir(parents=True, exist_ok=True)
    m = DB.Model(root, {}, {})
    m.y.update({f"req:{k}": d[k] for k in ("business-requirements", "stakeholders", "functional-requirements", "data-model")})
    m.y.update({k: d[k] for k in ("functions", "screens", "crud", "system-flows")})
    m.entities = ents
    bk = DB.Book("受注", [], [], "")
    DB.system_flow_sheet(bk, m, {"id": "BP-01", "bp": "BP-01", "name": "受注", "functions": []})
    ws = next(w for w in bk.wb if "システム化業務フロー" in w.title)
    a3 = str(ws.page_setup.paperSize) == str(ws.PAPERSIZE_A3)
    scale = min(1.0, DL.printable_width_pt(ws, True) / DL.used_width_pt(ws))
    assert sf.PT * scale >= 9.0, (a3, scale)
    room = ((842 if a3 else 595) - (ws.page_margins.top + ws.page_margins.bottom) * 72) / scale
    stops = [0, *sorted(b.id for b in ws.row_breaks.brk)]
    tall = [sum(ws.row_dimensions[r].height or 15 for r in range(a + 1, b + 1)) for a, b in zip(stops, stops[1:])]
    assert tall and max(tall) <= room, (tall, room)
    assert max(tall) >= room * 0.5 or len(tall) == 1   # 高さを余らせて頁を増やさない


def test_1頁目は説明の行の分だけ低くして_どの頁も印刷の1頁に収める():
    d, ents, _ = _design_data()
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    for lead in (40.0, 90.0, 200.0):
        pages = sf.sheet_pages(m, lead)
        rows = [sf.sheet_rows(p["h"]) * sf.ROW_PT for p in pages]
        assert rows[0] + lead <= 770 and max(rows) <= 770, rows   # A3 横（余白 0.5 インチ）の印刷できる高さ


def test_次の頁へ続く枝の線は_同じ頁の後の手順の箱に沿って走らない():
    d = data()
    flow = [{"id": "BP-01-S01", "kind": "start", "actor": "SH-02", "step": "変更が要る", "means": "paper"},
            {"id": "BP-01-S02", "kind": "decision", "actor": "SH-02", "step": "どれか",
             "branch": [{"when": "甲", "to": "S03"}, {"when": "契約の単価", "to": "S04"}, {"when": "丙", "to": "S05"}]},
            *({"id": f"BP-01-S0{i}", "actor": "SH-02", "step": f"{x}を登録する", "fn": ["FN-002"], "means": "auto", "next": "END"} for i, x in ((3, "甲"), (4, "乙"), (5, "丙")))]
    d["business-requirements"]["processes"][0]["flow"] = flow
    dg.set_people(d)
    m = {**sf.detail_model(d, sf.Refs(d), "BP-01"), "design": True}
    seen = 0
    for max_h in range(360, 520, 40):
        for p in sf.layout(m, float(max_h), sf.SHEET_W):
            boxes = [s for s in p["shapes"] if s["shape"] == "syswork"]
            for c in (s for s in p["shapes"] if str(s["id"]).startswith("to-")):
                x = c["x"] + c["w"] / 2
                near = [b for b in boxes if b["x"] - sf.NEAR < x < b["x"] + b["w"] + sf.NEAR]
                seen += len(near)
                assert all(c["y"] + c["h"] <= b["y"] for b in near), (max_h, c, near)   # 箱の手前に丸を置いて線を切る
    assert seen


def test_終了の印だけの頁を作らない():
    d = data()
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    for max_h in range(300, 700, 10):   # 300 より低いと 1 頁に 1 手順しか入らず、送る手順が無い
        for p in sf.layout(m, float(max_h)):
            kinds = {s["shape"] for s in p["shapes"]} - {"conn", "text"}
            assert kinds != {"end"}, max_h


def test_起動の名前と同じ機能の名前は_箱に2回書かない():
    d, ents, _ = _design_data()
    d["functions"]["items"].append({"id": "FN-005", "name": "受注の確定"})
    d["batches"] = {"items": [{"id": "BT-01", "name": "受注の確定", "fn": ["FN-005"], "trigger": "毎日 22 時"}]}
    d["system-flows"]["items"].append({"step": "BP-01-S07", "actions": [{"batch": "BT-01", "fn": "FN-005"}]})
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    box = next("".join(s["lines"]) for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "func" and "（バッチ" in "".join(s["lines"]))
    assert box.count("受注の確定") == 1, box
    assert next(r for r in sf.table_rows(d, m) if "バッチ" in r["screen"])["func"] == "受注の確定"   # 表の機能の欄は残す


def test_基本設計のシステム機能の箱は_番号と手順の名前と起動だけにし_機能の名前は表に出す():
    d, ents, _ = _design_data()
    d["functions"]["items"].append({"id": "FN-005", "name": "受注の確定"})
    d["batches"] = {"items": [{"id": "BT-01", "name": "注文取込", "fn": ["FN-005"], "trigger": "毎日 22 時"}]}
    d["system-flows"]["items"].append({"step": "BP-01-S07", "actions": [{"batch": "BT-01", "fn": "FN-005"}]})
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    box = next(s for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "func" and "注文取込" in "".join(s["lines"]))
    n = box["bold"]
    assert re.match(r"\d+\. ", box["lines"][0]) and "".join(box["lines"][n:]) == "起動: 注文取込（バッチ・毎日 22 時）", box
    assert "受注の確定" not in "".join(box["lines"][n:]), box
    assert next(r for r in sf.table_rows(d, m) if "バッチ" in r["screen"])["func"] == "受注の確定"


def test_箱の手順の名前は_どの形式でも太字にする():
    s = {"id": "a", "shape": "func", "x": 0.0, "y": 0.0, "w": 120.0, "h": 40.0, "lines": ["5. 取り込む", "起動: 注文取込"], "bold": 1}
    f = dg.Fig(200, 60)
    sf._svg_shape(f, s)
    assert re.findall(r'font-weight="(\d+)"[^>]*>([^<]+)<', "".join(f.parts)) == [("700", "5. 取り込む"), ("500", "起動: 注文取込")]
    dr = sf.Drawing("000000", "111111", "222222", "333333", "font")
    dr.shape(0, 0, 120, 40, "roundRect", s["lines"], bold_lines=1)
    assert re.findall(r' b="(\d)"', dr.items[0]) == ["1", "0"]


def _anchors(dr) -> list[tuple[float, float, float, float]]:
    """図形ごとの左上と右下（pt。シートの左上が原点）。"""
    return [(x, y, x + w, y + h) for x, y, w, h in (tuple(int(v) / sf.EMU for v in g) for g in re.findall(
        r'<a:off x="(-?\d+)" y="(-?\d+)"/><a:ext cx="(\d+)" cy="(\d+)"', "".join(dr.items)))]


@pytest.mark.parametrize("bp", ["BP-01", "BP-02"])
def test_箱と線と記号と凡例の全部が_印刷の1頁の中に入る(bp):
    import doc_layout as DL
    d, ents, _ = _design_data()
    root_cols = [("手順", 30.0)]
    m = sf.detail_model(d, sf.Refs(d, "design", ents), bp)
    bk = DB.Book("業務", [], [], "")
    bk.system_flow("システム化業務フロー", "説明。", lambda lead: sf.sheet_pages(m, lead), root_cols, [["1"]])
    ws = next(w for w in bk.wb if "システム化業務フロー" in w.title)
    stops = [0, *sorted(b.id for b in ws.row_breaks.brk)]
    top = [sum(ws.row_dimensions[r].height or 15 for r in range(1, a + 1)) for a in stops]
    got = _anchors(bk.drawings[ws.title])
    assert got
    for x0, y0, x1, y1 in got:
        assert x0 >= 0 and x1 <= DL.printable_width_pt(ws, True), (x0, x1)
        assert any(a <= y0 and y1 <= b for a, b in zip(top, top[1:])), (y0, y1, top)
    assert max(b - a for a, b in zip(top, top[1:])) <= 842 - 72


@pytest.mark.parametrize("bp", ["BP-01", "BP-02"])
def test_図は頁ごとに1つのグループにし_枠を自分の頁の行と表の列に結び付ける(bp, tmp_path):
    """本物の Excel は、印刷のときに行を図形より約 4% 余計に縮める。絶対の位置に置いた図形は頁が進むほどずれ、凡例が次の頁へこぼれる。
    列の幅も PC の字の幅で変わるので、図形を 1 つずつ列に結び付けると幅が不ぞろいになる。"""
    import zipfile
    from xml.etree import ElementTree as ET
    d, ents, _ = _design_data()
    d["business-requirements"]["processes"][0]["flow"][6:6] = [
        {"id": f"BP-01-S{i}", "actor": "SH-02", "step": f"控えを確かめる {i}"} for i in range(30, 50)]   # 頁が 3 つ以上になる長い業務
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d, "design", ents), bp)
    bk = DB.Book("業務", [], [], "")
    cols = [("手順", 30.0), ("作業", 60.0), ("操作", 90.0)]
    bk.system_flow("システム化業務フロー", "説明。", lambda lead: sf.sheet_pages(m, lead), cols, [["1"]])
    ws = next(w for w in bk.wb if "システム化業務フロー" in w.title)
    bk.finish(tmp_path / "a.xlsx", "2026-12-26", "")
    with zipfile.ZipFile(tmp_path / "a.xlsx") as z:
        root = ET.fromstring(next(z.read(n) for n in z.namelist() if n.startswith("xl/drawings/drawing")))
    X, A = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}", "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    assert {e.tag for e in root} == {X + "twoCellAnchor"}
    stops = [3, *sorted(b.id for b in ws.row_breaks.brk)]
    assert bp != "BP-01" or len(stops) >= 4
    assert len(root) == len(stops) - 1
    for e, a, b in zip(root, stops, stops[1:]):
        at = {f"{k}{v}": int(e.find(f"{X}{k}/{X}{v}").text) for k in ("from", "to") for v in ("col", "colOff", "row", "rowOff")}
        assert (at["fromcol"], at["fromcolOff"], at["tocol"], at["tocolOff"]) == (0, 0, len(cols), 0)   # 表の左右の端
        assert (at["fromrow"], at["torow"]) == (a, b - 1)
        assert 0 < at["fromrowOff"] and at["torowOff"] < 15 * sf.EMU   # 頁の境に罫線をかけない
        xf = e.find(f"{X}grpSp/{X}grpSpPr/{A}xfrm")
        gx, gy, gw, gh = (int(xf.find(A + n).get(k)) for n, k in (("chOff", "x"), ("chOff", "y"), ("chExt", "cx"), ("chExt", "cy")))
        kids = [x for x in e.iter(A + "xfrm") if x is not xf]
        assert len(kids) > 10
        for x in kids:
            o, s = x.find(A + "off"), x.find(A + "ext")
            assert gx <= int(o.get("x")) and int(o.get("x")) + int(s.get("cx")) <= gx + gw + 1
            assert gy <= int(o.get("y")) and int(o.get("y")) + int(s.get("cy")) <= gy + gh + 1
        rows = [ws.row_dimensions[r].height for r in range(a + 1, b + 1)]
        assert set(rows) == {15.0} and abs(sum(rows) - (at["fromrowOff"] / sf.EMU) * 2 - gh / sf.EMU) < 0.1   # 縦はそのままの大きさ


def test_凡例の枠の下に_余計な線を引かない():
    d, ents, _ = _design_data()
    page = sf.sheet_pages(sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01"), 40.0)[0]
    dr = sf.Drawing("000000", "111111", "222222", "333333", "font")
    dr.page(page, 0.0, 0.0)
    box = sf.legend_at(page)["box"]
    assert not [a for a in _anchors(dr) if a[1] == a[3] and a[1] >= box[1] + box[3] - 0.1]


def test_画面の操作から始まる手順の箱には_別に動くバッチを混ぜない():
    d, ents, _ = _design_data()
    d["functions"]["items"].append({"id": "FN-095", "name": "保留の通知", "backend": {"steps": [{"kind": "更新", "entity": "通知の記録", "op": "C"}]}})
    ents.append({"id": "EN-007", "name": "通知の記録", "table": "notices"})
    d["batches"] = {"items": [{"id": "BT-01", "name": "保留受注通知", "fn": ["FN-095"], "trigger": "毎営業日の 7 時"}]}
    d["system-flows"]["items"][0]["actions"].append({"batch": "BT-01", "fn": "FN-095"})
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    text = "".join("".join(s["lines"]) for p in sf.layout(m) for s in p["shapes"])
    assert "受注登録「登録」" in text and "受注 C" in text
    assert "保留受注通知" not in text and "保留の通知" not in text and "通知の記録" not in text, text
    row = next(r for r in sf.table_rows(d, m) if "「登録」" in r["screen"])
    assert "保留受注通知" in row["screen"] and "保留の通知" in row["func"] and "通知の記録" in row["data"], row   # 表には全部出す


def test_書くのが記録の表だけのときは_ほかと書かない():
    d, ents, _ = _design_data()
    d["functions"]["items"][0]["backend"]["steps"] = [{"kind": "更新", "entity": "受付記録", "op": "C"}]
    d["data-model"]["items"][0]["uses"] = [{"process": "BP-01", "ops": "CRU"}]
    d["data-model"]["items"].append({"id": "CE-009", "name": "操作の記録", "uses": [{"process": "BP-09", "ops": "CR"}]})
    ents[0]["concept"] = "CE-001"
    ents.append({"id": "EN-008", "name": "受付記録", "table": "idempotency_log", "concept": "CE-009"})
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    assert ["記録用 1"] in [s["lines"] for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "data"]


def test_スライドの線に影を付けない():
    d = data()
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    for page in _overview(d, sf.OVERVIEW_H) + sf.layout(sf.detail_model(d, sf.Refs(d), "BP-01")):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        sf.draw_pptx(rs, s, page, rs.MARGIN, rs.BODY_TOP)
        refs = [e.get("idx") for x in s.shapes for e in x._element.xpath("self::p:cxnSp/p:style/a:effectRef")]
        assert refs and set(refs) == {"0"}, refs


@pytest.mark.parametrize("flows", [None, {"items": []}])
def test_操作を書いていない手順も_CRUDで書くテーブルと読むテーブルに分ける(flows):
    d, ents, _ = _design_data()
    d["system-flows"] = flows
    ents.append({"id": "EN-002", "name": "商品", "table": "products"})
    d["functions"]["items"].append({"id": "FN-005", "name": "受注の確定"})
    d["crud"]["items"] += [{"fn": "FN-002", "entity": "商品", "ops": "R"}, {"fn": "FN-005", "entity": "商品", "ops": "R"}]
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    rows = {r["func"]: r for r in sf.table_rows(d, m)}
    assert (rows["受注の登録"]["data"], rows["受注の登録"]["read"]) == ("受注（orders） C", "受注（orders）・商品（products）")
    assert (rows["受注の確定"]["data"], rows["受注の確定"]["read"]) == ("該当なし", "商品（products）")   # 読むだけの手順。原本に書いてあるので未記載ではない
    cans = [s["lines"] for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "data"]
    assert ["受注 C"] in cans and not any("商品" in x for c in cans for x in c), cans


def test_CRUDがまだ無い案件では_概念のデータを書くテーブルとして出さない():
    d, ents, _ = _design_data()
    d["system-flows"], d["crud"] = None, None
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    row = next(r for r in sf.table_rows(d, m) if r["func"] == "受注の登録")
    assert (row["data"], row["read"]) == ("未記載", "未記載")   # どれに書くかは、まだどこにも書いていない
    assert not [s for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "data"]


def test_業務を分けた基本設計書では_その本に残らない手順の操作を描いたことにしない():
    d, ents, _ = _design_data()
    d["functions"]["items"].append({"id": "FN-005", "name": "受注の確定"})
    d["system-flows"]["items"].append({"step": "BP-01-S07", "actions": [{"screen": "SC-02", "operation": "登録", "fn": "FN-005"}]})
    box = lambda fns: ["".join(s["lines"]) for p in sf.layout(sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01", fns)) for s in p["shapes"] if s["shape"] == "func" and "7. " in "".join(s["lines"])]
    assert box({"FN-005"}) == ["7. 受注を確定する起動: 受注登録「登録」"]
    assert box(None) == ["7. 受注を確定する"]   # 同じ本に画面の操作の手順があれば、重ねて書かない


def test_描いている業務が使うデータは_記録用に数えない():
    d, ents, _ = _design_data()
    d["functions"]["items"].append({"id": "FN-009", "name": "取引先の移行", "backend": {"steps": [{"entity": "取引先", "op": "C"}, {"entity": "ジョブ記録", "op": "C"}]}})
    ents += [{"id": "EN-007", "name": "取引先", "table": "partners", "concept": "CE-010"}, {"id": "EN-008", "name": "ジョブ記録", "table": "job_log", "concept": "CE-011"}]
    d["data-model"]["items"] += [{"id": "CE-010", "name": "取引先", "uses": [{"process": "BP-09", "ops": "C"}]},
                                 {"id": "CE-011", "name": "操作の記録", "uses": [{"process": "BP-77", "ops": "C"}]}]
    st = d["business-requirements"]["processes"][2]["flow"][0]
    st.update(fn=["FN-009"], means="screen")
    d["system-flows"]["items"].append({"step": st["id"], "actions": [{"screen": "SC-02", "operation": "取り込む", "fn": "FN-009"}]})
    dg.set_people(d)
    assert "BP-09" not in sf.overview_bps(d)   # 全体の図に出さない業務
    cans = [s["lines"] for p in sf.layout(sf.detail_model(d, sf.Refs(d, "design", ents), "BP-09")) for s in p["shapes"] if s["shape"] == "data"]
    assert cans == [["取引先 C", "ほか 記録用 1"]], cans


def test_CRUDの字が処理の段に無ければ_足りない字を知らせる():
    d, ents, screens = _design_data()
    assert not [m for c, m in sf.operation_problems(d, ents, screens) if "処理の段の op" in m]
    d["crud"]["items"][0]["ops"] = "CRUD"
    d["functions"]["items"][0]["backend"]["steps"][0]["op"] = "U"
    got = [(c, m) for c, m in sf.operation_problems(d, ents, screens) if "処理の段の op" in m]
    assert len(got) == 1 and got[0][0] == "SF2" and "FN-002 → 受注 の C・D" in got[0][1] and "段を C と U に分けて書く" in got[0][1], got
    d["functions"]["items"][0]["backend"]["steps"] += [{"entity": "受注", "op": "C"}, {"entity": "受注", "op": "D"}]
    assert not [m for c, m in sf.operation_problems(d, ents, screens) if "処理の段の op" in m]


def test_手順の機能がどの操作にも出なければ知らせる():
    d, ents, screens = _design_data()
    word = "その手順のどの操作にも出ない"
    assert not [m for c, m in sf.operation_problems(d, ents, screens) if word in m]
    st = next(s for s in d["business-requirements"]["processes"][0]["flow"] if s["id"] == "BP-01-S04")
    st["fn"] = ["FN-002", "FN-003"]
    d["functions"]["items"].append({"id": "FN-003", "name": "与信の確認"})
    got = [(c, m) for c, m in sf.operation_problems(d, ents, screens) if word in m]
    assert len(got) == 1 and got[0][0] == "SF2" and "BP-01-S04 の FN-003" in got[0][1], got
    d["system-flows"]["items"][0]["actions"][0]["fn"] = ["FN-002", "FN-003"]
    assert not [m for c, m in sf.operation_problems(d, ents, screens) if word in m]


@pytest.mark.parametrize("n", [1, 2, 5, 11, 20])
def test_円筒の字は_印刷しても上の縁の弧に重ならない(n):
    """本物の Excel で測ると、印刷のときに字は 0.907 倍、図形の高さは 0.85 倍になる。行の多い円筒ほど字がはみ出し、1 行目が弧に重なっていた。"""
    d, ents, _ = _design_data()
    d["functions"]["items"][0]["backend"]["steps"] = [{"entity": f"表{i}", "op": "C"} for i in range(n)]
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    can = next(s for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "data" and s["lines"][0] == "表0 C")
    assert len(can["lines"]) == n
    arc = 12.0   # 弧の下の端。字の枠は、弧の下の端から下の縁の弧の上の端（6pt 上）まで
    room = (can["h"] - arc - arc / 2) * 0.85
    assert room >= n * 13.04 * 0.907 + 1.0, (room, n * 13.04 * 0.907)


def test_頁を割るときは高さだけで決め_線は1回だけ引く(monkeypatch):
    d, ents, _ = _design_data()
    d["business-requirements"]["processes"][0]["flow"][6:6] = [
        {"id": f"BP-01-S{i}", "actor": "SH-02", "step": f"控えを確かめる {i}"} for i in range(30, 50)]
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    n, org = [], sf._route
    monkeypatch.setattr(sf, "_route", lambda *a: n.append(1) or org(*a))
    pages = sf.sheet_pages(m, 200.0)
    assert len(pages) >= 3 and len(n) == len(pages), (len(n), len(pages))


def test_どの高さでも入らないときは_はみ出す頁がいちばん少ない割り方にする():
    d, ents, _ = _design_data()
    d["functions"]["items"][0]["backend"]["steps"] = [{"entity": f"表{i}", "op": "C"} for i in range(60)]   # 1 段だけで紙の高さを超える
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    pages = sf.sheet_pages(m, 40.0)
    assert sum(sf.sheet_rows(p["h"]) * sf.ROW_PT > sf.SHEET_H for p in pages) == 1
    assert len(pages) <= 3, len(pages)   # いちばん低い高さまで刻んで、短い頁を増やさない


def test_左端の分岐から続きの丸へ行く線は_ほかの枝の上を戻らない():
    d, ents, _ = _design_data()
    flow = d["business-requirements"]["processes"][0]["flow"]
    st = next(s for s in flow if s["id"] == "BP-01-S02")
    st["branch"] = [{"when": "電話", "to": "S04"}, {"when": "Web", "to": "S03"}, {"when": "EDI", "to": "S07"}]
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    seen = 0
    for h in range(300, 720, 20):
        for p in sf.layout(m, float(h), sf.SHEET_W):
            for ln in p["lines"]:
                if ln["from"] != "BP-01-S2" or not ln["to"].startswith("to-"):
                    continue
                seen += 1
                a = next(s for s in p["shapes"] if s["id"] == ln["from"])
                b = next(s for s in p["shapes"] if s["id"] == ln["to"])
                lo, hi = sorted((a["x"] + a["w"] / 2, b["x"] + b["w"] / 2))
                assert b["x"] + b["w"] / 2 > a["x"] + a["w"] / 2 or max(x for x, _ in ln["pts"]) <= hi + 1.0, (h, ln["pts"])
    assert seen


def test_操作の原本に同じ手順が2行あれば知らせる():
    d, ents, screens = _design_data()
    row = d["system-flows"]["items"][0]
    assert not [m for c, m in sf.operation_problems(d, ents, screens) if "2 行" in m]
    d["system-flows"]["items"].append({"step": row["step"], "actions": [{"screen": "SC-02", "operation": "登録", "fn": "FN-002"}]})
    got = [(c, m) for c, m in sf.operation_problems(d, ents, screens) if "2 行" in m]
    assert len(got) == 1 and got[0][0] == "SF3" and row["step"] in got[0][1], got


def test_先の手順と同じ操作を図で省いたときだけ_図の上の文で断る():
    d, ents, _ = _design_data()
    said = "先の手順と同じ操作は図では省き"
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    assert not any(said in x for x in m["notes"]), m["notes"]
    d["system-flows"]["items"].append({"step": "BP-01-S07", "actions": [{"screen": "SC-02", "operation": "登録", "fn": "FN-005"}]})
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    assert sum(said in x for x in m["notes"]) == 1, m["notes"]
    rows = [r for r in sf.table_rows(d, m) if "「登録」" in r["screen"]]
    assert len(rows) == 2, rows   # 下の表には全部を載せる


def test_操作のwritesで書くテーブルを絞り_同じテーブルの作ると直すは1つにまとめる():
    d, ents, _ = _design_data()
    ents.append({"id": "EN-002", "name": "受注明細", "table": "order_details"})
    d["functions"]["items"][0]["backend"]["steps"] += [{"kind": "更新", "entity": "受注", "op": "U"}, {"kind": "更新", "entity": "受注明細", "op": "C"}]

    def data_of() -> str:
        m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
        return next(r for r in sf.table_rows(d, m) if "「登録」" in r["screen"])["data"]

    assert "受注（orders） CU" in data_of() and "受注明細（order_details） C" in data_of(), data_of()
    d["system-flows"]["items"][0]["actions"][0]["writes"] = ["受注"]
    assert data_of() == "受注（orders） CU"


def test_先に描いた操作は_続くシステムの手順の箱に重ねて書かない():
    d, ents, _ = _design_data()
    d["functions"]["items"].append({"id": "FN-005", "name": "受注の確定"})
    d["batches"] = {"items": [{"id": "BT-01", "name": "注文取込", "fn": ["FN-005"], "trigger": "毎日 22 時に起動し、その日が締め日なら締める"}]}
    d["system-flows"]["items"].append({"step": "BP-01-S07", "actions": [{"screen": "SC-02", "operation": "登録", "fn": "FN-005"},
                                                                        {"batch": "BT-01", "fn": "FN-005"}]})
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    box = next("".join(s["lines"]) for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "func" and "注文取込" in "".join(s["lines"]))
    assert "「登録」" not in box and "起動: 注文取込（バッチ・毎日 22 時）" in box, box
    row = next(r for r in sf.table_rows(d, m) if r["func"] == "受注の確定")
    assert "「登録」" in row["screen"] and "注文取込" in row["screen"], row   # 表には全部の起動を出す


def test_システムの手順の箱は手順の文で見分けられる():
    d = data()
    flow = d["business-requirements"]["processes"][1]["flow"]
    flow[:] = [{"id": "BP-02-S01", "actor": "system", "step": "超過を受け付ける", "fn": ["FN-006"], "means": "auto", "next": "S02"},
               {"id": "BP-02-S02", "actor": "system", "step": "超過を断る", "fn": ["FN-006"], "means": "auto"}]
    dg.set_people(d)
    boxes = ["".join(s["lines"]) for p in sf.layout(sf.detail_model(d, sf.Refs(d), "BP-02")) for s in p["shapes"] if s["shape"] == "func"]
    assert len(boxes) == 2 and len(set(boxes)) == 2, boxes


def test_操作の欠けと食い違いを知らせる():
    d, ents, screens = _design_data()
    got = sf.operation_problems({**d, "system-flows": None}, ents, screens)
    assert got and {c for c, _ in got} == {"SF2"} and "操作が無い" in got[0][1], got
    d["system-flows"]["items"][0]["actions"] = [{"screen": "SC-09", "operation": "登録", "fn": "FN-002"},
                                                {"screen": "SC-02", "operation": "取消", "fn": "FN-999", "writes": ["出荷"]}]
    msgs = " / ".join(m for c, m in sf.operation_problems(d, ents, screens) if c == "SF3")
    assert all(x in msgs for x in ("SC-09", "取消", "FN-999", "出荷")), msgs


def all_pages(d: dict):
    """全体と業務ごとの図を、いくつかの高さで分けた全部の頁。"""
    for of in (None, "BP-01", "BP-02"):
        m = sf.detail_model(d, sf.Refs(d), of) if of else sf.overview_model(d, sf.Refs(d))
        for max_h in (None, 200.0, 260.0, 345.0, 600.0):
            for page in sf.layout(m, max_h):
                yield of, max_h, page


@pytest.mark.parametrize("make_data", [data, rich], ids=["basic", "rich"])
def test_どの頁の図も図の部品の決まりを守る(make_data):
    bad = []
    for of, max_h, p in all_pages(make_data()):
        got = FL.lint(p["shapes"], p["lines"], p["labels"], {k for k, _ in p["legend"]}, p.get("entries"), p["right"])
        bad += [(of, max_h, p["page"], g) for g in got]
    assert bad == []


def test_図の番号は対の表の番号と同じ():
    d = rich()
    for of in ("BP-01", "BP-02"):
        m = sf.detail_model(d, sf.Refs(d), of)
        shown = {int(x[1]) for p in sf.layout(m) for s in p["shapes"] for t in s["lines"] if (x := re.match(r"(\d+)\. ", t))}
        rows = [r["no"] for r in sf.table_rows(d, m) if r["no"] != ""]
        assert rows == sorted(rows) and set(rows) == shown, (of, rows, shown)


def test_機能の無い開始の手順は機能の形にしない():
    d = rich()
    p = sf.layout(sf.detail_model(d, sf.Refs(d), "BP-02"))[0]
    shapes = [s for s in p["shapes"] if "締め日" in "".join(s["lines"])]
    assert shapes and all(s["shape"] != "func" for s in shapes)


def test_外部のシステムとの間の線は情報の流れ():
    d = data()
    d["business-requirements"]["processes"][1]["flow"] = [
        {"id": "BP-02-S01", "actor": "system", "step": "指示を送る", "fn": ["FN-006"], "means": "auto"},
        {"id": "BP-02-S02", "actor": "倉庫管理システム", "step": "出荷する"},
        {"id": "BP-02-S03", "actor": "system", "step": "実績を受ける", "fn": ["FN-006"], "means": "auto"}]
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d), "BP-02")
    ext = {k for k, v in m["lanes"].items() if v["type"] == "external"}
    assert ext
    crossed = 0
    for max_h in (None, 130.0, 200.0):   # 頁をまたぐ線（続きの丸へ・丸から）も同じ
        pages = sf.layout(m, max_h)
        crossed += len(pages) > 1
        for p in pages:
            boxes = {s["id"] for s in p["shapes"] if s["shape"] == "ext"}
            lines = [ln for ln in p["lines"] if (ln["from"] in boxes) != (ln["to"] in boxes)]
            assert {ln["kind"] for ln in lines} <= {"info"}, (max_h, lines)
    assert crossed


def test_帳票の機能は帳票の形と列で出す():
    d = rich()
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    pages = sf.layout(m)
    assert any(s["shape"] == "report" and "受注の控え" in "".join(s["lines"]) for p in pages for s in p["shapes"])
    assert any(("report", "帳票") in p["legend"] for p in pages)
    row = next(r for r in sf.table_rows(d, m) if "受注の控え" in r["screen"])
    assert "受注の控え" not in row["func"]
    assert any("受注の控え" in r["func"] for r in sf.table_rows(d, sf.overview_model(d, sf.Refs(d))))   # 全体はシステムがすることに入る
    assert dict(sf.TABLE_COLS)["screen"] == "使う画面・帳票"


def test_表は未記載と該当なしを分ける():
    d = data()
    flow = d["business-requirements"]["processes"][0]["flow"]
    flow[5] = {"id": "BP-01-S06", "actor": "SH-03", "step": "超過を確かめる", "means": "screen", "next": "S07"}   # fn が無い
    dg.set_people(d)
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    rows = {r["no"]: r for r in sf.table_rows(d, m)}
    assert (rows[6]["screen"], rows[6]["func"], rows[6]["data"]) == ("未記載", "未記載", "未記載")
    assert (rows[1]["screen"], rows[1]["func"]) == ("該当なし", "該当なし")   # 紙の手順
    assert rows[7]["screen"] == "該当なし"                                    # システムの処理は画面を使わない
    assert "未記載" in sf.missing_note(list(rows.values()))


def test_凡例の形はスライドの図の形と同じ():
    d = rich()
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    m = sf.detail_model(d, sf.Refs(d), "BP-01")
    for page in sf.layout(m):
        sf.draw_pptx(rs, prs.slides.add_slide(prs.slide_layouts[6]), page, rs.MARGIN, rs.BODY_TOP)

    def look(sh):
        sp = sh._element.spPr
        geom = sp.find("{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom").get("prst")
        line = sp.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ln")
        color = [e.get("val") for e in line.iter() if e.tag.endswith("}srgbClr")] if line is not None else []
        return geom, line.get("cmpd") if line is not None else None, color

    legends = dict((k, t) for p in sf.layout(m) for k, t in p["legend"])
    for slide, page in zip(prs.slides, sf.layout(m)):
        named = {sh.name: sh for sh in slide.shapes}
        for s in page["shapes"]:
            fig = next((sh for n, sh in named.items() if n.split(":", 1)[-1] == s["id"] and not n.startswith("線")), None)
            sample = named.get(f"凡例:{legends.get(s['shape'])}の形")
            if fig is not None and sample is not None and s["shape"] in ("work", "syswork", "func", "screen", "report", "data", "decision", "ext"):
                assert look(fig) == look(sample), s["shape"]
        kinds = {k for k, _ in page["legend"]}
        names = [sh.name for sh in slide.shapes]
        assert ("screen" in kinds) == any(n.startswith("凡例:画面の台") for n in names)
        assert ("end" in kinds) == any(n.startswith("凡例:終了の中") for n in names)


def test_Excelの凡例の終了と画面は図と同じ作り():
    d = rich()
    page = next(p for p in sf.layout(sf.detail_model(d, sf.Refs(d), "BP-01"), 260.0) if ("end", "終了") in p["legend"])
    dr = sf.Drawing("000000", "112233", "EEEEEE", "CCCCCC", "Meiryo")
    dr.page(page, 0, 0)
    legend = dr.xml()
    legend = legend[legend.index(">凡例<"):]
    kinds = {k for k, _ in page["legend"]}
    want = ("start" in kinds) + 2 * ("end" in kinds) + ("conn" in kinds)   # 終了は二重の丸（外と中）
    assert legend.count('prst="ellipse"') == want, (legend.count('prst="ellipse"'), want, kinds)


def test_分かれ目の下を共に使う線は_すぐ下で離す():
    shapes = {"d": {"id": "d", "shape": "decision", "x": 6, "y": 189, "w": 104, "h": 58},
              "a": {"id": "a", "shape": "work", "x": 6, "y": 278, "w": 104, "h": 35}}
    lines = [{"from": "d", "to": "a", "pts": [(58, 247), (58, 278)], "kind": "work"},
             {"from": "d", "to": "b", "pts": [(58, 247), (58, 267), (3, 267), (3, 318), (200, 318)], "kind": "work"}]
    sf._split_early(shapes, lines)
    assert lines[1]["pts"] == [(58, 247), (58, 252.0), (3, 252.0), (3, 318), (200, 318)], lines[1]["pts"]
    assert lines[0]["pts"] == [(58, 247), (58, 278)]


def test_条件の札は形に重ねず_入らなければ_2_行にする():
    shapes = {"d": {"id": "d", "shape": "decision", "x": 0, "y": 0, "w": 100, "h": 80}}
    lines = [{"from": "d", "to": "e", "pts": [(100, 40), (108, 40), (108, 300)], "kind": "work", "when": "了承が無い", "mail": False},
             {"from": "d", "to": "b", "pts": [(50, 80), (50, 300)], "kind": "work", "when": "", "mail": False}]
    (lb,) = sf._labels(shapes, lines, 320.0, 116.0)
    assert lb["rows"] == ["了承が", "無い"]
    assert FL.check_label_clear(list(shapes.values()), [lb]) == [] and FL.check_labels(lines, [lb]) == []


def test_外の相手の呼び名は業務全体図と全部同じ():
    d = _with_partners()
    flow = d["business-requirements"]["processes"][1]["flow"]
    flow[0]["next"] = "S02"
    flow.append({"id": "BP-02-S02", "actor": "倉庫管理のシステム", "step": "倉庫で出荷する", "next": "OC-2"})
    m = BO.model(d, dg.flow_model)
    names = {x["name"] for x in m["systems"] + m["orgs"]}
    assert "倉庫管理システム" in names, names
    refs = sf.Refs(d)
    models = [sf.overview_model(d, refs), sf.detail_model(d, refs, "BP-01"), sf.detail_model(d, refs, "BP-02")]
    got = set()
    for x in models:
        got |= {h[2] for p in sf.layout(x) for h in p["heads"] if h[3] in ("外部のシステム", "外部の相手")}
        got |= {n for p in sf.layout(x) if "lane_names" in p for s in p["shapes"] if s["shape"] == "ext" for n in names if n in "".join(s["lines"])}
        for r in sf.table_rows(d, x):
            got |= set(re.sub(r"（[^）]*）", "", r["ext"]).split("・")) - {"該当なし"}
            if r["who"].startswith("倉庫"):
                got.add(r["who"])
    assert "倉庫管理システム" in got and got <= names, (got, names)


def test_HTML_の注の文書の番号はその頁へのリンクにする(monkeypatch):
    monkeypatch.setattr(render, "DOC_HTML", {"DOC-R01": "20-要件定義/DOC-R01_業務要件定義書/DOC-R01_業務要件定義書.html"})
    monkeypatch.setattr(render.LINKS, "page", "20-要件定義/DOC-R02_システム要件定義書/DOC-R02_システム要件定義書.html")
    html_, _ = render.figures_html({"figures": [{"kind": "system_flow"}]}, data(), "DOC-R02")
    assert '（<a href="../DOC-R01_業務要件定義書/DOC-R01_業務要件定義書.html">DOC-R01</a>）' in html_, html_


# ---------------------------------------------------------------- 基本設計の図の幅・凡例・線の道
def test_基本設計の図は紙の幅まで列と箱を広げ_凡例を下に_1_段で置く():
    d, ents, _ = _design_data()
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    narrow, wide = sf.layout(m, 660.0), sf.layout(m, 660.0, sf.SHEET_W)
    assert sf.SHEET_W >= 1000 and max(p["w"] for p in wide) <= sf.SHEET_W + sf.FIT and wide[0]["right"] > narrow[0]["right"] * 1.1
    box = lambda ps: next(s["w"] for p in ps for s in p["shapes"] if s["shape"] == "func")   # noqa: E731
    assert box(wide) > box(narrow) * 1.1   # 列だけでなく箱も広げ、文の折り返しを減らす
    for p in wide:
        at = p["legend_at"]
        low = max(s["y"] + s["h"] for s in p["shapes"])
        assert len({y for _, y in at["items"]}) == 1 and at["box"][1] >= low and at["box"][1] + at["box"][3] <= p["h"]
        assert ("crud", "C 作る・U 直す・D 消す") in p["legend"] or not any(s["shape"] == "data" for s in p["shapes"])
        assert FL.lint(p["shapes"], p["lines"], p["labels"], {k for k, _ in p["legend"]}, p["entries"], p["right"]) == []
    book = sf.Drawing("222222", "1F4E79", "E3EAF1", "999999", "BIZ UDPゴシック")
    book.page(wide[0], 0.0, 0.0)
    assert "C 作る・U 直す・D 消す" in book.xml()


@pytest.mark.parametrize("max_h", [430.0, 660.0])
def test_流れの線は_関わりの無い箱の脇に沿って走らない(max_h):
    d, ents, _ = _design_data()
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    for p in sf.layout(m, max_h, sf.SHEET_W):
        for ln in p["lines"]:
            for (x1, y1), (x2, y2) in zip(ln["pts"], ln["pts"][1:]):
                if abs(x1 - x2) > 0.5 or abs(y1 - y2) < 30:
                    continue
                assert all(abs(x1 - h[0]) >= 4 for h in p["heads"][1:]), (p["page"], ln["from"], ln["to"], x1)   # 列の境の線に重ねない
                for s in p["shapes"]:
                    if s["id"] in (ln["from"], ln["to"]) or s["shape"] in ("text", "conn"):
                        continue
                    lap = min(max(y1, y2), s["y"] + s["h"]) - max(min(y1, y2), s["y"])
                    side = min(abs(x1 - s["x"]), abs(x1 - s["x"] - s["w"]))
                    assert lap < 10 or side >= sf.NEAR, (p["page"], ln["from"], ln["to"], s["id"], side)


def test_書くテーブルが多くても_円柱のふたは文字に重ならない():
    d, ents, _ = _design_data()
    names = [f"表{i}" for i in range(11)]
    d["functions"]["items"][0]["backend"]["steps"] = [{"kind": "更新", "entity": n, "op": "C"} for n in names]
    ents = [{"id": f"EN-{i:03}", "name": n, "table": f"t{i}"} for i, n in enumerate(names)]
    p = next(p for p in sf.layout(sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01"), 660.0, sf.SHEET_W) for s in p["shapes"] if len(s["lines"]) == 11)
    can = next(s for s in p["shapes"] if len(s["lines"]) == 11)
    book = sf.Drawing("222222", "1F4E79", "E3EAF1", "999999", "BIZ UDPゴシック")
    book.page(p, 0.0, 0.0)
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    s = prs.slides.add_slide(prs.slide_layouts[6])
    sf.draw_pptx(rs, s, p, 0, 0)
    adj = [next(x for x in s.shapes if x.name == f"手順:{can['id']}").adjustments[0]]
    part = book.xml().split(f'name="手順:{can["id"]}"')[1].split("</xdr:spPr>")[0]
    adj += [int(v) / 100000 for v in re.findall(r'fmla="val (\d+)"', part)]
    assert len(adj) == 2
    for a in adj:   # ふたの高さ = 調整値 × 短い辺。残りの高さに全部の行が入る
        assert can["h"] - a * min(can["w"], can["h"]) >= 11 * sf.LH, (a, can["h"])


def test_外部へ渡す線は_データの線と同じ口から出て_左へ大回りしない():
    box = lambda k, shape, x, y, w, h: {"id": k, "shape": shape, "x": x, "y": y, "w": w, "h": h, "lines": []}   # noqa: E731
    shapes = {s["id"]: s for s in (box("上", "func", 454, 220, 144, 80), box("元", "func", 454, 326, 144, 104), box("表", "data", 626, 356, 164, 44),
                                   box("相手", "ext", 808, 326, 136, 28))}
    work = {**sf._line("上", "元", "bottom", "top", "work"), "pts": [(526, 300), (526, 326)]}
    data_ = {**sf._line("元", "表", "right", "left", "info"), "pts": [(598, 378), (626, 378)]}
    out = {**sf._line("元", "相手", "left", "top", "info"), "pts": [(454, 378), (374, 378), (374, 313), (876, 313), (876, 326)]}
    sf._keep_clear(shapes, [work, data_, out], [448, 800, 950], 1100.0, 100.0, 660.0)
    assert min(x for x, _ in out["pts"]) >= 598, out["pts"]   # 仕事の流れの線を切って左を回らない
    assert FL.check_through(list(shapes.values()), [out]) == []


def test_分かれ目から隣の列へ行く線は_遠回りしない():
    d, ents, _ = _design_data()
    flow = d["business-requirements"]["processes"][0]["flow"]
    flow[1]["branch"].append({"when": "EDI", "to": "S08"})
    flow.insert(4, {"id": "BP-01-S08", "actor": "system", "step": "EDI の注文を取り込む", "means": "auto", "fn": ["FN-002"], "next": "S05"})
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    p = sf.layout(m, None, sf.SHEET_W)[0]
    at = {s["id"]: s for s in p["shapes"]}
    ln = next(x for x in p["lines"] if x["when"] == "電話")
    b = at[ln["to"]]
    assert max(x for x, _ in ln["pts"]) <= b["x"] + b["w"] and len(ln["pts"]) <= 4, ln["pts"]


@pytest.mark.parametrize("n", [1, 4, 8, 12])
def test_画面の箱の字は_操作が多くても_印刷で枠にかからない(n):
    """本物の Excel で測ると、印刷のときに字は 0.907 倍、図形の高さは 0.85 倍になる。操作が 8 つの箱で、上下の行が枠にかかっていた。"""
    d, ents, _ = _design_data()
    d["system-flows"]["items"][0]["actions"] = [{"screen": "SC-02", "operation": f"{i} 番目の長い名前の操作を行う", "fn": "FN-002"} for i in range(n)]
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    box = next(s for p in sf.layout(m) for s in p["shapes"] if s["shape"] == "screen" and "番目" in "".join(s["lines"]))
    rows = len(box["lines"])
    assert rows >= n and (box["h"] - 9.0) * 0.85 >= rows * 13.04 * 0.907 + 1.0, (rows, box["h"])   # 9pt は画面の台


def test_2_つの機能が同じテーブルを作り直しもする操作は_CとUを1つにまとめる():
    d, ents, _ = _design_data()
    d["functions"]["items"].append({"id": "FN-005", "name": "受注の確定", "backend": {"steps": [{"kind": "更新", "entity": "受注", "op": "U"}]}})
    d["system-flows"]["items"][0]["actions"][0]["fn"] = ["FN-005", "FN-002"]
    m = sf.detail_model(d, sf.Refs(d, "design", ents), "BP-01")
    assert next(r for r in sf.table_rows(d, m) if "「登録」" in r["screen"])["data"] == "受注（orders） CU"


def test_CRUDで書くのに_どの操作にも出ない組を知らせる():
    d, ents, screens = _design_data()
    assert not [x for x in sf.operation_problems(d, ents, screens) if "どの手順の操作にも出ない組" in x[1]]
    d["crud"]["items"].append({"fn": "FN-002", "entity": "受注明細", "ops": "C"})
    got = [x for x in sf.operation_problems(d, ents, screens) if "どの手順の操作にも出ない組" in x[1]]
    assert len(got) == 1 and got[0][0] == "SF2" and "FN-002 → 受注明細" in got[0][1], got


def test_分けた枚の_流れの数は_その枚で実際につながるまとまりの数():
    """業務の並びが流れの順でない案件では、1 つの流れが枚の中で切れる。切れた物を「1 つの続く流れ」と言わない。"""
    rnd = random.Random(7)
    for n in range(40):
        flows, steps = rnd.choice([(1, 8), (2, 6), (2, 4), (3, 4), (4, 2)])
        d = _large(flows=flows, free=rnd.choice([0, 2]), steps=steps, fns=rnd.choice([3, 6, 9]))
        processes = d["business-requirements"]["processes"]
        rnd.shuffle(processes)
        edges = [(p["id"], x) for p in processes for x in p.get("next_process") or []]
        for page in _overview(d, sf.OVERVIEW_H):
            if "say" not in page:
                continue
            here = {b.split("~")[0] for b in page["bps"]} & {x for e in edges for x in e}
            group = {b: {b} for b in here}
            for a, b in edges:
                if a in here and b in here and group[a] is not group[b]:
                    joined = group[a] | group[b]
                    group.update(dict.fromkeys(joined, joined))
            assert page["say"]["flows"] == len({frozenset(g) for g in group.values()}), (n, page["page"], page["bps"])
