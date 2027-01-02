"""システム要件定義書をサブシステムごとに分けて作る（tools/subsystems.py・render.py の split・spec_check の H）。"""
import pathlib
import re
import textwrap

import render
import spec_check
import subsystems as SS
import yaml

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"
LISTS = pathlib.Path(__file__).with_name("fixtures") / "lists.yaml"   # 配る既定の一覧の写し。案件の docs/lists.yaml は読まない

BR = """
meta: {title: 業務要件, renders_to: [{doc: DOC-R01, part: "3"}]}
processes:
  - {id: BP-01, name: 受注}
  - {id: BP-02, name: 請求}
  - {id: BP-03, name: マスタの管理}
  - {id: BP-09, name: 全体}
items:
  - {id: BR-001, process: BP-01, problem: 受注が遅い}
  - {id: BR-002, process: BP-02, problem: 請求が遅い}
  - {id: BR-003, process: BP-03, problem: マスタが散らばる}
  - {id: BR-009, process: BP-09, problem: 使う人が多い}
"""
FR = """
meta: {title: 機能要件, renders_to: [{doc: DOC-R02, part: "2"}, {doc: DOC-R02, part: "2.1"}]}
items:
  - id: FN-001
    name: 受注登録
    kind: 機能
    br: [BR-001]
    inquiry: [INQ-001]
  - id: FN-002
    name: 請求書発行
    kind: 機能
    br: [BR-002]
  - id: FN-003
    name: 商品のマスタ
    kind: データ
    br: [BR-001, BR-003]
  - {id: FN-004, name: ログイン, kind: 機能, br: [BR-009]}
screens:
  - {id: SC-01, name: 受注登録, type: 登録・更新, users: [営業事務], functions: [FN-001], bp: [BP-01]}
  - {id: SC-02, name: 請求書の検索と一覧, type: 検索と一覧, users: [経理], functions: [FN-002], bp: [BP-02]}
  - {id: SC-03, name: ログイン, type: ログイン・認証, users: [営業事務, 経理], functions: [FN-004]}
"""
ARCH = """
meta: {title: アーキテクチャ, renders_to: [{doc: DOC-R02, part: "4"}]}
subsystems:
  - {id: SS-01, name: 受注, label: 受注, scope: 受注登録まで, owner: 受注のチーム, processes: [BP-01],
     links: [{to: SS-02, what: 売上}]}
  - {id: SS-02, name: 請求, label: 請求, scope: 請求書発行まで, owner: 請求のチーム, processes: [BP-02]}
  - {id: SS-03, name: マスタ, label: マスタ, scope: マスタの登録, owner: マスタのチーム, processes: [BP-03],
     links: [{to: SS-01, what: 商品}]}
items:
  - {id: AR-01, layer: アプリ, choice: 1 つの Web のアプリ}
"""
INQ = """
meta: {title: 問合せ, renders_to: [{doc: DOC-P11, part: "1"}, {doc: DOC-R02, part: "7"}]}
items:
  - {id: INQ-001, question: 受注の締めは何時か, status: 回答待ち, blocks: [FN-001]}
  - {id: INQ-002, question: 請求書の様式は, status: 回答待ち, blocks: [FN-002]}
"""
NF = """
meta: {title: 非機能要件, renders_to: [{doc: DOC-R02, part: "3"}]}
items:
  - {id: NF-01, category: 可用性, requirement: 平日の朝から夜まで使える}
"""


def assigned(fr: str) -> str:
    """FR に割り当てを書いた形（FN-003 は受注とマスタの両方・ログインは共通）。"""
    return (fr.replace("  - id: FN-001\n", "  - id: FN-001\n    subsystem: SS-01\n")
              .replace("  - id: FN-002\n", "  - id: FN-002\n    subsystem: SS-02\n")
              .replace("  - id: FN-003\n", "  - id: FN-003\n    subsystem: [SS-01, SS-03]\n")
              .replace("{id: FN-004,", "{id: FN-004, subsystem: 共通,")
              .replace("{id: SC-01,", "{id: SC-01, subsystem: SS-01,")
              .replace("{id: SC-02,", "{id: SC-02, subsystem: SS-02,")
              .replace("{id: SC-03,", "{id: SC-03, subsystem: 共通,"))


