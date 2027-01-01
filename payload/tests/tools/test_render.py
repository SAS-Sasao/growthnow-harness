"""render が目録の様式（表紙・目次・章）に流し込み、図・表・Word・Excel・逆向きの目次を deliverables/ の工程のフォルダに出すこと。"""
import html as H
import os
import pathlib
import re
import subprocess
import textwrap

import pytest
import render
import yaml

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"
LISTS = pathlib.Path(__file__).with_name("fixtures") / "lists.yaml"   # 配る既定の一覧の写し。案件の docs/lists.yaml は読まない


def one(out: pathlib.Path, doc_id: str, ext: str) -> pathlib.Path:
    """{工程のフォルダ}/{成果物 ID}_{名前}.{拡張子} の 1 つ。"""
    hits = sorted(out.rglob(f"{doc_id}_*.{ext}"))
    assert len(hits) == 1, (doc_id, ext, sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()))
    return hits[0]


def word_catalog(text: str) -> str:
    """目録の自前の様式の文書を、スライド（pptx）の代わりに Word（docx）で出す形にする。
    既定の目録は pptx（2026-12-19 オーナー決定）。Word の体裁と中身のテストは、案件が formats に docx を書いた目録で回す。"""
    return text.replace("formats: [html, pptx]", "formats: [html, docx]").replace("formats: [html, pptx, xlsx]", "formats: [html, docx, xlsx]")


def make(tmp: pathlib.Path, files: dict[str, str], word: bool = True) -> pathlib.Path:
    """word: True は自前の様式の文書を Word で出す目録（スライドを作らないので速い）。False は既定の目録（pptx）のまま。"""
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    cat = CATALOG.read_text(encoding="utf-8")
    (tmp / "docs/documents.yaml").write_text(word_catalog(cat) if word else cat, encoding="utf-8")
    (tmp / "docs/lists.yaml").write_text(LISTS.read_text(encoding="utf-8"), encoding="utf-8")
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
          - {id: FN-001, name: 受注登録, br: [BR-001], inputs: [医療機関]}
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
    assert "試しの案件" in sys_html and "v1案（承認前）" in sys_html
    heads = [f'<h2 id="p{i}">' for i in range(1, 8)]
    assert all(h in sys_html for h in heads)
    assert [sys_html.index(h) for h in heads] == sorted(sys_html.index(h) for h in heads)
    # 章の図（目録の figures。アーキテクチャ全体図・外部 IF）は表の前。元の YAML が無い図は 1 行で理由
    assert sys_html.count('<figure class="fig"') >= 1 and 'role="img"' in sys_html and "aria-label=" in sys_html
    # 章の番号つきの h3（「4-1」など。目次と同じ番号。オーナー 2026-12-20）。冒頭の位置づけの図より後ろの、章の図で見る
    body = sys_html[sys_html.index('<h2 id="p1">'):]
    assert body.index('<figure class="fig"') < body.index("アーキテクチャ全体図</h3>")
    assert "fig-missing" in sys_html                                   # RFP の網羅（rfp-items.yaml が無い）
    # 項目名は日本語の見出し
    # 機能要件は業務単位の表（業務 → 機能 → 処理概要。2026-12-20）。根拠の業務要件などは行の下の項目
    assert ">業務</th>" in sys_html and ">機能</th>" in sys_html and ">業務要件</dt>" in sys_html
    # meta なしは目録の想定で入る。人が読む面には原本の YAML を書かない（オーナー 2026-12-19）。社内向けの _trace.html にだけ出す
    assert ".yaml" not in re.sub(r"<[^>]+>", " ", sys_html)
    assert res["no_meta"] == ["docs/01-requirements/03-system/functional-requirements.yaml"]
    # 元が無い章
    assert "この章はまだ書いていない" in sys_html
    # 問合せは 2 つの文書に入る
    assert "締めは月末ですか" in sys_html and one(out, "DOC-P11", "xlsx").exists()
    # Word
    from docx import Document
    d = Document(one(out, "DOC-R02", "docx"))
    texts = [p.text for p in d.paragraphs]
    assert "4. アーキテクチャ全体図" in texts and "7. 未決と問合せ" in texts
    # 逆向きの目次は入口から外し、社内向けの _trace.html に移す（成果物一覧から張らない）
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert "逆向きの目次" not in idx and ".yaml" not in re.sub(r"<[^>]+>", " ", idx) and "_trace.html" not in idx
    assert ">元の YAML<" not in idx
    trace = (out / "_trace.html").read_text(encoding="utf-8")
    assert "逆向きの目次" in trace and "docs/01-requirements/shared/inquiries.yaml" in trace
    assert "functional-requirements.yaml</a>（meta なし）" in trace or "functional-requirements.yaml</code>（meta なし）" in trace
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
    html = html[html.index('<h2 id="p1">'):]   # 冒頭の「この文書の位置づけ」の関連の図は除いて、章の図を数える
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
    assert 'class="sub"' in html and "請求の状態の遷移" in html   # 入れ子の表の見出しは ID でなく名前（オーナー 2026-12-19）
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
    assert any(f.startswith("20-要件定義/DOC-R02_システム要件定義書/DOC-R02_") and f.endswith(".html") for f in files)
    assert any(f.startswith("20-要件定義/DOC-R02_システム要件定義書/DOC-R02_") and f.endswith(".docx") for f in files)   # 同じ文書は同じフォルダ
    assert any(f.startswith("10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_") for f in files)
    page = one(out, "DOC-R02", "html").read_text(encoding="utf-8")
    assert 'href="../../assets/doc.css"' in page and 'src="../../assets/doc.js"' in page and "<style>" not in page
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="assets/doc.css"' in idx and 'href="20-要件定義/DOC-R02_システム要件定義書/DOC-R02_' in idx   # 成果物一覧のファイルの列は相対


