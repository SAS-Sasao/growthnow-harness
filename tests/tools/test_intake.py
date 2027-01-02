"""議事録と問合せの回答の取込（オーナー 2026-12-20「議事録や問合せ一覧の回答もマージ後でも取込できる仕組みがほしい」
「取込際に成果物を横断して確認してほしいものの、何でもかんでも更新すればいいわけではない。あくまでも影響がある個所を更新」）。

tools/intake.py: 置き場所（_incoming/minutes・inquiries）・案（回答・影響の候補・確かめた〈変えない〉・候補・決定・課題・入力の整理）・
--apply（狙った値の範囲だけを書き、他は変えない）・done/ への移動・作り直しの前後の比べ方を見る。
"""
import datetime as dt
import json

import pytest
import yaml

import intake as IK
import test_spec_check as T

INQ = """meta: {title: 問合せ一覧}
items:
  # 回答待ちの問合せ（コメントは残る）
  - id: INQ-001
    kind: 提案
    question: パスワードを忘れた人がログインし直す手段がありません。再設定の画面を用意する案でよいですか？
    blocks: [FN-001]
    stage: 要件
    due: TBD
    status: 下書き
  - id: INQ-002
    kind: 提案
    question: 2 人が同じデータを同時に直したときの扱いがありません。後から保存した人に知らせる案でよいですか？
    blocks: []
    stage: 要件
    due: TBD
    status: 送付済
  - id: INQ-003
    kind: 抜け
    question: 締めの日は？
    status: 回答済
    answer:
      source: 発注元の回答
      text: "月末。SH-01 が確かめる"
      answered_on: "2027-01-10"
"""
DEC = """meta: {title: 決定の記録}
items:
  - id: DC-001
    decision: "範囲を決める"
    decided_on: "2027-01-10"
    decided_by: "ステアリング会議"
    basis: [INQ-003]
    affects: [FN-001]
    supersedes: []
"""
RISK = """meta: {title: 課題・リスク}
items:
  - id: IS-01
    kind: 課題
    text: "問合せがまだ送られていない"
    due: "2027-01-31"
    owner: SH-01
    status: 対応中
"""
INTAKE = """meta: {title: 取り込みの記録}
items:
  - {id: IN-001, kind: 前提, sort: 内容, text: "医療機器の卸", source: [RFP-001]}
"""
PEOPLE = """items:
  - {id: SH-01, role: 営業事務, label: 営業事務}
  - {id: SH-06, role: 情報システム部（発注元の窓口）, label: 発注元の情報システム部, abbr: 発注元の情シス, dept: 情報システム部}
meetings:
  - {name: 要件定義の定例, purpose: 進み具合と問合せ一覧の確認, attendees: [SH-06, SH-01]}
"""
FR = """items:
  - {id: FN-001, name: ログインと役割の絞り込み, kind: 機能, br: [BR-001], inquiry: [INQ-001]}
  - {id: FN-002, name: 受注の登録の画面, kind: 機能, br: [BR-001], roles: [営業事務]}
screens:
  - {id: SC-01, name: ログイン, type: ログイン・認証, functions: [FN-001], users: [SH-01]}
"""
MINUTES = """# 要件定義の定例（第 3 回） 議事録

- 日時: 2027-02-05 15:00〜16:00
- 出席: 発注元の情報システム部、開発側の PM

## 議題

1. 問合せの回答

## 確認事項

- INQ-002（同時の更新）: 案のとおりでよい。受注の登録の画面も対象にする（発注元の情シス）
- 「締めの日は」: 月末のまま（発注元の情シス）

## 要望

- 医療機関の担当者がログインしたら、前回ログインした日時を出してほしい（営業事務）

## 決定事項

- FN-001 のログインは社内の認証の仕組みを使う

## 宿題

- 社内の認証の仕組みのロックの決まりを確かめる（担当: 発注元の情シス、期限: 2027-02-12）
"""


def _root(tmp_path):
    files = dict(T.OK_REQ)
    files[T.R("functional-requirements.yaml")] = FR
    files[T.R("stakeholders.yaml")] = PEOPLE
    files[IK.FILES["inq"]] = INQ
    files[IK.FILES["dec"]] = DEC
    files[IK.FILES["risk"]] = RISK
    files[IK.FILES["intake"]] = INTAKE
    return T.make(tmp_path, files)


