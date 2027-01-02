"""テストのエビデンスの Excel（結合テスト成績書 DOC-T06・単体テスト成績書 DOC-T07。tools/evidence_book.py。backlog 350）。

決め: エビデンスは Excel にし、テスト仕様書と同じ粒度で画面の画像を残す。シナリオ No. と手順の番号を明示し、人が見て対応が分かる形にする。
結合テスト仕様書（DOC-T03）の元の integration-tests.yaml のキー（IT-xx・Pn・手順の順番・期待値の順番）で、
実行の記録（out/evidence/<回>/run.json・results.jsonl）と画面の画像を 1 対 1 に結ぶ。
"""
import copy
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest
import yaml
from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import evidence_book as EB  # noqa: E402
import evidence_capture as EC  # noqa: E402
import design_books as DB  # noqa: E402
import doc_layout as DL  # noqa: E402
import doc_style as ST  # noqa: E402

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


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """見本の回は 2028 年の日付で書いてある。検査の「今」と記録係の時計を、その日付に合わせる。"""
    monkeypatch.setattr(EB, "_clock", lambda: dt.datetime.fromisoformat("2028-03-31T00:00:00+09:00"), raising=False)
    monkeypatch.setattr(EC, "_now", lambda: "2028-02-15T10:05:00.000+09:00")


def _moved(records: list[dict], run: dict) -> list[dict]:
    """見本の記録（10 時に始めた回の時刻）を、回の頭の始まりに合わせてずらす。時刻を別に決めた記録は、そのまま使う。"""
    a, b = EC.started_at(RUN), EC.started_at(run)
    own = {r["at"] for r in good_records() + _outer_records("XT-01")}
    if b is None or a == b:
        return records
    return [dict(r, at=(dt.datetime.fromisoformat(r["at"]) + (b - a)).isoformat()) if r.get("at") in own else r for r in records]


def run_dir(root: pathlib.Path, name: str, records: list[dict], run: dict | None = None, images: bool = True) -> pathlib.Path:
    d = root / "out/evidence" / name
    records = _moved(records, run or RUN)
    if run and run.get("finished") == RUN["finished"] and run["started"] != RUN["started"] and EC.started_at(run):   # 始まりだけを変えた見本は、終わりも同じだけずらす
        run = dict(run, finished=(dt.datetime.fromisoformat(RUN["finished"]) + (EC.started_at(run) - EC.started_at(RUN))).isoformat())
    d.mkdir(parents=True, exist_ok=True)
    (d / "run.json").write_text(json.dumps(run or RUN, ensure_ascii=False), encoding="utf-8")
    if images:
        for r in records:
            if r.get("image"):
                png(d / r["image"])
    (d / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    seal(root, d)
    return d


def seal(root: pathlib.Path, d: pathlib.Path) -> None:
    """Recorder が書く控え（回の頭と仕様の文の指紋・指すファイルの sha256）を、手で作った記録に付ける。もう書いてある控えは直さない。"""
    meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
    out = []
    for line in (d / "results.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        r.setdefault("run_sha", EC.run_sha(meta))
        got = EC.spec_pattern(root, str(r.get("it")), str(r.get("pattern")))
        if got:
            r.setdefault("spec_sha", EC.spec_sha(*got))
        sums = dict(r.get("sha256") or {})
        for k in ("image", "log", "db"):
            if r.get(k) and (d / str(r[k])).is_file():
                sums.setdefault(str(r[k]), EC.sha256(d / str(r[k])))
        if sums:
            r["sha256"] = sums
        out.append(json.dumps(r, ensure_ascii=False) + "\n")
    (d / "results.jsonl").write_text("".join(out), encoding="utf-8")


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


def test_手順の記録が無いのに期待値だけOKのパターンはOKにせず未実施にし_検査の誤りにする(tmp_path):
    """レビューの指摘 1（2026-12-25）: 期待値の OK を 1 行書くだけで、手順の記録も画像も無いのに OK になっていた。"""
    root = project(tmp_path)
    recs = [r for r in good_records() if not (r["pattern"] == "P1" and r["kind"] == "step")]
    run_dir(root, "order", recs)
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / "out/evidence"))
    assert res[("IT-01", "P1")]["verdict"] == "未実施"
    assert "手順 1・2・3" in res[("IT-01", "P1")]["note"]
    errs = [m for lv, _, m in EB.check(root) if lv == "error"]   # strict でなくても止める（証跡の無い合格を出さない）
    assert any("IT-01 P1" in m and "手順 1・2・3" in m for m in errs), errs


def test_手順の記録に画面もログも_DB_も無ければ_その手順は記録が無いのと同じに扱う(tmp_path):
    root = project(tmp_path)
    recs = [dict(r, image=None) if (r["pattern"] == "P1" and r["kind"] == "step" and r["no"] == 2) else r for r in good_records()]
    run_dir(root, "order", recs)
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / "out/evidence"))
    assert res[("IT-01", "P1")]["verdict"] == "未実施" and "手順 2" in res[("IT-01", "P1")]["note"]
    assert any("IT-01 P1" in m and "手順 2" in m for lv, _, m in EB.check(root) if lv == "error")


def test_同じパターンを2回実施したら新しい回の判定を使い_回の数と前の回の判定を残す(tmp_path):
    root = project(tmp_path)
    first = [r for r in good_records() if r["pattern"] == "P3"]
    run_dir(root, "order-1", first)
    again = [dict(r, result="OK", at=r["at"].replace("2028-02-15", "2028-02-16")) for r in first]
    run_dir(root, "order-2", again, dict(RUN, started="2028-02-16T09:00:00+09:00", finished="2028-02-16T10:20:00+09:00", commit="def5678"))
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
    run_dir(root, "order", good_records(), dict(RUN, started="2026-02-15T10:00:00+09:00", finished="2026-02-15T10:20:00+09:00"))   # 別のプロセスは本物の時計で見る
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
    assert "承認した時点の版（第 3 版）" in cover["版"] and "abc1234" in cover["版"]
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
                 "画面に「受注を登録しました」が出る", "画面に「受注を登録しました（受注番号 J0000001）」", "承認した時点の版（第 3 版）", "abc1234",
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
    ET.SubElement(ET.SubElement(suite, "properties"), "property", name="commit", value=RUN["commit"])   # tests/conftest.py が書く、回した時の版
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
    EC.unit_head(root, dict(RUN, executor="単体テストの自動テスト（pytest）", started="2028-02-15T08:59:00+09:00"))
    made = EB.build_unit(root, root / "out/evidence/成績書", today="2028-02-16")
    assert [p.name for p in made] == ["DOC-T07_単体テスト成績書.xlsx"]
    wb = load_workbook(made[0])
    cover = {r[0]: r[1] for r in wb["表紙"].iter_rows(values_only=True) if r and r[0] and len(r) > 1}
    assert cover["判定"] == "OK 1 件・NG 1 件・保留 0 件・未実施 1 件" and "承認した時点の版（第 3 版）" in cover["版"]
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


# ---------------------------------------------------------------- ログと DB（決め: 要る所のログと DB の記録も、手でなく道具が取る）

CRUD = {"items": [{"fn": "FN-001", "entity": "受注ヘッダ", "ops": "CRU"}, {"fn": "FN-001", "entity": "医療機関", "ops": "R"},
                  {"fn": "FN-012", "entity": "出荷指示", "ops": "C"}]}
ENTITIES = [
    {"id": "EN-010", "name": "受注ヘッダ", "table": "order_header",
     "attributes": [{"name": "受注番号", "column": "order_no", "pk": True}, {"name": "状態", "column": "status"},
                    {"name": "受付の担当の電話", "column": "contact_tel"}, {"name": "備考", "column": "memo", "personal": True}]},
    {"id": "EN-011", "name": "医療機関", "table": "medical_institution", "attributes": [{"name": "医療機関コード", "column": "inst_code", "pk": True}]},
    {"id": "EN-020", "name": "出荷指示", "table": "shipping_order", "attributes": [{"name": "出荷指示番号", "column": "ship_no", "pk": True}]},
]


def data_project(tmp: pathlib.Path, evidence: list | None = None) -> pathlib.Path:
    root = project(tmp)
    if evidence is not None:
        spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
        spec["items"][0]["patterns"][0]["evidence"] = evidence
        (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    d = root / "docs/02-design/04-data"
    d.mkdir(parents=True)
    (d / "crud.yaml").write_text(yaml.safe_dump(CRUD, allow_unicode=True), encoding="utf-8")
    e = root / "specs/design/sales/entities"
    e.mkdir(parents=True)
    for en in ENTITIES:
        (e / f"{en['id']}.yaml").write_text(yaml.safe_dump(en, allow_unicode=True), encoding="utf-8")
    return root


def test_取る物は原本の_evidence_の欄から決め_無ければ機能の_CRUD_で作る直す表とログを全部の手順で取る(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": 2, "db": [{"table": "order_header", "where": "order_no = 'J0000001'"}], "log": True}])
    plan = EB.capture_plan(root)
    assert plan[("IT-01", "P1")][2] == {"db": [{"table": "order_header", "where": "order_no = 'J0000001'"}], "log": True}
    assert plan[("IT-01", "P1")][1] == {"db": [], "log": False}   # 欄があるパターンは書いた手順だけを取る
    dflt = plan[("IT-01", "P3")][1]   # 欄の無いパターン: IT の fn（FN-001・FN-012）が C・U・D を持つ表（読むだけの医療機関は取らない）
    assert dflt["log"] is True and [d["table"] for d in dflt["db"]] == ["order_header", "shipping_order"]
    assert all(d["where"] == "" for d in dflt["db"])


def test_取る物の欄の誤りは検査で落とす_表がエンティティに無い_手順の番号が無い(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": 9, "db": [{"table": "no_such_table"}]}])
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("手順 9" in m for m in msgs), msgs
    assert any("no_such_table" in m for m in msgs), msgs


class FakeRunner:
    """docker compose の代わり。psql には呼ばれた順に表の行を返し、logs には決まった行を返す。"""
    def __init__(self, snaps: list[list[dict]], log_lines: list[str]):
        self.snaps, self.log_lines, self.calls = list(snaps), log_lines, []

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if "psql" in " ".join(args):
            return json.dumps(self.snaps.pop(0), ensure_ascii=False)
        return "\n".join(self.log_lines)


class FakePage:
    def screenshot(self, path: str, **kw) -> None:
        png(pathlib.Path(path))
        self.kw = kw


def test_手順ごとに画面とログと_DB_の前後を道具が取り_記録の行に名前で結ぶ_個人の情報らしい列は伏せる(tmp_path):
    root = data_project(tmp_path)
    before = [{"order_no": "J0000000", "status": "確定", "contact_tel": "03-0000-0000", "memo": "x"}]
    after = before + [{"order_no": "J0000001", "status": "確定", "contact_tel": "03-1111-1111", "memo": "電話の相手の名前"}]
    logs = ['2028-02-15T10:02:00.1+09:00 {"request_id": "IT-01_P01_S02", "msg": "POST /api/orders 201"}',
            '2028-02-15T10:02:00.2+09:00 {"request_id": "other", "msg": "GET /api/health"}']
    fake = FakeRunner([before, after], logs)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=fake)
    page = FakePage()
    with rec.step("IT-01", "P1", 2, page=page, db=[{"table": "order_header", "where": "order_no like 'J%'"}], log=True) as rid:
        assert rid == "IT-01_P01_S02"   # 画面からの要求に付ける ID（ログを絞る）
    line = json.loads((root / "out/evidence/order/results.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["image"] == "IT-01_P01_S02.png" and line["log"] == "IT-01_P01_S02.log" and line["db"] == "IT-01_P01_S02.db.json"
    assert page.kw.get("animations") == "disabled" and page.kw.get("full_page") is False
    log = (root / "out/evidence/order/IT-01_P01_S02.log").read_text(encoding="utf-8")
    assert "POST /api/orders" in log and "health" not in log   # 要求の ID で絞る
    data = json.loads((root / "out/evidence/order/IT-01_P01_S02.db.json").read_text(encoding="utf-8"))
    t = data["tables"][0]
    assert t["table"] == "order_header" and t["key"] == ["order_no"] and len(t["before"]) == 1 and len(t["after"]) == 2
    assert t["labels"]["order_no"] == "受注番号"
    assert {r["contact_tel"] for r in t["after"]} == {EC.MASK} and {r["memo"] for r in t["after"]} == {EC.MASK}
    assert sorted(data["masked"]) == ["contact_tel", "memo"]
    psql = [c for c in fake.calls if "psql" in " ".join(c)]
    assert len(psql) == 2 and all("default_transaction_read_only" in " ".join(c) for c in psql)   # 読むだけ
    assert all(c[:3] == ["docker", "compose", "exec"] for c in psql)
    assert any("--since" in c and "api" in c for c in fake.calls)


def test_手順の中で例外が出ても画面とログと_DB_の後を取り_記録に_error_を残して例外を投げ直す(tmp_path):
    """レビューの指摘 2（2026-12-25）: 例外で with を抜けると、画面・ログ・DB の後と記録の行が残らず、NG でなく未実施に見えた。"""
    root = data_project(tmp_path)
    rows = [{"order_no": "J0000000", "status": "確定"}]
    fake = FakeRunner([rows, rows], ['2028-02-15T10:02:00+09:00 {"request_id": "IT-01_P01_S02", "msg": "500 Internal Server Error"}'])
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=fake)
    with pytest.raises(RuntimeError):
        with rec.step("IT-01", "P1", 2, page=FakePage(), db=[{"table": "order_header", "where": "order_no like 'J%'"}]):
            raise RuntimeError("登録のボタンが押せない（timeout 30000ms）")
    d = root / "out/evidence/order"
    line = json.loads((d / "results.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["kind"] == "step" and line["no"] == 2 and "登録のボタンが押せない" in line["error"]
    assert (d / line["image"]).is_file() and (d / line["log"]).is_file() and (d / line["db"]).is_file()
    assert "500 Internal Server Error" in (d / line["log"]).read_text(encoding="utf-8")
    assert len([c for c in fake.calls if "psql" in " ".join(c)]) == 2   # 前と後


def test_手順で止まった記録のあるパターンは_NG_にし_備考に止まった手順を出す(tmp_path):
    root = project(tmp_path)
    recs = [dict(r, error="RuntimeError: 登録のボタンが押せない") if (r["pattern"] == "P1" and r["kind"] == "step" and r["no"] == 2) else r
            for r in good_records() if not (r["pattern"] == "P1" and r["kind"] == "step" and r["no"] == 3)]
    recs = [r for r in recs if not (r["pattern"] == "P1" and r["kind"] == "expect")]
    run_dir(root, "order", recs)
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / "out/evidence"))
    assert res[("IT-01", "P1")]["verdict"] == "NG"
    assert "手順 2 で止まった" in res[("IT-01", "P1")]["note"] and "登録のボタンが押せない" in res[("IT-01", "P1")]["note"]
    assert not [m for lv, _, m in EB.check(root) if lv == "error" and "IT-01 P1" in m and "手順 3" in m]   # 止まった後の手順は欠けとしない


def test_表の名前と条件に危ない字があれば取らない(tmp_path):
    root = data_project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], []))
    with pytest.raises(ValueError):
        with rec.step("IT-01", "P1", 2, db=[{"table": "order_header; drop table x", "where": ""}]):
            pass
    with pytest.raises(ValueError):
        with rec.step("IT-01", "P1", 2, db=[{"table": "order_header", "where": "1=1; delete from order_header"}]):
            pass


def test_取る行が上限を超えたら切り捨てを記録し_検査の誤りにする_新しい行は主キーの降順で必ず含める(tmp_path):
    """レビューの指摘 3（2026-12-25）: 250 行の表に 1 行足しても、主キーの昇順で 200 行に切るため差が 0 件で、切り捨ての印も無かった。"""
    root = data_project(tmp_path)
    many = [{"order_no": f"J{i:07d}", "status": "確定"} for i in range(250, 50, -1)]   # 降順の 200 行
    fake = FakeRunner([{"rows": many, "total": 250}, {"rows": [{"order_no": "J0000251", "status": "確定"}] + many[:199], "total": 251}], [])
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=fake)
    with rec.step("IT-01", "P1", 2, page=FakePage(), db=[{"table": "order_header", "where": "status = '確定'"}], log=False):
        pass
    sql = [c[-1] for c in fake.calls if "psql" in " ".join(c)]
    assert all("order by order_no desc" in q and f"limit {EC.ROW_LIMIT}" in q for q in sql), sql
    t = json.loads((root / "out/evidence/order/IT-01_P01_S02.db.json").read_text(encoding="utf-8"))["tables"][0]
    assert t["truncated"] is True and t["total_before"] == 250 and t["total_after"] == 251
    assert any(r["order_no"] == "J0000251" for r in t["after"])   # 新しい行は切られない
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("order_header" in m and "切り捨て" in m and "251" in m for m in msgs), msgs


def test_既定の取り方は表全体でなく新しい行だけにし_原本の_evidence_の表には条件を求める(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": 2, "db": [{"table": "order_header"}]}])
    plan = EB.capture_plan(root)
    dflt = plan[("IT-01", "P3")][1]["db"]
    assert dflt and all(d.get("newest") == EC.NEWEST and d["where"] == "" for d in dflt)
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("order_header" in m and "条件" in m and "where" in m for m in msgs), msgs


def test_条件の無い表は新しい行だけを比べたと記録し_検査で知らせる(tmp_path):
    root = data_project(tmp_path)
    rows = [{"order_no": "J0000001", "status": "確定"}]
    fake = FakeRunner([{"rows": rows, "total": 900}, {"rows": rows, "total": 900}], [])
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=fake)
    with rec.step("IT-01", "P1", 2, page=FakePage(), db=[{"table": "order_header", "where": "", "newest": EC.NEWEST}], log=False):
        pass
    t = json.loads((root / "out/evidence/order/IT-01_P01_S02.db.json").read_text(encoding="utf-8"))["tables"][0]
    assert t["newest"] == EC.NEWEST and t["total_after"] == 900
    sql = [c[-1] for c in fake.calls if "psql" in " ".join(c)]
    assert all(f"limit {EC.NEWEST}" in q for q in sql), sql
    out = EB.check(root)
    assert any(lv == "warn" and "order_header" in m and f"新しい {EC.NEWEST} 行" in m for lv, _, m in out), out
    assert not [m for lv, _, m in out if lv == "error" and "切り捨て" in m]


def _db_run(root: pathlib.Path, after_tel: str = EC.MASK) -> pathlib.Path:
    recs = good_records()
    recs[1] = dict(recs[1], log="IT-01_P01_S02.log", db="IT-01_P01_S02.db.json")
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S02.log").write_text('2028-02-15T10:02:00+09:00 {"request_id": "IT-01_P01_S02", "msg": "POST /api/orders 201"}\n', encoding="utf-8")
    (d / "IT-01_P01_S02.db.json").write_text(json.dumps({"tables": [{
        "table": "order_header", "where": "", "key": ["order_no"],
        "before": [{"order_no": "J0000000", "status": "保留", "contact_tel": EC.MASK}],
        "after": [{"order_no": "J0000000", "status": "確定", "contact_tel": EC.MASK},
                  {"order_no": "J0000001", "status": "確定", "contact_tel": after_tel}]}], "masked": ["contact_tel"]},
        ensure_ascii=False), encoding="utf-8")
    seal(root, d)
    return d