def test_行のアンカーと_文書をまたぐ_ID_のリンクは相対パスで_先が必ず在る(tmp_path):
    root = make(tmp_path, LINKED)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-19")
    r02 = one(out, "DOC-R02", "html").read_text(encoding="utf-8")
    p11 = one(out, "DOC-P11", "html").read_text(encoding="utf-8")
    assert 'id="id-FN-001"' in r02 and 'id="id-INQ-001"' in p11
    assert re.search(r'href="\.\./DOC-R01_業務要件定義書/DOC-R01_[^"#]+\.html#id-BR-001"', r02)   # 同じ工程の別の文書
    assert re.search(r'href="\.\./\.\./20-要件定義/DOC-R02_システム要件定義書/DOC-R02_[^"#]+\.html#id-FN-001"', p11)  # 別のフォルダの文書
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
    assert r01.index('id="fig-swim-BP-01"') < r01.index('class="flow-table"') < r01.index("</span>業務要件</h3>")
    assert 'href="#id-BP-01-S01"' in r01 and 'id="id-BP-01-S01"' in r01
    assert res["figures"]["DOC-R01"] >= 1
    from docx import Document
    texts = [p.text for p in Document(one(out, "DOC-R01", "docx")).paragraphs]
    assert "この章の図は HTML 版にある（Word には入れていない）" in texts


# 道具が作った HTML の形（消すのは、この形の印がある物だけ。人が置いた物は残す: test_keep_human_files.py）
OLD_PAGE = ('<!DOCTYPE html><html lang="ja"><head><title>前の版</title><link rel="stylesheet" href="assets/doc.css"></head>'
            '<body><main>前の版</main><script src="assets/doc.js"></script></body></html>')


def test_前の置き場所_docs_rendered_の生成物は消して移した旨を返す(tmp_path):
    root = make(tmp_path, FILES)
    old = root / "docs/rendered"
    old.mkdir(parents=True)
    (old / "DOC-R02_システム要件定義書.html").write_text(OLD_PAGE, encoding="utf-8")
    (old / "index.html").write_text(OLD_PAGE, encoding="utf-8")
    assert render.check(root, root / "deliverables") == []               # まだ deliverables が無い → 照合しない
    res = render.render(root, root / "deliverables")                    # --check と同じく原本の日付で作る
    assert sorted(res["moved"]) == ["docs/rendered/DOC-R02_システム要件定義書.html", "docs/rendered/index.html"]
    assert not old.exists() and (root / "deliverables/index.html").exists()
    assert render.check(root, root / "deliverables") == []
    # 名前の古い生成物（Pages に出さない文書だった頃の _ 付き）は次に作ったとき消え、--check は古いものを見つける
    page = one(root / "deliverables", "DOC-R02", "html")
    stale = page.with_name(f"_{page.name}")
    stale.write_text(OLD_PAGE, encoding="utf-8")
    (root / ".harness/made-files.txt").unlink(missing_ok=True)   # 記録を持たない前の版で作った案件
    assert f"原本に無い（古い）: {stale.relative_to(root / 'deliverables').as_posix()}" in render.check(root, root / "deliverables")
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
    # ボタンは図の上の行（図の外）に置き、図に重ねない（位置づけの図の右上の見出し「運用保守」を隠した。2026-12-21）
    rule = re.search(r"\.fig-zoom\{[^}]*\}", css).group(0)
    assert "position:absolute" not in rule and "margin" in rule and "auto" in rule
    assert "f.insertBefore(b, f.firstChild)" in js and "f.appendChild(b)" not in js
    # 汎用版の手引きの頁（bin/build_docs.py）と同じ部品を読む。写さない（2026-12-25 図の拡大を手引きにも付けたとき）
    import fig_zoom
    assert fig_zoom.JS in js
    assert fig_zoom.css(button_bg="var(--bg2)", border="var(--border2)", bar=render.ST.hex("indigo")) in css


# ---------------------------------------------------------------- スライド（formats に pptx を持つ文書）も render.py が作る
SLIDE_FILES = {
    **FILES,
    "docs/01-requirements/02-business/stakeholders.yaml": """
        items: [{id: SH-01, role: 開発側の PM, dept: GrowthNow}]
    """,
    "docs/01-requirements/01-requests/scope.yaml": """
        in_scope: [{item: 受注, source: [RFP-001]}]
        out_of_scope: [{item: 会計, reason: 別の案件}]
        assumptions: [{text: BtoB}]
        constraints: [{text: クラウド}]
        items: [{id: Q-01, question: メールは対象か？}]
    """,
    "docs/01-requirements/04-plan/plan.yaml": """
        purpose: [{rfp: RFP-001, text: 受注から請求をつなぐ, measure: TBD}]
        team: [{role: 開発側の PM, who: SH-01, duty: 計画}]
        schedule:
          - {wbs: "1", task: 要件定義, start: 2027-01, end: 2027-03}
          - {wbs: "1.1", task: "フェーズゲート 1: 要件の承認（タグ req/v1）", start: TBD, end: TBD, gate: req/v1}
          - {wbs: "2", task: 設計, start: TBD, end: TBD}
    """,
    "docs/01-requirements/03-system/nonfunctional-requirements.yaml": """
        items:
          - {id: NF-01, category: 可用性, requirement: 止めない, target: TBD}
    """,
}