def make(tmp: pathlib.Path, *, arch: str = ARCH, fr: str | None = None, word: bool = True) -> pathlib.Path:
    files = {
        "project.yaml": "project: {name: 試しの案件, business: main}\n",
        "docs/documents.yaml": CATALOG.read_text(encoding="utf-8").replace("formats: [html, pptx, xlsx]", "formats: [html, docx, xlsx]")
        .replace("formats: [html, pptx]", "formats: [html, docx]") if word else CATALOG.read_text(encoding="utf-8"),
        "docs/lists.yaml": LISTS.read_text(encoding="utf-8"),
        "docs/01-requirements/02-business/business-requirements.yaml": BR,
        "docs/01-requirements/02-business/stakeholders.yaml": "items: [{id: SH-01, role: 営業事務}, {id: SH-02, role: 経理}]\n",
        "docs/01-requirements/03-system/functional-requirements.yaml": assigned(FR) if fr is None else fr,
        "docs/01-requirements/03-system/nonfunctional-requirements.yaml": NF,
        "docs/01-requirements/03-system/architecture.yaml": arch,
        "docs/01-requirements/shared/inquiries.yaml": INQ,
    }
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


def test_行の属する先と_全体の版_サブシステム別の版の絞り方(tmp_path):
    srcs = SS.load(make(tmp_path))
    fr = "docs/01-requirements/03-system/functional-requirements.yaml"
    whole = SS.view(srcs, None)
    assert [r["id"] for r in whole[fr]["items"]] == ["FN-004"] and [r["id"] for r in whole[fr]["screens"]] == ["SC-03"]
    assert [r["id"] for r in whole["docs/01-requirements/03-system/nonfunctional-requirements.yaml"]["items"]] == ["NF-01"]   # 書かなければ共通
    one = SS.view(srcs, "SS-01")
    assert [r["id"] for r in one[fr]["items"]] == ["FN-001", "FN-003"]   # 複数に属する行は属する全部の版に載る
    assert [r["id"] for r in SS.view(srcs, "SS-03")[fr]["items"]] == ["FN-003"]
    assert one[fr]["items"][1]["subsystem"] == "受注・マスタ"   # 人が読む面には名前で出す
    assert [q["id"] for q in one["docs/01-requirements/shared/inquiries.yaml"]["items"]] == ["INQ-001"]   # その版の行を止める問合せだけ
    assert one["docs/01-requirements/03-system/nonfunctional-requirements.yaml"]["items"] == []
    assert {r["id"] for r in one[SS.NAMES_KEY]["items"]} >= {"FN-002", "FN-004"}   # 落とした行も名前で引ける
    c = SS.counts(srcs)
    assert c["SS-01"] == {"機能": 1, "データ": 1, "画面": 1} and c["共通"]["非機能"] == 1 and not c["未割り当て"]


def test_定義が無ければ目録はそのまま_あれば全体の版と別の版に分ける(tmp_path):
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    root = make(tmp_path, arch=ARCH.split("subsystems:")[0] + "items: [{id: AR-01, layer: アプリ}]\n", fr=FR)
    srcs = SS.load(root)
    parts, _ = render.assign(catalog, srcs)
    assert SS.expand(catalog, parts, srcs)[2] == {}
    srcs = SS.load(make(tmp_path / "b"))
    parts, _ = render.assign(catalog, srcs)
    cat, parts2, views = SS.expand(catalog, parts, srcs)
    ids = [d["id"] for d in cat["documents"]]
    assert ids[ids.index("DOC-R02"):ids.index("DOC-R02") + 4] == ["DOC-R02", "DOC-R02-SS01", "DOC-R02-SS02", "DOC-R02-SS03"]
    whole = cat["documents"][ids.index("DOC-R02")]
    assert whole["parts"][0]["part"] == "0" and whole["name"] == "システム要件定義書（全体）"
    sub = cat["documents"][ids.index("DOC-R02-SS01")]
    see = {p["part"] for p in sub["parts"] if p.get("see_only")}
    assert see == {"1", "1.1", "4", "5", "6"} and sub["file_name"] == "システム要件定義書_受注" and sub["split_of"] == "DOC-R02"
    assert all("全体の版" in p["split_note"] for p in sub["parts"])
    assert next(p for p in sub["parts"] if p["part"] == "7")["figures"] == []   # 全体でしか意味の無い図は出さない
    assert set(views) == {"DOC-R02", "DOC-R02-SS01", "DOC-R02-SS02", "DOC-R02-SS03"}