def _book(root, answers: dict, extra_col=None, extra_row=None):
    """いまの問合せ一覧から Excel を作り（render と同じ形）、客先が回答を書いた形にする。"""
    pytest.importorskip("openpyxl")
    import openpyxl
    import people
    import render
    import render_forms
    render_forms.PEOPLE = people.People(yaml.safe_load(PEOPLE)["items"])
    render.PROSE = render_forms.NAMES = people.load_names(root)
    d = root / IK.INCOMING / "inquiries"
    d.mkdir(parents=True, exist_ok=True)
    out = d / "DOC-P11_問合せ一覧.xlsx"
    render.inquiries_xlsx(yaml.safe_load((root / IK.FILES["inq"]).read_text(encoding="utf-8")), out)
    wb = openpyxl.load_workbook(out)
    ws = wb["問合せ一覧"]
    head = {c.value: c.column for c in ws[1] if c.value}
    assert {"回答", "回答日", "回答者"} <= set(head)               # 客先が書く列が Excel にある
    for r in range(2, ws.max_row + 1):
        i = ws.cell(row=r, column=head["ID"]).value
        if i in answers:
            ws.cell(row=r, column=head["回答"], value=answers[i])
            ws.cell(row=r, column=head["回答日"], value=dt.datetime(2027, 2, 3))
            ws.cell(row=r, column=head["回答者"], value="発注元の情シス")
    if extra_col:
        ws.cell(row=1, column=ws.max_column + 1, value=extra_col)
        ws.cell(row=2, column=ws.max_column, value="社内で確認済み")
    if extra_row:
        ws.cell(row=ws.max_row + 1, column=head["問い"], value=extra_row)
    wb.save(out)
    return out


def test_書き方_狙った値だけを置き換え_足し_コメントと他の行は変えない():
    text = INQ
    new = IK.set_fields(text, "items", "INQ-001", {"status": "回答済", "answer": {"source": "x", "text": "案のとおり", "answered_on": "2027-02-03", "by": "SH-06"}})
    assert "# 回答待ちの問合せ（コメントは残る）" in new
    got, want = yaml.safe_load(new), yaml.safe_load(text)
    want["items"][0] |= {"status": "回答済", "answer": {"source": "x", "text": "案のとおり", "answered_on": "2027-02-03", "by": "SH-06"}}
    assert got == want
    assert new.split("\n")[new.split("\n").index("  - id: INQ-002"):] == text.split("\n")[text.split("\n").index("  - id: INQ-002"):]
    again = IK.set_fields(new, "items", "INQ-003", {"answer": {"source": "y", "text": "月末", "answered_on": "2027-02-05"}})
    assert yaml.safe_load(again)["items"][2]["answer"]["text"] == "月末" and yaml.safe_load(again)["items"][:2] == got["items"][:2]
    rows = [{"id": "DC-002", "decision": "決めた", "decided_on": "2027-02-05", "basis": ["IN-002"], "affects": [], "supersedes": []}]
    added = IK.append_rows(DEC, "items", rows)
    assert yaml.safe_load(added)["items"][1] == rows[0] and added.startswith(DEC.rstrip("\n"))
    with pytest.raises(ValueError):                                       # 1 行の書き方の行は書かない（人に返す）
        IK.set_fields(INTAKE, "items", "IN-001", {"text": "x"})


