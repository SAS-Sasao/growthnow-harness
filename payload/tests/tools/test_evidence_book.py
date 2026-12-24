"""テストのエビデンスの Excel（結合テスト成績書 DOC-T06・単体テスト成績書 DOC-T07。tools/evidence_book.py。backlog 350）。

オーナー 2026-12-24「テストのエビデンス取得は Excel にして欲しいかも / テスト仕様書の粒度で画像を残す。
人間が見やすいようにシナリオ No. とかを明示しつつ残す形がよい」。
結合テスト仕様書（DOC-T03）の元の integration-tests.yaml のキー（IT-xx・Pn・手順の順番・期待値の順番）で、
実行の記録（out/evidence/<回>/run.json・results.jsonl）と画面の画像を 1 対 1 に結ぶ。
"""
import json
import pathlib
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest
import yaml
from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import evidence_book as EB  # noqa: E402

SPEC = {
    "meta": {"title": "結合テスト", "renders_to": [{"doc": "DOC-T03", "part": "1"}]},
    "items": [
        {"id": "IT-01", "name": "電話の注文の受注登録から倉庫出荷指示まで", "kind": "画面",
         "scenarios": ["営業事務が電話で受けた注文を登録すると受注が確定する"],
         "fn": ["FN-001", "FN-012"], "screens": ["SC-01"], "precondition": "共通の架空データ。受注は 0 件",
         "patterns": [
             {"id": "P1", "name": "通常の受注が確定する", "aspect": "正常",
              "steps": ["営業事務 1 でログインし、受注登録を開く", "医療機関・商品・数量を入れ、登録のボタンを押す", "受注照会で受注を開く"],
              "input": ["医療機関 H000000001", "商品 テスト品 X、数量 10"],
              "expected": ["画面に「受注を登録しました」が出る", "受注明細の状態は確定、金額 9,000 円"]},
             {"id": "P2", "name": "15 時ちょうどの緊急受注", "aspect": "境界値", "pending": "INQ-145",
              "steps": ["緊急受注の印を付けて受注を登録する"], "expected": ["当日出荷の対象になる"]},
             {"id": "P3", "name": "数量 0 は登録しない", "aspect": "入力の誤り",
              "steps": ["数量 0 の明細で登録する"], "expected": ["入力の誤りのメッセージが出る", "受注は 0 件のまま"]},
         ]},
        {"id": "IT-02", "name": "与信超過の保留受注の承認", "kind": "画面", "fn": ["FN-009"],
         "patterns": [{"id": "P1", "name": "課長が承認すると確定する", "aspect": "正常",
                       "steps": ["保留受注承認を開く", "承認のボタンを押す"], "expected": ["受注明細が確定になる"]}]},
    ],
}
FUNCS = {"items": [{"id": "FN-001", "name": "受注登録（営業事務）"}, {"id": "FN-012", "name": "出荷指示作成"},
                   {"id": "FN-009", "name": "与信限度確認"}]}
RUN = {"spec_tag": "spec/v3", "commit": "abc1234", "feature": "order", "executor": "E2E の自動テスト（Playwright）",
       "env": "Chromium 1.66.1・Linux・1280x800", "started": "2028-02-15T10:00:00+09:00", "finished": "2028-02-15T10:20:00+09:00"}


def png(path: pathlib.Path, w: int = 1280, h: int = 800, color=(230, 235, 241)) -> None:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (w, h), color).save(path)


def project(tmp: pathlib.Path) -> pathlib.Path:
    d = tmp / "docs/02-design/06-tests"
    d.mkdir(parents=True)
    (d / "integration-tests.yaml").write_text(yaml.safe_dump(SPEC, allow_unicode=True, sort_keys=False), encoding="utf-8")
    f = tmp / "docs/02-design/01-functions"
    f.mkdir(parents=True)
    (f / "functions.yaml").write_text(yaml.safe_dump(FUNCS, allow_unicode=True), encoding="utf-8")
    return tmp


