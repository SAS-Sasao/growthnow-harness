"""テスト結果報告書（DOC-T21。段 1 つで 1 ファイル）のシナリオ（外の輪。backlog 219）。1 本ずつの振る舞いは test_stage_report.py。"""
import json
import pathlib
import textwrap

import pytest
import stage_report as SR
import yaml

DOC = {"id": "DOC-T21", "name": "テスト結果報告書", "purpose": "段を終えてよいかを判断する。", "readers": [{"who": "発注元の責任者", "why": "判定を確かめる"}]}
PLAN = """
    levels:
      - {name: 結合テスト, exit: [全部のシナリオを実行した, 重大な不具合が残っていない]}
      - {name: 総合テスト, exit: 全部の観点を確かめた。性能の目標を満たす。}
    defects: {severity: [{level: 重大}, {level: 軽微}]}
"""
REPORT = """
    defect_source: 外部の台帳
    stages:
      - level: 結合テスト
        verdict: 合格
        judged_on: 2028-03-10
        judged_by: 発注元の情報システムの責任者
        exit:
          - {num: 1, result: 満たす, evidence: 結合テスト成績書}
          - {num: 2, result: 満たす, evidence: 不具合の集計}
        external_defects:
          place: 課題管理の「結合テスト」の一覧
          counted_on: 2028-03-09
          counted_by: 開発側のテストの担当
          counts: [{severity: 重大, total: 2, open: 0}, {severity: 軽微, total: 5, open: 0}]
"""


