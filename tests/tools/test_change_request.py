"""シナリオ: 追加開発（変更の要求）1 件が、起票から反映した版までたどれ、承認していない変更は仕様に入らない。

人がするのは中身を決めることと承認だけ。変更の中身は 1 件 1 ファイル（docs/00-project/changes/CR-NNN.yaml）、費用・日程・承認は台帳だけに書く。
"""
import change_file as CF
import change_log as CL
import spec_check
from anchor_case import freeze
from change_case import ADDED, CR, LEDGER, NEW, OLD, approved, case, commit, dump, fixed, read, reflect, reviewed, sign
from openpyxl import load_workbook
from test_change_log import DOC

NEW_CODES = ("CH9", "CH10", "CH11", "CH12", "CH13")


def found(root, release=None):
    """追加開発の検査の番号（spec_check の出力から）。"""
    return sorted({i["code"].split(".")[0] for i in spec_check.run(root, release, False).items
                   if i["code"].split(".")[0] in NEW_CODES and i["level"] != "info"})


def test_シナリオ_起票から反映した版まで_1_つの番号でたどれる(tmp_path):
    root = case(tmp_path, file=False)

    # 起票: 今の文が「前」に入った雛形ができる。後の文は人が書く
    CF.draft(root, "CR-001", ["FN-001:rules:2", "FN-005:rules"])
    got = read(root, CR)
    assert got["changes"][0] == {"at": "FN-001", "field": "rules", "before": OLD, "after": ""} and got["base"]
    assert "before" not in got["changes"][1]   # 決まりの無い機能は、足す形
    got["changes"][0]["after"], got["changes"][1]["after"] = NEW, ADDED
    got["principles"] = [{"at": "FN-001", "number": 1, "effect": "守る", "how": "単価の残し方は変えない"}]
    got["acceptance"] = [{"for": ["FN-005"], "given": "受注が確定している", "when": "名前を変える", "then": "前の名前で出る"}]
    dump(root, CR, got)
    assert found(root) == [] and found(root, "spec") == []
    commit(root, "変更の案", main=True)

    # 承認の前に原本を直すと止まる
    reflect(root)
    assert found(root) == ["CH11"]
    commit(root, "先に直した")

    # 双方の承認を記録する（人が起動する）。main に入るまでは、まだ止まる
    sign(root)
    assert CL.settled(root, CL.load(root))[0]["decision"] == ""
    sign(root, "発注元", "発注元の PM", "2027-01-09")
    row = CL.settled(root, CL.load(root))[0]
    assert (row["decision"], row["approved_client_by"], str(row["approved_client_on"])) == ("承認", "発注元の PM", "2027-01-09")
    assert found(root) == ["CH11"]
    commit(root, "承認の記録", main=True)
    assert found(root) == [] and found(root, "spec") == ["CH12"]      # 影響の確かめが、まだ済んでいない
    reviewed(root)
    assert found(root, "spec") == []

    # 凍結して、反映した版を書く
    freeze(root, "spec/v2")
    fixed(root)
    assert found(root) == [] and found(root, "spec") == []

    # 番号 1 つから全部をたどれる
    text = CF.show(root, "CR-001")
    for word in ("商品名をマスタで直すと", OLD, NEW, ADDED, "画面: 受注登録", "発注元の PM", "2027-01-09", "spec/v2"):
        assert word in text, word

    # 承認の後に中身を変えると止まる
    got = read(root, CR)
    got["changes"][1]["after"] += "。メーカー名も残す"
    dump(root, CR, got)
    assert "CH13" in found(root)


def test_シナリオ_承認したのに反映していなければ凍結で止まる(tmp_path):
    root = case(tmp_path)
    approved(root)
    assert found(root) == []   # 直している途中の PR では知らせない
    assert found(root, "spec") == ["CH12"]
    reflect(root, only=1)
    assert found(root, "spec") == ["CH12"]
    reflect(root)
    reviewed(root)
    assert found(root, "spec") == []


def test_シナリオ_台帳の本に_1_件_1_枚で中身が出る(tmp_path):
    root = case(tmp_path)
    out = tmp_path / "cr.xlsx"
    assert CL.build({"changes": read(root, LEDGER)}, DOC, out, "2027-01-05", "0.1", "試し", root=root) == []
    ws = load_workbook(out)["4-1.CR-001 の中身"]
    labels = [str(c.value).replace("\n", "") for c in ws["A"] if c.value]
    labels = list(dict.fromkeys(labels))   # 項目の名前は全部の行に、件名は頁の頭ごとに書く。1 つずつに減らして比べる
    assert labels[0] == "4-1. CR-001 の中身" and labels[2] == "CR-001 確定した受注の商品名を残す"
    assert labels[3:] == ["なぜ変えるか", "基準にした版", "決めてほしいこと", "機能の決まりの前と後", "残す値と今の値", "守る原則（受注登録）",
                          "影響する所", "受け入れの条件", "費用・日程・承認"]


def test_シナリオ_変えた原則に_いつからと由来が出る(tmp_path):
    from test_anchor_sheet import blocks, book, sheet
    body = {"principles": [{"at": "FN-001", "number": 2, "effect": "変える", "how": "同じ注文の見分け方を足す"}],
            "changes": [{"at": "FN-001", "field": "principles", "before": "同じ注文を 2 件にしない。", "after": "同じ注文を 2 件にしない。電話の注文は受付番号で見分ける。"}]}
    root = case(tmp_path, body=body)
    before = dict(blocks(sheet(book(root)))[0][1])["守る原則"]
    approved(root)
    reflect(root)
    freeze(root, "spec/v2")
    fixed(root)
    after = dict(blocks(sheet(book(root)))[0][1])["守る原則"]
    assert after[2][2].split("\n")[-1] == "第 2 版から（CR-001 で変更）"
    after[2][2] = "\n".join(after[2][2].split("\n")[:-1])
    assert "受付番号" in after[2][1] and after[2][1] != before[2][1]
    after[2][1] = before[2][1]
    assert after == before   # 変わっていない原則と、ほかの欄は同じ


def test_シナリオ_台帳も変更のファイルも無い案件では_検査も出力も増えない(tmp_path, monkeypatch):
    root = case(tmp_path, ledger=False, file=False)
    now = [spec_check.run(root, r, False).items for r in (None, "req", "spec")]
    monkeypatch.setattr(spec_check, "check_changes", lambda *a: None)
    assert now == [spec_check.run(root, r, False).items for r in (None, "req", "spec")]
    assert CL.build({}, DOC, tmp_path / "x.xlsx", root=root) and not (tmp_path / "x.xlsx").exists()