def test_ログと_DB_の記録も名前とファイルと伏せ方を検査する(tmp_path):
    root = data_project(tmp_path)
    d = _db_run(root, after_tel="03-1111-1111")
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("contact_tel" in m and "伏せ" in m for m in msgs), msgs
    (d / "IT-01_P01_S02.log").unlink()
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("IT-01_P01_S02.log" in m and "無い" in m for m in msgs), msgs


def test_成績書の手順の行に画面とログと_DB_の別を出し_DB_は前後を並べて変わったセルに色を付ける(tmp_path):
    root = data_project(tmp_path)
    _db_run(root)
    out = tmp_path / "book"
    EB.build_it(root, out, today="2028-02-16")
    wb = load_workbook(next(out.glob("DOC-T06_*_IT-01_*.xlsx")))
    ws = wb["2-1.P1 通常の受注が確定する"]
    cells = {c.coordinate: c for row in ws.iter_rows() for c in row if c.value is not None}
    text = [str(c.value) for c in cells.values()]
    assert any("画面・ログ 1 行・DB 1 表" in t for t in text), text
    one = [t.replace("\n", "") for t in text]   # セルごとに見る（道具が入れた折り返しだけを外す。セルをまたいでつながない）
    assert any("【ログ】手順 2 の間" in t for t in one) and any("POST /api/orders 201" in t for t in one)
    assert any("【DB】手順 2 の前後" in t and "受注ヘッダ（order_header）" in t for t in text)   # 発注元も読むので論理名を主に
    assert any(t == "状態（status）" for t in text) and any("受注番号=J0000001" in t for t in text)
    changed = [c for c in cells.values() if c.value == "確定" and c.fill is not None and c.fill.fgColor is not None
               and str(c.fill.fgColor.rgb or "").upper().endswith(ST_COLOR_LIGHT())]
    assert len(changed) >= 2, "変わったセル（保留→確定・新しい行）に色が付いていない"
    assert any("新しい行" in t for t in text) and any("保留" in t for t in text)


def ST_COLOR_LIGHT() -> str:
    import doc_style as ST
    return ST.color("indigo_light").upper().lstrip("#")[-6:]


def test_撮り方の約束にログと_DB_の取り方と伏せる列の規則がある():
    t = (ROOT / ".claude/skills/build-loop/references/evidence.md").read_text(encoding="utf-8")
    for w in ("IT-01_P01_S02.log", "IT-01_P01_S02.db.json", "X-Request-ID", "docker compose exec", "default_transaction_read_only",
              "evidence_capture", "伏せ", "evidence:"):
        assert w in t, w


def test_画像は刷ったときに表の幅いっぱいになる大きさで置く(tmp_path):
    """見本で画像が頁の幅の 6 割で字が小さかった（2026-12-24）。列の幅は 1 字が約 10 px で刷られるので、その幅で決める。"""
    root = project(tmp_path)
    run_dir(root, "order", good_records())
    out = tmp_path / "book"
    EB.build_it(root, out, today="2028-02-16")
    ws = load_workbook(next(out.glob("DOC-T06_*_IT-01_*.xlsx")))["2-1.P1 通常の受注が確定する"]
    table_px = sum(w * EB.COL_PX + EB.COL_PAD_PX for _, w in EB.PAT_COLS)
    for im in ws._images:
        assert 0.88 * table_px <= im.anchor.ext.cx / 9525 <= table_px   # 2 枚を 1 頁に並べるときは、表の幅の 9 割ほどまで縮めてよい


def test_画像は表の右端をはみ出さない(tmp_path):
    """画像が表より 3pt 広いシートだけ、隣の空の列まで刷る範囲に入って全体が 0.912 倍に縮み、頁に入る高さの見込みもずれた
    （2 枚目の画像の下端が次の頁にこぼれた）。表の幅は、本物の Excel 16.0 と LibreOffice の PDF のどちらでも 463pt だった。"""
    ws = load_workbook(_look_book(tmp_path))["2-1.P1 通常の受注が確定する"]
    assert ws._images and max(im.anchor.ext.cx / 12700 for im in ws._images) < 460
    assert sum(w for _, w in EB.PAT_COLS) == 61   # 463pt を測ったときの列の幅
    assert DL.page_room_pt(ws, EB.PRINT_SCALE) <= (842 - 144) / 0.996   # 縮まないシートに実際に入る高さを超えて見込まない


# ---------------------------------------------------------------- Release に添える前の確かめ（レビューの指摘 11）
@pytest.mark.parametrize("got,ok", [
    ((0, '{"visibility": "public", "private": false}'), False),
    ((0, '{"visibility": "private", "private": true}'), True),
    ((0, '{"visibility": "internal", "private": true}'), True),
    ((0, ""), False),                                           # 空の答え
    ((0, '{"name": "x"}'), False),                              # visibility の無い答え
    ((1, "HTTP 404: Not Found"), False),                        # 権限が無い・見つからない
    (None, False),                                              # gh が起動できない・時間切れ
])
def test_公開のリポジトリの_Release_には証跡を添えさせない(monkeypatch, got, ok):
    """公開のリポジトリの Release は誰でも取れる。画面・ログ・DB の記録は、非公開と確かめられたときだけ添える。
    公開の範囲は REST（gh api repos/{owner}/{repo} の visibility）で取る（GraphQL を使う gh repo view はクラウドで動かない。#93）。
    取れなかったとき（権限なし・通信の失敗・空）は公開とみなして添えない側に倒す。"""
    monkeypatch.setenv("GH_REPO", "o/r")
    calls = []

    def run(cmd, cwd, timeout=60):
        calls.append(cmd)
        return got
    ok_, msg = EB.attach_check(run)
    assert ok_ is ok, msg
    assert calls and calls[0][:3] == ["gh", "api", "repos/o/r"], calls
    assert not any(c[:3] == ["gh", "repo", "view"] for c in calls)
    if not ok:
        assert "添えない" in msg


def test_撮り方の約束の_Release_の手順は_添える前に非公開を確かめる():
    t = (ROOT / ".claude/skills/build-loop/references/evidence.md").read_text(encoding="utf-8")
    assert "evidence_book.py attach-check" in t and "visibility" in t and "公開" in t
    assert "gh repo view" not in t and "gh api repos/" in t


def test_テストの名前の_UT_番号は単語の頭からだけ読み_桁を切らない(tmp_path):
    """レビューの指摘 13（2026-12-25）: test_timeout_001_retry を UT-001 に結んでいた。spec_check の U3 と同じ形（id_shapes.TEST_NAME_UT）で読む。"""
    suite = ET.Element("testsuite")
    for n in ("test_timeout_001_retry", "test_ut_002_数量0は拒否する", "test_UT_0012_桁の多い番号"):
        ET.SubElement(suite, "testcase", classname="tests.unit.test_fn001", name=n, time="0.01")
    p = tmp_path / "junit.xml"
    ET.ElementTree(suite).write(p, encoding="utf-8")
    assert sorted(EB.junit_results(p)) == ["UT-0012", "UT-002"]


# ---------------------------------------------------------------- ログの時刻と伏せ方（レビューの指摘 9・10）
def test_ログの終わりの時刻は_終わりの秒の中のログも入るように_1_秒足して渡し_既定の時刻は小数の秒まで持つ(tmp_path):
    root = data_project(tmp_path)
    times = iter(["2028-02-15T10:02:00+09:00", "2028-02-15T10:02:05+09:00"])
    fake = FakeRunner([], ["x IT-01_P01_S02"])
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=fake, clock=lambda: next(times))
    with rec.step("IT-01", "P1", 2, page=FakePage(), log=True):
        pass
    args = next(c for c in fake.calls if "logs" in c)
    assert args[args.index("--since") + 1] == "2028-02-15T10:02:00+09:00"
    assert args[args.index("--until") + 1] == "2028-02-15T10:02:06+09:00"
    assert "." in EC._now().split("T")[1]   # 秒の下まで


def test_ログに書く前にメールと電話の形を伏せ_伏せていないログは検査の誤りにする(tmp_path):
    root = data_project(tmp_path)
    line = '2028-02-15T10:02:00+09:00 {"request_id": "IT-01_P01_S02", "msg": "通知 taro@example.com 03-1234-5678 09012345678"}'
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], [line]))
    with rec.step("IT-01", "P1", 2, page=FakePage(), log=True):
        pass
    text = (root / "out/evidence/order/IT-01_P01_S02.log").read_text(encoding="utf-8")
    assert "taro@example.com" not in text and "03-1234-5678" not in text and "09012345678" not in text and EC.MASK in text
    assert "2028-02-15T10:02:00+09:00" in text   # 時刻と日付は伏せない
    d = _db_run(root)
    (d / "IT-01_P01_S02.log").write_text(line + "\n", encoding="utf-8")
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("IT-01_P01_S02.log" in m and "メール" in m for m in msgs), msgs


@pytest.mark.parametrize("col,masked", [("customer_name", True), ("patient_name", True), ("contact_person_name", True), ("name_kana", True),
                                        ("product_name", False), ("institution_name", False), ("warehouse_name", False), ("status", False)])
def test_人名らしい_name_の列は伏せ_業務の名前は伏せない(col, masked):
    rows, cols = EC.mask_rows([{col: "値"}], [])
    assert (rows[0][col] == EC.MASK) is masked and (col in cols) is masked


# ---------------------------------------------------------------- 改ざんの照らしと見出し（レビューの指摘 8）
def test_記録に画像とログと_DB_の_sha256_を持ち_検査で照らす(tmp_path):
    root = data_project(tmp_path)
    rows = [{"order_no": "J0000001", "status": "確定"}]
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([rows, rows], ["x IT-01_P01_S02"]))
    with rec.step("IT-01", "P1", 2, page=FakePage(), db=[{"table": "order_header", "where": "order_no = 'J0000001'"}], log=True):
        pass
    rec.expect("IT-01", "P1", 1, actual="出た", result="OK", page=FakePage())
    d = root / "out/evidence/order"
    lines = [json.loads(x) for x in (d / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    import hashlib
    for r in lines:
        for k in ("image", "log", "db"):
            if r.get(k):
                assert r["sha256"][r[k]] == hashlib.sha256((d / r[k]).read_bytes()).hexdigest()
    assert not [m for lv, _, m in EB.check(root) if "sha256" in m]
    png(d / "IT-01_P01_S02.png", color=(0, 0, 0))   # 撮った後に差し替えた
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("IT-01_P01_S02.png" in m and "sha256" in m for m in msgs), msgs


def test_手順と期待値の画面に伏せる所を渡せる(tmp_path):
    root = data_project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], []))
    page = FakePage()
    with rec.step("IT-01", "P1", 1, page=page, log=False, mask=["#tel"]):
        pass
    assert page.kw.get("mask") == ["#tel"]
    rec.expect("IT-01", "P1", 1, actual="出た", result="OK", page=page, mask=["#mail"])
    assert page.kw.get("mask") == ["#mail"]


def test_成績書の画面の見出しに回の名前と撮った時刻を出す(books):
    _, out, _ = books
    ws = load_workbook(out / "DOC-T06_結合テスト成績書_IT-01_電話の注文の受注登録から倉庫出荷指示まで.xlsx")["2-1.P1 通常の受注が確定する"]
    heads = [str(c.value) for row in ws.iter_rows() for c in row if c.value and str(c.value).startswith("【画面】")]
    assert heads and all("回 order" in h for h in heads), heads
    assert any(h.startswith("【画面】手順 2: ") and "10:02:00" in h for h in heads), heads


# ---------------------------------------------------------------- 不具合 No. と確認・承認の欄（レビューの指摘 6）
def test_NG_の記録の不具合_No_をパターンのシートと結果の一覧に出す(tmp_path):
    root = project(tmp_path)
    recs = [dict(r, defect="BUG-012") if (r["pattern"] == "P3" and r["kind"] == "expect" and r["no"] == 1) else r for r in good_records()]
    run_dir(root, "order", recs)
    out = tmp_path / "book"
    EB.build_it(root, out, today="2028-02-16")
    wb = load_workbook(next(out.glob("DOC-T06_*_IT-01_*.xlsx")))
    rows = list(wb["1.結果の一覧"].iter_rows(min_row=4, values_only=True))
    col = list(rows[0]).index("不具合 No.")
    body = {r[0]: r for r in rows[1:] if r[0] in ("P1", "P3")}
    assert body["P3"][col] == "BUG-012" and body["P1"][col] in ("—", None)
    kv = {r[0]: r[1] for r in wb["2-3.P3 数量 0 は登録しない"].iter_rows(values_only=True) if r and r[0] and len(r) > 1}
    assert kv["不具合 No."] == "BUG-012"


def test_表紙に確認者と確認日と承認のレビュー記録表の番号の欄があり_回の頭の値を出す(tmp_path):
    root = project(tmp_path)
    run_dir(root, "order", good_records(), dict(RUN, reviewer="品質の担当 1", reviewed_on="2028-02-17", review_no="RV-012"))
    out = tmp_path / "book"
    EB.build_it(root, out, today="2028-02-16")
    cover = {r[0]: r[1] for r in load_workbook(next(out.glob("DOC-T06_*_IT-01_*.xlsx")))["表紙"].iter_rows(values_only=True)
             if r and r[0] and len(r) > 1}
    assert cover["確認者"] == "品質の担当 1" and cover["確認日"] == "2028-02-17" and cover["承認（レビュー記録表の番号）"] == "RV-012"
    empty = tmp_path / "e"
    root2 = project(empty)
    run_dir(root2, "order", good_records())
    EB.build_it(root2, empty / "book", today="2028-02-16")
    cover2 = {r[0]: r[1] for r in load_workbook(next((empty / "book").glob("DOC-T06_*_IT-01_*.xlsx")))["表紙"].iter_rows(values_only=True)
              if r and r[0] and len(r) > 1}
    assert "未記入" in cover2["確認者"] and "未記入" in cover2["承認（レビュー記録表の番号）"]


# ---------------------------------------------------------------- 本物の Excel で刷った大きさ（レビューの指摘 12）
def office_print_issues(xlsx: pathlib.Path, tmp: pathlib.Path) -> tuple[float, list[str]]:
    """本物の Excel で PDF にし、本文の字の一番小さい大きさ（pt）と、画像に重なる本文の字を返す（ページの上下 6% の頭と足は除く）。"""
    import office_export
    import pymupdf
    got = office_export.export(xlsx, tmp, pngs=False)
    assert got.get("pdf"), got
    sizes, over = [], []
    for pg in pymupdf.open(got["pdf"]):
        h = pg.rect.height
        imgs = [pymupdf.Rect(i["bbox"]) for i in pg.get_image_info()]
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    r = pymupdf.Rect(sp["bbox"])
                    if not sp["text"].strip() or r.y1 < h * 0.06 or r.y0 > h * 0.94:
                        continue
                    sizes.append(sp["size"])
                    if any((r & im).get_area() > r.get_area() * 0.5 for im in imgs):
                        over.append(f"{pg.number + 1} 頁: {sp['text'][:20]}")
    return (min(sizes) if sizes else 0.0), over


@pytest.mark.needs_office
@pytest.mark.skipif(not __import__("office_export").available("Excel")[0], reason="Windows の Excel が無い（本物の Office が要るものは手元だけ。CI では飛ぶ）")
def test_本物の_Excel_で刷ると成績書の本文は_9pt_以上で_画像に字が重ならない(books, tmp_path):
    _, out, _ = books
    small, over = office_print_issues(out / "DOC-T06_結合テスト成績書_IT-01_電話の注文の受注登録から倉庫出荷指示まで.xlsx", tmp_path / "pdf")
    assert small >= 9.0, small
    assert over == [], over


def test_案件に配る_workflow_は画面の画像と証跡を公開のリポジトリでは成果物に上げない():
    """公開のリポジトリの Actions の成果物は、サインインした誰でも取れる（GitHub Docs「Downloading workflow artifacts」）。
    画面の画像・成績書の記録を actions/upload-artifact で上げる段は、非公開のときだけ動く条件を持つ。"""
    import re
    bad = []
    for wf in sorted((ROOT / ".github/workflows").glob("*.yml")):
        y = yaml.safe_load(wf.read_text(encoding="utf-8")) or {}
        for jid, job in (y.get("jobs") or {}).items():
            for st in job.get("steps") or []:
                if not str(st.get("uses", "")).startswith("actions/upload-artifact"):
                    continue
                path = str((st.get("with") or {}).get("path", ""))
                if re.search(r"visual/|out/evidence|\.png", path) and "github.event.repository.private" not in str(st.get("if", "")):
                    bad.append(f"{wf.name} {jid} {st.get('name') or path}")
    assert bad == [], bad


# ---------------------------------------------------------------- 本物の Excel で開ける文字の塊（直しの見直し R1）
def blank_runs(xlsx: pathlib.Path) -> list[str]:
    """xlsx の中の文字の塊（共有の文字列と、セルの中の文字列の <r>）のうち、空白だけのもの。
    本物の Excel 16.0 は、空白だけの塊のあるファイルを開けない（HR=800A03EC。2026-12-25 に実測）。Office 無しで読める形で見る。"""
    import re
    import zipfile
    bad = []
    with zipfile.ZipFile(xlsx) as z:
        for n in z.namelist():
            if n == "xl/sharedStrings.xml" or n.startswith("xl/worksheets/sheet"):
                x = z.read(n).decode("utf-8")
                for run in re.findall(r"<(?:\w+:)?r>(.*?)</(?:\w+:)?r>", x, re.S):
                    m = re.search(r"<(?:\w+:)?t(?:\s[^>]*)?>(.*?)</(?:\w+:)?t>|<(?:\w+:)?t(?:\s[^>]*)?/>", run, re.S)
                    if m and not (m.group(1) or "").strip():
                        bad.append(f"{xlsx.name} {n}: {m.group(1)!r}")
    return bad


@pytest.mark.parametrize("text", ["IT-01_P\n01_S02", "x_1 y_2", "order_no\u3000status_cd", "a_b\n"])
def test_等幅の語の間の空白だけを文字の塊にしない(text):
    rt = EB._rich(text, "BIZ UDPゴシック", 10)
    blocks = [b for b in rt if not isinstance(b, str)] if not isinstance(rt, str) else []
    assert blocks and all(b.text.strip() for b in blocks), [b.text for b in blocks]
    assert "".join(b.text for b in blocks) == text   # 字を落とさない


