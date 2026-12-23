"""Excel で直した WBS を plan.yaml に取り込む（tools/wbs_sync.py。定義 6.2）。"""
import datetime as dt
import json

import pytest
import yaml
from openpyxl import load_workbook

import render_forms
import wbs_plan as W
import wbs_sheet as WS
import wbs_sync as S
from test_render import make

PLAN = """
meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}]}
team:
  - {role: 開発側の PM, who: SH-01}
  - {role: 開発側の設計チーム, who: SH-01}
schedule:
  - {wbs: "1", label: 要件定義, start: 2027-03-01, end: 2027-05-31}
wbs:
  reviewer: SH-01
  items:
    # 人が書いた行
    - {phase: "1", area: アプリ, scope: 受注, task: 業務要件, deliverable: 要件の整理, start: 2027-03-01, end: 2027-03-31, steps: [作成, 内部レビュー, 客先レビュー]}
    - key: req:x
      from: 目録
      phase: "1"
      area: 共通
      scope: 共通
      task: 用語
      deliverable: 用語の整理
      start: 2027-04-01
      end: 2027-04-30
    - {phase: "1", area: 共通, scope: 共通, task: 会議, deliverable: 会議の運営, start: 2027-04-01, end: 2027-04-30, steps: []}
"""


def _case(tmp_path):
    return make(tmp_path, {"docs/01-requirements/04-plan/plan.yaml": PLAN})


def _plan(root):
    return yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))


def _excel(root):
    """今の原本から WBS の Excel を作って取り込みの置き場所に置く。"""
    path = root / S.INCOMING / "wbs.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    cat = render_forms.load_catalog(W.ROOT)[0]
    assert WS.build(_plan(root), path, "2027-03-01", catalog=cat) == []
    return path


def _sheet(path):
    wb = load_workbook(path)
    return wb, wb["要件定義"]


def _row(ws, l5, l6):
    for r in range(WS.FIRST, ws.max_row + 1):
        if ws.cell(r, WS.C["L5"]).value == l5 and ws.cell(r, WS.C["L6"]).value == l6:
            return r
    raise AssertionError((l5, l6))


