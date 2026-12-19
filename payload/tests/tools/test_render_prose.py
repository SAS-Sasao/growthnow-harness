"""前提・制約・目的のような「文で読む項目」は箇条書きの文で出し、ID と属性を比べる項目は表のまま出すこと（HTML・Word 共通の判断）。"""
import render

ASSUME = [{"text": "倉庫管理のシステムは既存のものを使い続ける", "source": ["RFP-028", "RFP-037"], "question": ["Q-04"]},
          {"text": "予算の上限は提示されない", "source": ["RFP-072"]}]
OUT = [{"item": "仕入と買掛", "reason": "RFP §2.2 で別の案件", "source": ["RFP-026"]}]
DATES = [{"what": "RFP の発行日", "date": "2027-01-10", "source": ["RFP-002"]}]
TEAM = [{"role": "PM", "who": "SH-16", "duty": "計画と日程の管理", "inquiry": ["INQ-033"]}]
ISSUES = [{"id": "RK-01", "kind": "リスク", "text": "回答が遅れる", "impact": "中", "likelihood": "中", "due": "TBD", "owner": "SH-16"}]


def test_文_1_つと出典だけの行は文_ID_と属性を持つ行は表():
    assert render.prose_mode("assumptions", ASSUME)
    assert render.prose_mode("in_scope", [{"item": "受注の登録と画面", "source": ["RQ-005"]}])
    assert render.prose_mode("out_of_scope", OUT)                  # 前提・除外の類は、理由の文が付いても文
    assert not render.prose_mode("dates", DATES)                   # 日付という属性を比べる
    assert not render.prose_mode("team", TEAM)                     # 役割・担当・役目
    assert not render.prose_mode("items", ISSUES)                  # ID と影響・期限・担当
    assert not render.prose_mode("misc", OUT)                      # 前提の類でない項目に文が 2 つ → 表
    assert not render.prose_mode("x", [{"a": "短い", "b": 1}])


def test_目録の章と_YAML_の_meta_の_as_で上書きできる_YAML_が勝つ():
    part = {"part": "1", "as": {"dates": "prose", "assumptions": "table"}}
    assert render.prose_mode("dates", DATES, part)
    assert not render.prose_mode("assumptions", ASSUME, part)
    assert render.prose_mode("team", TEAM, {"as": "prose"})       # 章の全部
    doc = {"meta": {"as": {"assumptions": "prose"}}}
    assert render.prose_mode("assumptions", ASSUME, part, doc)


def test_文は箇条書き_出典と未決は文の後ろに小さなリンク_TBD_は太字と下線():
    render.LINKS.start("t.html")
    h = render.prose(ASSUME + [{"text": "締めの日は TBD", "inquiry": ["INQ-001"]}])
    assert h.startswith('<ul class="prose">') and h.count("<li") == 3 and "<table" not in h
    # 根拠は ID でなく文書の名前と節（オーナー 2026-12-20）。ID はリンクの title に残す
    assert '根拠: <span class="refgrp"><a class="ref" href="#id-RFP-028" title="RFP-028・RFP-037">RFP</a>' in h
    assert '<a class="pref" href="#id-Q-04">Q-04</a>' in h and ">RFP-028<" not in h
    assert h.index("既存のものを使い続ける") < h.index("根拠")      # 名前（文）が主・根拠は従
    assert '<b class="tbd">TBD</b>' in h
    h2 = render.prose(OUT)
    assert '<span class="pextra">理由: RFP §2.2 で別の案件</span>' in h2


def test_HTML_の章では前提は文_日付は表(tmp_path):
    from test_render import make, one
    root = make(tmp_path, {"docs/01-requirements/04-plan/plan.yaml": """
        meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}]}
        assumptions:
          - {text: 倉庫管理のシステムは既存のものを使い続ける, source: [RFP-028]}
        dates:
          - {what: RFP の発行日, date: "2027-01-10", source: [RFP-002]}
    """})
    out = tmp_path / "out"
    render.render(root, out, today="2026-12-19")
    h = one(out, "DOC-P01", "html").read_text(encoding="utf-8")
    a = h.index(">前提</h4>")
    assert h.index('<ul class="prose">', a) < h.index(">日付</h4>")
    assert h.index('<div class="table-wrap', h.index(">日付</h4>")) > h.index(">日付</h4>")
    assert "ul.prose" in (out / "assets/doc.css").read_text(encoding="utf-8")


def test_Word_でも同じ判断で箇条書きの文():
    from docx import Document
    d = Document()
    render.prose_docx(d, ASSUME)
    ps = [p for p in d.paragraphs if p.text]
    assert len(ps) == 2 and ps[0].style.name == "List Bullet" and ps[0].text.startswith("倉庫管理")
    assert "RFP-028 RFP-037" in ps[0].text and "Q-04" in ps[0].text


def test_文の後ろの_ID_は空白で区切る_区切りが無いとモバイルで折り返せず横にはみ出す():
    h = render.prose(ASSUME)
    assert '</span> <a class="pref"' in h and '</a><a class="pref"' not in h and '</span><a class="pref"' not in h