def _db_run_wrapping(root: pathlib.Path) -> pathlib.Path:
    """DB の前後とログのある回。識別子が空白 1 字で並ぶログの行と、見出しの長さを 1 字ずつ変えた表 40 個
    （どこかで折り返しがファイル名の識別子の中に当たる）を持つ。前の作り方では空白だけの文字の塊ができる。"""
    d = _db_run(root)
    (d / "IT-01_P01_S02.log").write_text('2028-02-15T10:02:00+09:00 order_no status_cd J0000001 {"request_id": "IT-01_P01_S02"}\n', encoding="utf-8")
    data = json.loads((d / "IT-01_P01_S02.db.json").read_text(encoding="utf-8"))
    one = data["tables"][0]
    data["tables"] = [dict(one, where=f"order_no like '{'J' * k}%'") for k in range(1, 41)]
    (d / "IT-01_P01_S02.db.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return d


def test_DB_の前後とログのある成績書に空白だけの文字の塊が無い(tmp_path):
    root = data_project(tmp_path)
    _db_run_wrapping(root)
    made = EB.build_it(root, tmp_path / "book", today="2028-02-16")
    bad = [b for p in made for b in blank_runs(p)]
    assert bad == [], bad


def test_出来た雛形の_Excel_に空白だけの文字の塊が無い():
    """同じ作り方（文字の塊を並べる書き方）は flow_sheet にもある。雛形の全部の xlsx を見る。"""
    blanks = ROOT.parent / "docs/templates/blank"
    if not blanks.is_dir():
        pytest.skip("汎用版の雛形が無い（案件の側）")
    bad = [b for p in sorted(blanks.rglob("*.xlsx")) for b in blank_runs(p)]
    assert bad == [], bad[:10]


@pytest.mark.needs_office
@pytest.mark.skipif(not __import__("office_export").available("Excel")[0], reason="Windows の Excel が無い（本物の Office が要るものは手元だけ。CI では飛ぶ）")
def test_本物の_Excel_で_DB_の前後とログのある成績書も開けて_本文は_9pt_以上(tmp_path):
    root = data_project(tmp_path / "p")
    _db_run_wrapping(root)
    out = tmp_path / "book"
    EB.build_it(root, out, today="2028-02-16")
    small, over = office_print_issues(next(out.glob("DOC-T06_*_IT-01_*.xlsx")), tmp_path / "pdf")
    assert small >= 9.0, small
    assert over == [], over


# ---------------------------------------------------------------- 手順が求める証跡で判定する（直しの見直し R3 ほか）
def _p1_only(recs: list[dict]) -> list[dict]:
    return [r for r in recs if r["pattern"] == "P1"]


def test_画面の要る手順に画面が無く_0_行のログだけなら_OK_にせず検査の誤りにする(tmp_path):
    root = data_project(tmp_path)
    recs = _p1_only(good_records())
    recs[1] = {k: v for k, v in recs[1].items() if k != "image"} | {"log": "IT-01_P01_S02.log"}
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S02.log").write_text("", encoding="utf-8")   # 0 行のログ（api がまだログを出さない）
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and "手順 2" in r["note"] and "画面" in r["note"], r
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("IT-01 P1" in m and "手順 2" in m and "画面" in m for m in msgs), msgs


def test_仕様がログを求める手順は_1_行以上のログが無ければ_OK_にしない(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": 2, "log": True}])
    recs = _p1_only(good_records())
    recs[1] = dict(recs[1], log="IT-01_P01_S02.log")
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S02.log").write_text("\n", encoding="utf-8")
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and "ログ" in r["note"], r
    (d / "IT-01_P01_S02.log").write_text('2028-02-15T10:02:00+09:00 {"request_id": "IT-01_P01_S02"}\n', encoding="utf-8")
    seal(root, d)
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "OK", r


def test_仕様が_DB_を求める手順は_DB_の記録が無ければ_OK_にしない(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": 2, "db": [{"table": "order_header", "where": "order_no = 'J0000001'"}]}])
    run_dir(root, "order", _p1_only(good_records()))
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and "DB" in r["note"], r


def test_画面の無い手順と仕様に印を付けた手順だけは_画面が無くてよい(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": 2, "screen": False, "log": True}])
    recs = _p1_only(good_records())
    recs[1] = {k: v for k, v in recs[1].items() if k != "image"} | {"log": "IT-01_P01_S02.log"}
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S02.log").write_text('2028-02-15T10:02:00+09:00 {"request_id": "IT-01_P01_S02"}\n', encoding="utf-8")
    seal(root, d)
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "OK", r
    assert not [m for lv, w, m in EB.check(root) if lv == "error" and "screen" in m], "screen の欄を誤りにしない"


def test_pytest_fail_で止まった手順も_error_を残し_NG_にする(tmp_path):
    root = data_project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], []))
    with pytest.raises(pytest.fail.Exception):
        with rec.step("IT-01", "P1", 1, page=FakePage(), log=False):
            pytest.fail("画面が出ない")
    line = json.loads((root / "out/evidence/order/results.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert "画面が出ない" in line.get("error", ""), line
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "NG" and "手順 1 で止まった" in r["note"], r


def test_前の回の手順の欠けは_後の回がそろえば誤りに残さず注意にする(tmp_path):
    root = data_project(tmp_path)
    old = [r for r in _p1_only(good_records()) if not (r["kind"] == "step" and r["no"] == 2)]
    run_dir(root, "order-1", old)
    run_dir(root, "order-2", _p1_only(good_records()), dict(RUN, started="2028-02-16T10:00:00+09:00", finished="2028-02-16T10:20:00+09:00"))
    probs = EB.check(root)
    assert not [m for lv, _, m in probs if lv == "error" and "IT-01 P1" in m and "手順" in m], probs
    assert any(lv == "warn" and "order-1" in w and "IT-01 P1" in m for lv, w, m in probs), probs


def test_撮り方の約束の置き場所の行は_公開のリポジトリでは成果物に置かないと合う():
    t = (ROOT / ".claude/skills/build-loop/references/evidence.md").read_text(encoding="utf-8")
    assert "Actions では成果物として配る" not in t


# ---------------------------------------------------------------- 最後の見直し F1〜F3 と、書き間違いで黙って緩む欄の一覧
@pytest.mark.parametrize("raise_it,mark,word", [
    (lambda: (_ for _ in ()).throw(KeyboardInterrupt()), "aborted", "中断"),
    (lambda: (_ for _ in ()).throw(SystemExit(3)), "aborted", "中断"),
    (lambda: pytest.skip("環境が無い"), "skipped", "飛ばした"),
    (lambda: pytest.xfail("既知の不具合"), "skipped", "飛ばした"),
])
def test_中断と飛ばしは_NG_にせず印を残して未実施にし_投げ直す(tmp_path, raise_it, mark, word):
    root = data_project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], []))
    with pytest.raises(BaseException) as got:
        with rec.step("IT-01", "P1", 1, page=FakePage(), log=False):
            raise_it()
    assert not isinstance(got.value, Exception) or type(got.value).__module__.startswith("_pytest")
    line = json.loads((root / "out/evidence/order/results.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line.get(mark) and not line.get("error"), line
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and word in r["note"], r


def test_中断した回は_最新の回として成績書の結果に使わない(tmp_path):
    root = data_project(tmp_path)
    run_dir(root, "order-1", _p1_only(good_records()))
    late = dict(RUN, started="2028-02-16T10:00:00+09:00", finished="2028-02-16T10:01:00+09:00")
    run_dir(root, "order-2", [dict(_p1_only(good_records())[0], aborted="KeyboardInterrupt")], late)
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "OK" and r["dir"].name == "order-1", r
    assert any(lv == "warn" and "order-2" in w and "中断" in m for lv, w, m in EB.check(root))


def test_evidence_の欄が_list_でないと検査の誤りにし_正しい書き方を出し_OK_にしない(tmp_path):
    root = data_project(tmp_path, evidence={"step": 2, "db": [{"table": "order_header", "where": "order_no = 'J0000001'"}]})
    run_dir(root, "order", _p1_only(good_records()))
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("evidence" in m and "list" in m and "正しい書き方" in m for m in msgs), msgs
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and "evidence" in r["note"], r


@pytest.mark.parametrize("entry,key", [({"step": 2, "logs": True}, "logs"), ({"step": 2, "database": [{"table": "order_header"}]}, "database"),
                                       ({"step": 2, "db": [{"table": "order_header", "where": "order_no = 'J0000001'", "wher": "x"}]}, "wher")])
def test_evidence_の欄の知らないキーは検査の誤りにし_OK_にしない(tmp_path, entry, key):
    root = data_project(tmp_path, evidence=[entry])
    run_dir(root, "order", _p1_only(good_records()))
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any(key in m and "正しい書き方" in m for m in msgs), msgs
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施", r


def test_欄に書いた表が記録の_DB_に全部無ければ未実施にし_足りない表の名前を出す(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": 2, "db": [{"table": "order_header", "where": "order_no = 'J0000001'"},
                                                               {"table": "order_detail", "where": "order_no = 'J0000001'"}]}])
    recs = _p1_only(good_records())
    recs[1] = dict(recs[1], db="IT-01_P01_S02.db.json")
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S02.db.json").write_text(json.dumps({"tables": [{"table": "order_header", "where": "order_no = 'J0000001'", "key": ["order_no"],
                                                                     "before": [], "after": [{"order_no": "J0000001"}]}], "masked": []}), encoding="utf-8")
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and "order_detail" in r["note"], r
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("order_detail" in m for m in msgs), msgs


def test_画面が足りない誤りに_画面の無い手順の書き方を出す(tmp_path):
    root = data_project(tmp_path)
    recs = [r for r in _p1_only(good_records()) if not (r["kind"] == "step" and r["no"] == 2)]
    run_dir(root, "order", recs)
    msgs = [m for lv, _, m in EB.check(root) if lv == "error" and "手順 2" in m]
    assert any("screen: false" in m for m in msgs), msgs


@pytest.mark.parametrize("result", ["ok", "合格", ""])
def test_期待値の_result_が_OK_か_NG_でない記録は_確かめていないものとして扱う(tmp_path, result):
    root = data_project(tmp_path)
    recs = [dict(r, result=result) if (r["kind"] == "expect" and r["no"] == 1) else r for r in _p1_only(good_records())]
    run_dir(root, "order", recs)
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施", r


def test_仕様に手順の無いパターンは_期待値だけで_OK_にしない(tmp_path):
    root = data_project(tmp_path)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    spec["items"][0]["patterns"][0].pop("steps")
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_dir(root, "order", [r for r in _p1_only(good_records()) if r["kind"] == "expect"])
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and "手順" in r["note"], r


def test_全部の手順を画面の無い印にして何も求めないパターンは注意に出す(tmp_path):
    root = data_project(tmp_path, evidence=[{"step": i, "screen": False} for i in (1, 2, 3)])
    assert any(lv == "warn" and "IT-01 P1" in w and "求める記録が 1 つも無い" in m for lv, w, m in EB.check(root))


def test_仕様を書く担当の決めに_evidence_の欄と画面の無い手順の書き方がある():
    t = (ROOT / ".claude/agents/test-designer.md").read_text(encoding="utf-8")
    assert "evidence" in t and "screen: false" in t and "where" in t


@pytest.mark.parametrize("bad", [{"table": "order_header", "wher": "order_no = 'J0000001'"}, {"tabel": "order_header"}])
def test_記録係に渡す表の指定の知らないキーは取る前に止める(tmp_path, bad):
    root = data_project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], []))
    with pytest.raises(ValueError, match="table・where・newest"):
        with rec.step("IT-01", "P1", 1, page=FakePage(), db=[bad], log=False):
            pass


def test_回の頭の知らないキーは注意に出す(tmp_path):
    root = data_project(tmp_path)
    run_dir(root, "order", _p1_only(good_records()), dict(RUN, reviwer="確認者"))
    assert any(lv == "warn" and "run.json" in w and "reviwer" in m and "reviewer" in m for lv, w, m in EB.check(root))


def test_記録の行の知らないキーは注意に出す(tmp_path):
    root = data_project(tmp_path)
    recs = _p1_only(good_records())
    recs[0] = dict(recs[0], defects="BUG-1")
    run_dir(root, "order", recs)
    assert any(lv == "warn" and "results.jsonl" in w and "defects" in m for lv, w, m in EB.check(root))


# ---------------------------------------------------------------- 原本を読む入口を 1 か所にし、知らないキーは全部止める（最後の確かめ G1・G2）
# 証跡の判定に使う欄。ここの書き間違いは誤り、ほかの欄は注意
JUDGE_KEYS = {"item": {"id", "patterns", "pending"}, "pattern": {"id", "steps", "expected", "pending", "evidence"},
              "evidence": {"step", "db", "log", "screen"}, "db": {"table", "where"}}


def _variants(key: str) -> list[str]:
    """キーの書き間違いの形: 1 字抜き・頭を大文字・余分な字。"""
    mid = len(key) // 2
    return [key[:mid] + key[mid + 1:], key[:1].upper() + key[1:], key + key[-1]]


def _db_ok_project(tmp: pathlib.Path) -> tuple[pathlib.Path, dict]:
    """P1 の手順 2 に DB の表を求め、その表を取った記録のある案件（そのままなら OK）。"""
    entry = {"step": 2, "db": [{"table": "order_header", "where": "order_no = 'J0000001'"}], "log": False, "screen": True}
    root = data_project(tmp, evidence=[entry])
    recs = _p1_only(good_records())
    recs[1] = dict(recs[1], db="IT-01_P01_S02.db.json")
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S02.db.json").write_text(json.dumps({"tables": [{"table": "order_header", "where": "order_no = 'J0000001'", "key": ["order_no"],
                                                                     "before": [], "after": [{"order_no": "J0000001"}]}], "masked": []}),
                                             encoding="utf-8")
    seal(root, d)
    return root, entry


def _cases() -> list[tuple[str, str, str]]:
    out = []
    for stage, name in (("item", "ITEM_KEYS"), ("pattern", "PATTERN_KEYS"), ("evidence", "EVIDENCE_KEYS"), ("db", "DB_KEYS")):
        keys = getattr(EB, name, None)
        if keys is None:   # 一覧が無ければ落ちる 1 件にする（集めの誤りでほかの試験を巻き込まない）
            out.append((stage, name, name))
            continue
        for k in keys:
            for v in _variants(k):
                if v not in keys:
                    out.append((stage, k, v))
    return out


@pytest.mark.parametrize("stage,key,bad", _cases())
def test_原本の知らないキーは段を問わず全部止め_成績書も未実施にし_近い名前を出す(tmp_path, stage, key, bad):
    root, entry = _db_ok_project(tmp_path)
    before = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert before["verdict"] == "OK", before   # 書き間違いの前は合格する原本と記録
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    it = spec["items"][0]
    p = it["patterns"][0]
    target = {"item": it, "pattern": p, "evidence": p["evidence"][0], "db": p["evidence"][0]["db"][0]}[stage]
    target[bad] = copy.deepcopy(target.get(key, True))
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    if key in JUDGE_KEYS[stage]:   # 証跡の判定に使う欄の書き間違いは誤り。check を回さずに成績書を作っても OK にしない
        msgs = [m for lv, _, m in EB.check(root) if lv == "error" and bad in m]
        assert msgs and any(f"{key} の書き間違いか" in m for m in msgs), (bad, msgs)
        assert r["verdict"] == "未実施" and bad in r["note"], r
    else:   # 判定に使わない欄は注意にとどめ、判定は変えない（J2 の決め。知らない欄で正しい原本を未実施にしない）
        msgs = [m for lv, _, m in EB.check(root) if lv == "warn" and bad in m]
        assert msgs and any(f"{key} の書き間違いか" in m for m in msgs), (bad, msgs)
        assert not [m for lv, _, m in EB.check(root) if lv == "error" and bad in m]
        assert r["verdict"] == "OK", r


@pytest.mark.parametrize("step", ["2", True, 4, 0])
def test_evidence_の手順の番号の誤りは_成績書の側でも未実施にする(tmp_path, step):
    root = data_project(tmp_path, evidence=[{"step": step, "log": True}])
    run_dir(root, "order", _p1_only(good_records()))
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and "手順" in r["note"], r


@pytest.mark.parametrize("field,value", [("steps", [{"text": "ログインする"}]), ("expected", [["入れ子"]]), ("steps", "ログインする")])
def test_手順と期待値の段も文字の_list_でなければ止める(tmp_path, field, value):
    root = data_project(tmp_path)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    spec["items"][0]["patterns"][0][field] = value
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_dir(root, "order", _p1_only(good_records()))
    assert any(lv == "error" and field in m for lv, _, m in EB.check(root))
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施", r


def test_飛ばした回は判定に使い_前の回の_OK_を出さずに未実施にする(tmp_path):
    root = data_project(tmp_path)
    run_dir(root, "order-1", _p1_only(good_records()))
    late = dict(RUN, started="2028-02-16T10:00:00+09:00", finished="2028-02-16T10:01:00+09:00")
    run_dir(root, "order-2", [dict(_p1_only(good_records())[0]), dict(_p1_only(good_records())[1], image="", skipped="Skipped: 環境が無い")], late)
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "未実施" and r["dir"].name == "order-2" and "飛ばした" in r["note"], r


def test_雛形の結合テストの原本は_入口の検査で知らないキーと形の誤りが出ない():
    # 雛形の値は仮置き（「ここにテーブル名を書く」・手順 1 個に evidence の手順 2）で、値の誤りは前からある。キーと形だけを見る
    spec = EB.load_spec(ROOT / "templates/blank/原本")
    msgs = [m for ms in EB.spec_problems(spec).values() for m, _ in ms]
    assert spec and not [m for m in msgs if "知らないキー" in m or "list で書く" in m or "の形でない" in m], msgs


# ---------------------------------------------------------------- 入口の前で捨てない（H2）・#103 の links（H1）・手引きの例と一覧のずれ
def _put_spec(root: pathlib.Path, spec: dict) -> None:
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize("how,word", [("no_id", "id が無い"), ("Id", "id の書き間違いか"), ("str", "の形でない"), ("patterns_dict", "patterns")])
def test_番号の無いシナリオや形の誤ったシナリオを捨てず_誤りにし_成績書に未実施で出す(tmp_path, how, word):
    root = data_project(tmp_path)
    n0 = len(EB.results(root, EB.load_spec(root), []))
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    it2 = spec["items"][1]
    if how == "no_id":
        it2.pop("id")
    elif how == "Id":
        it2["Id"] = it2.pop("id")
    elif how == "str":
        spec["items"][1] = "IT-02 与信超過の保留受注の承認"
    else:
        it2["patterns"] = {"P1": it2["patterns"][0]}
    _put_spec(root, spec)
    msgs = [m for lv, w, m in EB.check(root) if lv == "error" and ("2 番目のシナリオ" in m or "IT-02" in w)]
    assert any(word in m for m in msgs), msgs
    res = EB.results(root, EB.load_spec(root), [])
    assert len(res) == n0, sorted(res)   # 判定の数が減らない（黙って消えない）
    broken = [r for k, r in res.items() if not k[0] == "IT-01"]
    assert broken and all(r["verdict"] == "未実施" and word.split()[0] in r["note"] for r in broken), broken


@pytest.mark.parametrize("bad", ["no_id", "str"])
def test_番号の無いパターンは何番目かを出して誤りにし_成績書に未実施で出す(tmp_path, bad):
    root = data_project(tmp_path)
    n0 = len(EB.results(root, EB.load_spec(root), []))
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    p3 = spec["items"][0]["patterns"][2]
    if bad == "no_id":
        p3.pop("id")
    else:
        spec["items"][0]["patterns"][2] = "数量 0 は登録しない"
    _put_spec(root, spec)
    msgs = [m for lv, _, m in EB.check(root) if lv == "error"]
    assert any("IT-01 の 3 番目のパターン" in m for m in msgs) and not any("None" in m for m in msgs), msgs
    res = EB.results(root, EB.load_spec(root), [])
    assert len(res) == n0 and any(k[0] == "IT-01" and r["verdict"] == "未実施" and "3 番目のパターン" in r["note"]
                                  for k, r in res.items()), sorted(res)