def test_割り当ての案は業務から引き_ログインの画面に載る機能は共通_原本に1行ずつ書く(tmp_path):
    root = make(tmp_path, fr=FR)
    plan = {x["id"]: x for x in SS.suggest(root)}
    assert plan["FN-001"]["proposal"] == ["SS-01"] and plan["FN-002"]["proposal"] == ["SS-02"]
    assert plan["FN-003"]["proposal"] == ["SS-01", "SS-03"]   # 業務が 2 つのサブシステムにまたがる
    assert plan["FN-004"]["proposal"] == ["共通"]              # 全体の業務・ログインの画面に載る
    assert plan["SC-03"]["proposal"] == ["共通"] and plan["SC-02"]["proposal"] == ["SS-02"]
    done, why = SS.apply(root, list(plan.values()))
    assert why == [] and len(done) == 7
    text = (root / "docs/01-requirements/03-system/functional-requirements.yaml").read_text(encoding="utf-8")
    assert "  - id: FN-001\n    subsystem: SS-01\n    name: 受注登録" in text   # 行の形を保って id の直後に足す
    assert "{id: FN-004, subsystem: 共通, name: ログイン" in text                 # 1 行の {…} の形はその中に足す
    assert "subsystem: [SS-01, SS-03]" in text
    # いま割り当てのある行は書き換えない
    again = SS.suggest(root)
    assert all(x["now"] for x in again) and SS.apply(root, again) == ([], [])


def test_spec_check_の_H_割り当て漏れ_知らない先_定義の形_フェーズゲートではエラー(tmp_path):
    fr = assigned(FR).replace("  - id: FN-002\n    subsystem: SS-02\n", "  - id: FN-002\n").replace("{id: SC-02, subsystem: SS-02,", "{id: SC-02, subsystem: SS-09,")
    root = make(tmp_path, fr=fr)
    rep = spec_check.run(root, None, False)
    h = [i for i in rep.items if i["code"].startswith("H")]
    assert {(i["level"], i["code"]) for i in h} == {("warn", "H1"), ("warn", "H2")}, h
    assert any("FN-002" in i["msg"] for i in h if i["code"] == "H1") and any("SS-09" in i["msg"] for i in h if i["code"] == "H2")
    rep = spec_check.run(root, "req", False)
    assert {i["code"] for i in rep.errors if i["code"].startswith("H")} == {"H1", "H2"}
    # 定義の形: ID の形・重複はいつもエラー、知らない業務・つながりの先は警告
    bad = ARCH.replace("id: SS-03", "id: SS-01").replace("processes: [BP-02]", "processes: [BP-77]").replace("to: SS-02", "to: SS-08")
    rep = spec_check.run(make(tmp_path / "b", arch=bad), None, False)
    assert any(i["code"] == "H3" and "2 回" in i["msg"] for i in rep.errors)
    assert {i["msg"].split(" ")[-1] for i in rep.warnings if i["code"] == "H3"} and \
        any("BP-77" in i["msg"] for i in rep.warnings if i["code"] == "H3") and any("SS-08" in i["msg"] for i in rep.warnings if i["code"] == "H3")
    # 定義が無いのに subsystem を書いた行
    rep = spec_check.run(make(tmp_path / "c", arch=ARCH.split("subsystems:")[0] + "items: [{id: AR-01, layer: アプリ}]\n"), None, False)
    assert any(i["code"] == "H2" and "定義" in i["msg"] for i in rep.warnings)
    # 割り当てが全部あれば H は出ない
    assert not [i for i in spec_check.run(make(tmp_path / "d"), "req", False).items if i["code"].startswith("H")]