def put(root: pathlib.Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


@pytest.fixture
def case(tmp_path, monkeypatch):
    """結合テストを 3 件計画し 3 件とも合格した案件。実行の記録は evidence_book（#90）と同じ口で読む。"""
    put(tmp_path, SR.PLAN, PLAN)
    put(tmp_path, SR.FILE, REPORT)
    monkeypatch.setattr(SR, "record_counts", lambda root, level: (
        {"planned": 3, "done": 3, "ok": 3, "ng": 0, "hold": 0, "runs": ["2028-03-08-1"]} if level == "結合テスト" else None))
    assert SR.main(["collect", "--root", str(tmp_path)]) == 0
    return tmp_path


def edit(root, fn):
    p = root / SR.FILE
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    fn(d)
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")


def errors(root) -> str:
    return "\n".join(f"{code} {msg}" for lv, code, _, msg in SR.check(root) if lv == "error")


def test_シナリオ_報告書に_全体テスト計画の終了基準が1件1行で出る(case, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    # When 結合テストの報告書を作る
    files, warns = SR.build(case, DOC, tmp_path / "out", "2028-03-10", "v1", "試し")
    # Then 段 1 つで 1 ファイルになり、計画の終了基準 2 件が 1 件 1 行で結果つきで出る
    assert [f.name for f in files] == ["DOC-T21_テスト結果報告書_結合テスト.xlsx"] and warns == []
    ws = next(w for w in openpyxl.load_workbook(files[0]) if w.title.endswith("終了基準"))
    got = [[c.value for c in r][1:3] for r in ws.iter_rows(min_row=5, max_row=6)]
    assert got == [["全部のシナリオを実行した", "満たす"], ["重大な不具合が残っていない", "満たす"]]


def test_シナリオ_件数は実行の記録から出て_手で書き換えると落ちる(case):
    # Given 記録から集計した件数がある Then 検査は通る
    assert errors(case) == ""
    # When 集計した件数を手で書き換える Then 落ちる
    p = case / SR.COUNTS
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    d["levels"][0]["ok"] = 2
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    assert "手で" in errors(case)
    # When 記録のある段の件数を、報告書の原本に手で書く Then 落ちる
    assert SR.main(["collect", "--root", str(case)]) == 0
    edit(case, lambda d: d["stages"][0].update(counts={"planned": 3, "done": 3, "ok": 3}))
    assert "実行の記録" in errors(case)


def test_シナリオ_終了基準を満たさずに完了とした段は_受け入れた人と日が要る(case):
    def unmet(d):
        d["stages"][0]["verdict"] = "条件付き合格"
        d["stages"][0]["exit"][0] = {"num": 1, "result": "満たさない", "evidence": "2 件が未実施", "reason": "外部の環境が 4 月まで使えない"}
    edit(case, unmet)
    assert "受け入れた人" in errors(case)
    edit(case, lambda d: d["stages"][0]["exit"][0].update(accepted_by="発注元の責任者", accepted_on="2028-03-10"))
    assert errors(case) == ""


def test_シナリオ_不具合を数えていない段は合格にできない(case):
    edit(case, lambda d: d["stages"][0].pop("external_defects"))
    assert "未集計" in errors(case)


@pytest.mark.parametrize("key", ["place", "counted_on", "counted_by", "counts"])
def test_シナリオ_外部の台帳で数えた段は_場所と日と人と件数がそろったときだけ合格にできる(case, key):
    assert errors(case) == ""
    edit(case, lambda d: d["stages"][0]["external_defects"].pop(key))
    assert SR.DEFECT_KEYS[key] in errors(case)


def test_シナリオ_1つの案件で外部とこちらの台帳を混ぜると落ちる(case):
    edit(case, lambda d: d.update(defect_source="こちらの台帳"))
    assert "混ぜ" in errors(case)
    assert json.dumps(SR.SOURCES, ensure_ascii=False) == '["こちらの台帳", "外部の台帳"]'


def test_シナリオ_手で書いた件数は_集計した件数と見分けがつき_場所と日と人が出る(case, tmp_path):
    """結合テストは実行の記録から集計、総合テストは手で記入。どちらの件数かを、判定のシートと数のシートの両方で言う。"""
    openpyxl = pytest.importorskip("openpyxl")
    hand = {"planned": 5, "done": 5, "ok": 5, "place": "総合テスト仕様書の結果の列", "counted_on": "2028-03-20", "counted_by": "検証の担当"}

    def two(root):
        p = root / SR.PLAN
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        d["levels"].append({**d["levels"][0], "name": "総合テスト"})
        p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
        edit(root, lambda r: r["stages"].append({**r["stages"][0], "level": "総合テスト", "counts": hand}))
    two(case)
    files, _ = SR.build(case, {"id": "DOC-T21", "name": "テスト結果報告書"}, tmp_path / "out", "2028-03-21")
    text = {}
    for f in files:
        wb = openpyxl.load_workbook(f)
        text[f.stem.rsplit("_", 1)[-1]] = {w.title.split(" ")[-1].split(".")[-1]: "\n".join(
            str(c.value) for r in w.iter_rows() for c in r if c.value) for w in wb}
    for sheet in ("判定", "実施と合格の数"):
        auto = next(v for k, v in text["結合テスト"].items() if k.endswith(sheet))
        byhand = next(v for k, v in text["総合テスト"].items() if k.endswith(sheet))
        assert "実行の記録から集計" in auto and "手で記入" in byhand and "実行の記録から集計" not in byhand, sheet
    counts = next(v for k, v in text["総合テスト"].items() if k.endswith("実施と合格の数"))
    assert all(x in counts for x in ("総合テスト仕様書の結果の列", "2028-03-20", "検証の担当"))
    bugs = next(v for k, v in text["結合テスト"].items() if k.endswith("不具合"))
    assert "手で記入" in bugs and "2028-03-09" in bugs and "開発側のテストの担当" in bugs, "外部の台帳を数えた件数も、手で書いたと言う"


def test_シナリオ_右寄せの数字と右隣の字が_1_つの語に見えない(case, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    # When 結合テストの報告書を作る
    files, _ = SR.build(case, DOC, tmp_path / "out", "2028-03-10", "v1", "試し")
    # Then 終了基準・実施と合格の数・不具合の表で、右寄せの値（見出しも）は右に 1 字分の余白を持つ（「3 実行の記録から集計」が続いて見えない）
    seen = 0
    for ws in openpyxl.load_workbook(files[0]):
        if not ws.title.endswith(("終了基準", "実施と合格の数", "不具合")):
            continue
        right = [c for r in ws.iter_rows(min_row=4) for c in r if c.value not in (None, "") and c.alignment.horizontal == "right"]
        assert right and all(c.alignment.indent >= 1 for c in right), (ws.title, [(c.coordinate, c.value) for c in right if c.alignment.indent < 1])
        seen += 1
    assert seen == 3