def test_パターンの_id_の書き間違いの文は何番目のパターンかを出す(tmp_path):
    root = data_project(tmp_path)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    p3 = spec["items"][0]["patterns"][2]
    p3["Id"] = p3.pop("id")
    _put_spec(root, spec)
    msgs = [m for lv, _, m in EB.check(root) if lv == "error" and "Id" in m]
    assert msgs and all("None" not in m and "3 番目のパターン" in m for m in msgs), msgs


def test_テストの段の作業が足す_links_はシナリオとパターンに書いても誤りにしない(tmp_path):
    root = data_project(tmp_path)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    spec["items"][0]["links"] = ["SC-01→SC-02"]
    spec["items"][0]["patterns"][0]["links"] = ["SC-01→SC-02", "FN-001→FN-012"]
    _put_spec(root, spec)
    assert EB.spec_problems(EB.load_spec(root)) == {}


def _schema_keys() -> dict[str, set[str]]:
    """schemas.md の結合テストの例（integration-tests.yaml の章のコードの塊と、「integration-tests.yaml のパターン」の塊）に出るキー。"""
    text = (ROOT / ".claude/skills/design-docs/references/schemas.md").read_text(encoding="utf-8")
    blocks = []
    sec = re.search(r"(?ms)^## integration-tests\.yaml.*?(?=^## )", text)
    blocks += re.findall(r"(?ms)^```yaml\n(.*?)^```", sec.group(0)) if sec else []
    blocks += [b for b in re.findall(r"(?ms)^```yaml\n(.*?)^```", text) if b.startswith("# integration-tests.yaml")]
    out: dict[str, set[str]] = {"item": set(), "pattern": set(), "evidence": set(), "db": set()}
    for b in blocks:
        for m in re.finditer(r"シナリオに足した欄: ([^\n]+)", b):
            out["item"] |= set(re.findall(r"([a-z_]+)（", m.group(1))) | set(re.findall(r"(?:^|・)([a-z_]+)(?=・|（|$)", m.group(1)))
        y = yaml.safe_load(b) or {}
        items = y.get("items") if isinstance(y, dict) and "items" in y else (y if isinstance(y, list) else [])
        pats = [p for it in items if isinstance(it, dict) for p in it.get("patterns") or []]
        for it in items:
            if isinstance(it, dict):
                out["item"] |= set(it)
        if isinstance(y, dict) and isinstance(y.get("patterns"), list):
            pats += y["patterns"]
        for p in pats:
            if isinstance(p, dict) and str(p.get("id", "")).startswith("P"):
                out["pattern"] |= set(p)
                for e in p.get("evidence") or []:
                    out["evidence"] |= set(e)
                    for d in e.get("db") or []:
                        out["db"] |= set(d)
    return out


def test_手引きの結合テストの例に出るキーは全部キーの一覧にある():
    keys = _schema_keys()
    assert keys["item"] >= {"id", "patterns", "apis", "pending"} and keys["pattern"] >= {"id", "steps", "evidence"}, keys   # 例を読めている
    lists = {"item": EB.ITEM_KEYS, "pattern": EB.PATTERN_KEYS, "evidence": EB.EVIDENCE_KEYS, "db": EB.DB_KEYS}
    lack = {k: sorted(v - set(lists[k])) for k, v in keys.items() if v - set(lists[k])}
    assert not lack, f"手引き（schemas.md）の例にあって、evidence_book のキーの一覧に無いキー: {lack}"


def test_雛形の結合テストの原本は_エンティティと合わせても入口の誤りが_0_件():
    root = ROOT / "templates/blank/原本"
    assert EB.load_spec(root) and EB.spec_problems(EB.load_spec(root), EC.entities(root)) == {}



# ---------------------------------------------------------------- J1 id の重なり・J2 知らない欄は注意（判定に使う欄の書き間違いだけ誤り）
def _raw_count(spec: dict) -> int:
    """原本のパターンの数。パターンの list が無い・空・形の崩れたシナリオは 1 行（判定の行に「—」で出す）と数える。"""
    n = 0
    for it in spec["items"]:
        pats = it.get("patterns") if isinstance(it, dict) else None
        n += len(pats) if isinstance(pats, list) and pats else 1
    return n


def _mixed_spec(seed: int) -> dict:
    """番号の無い・重なる・形の崩れたシナリオとパターンを混ぜた原本（種は固定）。"""
    import random
    rnd = random.Random(seed)
    good = lambda pid: {"id": pid, "name": "通る", "steps": ["登録する"], "expected": ["確定になる"]}
    kinds = ["good", "no_id", "dup_it", "dup_p", "str_it", "dict_pats", "str_p", "no_id_p", "empty_pats"]
    items = []
    for i in range(12):
        k = rnd.choice(kinds)
        it = {"id": f"IT-{i + 1:02d}", "name": f"流れ {i}", "patterns": [good("P1"), good("P2")]}
        if k == "no_id":
            it.pop("id")
        elif k == "dup_it":
            it["id"] = "IT-01"
        elif k == "dup_p":
            it["patterns"].append(good("P1"))
        elif k == "str_it":
            it = f"IT-{i + 1:02d} 文字だけのシナリオ"
        elif k == "dict_pats":
            it["patterns"] = {"P1": good("P1")}
        elif k == "str_p":
            it["patterns"].append("文字だけのパターン")
        elif k == "no_id_p":
            it["patterns"].append({"name": "番号なし", "steps": ["登録する"], "expected": ["確定"]})
        elif k == "empty_pats":
            it["patterns"] = []
        items.append(it)
    return {"meta": {"title": "結合テスト"}, "items": items}


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_判定の行の数は_番号の無い_重なる_形の崩れた物を混ぜても原本のパターンの数と同じ(tmp_path, seed):
    root = project(tmp_path)
    spec = _mixed_spec(seed)
    _put_spec(root, spec)
    res = EB.results(root, EB.load_spec(root), [])
    assert len(res) == _raw_count(spec), (len(res), _raw_count(spec), sorted(res))


@pytest.mark.parametrize("where", ["scenario", "pattern"])
def test_シナリオの_id_とパターンの_id_の重なりは誤りにし_両方を未実施で出す(tmp_path, where):
    root = data_project(tmp_path)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    if where == "scenario":
        spec["items"][1]["id"] = "IT-01"
        spec["items"][1]["patterns"][0]["id"] = "P1"
    else:
        spec["items"][0]["patterns"].append(copy.deepcopy(spec["items"][0]["patterns"][0]))
    _put_spec(root, spec)
    run_dir(root, "order", _p1_only(good_records()))
    assert any(lv == "error" and "重なる" in m for lv, _, m in EB.check(root))
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))
    assert len(res) == _raw_count(spec)
    both = [r for k, r in res.items() if k[0].startswith("IT-01") and k[1].startswith("P1")]
    assert len(both) == 2 and all(r["verdict"] == "未実施" and "重なる" in r["note"] for r in both), both


def test_ほかの道具が読むパターンの欄と知らない欄は_判定を変えず_知らない欄は注意にとどめる(tmp_path):
    root = data_project(tmp_path)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    p = spec["items"][0]["patterns"][0]
    p.update({"fn": ["FN-001"], "screens": ["SC-01"], "apis": ["API-01"], "batches": ["BT-01"], "interfaces": ["IF-01"], "memo": "見直す"})
    _put_spec(root, spec)
    run_dir(root, "order", _p1_only(good_records()))
    out = EB.check(root)
    assert not [m for lv, _, m in out if lv == "error" and ("memo" in m or "batches" in m)], out
    assert any(lv == "warn" and "memo" in m for lv, _, m in out), out
    r = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]
    assert r["verdict"] == "OK", r


def test_YAML_の_on_のキーは真偽にならず_書かれた字のまま知らないキーと知らせる(tmp_path):
    """原本を読む入口（source_yaml）がキーを書かれた字のまま読む。PyYAML を直に使うと True になり、何の欄か分からなかった。"""
    root = data_project(tmp_path)
    (root / EB.SPEC).write_text((root / EB.SPEC).read_text(encoding="utf-8").replace("  - id: P1\n", "  - id: P1\n    on: 画面\n", 1),
                                encoding="utf-8")
    msgs = [m for _, _, m in EB.check(root) if "知らないキー" in m]
    assert msgs and all("の on は知らないキー" in m for m in msgs) and not any("True" in m for m in msgs), msgs


def _tool_read_keys(path: pathlib.Path) -> dict[str, set[str]]:
    """道具の関数のうち、結合テストの原本（integration-tests）を読むものが、シナリオとパターンで .get するキー。"""
    import ast
    src = path.read_text(encoding="utf-8")
    out: dict[str, set[str]] = {"item": set(), "pattern": set()}
    for fn in [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef)]:
        seg = lambda n: ast.get_source_segment(src, n) or ""
        sources = {t.id for n in ast.walk(fn) if isinstance(n, ast.Assign) and "integration-tests" in seg(n.value)
                   for t in n.targets if isinstance(t, ast.Name)}
        scen: set[str] = set()
        pat: set[str] = set()
        consts: dict[str, set[str]] = {}
        loops = [n for n in ast.walk(fn) if isinstance(n, (ast.For, ast.comprehension)) and isinstance(n.target, ast.Name)]
        for _ in range(3):
            for n in loops:
                it, names, s = n.iter, {x.id for x in ast.walk(n.iter) if isinstance(x, ast.Name)}, seg(n.iter)
                if isinstance(it, (ast.Tuple, ast.List)) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in it.elts):
                    consts[n.target.id] = {e.value for e in it.elts}
                elif '"patterns"' in s and names & scen:
                    pat.add(n.target.id)
                elif "integration-tests" in s or names & sources:
                    scen.add(n.target.id)
        for n in ast.walk(fn):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and isinstance(n.func.value, ast.Name) and n.args:
                kind = "item" if n.func.value.id in scen else "pattern" if n.func.value.id in pat else None
                a = n.args[0]
                if kind and isinstance(a, ast.Constant) and isinstance(a.value, str):
                    out[kind].add(a.value)
                elif kind and isinstance(a, ast.Name) and a.id in consts:
                    out[kind] |= consts[a.id]
    return out


@pytest.mark.parametrize("tool", ["test_trace.py", "spec_check.py", "level_cover.py"])
@pytest.mark.listing
def test_原本を読むほかの道具がシナリオとパターンで読む欄は全部キーの一覧にある(tool):
    path = ROOT / "tools" / tool
    if not path.exists():
        pytest.skip(f"{tool} はこの版に無い")
    got = _tool_read_keys(path)
    lack = {k: sorted(v - set(EB.ITEM_KEYS if k == "item" else EB.PATTERN_KEYS)) for k, v in got.items()}
    assert not any(lack.values()), f"{tool} が読むのに evidence_book のキーの一覧に無い欄: {lack}"


# ---------------------------------------------------------------- 成績書の置き場所はテストの段のフォルダ（#106 の取り込みの後）
XT = "docs/02-design/06-tests/external-tests.yaml"   # 外部結合の原本（#103。段は原本のファイルで決まる）


def _outer_records(xid: str) -> list[dict]:
    t = "2028-02-15T10:1{}:00+09:00"
    return [{"kind": "step", "it": xid, "pattern": "P1", "no": 1, "image": f"{xid}_P01_S01.png", "at": t.format(1)},
            {"kind": "step", "it": xid, "pattern": "P1", "no": 2, "image": f"{xid}_P01_S02.png", "at": t.format(2)},
            {"kind": "expect", "it": xid, "pattern": "P1", "no": 1, "actual": "受注明細が確定", "result": "OK",
             "image": f"{xid}_P01_E1.png", "at": t.format(2)}]


def _two_levels(tmp: pathlib.Path, extra_outer: int = 0, shape: str = "新しい形") -> pathlib.Path:
    """IT-01 が内部結合、外部 IF（IF-01）を通る 2 本目が外部結合の案件。
    新しい形: 2 本目を外部結合の原本（external-tests.yaml）に XT-01 で置く。
    前の版の形: 2 本目を IT-02 のまま結合テストの原本（integration-tests.yaml）に残す（外部 IF を通るので外部結合に数える。決め 2026-12-25）。
    extra_outer は新しい形の外部結合の原本の後ろに足すシナリオの数（XT-02 から）。"""
    root = project(tmp)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    inner, outer = spec["items"][0], spec["items"][1]
    inner.pop("interfaces", None)
    outer["interfaces"] = ["IF-01"]
    outer["patterns"][0]["ran"] = [{"with": "本物", "date": "2028-02-15", "result": "合格"}]   # 本物の相手と回した記録（無ければ済みに数えない）
    if shape == "新しい形":
        outer["id"] = "XT-01"
        outs = [outer] + [{**outer, "id": f"XT-{n:02d}", "name": f"外部結合の {n} 本目"} for n in range(2, 2 + extra_outer)]
        spec["items"] = [inner]
        (root / XT).write_text(yaml.safe_dump({"items": outs, "partners": [{"interface": "IF-01", "environment": "相手の検証環境"}]}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_dir(root, "order", good_records() + _outer_records(str(outer["id"])), dict(RUN, **{"with": "本物"}))
    return root


SHAPES = {"新しい形": "XT-01", "前の版の形": "IT-02"}   # 外部結合のシナリオの番号


def _names(d: pathlib.Path) -> list[str]:
    return sorted(p.name for p in d.glob("*.xlsx"))


@pytest.mark.parametrize("shape", SHAPES)
def test_結合テスト成績書は段のフォルダに分けて出し_内部結合と外部結合を混ぜない(tmp_path, shape):
    """外部結合は external-tests.yaml と、integration-tests.yaml に残った外部 IF を通るシナリオ（前の版の形）。"""
    root = _two_levels(tmp_path, shape=shape)
    xid = SHAPES[shape]
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    base = root / "out/evidence/成績書"
    assert _names(base) == []   # 段のフォルダの外（前の既定の置き場所）には出さない
    inner, outer = _names(base / "42-内部結合テスト"), _names(base / "43-外部結合テスト")
    assert "DOC-T06_結合テスト成績書_00_一覧.xlsx" in inner and "DOC-T06_結合テスト成績書_00_一覧.xlsx" in outer
    assert [n for n in inner if "_00_一覧" not in n and "_IT-01_" not in n] == [] and any("_IT-01_" in n for n in inner), inner
    assert [n for n in outer if "_00_一覧" not in n and f"_{xid}_" not in n] == [] and any(f"_{xid}_" in n for n in outer), outer
    ws = load_workbook(base / "43-外部結合テスト/DOC-T06_結合テスト成績書_00_一覧.xlsx")["1.シナリオごとの結果"]
    assert [r[0] for r in ws.iter_rows(min_row=5, values_only=True) if r[0]] == [xid]


def _outer_book(tmp: pathlib.Path, shape: str) -> tuple[list[list], int]:
    """外部結合の成績書のパターンのシートの字（番号はそろえる）と、貼った画像の数。"""
    root = _two_levels(tmp, shape=shape)
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    p = next((root / "out/evidence/成績書/43-外部結合テスト").glob(f"DOC-T06_*_{SHAPES[shape]}_*.xlsx"))
    wb = load_workbook(p)
    cells, images = [], 0
    for ws in wb.worksheets[1:]:   # 表紙（シナリオ No. は原本の中の番号）は比べない
        images += len(ws._images)
        cells += [[re.sub(r"No\.\s*\d+", "No.", str(v).replace(SHAPES[shape], "X")) if v is not None else None for v in r]
                  for r in ws.iter_rows(values_only=True)]
    return cells, images


def test_外部結合の成績書は_新しい形でも前の版の形でも_同じシナリオと証跡を出す(tmp_path):
    new, old = _outer_book(tmp_path / "new", "新しい形"), _outer_book(tmp_path / "old", "前の版の形")
    assert new[1] == old[1] and new[1] > 0, (new[1], old[1])
    assert new[0] == old[0]
    assert any("OK" in str(v) for r in new[0] for v in r)


def test_外部結合の原本が無ければ_外部結合の段のフォルダは作らない(tmp_path):
    root = _two_levels(tmp_path)
    (root / XT).unlink()
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    base = root / "out/evidence/成績書"
    assert not (base / "43-外部結合テスト").exists()
    assert any("_IT-01_" in n for n in _names(base / "42-内部結合テスト"))


def test_出し先を渡しても_その下を段のフォルダに分ける(tmp_path):
    root = _two_levels(tmp_path)
    out = tmp_path / "books"
    assert EB.main(["it", "--root", str(root), "--out", str(out), "--date", "2028-02-16"]) == 0
    assert _names(out) == []
    assert any("_IT-01_" in n for n in _names(out / "42-内部結合テスト"))
    assert any("_XT-01_" in n for n in _names(out / "43-外部結合テスト"))


def test_単体テスト成績書は単体テストの段のフォルダに出す(tmp_path):
    root = project(tmp_path)
    u = root / "specs/unit"
    u.mkdir(parents=True)
    (u / "FN-001.yaml").write_text(yaml.safe_dump({"items": [{"id": "UT-001", "fn": ["FN-001"], "expected": "201 を返す"}]},
                                                  allow_unicode=True), encoding="utf-8")
    assert EB.main(["unit", "--root", str(root), "--date", "2028-02-16"]) == 0
    base = root / "out/evidence/成績書"
    assert _names(base) == [] and _names(base / "41-単体テスト") == ["DOC-T07_単体テスト成績書.xlsx"]


def test_前の置き場所に残った成績書は消さずに_段のフォルダへ移ったことを知らせる(tmp_path, capsys):
    """#106 の移し替え（deliverables/ の文書）は、Git に入れない out/evidence/ を見ない。作り直した後、古い物が残ったと知らせる。"""
    root = _two_levels(tmp_path)
    old = root / "out/evidence/成績書/DOC-T06_結合テスト成績書_IT-01_前の版.xlsx"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    err = capsys.readouterr().out
    assert old.exists() and "前の置き場所" in err and old.name in err, err


def test_雛形の結合テスト成績書も段のフォルダに分ける():
    blanks = ROOT.parent / "docs/templates/blank/40-テスト"
    if not blanks.is_dir():
        pytest.skip("汎用版の雛形が無い（案件の側）")
    src = ROOT / "templates/blank/原本"   # 段の分け方は成績書の道具と同じ入口（EB.load_spec）。ここでは混ぜず・漏らさないことを見る
    every = {str(it["id"]) for spec in (EB.SPEC, XT) for it in yaml.safe_load((src / spec).read_text(encoding="utf-8"))["items"]}
    seen = []
    for folder, lv in (("42-内部結合テスト", "内部結合"), ("43-外部結合テスト", "外部結合")):
        want = {str(it["id"]) for it in EB.load_spec(src, lv)}
        names = [p.name for p in (blanks / folder).rglob("DOC-T06_*.xlsx") if "_00_一覧" not in p.name]
        ids = {re.search(r"_([A-Z]+-\d+)_", n).group(1) for n in names}
        assert ids == want, (folder, names)
        seen += sorted(ids)
    assert sorted(seen) == sorted(every), seen   # どのシナリオもどちらか 1 つの段に 1 回だけ出る


def test_段で分けても_シナリオ_No_はその段の仕様書の通しの番号(tmp_path):
    root = _two_levels(tmp_path, extra_outer=1)
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    p = next((root / "out/evidence/成績書/43-外部結合テスト").glob("DOC-T06_*_XT-02_*.xlsx"))
    cover = {r[0]: r[1] for r in load_workbook(p)["表紙"].iter_rows(values_only=True) if r and r[0] and len(r) > 1}
    assert "No.2" in cover["対象"], cover["対象"]


@pytest.mark.parametrize("shape", SHAPES)
def test_検査は外部結合のシナリオの記録も見る(tmp_path, shape):
    """外部結合の原本（XT-NN）の記録を「結合テスト仕様に無いシナリオ」の誤りにしない。画像の名前・未実施の数も内部結合と同じに見る。"""
    root = _two_levels(tmp_path, shape=shape, extra_outer=1 if shape == "新しい形" else 0)
    xid = SHAPES[shape]
    got = EB.check(root)
    assert [m for lv, _, m in got if lv == "error" and xid in m] == [], got
    if shape == "新しい形":
        assert any("未実施のパターン" in m and "XT-02 P1" in m for _, _, m in got), got
    res = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))
    assert ("IT-01", "P1") in res and res[(xid, "P1")]["verdict"] == "OK"
    assert (xid, "P1") in EB.capture_plan(root)
    d = root / "out/evidence/order"
    text = (d / "results.jsonl").read_text(encoding="utf-8")
    (d / f"{xid}_P01_S09.png").write_bytes((d / f"{xid}_P01_S01.png").read_bytes())
    (d / "results.jsonl").write_text(text.replace(f"{xid}_P01_S01.png", f"{xid}_P01_S09.png"), encoding="utf-8")
    assert [m for lv, _, m in EB.check(root) if lv == "error" and "画像の名前" in m], "画像の名前の食い違いを見ていない"