def test_議事録と回答の_Excel_から案を作り_影響は根拠のあるものだけ_書くのは問合せと記録と台帳だけ(tmp_path):
    root = _root(tmp_path)
    _book(root, {"INQ-001": "案のとおり。再設定の画面を用意する。解除は営業所にも任せられますか？", "INQ-003": "月末。営業事務 が確かめる"},
          extra_col="備考（発注元）", extra_row="退職した人のアカウントを止める手段はありますか？")
    (root / IK.INCOMING / "minutes").mkdir(parents=True)
    (root / IK.INCOMING / "minutes/2027-02-05_要件定義の定例.md").write_text(MINUTES, encoding="utf-8")
    fr_before = (root / T.R("functional-requirements.yaml")).read_bytes()
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    plan = json.loads((root / IK.PLAN_DIR / "plan.json").read_text(encoding="utf-8"))
    ans = {a["inq"]: a for a in plan["answers"]}
    # Excel: INQ-001 の回答。INQ-003 は Excel に出る形（人の ID → 呼び名）が原本と同じなので書かない
    assert ans["INQ-001"]["status"] == "ok" and ans["INQ-001"]["by"] == "SH-06" and ans["INQ-001"]["answered_on"] == "2027-02-03"
    assert any("INQ-003" in u for u in plan["unchanged"])
    # 影響の候補は根拠のあるものだけ（問合せの止まるもの・行の inquiry）。名前が出るだけ・参照しているだけは「確かめた」
    imp = {e["id"]: e for e in ans["INQ-001"]["impacts"]}
    assert set(imp) == {"FN-001"} and any("blocks" in w for w in imp["FN-001"]["why"]) and any("inquiry" in w for w in imp["FN-001"]["why"])
    assert "SC-01" in {e["id"] for e in ans["INQ-001"]["checked"]}       # FN-001 を参照しているだけ
    # 議事録: INQ-002 は ID で、INQ-003 の「締めの日は」は問いの文で当てる（INQ-003 は前の回答と違うので人が確かめる）
    assert ans["INQ-002"]["status"] == "ok" and ans["INQ-002"]["text"].startswith("案のとおりでよい") and ans["INQ-002"]["answered_on"] == "2027-02-05"
    assert {e["id"] for e in ans["INQ-002"]["checked"]} >= {"FN-002"}  # 名前（受注の登録の画面）が出るだけ
    m3 = [a for a in plan["answers"] if a["inq"] == "INQ-003"]
    assert m3 and m3[0]["status"] == "confirm"
    kinds = {c["tag"] for c in plan["candidates"]}
    assert kinds == {"（回答から）", "（客先が足した行）", "（要望）"}
    assert any("備考（発注元）" in n for n in plan["notices"]) and any("行を足している" in n for n in plan["notices"])
    dec = plan["decisions"][0]["row"]
    assert dec["id"] == "DC-002" and dec["decided_on"] == "2027-02-05" and dec["decided_by"].startswith("要件定義の定例") and dec["affects"] == ["FN-001"]
    iss = plan["issues"][0]["row"]
    assert iss["id"] == "IS-02" and iss["owner"] == "SH-06" and iss["due"] == "2027-02-12" and "担当" not in iss["text"]
    assert [r["row"]["kind"] for r in plan["records"]] == ["回答", "回答", "要望", "決定", "課題"]
    assert "議題" not in json.dumps(plan["records"], ensure_ascii=False) and plan["unsorted"]
    md = (root / IK.PLAN_DIR / "plan.md").read_text(encoding="utf-8")
    assert "影響の候補（根拠あり" in md and "確かめた（変えない）" in md and "…" not in md
    # --apply（作り直しはしない）
    assert IK.main(["--root", str(root), "--apply", "--plan", str(root / IK.PLAN_DIR / "plan.json"), "--no-render", "--today", "2027-02-06"]) == 0
    assert (root / T.R("functional-requirements.yaml")).read_bytes() == fr_before          # 要件の原本は書き換えない
    inq = {r["id"]: r for r in yaml.safe_load((root / IK.FILES["inq"]).read_text(encoding="utf-8"))["items"]}
    assert inq["INQ-001"]["status"] == "回答済" and inq["INQ-001"]["answer"]["by"] == "SH-06"
    assert inq["INQ-002"]["answer"]["source"].startswith("議事録")
    assert inq["INQ-003"]["answer"]["text"] == "月末。SH-01 が確かめる"                   # 人が確かめる回答は書かない
    new = [r for r in inq.values() if r.get("from_candidate", "").startswith("C-TK-")]
    assert len(new) == 3 and all(r["status"] == "下書き" for r in new)                     # 候補は merge で INQ になった
    assert "# 回答待ちの問合せ（コメントは残る）" in (root / IK.FILES["inq"]).read_text(encoding="utf-8")
    recs = yaml.safe_load((root / IK.FILES["intake"]).read_text(encoding="utf-8"))["items"]
    assert recs[0]["id"] == "IN-001" and len(recs) == 6
    assert recs[1]["source"][0]["file"].startswith("deliverables/_incoming/done/") and recs[1]["to"] == ["INQ-002"]
    assert any(r.get("to") and r["to"][0].startswith("INQ-") and r["kind"] == "要望" for r in recs)   # C-TK は INQ に置き換わる
    assert yaml.safe_load((root / IK.FILES["dec"]).read_text(encoding="utf-8"))["items"][1]["basis"][0].startswith("IN-")
    assert yaml.safe_load((root / IK.FILES["risk"]).read_text(encoding="utf-8"))["items"][1]["status"] == "未着手"
    done = list((root / IK.INCOMING / IK.DONE).iterdir())
    assert len(done) == 1 and (done[0] / "minutes/2027-02-05_要件定義の定例.md").exists() and (done[0] / "inquiries/DOC-P11_問合せ一覧.xlsx").exists()
    assert (done[0] / "plan.md").exists() and IK.incoming(root) == []
    assert IK.main(["--root", str(root)]) == 0                                              # 置いたものが無ければ何もしない


