"""人が読む面（HTML の本文・Excel のセル）に原本の YAML と人の ID（SH-NN）を出さないこと、文の列に ID を出さないこと。

オーナー指示（2026-12-19）:
- 「yaml を参照とか出典にしている記載は不要」→ 原本の YAML の場所は社内向けの _trace.html にだけ出す
- 「誰とかを ID 管理しないで。開発側の PM とかちゃんと見えるように」→ 人は呼び名で出す（tools/people.py）
- 「機能要件の説明や業務フローの説明に ID の記載が目立ち視認性が悪い。表は横長でもよい。説明の枠が縦長で見づらい」
  → 文の列の ID は日本語に言い換え（people.Names.prose）、文の列は横に広く取り、列の多い表でも列のまま出す
"""
import html as H
import re

from openpyxl import load_workbook

import render
import render_forms
from test_render import make

YAML_OR_SH = re.compile(r"\.ya?ml\b|\bSH-\d{2,3}\b")
ID_FORM = re.compile(r"\b[A-Z]{1,4}-\d{1,4}\b")

FILES = {
    "docs/01-requirements/02-business/stakeholders.yaml": """
        meta:
          title: ステークホルダー一覧
          renders_to: [{doc: DOC-R01, part: "1"}]
        items:
          - {id: SH-01, role: 営業事務, name: 受注の担当}
          - {id: SH-16, role: 開発側の PM, name: PM}
    """,
    "docs/01-requirements/03-system/functional-requirements.yaml": """
        meta:
          title: 機能要件
          renders_to: [{doc: DOC-R02, part: "2"}]
        items:
          - id: FN-001
            name: 受注の登録
            br: [BR-001]
            description: 営業事務（SH-01）が受注を登録する。与信は FN-002 で確かめる（INQ-003 で確かめる）。原本は plan.yaml を参照
            rules: 締めは月末。FN-002 の結果が NG なら保留にする
            exceptions: 与信の限度を超えたら SH-16 に知らせる
            inputs: [医療機関]
            outputs: [受注]
            roles: [SH-01]
            inquiry: [INQ-003]
            source: {file: samples/rfp/rfp.md, at: "§2.1"}
          - id: FN-002
            name: 与信の確認
            description: 受注の金額と与信の限度を比べる
            rules: 限度は取引先ごと
            exceptions: 限度が未登録なら止める
            inputs: [受注]
            outputs: [判定]
            roles: [SH-16]
    """,
    "docs/01-requirements/shared/inquiries.yaml": """
        meta:
          title: 問合せ一覧
          renders_to: [{doc: DOC-P11, part: "1"}, {doc: DOC-R02, part: "7"}]
        items:
          - {id: INQ-003, question: FN-001 の与信の確かめ方は？ SH-16 が決める, status: 下書き, blocks: [FN-001]}
    """,
}


def visible(html: str) -> str:
    """本文に見える文字（script・style・コードの見本・属性を除く）。"""
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?is)<code>.*?</code>", " ", html)
    return H.unescape(re.sub(r"<[^>]+>", " ", html))


def built(tmp_path):
    root = make(tmp_path, FILES)
    out = tmp_path / "out"
    res = render.render(root, out, today="2026-12-19")
    return root, out, res


def test_HTML_の本文と_Excel_のセルに_YAML_と人の_ID_が出ない(tmp_path):
    _, out, _ = built(tmp_path)
    pages = [p for p in out.rglob("*.html") if p.name != "_trace.html"]
    assert pages
    for p in pages:
        hits = YAML_OR_SH.findall(visible(p.read_text(encoding="utf-8")))
        assert not hits, (p.name, hits)
    for p in out.rglob("*.xlsx"):
        wb = load_workbook(p)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str):
                        assert not YAML_OR_SH.search(c.value), (p.name, ws.title, c.coordinate, c.value)
    # 社内向けの対応表には原本の YAML がある（成果物一覧からは張らない）
    trace = (out / "_trace.html").read_text(encoding="utf-8")
    assert "functional-requirements.yaml" in trace
    assert "_trace.html" not in (out / "index.html").read_text(encoding="utf-8")


def test_人は呼び名で出す_ID_の列も文の中も(tmp_path):
    _, out, _ = built(tmp_path)
    r02 = next(out.rglob("DOC-R02_*.html")).read_text(encoding="utf-8")
    t = visible(r02)
    assert "営業事務" in t and "開発側の PM" in t
    r01 = next(out.rglob("DOC-R01_*.html")).read_text(encoding="utf-8")
    assert '<td class="c-id c-person" id="id-SH-16">開発側の PM</td>' in r01 or "開発側の PM</td>" in r01
    assert ">役割</th>" in r01


def test_文の列に_ID_が出ない_名前に言い換え参照だけの_ID_は消す(tmp_path):
    _, out, _ = built(tmp_path)
    r02 = next(out.rglob("DOC-R02_*.html")).read_text(encoding="utf-8")
    # 機能要件の表の説明の列は「処理概要」（業務単位の表。2026-12-20 オーナー指摘の言い方）
    cells = re.findall(r'<td class="c-(?:text|mid|long)[^"]*" data-label="(?:説明|処理概要|決まり|例外)">(.*?)</td>', r02, re.S)
    assert cells, "説明・規則・例外の列が表に無い"
    for c in cells:
        assert not ID_FORM.search(visible(c)), visible(c)
    t = visible(r02)
    assert "与信の確認" in t                                   # FN-002 は名前に
    # 問合せ一覧の Excel の問いの文も同じ
    ws = load_workbook(next(out.rglob("DOC-P11_*.xlsx"))).active
    q = [c.value for c in ws[2] if isinstance(c.value, str) and "与信" in c.value]
    assert q and not ID_FORM.search(q[0]), q


def test_文の列は横に広く_列の多い表でも列のまま出す(tmp_path):
    _, out, _ = built(tmp_path)
    r02 = next(out.rglob("DOC-R02_*.html")).read_text(encoding="utf-8")
    table = r02[r02.index("</span>機能要件</h3>"):]
    table = table[:table.index("</table>")]
    heads = re.findall(r'<th class="([^"]*)" scope="col">([^<]*)</th>', table)
    classes = {label: cls for cls, label in heads}
    labels = [label for _, label in heads]
    for want in ("処理概要", "決まり", "例外"):   # 行の下に回さず、列として横に並ぶ（説明の列は業務単位の表で「処理概要」）
        assert want in labels, (want, labels)
    assert any("w-desc" in c for c in classes.values()) and any("w-rule" in c for c in classes.values())
    css = (out / "assets/doc.css").read_text(encoding="utf-8")
    assert "td.w-desc,th.w-desc{min-width:28em}" in css and "td.w-rule,th.w-rule{min-width:22em}" in css


def test_human_は_YAML_の名前と置き場所を消し_公的な出典はそのまま():
    render_forms.YAML_TITLES.setdefault("risks.yaml", "課題・リスク管理表")
    assert render_forms.human("課題とリスクの管理 risks.yaml") == "課題とリスクの管理「課題・リスク管理表」"
    assert render_forms.human("自前の様式（templates/slides/）") == "自前の様式"
    assert render_forms.human("原本は docs/x/unknown.yaml を参照") == "原本は"
    note = "デジタル庁（https://www.digital.go.jp/resources/standard_guidelines 、PDL1.0）を加工して作成した。"
    assert render_forms.human(note) == note
    assert render_forms.source_text({"file": "samples/rfp/rfp.md", "at": "§2.1"}) == "RFP §2.1"
    assert render_forms.source_text({"file": "docs/a/plan.yaml", "at": "schedule"}) == ""
