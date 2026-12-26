"""システム化業務フロー（tools/system_flow.py）: 誰が・どのシステムを使って・何をするかの図と対の表。

手順と画面・機能・データの対応、全体（業務の単位）と業務ごと（手順の粒度）の配置、線が箱の文字を横切らないこと、
PowerPoint・Excel・HTML への出し方。
"""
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
    assert reg["screen"] == ["受注の入力"] and reg["data"] == ["受注", "マスタ"]   # 作る・変えるものを先に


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
    assert [n for _, n in m["bands"]] == ["受注"]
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
    line = next(x for x in s.shapes if x.name == f"線:{ln['from']}→{ln['to']}")
    assert line._element.xpath(".//a:headEnd") and line._element.xpath(".//a:tailEnd")
    book = sf.Drawing("222222", "1F4E79", "E3EAF1", "999999", "BIZ UDPゴシック")
    book.page(p, 0.0, 0.0)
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
    assert "凡例" in html and "販売管理システム" in html
    assert "Web 注文" not in html and "与信限度" not in html   # 全体には画面とデータを載せない（画面の操作と登録先は基本設計の図）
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


def test_全体の図は業務と担当が増えても1頁で_全部の業務と部署が出る():
    d = _people(n_in=6, n_ext=4, main_steps=9)
    pages = _overview(d, sf.OVERVIEW_H)
    assert len(pages) == 1
    p = pages[0]
    assert p["h"] <= sf.OVERVIEW_H + sf.FIT and p["w"] <= sf.MAX_W + sf.FIT, (p["w"], p["h"])
    assert len([x for x in p["shapes"] if x["shape"] == "biz"]) == 9
    assert FL.lint(p["shapes"], p["lines"], p["labels"], {k for k, _ in p["legend"]}, p["entries"], p["right"]) == []
    rows = sf.table_rows(d, sf.overview_model(d, sf.Refs(d, "req")))
    who = " ".join(r["who"] for r in rows)
    assert len(rows) == 9 and all(f"社内{i}" in who for i in range(6)) and all(f"社外{i}" in who for i in range(4)), who


def test_全体の図は高さに余りがあれば_名前を省かずに出す():
    d = data()
    procs = d["business-requirements"]["processes"]
    procs[0]["flow"][6]["fn"] = ["FN-005", "FN-007", "FN-008", "FN-009"]
    d["functional-requirements"]["items"] += [{"id": f"FN-00{i}", "name": f"受注の後の処理その{i}", "kind": "機能"} for i in (7, 8, 9)]
    p, = _overview(d, sf.OVERVIEW_H)
    box = next("".join(s["lines"]) for s in p["shapes"] if s["id"] == "sys-BP-01")
    assert "ほか" not in box and all(f"その{i}" in box for i in (7, 8, 9)), box
    who = next("".join(s["lines"]) for s in p["shapes"] if s["id"] == "in-BP-01")
    assert "営業事務: " in who and "経理の担当: " in who, who   # 担当ごとに、何をするかまで
    assert p["h"] <= sf.OVERVIEW_H + sf.FIT


def test_全体の図は_全部は入らないときも_余りの高さを段ごとに配る():
    d = _people(n_in=2, n_ext=1, main_steps=7)
    for i, b in enumerate(d["business-requirements"]["processes"]):
        b["flow"].append({"id": f"{b['id']}-S90", "actor": "system", "step": "まとめて処理する", "fn": [f"FN-{i}{j}0" for j in range(1, 9)]})
    d["functional-requirements"] = {"items": [{"id": f"FN-{i}{j}0", "name": f"業務{i}の長い名前の機能その{j}", "kind": "機能"} for i in range(7) for j in range(1, 9)]}
    p, = _overview(d, sf.OVERVIEW_H)
    assert sf.OVERVIEW_H - sf.LH * 2 <= p["h"] <= sf.OVERVIEW_H + sf.FIT, p["h"]   # 余りは 2 行に満たない
    rows = [len(s["lines"]) for s in p["shapes"] if s["shape"] == "func"]
    assert max(rows) - min(rows) <= 1 and min(rows) >= 2, rows   # 1 つの業務だけに寄せない
    assert max(y for _, y in p["legend_at"]["items"]) == min(y for _, y in p["legend_at"]["items"])   # 凡例は 1 行


def _lines_of(page: dict, sid: str) -> str:
    return "".join(next(x["lines"] for x in page["shapes"] if x["id"] == sid))


