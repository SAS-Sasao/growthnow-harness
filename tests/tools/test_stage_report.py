"""tools/stage_report.py（テスト結果報告書 DOC-T21 の集計・検査・Excel。内の輪）。"""
import sys
import textwrap
import types

import pytest
import stage_report as SR
import yaml

BASE = {
    "defect_source": "外部の台帳",
    "stages": [{"level": "結合テスト", "verdict": "合格", "judged_on": "2028-03-10", "judged_by": "責任者",
                "exit": [{"num": 1, "result": "満たす", "evidence": "成績書"}],
                "counts": {"planned": 3, "done": 3, "ok": 3, "place": "手の記録", "counted_on": "2028-03-09", "counted_by": "担当"},
                "external_defects": {"place": "一覧", "counted_on": "2028-03-09", "counted_by": "担当",
                                     "counts": [{"severity": "重大", "total": 1, "open": 0}]}}]}
PLAN = {"levels": [{"name": "結合テスト", "exit": ["全部を実行した"]}], "defects": {"severity": [{"level": "重大"}]}}


def found(doc=None, plan=None, counted=None, kickoff=None, own=None, **stage):
    doc = yaml.safe_load(yaml.safe_dump(doc or BASE, allow_unicode=True))
    for k, v in stage.items():
        doc["stages"][0].pop(k, None) if v is None else doc["stages"][0].__setitem__(k, v)
    return [(lv, code, msg) for lv, code, _, msg in SR.check_doc(doc, plan or PLAN, counted or {}, kickoff, own)]


def errs(**kw):
    return [f"{c} {m}" for lv, c, m in found(**kw) if lv == "error"]


def test_終了基準は並びならそのまま_文なら句点と改行で1件ずつに分ける():
    assert SR.exit_items({"exit": ["a", " b "]}) == ["a", "b"]
    assert SR.exit_items({"exit": "全部の観点を確かめた。性能の目標を満たす。"}) == ["全部の観点を確かめた", "性能の目標を満たす"]
    assert SR.exit_items({"exit": "一つ目\n二つ目"}) == ["一つ目", "二つ目"]
    assert SR.exit_items({}) == []


def test_そろった段は通る():
    assert found() == []


def test_まだ判定していない段は落とさない():
    assert errs(verdict="", exit=None, external_defects=None, counts=None) == []


def test_計画に無い段と_知らない判定は落ちる():
    assert "TR1" in errs(level="別のテスト")[0]
    assert "判定" in errs(verdict="OK")[0]


def test_判定した段は_終了基準の全件に結果と根拠が要る():
    assert any("1" in e and "結果が無い" in e for e in errs(exit=[]))
    assert any("根拠" in e for e in errs(exit=[{"num": 1, "result": "満たす"}]))
    assert any("計画に無い" in e for e in errs(exit=[{"num": 1, "result": "満たす", "evidence": "x"}, {"num": 2, "result": "満たす", "evidence": "x"}]))


@pytest.mark.parametrize("result", ["満たさない", "未確認"])
def test_満たさない基準があるのに合格は落ちる(result):
    row = {"num": 1, "result": result, "evidence": "x", "reason": "r", "accepted_by": "責任者", "accepted_on": "2028-03-10"}
    assert any(e.startswith("TR2") for e in errs(exit=[row]))
    assert errs(exit=[row], verdict="条件付き合格") == []
    assert errs(exit=[row], verdict="不合格") == []


@pytest.mark.parametrize("key", ["judged_on", "judged_by"])
def test_判定した人と日が無いと落ちる(key):
    assert any(e.startswith("TR2") for e in errs(**{key: ""}))


def test_記録の無い段は_場所と日と人を添えた件数があれば数えたとみなす():
    assert any(e.startswith("TR3") for e in errs(counts=None))
    assert any("数えた人" in e for e in errs(counts={"planned": 3, "done": 3, "ok": 3, "place": "x", "counted_on": "2028-03-09"}))


def test_実施と合格の数の大小が合わないと落ちる():
    assert any("合わない" in e for e in errs(counts={**BASE["stages"][0]["counts"], "ok": 4}))


