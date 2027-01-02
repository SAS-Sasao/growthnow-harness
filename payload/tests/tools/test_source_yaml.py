"""原本を読む入口（tools/source_yaml.py）: キーは書かれた字のまま文字で読む。

YAML 1.1 の読み手は `no:`・`yes:`・`on:`・`off:` のキーを真偽値にする。道具は "no" で探すので、番号の列が客先向けの表から黙って消え、
行を書き戻す道具は原本の `no:` を `false:` に書き換えて保存していた。
ここの原本は、人が手で書く形の文字のまま置く（yaml.safe_dump を通すとキーに引用符が付き、この誤りが見えない）。
"""
import re
from datetime import date

import pytest
import yaml

from test_render import make, one

MIGRATION = """\
meta: {title: 移行設計}
policy: {approach: 一括, text: 変換は置き場で行う, plan: [MP-01]}
tools:
  - {id: MIG-01, name: 読み込み, kind: 抽出, input: CSV, output: 置き場}
  - {id: MIG-02, name: 変換, kind: 変換, input: 置き場, output: 変換済み}
steps:
  - {no: "1", what: 旧のデータを読み込む, tools: [MIG-01], time: 2 時間}
  - no: 2
    what: 新しい形に変換する
    tools: [MIG-02]
    time: 手順 1 の後に 8 時間
"""
GLOSSARY = """\
items:
  - id: TM-001
    term: 受注
    definition: 注文を受け付けて登録した記録
    examples: {yes: 電話で受けた注文を登録したもの, no: 送っていない注文}
    status: 確定
"""


def cells(row: str) -> list[str]:
    return [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]


def test_手で書いた移行設計の手順の番号が_描いた移行設計書の表に出る(tmp_path):
    import render
    root = make(tmp_path, {"docs/02-design/08-migration/migration-design.yaml": MIGRATION})
    render.render(root, root / "deliverables", today="2026-12-25")
    page = one(root / "deliverables", "DOC-D04", "html").read_text(encoding="utf-8")
    table = next(t for t in re.findall(r"<table.*?</table>", page, re.S) if "旧のデータを読み込む" in t)
    head, *rows = [cells(r) for r in re.findall(r"<tr.*?</tr>", table, re.S)]
    assert head[0] == "段"
    assert [(r[0], r[1]) for r in rows] == [("1", "旧のデータを読み込む"), ("2", "新しい形に変換する")]


def test_手で書いた用語集の_当てはまる例と当てはまらない例が正しい見出しで出る(tmp_path):
    import render
    root = make(tmp_path, {"docs/01-requirements/shared/glossary.yaml": GLOSSARY})
    render.render(root, root / "deliverables", today="2026-12-25")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", one(root / "deliverables", "DOC-X02", "html").read_text(encoding="utf-8")))
    assert re.search(r"当てはまる例\W{0,5}電話で受けた注文を登録したもの", text)
    assert re.search(r"当てはまらない例\W{0,5}送っていない注文", text)


def test_番号の列の見出しは原本の種類ごとに引く_用語集の例の見出しを番号に使わない(tmp_path):
    import render
    from docx import Document
    root = make(tmp_path, {"docs/02-design/08-migration/migration-design.yaml": MIGRATION,
                           "docs/01-requirements/shared/glossary.yaml": GLOSSARY})   # 目録を Word で出す形にする
    cat = root / "docs/documents.yaml"
    cat.write_text(cat.read_text(encoding="utf-8").replace("formats: [html]\n    template: 仮の様式", "formats: [html, docx]\n    template: 仮の様式"),
                   encoding="utf-8")   # 用語集も Word で出す
    render.render(root, root / "deliverables", today="2026-12-25")
    tables = [[[c.text for c in r.cells] for r in t.rows] for t in Document(one(root / "deliverables", "DOC-D04", "docx")).tables]
    steps = next(t for t in tables if any("旧のデータを読み込む" in r for r in t))
    assert steps[0][0] == "段" and [r[0] for r in steps[1:]] == ["1", "2"]
    words = Document(one(root / "deliverables", "DOC-X02", "docx"))
    text = "\n".join([p.text for p in words.paragraphs] + [c.text for t in words.tables for r in t.rows for c in r.cells])
    assert "当てはまる例: 電話で受けた注文" in text and "当てはまらない例: 送っていない注文" in text
    assert render.LABELS["no"] == "番号"   # ほかの原本の no