def run_dir(root: pathlib.Path, name: str, records: list[dict], run: dict | None = None, images: bool = True) -> pathlib.Path:
    d = root / "out/evidence" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "run.json").write_text(json.dumps(run or RUN, ensure_ascii=False), encoding="utf-8")
    (d / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    if images:
        for r in records:
            if r.get("image"):
                png(d / r["image"])
    return d


def good_records() -> list[dict]:
    t = "2028-02-15T10:0{}:00+09:00"
    return [
        {"kind": "step", "it": "IT-01", "pattern": "P1", "no": 1, "image": "IT-01_P01_S01.png", "at": t.format(1),
         "scenario": "営業事務が電話で受けた注文を登録すると受注が確定する"},
        {"kind": "step", "it": "IT-01", "pattern": "P1", "no": 2, "image": "IT-01_P01_S02_登録.png", "at": t.format(2)},
        {"kind": "step", "it": "IT-01", "pattern": "P1", "no": 3, "image": "IT-01_P01_S03.png", "at": t.format(3)},
        {"kind": "expect", "it": "IT-01", "pattern": "P1", "no": 1, "actual": "画面に「受注を登録しました（受注番号 J0000001）」",
         "result": "OK", "image": "IT-01_P01_E1.png", "at": t.format(2)},
        {"kind": "expect", "it": "IT-01", "pattern": "P1", "no": 2, "actual": "状態 確定・金額 9,000 円", "result": "OK", "at": t.format(3)},
        {"kind": "step", "it": "IT-01", "pattern": "P2", "no": 1, "image": "IT-01_P02_S01.png", "at": t.format(4)},
        {"kind": "expect", "it": "IT-01", "pattern": "P2", "no": 1, "actual": "当日出荷の対象", "result": "OK", "at": t.format(4)},
        {"kind": "step", "it": "IT-01", "pattern": "P3", "no": 1, "image": "IT-01_P03_S01.png", "at": t.format(5)},
        {"kind": "expect", "it": "IT-01", "pattern": "P3", "no": 1, "actual": "メッセージが出ない", "result": "NG",
         "image": "IT-01_P03_E1.png", "at": t.format(5)},
        {"kind": "expect", "it": "IT-01", "pattern": "P3", "no": 2, "actual": "受注 0 件", "result": "OK", "at": t.format(5)},
    ]


# ---------------------------------------------------------------- 判定と検査
def test_判定は_期待値が全部OKならOK_1つでもNGならNG_回答待ちは保留_記録の無いパターンは未実施(tmp_path):
    root = project(tmp_path)
    run_dir(root, "order", good_records())
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / "out/evidence"))
    assert res[("IT-01", "P1")]["verdict"] == "OK"
    assert res[("IT-01", "P2")]["verdict"] == "保留"   # pending（INQ-145）のパターンは OK でも合否から外す
    assert res[("IT-01", "P3")]["verdict"] == "NG"
    assert res[("IT-02", "P1")]["verdict"] == "未実施"
    assert EB.counts(res) == {"OK": 1, "NG": 1, "保留": 1, "未実施": 1}


def test_期待値の確かめが一部しか無いパターンは未実施にし_足りない番号を備考に出す(tmp_path):
    root = project(tmp_path)
    recs = [r for r in good_records() if not (r["pattern"] == "P1" and r["kind"] == "expect" and r["no"] == 2)]
    run_dir(root, "order", recs)
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / "out/evidence"))
    assert res[("IT-01", "P1")]["verdict"] == "未実施"
    assert "期待値 2" in res[("IT-01", "P1")]["note"]


def test_同じパターンを2回実施したら新しい回の判定を使い_回の数と前の回の判定を残す(tmp_path):
    root = project(tmp_path)
    first = [r for r in good_records() if r["pattern"] == "P3"]
    run_dir(root, "order-1", first)
    again = [dict(r, result="OK", at=r["at"].replace("2028-02-15", "2028-02-16")) for r in first]
    run_dir(root, "order-2", again, dict(RUN, started="2028-02-16T09:00:00+09:00", commit="def5678"))
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / "out/evidence"))
    r = res[("IT-01", "P3")]
    assert r["verdict"] == "OK" and r["runs"] == 2 and r["previous"] == "NG"
    assert r["run"]["commit"] == "def5678"