def test_全体の図は_続く業務の間の矢印と受け渡しの線が見える長さにする():
    d = data()
    p, = _overview(d, sf.OVERVIEW_H)
    at = {s["id"]: s for s in p["shapes"]}
    down = next(x for x in p["lines"] if (x["from"], x["to"]) == ("biz-BP-01", "biz-BP-02"))
    assert at["biz-BP-02"]["y"] - at["biz-BP-01"]["y"] - at["biz-BP-01"]["h"] >= 14 and down["pts"][1][1] - down["pts"][0][1] >= 14
    side = [abs(x["pts"][1][0] - x["pts"][0][0]) for x in p["lines"] if len(x["pts"]) == 2 and x is not down]
    assert side and min(side) >= 28, side


def test_全体の図の機能は_業務の中心になるものから名前を出す():
    d = data()
    d["functional-requirements"]["items"] += [{"id": "FN-010", "name": "EDI の注文の受信", "kind": "外部IF"}, {"id": "FN-011", "name": "単価の当てはめ", "kind": "機能"}]
    flow = d["business-requirements"]["processes"][0]["flow"]
    flow.insert(4, {"id": "BP-01-S08", "actor": "system", "step": "EDI の注文を取り込む", "means": "auto", "fn": ["FN-010", "FN-011"], "next": "S05"})
    dg.set_people(d)
    m = sf.overview_model(d, sf.Refs(d, "req"))
    # 業務の名前を含む機能 → 人が画面で使う機能 → ほかの機能 → 外部とのやり取り。同じ組の中は手順の順
    assert sf.overview_cells(m)["BP-01"]["funcs"] == ["受注の登録", "受注の確定", "Web の注文", "与信の承認", "単価の当てはめ", "与信の確認", "EDI の注文の受信"]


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


def test_スライドは上部の文の_1_行と図が_1_枚に入る():
    slides = yaml.safe_load((ROOT / "templates/slides/r02.yaml").read_text(encoding="utf-8"))["slides"]
    lead = next(x for x in slides if x["type"] == "system_flow")["lead"]
    assert 20 <= len(lead) <= 55 and "上から下へ" not in lead
    room = (rs.BODY_BOTTOM - rs.BODY_TOP - rs.lead_box(lead) - rs.LEAD_GAP) / 12700
    assert room - 1 <= sf.OVERVIEW_H <= room, room   # 図の高さは、文の 1 行を引いた残り


def test_全体の図の担当は_どの段も_誰が何をするかで書く():
    d = _people(n_in=6, n_ext=1, main_steps=7)   # 担当の多い段と、機能の名前の多い段が高さを取り合う
    for i, b in enumerate(d["business-requirements"]["processes"]):
        b["flow"].append({"id": f"{b['id']}-S90", "actor": "system", "step": "まとめて処理する", "fn": [f"FN-{i}{j}0" for j in range(1, 9)]})
    d["functional-requirements"] = {"items": [{"id": f"FN-{i}{j}0", "name": f"業務{i}の長い名前の機能その{j}", "kind": "機能"} for i in range(7) for j in range(1, 9)]}
    p, = _overview(d, sf.OVERVIEW_H)
    boxes = [s for s in p["shapes"] if s["id"].startswith(("in-", "out-"))]
    assert len(boxes) == 8
    for s in boxes:
        text = "".join(s["lines"])
        roles = [r for r in [f"社内{i}" for i in range(6)] + ["社外0"] if r in text]
        assert roles and all(f"{r}: " in text for r in roles), s["lines"]
    assert all(f"社内{i}: " in _lines_of(p, "in-BP-01") for i in range(6))


def test_背の高い段は_空いた行まで機能の名前を出す():
    d = _people(n_in=4, n_ext=1, main_steps=8)
    b = d["business-requirements"]["processes"][0]
    b["flow"].append({"id": "BP-01-S90", "actor": "system", "step": "まとめて処理する", "fn": [f"FN-0{j}0" for j in range(1, 7)]})
    d["functional-requirements"] = {"items": [{"id": f"FN-0{j}0", "name": f"長い名前の機能その{j}", "kind": "機能"} for j in range(1, 7)]}
    dg.set_people(d)
    m = sf.overview_model(d, sf.Refs(d, "req"))
    p = sf._overview_page(m, sf.MAX_W, dict.fromkeys([k for k, _ in m["bands"]], 1), False)   # 行の上限が 1 でも、担当 4 人で 4 行の高さがある
    assert "ほか" not in _lines_of(p, "sys-BP-01"), _lines_of(p, "sys-BP-01")