def test_置いた人が_skip_にした行と当てる問合せを書いた回答(tmp_path):
    root = _root(tmp_path)
    (root / IK.INCOMING / "minutes").mkdir(parents=True)
    (root / IK.INCOMING / "minutes/m.md").write_text("# 定例\n\n- 日時: 2027-02-05\n\n## 確認事項\n\n- 同時の更新は知らせる形でよい\n\n## 宿題\n\n- 締めの日を確かめる\n", encoding="utf-8")
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    p = root / IK.PLAN_DIR / "plan.json"
    plan = json.loads(p.read_text(encoding="utf-8"))
    a = plan["answers"][0]
    assert a["status"] == "unmatched" and a["inq"] is None
    assert any("会議体の一覧" in n for n in plan["notices"])                                # 題が会議体の一覧に当たらない
    a["inq"], a["status"] = "INQ-002", "ok"                                                 # 人が当てる
    plan["issues"][0]["status"] = "skip"                                                    # 人が外す
    rec = next(r for r in plan["records"] if r["row"]["kind"] == "課題")
    rec["status"] = "skip"
    p.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    assert IK.main(["--root", str(root), "--apply", "--plan", str(p), "--no-render"]) == 0
    inq = {r["id"]: r for r in yaml.safe_load((root / IK.FILES["inq"]).read_text(encoding="utf-8"))["items"]}
    assert inq["INQ-002"]["answer"]["text"] == "同時の更新は知らせる形でよい"
    assert len(yaml.safe_load((root / IK.FILES["risk"]).read_text(encoding="utf-8"))["items"]) == 1
    assert all("IS-" not in str(r.get("to")) for r in yaml.safe_load((root / IK.FILES["intake"]).read_text(encoding="utf-8"))["items"])


def test_作り直しの前後_変わったのは書いた原本を使う文書だけかを数える():
    before = {"10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_問合せ一覧.xlsx": "a", "10-PJ管理/DOC-P14_決定の記録/DOC-P14_決定の記録.html": "b", "20-要件定義/DOC-R04_データモデル_概念/DOC-R04_データモデル.html": "c", "index.html": "d"}
    after = before | {"10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_問合せ一覧.xlsx": "a2", "index.html": "d2"}
    src = {"DOC-P11": ["docs/01-requirements/shared/inquiries.yaml"], "DOC-R04": ["docs/01-requirements/03-system/data-model.yaml"]}
    res = IK.compare(before, after, src, {"docs/01-requirements/shared/inquiries.yaml"})
    assert res["docs"] == ["DOC-P11"] and res["unreasoned"] == [] and res["changed"] == 2
    res = IK.compare(before, after | {"20-要件定義/DOC-R04_データモデル_概念/DOC-R04_データモデル.html": "c2"}, src, {"docs/01-requirements/shared/inquiries.yaml"})
    assert res["unreasoned"] == ["20-要件定義/DOC-R04_データモデル_概念/DOC-R04_データモデル.html"]               # 書いていない原本の文書が変わった


def test_置き場所の説明と_init(tmp_path):
    root = _root(tmp_path)
    assert IK.main(["--root", str(root), "--init"]) == 0
    d = root / IK.INCOMING
    assert (d / "minutes").is_dir() and (d / "inquiries").is_dir()
    txt = (d / "README.md").read_text(encoding="utf-8")
    assert "minutes/" in txt and "inquiries/" in txt and "doc_import.py" in txt


def _first_pass(root):
    """1 回目の取り込み（議事録と回答の Excel）を --apply まで。"""
    _book(root, {"INQ-001": "案のとおり。再設定の画面を用意する。解除は営業所にも任せられますか？"},
          extra_row="退職した人のアカウントを止める手段はありますか？")
    (root / IK.INCOMING / "minutes").mkdir(parents=True, exist_ok=True)
    (root / IK.INCOMING / "minutes/2027-02-05_要件定義の定例.md").write_text(MINUTES, encoding="utf-8")
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    plan = json.loads((root / IK.PLAN_DIR / "plan.json").read_text(encoding="utf-8"))
    assert IK.main(["--root", str(root), "--apply", "--plan", str(root / IK.PLAN_DIR / "plan.json"), "--no-render", "--today", "2027-02-06"]) == 0
    return plan


