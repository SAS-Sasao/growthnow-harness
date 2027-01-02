"""単体テスト仕様のケースの題（name）。単体テスト仕様書の「ケース」の欄に出る。

出どころの名前から欄を作ると、同じ出どころのケースが同じ文になり、出どころの無いケースは「—」になる。
何を確かめるかは題に 1 文で書き、project.yaml の checks.unit_case_title が error の案件では検査で止める。
既にある案件（書いていない）は止めず、直す件数を知らせる。
"""
import pathlib
import re

import pytest
import spec_check
from test_spec_check import OK_REQ, make

ROOT = pathlib.Path(__file__).resolve().parents[2]
STRICT = "project: {business: main}\nchecks: {glossary: warn, unit_case_title: error}\n"
OLD = "project: {business: main}\nchecks: {glossary: warn}\n"


def units(*rows: str) -> str:
    return "items:\n" + "".join(f"  - {r}\n" for r in rows)


def case(uid: str, name: str | None = None, fn: str = "FN-001", extra: str = "") -> str:
    title = "" if name is None else f"name: '{name}', "
    return f"{{id: {uid}, {title}fn: [{fn}], target: {{module: MD-01, function: RegisterOrder.execute}}, expected: b{extra}}}"


def run(tmp_path, project: str, files: dict[str, str], release: str | None = None):
    all_files = {**OK_REQ, **files}
    root = make(tmp_path, all_files)
    (root / "project.yaml").write_text(project, encoding="utf-8")
    return spec_check.run(root, release, False)


def u7(rep, level: str) -> list[dict]:
    return [i for i in rep.items if i["code"] == "U7" and i["level"] == level]


def messages(items: list[dict]) -> str:
    return "\n".join(f"{i['where']} {i['msg']}" for i in items)


def test_題が無いケースは_出どころがあっても止める(tmp_path):
    rep = run(tmp_path, STRICT, {"specs/unit/main/a.yaml": units(case("UT-001", extra=", from: 'RL-01#R1'"), case("UT-002", "数量 0 の注文は受け付けない"))})
    text = messages(u7(rep, "error"))
    assert "UT-001" in text and "UT-002" not in text and "specs/unit/main/a.yaml" in text


def test_40_字までは通し_41_字は止める(tmp_path):
    rep = run(tmp_path, STRICT, {"specs/unit/main/a.yaml": units(case("UT-001", "あ" * 40), case("UT-002", "い" * 41))})
    text = messages(u7(rep, "error"))
    assert "UT-002" in text and "UT-001" not in text and "40" in text


def test_同じ冊で題が重なれば止め_冊が違えば通す(tmp_path):
    """冊の分け方は単体テスト仕様書と同じ（fn の最初の値。無ければ対象のモジュール）。空白と全角・半角の違いだけの題も重なりと数える。"""
    rep = run(tmp_path, STRICT, {
        "specs/unit/main/a.yaml": units(case("UT-001", "数量 0 の注文は受け付けない"), case("UT-002", "数量　０の注文は受け付けない")),
        "specs/unit/main/b.yaml": units(case("UT-003", "数量 0 の注文は受け付けない", fn="FN-002"))})
    text = messages(u7(rep, "error"))
    assert "UT-001" in text and "UT-002" in text and "UT-003" not in text


def test_番号やエラーの記号や部品の名前だけの題は止める(tmp_path):
    rep = run(tmp_path, STRICT, {"specs/unit/main/a.yaml": units(
        case("UT-001", "FN-001"), case("UT-002", "400 VALIDATION_ERROR"), case("UT-003", "RegisterOrder.execute（MD-01）"),
        case("UT-004", "登録した注文は、受け付けの番号を返す"), case("UT-005", "123"))})
    text = messages(u7(rep, "error"))
    assert all(x in text for x in ("UT-001", "UT-002", "UT-003", "UT-005")) and "UT-004" not in text


def test_文でない題は止める(tmp_path):
    rep = run(tmp_path, STRICT, {"specs/unit/main/a.yaml": units(
        "{id: UT-001, name: [一, 二], fn: [FN-001], expected: b}", '{id: UT-002, name: "一行目\\n二行目", fn: [FN-001], expected: b}',
        "{id: UT-003, name: TBD, fn: [FN-001], expected: b}")})
    text = messages(u7(rep, "error"))
    assert all(x in text for x in ("UT-001", "UT-002", "UT-003"))


def test_題に番号やエラーの記号が混ざるだけなら_知らせて止めない(tmp_path):
    rep = run(tmp_path, STRICT, {"specs/unit/main/a.yaml": units(case("UT-001", "数量 0 は VALIDATION_ERROR にする"))}, release="spec")
    assert not u7(rep, "error")
    assert "UT-001" in messages(u7(rep, "info"))


def test_既にある案件は止めず_直す件数と切り替え方を知らせる(tmp_path):
    files = {"specs/unit/main/a.yaml": units(case("UT-001", extra=", from: 'RL-01#R1'"), case("UT-002", "い" * 41),
                                             case("UT-003", "同じ題にする"), case("UT-004", "同じ題にする"), case("UT-005", "FN-001"))}
    rep = run(tmp_path, OLD, files, release="spec")
    assert not u7(rep, "error") and not u7(rep, "warn")
    text = messages(u7(rep, "info"))
    assert "題が無い 1 件" in text and "40 字を超える 1 件" in text and "重なる 2 件" in text and "記号や部品の名前だけ 1 件" in text
    assert "unit_case_title: error" in text