def test_pptx_を_formats_に持つ文書は_render_py_だけでスライドが出て_作った元を記録する(tmp_path):
    import render_slides as rs
    root = make(tmp_path, SLIDE_FILES, word=False)
    out = root / "deliverables"
    res = render.render(root, out, office_fit="off")
    assert res["errors"] == [], res["errors"]
    for did in ("DOC-R01", "DOC-R02", "DOC-P01"):
        p = one(out, did, "pptx")
        assert rs.read_stamp(p)["sources"] and rs.stale_reasons(root, p, rs.mappings()[did]) == []
    assert not list(out.rglob("DOC-R03_*")) and not list(out.rglob("DOC-D01_*"))   # R03 は廃止・D01 は設計の原本が無い（未着手）
    assert not list(out.rglob("DOC-R0[12]_*.docx"))   # 自前の様式の Word はやめた（目録が docx を書いたときだけ）
    assert render.check(root, out) == []
    # 作り直しても原本が同じならスライドは作り直さない（バイナリの差分を出さない）
    t0 = one(out, "DOC-P01", "pptx").stat().st_mtime_ns
    res2 = render.render(root, out, office_fit="off")
    assert res2["slide_results"]["DOC-P01"] == {"kept": True} and one(out, "DOC-P01", "pptx").stat().st_mtime_ns == t0