def test_同じ議事録と回答の_Excel_を_2_回取り込んでも二重に書かない(tmp_path):
    """2026-12-21 試しの写しで見つけた不具合: done/ から戻して 2 回目を回すと、決定・課題・要望の候補・客先が足した行・入力の整理がまた足された。"""
    import shutil
    root = _root(tmp_path)
    _first_pass(root)
    keep = {k: (root / IK.FILES[k]).read_bytes() for k in ("inq", "dec", "risk", "intake")}
    done = next((root / IK.INCOMING / IK.DONE).iterdir())
    for kind in ("minutes", "inquiries"):                                  # 置いた人が同じものをもう一度置いた
        for f in (done / kind).iterdir():
            shutil.copy(f, root / IK.INCOMING / kind / f.name)
    assert IK.main(["--root", str(root), "--today", "2027-02-07"]) == 0
    plan = json.loads((root / IK.PLAN_DIR / "plan.json").read_text(encoding="utf-8"))
    assert [len(plan[k]) for k in ("candidates", "decisions", "issues", "records")] == [0, 0, 0, 0]
    # 1 回目で人が確かめる（confirm）のまま書かなかった回答だけは、案に出し続ける（入力の整理の行は足さない）
    assert [(a["inq"], a["status"]) for a in plan["answers"]] == [("INQ-003", "confirm")]
    taken = "\n".join(plan["taken"])
    for what in ("要望「", "決定「", "課題「", "客先が足した行「"):
        assert what in taken
    assert "取り込み済み（IN-" in taken and "取り込み済み（INQ-" in taken
    md = (root / IK.PLAN_DIR / "plan.md").read_text(encoding="utf-8")
    assert f"取り込み済みで飛ばした {len(plan['taken'])} 件" in md
    assert IK.main(["--root", str(root), "--apply", "--plan", str(root / IK.PLAN_DIR / "plan.json"), "--no-render", "--today", "2027-02-07"]) == 0
    assert {k: (root / IK.FILES[k]).read_bytes() for k in keep} == keep     # 原本は 1 バイトも変わらない


def test_行の位置が変わっても_決定と課題と要望の本文が同じなら取り込み済み(tmp_path):
    root = _root(tmp_path)
    _first_pass(root)
    (root / IK.INCOMING / "minutes/2027-02-05_写し.md").write_text(MINUTES.replace("## 議題", "（写しの前書き）\n\n## 議題"), encoding="utf-8")
    assert IK.main(["--root", str(root), "--today", "2027-02-07"]) == 0
    plan = json.loads((root / IK.PLAN_DIR / "plan.json").read_text(encoding="utf-8"))
    assert [len(plan[k]) for k in ("candidates", "decisions", "issues")] == [0, 0, 0]
    assert any("決定「" in x and "（DC-002）" in x for x in plan["taken"]) and any("課題「" in x and "（IS-02）" in x for x in plan["taken"])


def test_回答の中の問いは文をそのまま問いにし_元の問合せは理由と出典に持たせる(tmp_path):
    root = _root(tmp_path)
    plan = _first_pass(root)
    c = next(x for x in plan["candidates"] if x["tag"] == "（回答から）")["row"]
    assert c["question"] == "解除は営業所にも任せられますか？"              # 「INQ-001 の回答に…確かめる」の形にしない（生成物で ID が言葉に置き換わる）
    assert c["source"] == ["INQ-001"] and c["reason"].startswith("INQ-001 の回答（")
    inq = yaml.safe_load((root / IK.FILES["inq"]).read_text(encoding="utf-8"))["items"]
    assert any(r["question"] == "解除は営業所にも任せられますか？" for r in inq)


def test_短い名前を作れない長い課題と_取り込みの後に残る_C1_C2_を案で知らせる(tmp_path):
    root = _root(tmp_path)
    (root / IK.INCOMING / "minutes").mkdir(parents=True)
    long_hw = "社内の認証の仕組みでログインに続けて失敗したときに止める回数と止める時間の決まりを確かめて次回の定例で知らせる"
    (root / IK.INCOMING / "minutes/m.md").write_text(
        "# 要件定義の定例\n\n- 日時: 2027-02-05\n\n## 確認事項\n\n- INQ-001（再設定）: 案のとおり\n\n"
        f"## 決定事項\n\n- 締めは月末のまま\n\n## 宿題\n\n- {long_hw}（担当: 発注元の情シス）\n", encoding="utf-8")
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    plan = json.loads((root / IK.PLAN_DIR / "plan.json").read_text(encoding="utf-8"))
    iss = plan["issues"][0]
    assert len(iss["row"]["text"]) > 40 and "label" not in iss["row"] and iss["need_label"] is True
    assert any("label を足す" in n for n in plan["notices"])
    md = (root / IK.PLAN_DIR / "plan.md").read_text(encoding="utf-8")
    assert "- label を足す: 文が 40 字を超え" in md
    pr = next(line for line in md.splitlines() if line.startswith("- 案のまま残したもの"))
    assert "反映先（reflected_to）がまだ無い回答済の問合せ INQ-001（spec_check C1" in pr
    assert f"影響先（affects）が空の決定 {plan['decisions'][0]['key']}（spec_check C2" in pr