def test_検査は仕様に無いID_範囲の外の番号_無い画像_回の頭の欠け_判定の値の誤りを止める(tmp_path):
    root = project(tmp_path)
    bad = good_records() + [
        {"kind": "step", "it": "IT-09", "pattern": "P1", "no": 1, "at": "2028-02-15T10:00:00+09:00"},
        {"kind": "step", "it": "IT-01", "pattern": "P9", "no": 1, "at": "2028-02-15T10:00:00+09:00"},
        {"kind": "step", "it": "IT-01", "pattern": "P1", "no": 4, "at": "2028-02-15T10:00:00+09:00"},
        {"kind": "expect", "it": "IT-01", "pattern": "P1", "no": 3, "result": "OK", "at": "2028-02-15T10:00:00+09:00"},
        {"kind": "expect", "it": "IT-01", "pattern": "P3", "no": 1, "result": "合格", "at": "2028-02-15T10:00:00+09:00"},
        {"kind": "step", "it": "IT-01", "pattern": "P1", "no": 1, "image": "無い.png", "at": "2028-02-15T10:00:00+09:00"},
        {"kind": "step", "it": "IT-01", "pattern": "P1", "no": 2, "image": "IT-01_P02_S01.png", "at": "2028-02-15T10:00:00+09:00"},
    ]
    d = run_dir(root, "order", bad, {k: v for k, v in RUN.items() if k != "commit"})
    (d / "無い.png").unlink(missing_ok=True)
    errs = [m for lv, _, m in EB.check(root) if lv == "error"]
    joined = "\n".join(errs)
    for want in ("IT-09", "P9", "手順 4", "期待値 3", "合格", "無い.png", "commit", "IT-01_P02_S01.png"):
        assert want in joined, (want, joined)


def test_検査は未実施のパターンを数で出し_strictなら止める(tmp_path):
    root = project(tmp_path)
    run_dir(root, "order", good_records())
    out = EB.check(root)
    assert any(lv == "warn" and "未実施" in m and "IT-02 P1" in m for lv, _, m in out)
    assert not [1 for lv, _, _ in out if lv == "error"]
    strict = EB.check(root, strict=True)
    assert any(lv == "error" and "IT-02 P1" in m for lv, _, m in strict)


def test_featureを渡すとそのfeatureのシナリオに結ぶシナリオだけを数える(tmp_path):
    root = project(tmp_path)
    feat = root / "specs/features/sales/order.feature"
    feat.parent.mkdir(parents=True)
    feat.write_text("# language: ja\n機能: 受注\n  @e2e\n  シナリオ: 営業事務が電話で受けた注文を登録すると受注が確定する\n    もし 登録する\n",
                    encoding="utf-8")
    run_dir(root, "order", good_records())
    strict = EB.check(root, strict=True, feature=feat)
    assert not [m for lv, _, m in strict if lv == "error"]   # IT-02 は order.feature のシナリオに結ばない


