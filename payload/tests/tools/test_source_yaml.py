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
    rows = [{"round": 1, "no": 2, "what": "番号が無い", "policy": "修正する", "spread": "無"}]
    text, added = RM.analysis_text(tmp_path, [{"did": "DOC-D04", "rows": rows}], {"DOC-D04": (3, "頁")})
    assert added == 0
    assert yaml.safe_load(text)["items"] == [{"doc": "DOC-D04", "round": 1, "no": 2, "injected_phase": "前工程"}]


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