def test_発注元の様式に流し込む文書でも_見出しは原本の種類ごとに引く(tmp_path):
    import render
    from docx import Document
    root = make(tmp_path, {"docs/02-design/08-migration/migration-design.yaml": MIGRATION,
                           "docs/01-requirements/shared/glossary.yaml": GLOSSARY})
    d = root / "docs/templates"
    d.mkdir(parents=True)
    form = Document()
    form.add_heading("用語", level=1)
    form.add_heading("移行の手順", level=1)
    form.save(str(d / "customer.docx"))
    (d / "templates.yaml").write_text("""\
documents:
  - id: DOC-R03-C1
    name: 発注元の様式
    stage: 要件定義
    formats: [docx]
    form: {file: docs/templates/customer.docx, kind: docx, top: 1, depth: 1}
    parts:
      - {part: "1", name: 用語, heading: 用語, expects: [docs/01-requirements/shared/glossary.yaml]}
      - {part: "2", name: 移行の手順, heading: 移行の手順, expects: [docs/02-design/08-migration/migration-design.yaml]}
""", encoding="utf-8")
    render.render(root, root / "deliverables", today="2026-12-25")
    doc = Document(one(root / "deliverables", "DOC-R03-C1", "docx"))
    text = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    assert "当てはまる例: 電話で受けた注文" in text and "当てはまらない例: 送っていない注文" in text
    steps = next([[c.text for c in r.cells] for r in t.rows] for t in doc.tables if any("旧のデータを読み込む" in c.text for r in t.rows for c in r.cells))
    assert steps[0][0] == "段" and [r[0] for r in steps[1:]] == ["1", "2"]


def test_見出しから用語集の当てはまらない例を取り込める(tmp_path):
    import doc_import as DI
    root = make(tmp_path, {"docs/01-requirements/shared/glossary.yaml": GLOSSARY})
    heads = DI.Mapper(root).head_keys
    assert "no" in heads["当てはまらない例"] and "yes" in heads["当てはまる例"]


def test_キーは書かれた字のまま文字で読む():
    import source_yaml
    text = "no: 1\nYes: 2\non: 3\nOFF: 4\ntrue: 5\nrow: {no: 6, 'yes': 7}\nlist:\n  - no: 8\n"
    want = {"no": 1, "Yes": 2, "on": 3, "OFF": 4, "true": 5, "row": {"no": 6, "yes": 7}, "list": [{"no": 8}]}
    assert source_yaml.safe_load(text) == want
    for loader in (source_yaml.SafeLoader, source_yaml.CSafeLoader):   # 読み手を名指ししても同じ
        assert source_yaml.load(text, Loader=loader) == want


def test_値の読み方は今までと同じ():
    import source_yaml
    text = ("a: [true, false, yes, no, on, off, 'no', ~, 1, 1.5, 0o7, 2026-12-25]\nb: no\nc: &x {k: yes}\nd: {<<: *x, m: off}\n"
            "0: 数のキー\n1.5: 小数のキー\n2026-12-25: 日付のキー\n? {}\n")
    text = text.replace("? {}\n", "")
    got, before = source_yaml.safe_load(text), yaml.safe_load(text)
    assert repr(got) == repr(before)   # True と 1 は等しいので、型まで見る
    assert got["b"] is False and got["a"][0] is True and got[0] == "数のキー" and got[date(2026, 12, 25)] == "日付のキー"


def test_別名で使い回した字は_キーでは文字_値では真偽値():
    import source_yaml
    assert source_yaml.safe_load("&a no: *a\n") == {"no": False}


def test_読めない原本の誤りの文は今までと同じ():
    import source_yaml
    bad = "a: [1, 2\nb: 3\n"
    with pytest.raises(yaml.YAMLError) as before:
        yaml.safe_load(bad)
    with pytest.raises(source_yaml.YAMLError) as now:
        source_yaml.safe_load(bad)
    assert str(now.value) == str(before.value)


# ---------------------------------------------------------------- 原本へ書き戻す道具が、キーを書き換えない
def test_レビューの社内の記録に手で書いた番号の行を_二重にせず番号を残す(tmp_path):
    import review_metrics as RM
    p = tmp_path / RM.ANALYSIS
    p.parent.mkdir(parents=True)
    p.write_text("sizes: {}\nitems:\n  - {doc: DOC-D04, round: 1, no: 2, injected_phase: 前工程}\n", encoding="utf-8")
    rows = [{"round": 1, "no": n, "what": "番号が無い", "policy": "修正する", "spread": "無"} for n in (2, 5)]   # 2 は手で書いた行がある
    text, added = RM.analysis_text(tmp_path, [{"did": "DOC-D04", "rows": rows}])
    assert added == 1
    items = yaml.safe_load(text)["items"]
    assert items[0] == {"doc": "DOC-D04", "round": 1, "no": 2, "injected_phase": "前工程"} and [x["no"] for x in items] == [2, 5]


