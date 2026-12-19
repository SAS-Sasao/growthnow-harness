"""render が目録の様式（表紙・目次・章）に流し込み、図・表・Word・Excel・逆向きの目次を deliverables/ の工程のフォルダに出すこと。"""
import html as H
import pathlib
import re
import textwrap

import render
import yaml

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"


def one(out: pathlib.Path, doc_id: str, ext: str) -> pathlib.Path:
    """{工程のフォルダ}/{成果物 ID}_{名前}.{拡張子} の 1 つ。"""
    hits = sorted(out.rglob(f"{doc_id}_*.{ext}"))
    assert len(hits) == 1, (doc_id, ext, sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()))
    return hits[0]


def make(tmp: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text(CATALOG.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "docs/lists.yaml").write_text((CATALOG.parent / "lists.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


FILES = {
    "docs/01-requirements/03-system/architecture.yaml": """
        meta:
          title: アーキテクチャ全体図
          renders_to: [{doc: DOC-R02, part: "4"}]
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
          renders_to: [{doc: DOC-P11, part: "1"}, {doc: DOC-R02, part: "7"}]
        items:
          - {id: INQ-001, question: 締めは月末ですか？, status: 下書き, blocks: [FN-001]}
    """,
}


def test_章立てで流し込み_全体図と_Word_と_Excel_と逆向きの目次を出す(tmp_path):
    root = make(tmp_path, FILES)
    out = tmp_path / "out"
    res = render.render(root, out, today="2026-12-19")
    sys_html = one(out, "DOC-R02", "html").read_text(encoding="utf-8")
    # 表紙・目次・章の順
    assert "試しの案件" in sys_html and "作業中" in sys_html
    heads = [f'<h2 id="p{i}">' for i in range(1, 8)]
    assert all(h in sys_html for h in heads)
    assert [sys_html.index(h) for h in heads] == sorted(sys_html.index(h) for h in heads)
    # 章の図（目録の figures。アーキテクチャ全体図・外部 IF）は表の前。元の YAML が無い図は 1 行で理由
    assert sys_html.count('<figure class="fig"') >= 1 and 'role="img"' in sys_html and "aria-label=" in sys_html
    assert sys_html.index('<figure class="fig"') < sys_html.index("<h3>アーキテクチャ全体図</h3>")
    assert "fig-missing" in sys_html                                   # RFP の網羅（rfp-items.yaml が無い）
    # 項目名は日本語の見出し
    assert ">名前</th>" in sys_html and ">業務要件</th>" in sys_html
    # meta なしは目録の想定で入り、その旨を出す
    assert "functional-requirements.yaml</code>（meta が無いため" in sys_html
    assert res["no_meta"] == ["docs/01-requirements/03-system/functional-requirements.yaml"]
    # 元が無い章
    assert "元になる YAML がまだ無い" in sys_html
    # 問合せは 2 つの文書に入る
    assert "締めは月末ですか" in sys_html and one(out, "DOC-P11", "xlsx").exists()
    # Word
    from docx import Document
    d = Document(one(out, "DOC-R02", "docx"))
    texts = [p.text for p in d.paragraphs]
    assert "4. アーキテクチャ全体図" in texts and "7. 未決と問合せ" in texts
    # 逆向きの目次
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert "逆向きの目次" in idx and "docs/01-requirements/shared/inquiries.yaml" in idx
    assert res["orphans"] == []


def test_章に_figures_の無い目録では前の全体図を層ごとに並べる(tmp_path):
    root = make(tmp_path, {"docs/01-requirements/03-system/architecture.yaml": """
        items:
          - {id: AR-01, layer: アプリ, choice: "案: 1 つの Web のアプリ"}
          - {id: AR-02, layer: DB, choice: PostgreSQL}
    """})
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    for d in cat["documents"]:
        for p in d.get("parts") or []:
            p.pop("figures", None)
            p.pop("no_figure", None)
    (root / "docs/documents.yaml").write_text(yaml.safe_dump(cat, allow_unicode=True, sort_keys=False), encoding="utf-8")
    render.render(root, tmp_path / "out", today="2026-12-19")
    html = one(tmp_path / "out", "DOC-R02", "html").read_text(encoding="utf-8")
    assert html.count("<svg") == 1 and "<line " not in html and "流れは描いていない" in html


def test_入れ子の表は行の下に小さな表で出す(tmp_path):
    root = make(tmp_path, {
        "docs/01-requirements/02-business/business-requirements.yaml": """
            meta:
              title: 業務要件
              renders_to: [{doc: DOC-R01, part: "3"}]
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
    html = next((root / "out").rglob("DOC-R01*.html")).read_text(encoding="utf-8")
    assert 'class="sub"' in html and "BP-05 の状態の遷移" in html
    assert ">元</th>" in html and ">行き先</th>" in html


# ---------------------------------------------------------------- 置き場所・ID のリンク・表の作り
LINKED = {
    **FILES,
    "docs/01-requirements/02-business/business-requirements.yaml": """
        meta:
          title: 業務要件
          renders_to: [{doc: DOC-R01, part: "3"}]
        processes:
          - {id: BP-01, name: 受注}
        items:
          - {id: BR-001, title: 受注を登録する, process: BP-01, target_roles: [SH-01], note: "", system_scope: [{step: 注文を登録する, by: システム}]}
    """,
}


def anchors(text: str) -> set[str]:
    return set(H.unescape(x) for x in re.findall(r'\sid="(id-[^"]+)"', text))


def test_工程のフォルダに置き_共通の_CSS_と_JS_を相対で読む(tmp_path):
    root = make(tmp_path, LINKED)
    out = root / "deliverables"
    render.render(root, out, today="2026-12-19")
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert "index.html" in files and "assets/doc.css" in files and "assets/doc.js" in files
    assert any(f.startswith("20-requirements/DOC-R02_") and f.endswith(".html") for f in files)
    assert any(f.startswith("20-requirements/DOC-R02_") and f.endswith(".docx") for f in files)   # 同じ文書は同じフォルダ
    assert any(f.startswith("10-pm/DOC-P11_") for f in files)
    page = one(out, "DOC-R02", "html").read_text(encoding="utf-8")
    assert 'href="../assets/doc.css"' in page and 'src="../assets/doc.js"' in page and "<style>" not in page
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="assets/doc.css"' in idx and 'href="20-requirements/DOC-R02_' in idx   # 成果物一覧のファイルの列は相対


def test_行のアンカーと_文書をまたぐ_ID_のリンクは相対パスで_先が必ず在る(tmp_path):
    root = make(tmp_path, LINKED)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-19")
    r02 = one(out, "DOC-R02", "html").read_text(encoding="utf-8")
    p11 = one(out, "DOC-P11", "html").read_text(encoding="utf-8")
    assert 'id="id-FN-001"' in r02 and 'id="id-INQ-001"' in p11
    assert re.search(r'href="DOC-R01_[^"#]+\.html#id-BR-001"', r02)                      # 同じフォルダの別の文書
    assert re.search(r'href="\.\./20-requirements/DOC-R02_[^"#]+\.html#id-FN-001"', p11)  # 別のフォルダの文書
    assert 'href="#id-INQ-001"' not in p11 or "id-INQ-001" in anchors(p11)
    # 全部の頁の、全部の ID のリンクの先にアンカーがある（無いものはリンクにしない）
    pages = {p: p.read_text(encoding="utf-8") for p in out.rglob("*.html")}
    for p, text in pages.items():
        for target, rid in re.findall(r'href="([^"#]*)#(id-[^"]+)"', text):
            tp = (p.parent / H.unescape(target)).resolve() if target else p.resolve()
            assert tp in {q.resolve() for q in pages}, (p.name, target)
            assert H.unescape(rid) in anchors(pages[next(q for q in pages if q.resolve() == tp)]), (p.name, target, rid)
    assert res["links"]["other"] >= 2


def test_空欄は横棒_数は桁区切り_長い表は絞り込み_ID_の列は折り返さない(tmp_path):
    rows = "\n".join(f"  - {{id: TM-{i:03d}, term: 用語{i}, definition: 説明, count: {i * 1000}, note: ''}}" for i in range(1, 16))
    root = make(tmp_path, {"docs/01-requirements/shared/glossary.yaml": "items:\n" + rows + "\n"})
    out = root / "deliverables"
    render.render(root, out, today="2026-12-19")
    page = one(out, "DOC-X02", "html").read_text(encoding="utf-8")
    assert '<span class="nil">—</span>' in page                       # note が空
    assert "15,000" in page and 'class="c-num"' in page               # 数は右寄せの列・桁区切り
    assert 'data-filter="' in page and "15 件" in page                # 12 件を超える表は絞り込みと件数
    assert 'class="table-wrap tall"' in page and 'td class="c-id" id="id-TM-001"' in page
    css = (out / "assets/doc.css").read_text(encoding="utf-8")
    assert "position:sticky" in css and "@media print" in css and "prefers-color-scheme:dark" in css


def test_業務フローは図と手順の表を対にし_図の箱は手順の行へ飛ぶ(tmp_path):
    root = make(tmp_path, LINKED)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-19")
    r01 = one(out, "DOC-R01", "html").read_text(encoding="utf-8")
    assert 'id="fig-swim-BP-01"' in r01 and 'class="flow-table"' in r01
    assert r01.index('id="fig-swim-BP-01"') < r01.index('class="flow-table"') < r01.index("<h3>業務要件</h3>")
    assert 'href="#id-BP-01-S01"' in r01 and 'id="id-BP-01-S01"' in r01
    assert res["figures"]["DOC-R01"] >= 1
    from docx import Document
    texts = [p.text for p in Document(one(out, "DOC-R01", "docx")).paragraphs]
    assert "この章の図は HTML 版にある（Word には入れていない）" in texts


def test_前の置き場所_docs_rendered_の生成物は消して移した旨を返す(tmp_path):
    root = make(tmp_path, FILES)
    old = root / "docs/rendered"
    old.mkdir(parents=True)
    (old / "DOC-R02_システム要件定義書.html").write_text("old", encoding="utf-8")
    (old / "index.html").write_text("old", encoding="utf-8")
    assert render.check(root, root / "deliverables") == []               # まだ deliverables が無い → 照合しない
    res = render.render(root, root / "deliverables")                    # --check と同じく原本の日付で作る
    assert sorted(res["moved"]) == ["docs/rendered/DOC-R02_システム要件定義書.html", "docs/rendered/index.html"]
    assert not old.exists() and (root / "deliverables/index.html").exists()
    assert render.check(root, root / "deliverables") == []
    # 置き場所の古い生成物（工程のフォルダの外）は次に作ったとき消え、--check は古いものを見つける
    stale = root / "deliverables/DOC-R02_システム要件定義書.html"
    stale.write_text("stale", encoding="utf-8")
    assert "原本に無い（古い）: DOC-R02_システム要件定義書.html" in render.check(root, root / "deliverables")
    render.render(root, root / "deliverables")
    assert not stale.exists()


def test_図は拡大縮小できる_図の中のリンクは拡大を開かない_印刷では隠す():
    """cc-sier の ERP の頁と同じ操作（右上のボタン・図を押すと全画面・縮小と拡大・画面に合わせる・Esc）。"""
    js, css = render.JS, render.CSS
    for s in ("fig-zoom", "figOverlay", "figBar", 'data-z="fit"', "Escape", "ctrlKey"):
        assert s in js, s
    assert "closest('a')" in js            # ID のリンクを押したときは拡大を開かずに飛ぶ
    assert ".fig-zoom" in css and "#figOverlay" in css
    printing = css[css.index("@media print"):]
    assert ".fig-zoom" in printing and "#figBar" in printing
