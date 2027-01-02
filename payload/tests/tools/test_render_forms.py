"""様式（Word・Excel のファイル）への流し込み: 公的な様式（templates/public/）と、案件が docs/templates/ に置いた任意の様式。"""
import pathlib
import re
import shutil
import textwrap

import render
import render_forms
import spec_check
import yaml
from docx import Document
from openpyxl import Workbook, load_workbook

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"
LISTS = pathlib.Path(__file__).with_name("fixtures") / "lists.yaml"   # 配る既定の一覧の写し。案件の docs/lists.yaml は読まない


def one(out: pathlib.Path, doc_id: str, ext: str) -> pathlib.Path:
    """{工程のフォルダ}/{成果物 ID}_{名前}.{拡張子} の 1 つ。"""
    hits = sorted(out.rglob(f"{doc_id}_*.{ext}"))
    assert len(hits) == 1, (doc_id, ext, sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()))
    return hits[0]

FILES = {
    "docs/01-requirements/03-system/nonfunctional-requirements.yaml": """
        items:
          - {id: NF-01, category: 可用性, requirement: 利用時間, target: 平日 7 時〜22 時, measure: 月ごと, grade: {id: A.1.1.1, level: 2}}
          - {id: NF-02, category: 性能・拡張性, requirement: 受注登録の応答, target: 3 秒以内, measure: 95 パーセンタイル}
    """,
    "docs/01-requirements/03-system/functional-requirements.yaml": """
        items:
          - {id: FN-001, name: 受注登録, kind: 機能, br: [BR-001]}
          - {id: FN-002, name: 受注の画面, kind: 画面, br: [BR-001]}
    """,
    "docs/01-requirements/04-plan/risks.yaml": """
        items:
          - {id: RK-01, kind: リスク, text: 与信の扱いが決まらない, impact: 中, likelihood: 高, response: 先に確かめる, owner: SH-01, due: TBD}
          - {id: RK-02, kind: 課題, text: 締め日が決まっていない, impact: 高, likelihood: 中, response: 問い合わせる, owner: SH-01, due: TBD}
    """,
    "docs/01-requirements/04-plan/plan.yaml": """
        schedule:
          - {wbs: "1", task: 要件定義, start: "2027-01-10", end: "2027-03-31"}
          - {wbs: "1.1", task: 業務フローの確認, start: "2027-01-10", end: "2027-01-31", by: SH-01}
        deliverables:
          - {what: 要件定義書, wbs: "1"}
    """,
}


def make(tmp: pathlib.Path, files: dict[str, str] = FILES, catalog: str | None = None) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, customer: 発注元 A, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text(catalog or CATALOG.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "docs/lists.yaml").write_text(LISTS.read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


def texts(path: pathlib.Path) -> str:
    return render_forms.text_of_file(path)


# ---------------------------------------------------------------- 公的な様式
def test_公的な様式に流し込み_原本の無い節は未記入と出典を書く(tmp_path):
    root = make(tmp_path)
    res = render.render(root, root / "out", today="2026-12-19")
    assert res["warnings"] == []
    t = texts(one(root / "out", "DOC-R00-DS", "docx"))
    assert "FN-001" in t and "受注登録" in t                          # 2.1.1 機能一覧（kind: 機能）
    assert "未記入（本案件に対応する項目が無い）" in t
    assert "未記入（行政機関向けの節。民間の案件のため対象外の見込み・未確認）" in t
    assert "デジタル庁" in t and "加工" in t                             # 出典と加工した旨（PDL1.0）
    assert "XXXシステムの更改に係る" not in t and "試しの案件" in t        # 表紙を差し替えた
    doc = Document(str(one(root / "out", "DOC-R00-DS", "docx")))
    assert doc.core_properties.author == render_forms.GENERATOR
    assert not [p for p in doc.part.package.iter_parts() if "comments" in str(p.partname)]   # 様式の説明のコメントは消した


def test_非機能要求グレードの活用シートは_grade_の項番の行に入れ_無いものは別のシート(tmp_path):
    root = make(tmp_path)
    res = render.render(root, root / "out", today="2026-12-19")
    assert res["forms"]["DOC-R11-IPA"]["rows"] == 1 and res["forms"]["DOC-R11-IPA"]["no_grade"] == 1
    wb = load_workbook(one(root / "out", "DOC-R11-IPA", "xlsx"))
    ws = wb["非機能要求グレード活用シート"]
    row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value == "A.1.1.1")
    assert ws.cell(row=row, column=26).value == "2" and "NF-01" in ws.cell(row=row, column=28).value
    assert ws.cell(row=2, column=26).value == "選択レベル"
    assert [c.value for c in wb["グレードに対応していない NF"]["A"]][1:] == ["NF-02"]
    assert "表紙・使用条件" in wb.sheetnames and "出典と生成" in wb.sheetnames   # IPA の使用条件を添付したまま