def test_作業を省くときは_画面や機能を使う作業を残す():
    n = {"texts": ["変更が要る", "どのマスタか", "マスタを登録", "単価を登録"], "main": ["マスタを登録", "単価を登録"]}
    assert sf._pick(n, 4) == "変更が要る・どのマスタか・マスタを登録・単価を登録"
    assert sf._pick(n, 1) == "マスタを登録 ほか 3"


def test_人の作業が無い段は_無いと書き_流れがまだ無い段と分ける():
    d = data()
    d["business-requirements"]["processes"].append({"id": "BP-90", "name": "棚卸", "flow": []})
    p, = _overview(d, sf.OVERVIEW_H)
    assert [b["text"] for b in p["blanks"]] == ["（人の作業なし）", "（手順の記載なし）"]
    html = sf.figure(d, doc_id="DOC-R02")
    assert "（人の作業なし）" in html


def test_全体の図は_続く業務と単独の業務を見出しで分ける():
    d = data()
    procs = d["business-requirements"]["processes"]
    procs.insert(1, {"id": "BP-03", "name": "マスタの管理", "flow": [{"id": "BP-03-S01", "actor": "SH-02", "step": "登録する"}]})
    p, = _overview(d, sf.OVERVIEW_H)
    order = [s["id"] for s in sorted((s for s in p["shapes"] if s["shape"] == "biz"), key=lambda s: s["y"])]
    assert order == ["biz-BP-01", "biz-BP-02", "biz-BP-03"]   # 続く業務を先に、つながりの無い業務を後に
    (y, text), = p["groups"]   # 境の線と見出しは 1 つ（上は矢印で続くと分かる）
    at = {x["id"]: x for x in p["shapes"]}
    assert text == "それぞれのきっかけで行う業務" and at["biz-BP-02"]["y"] + at["biz-BP-02"]["h"] < y and y + sf.O_GROUP <= at["biz-BP-03"]["y"]
    assert [r["bp"] for r in sf.table_rows(d, sf.overview_model(d, sf.Refs(d, "req")))] == ["受注", "出荷指示", "マスタの管理"]
    procs.pop(1)
    p, = _overview(d, sf.OVERVIEW_H)
    assert p["groups"] == []   # 分ける相手が無ければ見出しを出さない
    slides = yaml.safe_load((ROOT / "templates/slides/r02.yaml").read_text(encoding="utf-8"))["slides"]
    sec = next(x for x in slides if x["type"] == "system_flow")
    assert "上から下へ" not in str(sec.get("lead")) and "DOC-D03" in sec["detail"]   # 詳しい流れの場所


def test_外部の箱を_1_つにまとめるときは_向きの違う相手を書き分ける():
    d = _with_partners()
    m = sf.overview_model(d, sf.Refs(d))
    page = sf._overview_page(m, sf.MAX_W, dict.fromkeys(["BP-01", "BP-02"], 3), True)
    text = "".join(next(s for s in page["shapes"] if s["id"] == "ext-BP-01-0")["lines"])
    assert "会計システムへ" in text and "銀行から" in text   # 1 本の両向きの線で、銀行へも送ると読ませない


def test_全体の図の箱は_入る所まで名前を並べてから残りを数にする():
    assert sf._cands(["甲", "乙", "丙"], "機能") == ["甲・乙・丙", "甲・乙 ほか 1", "甲 ほか 2", "機能 3 件"]


def test_高さに入らないときは外部の箱をまとめて1頁にし_担当の名前を出す():
    d = _people(n_in=3, n_ext=1, main_steps=12)
    p, = _overview(d, sf.OVERVIEW_H)
    assert p["h"] <= sf.OVERVIEW_H + sf.FIT, p["h"]
    texts = " ".join("".join(s["lines"]) for s in p["shapes"])
    assert "社内0" in texts and "担当 1 件" not in texts, texts
    assert p["lane_names"][:2] == ["業務", "社内の担当"]
    assert FL.lint(p["shapes"], p["lines"], p["labels"], {k for k, _ in p["legend"]}, p["entries"], p["right"]) == []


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