def test_問合せの候補の例のキーが_問合せ一覧で化けない(tmp_path):
    import inquiries as INQ
    p = tmp_path / INQ.CAND_DIR / "a.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("items:\n  - {id: C-XX-01, question: 数えるか, examples: {yes: 数える, no: 数えない}}\n", encoding="utf-8")
    INQ.merge(tmp_path, False)
    got = yaml.safe_load((tmp_path / INQ.INQ_FILE).read_text(encoding="utf-8"))["items"]
    assert got[0]["examples"] == {"yes": "数える", "no": "数えない"}


def test_WBS_の行に手順を足しても_行のほかのキーは化けない():
    import review_sheet as RS
    import source_yaml
    text = "wbs:\n  items:\n    - {key: A, name: 設計, no: 3}\n    - {key: B, name: 実装}\n"
    row = source_yaml.safe_load(text)["wbs"]["items"][0]
    new = RS.write_wbs(text, {0: {**row, "steps": [{"name": "直す"}]}})
    assert "false" not in new and yaml.safe_load(new)["wbs"]["items"][0]["no"] == 3


def test_見積の節を書き直しても_キーは化けない(tmp_path):
    import estimate as E
    p = tmp_path / "plan.yaml"
    p.write_text("meta: {title: 見積もり}\nrates:\n  no: 3\n  a: 1\n", encoding="utf-8")
    E.write_sections(p, {"rates": E.load(p)["rates"]})
    assert "False" not in p.read_text(encoding="utf-8")
    assert E.load(p)["rates"] == {"no": 3, "a": 1}


def test_直しを用語集の当てはまらない例へ書き戻せる():
    import doc_import as DI
    new = DI.set_values(GLOSSARY, [(["items", 0, "examples", "no"], "取り消した注文")])
    assert new == GLOSSARY.replace("送っていない注文", "取り消した注文")


# ---------------------------------------------------------------- 書いた後の確かめ。読む入口がまた壊れても、化けたキーを原本に残さない
@pytest.fixture
def old_reader(monkeypatch):
    """読む入口が元に戻った（キーが真偽値になる）とき。1 段めの守りを外し、書く前の確かめだけで止まるかを見る。"""
    import source_yaml
    monkeypatch.setattr(source_yaml, "safe_load", yaml.safe_load)


def test_書く前と比べて_true_false_のキーが増えたら断る():
    import source_yaml
    ok = "items:\n  - {no: 1, done: true, 'false': x}   # false: は注記\n"
    source_yaml.check_keys(ok, ok.replace("no: 1", "no: 2"), "a.yaml")
    source_yaml.check_keys("false: 1\n", "false: 2\n", "a.yaml")   # 前からあるキーは、直す別の仕事
    for key in ("false", "False", "true", "TRUE"):
        with pytest.raises(ValueError, match="a.yaml.*2 行"):
            source_yaml.check_keys(ok, ok.replace("no: 1", f"{key}: 1"), "a.yaml")


def test_前の版で化けたキーが残る原本は_跡を消さずに断り_先に直すよう言う():
    """引用符なしの false は、読んで書き戻すと 'false'（文字）になる。元のキーに戻らないまま、Y7 の知らせだけが消える。"""
    import source_yaml
    for after in ("'false': 1\n", "a: 1\n"):
        with pytest.raises(ValueError, match="a.yaml.*1 行の false.*先に.*Y7"):
            source_yaml.check_keys("false: 1\n", after, "a.yaml")


def test_レビューの社内の記録に化けた番号が残っていれば書かない(tmp_path):
    import review_metrics as RM
    p = tmp_path / RM.ANALYSIS
    p.parent.mkdir(parents=True)
    p.write_text("sizes: {}\nitems:\n  - {doc: DOC-D04, round: 1, false: 2, injected_phase: 前工程}\n", encoding="utf-8")
    rows = [{"round": 1, "no": 2, "what": "番号が無い", "policy": "修正する", "spread": "無"}]
    with pytest.raises(ValueError, match="Y7"):
        RM.analysis_text(tmp_path, [{"did": "DOC-D04", "rows": rows}])