def test_外部結合の原本の誤りは_外部結合の原本のファイルを指して出す(tmp_path):
    root = _two_levels(tmp_path)
    y = yaml.safe_load((root / XT).read_text(encoding="utf-8"))
    y["items"][0]["patterns"][0]["evidence"] = {"step": 1}
    (root / XT).write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    where = [w for lv, w, m in EB.check(root) if lv == "error" and "evidence は" in m]
    assert where and all(w.startswith(XT) for w in where), where


@pytest.mark.parametrize("src", ["内部結合", "外部結合"])
def test_段で分けても_形の崩れたシナリオを成績書から落とさない(tmp_path, src):
    root = _two_levels(tmp_path)
    rel = EB.SPEC if src == "内部結合" else XT
    y = yaml.safe_load((root / rel).read_text(encoding="utf-8"))
    y["items"].append("受注の取消")
    (root / rel).write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    seen = {lv: [r[0] for r in load_workbook(root / f"out/evidence/成績書/{f}/DOC-T06_結合テスト成績書_00_一覧.xlsx")["1.シナリオごとの結果"]
                 .iter_rows(min_row=5, values_only=True) if r[0]] for lv, f in (("内部結合", "42-内部結合テスト"), ("外部結合", "43-外部結合テスト"))}
    assert [lv for lv, ids in seen.items() if any("番号の無い" in str(i) for i in ids)] == [src], seen


@pytest.mark.listing
def test_手引きの外部結合テストの例に出るキーも全部キーの一覧にある():
    text = (ROOT / ".claude/skills/design-docs/references/schemas.md").read_text(encoding="utf-8")
    y = yaml.safe_load(re.search(r"(?ms)^## external-tests\.yaml.*?^```yaml\n(.*?)^```", text).group(1))
    pats = [p for it in y["items"] for p in it["patterns"]]
    assert {k for it in y["items"] for k in it} <= set(EB.ITEM_KEYS)
    assert {k for p in pats for k in p} <= set(EB.PATTERN_KEYS)


def test_成績書は_その段の仕様書の名前と番号を指す(tmp_path):
    """外部結合の成績書が「結合テスト仕様書（DOC-T03）」を指すと、XT-01 を内部結合の仕様書で探すことになる。"""
    root = _two_levels(tmp_path)
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    base = root / "out/evidence/成績書"
    for folder, name, did, other in (("42-内部結合テスト", "内部結合テスト仕様書", "DOC-T03", "DOC-T08"),
                                     ("43-外部結合テスト", "外部結合テスト仕様書", "DOC-T08", "DOC-T03")):
        for p in sorted((base / folder).glob("*.xlsx")):
            text = "\n".join(str(v).replace("\n", "") for ws in load_workbook(p).worksheets for r in ws.iter_rows(values_only=True) for v in r if v)
            assert f"{name}（{did}）" in text and other not in text, p.name
            assert "_00_一覧" in p.name or f"{name}のシナリオ No.1" in text, p.name


# ---------------------------------------------------------------- 作り直し（render.py）と成績書（#118 の取り込みの後）
@pytest.mark.parametrize("record", [True, False], ids=["記録あり", "記録の無い最初の1回"])
def test_作り直しは成績書と画面の画像を消さない_成果物のフォルダに人が置いた成績書の写しも残す(tmp_path, capsys, record):
    """成績書は render.py でなく evidence_book.py が out/evidence/ に作る（作った物の記録 .harness/made-files.txt は deliverables/ だけ）。
    納品のために人が成果物のフォルダへ写した成績書と画像は、道具の印と名前の形を持っていても、render.py の物ではないので残る。"""
    import test_keep_human_files as K
    ev = project(tmp_path / "ev")
    run_dir(ev, "order", good_records())
    books = EB.build_it_levels(ev, ev / "out/evidence/成績書", today="2028-02-16")
    (tmp_path / "pj").mkdir()
    root = K.make(tmp_path / "pj", K.FILES)
    out = root / "deliverables"
    K.run(root, capsys)
    if not record:
        (root / K.RECORD).unlink(missing_ok=True)
    t06 = next(d for d in yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"]
               if isinstance(d, dict) and d.get("id") == "DOC-T06")
    folder = out / DP_doc_dir(t06)
    folder.mkdir(parents=True, exist_ok=True)
    put = []
    for b in books[:2]:
        put.append(folder / b.name)
        put[-1].write_bytes(b.read_bytes())
    shot = next((ev / "out/evidence/order").glob("*.png"))
    put.append(folder / shot.name)
    put[-1].write_bytes(shot.read_bytes())
    ours = {p: p.read_bytes() for p in list(ev.rglob("out/evidence/**/*")) if p.is_file()}
    before = {p: p.read_bytes() for p in put}
    for _ in range(2):
        said = K.run(root, capsys)
        assert [p.name for p in put if not p.is_file() or p.read_bytes() != before[p]] == [], said
        assert all(f"deliverables/{p.relative_to(out).as_posix()}\n" in said for p in put), said   # 残した物として名前を知らせる
    rec = (root / K.RECORD).read_text(encoding="utf-8") if (root / K.RECORD).exists() else ""
    assert not [p for p in put if p.relative_to(out).as_posix() in rec]   # 人が写した物は、道具が作った物の記録に載らない
    assert all(p.is_file() and p.read_bytes() == v for p, v in ours.items())   # out/evidence/ の成績書と画像は作り直しで変わらない


def DP_doc_dir(d: dict) -> str:
    import deliverable_paths as DP
    return DP.doc_dir(d)


# ---------------------------------------------------------------- 本物の Excel で開いた見た目の 6 点（backlog 448）
def _look_book(tmp: pathlib.Path, run_name: str = "order") -> pathlib.Path:
    """DB の前後とログのある見本（手順 2 に画面・ログ・DB）。本物の Excel で見た見本と同じ形。"""
    root = data_project(tmp / "p")
    d = _db_run(root)
    if run_name != "order":
        d.rename(d.parent / run_name)
    made = EB.build_it(root, tmp / "book", today="2028-02-16")
    return next(p for p in made if "_IT-01_" in p.name)


def _block_rows(ws, title: str) -> tuple[int, int]:
    """見出し title の行から、その下の表の最後の行まで（次の証跡の見出し【…】の前で終わる）。"""
    top = next(c.row for row in ws.iter_rows() for c in row if c.value == title)
    last = top
    for r in range(top + 1, ws.max_row + 1):
        if str(ws.cell(row=r, column=1).value or "").startswith("【"):
            break
        if any(ws.cell(row=r, column=j).value is not None for j in range(1, 4)):
            last = r
    return top, last


def test_表紙の目次は頁で割らない_入るなら目次ごと次の頁から始める(tmp_path):
    """見た目の 1。目次の最後の 1 行（出典と生成）だけが次の頁に送られ、ほぼ白紙の頁になった。"""
    ws = load_workbook(_look_book(tmp_path))["表紙"]
    top, last = _block_rows(ws, "目次")
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    assert DL.rows_pt(ws, 1, last) > room   # 見本の表紙は 1 頁を超える（直しの効く場合）
    starts = DL.page_starts(ws, last, room)
    assert not [s for s in starts if top < s <= last], (starts, top, last)


@pytest.mark.parametrize("n_toc", [3, 12, 40, 80])
def test_設計書の表紙の目次も_最後の頁に_1_2_行だけ残さない(tmp_path, n_toc):
    """共通の部品（design_books.Book の表紙）で直す。目次が 1 頁に入るなら割らず、入らない長さなら最後の頁に 3 行以上を残す。"""
    bk = DB.Book("見本の設計書", [("案件", "見本")] * 6, [("目的", "あ" * 300), ("概要", "い" * 300)], "う" * 200)
    for i in range(n_toc):
        bk.table(f"章 {i + 1}", "この章の中身を示す。" * 3, [("項目", 20, "label"), ("内容", 84, "text")], [["a", "b"]])
    path = tmp_path / "b.xlsx"
    bk.finish(path, "2028-02-16", "見本")
    ws = load_workbook(path)[DB.TOC_SHEET]
    top, last = _block_rows(ws, "目次")
    room = DL.page_room_pt(ws, DB.Book.COVER_SCALE)
    inside = [s for s in DL.page_starts(ws, last, room) if top < s <= last]
    if DL.rows_pt(ws, top, last) <= room:
        assert not inside, (inside, top, last)
    else:
        assert inside and last - inside[-1] + 1 > DL.ORPHAN_ROWS, (inside, last)


def test_結果の一覧の見出しは_1_行に収まり_実施の回は中央に置く(tmp_path):
    """見た目の 2。「実施の回」が 2 行に折れ、右寄せの数字が隣の不具合 No. の「—」と詰まって見えた。"""
    ws = load_workbook(_look_book(tmp_path))["1.結果の一覧"]
    from openpyxl.utils import get_column_letter
    for j in range(1, ws.max_column + 1):
        h = ws.cell(row=4, column=j).value
        w = ws.column_dimensions[get_column_letter(j)].width
        assert DL.dwidth(str(h)) <= w * EB.WRAP, (h, w)   # 成績書の字の幅の決め（列の幅 1 に半角 1.3 字。本物の Excel で測った値）
    j = next(j for j in range(1, ws.max_column + 1) if ws.cell(row=4, column=j).value == "実施の回")
    assert ws.cell(row=5, column=j).alignment.horizontal == "center"


def test_1_つの手順の画面とログと_DB_は同じ頁に置き_画像は_1_頁に_2_枚まで並べる(tmp_path):
    """見た目の 3。手順 2 のログの 2 行目が頁をまたぎ、DB の表が次の頁に行った。"""
    ws = load_workbook(_look_book(tmp_path))["2-1.P1 通常の受注が確定する"]
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    starts = DL.page_starts(ws, ws.max_row, room)
    page = lambda r: sum(1 for s in starts if s <= r)   # noqa: E731
    heads = {re.match(r"【..?.?】(?:手順|期待値) \d+", str(c.value)).group(0): c.row for row in ws.iter_rows() for c in row
             if isinstance(c.value, str) and c.value.startswith("【")}
    step2 = [r for k, r in heads.items() if "手順 2" in k]
    assert len(step2) == 3 and len({page(r) for r in step2}) == 1, heads
    _, db_last = _block_rows(ws, next(c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("【DB】")))
    assert page(db_last) == page(step2[0])
    assert page(heads["【画面】手順 3"]) == page(heads["【画面】期待値 1"])   # 画像だけの手順は 2 枚で 1 頁


def test_期待値の表の見出しだけを頁の下に残さず_最初の証跡は空きに続けて置く(tmp_path):
    """見本で、期待値の表の見出しだけが 1 頁目の下に残り、2 頁目は表の 2 行だけでほぼ白紙だった。"""
    ws = load_workbook(_look_book(tmp_path))["2-1.P1 通常の受注が確定する"]
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    starts = DL.page_starts(ws, ws.max_row, room)
    page = lambda r: sum(1 for s in starts if s <= r)   # noqa: E731
    top, last = _block_rows(ws, "期待値と結果")
    assert page(top) == page(last), (starts, top, last)
    first = next(c.row for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("【"))
    assert page(first) == page(last), (starts, last, first)   # 見本では画像 1 枚が入る空きがある


@pytest.mark.parametrize("n_pre", [0, 8, 14, 20, 26])
def test_手順の表も頁で割らない_次の頁に見出しの無い行を残さない(tmp_path, n_pre):
    """前提の長い見本で、手順 3 からが見出しの無いまま次の頁に送られ、列の意味が読めなかった。"""
    root = data_project(tmp_path / "p")
    y = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    y["items"][0]["precondition"] = "\n".join(f"架空のデータ {i + 1}" for i in range(n_pre)) or "—"
    (root / EB.SPEC).write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_dir(root, "order", good_records())
    ws = load_workbook(next(p for p in EB.build_it(root, tmp_path / "book", today="2028-02-16") if "_IT-01_" in p.name))["2-1.P1 通常の受注が確定する"]
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    starts = DL.page_starts(ws, ws.max_row, room)
    (top, _), (exp, last) = _block_rows(ws, EB.STEP_LEAD), _block_rows(ws, "期待値と結果")
    for a, b in ((top, exp - 2), (exp, last)):
        assert DL.rows_pt(ws, a, b) <= room and not [s for s in starts if a < s <= b], (starts, a, b)


def test_手順と期待値の番号は中央に置く(tmp_path):
    """共通の体裁は数を右に寄せるので、番号が隣の文の頭とくっつき「1営業事務」のように読めた。"""
    ws = load_workbook(_look_book(tmp_path))["2-1.P1 通常の受注が確定する"]
    nums = [c for (c,) in ws.iter_rows(max_col=1) if isinstance(c.value, int) or str(c.value or "").isdigit()]
    assert len(nums) >= 3 and {c.alignment.horizontal for c in nums} == {"center"}, [(c.coordinate, c.alignment.horizontal) for c in nums]


def test_一覧の件数は中央に置く(tmp_path):
    """数を右に寄せると「未実施」の数が隣の「版」の文の頭とくっつき「29設計は」のように読めた。"""
    root = data_project(tmp_path / "p")
    ws = load_workbook(next(p for p in EB.build_it(root, tmp_path / "book", today="2028-02-16") if "_00_一覧" in p.name))["1.シナリオごとの結果"]
    head = next(r for r in ws.iter_rows() if r[0].value == "No.")
    cols = [c.column for c in head if c.value in ("パターン", "OK", "NG", "保留", "未実施")]
    assert len(cols) == 5
    assert {ws.cell(row=head[0].row + 1, column=j).alignment.horizontal for j in cols} == {"center"}


def _many(tmp_path, n_more: int = 29) -> tuple[pathlib.Path, pathlib.Path]:
    """記録のある 3 パターンと、記録の無い n_more パターンを持つ IT-01。(案件, IT-01 の成績書)"""
    root = project(tmp_path / "p")
    y = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    y["items"][0]["patterns"] += [{"id": f"P{i}", "name": f"まだ流していない流れ {i}", "aspect": "正常", "steps": ["登録する"], "expected": ["確定になる"]}
                                  for i in range(4, 4 + n_more)]
    (root / EB.SPEC).write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_dir(root, "order", good_records())
    return root, next(p for p in EB.build_it(root, tmp_path / "book", today="2028-02-16") if "_IT-01_" in p.name)


def test_記録の無いパターンはシートを作らず_結果の一覧と件数には全部残す(tmp_path):
    """見本 82 頁のほとんどが、記録の無いパターンの仕様の写しだった。シートを減らしても、未実施の数は隠さない。"""
    _, path = _many(tmp_path)
    wb = load_workbook(path)
    assert [n for n in wb.sheetnames if n.startswith("2-")] == ["2-1.P1 通常の受注が確定する", "2-2.P2 15 時ちょうどの緊急受注", "2-3.P3 数量 0 は登録しない"]
    ws = wb["1.結果の一覧"]
    rows = {str(r[0].value): r for r in ws.iter_rows(min_row=5) if str(r[0].value or "").startswith("P")}
    assert len(rows) == 32 and sum(r[3].value == "未実施" for r in rows.values()) == 29
    assert {k for k, r in rows.items() if r[1].hyperlink} == {"P1", "P2", "P3"}   # シートのある物だけリンク
    assert rows["P9"][1].value and rows["P9"][1].font.underline is None
    cover = {r[0]: r[1] for r in wb["表紙"].iter_rows(values_only=True) if r[0]}
    assert "未実施 29 件" in cover["判定"]
    lead = str(ws["A2"].value).replace("\n", "")
    assert "未実施 29 件" in lead and "記録の無い 29 件はシートを作らない" in lead, lead
    index = load_workbook(path.parent / "DOC-T06_結合テスト成績書_00_一覧.xlsx")["1.シナリオごとの結果"]
    assert [c.value for c in index[5]][2:7] == [32, 1, 1, 1, 29]


def test_空の雛形は_記録が無くても証跡のシートの形を見せる(tmp_path):
    """雛形は様式を見せる物なので、記録の無いパターンのシートも作る（案件の成績書は作らない）。"""
    root = project(tmp_path)
    for form, want in ((True, 3), (False, 0)):
        made = EB.build_it(root, tmp_path / f"book{form}", today="2028-02-16", form=form)
        wb = load_workbook(next(p for p in made if "_IT-01_" in p.name))
        assert sum(n.startswith("2-") for n in wb.sheetnames) == want
        cover = "".join(str(c.value or "") for row in wb["表紙"].iter_rows() for c in row).replace("\n", "")
        assert not re.search(r"記録のある \d+ 件", cover), cover   # 記録が 1 件も無いのに、件数があると書かない
        assert ("記録のあるパターンの手順" in cover) == form
        assert sum(r[3].value == "未実施" for r in wb["1.結果の一覧"].iter_rows(min_row=5)) == 3


def test_置いてある雛形の成績書に_証跡のシートがある():
    blank = ROOT.parent / "docs/templates/blank/40-テスト"
    if not blank.is_dir():
        pytest.skip("汎用版のリポジトリでだけ確認する（雛形は汎用版のルートに置く）")
    books = sorted(blank.glob("4[23]-*/DOC-T06_*/*T-01_*.xlsx"))
    assert len(books) == 2
    for p in books:
        assert any(n.startswith("2-1.") for n in load_workbook(p).sheetnames), p.name