def test_render_は全体の版とサブシステム別の版の_HTML_Excel_を作り_成果物一覧に並べる(tmp_path):
    root = make(tmp_path)
    out = root / "deliverables"
    res = render.render(root, out, office_fit="off")
    assert res["errors"] == [], res["errors"]
    docs = dict(res["documents"])
    for did in ("DOC-R02", "DOC-R02-SS01", "DOC-R02-SS02", "DOC-R02-SS03"):
        assert any(f.endswith(".html") for f in docs[did]) and any(f.endswith(".xlsx") for f in docs[did]), (did, docs.get(did))
    whole = (out / "20-要件定義/DOC-R02_システム要件定義書/DOC-R02_システム要件定義書_全体.html").read_text(encoding="utf-8")
    assert "サブシステムの構成" in whole and 'id="fig-subsystems"' in whole
    assert 'href="DOC-R02-SS01_システム要件定義書_受注.html"' in whole
    assert "id-FN-004" in whole and 'id="id-FN-001"' not in whole   # 全体の版は共通の行だけ
    ss1 = (out / "20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS01_システム要件定義書_受注.html").read_text(encoding="utf-8")
    assert 'id="id-FN-001"' in ss1 and 'id="id-FN-003"' in ss1 and 'id="id-FN-002"' not in ss1
    assert "この章は全サブシステムに共通" in ss1 and "<dt>subsystem</dt>" not in ss1
    # 文書の作り（この文書について・位置づけ・改版履歴・目次の番号）が分けた版にも付く
    assert 'id="about"' in ss1 and "サブシステム「受注」（受注登録まで）" in ss1 and "持ち主は受注のチーム" in ss1
    assert 'id="position"' in ss1 and "システム要件定義書（全体）" in ss1.split('id="position"')[1].split("</h2>", 2)[1]
    assert "改版履歴" in ss1 and '<span class="no">0.</span>サブシステムの構成' in whole and '<span class="no">0-1</span>サブシステムの一覧とやり取り' in whole
    assert "DOC-R02-SS01" not in re.sub(r"<[^>]+>", "", ss1.split('id="about"')[1].split("</p>")[0])   # 説明の文に ID を並べない
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert all(x in idx for x in ("DOC-R02-SS01", "DOC-R02-SS02", "DOC-R02-SS03"))
    from openpyxl import load_workbook
    wb = load_workbook(out / "20-要件定義/DOC-R02_システム要件定義書/DOC-R02_システム要件定義書_全体.xlsx")
    assert wb.sheetnames[0] == "サブシステム" and wb["サブシステム"]["A2"].value == "受注"
    wb1 = load_workbook(out / "20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS01_システム要件定義書_受注.xlsx")
    assert "サブシステム" not in wb1.sheetnames and {c.value for c in wb1["機能要件"]["K"][1:3]} == {"FN-001", "FN-003"}
    assert any("改版履歴" in n for n in wb1.sheetnames), wb1.sheetnames
    assert render.check(root, out) == []


def test_スライドは版ごとに作り_崩れ0_全体の版を参照する章の枚を除く(tmp_path):
    import render_slides as rs
    from pptx import Presentation
    root = make(tmp_path, word=False)
    out = root / "deliverables"
    res = render.render(root, out, office_fit="off")
    assert not [e for e in res["errors"] if "DOC-R02" in e], res["errors"]
    for did in ("DOC-R02", "DOC-R02-SS01"):
        assert res["slide_results"][did]["issues"] == [], res["slide_results"][did]["issues"]
    texts = lambda p: [" ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame) for s in Presentation(str(p)).slides]
    whole = texts(next(out.rglob("DOC-R02_*.pptx")))
    assert any("サブシステムの構成とやり取り" in t for t in whole) and any("サブシステム 3 個と共通の部分" in t for t in whole)
    sub = texts(next(out.rglob("DOC-R02-SS01_*.pptx")))
    assert any("受注の範囲" in t for t in sub) and any("共通の部分は全体の版を見る" in t for t in sub)
    for t_ in ("この文書について", "この文書の位置づけ", "改版履歴"):
        assert any(t_ in t for t in sub[:6]), t_   # 表紙の後ろの枚（分けた版にも付く）
    pos = next(t for t in sub[:6] if "この文書の位置づけ" in t).replace("\x0b", "")
    assert "太い枠は、この文書（サブシステム別の版）を含める「システム要件定義書 全体」の箱。" in pos   # 関連の図: 全体の版の箱に含める
    assert any("0. このサブシステムの範囲" in t and "1. 機能要件" in t for t in sub)   # 前に足す章は 0（後ろの章は分けない版と同じ番号）
    assert not any("技術スタックの案" in t and "件" in t for t in sub)   # 全体の版を参照する章の枚は出さない
    assert render.check(root, out) == []
    # 割り当てを変えると、その版のスライドは古い
    p = root / "docs/01-requirements/03-system/functional-requirements.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("subsystem: [SS-01, SS-03]", "subsystem: SS-03"), encoding="utf-8")
    assert any(d.startswith("古い: 20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS01_") for d in render.check(root, out))
    assert rs.VIEW is None   # 絞る関数は作った後に外す（次の文書に持ち越さない）


def test_図の矢印は長い線ほど上の段と外側の口を使う():
    lay = SS.link_layout(["A", "B", "C"], [{"from": "A", "to": "B"}, {"from": "C", "to": "A"}, {"from": "C", "to": "B"}])
    by = {(e["link"]["from"], e["link"]["to"]): e for e in lay}
    assert by[("C", "A")]["level"] == 0   # いちばん長い線がいちばん上
    # A の口: C から来る（右へ行く・長い）線は外側（右端）、B へ行く線は内側
    assert by[("C", "A")]["to_port"][0] > by[("A", "B")]["from_port"][0]
    assert [e["no"] for e in lay] == [1, 2, 3]   # 番号は定義の順（表の番号と同じ）