def test_残る不具合は1件ずつ_業務への影響と回避策と受け入れた人と日が要る():
    ext = {**BASE["stages"][0]["external_defects"], "counts": [{"severity": "重大", "total": 3, "open": 2}]}
    assert any("2 件" in e and "TR5" in e for e in errs(external_defects=ext))
    row = {"defect": "D-1", "impact": "印刷がずれる", "workaround": "画面で見る", "accepted_by": "責任者", "accepted_on": "2028-03-10", "count": 2}
    assert errs(external_defects=ext, remaining=[row]) == []
    assert any("回避策" in e for e in errs(external_defects=ext, remaining=[{**row, "workaround": ""}]))


def test_重要度の行が計画とそろわないと落ちる():
    ext = {**BASE["stages"][0]["external_defects"], "counts": [{"severity": "軽微", "total": 1, "open": 0}]}
    assert any("重大" in e for e in errs(external_defects=ext))


def test_残りが総数より多いと落ちる():
    ext = {**BASE["stages"][0]["external_defects"], "counts": [{"severity": "重大", "total": 1, "open": 2}]}
    assert any("合わない" in e for e in errs(external_defects=ext))


def test_こちらの台帳は_台帳ができるまで未集計とする():
    doc = {**BASE, "defect_source": "こちらの台帳"}
    assert any("未集計" in e for e in errs(doc=doc, external_defects=None))
    assert errs(doc=doc, external_defects=None, own={"結合テスト": [{"severity": "重大", "total": 1, "open": 0}]}) == []


def test_こちらの台帳に行があるのに外部の台帳を選ぶと落ちる():
    assert any("混ぜ" in e for e in errs(own={"結合テスト": [{"severity": "重大", "total": 1, "open": 0}]}))


def test_不具合の台帳の選び方が無いと落ちる():
    assert any("defect_source" in e for e in errs(doc={"stages": BASE["stages"]}))


def test_ツールの名前は原本に書かず_PJ_開始前の取り決めを指す():
    ext = {**BASE["stages"][0]["external_defects"], "tool": "ツール A"}
    assert any("取り決め" in e for e in errs(external_defects=ext))
    assert [c for lv, c, _ in found(kickoff={"tools": {"pm": {"name": ""}}}) if lv == "warn"] == ["TR4"]
    assert found(kickoff={"tools": {"pm": {"name": "ツール A"}}}) == []


def test_不具合が0件の段は_疑って確かめた記録が無いと警告する():
    ext = {**BASE["stages"][0]["external_defects"], "counts": [{"severity": "重大", "total": 0, "open": 0}]}
    got = found(external_defects=ext)
    assert [(lv, c) for lv, c, _ in got] == [("warn", "TR6")]
    assert found(external_defects=ext, zero_check="観点表を発注元と読み合わせ、抜けが無いことを確かめた") == []


def test_実行の記録の件数は_成績書の道具の口から数える(tmp_path, monkeypatch):
    """evidence_book の load_spec・load_runs・results と同じ形の代わりを置く。無い案件は None（未集計）。"""
    monkeypatch.setitem(sys.modules, "evidence_book", None)
    assert SR.record_counts(tmp_path, "結合テスト") is None
    eb = types.SimpleNamespace(
        EVIDENCE="out/evidence", load_spec=lambda root, level: [{"id": "IT-01"}] if level == "内部結合" else [], load_runs=lambda d: [{"name": "回1"}],
        results=lambda root, spec, runs: {("IT-01", "P1"): {"verdict": "OK", "run": {}}, ("IT-01", "P2"): {"verdict": "NG", "run": {}},
                                          ("IT-01", "P3"): {"verdict": "未実施", "run": None}, ("IT-01", "P4"): {"verdict": "保留", "run": {}}})
    monkeypatch.setitem(sys.modules, "evidence_book", eb)
    assert SR.record_counts(tmp_path, "結合テスト") == {"planned": 4, "done": 2, "ok": 1, "ng": 1, "hold": 1, "runs": ["回1"]}
    assert SR.record_counts(tmp_path, "総合テスト") is None
    eb.load_runs = lambda d: []
    assert SR.record_counts(tmp_path, "結合テスト") is None