def test_結果の一覧の頭に_仕様書の名前と置き場所を書く(tmp_path):
    root = _two_levels(tmp_path)
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    for folder, want in (("42-内部結合テスト", "内部結合テスト仕様書（DOC-T03"), ("43-外部結合テスト", "外部結合テスト仕様書（DOC-T08")):
        for p in (root / "out/evidence/成績書" / folder).glob("*T-0*.xlsx"):
            lead = str(load_workbook(p)["1.結果の一覧"]["A2"].value).replace("\n", "")
            assert want in lead and f"40-テスト/{folder}/DOC-T0" in lead, lead


def test_記録のあるのに未実施のパターンは_シートを残す(tmp_path):
    """手順の記録はあるが期待値の確かめが足りない未実施は、どこまで流したかを見せる。"""
    root = project(tmp_path)
    run_dir(root, "order", [r for r in good_records() if not (r["pattern"] == "P1" and r["kind"] == "expect")])
    wb = load_workbook(next(p for p in EB.build_it(root, tmp_path / "book", today="2028-02-16") if "_IT-01_" in p.name))
    row = next(r for r in wb["1.結果の一覧"].iter_rows(min_row=5) if r[0].value == "P1")
    assert row[3].value == "未実施" and row[1].hyperlink and "2-1.P1 通常の受注が確定する" in wb.sheetnames


@pytest.mark.parametrize("n_rec", [0, 1, 32])
def test_表紙の目次は_一覧と証跡と出典の行にまとめ_表紙は_2_頁までに収める(tmp_path, n_rec):
    root, _ = _many(tmp_path)
    ids = [p["id"] for p in yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))["items"][0]["patterns"]][:n_rec]
    (root / "out/evidence/order/results.jsonl").write_text("".join(json.dumps(
        {"kind": "step", "it": "IT-01", "pattern": i, "no": 1, "at": "2028-02-15T10:00:00+09:00"}, ensure_ascii=False) + "\n" for i in ids), encoding="utf-8")
    ws = load_workbook(next(p for p in EB.build_it(root, tmp_path / "again", today="2028-02-16") if "_IT-01_" in p.name))["表紙"]
    top, last = _block_rows(ws, "目次")
    got = [str(ws.cell(row=r, column=1).value).replace("\n", "") for r in range(top + 2, last + 1)]
    mid = {0: [], 1: ["2-1. パターンごとの証跡"], 32: ["2-1〜2-32. パターンごとの証跡"]}[n_rec]
    assert got == ["1. 結果の一覧", *mid, "出典と生成"], got
    assert all(ws.cell(row=r, column=1).hyperlink for r in range(top + 2, last + 1))
    assert len(DL.page_starts(ws, last, DL.page_room_pt(ws, EB.PRINT_SCALE))) <= 2


def test_画像の見出しに操作の文を入れ_ファイル名と回と時刻は次の行に薄く書く(tmp_path):
    """見出しが「手順 1 の後（ファイル名）」だけで、何をした画面かを手順の表に戻って読む必要があった。"""
    path = _look_book(tmp_path)
    ws = load_workbook(path, rich_text=True)["2-1.P1 通常の受注が確定する"]
    heads = [c for row in ws.iter_rows() for c in row if str(c.value or "").startswith("【画面】")]
    first = next(c for c in heads if "手順 1" in str(c.value))
    flat = str(first.value).replace("\n", "")
    assert flat.startswith("【画面】手順 1: 営業事務 1 でログインし、受注登録を開く（操作の後）"), flat
    exp = next(str(c.value).replace("\n", "") for c in heads if "期待値 1" in str(c.value))
    assert exp.startswith("【画面】期待値 1: 画面に「受注を登録しました」が出る（確かめ）"), exp
    for c in heads:
        sub = str(c.value).split("\n（")[-1]
        assert re.match(r"IT-01_P01_\S+\.png、", sub), c.value   # ファイル名は新しい行から
        blocks = [b for b in c.value if hasattr(b, "font")]
        name = next(b for b in blocks if "IT-01_P01_" in b.text)
        assert blocks[0].font.b and not name.font.b and name.font.color.rgb.endswith(ST.color("gray").lstrip("#").upper()[-6:])


@pytest.mark.parametrize("n_pre", [0, 11, 23, 29])
@pytest.mark.parametrize("n_steps", [30, 75])
def test_1_頁に入らない手順の表は_次の頁に見出しを繰り返す(tmp_path, n_pre, n_steps):
    root = data_project(tmp_path / "p")
    y = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    it = y["items"][0]
    it["precondition"] = "\n".join(f"架空のデータ {i + 1}" for i in range(n_pre)) or "—"
    it["patterns"][0]["steps"] = [f"明細 {i + 1} の商品と数量を入れ、行の追加のボタンを押して、金額が変わることを画面で見る" for i in range(n_steps)]
    it["patterns"][0]["expected"] = [f"明細 {i + 1} の金額が単価と数量の積になる。端数は切り捨てる" for i in range(n_steps)]
    (root / EB.SPEC).write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_dir(root, "order", good_records())
    ws = load_workbook(next(p for p in EB.build_it(root, tmp_path / "book", today="2028-02-16") if "_IT-01_" in p.name))["2-1.P1 通常の受注が確定する"]
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    starts = DL.page_starts(ws, ws.max_row, room)
    col1 = {r: ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)}
    heads = [r for r, v in col1.items() if v == "No."]
    nums = [r for r, v in col1.items() if str(v).isdigit()]
    assert [int(col1[r]) for r in nums] == [*range(1, n_steps + 1), *range(1, n_steps + 1)]   # 行は増えも減りもしない
    assert len(heads) > 2
    for r in nums:   # どの行も、同じ頁の上に見出しがある
        page = max(s for s in starts if s <= r)
        assert any(page <= h < r for h in heads), (r, page, heads, starts)
    assert all(col1[h - 1] in (EB.STEP_LEAD, "手順（続き）", "期待値と結果", "期待値と結果（続き）") for h in heads)
    for a, b in zip(starts, starts[1:]):   # 白紙の頁を作らない
        assert any(ws.cell(row=r, column=j).value is not None for r in range(a, b) for j in range(1, 6)), (a, b)


@pytest.mark.parametrize("n_pre", range(0, 30, 2))
def test_空きの行だけの頁を作らない(tmp_path, n_pre):
    """手順の証跡がちょうど 1 頁を埋めると、下の空きの行だけが次の頁にこぼれ、その下の改頁と合わせて白紙の頁になる。"""
    root = data_project(tmp_path / "p")
    y = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    y["items"][0]["precondition"] = "\n".join(f"架空のデータ {i + 1}" for i in range(n_pre)) or "—"
    (root / EB.SPEC).write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    d = _db_run(root)
    d.rename(d.parent / "order-20280215-1000-ほか長い回の名前")
    ws = load_workbook(next(p for p in EB.build_it(root, tmp_path / "book", today="2028-02-16") if "_IT-01_" in p.name))["2-1.P1 通常の受注が確定する"]
    starts = DL.page_starts(ws, ws.max_row, DL.page_room_pt(ws, EB.PRINT_SCALE))
    for a, b in zip(starts, starts[1:]):
        assert any(ws.cell(row=r, column=j).value is not None for r in range(a, b) for j in range(1, 6)), (a, b, starts)


@pytest.mark.parametrize("n_col,n_row", [(c, r) for c in range(1, 25, 2) for r in (1, 3)])
def test_DB_の前後の表は_1_頁に入るなら途中で割らない(tmp_path, n_col, n_row):
    """画面・ログ・DB を足すと 1 頁に入らない手順で、DB の表の最後の 1 行だけが見出しの無いまま次の頁にこぼれた。
    入らないときは、行ごとの表を見出しごと次の頁へ送る。変わらない行の数の 1 行だけを次の頁に残さない。"""
    root = data_project(tmp_path / "p")
    d = _db_run(root)
    f = d / "IT-01_P01_S02.db.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    same = {"order_no": "J0000009", "status": "確定"}
    data["tables"][0]["before"] = [same]
    data["tables"][0]["after"] = [same] + [{"order_no": f"J000000{k}", **{f"col_{i:02d}": "値" for i in range(n_col)}} for k in range(1, n_row + 1)]
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    ws = load_workbook(next(p for p in EB.build_it(root, tmp_path / "book", today="2028-02-16") if "_IT-01_" in p.name))["2-1.P1 通常の受注が確定する"]
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    starts = DL.page_starts(ws, ws.max_row, room)
    col = lambda r, j=1: str(ws.cell(row=r, column=j).value or "")   # noqa: E731
    heads = [r for r in range(1, ws.max_row + 1) if col(r) == "差"]
    assert len(heads) == n_row
    for h in heads:
        last = next(r for r in range(h, ws.max_row + 2) if not col(r, 2)) - 1
        first = h - 2 if col(h - 2).startswith("【DB】") else h - 1   # 表の上の見出しから
        assert DL.rows_pt(ws, first, last) <= room
        assert not [s for s in starts if first < s <= last], (first, last, starts)
    tail = next(r for r in range(1, ws.max_row + 1) if col(r).startswith("変わらない行"))
    assert not [s for s in starts if heads[-1] < s <= tail], (tail, starts)


def test_画像の見出しの日時は途中で折らない(tmp_path):
    ws = load_workbook(_look_book(tmp_path, "order-20280215-1000-ほか長い回の名前"))["2-1.P1 通常の受注が確定する"]
    heads = [str(c.value) for (c,) in ws.iter_rows(max_col=1) if str(c.value or "").startswith("【画面】")]
    assert len(heads) == 4
    for h in heads:
        assert re.search(r"2028-02-15 10:\d\d:00）$", h), h


def test_画像の見出しは長くても折り返して全部見せる(tmp_path):
    """見た目の 4。期待値の確かめの見出しが長く、日時が「11:47:」で切れた。"""
    ws = load_workbook(_look_book(tmp_path, "order-20280215-1000-ほか長い回の名前"))["2-1.P1 通常の受注が確定する"]
    width = sum(w for _, w in EB.PAT_COLS)
    heads = [c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("【画面】")]
    assert heads
    for c in heads:
        lines = c.value.split("\n")
        assert all(DL.dwidth(ln) <= width * EB.WRAP for ln in lines), c.value
        assert ws.row_dimensions[c.row].height >= DL.row_height_pt(len(lines), 10), (c.value, ws.row_dimensions[c.row].height)
    assert any("ほか長い回の名前" in c.value and "10:" in c.value for c in heads)


def test_DB_の前と後の値は同じ字体と太さで_変わった所は色と差の列で示す(tmp_path):
    """見た目の 5。「後」の値だけ太字にしていて、太字の英数字が大きく見えた。"""
    ws = load_workbook(_look_book(tmp_path))["2-1.P1 通常の受注が確定する"]
    fonts, filled = set(), 0
    for row in ws.iter_rows():
        if row[0].value in ("追加", "変更", "削除", None) and row[1].value and "（" in str(row[1].value) and row[0].row > 30:
            for c in row[2:4]:
                if c.value not in (None, ""):
                    fonts.add((c.font.name, c.font.sz, bool(c.font.b)))
                    filled += c.fill.fgColor.rgb not in (None, "00000000")
    assert fonts and len(fonts) == 1, fonts
    assert filled > 0


def test_手順の表は判定の欄を持たず_実施したかと止まった所を実施の結果に書く(tmp_path):
    """見た目の 6。手順の「実際」と「判定」が全部「—」だった。実務の成績書は合否を期待結果ごとに 1 つ付け、手順には付けない。
    手順の表は「実施の結果」1 つの欄にし、見出しに判定は期待値の表で行うと書く。"""
    root = data_project(tmp_path / "p")
    recs = good_records()
    recs[1] = dict(recs[1], error="TimeoutError: 登録のボタンが押せない")
    run_dir(root, "order", recs)
    made = EB.build_it(root, tmp_path / "book", today="2028-02-16")
    ws = load_workbook(next(p for p in made if "_IT-01_" in p.name))["2-1.P1 通常の受注が確定する"]
    top = next(c.row for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("手順（"))
    assert "期待値と結果" in ws.cell(row=top, column=1).value
    head = [ws.cell(row=top + 1, column=j).value for j in range(1, 6)]
    assert head == ["No.", "操作", "実施の結果", None, "時刻・記録"], head
    assert any(str(m) == f"C{top + 1}:D{top + 1}" for m in ws.merged_cells.ranges)
    got = [ws.cell(row=top + 1 + i, column=3).value for i in (1, 2, 3)]
    assert got[0] == "実施した" and got[1].startswith("NG（ここで止まった。TimeoutError"), got
    assert ws.cell(row=top + 3, column=3).font.color.rgb.endswith(ST.color("ng").lstrip("#").upper()[-6:])


def _almost_blank(pg) -> bool:
    """題や見出しだけで、中身の無い頁か。画面の写しも中身に数える（文字の位置だけを見ると、題と写しの頁を白紙と取り違える）。"""
    spans = [sp for b in pg.get_text("dict")["blocks"] for ln in b.get("lines", []) for sp in ln["spans"] if sp["text"].strip()]
    ends = [sp["bbox"][3] for sp in spans] + [i["bbox"][3] for i in pg.get_image_info()]
    return bool(spans) and max(ends) < pg.rect.height * 0.2


@pytest.mark.parametrize("pic, blank", [(None, True), ((50, 60, 540, 360), False), ((50, 60, 70, 75), True)])
def test_ほぼ白紙の頁の数え方は_写しのある頁を白紙にせず_題だけの頁を見つける(pic, blank):
    import pymupdf
    pg = pymupdf.open().new_page()
    pg.insert_text((50, 50), "P2 title")
    if pic:
        pg.insert_image(pymupdf.Rect(pic), pixmap=pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), False), keep_proportion=False)
    assert _almost_blank(pg) is blank


@pytest.mark.needs_office
@pytest.mark.skipif(not __import__("office_export").available("Excel")[0], reason="Windows の Excel が無い（本物の Office が要るものは手元だけ。CI では飛ぶ）")
def test_本物の_Excel_で刷ると_ほぼ白紙の頁が無く_手順_2_の証跡は_1_頁に収まる(tmp_path):
    import office_export
    import pymupdf
    got = office_export.export(_look_book(tmp_path), tmp_path / "pdf", pngs=False)
    assert got.get("pdf"), got
    blank, where = [], {}
    for pg in pymupdf.open(got["pdf"]):
        spans = [sp for b in pg.get_text("dict")["blocks"] for ln in b.get("lines", []) for sp in ln["spans"] if sp["text"].strip()]
        text = "".join(sp["text"] for sp in spans)
        if not text.startswith("出典") and _almost_blank(pg):
            blank.append(f"{pg.number + 1} 頁: {text[:30]}")
        for k in ("【画面】手順 2", "【ログ】手順 2", "【DB】手順 2"):
            if k in text.replace(" ", " "):
                where.setdefault(k, pg.number)
    assert blank == [], blank
    assert len(where) == 3 and len(set(where.values())) == 1, where


# ---------------------------------------------------------------- 独立のレビュー（2 回目）: 実際より良い判定を出さない
LATE = dict(RUN, started="2028-02-16T10:00:00+09:00", finished="2028-02-16T10:20:00+09:00", commit="def5678")


def _p1(root: pathlib.Path) -> dict:
    return EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]


def _errors(root: pathlib.Path, **kw) -> list[str]:
    return [m for lv, _, m in EB.check(root, **kw) if lv == "error"]


def _not_ok(root: pathlib.Path, word: str, verdict: str = "未実施") -> None:
    """判定・check・成績書のどれも、同じ理由で OK にしない（入口は 1 つ）。"""
    r = _p1(root)
    assert r["verdict"] == verdict and word in r["note"], (r["verdict"], r["note"])
    assert _errors(root), "check が誤りを出さない"
    made = EB.build_it(root, root / "book", today="2028-02-16")
    ws = load_workbook(next(p for p in made if "_IT-01_" in p.name))["1.結果の一覧"]
    row = next(r for r in ws.iter_rows(min_row=5, values_only=True) if r[0] == "P1")
    assert row[3] == verdict and word in str(row[8]).replace("\n", ""), row


def _edit_spec(root: pathlib.Path, edit) -> None:
    f = root / EB.SPEC
    y = yaml.safe_load(f.read_text(encoding="utf-8"))
    edit(y["items"][0]["patterns"][0])
    f.write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize("edit", [
    lambda p: p["expected"].__setitem__(1, "受注明細の状態は確定、金額 12,000 円（税込）"),
    lambda p: p["expected"].reverse(),
    lambda p: p["steps"].__setitem__(1, "FAX の注文を入れる"),
    lambda p: p["input"].append("数量 20"),
    lambda p: p.__setitem__("precondition", "与信の残りは 0 円"),
])
def test_仕様の文を変えたら_前の記録の_OK_を使わない(tmp_path, edit):
    root = project(tmp_path)
    run_dir(root, "order", _p1_only(good_records()))
    assert _p1(root)["verdict"] == "OK" and not _errors(root)
    _edit_spec(root, edit)
    _not_ok(root, "仕様が変わった")


@pytest.mark.parametrize("key,word", [("spec_sha", "仕様の文の控え"), ("run_sha", "回の頭の控え"), ("sha256", "ファイルの控え")])
def test_控えの無い記録は_OK_にしない(tmp_path, key, word):
    root = project(tmp_path)
    d = run_dir(root, "order", _p1_only(good_records()))
    recs = [json.loads(x) for x in (d / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    recs[0].pop(key)
    (d / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    _not_ok(root, word)


def test_Recorder_は記録の行に_仕様の文と回の頭の控えを書く(tmp_path):
    root = data_project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], []))
    for n in (1, 2, 3):
        with rec.step("IT-01", "P1", n, page=FakePage(), log=False):
            pass
    for n in (1, 2):
        rec.expect("IT-01", "P1", n, actual="見たまま", result="OK")
    assert _p1(root)["verdict"] == "OK" and not _errors(root), (_p1(root), _errors(root))


def _ng() -> list[dict]:
    recs = _p1_only(good_records())
    return [dict(r, result="NG", actual="出ない") if r["kind"] == "expect" and r["no"] == 2 else r for r in recs]


def test_回の後先は時刻で比べ_時差の書き方が違っても新しい_NG_を使う(tmp_path):
    root = project(tmp_path)
    run_dir(root, "a", _p1_only(good_records()))   # 日本時間の 10 時
    run_dir(root, "b", _ng(), dict(RUN, started="2028-02-15T03:00:00+00:00", commit="new"))   # 日本時間の 12 時
    r = _p1(root)
    assert r["verdict"] == "NG" and r["run"]["commit"] == "new", r


@pytest.mark.parametrize("head", ['{"spec_tag": "spec/v3"', None, "[1]", json.dumps(dict(RUN, started="2028-02-16T10:00:00")),
                                  json.dumps(dict(RUN, started="きのう")), json.dumps({k: v for k, v in RUN.items() if k != "commit"})])
