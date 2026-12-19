"""render が目録の様式（表紙・目次・章）に流し込み、全体図・Word・Excel・逆向きの目次を出すこと。"""
import pathlib
import textwrap

import render

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"


def make(tmp: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text(CATALOG.read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


FILES = {
    "docs/01-requirements/03-system/architecture.yaml": """
        meta:
          title: アーキテクチャ全体図
          renders_to: [{doc: DOC-REQ-SYS, part: "4"}]
        diagram:
          layers:
            - {id: L1, name: 利用者, components: [{id: web, name: 社内の画面}]}
            - {id: L2, name: アプリ, components: [{id: api, name: API, tech: Python}]}
            - {id: L3, name: データ, components: [{id: db, name: DB, tech: PostgreSQL}]}
          flows:
            - {from: web, to: api, label: HTTPS}
            - {from: api, to: db}
        items:
          - {id: AR-01, layer: アプリ, choice: 1 つの Web のアプリ}
    """,
    # meta が無い → 目録の想定（expects）で入る
    "docs/01-requirements/03-system/functional-requirements.yaml": """
        items:
          - {id: FN-001, name: 受注の登録, br: [BR-001], inputs: [医療機関]}
    """,
    # 2 つの文書にまたがる
    "docs/01-requirements/shared/inquiries.yaml": """
        meta:
          title: 問合せ一覧
          renders_to: [{doc: DOC-INQ, part: "1"}, {doc: DOC-REQ-SYS, part: "7"}]
        items:
          - {id: INQ-001, question: 締めは月末ですか？, status: 下書き, blocks: [FN-001]}
    """,
}


def test_章立てで流し込み_全体図と_Word_と_Excel_と逆向きの目次を出す(tmp_path):
    root = make(tmp_path, FILES)
    out = tmp_path / "out"
    res = render.render(root, out, today="2026-12-19")
    sys_html = (out / "DOC-REQ-SYS.html").read_text(encoding="utf-8")
    # 表紙・目次・章の順
    assert "試しの案件" in sys_html and "作業中" in sys_html
    heads = [f'<h2 id="p{i}">' for i in range(1, 8)]
    assert all(h in sys_html for h in heads)
    assert [sys_html.index(h) for h in heads] == sorted(sys_html.index(h) for h in heads)
    # 全体図（SVG・aria-label・流れ）
    assert sys_html.count("<svg") == 1 and 'role="img"' in sys_html and "aria-label=" in sys_html
    assert sys_html.count("<line ") == 2 and "HTTPS" in sys_html and "max-width" in sys_html
    # 項目名は日本語の見出し
    assert "<th>名前</th>" in sys_html and "<th>業務要件</th>" in sys_html
    # meta なしは目録の想定で入り、その旨を出す
    assert "functional-requirements.yaml（meta なし" in sys_html
    assert res["no_meta"] == ["docs/01-requirements/03-system/functional-requirements.yaml"]
    # 元が無い章
    assert "元になる YAML がまだ無い" in sys_html
    # 問合せは 2 つの文書に入る
    assert "締めは月末ですか" in sys_html and (out / "DOC-INQ.xlsx").exists()
    # Word
    from docx import Document
    d = Document(out / "DOC-REQ-SYS.docx")
    texts = [p.text for p in d.paragraphs]
    assert "4. アーキテクチャ全体図" in texts and "7. 未決と問合せ" in texts
    # 逆向きの目次
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert "逆向きの目次" in idx and "docs/01-requirements/shared/inquiries.yaml" in idx
    assert res["orphans"] == []


def test_meta_の無い_YAML_の全体図は層ごとに並べるだけ(tmp_path):
    root = make(tmp_path, {"docs/01-requirements/03-system/architecture.yaml": """
        items:
          - {id: AR-01, layer: アプリ, choice: "案: 1 つの Web のアプリ"}
          - {id: AR-02, layer: DB, choice: PostgreSQL}
    """})
    render.render(root, tmp_path / "out", today="2026-12-19")
    html = (tmp_path / "out/DOC-REQ-SYS.html").read_text(encoding="utf-8")
    assert html.count("<svg") == 1 and "<line " not in html and "流れは描いていない" in html


def test_入れ子の表は行の下に小さな表で出す(tmp_path):
    root = make(tmp_path, {
        "docs/01-requirements/02-business/business-requirements.yaml": """
            meta:
              title: 業務要件
              renders_to: [{doc: DOC-REQ-BIZ, part: "3"}]
            processes:
              - id: BP-05
                name: 請求
                transitions:
                  - {from: 作成, to: 確定, by: 営業事務}
                  - {from: 確定, to: 取消, by: 経理}
            items: []
        """,
    })
    render.render(root, root / "out", today="2026-12-19")
    html = next((root / "out").glob("DOC-REQ-BIZ*.html")).read_text(encoding="utf-8")
    assert 'class="sub"' in html and "BP-05 の状態の遷移" in html
    assert "<th>元</th>" in html and "<th>行き先</th>" in html