def test_下書きは_計画の段と終了基準から起こし_ある原本は書き換えない(tmp_path):
    p = tmp_path / SR.PLAN
    p.parent.mkdir(parents=True)
    p.write_text(yaml.safe_dump(PLAN, allow_unicode=True), encoding="utf-8")
    assert SR.main(["init", "--root", str(tmp_path)]) == 0
    text = (tmp_path / SR.FILE).read_text(encoding="utf-8")
    d = yaml.safe_load(text)
    assert [s["level"] for s in d["stages"]] == ["結合テスト"] and d["stages"][0]["exit"] == [{"num": 1, "result": "", "evidence": ""}]
    assert SR.main(["init", "--root", str(tmp_path)]) == 0 and (tmp_path / SR.FILE).read_text(encoding="utf-8") == text
    assert [r for r in SR.check(tmp_path) if r[0] == "error"] == []


def test_Excel_は判定を先頭に置き_未集計は未集計と出す(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    doc = {"defect_source": "こちらの台帳", "stages": [{"level": "結合テスト", "verdict": ""}]}
    for rel, d in ((SR.PLAN, PLAN), (SR.FILE, doc)):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    files, _ = SR.build(tmp_path, {"id": "DOC-T21", "name": "テスト結果報告書"}, tmp_path / "o", "2028-03-10", "v1案", "試し")
    wb = openpyxl.load_workbook(files[0])
    names = [n.split(".", 1)[-1] for n in wb.sheetnames]
    assert names[1:7] == ["判定", "終了基準", "実施と合格の数", "不具合", "計画との差", "教訓"]
    text = lambda name: "\n".join(str(c.value) for r in next(w for w in wb if w.title.endswith(name)).iter_rows() for c in r if c.value)   # noqa: E731
    assert "未判定" in text("判定") and "未集計" in text("実施と合格の数") and "未集計" in text("不具合")


def test_使い方の文に原本の場所が出る():
    assert SR.FILE in textwrap.dedent(SR.__doc__) and SR.COUNTS in SR.__doc__


@pytest.mark.parametrize("key", ["reason", "accepted_by", "accepted_on"])
def test_満たさない基準を残して進めるには_理由と受け入れた人と日が要る(key):
    row = {"num": 1, "result": "満たさない", "evidence": "記録", "reason": "次の段で確かめる", "accepted_by": "責任者", "accepted_on": "2028-03-10"}
    base = [e for e in errs(verdict="条件付き合格", exit=[row]) if e.startswith("TR2")]
    assert base == []
    assert any(e.startswith("TR2") for e in errs(verdict="条件付き合格", exit=[{**row, key: ""}]))


# ---------------------------------------------------------------- 合格に届かない件数で合格にしない
HAND = BASE["stages"][0]["counts"]


def test_計画100件で1件しか実施せず合格0件の段は_合格にできない():
    assert any(e.startswith("TR3") and "100 件" in e for e in errs(counts={**HAND, "planned": 100, "done": 1, "ok": 0}))


def test_実行の記録で不合格と保留と未実施が残る段は_合格にできない():
    rec = {"結合テスト": {"level": "結合テスト", "planned": 10, "done": 4, "ok": 1, "ng": 3, "hold": 2, "runs": ["回1"]}}
    assert any(e.startswith("TR3") and "未実施 4・不合格 3・保留 2" in e for e in errs(counts=None, counted=rec))


@pytest.mark.parametrize("verdict", ["合格", "条件付き合格"])
def test_計画が0件の段は_合格にできない(verdict):
    assert any(e.startswith("TR3") and "0 件" in e for e in errs(verdict=verdict, counts={**HAND, "planned": 0, "done": 0, "ok": 0}))


@pytest.mark.parametrize("verdict", ["合格", "条件付き合格"])
def test_終了基準が1件も無い段は_合格にできない(verdict):
    plan = {**PLAN, "levels": [{"name": "結合テスト", "exit": []}]}
    assert any("終了基準を先に決める" in e for e in errs(plan=plan, verdict=verdict, exit=[]))


def test_終了基準の番号が重なると落ちる():
    row = {"num": 1, "result": "満たす", "evidence": "x"}
    assert any("番号 1" in e and "2 行" in e for e in errs(exit=[{**row, "result": "満たさない"}, row]))


def test_同じ段の行が2つあると落ちる():
    doc = {**BASE, "stages": [BASE["stages"][0], {**BASE["stages"][0], "verdict": "不合格"}]}
    assert any("同じ段の行が 2 つ" in e for e in errs(doc=doc))
    blank = {**BASE, "stages": [{"level": "結合テスト", "verdict": ""}] * 2}
    assert errs(doc=blank) == []   # まだ判定していない段には出さない


def test_残るテストの件数と扱いの理由があれば_95パーセントの合格は警告で通る():
    counts = {**HAND, "planned": 100, "done": 100, "ok": 95}
    why = {"count": 5, "reason": "次の版で直して確かめる"}
    assert errs(counts=counts, unpassed=why) == []
    assert [(lv, c) for lv, c, _ in found(counts=counts, unpassed=why)] == [("warn", "TR3")]
    assert any("5 件" in e for e in errs(counts=counts, unpassed={**why, "count": 3}))
    assert any("5 件" in e for e in errs(counts=counts, unpassed={**why, "reason": ""}))


def test_Excel_の判定に_合格していない件数と扱いの理由が出る(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    st = {**BASE["stages"][0], "counts": {**HAND, "planned": 100, "done": 100, "ok": 95}, "unpassed": {"count": 5, "reason": "次の版で直して確かめる"}}
    for rel, d in ((SR.PLAN, PLAN), (SR.FILE, {**BASE, "stages": [st]})):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    files, _ = SR.build(tmp_path, {"id": "DOC-T21", "name": "テスト結果報告書"}, tmp_path / "o", "2028-03-10", "v1案", "試し")
    ws = next(w for w in openpyxl.load_workbook(files[0]) if w.title.endswith("判定"))
    row = {r[0]: r[1] for r in ws.iter_rows(min_row=5, values_only=True)}
    assert row["合格していないテスト"] == "5 件（未実施 0・不合格 5・保留 0）。次の版で直して確かめる"


def _external(**row):
    return {**BASE["stages"][0]["external_defects"], "counts": [{"severity": "重大", "total": 1, "open": 0, **row}]}


@pytest.mark.parametrize("row", [{"total": "3"}, {"open": "0"}])
def test_不具合の件数を文字で書くと_数で書くようにエラーにする(row):
    assert any(e.startswith("TR4") and "数で書く" in e for e in errs(external_defects=_external(**row)))


@pytest.mark.parametrize("key", ["ng", "hold"])
def test_不合格と保留の件数を文字で書くと_数で書くようにエラーにする(key):
    assert any(e.startswith("TR3") and "数で書く" in e for e in errs(counts={**HAND, key: "0"}))


def test_残る不具合の件数を文字で書くと_数で書くようにエラーにする():
    remaining = [{"defect": "BUG-1", "count": "1"}]
    assert any(e.startswith("TR5") and "数で書く" in e for e in errs(remaining=remaining))


def test_不具合の件数が文字でも_Excel_は落ちず_合計は未集計にする(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    st = {**BASE["stages"][0], "external_defects": _external(total="3")}
    for rel, d in ((SR.PLAN, PLAN), (SR.FILE, {**BASE, "stages": [st]})):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    files, _ = SR.build(tmp_path, {"id": "DOC-T21", "name": "テスト結果報告書"}, tmp_path / "o", "2028-03-10", "v1案", "試し")
    ws = next(w for w in openpyxl.load_workbook(files[0]) if w.title.endswith("判定"))
    row = {r[0]: r[1] for r in ws.iter_rows(min_row=5, values_only=True)}
    assert f"総数 {SR.UNCOUNTED}・残り 0" in row["不具合"]