def test_回の頭が読めない回に記録があれば_前の回の_OK_を使わない(tmp_path, head):
    root = project(tmp_path)
    run_dir(root, "a", _p1_only(good_records()))
    d = run_dir(root, "b", _p1_only(good_records()), LATE)
    (d / "run.json").unlink() if head is None else (d / "run.json").write_text(head, encoding="utf-8")
    _not_ok(root, "回の頭")


def test_開始時刻が同じ回で判定が違えば_悪い側にする(tmp_path):
    root = project(tmp_path)
    run_dir(root, "a", _ng())
    run_dir(root, "b", _p1_only(good_records()))
    assert _p1(root)["verdict"] == "NG" and "開始時刻が同じ" in _p1(root)["note"]


def test_使ったことのある回のフォルダでは_Recorder_を止める(tmp_path):
    root = project(tmp_path)
    d = run_dir(root, "a", _p1_only(good_records()))
    before = (d / "run.json").read_bytes()
    with pytest.raises(FileExistsError, match="新しいフォルダ"):
        EC.Recorder(root, d, LATE)
    assert (d / "run.json").read_bytes() == before
    (d / "run.json").write_text(json.dumps(LATE), encoding="utf-8")   # 手で回の頭だけを差し替えても、前の版の記録を新しい版の OK にしない
    _not_ok(root, "回の頭")


@pytest.mark.parametrize("meta", [{k: v for k, v in RUN.items() if k != "started"}, dict(RUN, started="2028-02-15T10:00:00")])
def test_回の頭が足りなければ_Recorder_は始めない(tmp_path, meta):
    with pytest.raises(ValueError, match="started"):
        EC.Recorder(project(tmp_path), tmp_path / "out/evidence/a", meta)


def test_同じ回で_NG_の後に_OK_を書いても_NG_のまま_備考に出す(tmp_path):
    root = project(tmp_path)
    recs = _p1_only(good_records())
    ng = dict(next(r for r in recs if r["kind"] == "expect" and r["no"] == 1), result="NG", actual="出ない")
    for order in ([ng] + recs, recs + [ng]):
        run_dir(root, "order", order)
        r = _p1(root)
        assert r["verdict"] == "NG" and "同じ回に NG と OK" in r["note"], r
        assert r["expects"][1]["actual"] == "出ない"   # シートの行も NG の方を出す


def test_同じ回で撮り直しても_前の画像を上書きしない(tmp_path):
    root = data_project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=FakeRunner([], []))
    for result in ("NG", "OK"):
        for n in (1, 2, 3):
            with rec.step("IT-01", "P1", n, page=FakePage(), log=False):
                pass
        for n in (1, 2):
            rec.expect("IT-01", "P1", n, actual="x", result=result, page=FakePage())
    assert _p1(root)["verdict"] == "NG" and not _errors(root), _errors(root)
    assert len(list((root / "out/evidence/order").glob("IT-01_P01_S01*.png"))) == 2


def test_中断した回でも_NG_があれば前の_OK_を使わない(tmp_path):
    root = project(tmp_path)
    run_dir(root, "a", _p1_only(good_records()))
    run_dir(root, "b", _ng() + [dict(_p1_only(good_records())[2], aborted="KeyboardInterrupt")], LATE)
    assert _p1(root)["verdict"] == "NG"


def test_feature_に結ぶシナリオが_0_件なら検査を通さない(tmp_path):
    root = project(tmp_path)
    run_dir(root, "order", good_records())
    f = root / "x.feature"
    f.write_text("# language: ja\n機能: x\n  シナリオ: 仕様に無い名前\n", encoding="utf-8")
    assert any("0 件" in m and "x.feature" in m for m in _errors(root, feature=f))
    assert EB.main(["check", "--root", str(root), "--feature", str(f), "--strict"]) == 1
    assert any("無い.feature" in m for m in _errors(root, feature=root / "無い.feature"))


def _break(kind: str, root: pathlib.Path, d: pathlib.Path) -> None:
    f = d / "IT-01_P01_S01.png"
    if kind == "画像が無い":
        f.unlink()
    elif kind == "画像が 0 バイト":
        f.write_bytes(b"")
    elif kind == "画像が途中で切れた":
        f.write_bytes(f.read_bytes()[:200])
    elif kind == "差し替え":
        png(f, color=(1, 2, 3))