def test_課題管理簿とリスク管理簿とWBSは様式の見出しの列に入れる(tmp_path):
    root = make(tmp_path)
    render.render(root, root / "out", today="2026-12-19")
    ws = load_workbook(one(root / "out", "DOC-P12-DS", "xlsx"))["課題管理簿①"]
    assert [ws.cell(row=10, column=c).value for c in (1, 2, 5)] == ["2. リスク", "RK-01", "与信の扱いが決まらない"]
    assert ws.cell(row=11, column=1).value == "1. 問題"
    ws = load_workbook(one(root / "out", "DOC-P12-DS", "xlsx"))["課題対応状況一覧表"]
    assert ws["D9"].value == "先に確かめる"                                 # 「対策/ID」ではなく「対策」の列
    ws = load_workbook(one(root / "out", "DOC-P13-DS", "xlsx"))["リスク管理簿"]
    assert ws["A9"].value == "RK-01" and ws["A10"].value is None           # リスクだけ
    ws = load_workbook(one(root / "out", "DOC-P02-DS", "xlsx"))["WBS"]
    assert (ws["A7"].value, ws["B7"].value, ws["C8"].value, ws["D8"].value, ws["I8"].value) == ("1", "要件定義", "1.1", "業務フローの確認", "SH-01")
    assert ws["Z7"].value == "要件定義書"