def test_スライドが無い_古い_網羅の残りがあれば_check_がエラーにする(tmp_path, monkeypatch):
    import render_slides as rs
    root = make(tmp_path, SLIDE_FILES, word=False)
    out = root / "deliverables"
    render.render(root, out, office_fit="off")
    # 消すと「無い」
    one(out, "DOC-R02", "pptx").unlink()
    assert any(d.startswith("無い: 20-要件定義/DOC-R02_システム要件定義書/DOC-R02_") and d.endswith(".pptx") for d in render.check(root, out))
    render.render(root, out, office_fit="off")
    assert render.check(root, out) == []
    # 原本を変えると「古い」
    p = root / "docs/01-requirements/04-plan/plan.yaml"
    p.write_text(p.read_text(encoding="utf-8") + "dates: [{what: 稼働, date: 2028-01}]\n", encoding="utf-8")
    diffs = render.check(root, out)
    assert any(d.startswith("古い: 10-PJ管理/DOC-P01_PJ計画書/DOC-P01_") and "plan.yaml" in d for d in diffs), diffs
    assert any("DOC-R01" in d for d in diffs)   # R01 も plan.yaml（目的）を読む
    # 必須の記載事項の一覧に残りがあれば、render.py はエラー（終了コード 1）・--check もエラー
    solo = tmp_path / "maps"
    solo.mkdir()
    m = yaml.safe_load(rs.mappings()["DOC-R01"].read_text(encoding="utf-8"))
    m["slides"] = [x for x in m["slides"] if x["type"] != "guide_map"]
    (solo / "r01.yaml").write_text(yaml.safe_dump(m, allow_unicode=True), encoding="utf-8")
    for k in ("r02", "p01", "d01"):
        (solo / f"{k}.yaml").write_text((rs.SLIDES_DIR / f"{k}.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(rs, "SLIDES_DIR", solo)
    monkeypatch.setattr(rs, "mappings", lambda folder=solo: rs.__dict__["_mappings_orig"](folder))
    res = render.render(root, out, office_fit="off")
    assert any("必須の記載事項の一覧の残り" in e for e in res["errors"]), res["errors"]
    assert any("網羅" in d or "残り" in d for d in render.check(root, out))
    assert render.main(["--root", str(root), "--out", str(out), "--office-fit", "off"]) == 1


def test_formats_に_pptx_があり対応表が無ければエラー(tmp_path):
    files = {**SLIDE_FILES, "docs/01-requirements/00-input/rfp-items.yaml": "items: [{id: RFP-001, text: 受注をつなぐ}]\n"}
    root = make(tmp_path, files, word=False)
    cat = root / "docs/documents.yaml"
    t = cat.read_text(encoding="utf-8")
    old = "    file_name: RFP対応表\n    stage: 要件定義\n    formats: [html]\n"
    assert old in t
    cat.write_text(t.replace(old, old.replace("[html]", "[html, pptx]")), encoding="utf-8")
    res = render.render(root, root / "deliverables", today="2026-12-19", office_fit="off")
    assert any(e.startswith("DOC-X03:") and "対応表が無い" in e for e in res["errors"]), res["errors"]


def test_想定の画面の表は_画面数の内訳を文で出し_人の_ID_と_YAML_の名前を出さない():
    import people
    render.PEOPLE = people.People([{"id": "SH-02", "role": "営業事務"}, {"id": "SH-08", "role": "医療機関の担当者"}])
    render.NAMES.clear()
    render.NAMES.update({"FN-001": "受注登録", "BP-01": "受注"})
    render.PROSE = people.Names([{"id": "FN-001", "name": "受注登録"}, {"id": "BP-01", "name": "受注"}],
                                [{"id": "SH-02", "role": "営業事務"}, {"id": "SH-08", "role": "医療機関の担当者"}])
    rows = [{"id": "SC-01", "name": "受注登録", "users": ["SH-02", "SH-08"], "type": "登録・更新", "device": ["PC", "スマートフォン"],
             "functions": ["FN-001"], "bp": ["BP-01"], "status": "想定", "purpose": "SH-02 が FN-001 で注文を入れる（INQ-001）", "inquiry": ["INQ-001"]},
            {"id": "SC-02", "name": "承認（有無は未決）", "users": ["TBD"], "type": "承認", "device": ["PC"], "functions": [], "status": "想定"}]
    render.LINKS.start("x.html")
    out = render.screens_html(rows)
    plain = re.sub(r"<[^>]+>", " ", out)
    assert re.search(r"画面数\s+2", plain) and "PC 2" in plain and "スマートフォン 1" in plain and "営業事務 1" in plain
    assert "受注登録" in plain and "未定" in plain and "想定・未決" in plain
    assert not re.search(r"SH-\d", plain) and ".yaml" not in plain
    assert 'id="id-SC-01"' in out and 'href="#id-FN-001"' in out
    purpose = re.sub(r"<[^>]+>", "", re.search(r'data-label="目的">(.*?)</td>', out).group(1))
    assert "営業事務" in purpose and not re.search(r"(FN|SH|INQ)-\d", purpose)   # 説明の文に ID を出さない


def test_基本設計書の画面の章は_設計の画面一覧が無ければ要件の想定を札つきで出す():
    d = {"id": "DOC-D01", "name": "基本設計書", "parts": [
        {"part": "4", "name": "画面と帳票", "expects": ["docs/02-design/02-screens/screens.yaml"], "figures": [], "no_figure": "一覧",
         "fallback": {"expects": ["docs/01-requirements/03-system/functional-requirements.yaml"], "keys": ["screens"]}}]}
    srcs = {"docs/01-requirements/03-system/functional-requirements.yaml": {
        "items": [{"id": "FN-001", "name": "受注登録"}],
        "screens": [{"id": "SC-01", "name": "受注登録", "users": ["SH-02"], "functions": ["FN-001"], "status": "想定"}]},
        "docs/01-requirements/02-business/stakeholders.yaml": {"items": [{"id": "SH-02", "role": "営業事務"}]}}
    out = render.document_html(d, {}, srcs, set(), {"name": "x"}, "v", "t")
    plain = re.sub(r"<[^>]+>", " ", out)
    assert "想定の画面一覧" in plain and "営業事務" in plain and "元になる YAML がまだ無い" not in plain
    assert not re.search(r"SH-\d", plain) and ".yaml" not in plain


def test_check_は原本へのリンクのブランチと有無を比べない():
    path = "docs/01-requirements/01-requests/scope.yaml"
    slash = f'<td><a href="https://github.com/o/r/blob/req/2026-12-19-x/{path}"><code>{path}</code></a></td>'
    detached = f'<td><a href="https://github.com/o/r/blob/HEAD/{path}"><code>{path}</code></a></td>'
    no_remote = f"<td><code>{path}</code></td>"
    assert render.norm(slash) == render.norm(detached) == render.norm(no_remote)
    assert render.norm(slash) != render.norm(no_remote.replace("scope", "other"))


def test_関係者の略称の項目名は日本語の見出しになる():
    # 0.3.0 で足した stakeholders の abbr が、R01 の HTML の見出しに「abbr」のまま出ていた（試しの同期 2026-12-20、visual_check T6）
    assert render.LABELS["abbr"] == "略称"
    assert render.LABELS["label"] == "短い名前"


def test_原本へのリンクは作ったときのブランチでなく既定のブランチを指す(tmp_path):
    def repo(name: str, *extra: list) -> pathlib.Path:
        d = tmp_path / name
        d.mkdir()
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": os.environ["PATH"]}
        for args in (["init", "-q", "-b", "main"], ["remote", "add", "origin", "https://github.com/o/r.git"],
                     ["commit", "-q", "--allow-empty", "-m", "x"], ["checkout", "-q", "-b", "chore/x"], *extra):
            subprocess.run(["git", *args], cwd=d, check=True, env=env)
        return d

    assert render.repo_web(repo("a")) == "https://github.com/o/r/blob/main"
    b = repo("b", ["update-ref", "refs/remotes/origin/trunk", "HEAD"],
             ["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk"])
    assert render.repo_web(b) == "https://github.com/o/r/blob/trunk"


def tailoring(root: pathlib.Path, body: str):
    p = root / "docs/00-project/tailoring.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(body), encoding="utf-8")


def test_成果物一覧にテーラリングの列を出す(tmp_path):
    root = make(tmp_path, LINKED)
    tailoring(root, """
        items:
          - {doc: DOC-R01, create: 作成する, show: 内部管理, reason: 社内の確認だけ, decided_on: 2026-12-22}
    """)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-22")
    from openpyxl import load_workbook
    wb = load_workbook(next(out.glob("DOC-X01_*.xlsx")))
    ws = wb["成果物一覧"]
    head = [c.value for c in ws[1]]
    assert head[head.index("状態") + 1:][:5] == ["作成の要否", "顧客提示", "Pages", "理由", "決めた日"]
    rows = {r[0]: dict(zip(head, r)) for r in ws.iter_rows(min_row=2, values_only=True)}
    assert rows["DOC-R01"]["顧客提示"] == "内部管理" and rows["DOC-R01"]["理由"] == "社内の確認だけ"
    assert (rows["DOC-R02"]["作成の要否"], rows["DOC-R02"]["顧客提示"], rows["DOC-R02"]["Pages"]) == ("作成する", "顧客提示", "出す")
    assert rows["DOC-P04"]["Pages"] == "出さない" if "DOC-P04" in rows else True
    assert not [w for w in res["warnings"] if "lists:" in w]   # 3 つの列にプルダウン
    assert len(ws.data_validations.dataValidation) >= 4
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert ">作成の要否</th>" in idx and "社内の確認だけ" in idx
    assert not (out / "_trace.html").read_text(encoding="utf-8").count("tailoring.yaml")   # 原本の孤児にしない
    assert res["orphans"] == []


def test_Pages_に出さない文書は_下線の名前で作り_公開する頁から張らない(tmp_path):
    import build_pages
    root = make(tmp_path, LINKED)
    out = root / "deliverables"
    render.render(root, out, today="2026-12-22")
    assert one(out, "DOC-R01", "html").name.startswith("DOC-R01_")
    tailoring(root, "items:\n  - {doc: DOC-R01, pages: 出さない}\n")
    render.render(root, out, today="2026-12-22")
    hidden = sorted(out.rglob("_DOC-R01_*"))
    assert any(p.suffix == ".html" for p in hidden) and not sorted(p for p in out.rglob("DOC-R01_*") if p.is_file())
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="id-DOC-R01"' in idx and "（Pages に出さない）" in idx        # 一覧には残す
    for p in out.rglob("*.html"):
        if not p.name.startswith("_"):
            assert not re.findall(r'href="[^"]*_DOC-R01_', p.read_text(encoding="utf-8")), p.name
    site = tmp_path / "_site"
    build_pages.build(out, [], site)
    assert not list(site.rglob("_DOC-R01_*")) and list(site.rglob("DOC-R02_*.html"))


def test_作成しない文書は作らず_一覧に行と理由を残し_check_も止まらない(tmp_path):
    root = make(tmp_path, LINKED)
    out = root / "deliverables"
    render.render(root, out)
    assert sorted(out.rglob("DOC-R01_*.html"))
    tailoring(root, "items:\n  - {doc: DOC-R01, create: ほかで代える, reason: 発注元の業務の説明書を使う}\n")
    res = render.render(root, out)
    assert not res["errors"] and res["orphans"] == []
    assert not [p for p in out.rglob("*DOC-R01_*") if "_レビュー" not in p.parts]   # 前に作ったものも消える（人が使うレビュー指摘表の雛形は残す）
    idx = (out / "index.html").read_text(encoding="utf-8")
    row = idx[idx.index('id="id-DOC-R01"'):].split("</tbody>")[0]
    assert "ほかで代える" in row and "発注元の業務の説明書を使う" in row and "未着手" not in row
    for p in out.rglob("*.html"):
        assert not re.findall(r'href="[^"]*DOC-R01_', p.read_text(encoding="utf-8")), p.name
    assert render.check(root, out) == []


def test_データ移行が無なら移行計画書は切り替えの章だけで_スライドも同じ節(tmp_path):
    import render_slides as rs
    from pptx import Presentation
    from test_plan_docs import MIG
    files = {**FILES, "docs/01-requirements/04-plan/migration-plan.yaml": yaml.safe_dump(MIG, allow_unicode=True, sort_keys=False)}
    root = make(tmp_path, files, word=False)
    (root / "project.yaml").write_text("project: {name: 試しの案件, business: main, project_type: standard, data_migration: 無}\n",
                                       encoding="utf-8")
    out = root / "deliverables"
    res = render.render(root, out, office_fit="off")
    assert not [e for e in res["errors"] if "DOC-P03" in e], res["errors"]
    page = one(out, "DOC-P03", "html").read_text(encoding="utf-8")
    heads = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<h[234][^>]*>(.*?)</h[234]>", page)]
    assert {"3.切り替え・切り戻し", "3-1-1切り替えの手順と日程", "3-1-2切り戻し"} <= set(heads), heads
    assert not [h for h in heads if h.startswith(("1.", "2.", "4.", "5.")) or "移行リハーサル" in h], heads
    deck = one(out, "DOC-P03", "pptx")
    text = "\n".join(s.text_frame.text for sl in Presentation(str(deck)).slides for s in sl.shapes if s.has_text_frame)
    assert "切り替えのタイムライン" in text and "移行リハーサル:" not in text and "データ移行:" not in text
    assert res["slide_results"]["DOC-P03"]["missing"] == 0 and rs.read_stamp(deck)["sources"]
    assert render.check(root, out) == []


def test_マイグレの文書は一覧に行が出て_作らない理由が残る(tmp_path):
    ids = ("R05", "R06", "R14", "R15", "R16", "P17", "D05", "D06", "T05", "T11")
    root = make(tmp_path, LINKED)
    (root / "project.yaml").write_text("project: {name: 試しの案件, business: main, project_type: standard}\n", encoding="utf-8")
    defaults = root / "templates/standards/tailoring-defaults.yaml"
    defaults.parent.mkdir(parents=True, exist_ok=True)
    defaults.write_text((CATALOG.parents[1] / "templates/standards/tailoring-defaults.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    import tailor
    tailor.main(["--root", str(root), "init"])
    out = root / "deliverables"
    res = render.render(root, out)
    assert not res["errors"], res["errors"]
    from openpyxl import load_workbook
    ws = load_workbook(next(out.glob("DOC-X01_*.xlsx")))["成果物一覧"]
    head = [c.value for c in ws[1]]
    rows = {r[0]: dict(zip(head, r)) for r in ws.iter_rows(min_row=2, values_only=True)}
    assert {f"DOC-{i}" for i in ids} <= set(rows)
    assert rows["DOC-R14"]["作成の要否"] == "作成しない" and rows["DOC-R14"]["理由"] == "マイグレのまとまりが無い"
    assert rows["DOC-D06"]["作成の要否"] == rows["DOC-T11"]["作成の要否"] == "作成する"
    assert not list(out.rglob("DOC-R14_*"))


def test_現行資産一覧を_Excel_と_HTML_で出す(tmp_path):
    root = make(tmp_path, {
        "docs/01-requirements/00-input/legacy-assets.yaml": """
            meta: {title: 現行資産一覧}
            items:
              - {id: LA-001, name: ORD001, type: プログラム, lines: 33, calls: [ORD002, TAXCALC], called_by: [ORDJ01], business: 受注登録, decision: 移す}
              - {id: LA-002, name: TAXCALC, type: プログラム, lines: 0, missing: true, called_by: [ORD001], business: unknown, decision: 未定}
            survey:
              - {item: 有識者, content: 受注の処理は 1 人が分かる, basis: [聞き取り 2026-12-22], asked: 客先担当A}
        """})
    out = root / "deliverables"
    res = render.render(root, out)
    assert not res["errors"], res["errors"]
    page = one(out, "DOC-R14", "html").read_text(encoding="utf-8")
    assert "ORD001" in page and "一式に無い（足りない）" in page and "足りない資産が 1 件ある" in page and "客先担当A" in page
    from openpyxl import load_workbook
    wb = load_workbook(one(out, "DOC-R14", "xlsx"))
    assert [s for s in wb.sheetnames if "." in s] == ["1.プログラム一覧", "2.現行システムの調査", "3.現行データの調査"], wb.sheetnames
    ws = wb["1.プログラム一覧"]
    assert [c.value for c in ws[4]][:3] == ["資産の名前", "種類", "業務"] and ws.cell(5, 1).value == "ORD001"
    assert render.check(root, out) == []


def test_現行仕様書は業務ルールを業務ごとのシートにする(tmp_path):
    root = make(tmp_path, {
        "docs/01-requirements/00-input/legacy-assets.yaml": """
            items:
              - {id: LA-001, name: ORD001, type: プログラム, lines: 33, business: 受注登録}
              - {id: LA-002, name: ORD002, type: プログラム, lines: 17, business: 在庫引当}
              - {id: LA-003, name: OLDRPT, type: プログラム, lines: 7, business: 受注登録, decision: 移さない, reason_type: 廃止, reason: 帳票を作らない}
        """,
        "docs/01-requirements/00-input/legacy-spec.yaml": """
            meta: {title: 現行仕様書}
            items:
              - {id: LS-001, business: 受注登録, function: 値引き, statement: 10 万円以上なら 1000 円を引く, evidence: [{asset: LA-001, lines: "27-29"}], confidence: 根拠あり,
                 review: {by: 客先担当A, date: 2026-12-22, result: 確認済}}
              - {id: LS-002, business: 在庫引当, function: 引当, statement: 足りないときは保留にする, confidence: 根拠なし, inquiry: C-LA-01}
            dictionary:
              - {item: 受注数量, type: 数値, length: 5, meaning: 受注した個数, assets: [LA-001], evidence: [{asset: LA-001, lines: "4"}]}
            not_restored:
              - {asset: LA-002, reason_type: 次の回, reason: 次の回で復元する}
        """,
        "docs/01-requirements/00-input/legacy-coverage.yaml": """
            items:
              - {asset: LA-001, name: ORD001, total: 32, covered: 8, uncovered_rate: 75}
        """})
    out = root / "deliverables"
    res = render.render(root, out)
    assert not res["errors"], res["errors"]
    page = one(out, "DOC-R05", "html").read_text(encoding="utf-8")
    assert "ORD001 27-29 行" in page and "根拠なし → C-LA-01" in page and "確認済（客先担当A 2026-12-22）" in page and "次の回で復元する" in page
    cells = lambda tr: [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"(?s)<t[hd][^>]*>(.*?)</t[hd]>", tr)]
    table = next(t for t in re.findall(r"(?s)<table[^>]*>.*?</table>", page) if "覆っていない行の率（%）" in t)
    head, *rows = [cells(tr) for tr in re.findall(r"(?s)<tr[^>]*>.*?</tr>", table)]
    assert [r[head.index("覆っていない行の率（%）")] for r in rows if r[0] == "ORD001"] == ["75"]
    assert "OLDRPT" in page and "移さない: 廃止（帳票を作らない）" in page and "分母から外した資産は 1 件（廃止 1）" in page
    from openpyxl import load_workbook
    wb = load_workbook(one(out, "DOC-R05", "xlsx"))
    names = [s for s in wb.sheetnames if "." in s]
    assert [n.split(".")[1] for n in names] == ["業務の一覧", "業務ルール（受注登録）", "業務ルール（在庫引当）", "データ項目の辞書",
                                              "画面・帳票・外部 IF の現行の振る舞い", "復元していない所", "問合せに回したこと"], names
    assert render.check(root, out) == []
    assert res["orphans"] == []


def test_現行仕様書は業務ルールが多ければ業務ごとに_1_ファイルにする(tmp_path):
    root = make(tmp_path, {
        "templates/standards/tailoring-defaults.yaml": "legacy_spec_split: {max_rules: 1}\n",
        "docs/01-requirements/00-input/legacy-assets.yaml": """
            items:
              - {id: LA-001, name: ORD001, type: プログラム, lines: 33, business: 受注登録}
              - {id: LA-002, name: ORD002, type: プログラム, lines: 17, business: 在庫引当}
              - {id: LA-003, name: UTIL, type: プログラム, lines: 9, business: unknown}
              - {id: LA-004, name: OLD2, type: プログラム, lines: 9, business: 在庫引当, decision: 移さない, reason_type: 廃止, reason: 使わない}
        """,
        "docs/01-requirements/00-input/legacy-spec.yaml": """
            items:
              - {id: LS-001, business: 受注登録, statement: 値引く, evidence: [{asset: LA-001, lines: "27-29"}]}
              - {id: LS-002, business: 在庫引当, statement: 保留にする, evidence: [{asset: LA-002, lines: "3"}]}
            dictionary:
              - {item: 受注数量, meaning: 個数, evidence: [{asset: LA-001, lines: "4"}]}
            not_restored:
              - {asset: LA-003, reason_type: 対象外, reason: 仕組みの部品}
        """})
    out = root / "deliverables"
    res = render.render(root, out)
    assert not res["errors"], res["errors"]
    folder = out / "20-要件定義/DOC-R05_現行仕様書"
    assert sorted(p.name for p in folder.glob("*.xlsx")) == ["共通.xlsx", "受注登録.xlsx", "在庫引当.xlsx"]
    assert not list(out.rglob("DOC-R05_*.xlsx"))   # 1 冊の Excel は作らない
    from openpyxl import load_workbook
    sheets = lambda n: [s.split(".")[1] for s in load_workbook(folder / f"{n}.xlsx").sheetnames if "." in s]
    assert sheets("受注登録") == ["業務ルール", "データ項目の辞書"] and sheets("共通") == ["復元していない所"]
    assert sheets("在庫引当") == ["業務ルール", "復元していない所"]   # 移さないと決めた資産も業務のファイルに出る
    page = one(out, "DOC-R05", "html").read_text(encoding="utf-8")
    assert "受注登録.xlsx" in page and "共通.xlsx" in page
    assert render.check(root, out) == [] and res["orphans"] == []


def test_フェーズ完了台帳と移行手順書は原本から_Excel_と_HTML_を作る(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    root = make(tmp_path, {
        "docs/00-project/phases.yaml": """
            meta: {title: フェーズ完了台帳}
            phases:
              - {id: PH-2, name: 要件定義, status: 実施中, plan_end: "2027-05", open_inquiries: 3}
            conditions:
              - {id: PH-2-C1, phase: PH-2, text: 未回答の問合せが無い, result: 満たさない, evidence: 3 件}
            """,
        "docs/01-requirements/04-plan/migration-runbook.yaml": """
            meta: {title: 移行手順書}
            rules: [判断は移行の責任者が行う]
            steps:
              - {id: MS-01, stage: 作業, content: マスタを移す, plan_start: "2028-01-09 08:00", plan_end: "2028-01-09 12:00"}
              - {id: MS-02, stage: 判断, content: 続けるか判断する, plan_start: "2028-01-09 12:00", plan_end: "2028-01-09 12:30", mark: 判定の時刻}
            rollback:
              - {id: MR-01, content: つなぎ先を戻す}
            contacts:
              - {role: 移行の責任者, means: 電話}
            """,
    })
    out = tmp_path / "out"
    render.render(root, out, today="2027-05-28")
    assert openpyxl.load_workbook(one(out, "DOC-P16", "xlsx")).sheetnames[1] == "1.フェーズ"
    p16 = one(out, "DOC-P16", "html").read_text(encoding="utf-8")
    assert "未回答の問合せ" in p16 and "open_inquiries" not in p16 and "業務の区分" not in p16
    wb = openpyxl.load_workbook(one(out, "DOC-P06", "xlsx"))
    assert wb.sheetnames[1:6] == ["1.作業のルール", "2.タイムチャート", "3.手順", "4.判定の時刻と戻る期限", "5.連絡先"]
    p06 = one(out, "DOC-P06", "html").read_text(encoding="utf-8")
    for word in ("作業のルール", "判定の時刻と戻る期限", "切り戻しの手順", "連絡の手段", "前提の手順"):
        assert word in p06
    assert "plan_start" not in re.sub(r"<[^>]+>", " ", p06)
    marked = p06[p06.index('<h2 id="p3">'):p06.index('<h2 id="p4">')]
    assert "続けるか判断する" in marked and "マスタを移す" not in marked      # 目印のある手順だけ


def test_内部の問合せは客先向けの成果物に出さず_社内用の別ファイルに出し_出ていれば検査がエラーにする(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    import spec_check
    body = """
        meta: {title: 問合せ一覧}
        items:
          - {id: INQ-001, question: 締め日は毎月の末日でよいでしょうか？, proposal: 末日, stage: 要件, status: 下書き}
          - {id: INQ-002, question: 与信の残りはどの時点で計算するか開発側で決めます, proposal: 受注の登録, stage: 要件, status: 下書き,
             answer_by: 内部}
        """
    root = make(tmp_path, {"docs/01-requirements/shared/inquiries.yaml": body,
                           "docs/01-requirements/01-business/business-requirements.yaml": """
                               meta: {title: 業務要件}
                               items:
                                 - {id: BR-001, category: 受注, title: 与信を確かめる, description: 扱いは INQ-001〜002 と INQ-002 で確かめる,
                                    inquiry: [INQ-001, INQ-002]}
                               """})
    out = root / "deliverables"
    render.render(root, out, today="2027-05-28")
    inner = sorted(out.rglob("_DOC-P11_内部問合せ一覧.xlsx"))
    assert len(inner) == 1 and openpyxl.load_workbook(inner[0]).sheetnames[0] == "内部回答"
    wb = openpyxl.load_workbook(one(out, "DOC-P11", "xlsx"))
    assert wb.sheetnames[0] == "問合せ一覧" and "内部回答" not in wb.sheetnames
    secret = "与信の残りはどの時点で計算するか"
    for p in out.rglob("*"):
        if p.suffix == ".html" and not p.name.startswith("_"):
            assert "INQ-002" not in p.read_text(encoding="utf-8"), p.name
        if p.suffix in (".html", ".xlsx", ".pptx") and not p.name.startswith("_"):
            assert secret not in spec_check._plain(spec_check._out_text(p)), p.name
    r01 = " ".join(spec_check._out_text(p) for p in out.rglob("*") if "DOC-R01_業務要件" in p.name and p.suffix in (".html", ".pptx")
                   and "_レビュー" not in p.parts)
    assert "INQ-002" not in r01 and "社内確認中" not in r01                        # 他の文書から引いた内部の問合せの ID は出さない
    repo = spec_check.Repo(root, spec_check.Report())
    spec_check.check_internal_exposure(repo, repo.rep)
    assert not repo.rep.errors
    for body_ in ('<a title="INQ-001・INQ-002">No.2</a>', "<p>INQ-001〜003 を参照</p>"):   # 問いの文が無くても ID が残れば止める
        (out / "leak.html").write_text(body_, encoding="utf-8")
        repo = spec_check.Repo(root, spec_check.Report())
        spec_check.check_internal_exposure(repo, repo.rep)
        assert [i["code"] for i in repo.rep.errors] == ["Q5"] and "INQ-002" in repo.rep.errors[0]["msg"], body_
    repo = spec_check.Repo(root, spec_check.Report())
    (out / "leak.html").write_text(f"<p>{secret}開発側で決めます</p>", encoding="utf-8")
    spec_check.check_internal_exposure(repo, repo.rep)
    assert [(i["code"], i["where"]) for i in repo.rep.errors] == [("Q5", "deliverables/leak.html")]
    # 内部の問合せが無くなれば社内用のファイルは消す
    (root / "docs/01-requirements/shared/inquiries.yaml").write_text(textwrap.dedent(body).replace("answer_by: 内部", "answer_by: 顧客"),
                                                                   encoding="utf-8")
    (out / "leak.html").unlink()
    render.render(root, out, today="2027-05-28")
    assert not list(out.rglob("_DOC-P11_内部問合せ一覧.xlsx"))


def test_作らない文書の中身の無いレビュー指摘表の雛形は消し_書いた台帳は残す(tmp_path):
    from openpyxl import load_workbook
    root = make(tmp_path, LINKED)
    out = root / "deliverables"
    render.render(root, out)
    ledger = lambda did: sorted(out.rglob(f"DOC-P15_レビュー指摘表_{did}_*.xlsx"))   # noqa: E731
    assert ledger("DOC-R01") and ledger("DOC-R02")
    wb = load_workbook(ledger("DOC-R02")[0])
    ws = wb["指摘"]
    head = next(r for r in ws.iter_rows() if any(str(c.value or "").replace("\n", "") == "指摘内容" for c in r))
    col = next(c.column for c in head if str(c.value or "").replace("\n", "") == "指摘内容")
    ws.cell(row=head[0].row + 1, column=col, value="人が書いた指摘")
    wb.save(ledger("DOC-R02")[0])
    tailoring(root, "items:\n  - {doc: DOC-R01, create: 作成しない, reason: r}\n  - {doc: DOC-R02, create: 作成しない, reason: r}\n")
    render.render(root, out)
    assert not ledger("DOC-R01") and ledger("DOC-R02")


def test_HTML_の本文も版の略号をフェーズゲートの呼び名で出す(tmp_path):
    files = dict(FILES)
    files["docs/01-requirements/04-plan/plan.yaml"] = """
        meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "4"}]}
        management:
          configuration:
            policy: "文書とコードの正を 1 か所に置く"
            versioning: "要件は req/v1、設計は spec/v1 で版を付ける"
    """
    root = make(tmp_path, files)
    out = tmp_path / "out"
    render.render(root, out, today="2026-12-19")
    html = one(out, "DOC-P01", "html").read_text(encoding="utf-8")
    assert "要件は 要件の承認、設計は 設計の承認 で版を付ける" in html and "req/v" not in html and "spec/v" not in html


# ---------------------------------------------------------------- テストの段の仕様書の状態（シナリオの原本が無い・0 本なら未着手）
def _git_case(root, *a):
    import subprocess
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=t", *a], check=True, capture_output=True)


def test_シナリオの原本が無いか_0_本の段の仕様書は_承認の後に変わっていなくても未着手(tmp_path):
    """外部 IF 一覧や業務要件だけが承認の時から変わっていないことを、外部結合・総合テスト仕様書の承認の根拠にしない。
    状態は doc_version の 1 か所で決める（表紙・改版履歴・一覧が同じ答えを使う。決め 2026-12-25）。"""
    import yaml
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in cat["documents"]}
    ifs = "docs/02-design/03-interfaces/interfaces.yaml"
    xt = "docs/02-design/06-tests/external-tests.yaml"
    (tmp_path / ifs).parent.mkdir(parents=True)
    (tmp_path / ifs).write_text("items:\n  - {id: IF-01, name: 倉庫出荷指示}\n", encoding="utf-8")
    _git_case(tmp_path, "init", "-q")
    _git_case(tmp_path, "add", "docs")
    _git_case(tmp_path, "commit", "-m", "設計")
    _git_case(tmp_path, "tag", "spec/v1")
    assert render.doc_version(tmp_path, docs["DOC-T08"], [ifs]) == ("v2案", "未着手", "spec/v1")   # 版は承認済の物を出さない
    assert render.doc_version(tmp_path, docs["DOC-T10"], [])[1] == "未着手"
    assert render.doc_version(tmp_path, docs["DOC-D15"], [ifs]) == ("v1", "承認済", "spec/v1")   # 段の仕様書でない文書は変わらない
    (tmp_path / xt).parent.mkdir(parents=True)
    (tmp_path / xt).write_text("items:\n  - {id: XT-01, name: 送る, interfaces: [IF-01], patterns: []}\n", encoding="utf-8")
    _git_case(tmp_path, "add", "docs")
    _git_case(tmp_path, "commit", "-m", "外部結合")
    _git_case(tmp_path, "tag", "spec/v2")
    assert render.doc_version(tmp_path, docs["DOC-T08"], [ifs, xt]) == ("v2", "承認済", "spec/v2")
    assert render.doc_version(tmp_path, docs["DOC-T03"], [])[1] == "未着手"   # 結合テストの原本も無い


def test_前の版の形で結合テストから外部結合に数えた分がある外部結合テスト仕様書は作成中(tmp_path):
    import yaml
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    t8 = next(d for d in cat["documents"] if d["id"] == "DOC-T08")
    it = tmp_path / "docs/02-design/06-tests/integration-tests.yaml"
    it.parent.mkdir(parents=True)
    it.write_text("items:\n  - {id: IT-01, name: 送る, interfaces: [IF-01], patterns: []}\n", encoding="utf-8")
    _git_case(tmp_path, "init", "-q")
    _git_case(tmp_path, "add", "docs")
    _git_case(tmp_path, "commit", "-m", "設計")
    _git_case(tmp_path, "tag", "spec/v1")
    rel = "docs/02-design/06-tests/integration-tests.yaml"
    assert render.doc_version(tmp_path, t8, [rel]) == ("v2案", "作成中", "spec/v1")   # 承認のタグから変わっていなくても承認済にしない