@pytest.mark.parametrize("kind,word", [("画像が無い", "画像"), ("画像が 0 バイト", "画像"), ("画像が途中で切れた", "画像"), ("差し替え", "差し替え")])
@pytest.mark.parametrize("resealed", [False, True])
def test_検査で誤りになる画像の記録は_成績書でも_OK_にしない(tmp_path, kind, word, resealed):
    root = project(tmp_path)
    d = run_dir(root, "order", _p1_only(good_records()))
    _break(kind, root, d)
    if resealed and kind in ("画像が 0 バイト", "画像が途中で切れた"):   # 撮ったときから壊れていた（sha256 は合う）
        recs = [json.loads(x) for x in (d / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        recs[0].pop("sha256")
        (d / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
        seal(root, d)
    _not_ok(root, word)


@pytest.mark.parametrize("name", ["IT-01_P01_S01.png", "../order/IT-01_P01_S02_登録.png", "/etc/hostname"])
def test_別の手順の画像と_回のフォルダの外のファイルを_証跡に数えない(tmp_path, name):
    root = project(tmp_path)
    recs = _p1_only(good_records())
    recs[1]["image"] = name
    run_dir(root, "order", recs, images=False)
    for r in recs:
        if r.get("image") and "/" not in r["image"]:
            png(root / "out/evidence/order" / r["image"])
    seal(root, root / "out/evidence/order")
    _not_ok(root, "名前")


@pytest.mark.parametrize("data,word", [
    ({"tables": [{"table": "t", "key": ["id"], "truncated": True, "before": [], "after": [{"id": 1}]}]}, "上限"),
    ({"tables": [{"table": "t", "key": ["id"], "before": [], "after": [{"id": 1, "email": "raw@example.com"}]}]}, "伏せていない"),
    ([1], "DB の記録"), ({"tables": 3}, "DB の記録"), ({"tables": [{"table": "t", "after": [1]}]}, "DB の記録"),
])
def test_検査で誤りになる_DB_の記録は_成績書でも_OK_にしない(tmp_path, data, word):
    root = project(tmp_path)
    recs = _p1_only(good_records())
    recs[0]["db"] = "IT-01_P01_S01.db.json"
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S01.db.json").write_text(json.dumps(data), encoding="utf-8")
    seal(root, d)
    _not_ok(root, word)


def test_成績書を作る命令も_記録に誤りがあれば終了コード_1(tmp_path, capsys):
    root = project(tmp_path)
    d = run_dir(root, "order", good_records())
    assert EB.main(["it", "--root", str(root), "--out", str(root / "o")]) == 0
    (d / "IT-01_P01_S01.png").unlink()
    assert EB.main(["it", "--root", str(root), "--out", str(root / "o")]) == 1
    assert "誤り" in capsys.readouterr().out
    assert list((root / "o").rglob("*IT-01*.xlsx"))   # 冊は作り、未実施で出す


# F1: 途中で落ちた回
@pytest.mark.parametrize("lines", [None, "", '{"kind": "expect", "it": "IT-01", "pattern": "P1", "no": 1, "resu', "[1]\n"])
def test_新しい回が途中で落ちていたら_前の回の_OK_を使わない(tmp_path, lines):
    root = project(tmp_path)
    run_dir(root, "a", _p1_only(good_records()))
    d = run_dir(root, "b", [], LATE)
    (d / "results.jsonl").unlink() if lines is None else (d / "results.jsonl").write_text(lines, encoding="utf-8")
    _not_ok(root, "新しい回")


def test_ほかの機能の回と_前に落ちた回は_判定を変えない(tmp_path):
    root = project(tmp_path)
    run_dir(root, "a", _p1_only(good_records()), LATE)
    run_dir(root, "b", [], RUN)   # 前の回が落ちた。後の回で取り直してある
    run_dir(root, "c", [], dict(LATE, feature="billing", started="2028-02-17T10:00:00+09:00"))
    assert _p1(root)["verdict"] == "OK", _p1(root)


def test_手順の始めの行だけで終わりの行が無ければ_未実施(tmp_path):
    root = data_project(tmp_path)
    recs = _p1_only(good_records())
    run_dir(root, "a", recs)
    run_dir(root, "b", [{"kind": "begin", "it": "IT-01", "pattern": "P1", "no": 1, "at": "2028-02-16T10:01:00+09:00"}], LATE)
    _not_ok(root, "手順 1")
    run_dir(root, "b", recs + [{"kind": "begin", "it": "IT-01", "pattern": "P1", "no": 2, "at": "2028-02-16T10:01:00+09:00"}], LATE)
    _not_ok(root, "手順 2")


def test_手順の後の取り込みが失敗しても_行を残して投げ直す(tmp_path):
    root = data_project(tmp_path)

    def broken(args):
        raise RuntimeError("ログを取れない")
    rec = EC.Recorder(root, root / "out/evidence/order", RUN, runner=broken)
    with pytest.raises(RuntimeError, match="ログを取れない"):
        with rec.step("IT-01", "P1", 1, page=FakePage()):
            pass
    rows = [json.loads(x) for x in (root / "out/evidence/order/results.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["kind"] for r in rows] == ["begin", "step"] and "ログを取れない" in rows[1]["capture_error"]
    with pytest.raises(RuntimeError):   # 手順の前の DB が取れないときも、始めた行は残る
        with rec.step("IT-01", "P1", 2, db=[{"table": "order_header", "where": "order_no = 'J1'"}]):
            pass
    assert json.loads((root / "out/evidence/order/results.jsonl").read_text(encoding="utf-8").splitlines()[-1])["kind"] == "begin"
    _not_ok(root, "手順")


# F3: 単体テスト
def _unit_project(tmp: pathlib.Path, cases: str, head: dict | None = None, stamp: str = "2028-02-15T10:05:00+09:00") -> pathlib.Path:
    root = project(tmp)
    u = root / "specs/unit"
    u.mkdir(parents=True)
    (u / "FN-001.yaml").write_text(yaml.safe_dump({"items": [{"id": f"UT-00{i}", "expected": f"値 {i}"} for i in (1, 2, 3)]}, allow_unicode=True), encoding="utf-8")
    EC.unit_head(root, head or RUN)
    (root / "out/evidence/unit/junit.xml").write_text(f'<testsuites><testsuite timestamp="{stamp}"><properties><property name="commit" value="{RUN["commit"]}"/></properties>{cases}</testsuite></testsuites>', encoding="utf-8")
    return root


CASES = "".join(f'<testcase classname="t" name="test_ut_00{i}_a"/>' for i in (1, 2, 3))


def _unit(root: pathlib.Path) -> tuple[dict, str]:
    """単体テスト成績書の {UT: 判定} と、機能ごとの結果のシートの冒頭の文。"""
    wb = load_workbook(EB.build_unit(root, root / "book", today="2028-02-16")[0])
    ws = next(w for w in wb if w.title.startswith("2-1."))
    lead = str(wb[next(n for n in wb.sheetnames if n.startswith("1."))]["A2"].value).replace("\n", "").replace(" ", "")   # 幅に合わせた折り返しで空白が落ちる
    return {r[0]: r[5] for r in ws.iter_rows(min_row=5, values_only=True) if r[0]}, lead


def test_単体テスト_そろった記録だけを_OK_にする(tmp_path):
    root = _unit_project(tmp_path, CASES)
    assert set(_unit(root)[0].values()) == {"OK"}
    assert not [m for m in _errors(root) if "単体" in m]


def test_単体テスト_同じケースの一部が飛ばしなら_OK_にしない(tmp_path):
    root = _unit_project(tmp_path, CASES + '<testcase classname="t" name="test_ut_001_b"><skipped message="後で"/></testcase>')
    assert _unit(root)[0] == {"UT-001": "未実施", "UT-002": "OK", "UT-003": "OK"}


def test_単体テスト_仕様に結べない試験の失敗を_見えるようにする(tmp_path):
    root = _unit_project(tmp_path, CASES + '<testcase classname="t" name="test_ut_099_x"><failure message="落ちた"/></testcase>'
                                           '<testcase classname="t" name="test_番号なし"><failure message="落ちた"/></testcase><testcase classname="t" name="test_ほか"/>')
    assert "結べないテスト3件" in _unit(root)[1] and "不合格2件" in _unit(root)[1]
    errs = _errors(root)
    assert any("test_ut_099_x" in m and "test_番号なし" in m and "test_ほか" not in m for m in errs), errs


@pytest.mark.parametrize("breaker", [
    lambda r: (r / "out/evidence/unit/run.json").unlink(),
    lambda r: (r / "out/evidence/unit/run.json").write_text("{", encoding="utf-8"),
    lambda r: (r / "out/evidence/unit/junit.xml").write_text('<testsuite><testcase name="test_ut_0', encoding="utf-8"),
    lambda r: EC.unit_head(r, LATE),   # 新しい版で始めたが、テストは回っていない（前の版の junit.xml が残る）
    lambda r: (r / "specs/unit/FN-001.yaml").write_text(yaml.safe_dump({"items": [{"id": f"UT-00{i}", "expected": "変えた"} for i in (1, 2, 3)]}), encoding="utf-8"),
    lambda r: (r / "specs/unit/FN-002.yaml").write_text(yaml.safe_dump({"items": [{"id": f"UT-00{i}", "expected": f"値 {i}"} for i in (1, 2, 3)]}), encoding="utf-8"),
])
def test_単体テスト_記録が欠けた_壊れた_仕様と合わないときは_OK_にせず_検査の誤りにする(tmp_path, breaker):
    root = _unit_project(tmp_path, CASES)
    breaker(root)
    assert set(_unit(root)[0].values()) == {"未実施"}
    assert any("単体" in m for m in _errors(root)), _errors(root)
    assert EB.main(["unit", "--root", str(root), "--out", str(root / "o")]) == 1


# ---------------------------------------------------------------- 独立のレビュー（2 回目）: 秘密と個人の情報を、ファイルにも Excel にも残さない
SECRETS = ["taro@example.com", "taro%40example.com", "tel:03-1234-5678", '"tel":"0312345678"', "+81-90-1234-5678", "090 1234 5678", "03(1234)5678", "(03)1234-5678",
           "０９０－１２３４－５６７８", "09012345678", "Authorization: Bearer abc.def-123", "Authorization: Basic dXNlcjpwYXNz", "x Bearer abcdef123456", '{"password":"P@ss w0rd!"}',
           r'{"msg":"{\"password\":\"HUNTER2\"}"}', "password=hunter2", "PGPASSWORD='a b'", "postgresql://app:S3cret@db:5432/app", "Set-Cookie: sid=abcdef; Path=/",
           "GET /reset?a=1&token=abcdef", "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI", "AKIA" "IOSFODNN7EXAMPLE", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc", "API key: abc123",
           "氏名=山田 太郎", '"name": "山田"', "email = 'where@example.com'", "customer_name like '山田%'", "session={\"id\":\"abc\"}", "\x1b[31mpass\x1b[0mword=hunter2",
           "4111-1111-1111-1111", "-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----"]
BUSINESS = ["受注番号 J0000001", "order_no=J0000001", '"order_no":"0123456789","qty":120,"amount":"12,000 円"', "2028-02-15T10:00:00.123+09:00", "金額 12,000 円（税込）",
            "商品名=アセトアミノフェン錠 500mg", "JAN 4987123456789", "得意先コード: 0901234567", "lot=A-0123-4567-8901", "GET /api/orders/J0000001?status=確定&page=2 200 12ms",
            "unit_price=1200 tax=120 total_amount=1320", "warehouse_name=東京倉庫", "delivery_date=2028-02-20", "請求書番号 INV-2028-000123", "医療機関名=みなと病院",
            "画面に「受注を登録しました（受注番号 J0000001）。確定しました」", "行 受注番号=J0000001（変わった行）", "パスワード: 8 文字以上", "氏名: 必須", "http://localhost:3000/orders"]


@pytest.mark.parametrize("text", SECRETS)
def test_伏せる関数は_値の形と名前の両方で見て_2_回通しても変わらない(text):
    got = EC.scrub(text)
    assert EC.MASK in got and EC.leaks(text) and not EC.leaks(got) and EC.scrub(got) == got, got
    for word in ("taro", "1234", "abc", "hunter", "HUNTER", "S3cret", "wJalr", "AKIA", "山田", "太郎", "where@", "P@ss", "w0rd", "dXNl", "a b", "MII", "1111"):
        assert word not in got, got
    assert EC.leaks({"a": [{"b": text}]})


@pytest.mark.parametrize("text", BUSINESS)
def test_業務の値は伏せない(text):
    assert EC.scrub(text) == text


def test_伏せる名前の列は値を丸ごと伏せ_業務の列は残す():
    hide = ["Password", "PASSWORD_HASH", "pwd", "passphrase", "api_key", "apikey", "access_key", "private_key", "credential", "session_id", "jwt", "otp", "pin_code", "card_no",
            "credit_card_number", "bank_account_no", "account_number", "name", "name_kanji", "shimei", "customerName", "CustomerEmail", "mobile", "cell", "contact",
            "氏名", "電話番号", "メールアドレス", "住所", "生年月日"]
    keep = ["order_no", "qty", "amount", "status", "product_name", "institution_name", "shipping_no", "total", "unit_price", "account_code", "line_id", "updated_at",
            "受注番号", "数量", "金額", "商品名", "医療機関名", "hotel_code"]
    got = EC.scrub({c: "値" for c in hide + keep})
    assert [c for c in hide if got[c] != EC.MASK] == [] and [c for c in keep if got[c] != "値"] == []
    assert EC.scrub({"password": None, "tel": "", "memo_x": "値"}, ["memo_x"]) == {"password": None, "tel": "", "memo_x": EC.MASK}


def test_長い_1_行でも_伏せる処理が終わる():
    import time
    t = time.time()
    for x in ("あ", "a", "k=", "a:", "0-", '"', "\\", "{", "'"):
        EC.scrub(x * (20000 // len(x)))
    assert time.time() - t < 20


def _xml(path: pathlib.Path) -> str:
    import html
    import zipfile
    with zipfile.ZipFile(path) as z:
        return re.sub(r"<[^>]+>|\s", "", "".join(html.unescape(re.sub(r"<[^>]+>", "", z.read(n).decode("utf-8", "ignore"))) for n in z.namelist() if n.endswith((".xml", ".rels"))))


RAW = ["HUNTER2log", "TOKlog", "taro@example.com", "KEYdb", "NESTdb", "where@example.com", "actual@example.com", "080-1111-2222", "ACTtok", "err@example.com", "ERRpw", "head@example.com"]


def test_Recorder_を通した記録のファイルにも成績書にも_秘密が残らない(tmp_path):
    root = data_project(tmp_path)

    def fake(args):
        if "logs" in args:
            return 'api | IT-01_P01_S01 {"password":"HUNTER2log","authorization":"Bearer TOKlog"}\n'
        return json.dumps({"rows": [{"order_no": "J0000001", "qty": 120, "remarks": "taro@example.com 090-1234-5678", "api_key": "KEYdb", "payload": {"password": "NESTdb"}}], "total": 1})
    rec = EC.Recorder(root, root / "out/evidence/a", dict(RUN, env="head@example.com の PC"), runner=fake)
    with rec.step("IT-01", "P1", 1, page=FakePage(), db=[{"table": "order_header", "where": "email = 'where@example.com'"}]):
        pass
    rec.expect("IT-01", "P1", 1, actual="画面に actual@example.com 080-1111-2222 と token=ACTtok、受注番号 J0000001", result="OK")
    with pytest.raises(AssertionError):
        with rec.step("IT-01", "P1", 2, page=FakePage(), log=False):
            raise AssertionError("have value 'err@example.com' password=ERRpw")
    files = "".join(f.read_text(encoding="utf-8") for f in (root / "out/evidence/a").iterdir() if f.suffix != ".png")
    assert [w for w in RAW if w in files] == [] and "J0000001" in files
    assert not [m for m in _errors(root) if "伏せ" in m], _errors(root)
    book = _xml(next(p for p in EB.build_it(root, root / "book", today="2028-02-16") if "_IT-01_" in p.name))
    assert [w for w in RAW if w in book] == [] and "J0000001" in book and EC.MASK in book


@pytest.mark.parametrize("key,value", [("actual", "taro@example.com が出る"), ("error", "password=ERRpw"), ("defect", "BUG token=ACTtok")])
def test_伏せずに手で書いた記録は_検査の誤りにし_OK_にせず_成績書には伏せて出す(tmp_path, key, value):
    root = project(tmp_path)
    recs = _p1_only(good_records())
    recs[-1 if key == "actual" else 0][key] = value
    run_dir(root, "order", recs)
    assert any("伏せていない" in m for m in _errors(root)) and _p1(root)["verdict"] != "OK"
    book = _xml(next(p for p in EB.build_it(root, root / "book", today="2028-02-16") if "_IT-01_" in p.name))
    assert not [w for w in ("taro@example.com", "ERRpw", "ACTtok") if w in book]


def test_単体テストの不合格の内容も伏せて出す(tmp_path):
    root = _unit_project(tmp_path, '<testcase classname="t" name="test_ut_001_a"><failure message="assert \'junit@example.com\' password=JUNITpw">x</failure></testcase>')
    book = _xml(EB.build_unit(root, root / "book", today="2028-02-16")[0])
    assert "junit@example.com" not in book and "JUNITpw" not in book and EC.MASK in book
    assert any(lv == "warn" and "伏せていない" in m for lv, _, m in EB.check(root))


def _changes(root: pathlib.Path, rows_b: list[dict], rows_a: list[dict], key: list[str]) -> tuple[list, int, str]:
    got = iter([rows_b, rows_a])
    rec = EC.Recorder(root, root / "out/evidence/a", RUN, runner=lambda a: json.dumps({"rows": next(got), "total": 2}))
    rec.ent = {"c": {"key": key, "personal": [], "labels": {}, "name": "顧客"}}
    with rec.step("IT-01", "P1", 1, db=[{"table": "c", "where": "id > 0"}], log=False):
        pass
    text = (root / "out/evidence/a/IT-01_P01_S01.db.json").read_text(encoding="utf-8")
    return *EB._db_rows(json.loads(text)["tables"][0]), text


def test_伏せた列だけが変わった行を_変わった行として出す(tmp_path):
    rows, same, text = _changes(project(tmp_path), [{"id": 1, "email": "a1@x.jp", "note": "x"}, {"id": 2, "email": "b@x.jp", "note": "宛先 c1@x.jp"}],
                                [{"id": 1, "email": "a2@x.jp", "note": "x"}, {"id": 2, "email": "b@x.jp", "note": "宛先 c2@x.jp"}], ["id"])
    assert [(n, k) for n, k, _, _ in rows] == [("id=1", "変わった行"), ("id=2", "変わった行")] and same == 0
    assert rows[0][2]["email"] == EC.MASK and rows[0][3]["email"] == EC.MASK + "（変わった）" and rows[1][3]["note"] == f"宛先 {EC.MASK}（伏せた所が変わった）"
    assert "@x.jp" not in text


def test_主キーが伏せる列でも_行を潰さず_別の列の変化を出す(tmp_path):
    rows, same, text = _changes(project(tmp_path), [{"tel": "1", "v": 1}, {"tel": "2", "v": 2}], [{"tel": "1", "v": 9}, {"tel": "2", "v": 2}, {"tel": "3", "v": 3}], ["tel"])
    assert [(k, b.get("v"), a.get("v")) for _, k, b, a in rows] == [("変わった行", 1, 9), ("新しい行", None, 3)] and same == 1
    assert "1行目" in rows[0][0]
    old = {"key": ["tel"], "before": [{"tel": EC.MASK, "v": 1}, {"tel": EC.MASK, "v": 2}], "after": [{"tel": EC.MASK, "v": 9}, {"tel": EC.MASK, "v": 2}]}
    got, n = EB._db_rows(old)   # 番号の無い記録は、出てきた順で結ぶ
    assert [(b["v"], a["v"]) for _, _, b, a in got] == [(1, 9)] and n == 1


def test_書き出しの口は_伏せる関数を通る所だけ():
    import ast

    def calls(name: str) -> list[tuple[str, str]]:
        """(関数の名前, 書き出しの呼び出し) の一覧。"""
        out = []

        def walk(node, fn):
            for c in ast.iter_child_nodes(node):
                f = c.name if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
                if isinstance(c, ast.Call):
                    a = c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
                    if a in ("write_text", "write_bytes", "write", "writelines", "open", "dump", "save", "copy", "copyfile", "copy2") and ast.unparse(c.func) not in ("Image.open", "im.save"):
                        out.append((f, a))
                    if a == "cell" and (len(c.args) > 2 or any(k.arg == "value" for k in c.keywords)):
                        out.append((f, "cell"))
                if isinstance(c, (ast.Assign, ast.AugAssign)):
                    for t in c.targets if isinstance(c, ast.Assign) else [c.target]:
                        if isinstance(t, ast.Attribute) and t.attr == "value":
                            out.append((f, "value"))
                walk(c, f)
        walk(ast.parse((ROOT / "tools" / name).read_text(encoding="utf-8")), "")
        return out
    assert {f for f, _ in calls("evidence_capture.py")} == {"put_json", "put_log"}, calls("evidence_capture.py")
    assert {f for f, _ in calls("evidence_book.py")} <= {"_cell", "_guard", "_nums"}, calls("evidence_book.py")
    src = (ROOT / "tools/evidence_book.py").read_text(encoding="utf-8")
    assert "= DB.Book(" not in src   # 冊は必ず Book（表・表紙・保存の前の見直しを通る）で作る


# ---------------------------------------------------------------- 独立のレビュー（2 回目）: セルの値（式・制御文字・長さ）と名前
def _cells(path: pathlib.Path) -> list:
    return [(ws, c) for ws in load_workbook(path) for row in ws.iter_rows() for c in row if c.value is not None]


def _it_book(root: pathlib.Path) -> pathlib.Path:
    return next(p for p in EB.build_it(root, root / "book", today="2028-02-16") if "_IT-01_" in p.name)


def _full_run(root: pathlib.Path, actual: str = "値", log: str = "x\n", db: dict | None = None, error: str = "") -> pathlib.Path:
    """実際・ログ・DB の値・止まった手順の文を渡した P1 の回。"""
    recs = _p1_only(good_records())
    recs[3]["actual"] = actual
    recs[0] |= {"log": "IT-01_P01_S01.log", "db": "IT-01_P01_S01.db.json"}
    if error:
        recs[2]["error"] = error
    d = run_dir(root, "order", recs)
    (d / "IT-01_P01_S01.log").write_text(log, encoding="utf-8")
    (d / "IT-01_P01_S01.db.json").write_text(json.dumps({"tables": [{"table": "t", "key": ["id"], "before": [], "after": [{"id": 1, **(db or {})}]}]}), encoding="utf-8")
    seal(root, d)
    return d


def test_イコールで始まる値を式にせず_文字のまま入れる(tmp_path):
    root = project(tmp_path)
    _edit_spec(root, lambda p: p.update(precondition="=A1", input=["=B1"]))
    _full_run(root, actual='=HYPERLINK("http://evil","x")', log="=cmd|calc\n", db={"a": "=1+1", "b": "+81", "c": "-3", "d": "=壊れた式("})
    got = _cells(_it_book(root))
    assert not [(ws.title, c.coordinate) for ws, c in got if c.data_type == "f"]
    assert {'=HYPERLINK("http://evil","x")', "=cmd|calc", "=1+1", "+81", "-3", "=壊れた式(", "=A1", "=B1"} <= {str(c.value) for _, c in got}


def test_端末の色と制御文字があっても_成績書を作れて_字が読める(tmp_path):
    root = project(tmp_path)
    _full_run(root, actual="a\x00b", log="api | \x1b[32mINFO\x1b[0m ok\x08\n", db={"v": "a\x0bb\ud800"}, error="Error: \x1b[31mexpect\x1b[0m failed")
    text = "\n".join(str(c.value) for _, c in _cells(_it_book(root)))
    assert "api | INFO ok␈" in text and "a␋b\ufffd" in text and "a␀b" in text and "Error: expect failed" in text.replace("\n", "").replace("Error:expect", "Error: expect") and "[32m" not in text and "[31m" not in text
    assert EC.clean("#x1B[31mE   assert#x1B[0m") == "E   assert"   # pytest が junit.xml に書く形


def test_長い値は_見せられる長さで切って_残りの字数と全文の在りかを書く(tmp_path):
    root = project(tmp_path)
    long = "あ" * 40000
    _full_run(root, actual=long, log=long + "\n", db={"v": long})
    book = load_workbook(_it_book(root))
    seen = 0
    for ws in book:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and "ああああ" in c.value:
                    flat = c.value.replace("\n", "")
                    n = int(re.search(r"…ほか([\d,]+)字（全文は", flat.replace(" ", "")).group(1).replace(",", ""))
                    assert flat.count("あ") + n == 40000, (ws.title, c.coordinate)
                    assert ws.row_dimensions[c.row].height < DL.MAX_ROW_PT, (ws.title, c.coordinate)
                    seen += 1
    assert seen == 3
    assert EB._clip("短い文", 10) == "短い文"


def test_長いシナリオの名前でも_ファイルを作れて_一覧からのリンクが切れない(tmp_path):
    root = project(tmp_path)
    f = root / EB.SPEC
    y = yaml.safe_load(f.read_text(encoding="utf-8"))
    y["items"][0]["name"] = "受注の登録" * 40 + "\n2 行目"
    f.write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run_dir(root, "order", _p1_only(good_records()))
    made = EB.build_it(root, root / "book", today="2028-02-16")
    assert all(len(p.name.encode("utf-8")) <= 255 for p in made)
    links = [c.hyperlink.target for _, c in _cells(made[-1]) if c.hyperlink and c.hyperlink.target]
    assert links and all((made[-1].parent / x).is_file() for x in links), links


def test_引用符のあるパターンの名前でも_シートへのリンクが正しい(tmp_path):
    root = project(tmp_path)
    _edit_spec(root, lambda p: p.__setitem__("name", "営業's の受注'''''''''''''''''''''''''''''"))
    run_dir(root, "order", _p1_only(good_records()))
    wb = load_workbook(_it_book(root))
    locs = [c.hyperlink.location for ws in wb for row in ws.iter_rows() for c in row if c.hyperlink and c.hyperlink.location]
    assert any("''s" in x for x in locs)
    for x in locs:
        name = x[:x.rindex("!")]
        assert name[0] == name[-1] == "'" and "'" not in name[1:-1].replace("''", "") and name[1:-1].replace("''", "'") in wb.sheetnames, x
    assert not [n for n in wb.sheetnames if n.endswith("'")]


def test_承認が無い表紙は_未記入とだけ書く():
    assert EB._sign_rows([{}]) == [("確認者", "未記入"), ("確認日", "未記入"), ("承認（レビュー記録表の番号）", "未記入")]


def test_手引きの_Release_に添える手順は_承認の番号を書いて作り直してから_zip_にする():
    t = (ROOT / ".claude/skills/build-loop/references/evidence.md").read_text(encoding="utf-8")
    assert t.index("に書いて成績書を作り直す") < t.index("1 つの zip にまとめる") < t.index("gh release upload")
    assert "配る workflow に、この記録を成果物に上げる段はまだ無い" in t


# ---------------------------------------------------------------- 独立のレビュー（2 回目）の後でよい分（F8・L1〜L4）
def _rename(root: pathlib.Path, name: str) -> None:
    f = root / EB.SPEC
    y = yaml.safe_load(f.read_text(encoding="utf-8"))
    y["items"][0]["name"] = name
    f.write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_シナリオの名前を変えて作り直したら_前の名前の冊が残ったことを知らせ_厳しい検査では誤りにする(tmp_path, capsys):
    root = project(tmp_path)
    run_dir(root, "order", _p1_only(good_records()))
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    assert "前の名前の成績書" not in capsys.readouterr().out
    _rename(root, "受注の登録")
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 0
    out = capsys.readouterr().out
    left = [p.name for p in (root / EB.OUT).rglob("DOC-T06_*_IT-01_電話*.xlsx")]
    assert len(left) == 1 and "前の名前の成績書" in out and left[0] in out
    assert [lv for lv, _, m in EB.check(root) if left[0] in m] == ["warn"] and [lv for lv, _, m in EB.check(root, strict=True) if left[0] in m] == ["error"]


def test_DB_の変わった行が多いときは_決めた数まで出し_残りの行の数と全文の在りかを書く(tmp_path):
    root = project(tmp_path)
    recs = _p1_only(good_records())
    recs[0]["db"] = "IT-01_P01_S01.db.json"
    d = run_dir(root, "order", recs)
    rows = [{"id": n, **{f"c{k}": "x" for k in range(5)}} for n in range(200)]
    (d / "IT-01_P01_S01.db.json").write_text(json.dumps({"tables": [{"table": "t", "key": ["id"], "before": [], "after": rows}]}), encoding="utf-8")
    seal(root, d)
    text = [str(c.value) for _, c in _cells(_it_book(root))]
    assert sum("（新しい行）" in t for t in text) == EB.DB_SHOW < 200
    assert any(f"ほか {200 - EB.DB_SHOW} 行" in t and "IT-01_P01_S01.db.json" in t for t in text)


def test_1_冊に違う版の結果が混ざったら_注意に出す(tmp_path):
    root = project(tmp_path)
    run_dir(root, "a", [r for r in good_records() if r["pattern"] == "P1"])
    assert not [m for _, _, m in EB.check(root) if "違う版" in m]
    run_dir(root, "b", [r for r in good_records() if r["pattern"] == "P3"], LATE)
    got = [(lv, m) for lv, _, m in EB.check(root) if "違う版" in m]
    assert len(got) == 1 and got[0][0] == "warn" and all(x in got[0][1] for x in ("IT-01", "abc1234", "def5678")), got


@pytest.mark.parametrize("cmd", ["it", "unit"])
def test_シナリオやケースが_0_件なら_作らなかったと出して_1_で終わる(tmp_path, capsys, cmd):
    assert EB.main([cmd, "--root", str(tmp_path), "--date", "2028-02-16"]) == 1
    assert "0 件" in capsys.readouterr().out


def test_シナリオの名前に井桁とパーセントがあっても_一覧からのリンクがファイルに当たる(tmp_path):
    from urllib.parse import unquote, urlsplit
    root = project(tmp_path)
    _rename(root, "受注 #1 の 50%引き %20")
    run_dir(root, "order", _p1_only(good_records()))
    made = EB.build_it(root, root / "book", today="2028-02-16")
    links = [c.hyperlink.target for _, c in _cells(made[-1]) if c.hyperlink and c.hyperlink.target]
    assert links and all((made[-1].parent / unquote(urlsplit(x).path)).is_file() for x in links), links


# ---------------------------------------------------------------- 一覧の表の改頁と、目次の文（本物の Excel で見た崩れ）
@pytest.mark.parametrize("heights", [(15,), (43,), (56,), (43, 56, 34), (95, 15)])
def test_一覧の表は_最後の頁に_1_2_行だけ残さない(heights):
    """本物の Excel は見込みより少し多く入るので、自動の切れ目に任せると、見込みでは 2 行の最後の頁が 1 行になる。
    切れ目は全部手で入れ、2 頁目からは繰り返す見出しの分を引き、最後の頁には 3 行以上を残す。"""
    from openpyxl import Workbook
    head, room = 4, 437.0
    for n in range(1, 81):
        ws = Workbook().active
        for r in range(1, head + n + 1):
            ws.row_dimensions[r].height = 34 if r <= head else heights[r % len(heights)]
        DL.keep_table_tail(ws, head, head + n, room)
        starts = [1] + sorted(b.id + 1 for b in ws.row_breaks.brk)
        pages = list(zip(starts, [s - 1 for s in starts[1:]] + [head + n]))
        for k, (a, b) in enumerate(pages):
            assert DL.rows_pt(ws, a, b) + (DL.rows_pt(ws, head, head) if k else 0) <= room, (n, pages)
        if len(pages) > 1:
            assert pages[-1][1] - pages[-1][0] + 1 >= DL.ORPHAN_ROWS + 1 and pages[1][0] > head + 1, (n, pages)
        else:
            assert DL.rows_pt(ws, 1, head + n) <= room, (n, pages)


def test_結果の一覧は_改頁を手で入れて_最後の頁に_3_行以上を残す(tmp_path):
    spec = copy.deepcopy(SPEC)
    spec["items"] = [spec["items"][0]]
    spec["items"][0]["patterns"] = [{"id": f"P{i}", "name": "数量 0 の明細で登録すると入力の誤りになる", "aspect": "入力の誤り",
                                     "steps": ["数量 0 の明細で登録する"], "expected": ["受注は 0 件のまま"]} for i in range(1, 24)]
    root = project(tmp_path / "p")
    (root / "docs/02-design/06-tests/integration-tests.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    made = EB.build_it(root, tmp_path / "book", today="2028-02-16")
    wb = load_workbook(next(p for p in made if "_IT-01_" in p.name))
    ws = wb[next(n for n in wb.sheetnames if "結果の一覧" in n)]
    breaks = sorted(b.id for b in ws.row_breaks.brk)
    assert breaks and ws.max_row - breaks[-1] >= DL.ORPHAN_ROWS + 1, (breaks, ws.max_row)


def _toc_line(path: pathlib.Path) -> str:
    ws = load_workbook(path)["表紙"]
    said = (str(c.value or "").replace("\n", "") for row in ws.iter_rows() for c in row)   # セルの中の折り返しは外して比べる
    return next(x for x in said if "の手順・期待値・結果" in x)


def test_目次の文は_記録にある証跡の種類だけを言う(tmp_path):
    """ログと DB の記録が 1 件も無い成績書の表紙が「画面・ログ・DB の前後を示す」と言うと、読む人は無い物を探す。"""
    root = project(tmp_path / "p")
    run_dir(root, "order", good_records())
    made = EB.build_it(root, tmp_path / "book", today="2028-02-16")
    line = _toc_line(next(p for p in made if "_IT-01_" in p.name))
    assert "画面を示す" in line and "ログ" not in line and "DB" not in line, line
    full = _toc_line(_look_book(tmp_path / "full"))
    assert "画面・ログ・DB の前後を示す" in full, full