def test_毎回同じバイト列になり_check_は原本の変化を見つける(tmp_path):
    root = make(tmp_path)
    out = root / "deliverables"
    render.render(root, out)
    first = {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    render.render(root, out)
    assert {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()} == first
    assert render.check(root, out) == []
    p = root / "docs/01-requirements/04-plan/risks.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("与信の扱いが決まらない", "与信の限度が決まらない"), encoding="utf-8")
    diffs = render.check(root, out)
    assert any(x.startswith("中身が違う: 10-PJ管理/DOC-P12-DS_課題管理簿/DOC-P12-DS_課題管理簿") for x in diffs)
    assert any(x.startswith("中身が違う: 10-PJ管理/DOC-P13-DS_リスク管理簿/DOC-P13-DS_リスク管理簿") for x in diffs)


def test_公的な様式の文書は補足資料のフォルダに出し_成果物一覧と関連の図には出さず_古い置き場所は消す(tmp_path):
    """オーナー指摘 99: 作る仕組みは残し、deliverables/00-共通/補足資料/ に入れる。成果物一覧・関連の図・位置づけの図には出さない。
    例外: 実際に使う台帳（課題管理簿 DOC-P12-DS・リスク管理簿 DOC-P13-DS）は -DS でも補足資料にしない（目録に supplement を付けない）。"""
    root = make(tmp_path)
    out = root / "out"
    render.render(root, out)
    made = next(p for p in out.rglob("DOC-P02-DS_*.xlsx"))
    old = out / "10-PJ管理/DOC-P02-DS_WBS" / made.name   # 前の置き場所に残った生成物（道具が作った本物の写し）
    old.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(made, old)
    render.render(root, out)
    ds = sorted(p.relative_to(out).as_posix() for p in out.rglob("DOC-*-DS*") if p.is_file())
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    sup = {d["id"] for d in cat["documents"] if d.get("supplement")}
    assert sup >= {"DOC-R00-DS", "DOC-P01-DS", "DOC-P02-DS"} and not sup & {"DOC-P12-DS", "DOC-P13-DS"}
    doc_id = lambda x: next(t for t in x.split("/") if t.startswith("DOC-")).split("_")[0]   # 補足資料は 00-共通/補足資料/ の下で 1 段深い
    assert ds and all(x.startswith(render.DP.SUPPLEMENT + "/") == (doc_id(x) in sup) for x in ds), ds
    assert any(x.startswith("10-PJ管理/DOC-P12-DS_") for x in ds) and any(x.startswith("10-PJ管理/DOC-P13-DS_") for x in ds)
    assert not old.exists()
    index = re.sub(r'(?s)<details class="legend-box">.*?</details>', "", (out / "index.html").read_text(encoding="utf-8"))   # 凡例の ID の例は除く
    assert "DOC-P01" in index and "DOC-P02-DS" not in index and "DOC-R00-DS" not in index
    assert "DOC-P12-DS" in index and "DOC-P13-DS" in index   # 実際に使う台帳は一覧に出す
    assert not sup & set(render.MAP["docs"]) and {"DOC-P12-DS", "DOC-P13-DS"} <= set(render.MAP["docs"])
    assert render.check(root, out) == []
    old.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(made, old)
    assert any("古い" in x and "10-PJ管理/DOC-P02-DS_WBS" in x for x in render.check(root, out))
    # 同じ場所・同じ名前でも、道具が作ったと分からない物は消さず、名前を知らせる（tools/made_files.py）
    old.write_bytes(b"old")
    rel, kept = old.relative_to(out).as_posix(), []
    assert render.check(root, out, kept) == [] and kept == [rel]
    res = render.render(root, out)
    assert old.read_bytes() == b"old" and res["kept"] == [rel]
    assert any(x.endswith(rel) for x in render.kept_lines(root, out, res["kept"]))


# ---------------------------------------------------------------- 案件の様式（docs/templates/）
def custom_forms(root: pathlib.Path) -> None:
    d = root / "docs/templates"
    d.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_paragraph("〇〇株式会社 様")
    hp = doc.sections[0].header.paragraphs[0]
    for t in ("機能仕様書", "（", "案）"):                  # 置き換える文字が run をまたぐ
        hp.add_run(t)
    doc.add_heading("概要", level=1)
    doc.add_paragraph("（ここに概要を書く）")
    doc.add_heading("機能", level=1)
    doc.add_heading("機能の一覧", level=2)
    doc.add_paragraph("（例: 受注を登録する）")
    doc.add_heading("画面", level=1)
    doc.add_heading("機能の一覧", level=2)                 # 同じ文字列の見出しが 2 つ → 「親/子」で指す
    doc.save(str(d / "customer-spec.docx"))
    wb = Workbook()
    ws = wb.active
    ws.title = "課題一覧"
    ws["A1"] = "課題一覧（発注元の様式）"
    for c, v in zip("ABCD", ("番号", "内容", "担当者", "対応")):
        ws[f"{c}3"] = v
    ws["A4"], ws["B4"] = "例", "（記入例）"
    wb.save(str(d / "customer-issues.xlsx"))
    (d / "templates.yaml").write_text(textwrap.dedent("""
        documents:
          - id: DOC-R03-C1
            name: 機能仕様書（発注元の様式）
            stage: 要件定義
            formats: [docx]
            form:
              file: docs/templates/customer-spec.docx
              kind: docx
              top: 1
              depth: 2
              replace: [{match: 〇〇株式会社, text: "{customer} 様"}, {find: （案）, text: "（{version}）"}]
              source_note: 発注元の様式に流し込んだ
            parts:
              - {part: "2.1", name: 機能の一覧, heading: 機能/機能の一覧, expects: [docs/01-requirements/03-system/functional-requirements.yaml], key: items, where: {kind: 機能}}
              - {part: "3.1", name: 画面の一覧, heading: 画面/機能の一覧, expects: [docs/01-requirements/03-system/functional-requirements.yaml], key: items, where: {kind: 画面}}
              - {part: "9", name: 無い章, heading: 運用, expects: [docs/01-requirements/03-system/functional-requirements.yaml]}
          - id: DOC-P12-DS
            name: 課題一覧（発注元の様式）
            form:
              file: docs/templates/customer-issues.xlsx
              kind: xlsx
              sheets:
                - {sheet: 課題一覧, part: "1", header_row: 3, key: items, columns: {番号: id, 内容: text, 担当者: owner, 対応: response, 期限: due}}
                - {sheet: 無いシート, part: "1", header_row: 1, columns: {A: id}}
    """), encoding="utf-8")


def test_docs_templates_に置いた任意の様式に流し込める(tmp_path):
    root = make(tmp_path)
    custom_forms(root)
    res = render.render(root, root / "out", today="2026-12-19")
    t = texts(one(root / "out", "DOC-R03-C1", "docx"))
    assert "発注元 A 様" in t and "〇〇株式会社" not in t
    assert Document(str(one(root / "out", "DOC-R03-C1", "docx"))).sections[0].header.paragraphs[0].text.startswith("機能仕様書（v1案（承認前）")
    assert "（例: 受注を登録する）" not in t                                # 様式の例文は消す
    i1, i2 = t.index("FN-001"), t.index("FN-002")
    assert t.index("機能の一覧") < i1 < i2                                    # 機能/機能の一覧 → FN-001、画面/機能の一覧 → FN-002
    assert "未記入（本案件に対応する項目が無い）" in t                    # 概要
    ws = load_workbook(one(root / "out", "DOC-P12-DS", "xlsx"))["課題一覧"]                # 同じ id は案件の様式が勝つ
    assert [ws.cell(row=4, column=c).value for c in range(1, 5)] == ["RK-01", "与信の扱いが決まらない", "SH-01", "先に確かめる"]
    assert ws["A6"].value is None
    # 見つからない見出し・シート・列は飛ばさず警告にする
    w = "\n".join(res["warnings"])
    assert "DOC-R03-C1: 章 9（無い章）: 見出し「運用」が様式に無い" in w
    assert "シート「無いシート」が様式に無い" in w and "列「期限」" in w


def test_spec_check_の_X1_は様式と対応表の食い違いを警告する(tmp_path):
    root = make(tmp_path)
    custom_forms(root)
    rep = spec_check.run(root, None, False)
    x1 = [i for i in rep.items if i["code"] == "X1"]
    assert x1 and all(i["level"] == "warn" and i["where"] == "docs/templates/templates.yaml" for i in x1)
    msgs = "\n".join(i["msg"] for i in x1)
    assert "見出し「運用」が様式に無い" in msgs and "シート「無いシート」" in msgs and "列「期限」" in msgs
    assert "DOC-R00-DS" not in msgs                                          # 公的な様式は対応表と合っている


def test_様式の照合は_同じ中身の様式を_1_回だけ読み_中身が変われば読み直す(tmp_path, monkeypatch):
    """様式は変わらないのに、原本を検査するたびに全部の様式を開いて見出しを数え直し、検査の時間の 9 割を使っていた。"""
    import docx
    import openpyxl
    root = make(tmp_path)
    custom_forms(root)
    tool_root = pathlib.Path(render_forms.__file__).resolve().parents[1]
    first = render_forms.validate(root, tool_root)
    opened = []
    for module, name in ((docx, "Document"), (openpyxl, "load_workbook")):
        real = getattr(module, name)
        monkeypatch.setattr(module, name, lambda *a, _real=real, **k: opened.append(a) or _real(*a, **k))
    assert render_forms.validate(root, tool_root) == first and opened == []
    form = root / "docs/templates/customer-issues.xlsx"
    wb = load_workbook(form)
    opened.clear()
    wb.active.title = "名前を変えたシート"
    wb.save(form)
    again = render_forms.validate(root, tool_root)
    assert len(opened) == 1 and again != first and "名前を変えたシート" in str(again)


def test_見出しを数えるときに_体裁の一覧を段落ごとに探し直さない(monkeypatch):
    from docx import Document
    from docx.oxml.styles import CT_Styles
    doc = Document()
    for i in range(60):
        doc.add_heading(f"章 {i}", 1)
        doc.add_paragraph("本文")
    calls, real = [], CT_Styles.default_for
    monkeypatch.setattr(CT_Styles, "default_for", lambda self, kind: calls.append(1) or real(self, kind))
    heads = render_forms.headings(doc, {})
    assert [h["num"] for h in heads] == [str(i) for i in range(1, 61)] and len(calls) <= 2


def test_目録の重ね合わせ_同じ_id_は上書き_新しい_id_は足す(tmp_path):
    root = make(tmp_path)
    custom_forms(root)
    cat, notes = render_forms.load_catalog(root)
    ids = [d["id"] for d in cat["documents"]]
    assert notes == [] and ids.count("DOC-P12-DS") == 1 and "DOC-R03-C1" in ids
    issue = next(d for d in cat["documents"] if d["id"] == "DOC-P12-DS")
    assert issue["form"]["file"] == "docs/templates/customer-issues.xlsx" and issue["stage"] == "要件定義"
    base = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    assert len(cat["documents"]) == len(base["documents"]) + 1


def test_プロジェクト計画書テンプレートの_7_4_開発計画は_第5部の中身を流し込み_道具の名前を出さない(tmp_path):
    plan = FILES["docs/01-requirements/04-plan/plan.yaml"] + """
        master_schedule: {phases: [{id: PH-1, name: 要件定義}, {id: PH-2, name: 実装}]}
        development: {approach: {policy: 機能の単位で反復して作る}}
    """
    root = make(tmp_path, {**FILES, "docs/01-requirements/04-plan/plan.yaml": textwrap.dedent(plan)})
    res = render.render(root, root / "out", today="2026-12-19")
    assert res["warnings"] == []
    path = one(root / "out", "DOC-P01-DS", "docx")
    doc = Document(str(path))
    blocks = list(doc.element.body.iterchildren())
    text = ["".join(t.text or "" for t in el.iter() if t.tag.endswith("}t")) for el in blocks]
    for head, word in (("開発方針", "機能の単位で反復して作る"), ("工程定義", "要件定義"), ("標準化", "守る決まり")):
        i = next(i for i, el in enumerate(blocks) if text[i].strip() == head and el.xpath("./w:pPr/w:pStyle"))   # 目次でなく見出し
        body = " ".join(text[i + 1:i + 6])
        assert "未記入" not in text[i + 1] and word in body, (head, body[:200])
    props = doc.core_properties
    assert "ハーネス" not in texts(path) + props.author + props.last_modified_by + (props.comments or "")


def _label_parts(path: pathlib.Path) -> list[str]:
    """Office のファイルに埋まった、元の機関の機密ラベルの印。"""
    import zipfile
    with zipfile.ZipFile(path) as z:
        return [n for n in z.namelist()
                if n == "docMetadata/LabelInfo.xml" or n.endswith((".xml", ".rels")) and (b"MSIP_Label" in z.read(n) or b"LabelInfo" in z.read(n))]


def test_公的な様式の成果物は_元の機関の機密ラベルを持たず_足の_Confidential_は残す(tmp_path):
    """埋まったラベルは様式を配る機関の組織のもので、案件の成果物に付けたままにすると、その機関の区分として扱われる。"""
    import import_base
    root = make(tmp_path)
    assert render.render(root, root / "out", today="2026-12-19")["warnings"] == []
    made = sorted(p for p in (root / "out").rglob("*") if p.suffix in (".docx", ".xlsx"))
    assert {p.name.split("_")[0] for p in made} >= {"DOC-R00-DS", "DOC-P12-DS", "DOC-P13-DS"}
    assert {p.name: _label_parts(p) for p in made if _label_parts(p)} == {}
    for did in ("DOC-P12-DS", "DOC-P13-DS"):
        ws = load_workbook(one(root / "out", did, "xlsx")).worksheets[0]
        assert ws.oddFooter.left.text == "Confidential", did
    assert import_base.read_stamp(one(root / "out", "DOC-R00-DS", "docx"))   # 作った時の指紋は残る


def test_案件が置いた自前の様式の機密ラベルは_そのまま残す(tmp_path):
    """docs/templates/ の様式は案件（や発注元）の物なので、付いているラベルは変えない。"""
    import zipfile
    root = make(tmp_path)
    custom_forms(root)
    tpl = next(p for p in sorted((root / "docs/templates").rglob("*.docx")))
    with zipfile.ZipFile(tpl) as z:
        items = {i.filename: z.read(i.filename) for i in z.infolist()}
    items["docMetadata/LabelInfo.xml"] = b'<?xml version="1.0"?><clbl:labelList xmlns:clbl="http://schemas.microsoft.com/office/2020/mipLabelMetadata"/>'
    items["_rels/.rels"] = items["_rels/.rels"].replace(b"</Relationships>", (
        b'<Relationship Id="rId97" Type="http://schemas.microsoft.com/office/2020/02/relationships/classificationlabels" '
        b'Target="docMetadata/LabelInfo.xml"/></Relationships>'))
    with zipfile.ZipFile(tpl, "w") as z:
        for name, data in items.items():
            z.writestr(name, data)
    render.render(root, root / "out", today="2026-12-19")
    with zipfile.ZipFile(one(root / "out", "DOC-R03-C1", "docx")) as z:
        assert "docMetadata/LabelInfo.xml" in z.namelist()