def test_客先向けと社内用の_2_つの一覧から回答を取り込み_知らないシートと振り分けの違いは知らせる(tmp_path):
    pytest.importorskip("openpyxl")
    import openpyxl
    import inquiries as INQ
    import render
    root = _root(tmp_path)
    p = root / IK.FILES["inq"]
    t = p.read_text(encoding="utf-8").replace("  - id: INQ-001\n", "  - id: INQ-001\n    answer_by: 顧客\n    needed_by: 提案\n", 1)
    p.write_text(t.replace("  - id: INQ-002\n", "  - id: INQ-002\n    answer_by: 内部\n    needed_by: 提案\n", 1), encoding="utf-8")
    d = root / IK.INCOMING / "inquiries"
    d.mkdir(parents=True)
    client, inner = d / "DOC-P11_問合せ一覧.xlsx", d / "_DOC-P11_内部問合せ一覧.xlsx"
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    render.inquiries_xlsx(INQ.client_view(doc), client)
    render.inquiries_xlsx({"items": [r for r in doc["items"] if INQ.is_internal(r)]}, inner, title="内部回答")

    def write(path, inq, text, side=None):
        wb = openpyxl.load_workbook(path)
        ws = wb.worksheets[0]
        head = {c.value: c.column for c in ws[1] if c.value}
        assert {"回答の要る時期", "回答する側"} <= set(head)
        r = next(r for r in range(2, ws.max_row + 1) if ws.cell(row=r, column=head["ID"]).value == inq)
        ws.cell(row=r, column=head["回答"], value=text)
        ws.cell(row=r, column=head["回答日"], value=dt.datetime(2027, 2, 3))
        if side:
            ws.cell(row=r, column=head["回答する側"], value=side)
        return wb

    wb = write(client, "INQ-001", "案のとおり。")
    assert wb.sheetnames[0] == "問合せ一覧"
    ids = [wb.worksheets[0].cell(row=r, column=1).value for r in range(2, wb.worksheets[0].max_row + 1)]
    assert "INQ-001" in ids and "INQ-002" not in ids                          # 客先向けに内部の行は無い
    wb.create_sheet("客先のメモ")["A1"] = "自由に書いた"
    wb.save(client)
    wb = write(inner, "INQ-002", "開発側で決めた。", side="顧客")
    assert wb.sheetnames[0] == "内部回答"
    wb.save(inner)
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    plan = json.loads((root / IK.PLAN_DIR / "plan.json").read_text(encoding="utf-8"))
    ans = {a["inq"]: a for a in plan["answers"]}
    assert ans["INQ-001"]["status"] == "ok" and ans["INQ-002"]["status"] == "ok"
    notes = "\n".join(plan["notices"])
    assert "「客先のメモ」" in notes and "「回答する側」が原本と違う" in notes and "客先が列" not in notes
    assert not any("Excel に無い行" in n for n in plan["notices"])          # 客先向けに内部の行が、社内用に客先の行が無くても数えない


def test_2_つのシートに同じ_ID_の回答があれば_2_件目は確かめる(tmp_path):
    pytest.importorskip("openpyxl")
    import openpyxl
    root = _root(tmp_path)
    d = root / IK.INCOMING / "inquiries"
    d.mkdir(parents=True)
    wb = openpyxl.Workbook()
    for n, (title, text) in enumerate((("問合せ一覧", "案のとおり。"), ("内部回答", "別の案にする。"))):
        ws = wb.active if n == 0 else wb.create_sheet()
        ws.title = title
        ws.append(["ID", "回答", "回答日"])
        ws.append(["INQ-001", text, dt.datetime(2027, 2, 3)])
    wb.save(d / "回答.xlsx")
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    plan = json.loads((root / IK.PLAN_DIR / "plan.json").read_text(encoding="utf-8"))
    a, b = [x for x in plan["answers"] if x["inq"] == "INQ-001"]
    assert a["status"] == "ok" and b["status"] == "confirm" and "「内部回答」" in b["from"]["where"]
    assert "の「問合せ一覧」 の 2 行目 にもある" in b["note"]


def test_作り直しの前後の比べは_Pages_に出さない文書も見る(tmp_path):
    for rel in ("20-要件定義/DOC-R04_データモデル_概念/_DOC-R04_x.html", "_trace.html", "_incoming/a.txt", "10-PJ管理/DOC-P01_PJ計画書/_レビュー/b.xlsx"):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("1", encoding="utf-8")
    before = IK.hashes(tmp_path)
    assert list(before) == ["20-要件定義/DOC-R04_データモデル_概念/_DOC-R04_x.html"]
    got = IK.compare(before, {}, {"DOC-R04": ["docs/a.yaml"]}, {"docs/a.yaml"})
    assert "20-要件定義/DOC-R04_データモデル_概念/_DOC-R04_x.html" in str(got)