def test_直した状況と日付と実績だけが原本に入り_ほかの行とコメントはそのまま(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    r = _row(ws, "要件の整理", "作成")
    ws.cell(r, WS.C["status"], value="完了")
    ws.cell(r, WS.C["as"], value=dt.date(2027, 3, 2))
    ws.cell(r, WS.C["ae"], value=dt.date(2027, 3, 19))
    ws.cell(_row(ws, "用語の整理", "内部レビュー"), WS.C["pe"], value=dt.date(2027, 4, 28))
    ws.cell(_row(ws, "会議の運営", "一括"), WS.C["status"], value="作業中")
    wb.save(path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    assert S.run(root, False) == 0 and (root / W.PLAN).read_text(encoding="utf-8") == before   # 案は書かない
    assert S.run(root, True, stamp="20270320-000000") == 0
    plan = _plan(root)
    first, term, meet = plan["wbs"]["items"]
    assert first["steps"][0] == {"step": "作成", "actual_start": dt.date(2027, 3, 2), "actual_end": dt.date(2027, 3, 19)}
    assert first["steps"][1:] == ["内部レビュー", "客先レビュー"]
    assert term["steps"][1]["end"] == dt.date(2027, 4, 28) and term["steps"][1]["start"]
    assert meet["status"] == "作業中"
    text = (root / W.PLAN).read_text(encoding="utf-8")
    assert "# 人が書いた行" in text and "- key: req:x\n      from: 目録\n      phase: \"1\"" in text   # 書き方は崩さない
    assert 'deliverable: 要件の整理, start: 2027-03-01, end: 2027-03-31, steps: [{step: 作成, actual_start: 2027-03-02' in text
    assert not path.exists() and (root / S.DONE / "20270320-000000/wbs/wbs.xlsx").exists()
    # 取り込んだ後の原本から作り直した Excel を置いても、取り込むものは無い
    _excel(root)
    assert S.run(root, False) == 0 and "取り込むものは無い" in capsys.readouterr().out


def test_行の追加と削除(tmp_path):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    # 作業を 1 つ消す
    ws.delete_rows(_row(ws, "要件の整理", "内部レビュー"))
    # 行を写して作業を足す（元の順は写しと同じ）
    r = _row(ws, "用語の整理", "作成")
    ws.insert_rows(r + 1)
    for c in range(1, WS.C["order"] + 1):
        ws.cell(r + 1, c, value=ws.cell(r, c).value)
    ws.cell(r + 1, WS.C["L6"], value="突き合わせ")
    # 新しい成果物の行を足す（段と元の順は空。上の段の名前は省く）
    n = ws.max_row + 1
    for k, v in (("L2", "共通"), ("L3", "共通"), ("L4", "会議"), ("L5", "議事録の型"), ("L6", "作成")):
        ws.cell(n, WS.C[k], value=v)
    ws.cell(n, WS.C["ps"], value=dt.date(2027, 5, 1))
    ws.cell(n, WS.C["pe"], value=dt.date(2027, 5, 7))
    # 成果物の行を丸ごと消す
    for rr in range(ws.max_row, WS.FIRST - 1, -1):
        if ws.cell(rr, WS.C["L5"]).value == "会議の運営":
            ws.delete_rows(rr)
    wb.save(path)
    assert S.run(root, True, deletes=True) == 0
    items = _plan(root)["wbs"]["items"]
    assert [x["deliverable"] for x in items] == ["要件の整理", "用語の整理", "議事録の型"]
    assert items[0]["steps"] == ["作成", "客先レビュー"]
    assert [x if isinstance(x, str) else x["step"] for x in items[1]["steps"]][:2] == ["作成", "突き合わせ"]
    new = items[2]
    assert new["phase"] == "1" and new["task"] == "会議" and not new.get("key")
    assert WS.to_date(new["start"]) == dt.date(2027, 5, 1) and new["steps"][0]["end"] == dt.date(2027, 5, 7)


def test_同じ欄を原本でも直していたら選ばせ_選ぶまで書かない(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    r = _row(ws, "会議の運営", "一括")
    ws.cell(r, WS.C["status"], value="完了")
    ws.cell(r, WS.C["pe"], value=dt.date(2027, 4, 20))
    wb.save(path)
    p = root / W.PLAN
    p.write_text(p.read_text(encoding="utf-8").replace("end: 2027-04-30, steps: []}", "end: 2027-04-25, status: 保留, steps: []}"),
                 encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    assert S.run(root, True) == 1 and p.read_text(encoding="utf-8") == before and path.exists()
    out = capsys.readouterr().out
    assert "衝突" in out and "1. " in out and "2. " in out
    assert S.run(root, True, choose="1=excel,2=plan") == 0
    meet = _plan(root)["wbs"]["items"][2]
    assert meet["status"] == "完了" and meet["end"] == dt.date(2027, 4, 25)


def test_前の版の_Excel_と_2_つ置いたときは止める(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb = load_workbook(path)
    del wb[WS.BASE_SHEET]
    wb.save(path)
    assert S.run(root, False) == 1 and "取込の基準" in capsys.readouterr().out
    (path.parent / "b.xlsx").write_bytes(path.read_bytes())
    assert S.run(root, False) == 1 and "1 つだけ" in capsys.readouterr().out


def test_消した行は既定では消さず_apply_deletes_で消す(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    ws.delete_rows(_row(ws, "要件の整理", "内部レビュー"))
    ws.delete_rows(_row(ws, "会議の運営", "一括"))
    ws.cell(_row(ws, "用語の整理", "作成"), WS.C["status"], value="作業中")
    wb.save(path)
    saved = path.read_bytes()
    assert S.run(root, True, stamp="20270320-000000") == 0
    items = _plan(root)["wbs"]["items"]
    assert len(items) == 3 and len(items[0]["steps"]) == 3   # 直しは入り、消した行は残る
    assert items[1]["steps"][0]["status"] == "作業中"
    assert "--apply-deletes" in capsys.readouterr().out and not path.exists()
    # 消した行だけが残るときは Excel を動かさず、--apply-deletes を案内する
    path.write_bytes(saved)
    assert S.run(root, True) == 0 and path.exists() and "消した行" in capsys.readouterr().out
    assert S.run(root, True, deletes=True) == 0
    items = _plan(root)["wbs"]["items"]
    assert [x["deliverable"] for x in items] == ["要件の整理", "用語の整理"] and items[0]["steps"] == ["作成", "客先レビュー"]


def test_実績のある行は_apply_deletes_でも消さない(tmp_path, capsys):
    root = _case(tmp_path)
    p = root / W.PLAN
    p.write_text(p.read_text(encoding="utf-8").replace("end: 2027-04-30, steps: []}", "end: 2027-04-30, actual_start: 2027-04-05, steps: []}"),
                 encoding="utf-8")
    path = _excel(root)
    wb, ws = _sheet(path)
    ws.delete_rows(_row(ws, "会議の運営", "一括"))
    ws.cell(_row(ws, "用語の整理", "作成"), WS.C["status"], value="作業中")
    wb.save(path)
    before = p.read_text(encoding="utf-8")
    assert S.run(root, True, deletes=True) == 1 and p.read_text(encoding="utf-8") == before and path.exists()
    out = capsys.readouterr().out
    assert "実績のある行は消さない" in out and "2027-04-05" in out


def _swap(ws, a, b):
    """見える列だけを入れ替える（隠した「元の順」「段」はそのまま）。"""
    for c in range(1, WS.C["order"]):
        if c in (WS.C["level"], WS.C["order"]):
            continue
        va, vb = ws.cell(a, c).value, ws.cell(b, c).value
        ws.cell(a, c).value, ws.cell(b, c).value = vb, va


def test_見える列だけを並べ替えた_Excel_は何も書かずに止める(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    for a, b in ((("要件の整理", "内部レビュー"), ("要件の整理", "客先レビュー")),   # 同じ成果物の中（作業の名前の入れ替え）
                 (("用語の整理", "作成"), ("会議の運営", "一括"))):                 # 成果物をまたぐ
        _excel(root)
        wb, ws = _sheet(path)
        _swap(ws, _row(ws, *a), _row(ws, *b))
        wb.save(path)
        assert S.run(root, True, deletes=True) == 1
        assert (root / W.PLAN).read_text(encoding="utf-8") == before and path.exists()
        assert "何も書かなかった" in capsys.readouterr().out


def test_取込の基準の行が欠けていれば重複を足さずに止める(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb = load_workbook(path)
    assert wb[WS.BASE_SHEET].sheet_state == "veryHidden"
    wb[WS.BASE_SHEET].delete_rows(3)
    wb.save(path)
    assert S.run(root, True) == 1 and "書き換わっている" in capsys.readouterr().out
    wb = load_workbook(path)
    wb[WS.BASE_SHEET]["D1"] = None   # 確かめの値を持たない前の版の Excel を指定して比べるときも、行の欠けは行ごとの検査で止める
    wb.save(path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    assert S.run(root, True, unverified=True) == 1 and (root / W.PLAN).read_text(encoding="utf-8") == before
    assert "に無い行" in capsys.readouterr().out
    # シートの基準の行が全部欠けた
    wb = load_workbook(path)
    base = wb[WS.BASE_SHEET]
    base.delete_rows(2, base.max_row)
    wb.save(path)
    assert S.run(root, True, unverified=True) == 1 and "このシートの行が無い" in capsys.readouterr().out


def test_一括の行の作業の名前の直しは取り込まずに知らせる(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    ws.cell(_row(ws, "会議の運営", "一括"), WS.C["L6"], value="運営")
    wb.save(path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    assert S.run(root, True) == 0 and (root / W.PLAN).read_text(encoding="utf-8") == before
    assert "一括の行の作業の名前の直し「運営」" in capsys.readouterr().out


def test_まとめの行の日付の直しは取り込まない差として知らせる(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    top = next(r for r in range(WS.FIRST, ws.max_row + 1) if ws.cell(r, WS.C["level"]).value == 1)
    ws.cell(top, WS.C["ps"], value=dt.date(2027, 3, 8))
    wb.save(path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    assert S.run(root, True) == 0 and (root / W.PLAN).read_text(encoding="utf-8") == before
    assert "取り込まない差" in (out := capsys.readouterr().out) and "L1 の行「要件定義」の予定の開始「2027-03-08」" in out


def _rewrite_base(wb, sheet_title, l6, field, value):
    """「取込の基準」の、ある作業の行の値を書き換える（人や道具が基準を触った形）。"""
    ws = wb[WS.BASE_SHEET]
    for r in range(2, ws.max_row + 1):
        data = json.loads(ws.cell(r, 3).value)
        if ws.cell(r, 1).value == sheet_title and data.get("L6") == l6 and data["names"].get("L5") == "要件の整理":
            data["v"][field] = value
            ws.cell(r, 3, value=json.dumps(data, ensure_ascii=False))
            return
    raise AssertionError((sheet_title, l6))


def test_基準の値を直しと同じ値に書き換えた_Excel_は直しを黙って落とさず止める(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    ws.cell(_row(ws, "要件の整理", "作成"), WS.C["status"], value="完了")
    _rewrite_base(wb, "要件定義", "作成", "status", "完了")
    wb.save(path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    for apply, unverified in ((False, False), (True, False), (True, True)):   # 合わない値は、指定があっても受けない
        assert S.run(root, apply, unverified=unverified) == 1
        out = capsys.readouterr().out
        assert "書き換わっている" in out and "何も書かなかった" in out and "取り込むものは無い" not in out
        assert "隠したシート" in out and "手で入れ直" in out
    assert (root / W.PLAN).read_text(encoding="utf-8") == before and path.exists()


@pytest.mark.parametrize("digest", [None, "", "  "])
def test_確かめの値を消しただけでは通らず_何も書かずに止める(tmp_path, capsys, digest):
    """値を書き換えたうえで確かめの値を消すと（基準のシートを作り直す道具がする形）、直しが黙って落ちないこと。"""
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    ws.cell(_row(ws, "要件の整理", "作成"), WS.C["status"], value="完了")
    _rewrite_base(wb, "要件定義", "作成", "status", "完了")
    wb[WS.BASE_SHEET]["D1"] = digest
    wb.save(path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    for apply in (False, True):
        assert S.run(root, apply) == 1
        out = capsys.readouterr().out
        assert "確かめの値が無い" in out and "何も書かなかった" in out and "取り込むものは無い" not in out
    assert (root / W.PLAN).read_text(encoding="utf-8") == before and path.exists()


def test_確かめの値の無い_Excel_は指定を付けたときだけ取り込み_記録に残す(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb, ws = _sheet(path)
    ws.cell(_row(ws, "要件の整理", "作成"), WS.C["status"], value="完了")
    wb[WS.BASE_SHEET]["D1"] = None
    wb.save(path)
    before = (root / W.PLAN).read_text(encoding="utf-8")
    assert S.run(root, True) == 1 and (root / W.PLAN).read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "前の版で作った Excel か、値が消された" in out and "--accept-unverified-base" in out and "手で入れ直" in out
    assert S.main(["--root", str(root), "--apply", "--accept-unverified-base"]) == 0
    assert "--accept-unverified-base" in capsys.readouterr().out
    assert _plan(root)["wbs"]["items"][0]["steps"][0]["status"] == "完了"
    record = next((root / S.DONE).glob("*/wbs/plan.md")).read_text(encoding="utf-8")
    assert "確かめの値が無い" in record and "--accept-unverified-base" in record


@pytest.mark.parametrize("flag", ["--accept-unverified", "--apply-d", "--cho=1=excel", "--pref=excel"])
def test_指定の省略形は受けない(tmp_path, flag):
    """権限の表は指定の全部の名前で見るので、省略形が通ると守りをすり抜ける。"""
    with pytest.raises(SystemExit):
        S.main(["--root", str(tmp_path), "--apply", flag])


def test_作り直した_Excel_は確かめの値を持ち_開いて保存し直しても合う(tmp_path, capsys):
    root = _case(tmp_path)
    path = _excel(root)
    wb = load_workbook(path)
    assert str(wb[WS.BASE_SHEET]["D1"].value).startswith("sha256:")
    wb.save(path)
    assert S.run(root, False) == 0 and "確かめの値" not in capsys.readouterr().out