def test_全体の図が1枚に入らないときと業務が抜けるときは知らせる(monkeypatch):
    d = _people(n_in=2, n_ext=1, main_steps=6)
    dg.set_people(d)
    assert sf.overview_problems(d) == []
    big = _people(n_in=2, n_ext=1, main_steps=40)
    dg.set_people(big)
    got = sf.overview_problems(big)
    assert len(got) == 1 and "1 枚に入らない" in got[0], got
    d["business-requirements"]["processes"].append({"id": "BP-90", "name": "棚卸", "flow": []})   # 流れがまだ無くても業務は抜けない
    dg.set_people(d)
    assert sf.overview_problems(d) == []
    p, = sf.layout(sf.overview_model(d, sf.Refs(d, "req")), sf.OVERVIEW_H)
    assert ["棚卸"] in [s["lines"] for s in p["shapes"] if s["id"] == "biz-BP-90"]


def test_全体の図の欠けを検査の番号で知らせる():
    big = _people(n_in=2, n_ext=1, main_steps=40)
    dg.set_people(big)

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
        assert pages[0]["h"] + lead + 16 <= sf.SHEET_H and all(p["h"] + 16 <= sf.SHEET_H for p in pages), [p["h"] for p in pages]


def test_次の頁へ続く枝の線は_同じ頁の後の手順の箱に沿って走らない():
    d = data()
    flow = [{"id": "BP-01-S01", "kind": "start", "actor": "SH-02", "step": "変更が要る", "means": "paper"},
            {"id": "BP-01-S02", "kind": "decision", "actor": "SH-02", "step": "どれか",
             "branch": [{"when": "甲", "to": "S03"}, {"when": "乙", "to": "S04"}, {"when": "丙", "to": "S05"}]},
            *({"id": f"BP-01-S0{i}", "actor": "SH-02", "step": f"{x}を登録する", "fn": ["FN-002"], "means": "auto", "next": "END"} for i, x in ((3, "甲"), (4, "乙"), (5, "丙")))]
    d["business-requirements"]["processes"][0]["flow"] = flow
    dg.set_people(d)
    m = {**sf.detail_model(d, sf.Refs(d), "BP-01"), "design": True}
    seen = 0
    for max_h in range(360, 640, 20):
        for p in sf.layout(m, float(max_h), sf.SHEET_W):
            boxes = [s for s in p["shapes"] if s["shape"] not in ("conn", "text", "start", "end", "decision")]
            for ln in p["lines"]:
                if not str(ln["to"]).startswith("to-") or "S2" not in str(ln["from"]):
                    continue
                seen += 1
                for (x, y0), (x2, y1) in zip(ln["pts"], ln["pts"][1:]):
                    for s in boxes:
                        over = min(max(y0, y1), s["y"] + s["h"]) - max(min(y0, y1), s["y"])
                        assert abs(x - x2) > 0.5 or over < 10 or min(abs(x - s["x"]), abs(x - s["x"] - s["w"])) >= sf.NEAR, (max_h, ln["from"], ln["to"], s["id"])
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
    return [(x, y, x + w, y + h) for x, y, w, h in (tuple(int(v) / sf.EMU for v in g) for g in re.findall(
        r'<xdr:pos x="(-?\d+)" y="(-?\d+)"/><xdr:ext cx="(\d+)" cy="(\d+)"', "".join(dr.items)))]


@pytest.mark.parametrize("bp", ["BP-01", "BP-02"])
def test_箱と線と記号と凡例の全部が_印刷の1頁の中に入る(bp):
    import doc_layout as DL
    d, ents, _ = _design_data()
    root_cols = [("手順", 30.0)]
    m = sf.detail_model(d, sf.Refs(d, "design", ents), bp)
    bk = DB.Book("業務", [], [], "")
    bk.system_flow("システム化業務フロー", "説明。", sf.layout(m, 660.0, sf.SHEET_W), root_cols, [["1"]])
    ws = next(w for w in bk.wb if "システム化業務フロー" in w.title)
    stops = [0, *sorted(b.id for b in ws.row_breaks.brk)]
    top = [sum(ws.row_dimensions[r].height or 15 for r in range(1, a + 1)) for a in stops]
    got = _anchors(bk.drawings[ws.title])
    assert got
    for x0, y0, x1, y1 in got:
        assert x0 >= 0 and x1 <= DL.printable_width_pt(ws, True), (x0, x1)
        assert any(a <= y0 and y1 <= b for a, b in zip(top, top[1:])), (y0, y1, top)
    assert max(b - a for a, b in zip(top, top[1:])) <= 842 - 72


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