def test_WBS_の行に化けたキーが残っていれば書かない():
    import review_sheet as RS
    import source_yaml
    text = "wbs:\n  items:\n    - {key: A, false: 3}\n"
    with pytest.raises(ValueError, match="Y7"):
        RS.write_wbs(text, {0: {**source_yaml.safe_load(text)["wbs"]["items"][0], "steps": [{"name": "直す"}]}})


def test_問合せの候補に化けたキーが残っていれば_書かず候補も消さない(tmp_path):
    import inquiries as INQ
    p = tmp_path / INQ.CAND_DIR / "a.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("items:\n  - {id: C-XX-01, question: 数えるか, examples: {false: 数えない}}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="a.yaml.*2 行の false.*先に"):
        INQ.merge(tmp_path, False)
    assert p.exists() and not (tmp_path / INQ.INQ_FILE).exists()


def test_レビューの社内の記録_化けた行は書かない(tmp_path, old_reader):
    import review_metrics as RM
    p = tmp_path / RM.ANALYSIS
    p.parent.mkdir(parents=True)
    p.write_text("sizes: {}\nitems:\n  - {doc: DOC-D04, round: 1, no: 2}\n", encoding="utf-8")
    rows = [{"round": 1, "no": 5, "what": "番号が無い", "policy": "修正する", "spread": "無"}]
    with pytest.raises(ValueError, match="false"):
        RM.analysis_text(tmp_path, [{"did": "DOC-D04", "rows": rows}])


def test_問合せの候補_化けた行は書かず候補も消さない(tmp_path, old_reader):
    import inquiries as INQ
    p = tmp_path / INQ.CAND_DIR / "a.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("items:\n  - {id: C-XX-01, question: 数えるか, examples: {no: 数えない}}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="false"):
        INQ.merge(tmp_path, False)
    assert p.exists() and not (tmp_path / INQ.INQ_FILE).exists()


def test_WBS_の行_化けた行は書かない(old_reader):
    import review_sheet as RS
    text = "wbs:\n  items:\n    - {key: A, no: 3}\n"
    with pytest.raises(ValueError, match="false"):
        RS.write_wbs(text, {0: {**yaml.safe_load(text)["wbs"]["items"][0], "steps": [{"name": "直す"}]}})


def test_見積の節_化けた節は書かない(tmp_path, old_reader):
    import estimate as E
    p = tmp_path / "plan.yaml"
    text = "meta: {title: 見積もり}\nrates:\n  no: 3\n"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="False"):
        E.write_sections(p, {"rates": E.load(p)["rates"]})
    assert p.read_text(encoding="utf-8") == text


def test_案から書き戻す道具の共通の置き換えも_化けた原本を書かない(tmp_path):
    import import_base as IB
    p = tmp_path / "a.yaml"
    p.write_text("no: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="false"):
        IB.swap(p, "no: 1\n", "false: 1\n")
    assert p.read_text(encoding="utf-8") == "no: 1\n" and list(tmp_path.iterdir()) == [p]


# ---------------------------------------------------------------- 前の版で書き換わった原本を見つける（Y7）
def y7(tmp_path, text: str) -> list[dict]:
    import spec_check
    from test_spec_check import OK_REQ, R
    from test_spec_check import make as project
    root = project(tmp_path, {**OK_REQ, R("glossary.yaml"): text})
    return [i for i in spec_check.run(root, None, False).items if i["code"] == "Y7"]


def test_前の版で書き換わったキーを_行と元のキーの見込みつきで知らせ_書き戻さない(tmp_path):
    text = "items:\n  - id: TM-001\n    term: 受注\n    examples:\n      true: 数える\n      false: 数えない\n"
    got = y7(tmp_path, text)
    assert [i["level"] for i in got] == ["warn", "warn"]
    assert "5 行" in got[0]["msg"] and "yes か on" in got[0]["msg"]
    assert "6 行" in got[1]["msg"] and "no か off" in got[1]["msg"]
    assert got[0]["where"].endswith("glossary.yaml")
    assert "同じ番号の空の行" in got[1]["msg"] and "同じ番号" not in got[0]["msg"]   # no を直すと、取り込みが足した行と番号が重なる
    assert next(tmp_path.rglob("glossary.yaml")).read_text(encoding="utf-8") == text


def test_値や注記や引用符の付いたキーの_true_false_は知らせない(tmp_path):
    assert y7(tmp_path, 'items:\n  - {id: TM-001, term: 受注, done: true, "false": x, no: y}   # true: 注記\n'
                        "    # false: 注記\n") == []