def test_コマンドの終了コードは誤りがあれば1(tmp_path):
    root = project(tmp_path)
    run_dir(root, "order", good_records())
    ok = subprocess.run([sys.executable, str(ROOT / "tools/evidence_book.py"), "check", "--root", str(root)], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    ng = subprocess.run([sys.executable, str(ROOT / "tools/evidence_book.py"), "check", "--root", str(root), "--strict"],
                        capture_output=True, text=True)
    assert ng.returncode == 1 and "IT-02 P1" in ng.stdout


# ---------------------------------------------------------------- 結合テスト成績書の Excel
@pytest.fixture
def books(tmp_path):
    root = project(tmp_path)
    run_dir(root, "order", good_records())
    out = root / "out/evidence/成績書"
    made = EB.build_it(root, out, today="2028-02-16")
    return root, out, made


def test_シナリオ1件1ファイルと一覧のファイルを作る(books):
    _, out, made = books
    names = sorted(p.name for p in made)
    assert names == ["DOC-T06_結合テスト成績書_00_一覧.xlsx", "DOC-T06_結合テスト成績書_IT-01_電話の注文の受注登録から倉庫出荷指示まで.xlsx",
                     "DOC-T06_結合テスト成績書_IT-02_与信超過の保留受注の承認.xlsx"]


def test_表紙にシナリオNo_仕様のタグとコミット_実施の期間と件数を出す(books):
    _, out, _ = books
    wb = load_workbook(out / "DOC-T06_結合テスト成績書_IT-01_電話の注文の受注登録から倉庫出荷指示まで.xlsx")
    cover = {r[0]: r[1] for r in wb["表紙"].iter_rows(values_only=True) if r and r[0] and len(r) > 1}
    assert "IT-01" in cover["対象"] and "No.1" in cover["対象"]
    assert "spec/v3" in cover["版"] and "abc1234" in cover["版"]
    assert cover["判定"] == "OK 1 件・NG 1 件・保留 1 件・未実施 0 件"
    assert "2028-02-15" in cover["実施日"]
    assert wb.sheetnames[:5] == ["表紙", "1.結果の一覧", "2-1.P1 通常の受注が確定する", "2-2.P2 15 時ちょうどの緊急受注", "2-3.P3 数量 0 は登録しない"]


def test_結果の一覧はパターンごとの判定と各シートへのリンクを持つ(books):
    _, out, _ = books
    ws = load_workbook(out / "DOC-T06_結合テスト成績書_IT-01_電話の注文の受注登録から倉庫出荷指示まで.xlsx")["1.結果の一覧"]
    rows = list(ws.iter_rows(min_row=4, values_only=True))
    head = rows[0]
    assert list(head[:5]) == ["No.", "パターン", "観点", "判定", "実施日時"]
    body = {r[0]: r for r in rows[1:] if r[0] in ("P1", "P2", "P3")}
    assert body["P1"][3] == "OK" and body["P2"][3] == "保留" and body["P3"][3] == "NG"
    links = [c.hyperlink.location for row in ws.iter_rows(min_row=5) for c in row if c.hyperlink is not None]
    assert "'2-1.P1 通常の受注が確定する'!A1" in links


def test_パターンのシートは仕様書と同じ手順と期待値の文に実際と判定と画像を付ける(books):
    _, out, _ = books
    wb = load_workbook(out / "DOC-T06_結合テスト成績書_IT-01_電話の注文の受注登録から倉庫出荷指示まで.xlsx")
    ws = wb["2-1.P1 通常の受注が確定する"]
    text = "\n".join(str(c) for row in ws.iter_rows(values_only=True) for c in row if c is not None)
    for want in ("IT-01", "No.1", "P1", "正常", "受注登録（営業事務）", "医療機関・商品・数量を入れ、登録のボタンを押す",
                 "画面に「受注を登録しました」が出る", "画面に「受注を登録しました（受注番号 J0000001）」", "spec/v3", "abc1234",
                 "営業事務が電話で受けた注文を登録すると受注が確定する"):
        assert want in text, want
    assert len(ws._images) == 4   # 手順 3 枚と期待値 1 の 1 枚


def test_画像は表の下に置き_画像どうしも表とも重ならない(books):
    _, out, _ = books
    wb = load_workbook(out / "DOC-T06_結合テスト成績書_IT-01_電話の注文の受注登録から倉庫出荷指示まで.xlsx")
    ws = wb["2-1.P1 通常の受注が確定する"]
    labels = sorted(c.row for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("【画面】"))
    text_rows = [c.row for row in ws.iter_rows() for c in row if c.value is not None and not str(c.value).startswith("【画面】")]
    assert len(labels) == 4
    assert max(text_rows) < labels[0]   # 表と文は全部、最初の画像の見出しより上
    spans = []
    for im in ws._images:
        top = im.anchor._from.row + 1   # anchor は 0 始まり
        h_pt, r, acc = im.anchor.ext.cy / 12700, top, 0.0   # 見せる高さ（EMU → pt）
        while acc < h_pt:
            acc += ws.row_dimensions[r].height or 15
            r += 1
        spans.append((top, r - 1))
    spans.sort()
    assert [a - 1 for a, _ in spans] == labels   # 見出しの真下に画像
    for (_, a1), (b0, _) in zip(spans, spans[1:]):
        assert b0 > a1, spans   # 次の画像の見出しは前の画像の下
    for a0, a1 in spans:
        for r in range(a0, a1 + 1):
            assert all(c.value is None for c in ws[r]), r   # 画像の範囲に文字を置かない


def test_一覧のファイルは全シナリオの件数と各ファイルへのリンクを持つ(books):
    _, out, _ = books
    ws = load_workbook(out / "DOC-T06_結合テスト成績書_00_一覧.xlsx")["1.シナリオごとの結果"]
    rows = [r for r in ws.iter_rows(min_row=5, values_only=True) if r[0]]
    assert [r[0] for r in rows] == ["IT-01", "IT-02"]
    assert rows[1][3:7] == (0, 0, 0, 1)   # OK・NG・保留・未実施
    links = [c.hyperlink.target for row in ws.iter_rows(min_row=5) for c in row if c.hyperlink is not None and c.hyperlink.target]
    assert "DOC-T06_結合テスト成績書_IT-02_与信超過の保留受注の承認.xlsx" in links


def test_記録の無いシナリオのファイルも作り_未実施を隠さない(books):
    _, out, _ = books
    wb = load_workbook(out / "DOC-T06_結合テスト成績書_IT-02_与信超過の保留受注の承認.xlsx")
    rows = list(wb["1.結果の一覧"].iter_rows(min_row=5, values_only=True))
    assert rows[0][0] == "P1" and rows[0][3] == "未実施"


def test_同じ記録からは同じバイト列のExcelになる(tmp_path):
    root = project(tmp_path)
    run_dir(root, "order", good_records())
    a = EB.build_it(root, root / "a", today="2028-02-16")
    b = EB.build_it(root, root / "b", today="2028-02-16")
    for x, y in zip(sorted(a), sorted(b)):
        assert x.read_bytes() == y.read_bytes(), x.name


# ---------------------------------------------------------------- 単体テスト成績書
def junit(path: pathlib.Path) -> None:
    suite = ET.Element("testsuite", name="pytest", tests="3", failures="1", timestamp="2028-02-15T09:00:00.000000+09:00")
    ET.SubElement(suite, "testcase", classname="tests.unit.test_fn001", name="test_ut_001_数量1は登録できる", time="0.012")
    tc = ET.SubElement(suite, "testcase", classname="tests.unit.test_fn001", name="test_ut_002_数量0は拒否する", time="0.020")
    ET.SubElement(tc, "failure", message="AssertionError: assert 201 == 400").text = "def test_ut_002...\n>   assert r.status == 400\nE   assert 201 == 400"
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding="utf-8")