@pytest.mark.parametrize("entry", [".claude/state/lead/active", "{inc}/minutes/../../../.claude/state/lead/active",
                                   "{inc}/done/old/minutes/m.md", "{inc}/m.md", "../outside.md"])
def test_案の移すファイルが受け口の外なら何も書かない(tmp_path, entry):
    """backlog 161: plan.json の files は、--apply の後に done/ へ移すファイルを指す。受け口の中だけを受ける。"""
    root = _root(tmp_path)
    entry = entry.format(inc=IK.INCOMING)
    target = root / entry
    target.parent.mkdir(parents=True, exist_ok=True)
    (root / IK.INCOMING / "minutes").mkdir(parents=True, exist_ok=True)
    target.write_text("x\n", encoding="utf-8")
    dec = (root / IK.FILES["dec"]).read_bytes()
    row = {"id": "DC-009", "decision": "x", "decided_on": "2027-02-05", "basis": [], "affects": [], "supersedes": []}
    plan = {"made": "-", "people": {}, "files": [{"file": entry, "kind": "minutes"}], "answers": [], "candidates": [],
            "decisions": [{"key": "DC-009", "status": "ok", "row": row, "from": {"file": entry, "where": "1 行目"}}],
            "issues": [], "records": [], "requirements": [], "notices": [], "unsorted": [], "unchanged": [], "taken": []}
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    assert IK.main(["--root", str(root), "--apply", "--plan", str(p), "--no-render"]) == 1
    assert target.exists() and (root / IK.FILES["dec"]).read_bytes() == dec
    assert not (root / IK.INCOMING / IK.DONE / "x").exists()


# ---------------------------------------------------------------- 取り込みの前の基準の確かめ（backlog 185）
ACCEPT = "--accept-changed-base"


def _planned_book(tmp_path):
    """回答の Excel から案（plan.json）まで作る。"""
    root = _root(tmp_path)
    _book(root, {"INQ-001": "案のとおりでよい"})
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    plan = root / IK.PLAN_DIR / "plan.json"
    return root, plan, ["--root", str(root), "--apply", "--plan", str(plan), "--no-render", "--today", "2027-02-06"]


def test_案の後に入った回答は_指定があっても上書きしない(tmp_path, capsys):
    root, _, args = _planned_book(tmp_path)
    inq = root / IK.FILES["inq"]
    text = inq.read_text(encoding="utf-8").replace(
        "    status: 下書き\n", "    status: 回答済\n    answer: {source: 電話, text: 案では駄目, answered_on: \"2027-02-07\"}\n", 1)
    inq.write_text(text, encoding="utf-8")
    for extra in ([], [ACCEPT]):
        assert IK.main(args + extra) == 1
        out = capsys.readouterr().out
        assert "案を作り直す" in out and IK.FILES["inq"] in out
        assert inq.read_text(encoding="utf-8") == text


def test_案の後に書く問合せが変われば_指定が無ければ書かず_指定は記録に残す(tmp_path, capsys):
    root, _, args = _planned_book(tmp_path)
    inq = root / IK.FILES["inq"]
    inq.write_text(inq.read_text(encoding="utf-8").replace("再設定の画面を用意する案でよいですか？", "再設定の画面とメールを用意する案でよいですか？"),
                   encoding="utf-8")   # 回答を入れる問合せの問いが変わった
    before = inq.read_bytes()
    assert IK.main(args) == 1
    out = capsys.readouterr().out
    assert "INQ-001" in out and ACCEPT in out and inq.read_bytes() == before
    assert IK.main(args + [ACCEPT]) == 0
    record = next((root / IK.INCOMING / IK.DONE).glob("*/plan.md")).read_text(encoding="utf-8")
    assert ACCEPT in record and IK.FILES["inq"] in record


def test_コメントや別の問合せの直しだけでは止まらない(tmp_path):
    root, _, args = _planned_book(tmp_path)
    inq = root / IK.FILES["inq"]
    inq.write_text(inq.read_text(encoding="utf-8").replace("締めの日は？", "締め日は？") + "# 後から足したコメント\n", encoding="utf-8")
    assert IK.main(args) == 0
    text = inq.read_text(encoding="utf-8")
    assert "締め日は？" in text and "案のとおりでよい" in text


def test_案の後に置いたものが差し替われば_指定があっても書かない(tmp_path, capsys):
    root, _, args = _planned_book(tmp_path)
    _book(root, {"INQ-001": "やはり駄目"})
    before = (root / IK.FILES["inq"]).read_bytes()
    for extra in ([], [ACCEPT]):
        assert IK.main(args + extra) == 1
        assert "置き直され" in capsys.readouterr().out and (root / IK.FILES["inq"]).read_bytes() == before