def test_既にある案件で題が全部そろっていれば_何も知らせない(tmp_path):
    rep = run(tmp_path, OLD, {"specs/unit/main/a.yaml": units(case("UT-001", "数量 0 の注文は受け付けない"))})
    assert not [i for i in rep.items if i["code"] == "U7"]


def test_切り替えの欄の書き間違いは誤りにする(tmp_path):
    rep = run(tmp_path, OLD.replace("glossary: warn", "glossary: warn, unit_case_title: eror"),
              {"specs/unit/main/a.yaml": units(case("UT-001", "数量 0 の注文は受け付けない"))})
    assert "unit_case_title" in messages(u7(rep, "error"))


def test_新しい案件の定義は_初めから止める():
    import yaml
    text = (ROOT / "project.yaml").read_text(encoding="utf-8").replace('"{{', '"').replace('}}"', '"')
    assert yaml.safe_load(text)["checks"]["unit_case_title"] == "error"


def test_仕様書の冊の分け方は_重なりを見る分け方と同じ():
    import design_books
    import unit_title
    rows = [{"id": "UT-001", "fn": ["FN-002", "FN-003"]}, {"id": "UT-002", "fn": "FN-002"},
            {"id": "UT-003", "target": {"module": "MD-01"}}, {"id": "UT-004"}]
    model = design_books.Model.__new__(design_books.Model)
    model.units = rows
    model.name = lambda i: i
    assert {u["id"]: g["id"] for g in model.unit_groups() for u in g["units"]} == {u["id"]: unit_title.book_key(u) for u in rows}


def test_題を直しても_実行の記録の控えは変わらない(tmp_path):
    """題は確かめる中身ではない。題を書いた・直しただけで、実施済みの単体テストを「実施の後に仕様が変わった」にしない。"""
    import evidence_capture
    p = tmp_path / "specs/unit/main/a.yaml"
    p.parent.mkdir(parents=True)
    p.write_text(units("{id: UT-001, expected: b}"), encoding="utf-8")
    before = evidence_capture.unit_shas(tmp_path)
    p.write_text(units("{id: UT-001, name: 数量 0 の注文は受け付けない, expected: b}"), encoding="utf-8")
    assert evidence_capture.unit_shas(tmp_path) == before
    p.write_text(units("{id: UT-001, expected: c}"), encoding="utf-8")
    assert evidence_capture.unit_shas(tmp_path) != before


def examples(head: str) -> list[str]:
    text = (ROOT / ".claude/skills/test-plan/SKILL.md").read_text(encoding="utf-8")
    section = text.split("## ケースの題（name）")[1].split("\n## ")[0]
    part = section.split(f"{head}\n")[1].split("\n\n")[0]
    return re.findall(r"^- `([^`]+)`", part, re.M)


def test_書き方の例の良い題は通り_悪い題は止まるか知らせる():
    import unit_title
    good, bad = examples("良い例:"), examples("悪い例:")
    assert len(good) >= 3 and len(bad) >= 3
    ut = {"id": "UT-001", "target": {"module": "MD-13", "function": "RegisterOrder.execute"}}
    for title in good:
        assert not unit_title.faults({**ut, "name": title}) and not unit_title.mentions({**ut, "name": title}), title
    assert any(unit_title.faults({**ut, "name": t}) or unit_title.mentions({**ut, "name": t}) for t in bad)


def test_題の書き方は_担当の定義と書き方の見本から引ける():
    for rel in (".claude/agents/test-designer.md", ".claude/skills/design-docs/references/schemas.md"):
        assert "ケースの題" in (ROOT / rel).read_text(encoding="utf-8"), rel
    assert "unit_case_title" in (ROOT.parent / "docs/guide-design.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("project", [OLD, OLD.replace("glossary: warn", "glossary: warn, unit_case_title: warn")], ids=["欄が無い", "warn"])
def test_止めない案件は_凍結に掛けても題の不足で止まらない(tmp_path, project):
    """題も出どころも無いケースがある前からの案件を、版を上げた直後の凍結で止めない。"""
    files = {"specs/unit/main/a.yaml": units(case("UT-001"), case("UT-002", "数量 0 の注文は受け付けない"))}
    rep = run(tmp_path, project, files, release="spec")
    assert not u7(rep, "error") and not u7(rep, "warn")
    assert "UT-001" in messages(u7(rep, "info"))


@pytest.mark.parametrize("title", ["ここに名前を書く", "未定", "未定。", "（未定）", "tbd"])
def test_仮の題は_題が無いと数える(tmp_path, title):
    rep = run(tmp_path, STRICT, {"specs/unit/main/a.yaml": units(case("UT-001", title))})
    assert "UT-001" in messages(u7(rep, "error"))


def test_題の長さは_半角を_0_5_字と数える(tmp_path):
    rep = run(tmp_path, STRICT, {"specs/unit/main/a.yaml": units(
        case("UT-001", "Rejects an order when the quantity is zero"), case("UT-002", "a" * 80), case("UT-003", "b" * 81),
        case("UT-004", "あ" * 39 + "ab"), case("UT-005", "い" * 40 + "c"))})
    text = messages(u7(rep, "error"))
    assert "UT-003" in text and "UT-005" in text
    assert not [x for x in ("UT-001", "UT-002", "UT-004") if x in text]