def test_単体テスト成績書はUTごとの結果と失敗の抜きを出し_テストの無いUTは未実施(tmp_path):
    root = project(tmp_path)
    u = root / "specs/unit/sales"
    u.mkdir(parents=True)
    (u / "FN-001.yaml").write_text(yaml.safe_dump({"items": [
        {"id": "UT-001", "target": {"module": "MD-13", "function": "RegisterOrder.execute"}, "fn": ["FN-001"], "technique": "境界値",
         "aspect": "境界値", "expected": "201 を返す"},
        {"id": "UT-002", "target": {"module": "MD-13", "function": "RegisterOrder.execute"}, "fn": ["FN-001"], "technique": "境界値",
         "aspect": "境界値", "expected": "400 VALIDATION_ERROR"},
        {"id": "UT-003", "target": {"module": "MD-13", "function": "RegisterOrder.execute"}, "fn": ["FN-001"], "technique": "同値分割",
         "aspect": "正常", "expected": "確定"}]}, allow_unicode=True), encoding="utf-8")
    junit(root / "out/evidence/unit/junit.xml")
    (root / "out/evidence/unit/run.json").write_text(json.dumps(dict(RUN, executor="単体テストの自動テスト（pytest）")), encoding="utf-8")
    made = EB.build_unit(root, root / "out/evidence/成績書", today="2028-02-16")
    assert [p.name for p in made] == ["DOC-T07_単体テスト成績書.xlsx"]
    wb = load_workbook(made[0])
    cover = {r[0]: r[1] for r in wb["表紙"].iter_rows(values_only=True) if r and r[0] and len(r) > 1}
    assert cover["判定"] == "OK 1 件・NG 1 件・保留 0 件・未実施 1 件" and "spec/v3" in cover["版"]
    ws = wb["2-1.FN-001 受注登録（営業事務）"]
    rows = {r[0]: r for r in ws.iter_rows(min_row=5, values_only=True) if r[0]}
    assert rows["UT-001"][5] == "OK" and rows["UT-002"][5] == "NG" and rows["UT-003"][5] == "未実施"
    assert "assert 201 == 400" in rows["UT-002"][7]


# ---------------------------------------------------------------- 担当の文と目録
def test_担当の文と段の説明が道具と置き場所と撮り方の約束を指す():
    rep = (ROOT / ".claude/agents/evidence-reporter.md").read_text(encoding="utf-8")
    loop = (ROOT / ".claude/skills/build-loop/SKILL.md").read_text(encoding="utf-8")
    ref = (ROOT / ".claude/skills/build-loop/references/evidence.md").read_text(encoding="utf-8")
    for t in (rep, loop):
        assert "tools/evidence_book.py" in t and "out/evidence/" in t
    assert "evidence_book.py check" in loop and "--strict" in loop
    for want in ("results.jsonl", "run.json", "IT-01_P01_S02", '"kind": "step"', '"kind": "expect"', "spec_tag", "commit", "未実施", "保留"):
        assert want in ref, want


def test_目録にDOC_T06とDOC_T07がありテストの実行の記録から作る():
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in cat["documents"]}
    for i, name in (("DOC-T06", "結合テスト成績書"), ("DOC-T07", "単体テスト成績書")):
        assert docs[i]["name"] == name and docs[i]["builtin"] == "evidence" and docs[i]["formats"] == ["xlsx"]
        assert docs[i]["purpose"] and docs[i]["readers"]