def test_基準の無い案は書かない(tmp_path, capsys):
    root, plan, args = _planned_book(tmp_path)
    data = json.loads(plan.read_text(encoding="utf-8"))
    data.pop("base", None)
    plan.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    before = (root / IK.FILES["inq"]).read_bytes()
    assert IK.main(args) == 1
    assert ACCEPT in capsys.readouterr().out and (root / IK.FILES["inq"]).read_bytes() == before


def test_指定を付けても_案の番号がもう使われていれば書かない(tmp_path, capsys):
    root = _root(tmp_path)
    (root / IK.INCOMING / "minutes").mkdir(parents=True)
    (root / IK.INCOMING / "minutes/m.md").write_text("# 定例\n\n- 日時: 2027-02-05\n\n## 決定事項\n\n- ログインは社内の認証を使う\n", encoding="utf-8")
    assert IK.main(["--root", str(root), "--today", "2027-02-06"]) == 0
    dec = root / IK.FILES["dec"]
    dec.write_text(dec.read_text(encoding="utf-8") + "  - {id: DC-002, decision: 別の決定}\n", encoding="utf-8")
    before = dec.read_bytes()
    args = ["--root", str(root), "--apply", "--plan", str(root / IK.PLAN_DIR / "plan.json"), "--no-render", ACCEPT]
    assert IK.main(args) == 1
    assert "DC-002" in capsys.readouterr().out and dec.read_bytes() == before


@pytest.mark.parametrize("flag", ["--accept-changed", "--appl"])
def test_指定の省略形は受けない(tmp_path, flag):
    with pytest.raises(SystemExit):
        IK.main(["--root", str(_root(tmp_path)), flag])


def test_読んでから書くまでの間に保存が入れば_消さずに止める(tmp_path, capsys, monkeypatch):
    root, _, args = _planned_book(tmp_path)
    inq, set_fields = root / IK.FILES["inq"], IK.set_fields

    def late(*a):
        got = set_fields(*a)
        inq.write_text(inq.read_text(encoding="utf-8") + "# ほかの人の保存\n", encoding="utf-8")
        return got

    monkeypatch.setattr(IK, "set_fields", late)
    assert IK.main(args + [ACCEPT]) == 1
    text = inq.read_text(encoding="utf-8")
    assert "# ほかの人の保存" in text and "案のとおりでよい" not in text
    assert "書く直前に変わった" in capsys.readouterr().out


def test_関係ない候補に化けたキーが残っていれば_何も書く前に止まる(tmp_path, capsys):
    """問合せ一覧への取り込みは最後に走る。そこで初めて止まると、回答・決定・課題・入力の整理だけが書かれた状態で残る。"""
    root = _root(tmp_path)
    other = root / IK.INQ.CAND_DIR / "other.yaml"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("items:\n  - {id: C-XX-01, question: 数えるか, examples: {false: 数えない}}\n", encoding="utf-8")
    _book(root, {"INQ-001": "案のとおり。再設定の画面を用意する。解除は営業所にも任せられますか？"}, extra_row="退職した人のアカウントを止める手段はありますか？")
    (root / IK.INCOMING / "minutes").mkdir(parents=True, exist_ok=True)
    (root / IK.INCOMING / "minutes/2027-02-05_要件定義の定例.md").write_text(MINUTES, encoding="utf-8")

    def docs():
        return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in root.glob("docs/**/*.yaml")}

    def waiting():
        return sorted(p.name for p in (root / IK.INCOMING).rglob("*") if p.is_file() and IK.DONE not in p.parts)
    before, boxes = docs(), waiting()
    assert IK.main(["--root", str(root), "--apply", "--no-render"]) != 0
    out = capsys.readouterr()
    assert "other.yaml" in out.out + out.err and "Y7" in out.out + out.err
    assert docs() == before and set(boxes) <= set(waiting())   # 置いたものも受け口に残る
    # Y7 の行を直せば、同じ取り込みが最後まで通り、候補も一覧に入る
    other.write_text(other.read_text(encoding="utf-8").replace("false:", "no:"), encoding="utf-8")
    assert IK.main(["--root", str(root), "--apply", "--no-render"]) == 0
    rows = [str(x.get("question")) for x in yaml.safe_load((root / IK.FILES["inq"]).read_text(encoding="utf-8"))["items"]]
    assert "数えるか" in rows and any("退職した人" in q for q in rows) and len(rows) == len(set(rows))
    assert not list((root / IK.INQ.CAND_DIR).glob("*.yaml"))
