"""変更のファイル（docs/00-project/changes/CR-NNN.yaml。tools/change_file.py）の読み書きと検査（CH9〜CH13）。両向きに見る: 誤りでは知らせ、正しい物では知らせない。"""
import datetime as dt
import pathlib

import change_file as CF
import change_log as CL
import impact
import pytest
from anchor_case import FR, freeze
from change_case import (ADDED, BODY, CR, LEDGER, NEW, OLD, ROW, approved, case, commit, dump, file_of, fixed, keep_name, on_github, put, read, reflect,
                         reviewed, second, set_row, sign)


def codes(root, release=None):
    return sorted({c for _, c, _, _ in CF.check(root, release)})


def msgs(root, release=None):
    return " ".join(m for *_, m in CF.check(root, release))


def fr(root, fid):
    doc = read(root, FR)
    return doc, next(r for r in doc["items"] if r["id"] == fid)


# ---- 前と後の当て方（2 つの版の差を導くときも同じ形: at・field・before・after）
@pytest.mark.parametrize("change, texts, want", [
    ({"before": "a", "after": "b"}, ["a", "c"], "前"),
    ({"before": "a", "after": "b"}, ["b", "c"], "後"),
    ({"before": "a", "after": "b"}, ["c"], "どちらも無い"),
    ({"before": "a", "after": "b"}, ["a", "b"], "両方ある"),
    ({"before": "a", "after": "b"}, ["a", "a"], "前が 2 つ以上"),
    ({"after": "b"}, ["a"], "前"),
    ({"after": "b"}, ["a", "b"], "後"),
    ({"before": "a"}, ["a"], "前"),
    ({"before": "a"}, ["c"], "後"),
    ({"before": "a  の\n文", "after": "b"}, ["a の 文"], "前"),   # 折り返しと空白の違いは見ない
])
def test_足す_変える_消すの状態は_前と後の文の有り無しで決まる(change, texts, want):
    assert CF.state(change, texts) == want


def test_欄の文は_文の並び_文_番号つきの行のどれからも取れる():
    assert CF.texts({"rules": ["a", "b"]}, "rules") == ["a", "b"]
    assert CF.texts({"description": "a"}, "description") == ["a"]
    assert CF.texts({"principles": [{"number": 1, "text": "a"}]}, "principles") == ["a"]
    assert CF.texts({}, "rules") == []


# ---- 雛形
def test_雛形は今の文を前に入れ_ある文書は上書きしない(tmp_path):
    root = case(tmp_path, file=False)
    CF.draft(root, "CR-001", ["FN-001:rules", "新規:定期の注文"])
    got = read(root, CR)
    assert [c.get("before") for c in got["changes"]] == ["単価は契約の単価を当てる。手で書き換えない", OLD, None]
    assert got["changes"][2] == {"at": "新規", "name": "定期の注文", "field": "rules", "after": ""}
    assert CF.KEYS[0] == "id" and set(got) <= set(CF.KEYS)
    assert "CH10.書きかけ" in codes(root)
    with pytest.raises(ValueError, match="もうある"):
        CF.draft(root, "CR-001", ["FN-001:rules"])


@pytest.mark.parametrize("cid, at, word", [("CR-009", "FN-001:rules", "台帳に"), ("CR-001", "FN-999:rules", "FN-999"),
                                           ("CR-001", "FN-001:nothing", "nothing"), ("CR-001", "FN-001:rules:9", "9")])
def test_雛形は_台帳に無い番号と_無い機能_欄_行を断る(tmp_path, cid, at, word):
    root = case(tmp_path, file=False)
    with pytest.raises(ValueError, match=word):
        CF.draft(root, cid, [at])
    assert not (root / CR).exists()


# ---- CH9 片方だけ
def test_CH9_台帳とファイルの片方だけを知らせる(tmp_path):
    assert codes(case(tmp_path / "a")) == []
    assert codes(case(tmp_path / "b", ledger=False)) == ["CH9"]
    need = {"impact": {**ROW["impact"], "requirements": ["FN-001"]}}
    assert codes(case(tmp_path / "c", row=need, file=False)) == ["CH9"]
    assert codes(case(tmp_path / "d", file=False)) == []                                   # 影響する要件をまだ調べていない
    hand = {"approved_vendor_by": "a", "approved_vendor_on": "2027-01-08", "approved_client_by": "b", "approved_client_on": "2027-01-09"}
    assert codes(case(tmp_path / "e", row={**need, "decision": "却下"}, file=False, main=True)) == []
    assert codes(case(tmp_path / "f", row={**need, **hand, "decision": "承認", "fixed_version": "1.1"}, file=False, main=True)) == []   # 前の形の記録


def test_CH9_原則を変えるのに台帳に無ければ_承認が要ると伝える(tmp_path):
    root = case(tmp_path, ledger=False, body={"principles": [{"at": "FN-001", "number": 1, "effect": "やめる", "how": "x"}]})
    assert "原則を変える" in msgs(root)


def test_CH9_名前と中の番号が違えば知らせる(tmp_path):
    assert "CH9" in codes(case(tmp_path, body={"id": "CR-002"}))


# ---- CH10 指す先
@pytest.mark.parametrize("body, word", [
    ({"changes": [{"at": "FN-999", "field": "rules", "after": "x"}]}, "FN-999"),
    ({"changes": [{"at": "FN-001", "field": "kisoku", "after": "x"}]}, "kisoku"),
    ({"changes": [{"at": "FN-001", "field": "rules", "before": "無い文", "after": "x"}]}, "前の文"),
    ({"changes": [{"at": "FN-001", "field": "rules"}]}, "前も後も"),
    ({"changes": "文"}, "書き方"),
    ({"principles": [{"at": "FN-001", "number": 9, "effect": "守る", "how": "x"}]}, "原則 9"),
    ({"principles": [{"at": "FN-001", "number": 1, "effect": "見る", "how": "x"}]}, "見る"),
    ({"master_values": [{"at": "EN-999", "fk": "商品", "keep": ["商品名"], "into": ["商品名"], "when": "w", "reason": "r"}]}, "EN-999"),
    ({"master_values": [{"at": "EN-001", "fk": "商品", "keep": ["色"], "into": ["色"], "when": "w", "reason": "r"}]}, "色"),
    ({"acceptance": [{"for": ["FN-998"], "given": "g", "when": "w", "then": "t"}]}, "FN-998"),
    ({"unchanged": [{"at": ["SC-99"], "reason": "r"}]}, "SC-99"),
    ({"cost": 100}, "cost"),
])
def test_CH10_実在しない先と_合わない前の文と_決めていない項目を止める(tmp_path, body, word):
    res = CF.check(case(tmp_path, body=body), None)
    assert [(lv, c) for lv, c, _, _ in res] == [("error", "CH10")] and word in res[0][3], res


def test_CH10_足す原則の番号と_新しい機能は_まだ無くてよい(tmp_path):
    body = {"principles": [{"at": "FN-001", "number": 3, "effect": "足す", "how": "x"}],
            "changes": [{"at": "新規", "name": "定期の注文", "field": "rules", "after": "月の初めに注文を作る"},
                        {"at": "FN-001", "field": "principles", "after": "定期の注文は、担当が見てから確定する。"}]}
    assert codes(case(tmp_path, body=body)) == []


def test_CH10_読めないファイルは止め_ほかの検査は続ける(tmp_path):
    root = case(tmp_path)
    (root / "docs/00-project/changes/CR-002.yaml").write_text("id: [", encoding="utf-8")
    assert "CR-002" in msgs(root) and "CH10" in codes(root)


def test_CH10_先に入った変更で前の文が変われば_後の変更は止まる(tmp_path):
    root = case(tmp_path)
    dump(root, "docs/00-project/changes/CR-002.yaml", {"id": "CR-002", "base": "x", "changes": [
        {"at": "FN-001", "field": "rules", "before": OLD, "after": "別の文"}], "acceptance": BODY["acceptance"]})
    doc = read(root, LEDGER)
    doc["items"].append({**ROW, "id": "CR-002"})
    dump(root, LEDGER, doc)
    assert codes(root) == ["CH10.重なり"]      # 起票の時は、止めずに知らせる
    approved(root)
    reflect(root)
    res = [x for x in CF.check(root, None) if x[0] != "info"]
    assert [(c, w) for _, c, w, _ in res] == [("CH10", "docs/00-project/changes/CR-002.yaml")]


# ---- CH11 承認の前の反映
def test_CH11_承認が_main_に無ければ止め_入れば止めない(tmp_path):
    root = case(tmp_path, main=True)
    reflect(root, only=1)
    assert codes(root) == ["CH11"]
    approved(root, main=False)
    assert codes(root) == ["CH11"]
    commit(root, main=True)
    assert codes(root) == []


def test_CH11_新しい機能は_名前で見つける(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "新規", "name": "定期の注文", "field": "rules", "after": "月の初めに注文を作る"}]})
    doc = read(root, FR)
    doc["items"].append({"id": "FN-020", "name": "定期の注文", "rules": ["月の初めに注文を作る"]})
    dump(root, FR, doc)
    assert codes(root) == ["CH11"]


def test_CH11_却下した変更を反映しても止める(tmp_path):
    root = case(tmp_path, main=True)
    sign(root, "発注元", "発注元の PM", "2027-01-09", verdict="却下")
    commit(root, main=True)
    assert codes(root) == []
    reflect(root)
    assert codes(root) == ["CH11"]


# ---- CH12 承認したのに反映していない
def test_CH12_反映した版を書いたのに_その版の原本に無ければ止める(tmp_path):
    root = case(tmp_path, body={"master_values": []})
    approved(root)
    freeze(root, "spec/v2")   # 反映せずに凍結した
    fixed(root)
    assert codes(root) == ["CH12"]
    reflect(root)
    assert codes(root) == ["CH12"]   # 作業ツリーでなく、書いた版の原本を見る


def test_CH12_反映した版の後に_文を別の物に替えても止めず_知らせるだけにする(tmp_path):
    root = case(tmp_path, body={"master_values": []})
    approved(root)
    reflect(root)
    reviewed(root)
    freeze(root, "spec/v2")
    fixed(root)
    doc, row = fr(root, "FN-001")
    row["rules"] = ["まったく別の文"]
    dump(root, FR, doc)
    assert codes(root, "spec") == ["CH12.凍結の後"] and "error" not in {lv for lv, *_ in CF.check(root, "spec")}


def test_CH12_版と読めない文は_反映していてもいなくても止め_書き方を言う(tmp_path):
    root = case(tmp_path, body={"master_values": []})
    approved(root)
    fixed(root, "要件定義書 1.1")
    assert codes(root) == ["CH12"]
    reflect(root)
    assert codes(root) == ["CH12"] and "読めない" in msgs(root)


# ---- CH13 承認の後の書き換え
def test_CH13_承認の後に中身が変われば止め_書き方だけの直しは止めない(tmp_path):
    root = case(tmp_path)
    approved(root)
    p = root / CR
    p.write_text("# 注記\n" + p.read_text(encoding="utf-8"), encoding="utf-8")
    assert codes(root) == []
    dump(root, CR, {**read(root, CR), "acceptance": []})
    assert codes(root) == ["CH13"]


def test_CH13_画面を通さずに書いた承認は_指紋が無いと知らせる(tmp_path):
    row = {"decision": "承認", "approved_vendor_by": "a", "approved_vendor_on": "2027-01-08", "approved_client_by": "b", "approved_client_on": "2027-01-09"}
    root = case(tmp_path, row=row)
    assert codes(root) == ["CH13.記録"]
    reflect(root)
    commit(root, main=True)      # main に入っても、指紋の無い承認は承認とみなさない
    assert codes(root) == ["CH11", "CH13.記録"]


# ---- 承認の記録
def test_承認は_誤りの残る変更と_知らない側_日付でない日_二重の承認を断る(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "FN-999", "field": "rules", "after": "x"}]})
    with pytest.raises(ValueError, match="FN-999"):
        sign(root)
    root = case(tmp_path / "b")
    for side, by, on in (("客先", "PM", "2027-01-08"), ("受託側", " ", "2027-01-08"), ("受託側", "PM", "きのう")):
        with pytest.raises(ValueError):
            sign(root, side, by, on)
    sign(root)
    with pytest.raises(ValueError, match="承認の記録がもうある"):
        sign(root, by="別の人")


def test_承認は_片方の承認の後に中身が変わっていれば断る(tmp_path):
    root = case(tmp_path)
    sign(root)
    dump(root, CR, {**read(root, CR), "acceptance": []})
    with pytest.raises(ValueError, match="変わっている"):
        sign(root, "発注元", "発注元の PM", "2027-01-09")


@pytest.mark.parametrize("row, body, word", [
    ({"impact": {**ROW["impact"], "schedule_effect": ""}}, {}, "日程の影響"),
    ({"impact": {**ROW["impact"], "cost_effect": ""}}, {}, "費用の影響"),
    ({"impact": {**ROW["impact"], "cost_effect": "有"}}, {}, "費用の額"),
    ({"contract": ""}, {}, "契約の扱い"),
    ({"contract_change": ""}, {}, "契約の変更"),
    ({"baseline": ""}, {}, "基準にした版"),
    ({"decision": "保留"}, {}, "保留"),
    ({}, {"questions": [{"ask": "移行はどうするか", "propose": "x", "stops": "y"}]}, "移行はどうするか"),
    ({}, {"changes": [{"at": "FN-005", "field": "rules", "after": ""}]}, "まだ空"),
])
def test_承認は_そろっていない変更を断る(tmp_path, row, body, word):
    with pytest.raises(ValueError, match=word):
        sign(case(tmp_path, row=row, body=body))


@pytest.mark.parametrize("on, word", [("2027-01-04", "起票"), ("2027-03-02", "先の日")])
def test_承認の日は_起票の日から今日まで(tmp_path, on, word):
    with pytest.raises(ValueError, match=word):
        sign(case(tmp_path), on=on)
    assert sign(case(tmp_path / "b"), on="2027-03-01")


def test_双方の承認は_同じ名前では受けない(tmp_path):
    root = case(tmp_path)
    sign(root, by="同じ人")
    with pytest.raises(ValueError, match="同じ名前"):
        sign(root, "発注元", "同じ人", "2027-01-09")


def test_承認の関数は_workflow_の外と_道具の利用者では断る(tmp_path, monkeypatch):
    root = case(tmp_path)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    was = (root / LEDGER).read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="変更の承認"):
        CF.approve(root, "CR-001", "受託側", "PM", "2027-01-08")
    with pytest.raises(ValueError, match="人"):
        sign(root, actor="github-actions[bot]")
    assert (root / LEDGER).read_text(encoding="utf-8") == was


@pytest.mark.parametrize("key, value", [("GITHUB_ACTIONS", ""), ("GITHUB_EVENT_NAME", "push"), ("GITHUB_WORKFLOW", "ci")])
def test_承認の関数は_人の名前があっても_ほかの_workflow_では断る(tmp_path, monkeypatch, key, value):
    root = case(tmp_path)
    with on_github("pm-login"):
        monkeypatch.setenv(key, value)
        with pytest.raises(ValueError, match="ほかの workflow では記録しない"):
            CF.approve(root, "CR-001", "受託側", "開発側の PM", "2027-01-08", today=dt.date(2027, 3, 1))


def test_指紋の無い双方の承認は_台帳の_Excel_でも承認と出さない(tmp_path):
    root = case(tmp_path, row={"decision": "承認", "approved_vendor_by": "a", "approved_vendor_on": "2027-01-08", "approved_client_by": "b",
                               "approved_client_on": "2027-01-09"}, main=True)
    assert CL.settled(root, CL.load(root))[0]["decision"] == ""


def test_承認は_起動した人の名前を残し_費用と日程と契約と判断の欄を書かない(tmp_path):
    root = case(tmp_path)
    was = CL.load(root)[0]
    approved(root)
    now = CL.load(root)[0]
    assert {k for k in now if now[k] != was.get(k)} == {
        "approved_vendor_by", "approved_vendor_on", "approved_vendor_login", "approved_client_by", "approved_client_on", "approved_client_login",
        "approved_file", "approved_commit"}
    assert (now["approved_vendor_login"], now["approved_client_login"]) == ("pm-login", "client-login")


def test_判断は_双方の承認と指紋の一致から導き_手で書いた判断は使わない(tmp_path):
    root = case(tmp_path)
    decided = lambda: CL.settled(root, CL.load(root))[0]   # noqa: E731
    set_row(root, decision="承認", decided_by="だれか")
    assert (decided()["decision"], decided()["decided_by"]) == ("", "")
    set_row(root, decision="保留", decided_by="")
    assert decided()["decision"] == "保留"
    set_row(root, decision="")
    sign(root)
    assert decided()["decision"] == ""
    sign(root, "発注元", "発注元の PM", "2027-01-09")
    assert (decided()["decision"], decided()["decided_by"], decided()["decided_on"]) == ("承認", "発注元の PM", "2027-01-09")
    set_row(root, impact={"cost_amount": 100})           # 指紋が合わなくなれば、承認ではない
    assert decided()["decision"] == ""


def test_却下は_片方の側だけで決まり_双方が承認した後は受けない(tmp_path):
    root = case(tmp_path, row={"contract": ""}, body={"questions": [{"ask": "a"}]})
    sign(root, "発注元", "発注元の PM", "2027-01-09", verdict="却下")   # そろっていなくても、断ることはできる
    row = CL.settled(root, CL.load(root))[0]
    assert (row["decision"], row["decided_by"], row["rejected_side"]) == ("却下", "発注元の PM", "発注元")
    with pytest.raises(ValueError, match="却下"):
        sign(root)
    root = case(tmp_path / "b")
    approved(root)
    with pytest.raises(ValueError, match="新しい番号"):
        sign(root, "発注元", "発注元の PM", "2027-01-10", verdict="却下")


def test_却下した変更は_前の文が後で変わっても鳴らない(tmp_path):
    root = case(tmp_path, body={"master_values": [], "principles": [{"at": "FN-001", "number": 1, "effect": "守る", "how": "x"}]}, main=True)
    sign(root, "発注元", "発注元の PM", "2027-01-09", verdict="却下")
    commit(root, main=True)
    doc, row = fr(root, "FN-001")
    row["rules"][row["rules"].index(OLD)] = "別の決まりにした"
    row["principles"] = [p for p in row["principles"] if p["number"] != 1]      # 指す先の原則も、後で無くなった
    dump(root, FR, doc)
    assert codes(root) == codes(root, "spec") == ["CH14"]        # 却下した件は鳴らない。記録なしで原則を消したことだけを知らせる
    assert "CR-001" not in msgs(root)


def test_要件が変わらない件は_中身のファイルが無くても承認を記録できる(tmp_path):
    root = case(tmp_path, file=False, main=True)
    approved(root)
    assert CL.settled(root, CL.load(root))[0]["decision"] == "承認" and codes(root, "spec") == []
    set_row(root, impact={"cost_amount": 100, "cost_effect": "有"})
    assert codes(root) == ["CH13"]
    need = {"impact": {**ROW["impact"], "requirements": ["FN-001"]}}
    with pytest.raises(ValueError, match="中身のファイル"):
        sign(case(tmp_path / "b", row=need, file=False))


# ---- main が正: 前の形に見せる・枝が古いだけ
def test_中身のファイルがあった件を_前の形の記録に見せることはできない(tmp_path):
    hand = {"decision": "承認", "approved_vendor_by": "a", "approved_vendor_on": "2027-01-08", "approved_client_by": "b", "approved_client_on": "2027-01-09"}
    root = case(tmp_path, main=True)
    (root / CR).unlink()
    set_row(root, **hand)
    reflect_from = BODY["changes"]
    doc, row = fr(root, "FN-001")
    row["rules"][row["rules"].index(OLD)] = reflect_from[1]["after"]
    dump(root, FR, doc)
    assert {"CH11", "CH13"} <= set(codes(root)) and {lv for lv, c, *_ in CF.check(root) if c in ("CH11", "CH13")} == {"error"}
    root = case(tmp_path / "b", main=True)
    approved(root)
    (root / CR).unlink()
    set_row(root, approved_file="", approved_commit="")
    assert "CH13" in codes(root)
    root = case(tmp_path / "c", file=False, main=True)     # 中身の無い新しい件に、手で承認を書いても、前の形の記録にはならない
    set_row(root, **hand)
    assert codes(root) == ["CH13.記録"] and CL.settled(root, CL.load(root))[0]["id"] == "CR-001"


def test_main_が先に進んだだけの枝では鳴らない(tmp_path):
    from anchor_case import git
    root = case(tmp_path, main=True)
    git(root, "branch", "old")
    approved(root)
    git(root, "switch", "-q", "old")                       # 承認の前に切った枝。台帳は触っていない
    assert codes(root) == [] and codes(root, "spec") == ["CH12"]
    set_row(root, impact={"cost_effect": "有", "cost_amount": 1})
    assert codes(root) == ["CH13"]


# ---- 守る原則
@pytest.mark.parametrize("effect, change, word", [
    ("変える", None, "前と後"), ("足す", None, "後の文"), ("やめる", None, "前の文"),
    ("変える", {"after": "x"}, "前と後"), ("足す", {"before": "同じ注文を 2 件にしない。", "after": "x"}, "後の文"),
    ("変える", {"before": "単価は登録のときにシステムが当てる。営業事務は単価を書き換えない。", "after": "x"}, "前と後"),   # 別の番号の原則の文
    ("守る", {"before": "同じ注文を 2 件にしない。", "after": "x"}, "原則との関わり"),
])
def test_CH10_原則を変える_足す_やめるには_前と後の文が要る(tmp_path, effect, change, word):
    body = {"principles": [{"at": "FN-001", "number": 9 if effect == "足す" else 2, "effect": effect, "how": "x"}],
            "changes": [BODY["changes"][0]] + ([{"at": "FN-001", "field": "principles", **change}] if change else [])}
    res = [m for lv, c, _, m in CF.check(case(tmp_path, body=body)) if (lv, c) == ("error", "CH10")]
    assert res and word in res[0], res


def test_雛形は_原則を指すと_原則との関わりの行も入れる(tmp_path):
    root = case(tmp_path, file=False)
    CF.draft(root, "CR-001", ["FN-001:principles:2", "FN-001:principles:+"])
    got = read(root, CR)
    assert got["changes"][0]["before"] == "同じ注文を 2 件にしない。"
    assert [(p["at"], p["number"], p["effect"]) for p in got["principles"]] == [("FN-001", 2, "変える"), ("FN-001", 3, "足す")]


# ---- 凍結: 影響の確かめ・残った古い値・入れる版・残す項目
LINES = {"changes": [{"at": "FN-005", "field": "rules", "before": "明細は 99 行までとする", "after": "明細は 50 行までとする"}], "principles": [],
         "master_values": [], "unchanged": []}


def lines(tmp):
    """「明細は 99 行まで」を 50 行に変える件。同じ値が、画面・データ・結合テスト・シナリオにもある。"""
    from change_case import commit as put
    root = case(tmp, body=LINES)
    doc, row = fr(root, "FN-005")
    row["rules"] = ["明細は 99 行までとする"]
    dump(root, FR, doc)
    for rel, a, b in (("specs/design/main/screens/SC-07.yaml", "id: SC-07\n", "id: SC-07\nnote_text: 明細は 99 行まで\n"),
                      ("specs/design/main/entities/EN-001.yaml", "{name: 受注番号,", "{name: 明細番号, column: line_no, type: int, rule: 1 から 99行まで}\n  - {name: 受注番号,")):
        p = root / rel
        t = p.read_text(encoding="utf-8")
        assert a in t
        p.write_text(t.replace(a, b, 1), encoding="utf-8")
    dump(root, "docs/02-design/06-tests/integration-tests.yaml", {"items": [{"id": "IT-001", "name": "明細の上限", "steps": ["99 行の受注を登録する"]}]})
    put(root, main=True)
    return root


def test_CH12_反映した後に影響の確かめの記録が無ければ_凍結で止める(tmp_path):
    root = lines(tmp_path)
    approved(root)
    with pytest.raises(ValueError, match="反映していない"):
        reviewed(root)
    reflect(root)
    assert "影響の確かめ" in msgs(root, "spec") and [c for lv, c, *_ in CF.check(root, "spec") if lv == "error"] == ["CH12"]
    assert not [c for lv, c, *_ in CF.check(root) if lv != "info"]      # 直している途中の依頼では止めない
    reviewed(root)
    assert not [c for lv, c, *_ in CF.check(root, "spec") if lv != "info"]
    p = root / impact.REVIEWS
    p.write_text(p.read_text(encoding="utf-8").replace(CL.load(root)[0]["approved_file"], "0" * 12), encoding="utf-8")
    assert [c for lv, c, *_ in CF.check(root, "spec") if lv == "error"] == ["CH12"]      # 別の中身を確かめた記録では通さない


def test_凍結していない版を_反映した版に先に書いても_凍結の検査は飛ばせない(tmp_path):
    root = lines(tmp_path)
    approved(root)
    reflect(root)
    fixed(root, "spec/v9")
    assert "影響の確かめ" in msgs(root, "spec")
    root = case(tmp_path / "b", body={"changes": [BODY["changes"][0]], "master_values": []}, main=True)
    approved(root)
    fixed(root, "spec/v9")                 # 足すだけの変更を、入れずに版だけ書く
    assert [c for lv, c, *_ in CF.check(root, "spec") if lv == "error"] == ["CH12"]


def test_CH10_残す値にマスタの名前が無ければ止める(tmp_path):
    assert "マスタ（fk）" in msgs(case(tmp_path, body={"master_values": [{"at": "EN-001", "keep": ["商品名"], "into": ["商品名"]}]}))


def test_影響の確かめの記録は_影響の道具が記録を書き直しても残る(tmp_path):
    root = lines(tmp_path)
    approved(root)
    reflect(root)
    reviewed(root)
    impact.run_stage(root, "設計", "spec/v1", None, record=True)
    assert impact._ledger(root)["changes"][0]["id"] == "CR-001"


def test_影響の確かめは_要確認の組が残っていれば記録しない(tmp_path):
    root = case(tmp_path, body={**LINES, "changes": [BODY["changes"][1]]}, main=True)
    approved(root)
    reflect(root)
    res = impact.run_stage(root, "設計", "spec/v1", None, record=True)
    assert res["pairs"]
    with pytest.raises(ValueError, match="要確認"):
        reviewed(root)
    for p in res["pairs"]:
        impact.confirm(root, p["id"], "担当", "直さなくてよい")
    assert reviewed(root)["by"] == "設計の担当"


def test_前の文の古い値が残る所を_止めずに一覧で知らせる(tmp_path):
    root = lines(tmp_path)
    approved(root)
    reflect(root)
    got = [(lv, m) for lv, c, _, m in CF.check(root) if c == "CH12.残り"]
    assert [lv for lv, _ in got] == ["info"]
    for word in ("99 行", "SC-07", "EN-001", "IT-001"):
        assert word in got[0][1], got
    assert "FN-005" not in got[0][1]


def test_客先に見せる影響にも_前の値が残る所と_出し切れない種類を出す(tmp_path):
    root = lines(tmp_path)
    got = {(k, n) for k, names, _ in CF.effects(root, read(root, CR)) for n in names}
    assert {("画面", "注文履歴"), ("データ", "受注明細"), ("結合テスト", "明細の上限")} <= got
    kind, names, what = CF.effects(root, read(root, CR))[-1]
    assert kind == "ほかに確かめる所" and "設計で確かめ" in what and "API" in names[0]


def test_承認の後の影響は_承認した時点の原本から出し_反映しても変わらない(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    doc, row = read(root, CR), CL.load(root)[0]
    was = CF.effects(root, doc, CF.source_of(root, row))
    p = root / "specs/design/main/screens/SC-07.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("商品.商品名", "受注明細.商品名"), encoding="utf-8")
    assert CF.effects(root, doc) != was == CF.effects(root, doc, CF.source_of(root, row))


@pytest.mark.parametrize("target, stop", [("", True), ("spec/v2", True), ("spec/v3", False)])
def test_入れる版が先の変更は_その前の凍結を止めない(tmp_path, target, stop):
    root = case(tmp_path, row={"target_version": target}, main=True)
    approved(root)
    got = CF.check(root, "spec", "spec/v2")
    assert ("error" in {lv for lv, *_ in got}) is stop and (stop or [(lv, c) for lv, c, *_ in got] == [("info", "CH12.後の版")])
    assert "error" in {lv for lv, *_ in CF.check(root, "spec", "spec/v3")}
    assert CF.unreflected(root)[1] == ([] if target else ["CR-001"])      # フェーズの締めは、凍結した最新の版（第 1 版）で見る


def test_入れる版は_承認の後でも延ばせて_読めない書き方は知らせる(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    set_row(root, target_version="spec/v4")
    assert codes(root) == []
    set_row(root, target_version="来月")
    assert codes(root) == ["CH12.後の版"] and "読めない" in msgs(root)


def test_書きかけと_中身の無い件は_凍結を止めない(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "FN-005", "field": "rules", "after": ""}]})
    assert codes(root) == ["CH10.書きかけ"] and {lv for lv, *_ in CF.check(root)} == {"warn"}
    assert {lv for lv, *_ in CF.check(root, "spec")} == {"info"}
    need = {"impact": {**ROW["impact"], "requirements": ["FN-001"]}}
    assert {lv for lv, *_ in CF.check(case(tmp_path / "b", row=need, file=False), "spec")} == {"info"}


def test_受け入れの条件が空なら知らせ_承認は断らない(tmp_path):
    root = case(tmp_path, body={"acceptance": []})
    assert codes(root) == ["CH10.受け入れ"]
    assert sign(root)


def test_CH12_残す項目が_残す先のデータに無ければ止める(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    reflect(root, keep=False)
    with pytest.raises(ValueError, match="商品名"):
        reviewed(root)
    assert "受注明細" in msgs(root, "spec")
    keep_name(root)
    reviewed(root)
    assert codes(root, "spec") == []


def test_CH11_残す項目を_承認の前にデータへ足しても止める(tmp_path):
    root = case(tmp_path, main=True)
    keep_name(root)
    assert codes(root) == ["CH11"]


def test_CH11_新しい機能は_少し違う名前で入れても見つける(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "新規", "name": "定期の注文", "field": "rules", "after": "月の初めに注文を作る"}]}, main=True)
    doc = read(root, FR)
    doc["items"].append({"id": "FN-020", "name": "定期注文", "rules": ["月の初めに注文を作る"]})
    dump(root, FR, doc)
    assert codes(root) == ["CH11"] and "FN-020" in msgs(root)


def test_CH11_前からほかの機能にある決まりを写す変更では鳴らない(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "FN-005", "field": "rules", "after": OLD}], "master_values": []}, main=True)
    assert codes(root) == []


def test_CH11_前の文を残したまま後の文を足しても止める(tmp_path):
    root = case(tmp_path, main=True)
    doc, row = fr(root, "FN-001")
    row["rules"].append(NEW)
    dump(root, FR, doc)
    assert [c for lv, c, *_ in CF.check(root)] == ["CH11"]


def test_機能の行ごと消す変更は_反映した後に番号が無くても鳴らない(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "FN-004", "field": "description", "before": "医療機関を登録する"}], "principles": [], "master_values": []}, main=True)
    doc = read(root, FR)
    gone = {**doc, "items": [r for r in doc["items"] if r["id"] != "FN-004"]}
    dump(root, FR, gone)
    assert "error" in {lv for lv, *_ in CF.check(root)}      # 承認の前
    dump(root, FR, doc)
    approved(root)
    dump(root, FR, gone)
    assert codes(root) == [] and not [m for *_, m in CF.check(root, "spec") if "影響の確かめ" not in m]


def test_CH10_の文は_番号の後に空きがある(tmp_path):
    assert "変更 1 が指す" in msgs(case(tmp_path, body={"changes": [{"at": "FN-999", "field": "rules", "after": "x"}]}))
    assert "変更 1 の欄" in msgs(case(tmp_path / "b", body={"changes": [{"at": "FN-001", "field": "kisoku", "after": "x"}]}))


# ---- 影響する所
def test_影響は_残す値を今のマスタから出す所も_番号と別に見つける(tmp_path):
    root = case(tmp_path)
    got = {k: (names, what) for k, names, what in CF.effects(root, read(root, CR))}
    assert got["画面"][0] == ["注文履歴"] and "残した値" in got["画面"][1]
    assert got["帳票"][0] == ["受注の一覧表"]              # 書式の「コードと商品名」からも見つける
    assert got["外部との連携"][0] == ["倉庫への出荷指示"]
    assert got["決まった時刻の処理"][0] == ["受注の締め"]    # 機能の番号から
    assert got["データ"][0] == ["受注明細に 1 項目"]
    assert got["画面（変わらない）"] == (["受注登録"], "確定する前の画面なので、今のマスタの値を出す")
    assert got["テスト"][0] == ["受け入れのシナリオ 3 本", "単体テスト仕様 2 件"]   # 土台のシナリオ 2 本とアウトライン 1 本


def test_影響は_残す値の無い変更では_機能の番号でつながる所だけを出す(tmp_path):
    root = case(tmp_path, body={"master_values": [], "unchanged": []})
    got = {k: names for k, names, _ in CF.effects(root, read(root, CR))}
    assert got["画面"] == ["受注登録"] and "帳票" not in got and "データ" not in got


# ---- 影響の道具は、承認の前の案を仕様として読まない
def test_変更のファイルと台帳は_影響の道具が比べる原本に入らない(tmp_path):
    root = case(tmp_path)
    assert not [p for p in impact.snapshot(root, None) if "changes" in p]


def test_足す_変える_消す_戻す_承認するの並びで_影響の道具が見る変化は原本の変化だけ(tmp_path):
    root = case(tmp_path)
    ids = lambda: [c["id"] for c in impact.run(root, "spec/v1", None)["changed"]]   # noqa: E731
    assert ids() == []
    approved(root)
    assert ids() == []                       # 承認の記録だけでは、原本は変わらない
    reflect(root, only=1)
    assert ids() == ["FN-005"]               # 足す
    reflect(root, only=2)
    assert ids() == ["FN-001", "FN-005"]     # 変える
    doc, row = fr(root, "FN-005")
    row.pop("rules")
    dump(root, FR, doc)
    assert ids() == ["FN-001"]               # 消す
    doc, row = fr(root, "FN-001")
    row["rules"][row["rules"].index(NEW)] = OLD
    dump(root, FR, doc)
    assert ids() == []                       # 戻す
    assert ADDED not in str(read(root, FR))


def test_影響は_シートでは種類ごとにまとめ_たどる口では_1_つずつの内訳を出す(tmp_path):
    body = {"unchanged": [], "master_values": [{"at": "EN-001", "fk": "商品", "keep": ["商品名", "メーカー名"], "into": ["商品名", "メーカー名"], "when": "w", "reason": "r"}]}
    root = case(tmp_path, body=body)
    p = root / "specs/design/main/screens/SC-07.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("商品.商品名", "商品.メーカー名"), encoding="utf-8")
    doc = read(root, CR)
    assert [x for x in CF.effects(root, doc) if x[0] == "画面"] == [("画面", ["受注登録", "注文履歴"], "商品名・商品のメーカー名を、残した値から出す")]
    each = [x for x in CF.effects(root, doc, each=True) if x[0] == "画面"]
    assert each == [("画面", ["受注登録"], "商品名を、残した値から出す"), ("画面", ["注文履歴"], "商品のメーカー名を、残した値から出す")]
    assert "注文履歴 — 商品のメーカー名を" in CF.show(root, "CR-001")
    # 番号でつながるだけの所は、決まりに合わせるかを人が見る
    assert ("決まった時刻の処理", ["受注の締め"], "変更 1 に合わせて変わる可能性がある。設計で確かめ、変わる物を知らせる") in CF.effects(root, doc)


def test_台帳の空の見本に_変更の中身の項目は混ざらない():
    import blank_templates as BT
    root = pathlib.Path(__file__).resolve().parents[2]
    ledger = read(root, "templates/blank/原本/docs/00-project/changes.yaml")
    assert set(ledger) == {"meta", "items"} == set(BT.shapes(root)[("req", "changes")]["data"])


# ---- 同じ文を直す 2 件（起票 → 承認 → 片方を反映、の並び）
def quiet(root):
    """通常も設計の凍結も、知らせるだけの「残り」のほかは何も出ない。"""
    return not {c for r in (None, "spec") for c in codes(root, r)} - {"CH12.残り"}


def clash(root, after="与信の限度を超える受注は保留にする", **body):
    second(root, **{"changes": [{"at": "FN-001", "field": "rules", "before": OLD, "after": after}], "acceptance": BODY["acceptance"], **body})


def test_同じ文を直す_2_件は_起票で知らせ_2_件目の承認を断り_先の件の反映の後に通る(tmp_path):
    root = case(tmp_path, main=True)
    clash(root)
    assert codes(root) == ["CH10.重なり"] and "CR-001" in msgs(root) and "CR-002" in msgs(root)
    assert codes(root, "spec") == ["CH10.重なり"] and not [x for x in CF.check(root, "spec") if x[0] == "error"]
    sign(root)
    commit(root, main=True)
    for side in ("受託側", "発注元"):                 # 先の件は、片方の側の承認だけでも先である
        with pytest.raises(ValueError, match="CR-001.*反映を待.*やめ"):
            sign(root, side, cid="CR-002")
    sign(root, "発注元", "発注元の PM", "2027-01-09")
    commit(root, main=True)
    with pytest.raises(ValueError, match="CR-001.*反映を待.*やめ"):
        sign(root, cid="CR-002")
    reflect(root)
    reviewed(root)
    body = read(root, file_of("CR-002"))             # 反映と一緒に、承認の前の件を今の文に写し直す
    body["changes"][0]["before"] = NEW
    dump(root, file_of("CR-002"), body)
    commit(root, "反映", main=True)
    assert quiet(root)
    approved(root, cid="CR-002")
    assert codes(root) == []
    reflect(root, cid="CR-002")
    reviewed(root, "CR-002")
    assert quiet(root)


def test_先の件をやめれば_2_件目を承認できる(tmp_path):
    root = case(tmp_path, main=True)
    clash(root, withdraws=["CR-001"])
    approved(root)
    assert "CH10.重なり" not in codes(root)           # やめると書いた件とは、重ならない
    approved(root, cid="CR-002")
    reflect(root, cid="CR-002")
    reviewed(root, "CR-002")
    assert quiet(root)


def test_却下した件とは重ならない(tmp_path):
    root = case(tmp_path, main=True)
    clash(root)
    sign(root, verdict="却下")
    commit(root, main=True)
    assert codes(root) == []
    approved(root, cid="CR-002")


@pytest.mark.parametrize("first, other, hit", [
    ({"at": "FN-001", "field": "rules", "before": OLD, "after": "別の文"}, {"at": "FN-001", "field": "rules", "before": OLD}, True),             # 直す件と消す件
    ({"at": "FN-001", "field": "rules", "before": OLD, "after": "別の文"}, {"at": "FN-001", "field": "name", "before": "受注登録"}, True),       # 機能ごと消す件
    ({"at": "FN-001", "field": "rules", "before": OLD, "after": "別の 文"}, {"at": "FN-001", "field": "rules", "before": OLD, "after": "別の\n  文"}, False),   # 同じ直し
    ({"at": "FN-001", "field": "rules", "before": OLD, "after": "別の文"}, {"at": "FN-001", "field": "rules", "after": "明細は 50 行まで"}, False),
    ({"at": "FN-005", "field": "rules", "after": ADDED}, {"at": "FN-005", "field": "rules", "after": "明細は 50 行まで"}, False),
])
def test_重なりは_同じ文を別の文にするか_機能ごと消す組だけ(tmp_path, first, other, hit):
    root = case(tmp_path, body={"changes": [first], "master_values": [], "principles": [], "unchanged": []}, main=True)
    second(root, changes=[other], acceptance=BODY["acceptance"])
    assert ("CH10.重なり" in codes(root)) == hit
    sign(root)
    commit(root, main=True)
    if hit:
        with pytest.raises(ValueError, match="CR-001"):
            sign(root, cid="CR-002")
    else:
        sign(root, cid="CR-002")


def test_承認の記録がある件の_前の文が無いときは_写し直せと言わず_やめる道を示す(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    put(root, "FN-001", "rules", "与信は別の画面で見る", instead_of=OLD)
    text = next(m for _, c, _, m in CF.check(root) if c == "CH10")
    assert "写し直す" not in text and "新しい番号" in text and "withdraws" in text and "元に戻" in text
    root = case(tmp_path / "b", main=True)
    sign(root)
    commit(root, main=True)
    put(root, "FN-001", "rules", "与信は別の画面で見る", instead_of=OLD)
    text = next(m for _, c, _, m in CF.check(root) if c == "CH10")
    assert "写し直す" not in text and "却下" in text


def test_承認した文と少し違う文で反映したら_承認した文のとおりに直せと言う(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    put(root, "FN-001", "rules", NEW + "。", instead_of=OLD)
    text = next(m for _, c, _, m in CF.check(root) if c == "CH10")
    assert "承認した後の文" in text and "withdraws" not in text


def test_1_つの中身で_同じ文を_2_回直す変更は止める(tmp_path):
    two = [{"at": "FN-001", "field": "rules", "before": OLD, "after": x} for x in ("一", "二")]
    root = case(tmp_path, body={"changes": two, "master_values": [], "principles": []}, main=True)
    assert codes(root) == ["CH10"] and "同じ前の文" in msgs(root)


def test_前と後が同じ文の変更は_承認を断り_承認済みでも止め続けない(tmp_path):
    same = {"changes": [{"at": "FN-001", "field": "rules", "before": OLD, "after": OLD}], "master_values": [], "principles": []}
    root = case(tmp_path, body=same, main=True)
    assert codes(root) == ["CH10"] and "前と後が同じ" in msgs(root)
    with pytest.raises(ValueError, match="前と後が同じ"):
        sign(root)
    import change_record as REC
    row = CL.load(root)[0]
    set_row(root, approved_vendor_by="a", approved_vendor_on="2027-01-08", approved_client_by="b", approved_client_on="2027-01-09",
            approved_file=REC.fingerprint(read(root, CR), row), approved_commit="0000000")
    commit(root, "この検査の前に承認した件", main=True)
    assert codes(root) == []


# ---- やめた変更
def drop(root):
    second(root, withdraws=["CR-001"])
    approved(root, cid="CR-002")


@pytest.mark.parametrize("both", [True, False])
def test_やめた変更には_承認も却下も記録できない(tmp_path, both):
    root = case(tmp_path, main=True)
    approved(root) if both else (sign(root), commit(root, main=True))
    drop(root)
    for verdict in ("承認", "却下"):
        with pytest.raises(ValueError, match="CR-002 でやめた"):
            sign(root, "発注元", "発注元の PM", "2027-01-10", verdict=verdict)
    assert "CR-002 でやめた" in CF.show(root, "CR-001") and "でやめた" not in CF.show(root, "CR-002")


def test_やめた変更は_日がたっても判断が無いと言わない(tmp_path):
    root = case(tmp_path, main=True)
    late = lambda: [m.split(":")[0] for _, c, m in CL.check_items(root, dt.date(2027, 3, 10)) if c == "CH5"]   # noqa: E731
    assert late() == ["CR-001"]
    drop(root)
    assert late() == []


# ---- CH11 承認の前に、少し違う形で入れた文
@pytest.mark.parametrize("text", [ADDED + "。", "受注の確定時点の商品名を、受注に残す"])
def test_CH11_似た文を承認の前に入れると_止めずに知らせる(tmp_path, text):
    root = case(tmp_path, main=True)
    put(root, "FN-005", "rules", text)
    for release in (None, "spec"):
        assert codes(root, release) == ["CH11.似た文"]
        assert not [x for x in CF.check(root, release) if x[0] == "error"]
    assert text in msgs(root)
    approved(root)
    assert "CH11.似た文" not in codes(root)


def test_CH11_同じ機能の別の欄に_同じ文を先に入れると止める(tmp_path):
    root = case(tmp_path, main=True)
    put(root, "FN-005", "exceptions", ADDED)
    assert codes(root) == ["CH11"] and "exceptions" in msgs(root)


@pytest.mark.parametrize("rel", ["specs/features/main/order.feature", "docs/02-design/02-screens/screens.yaml"])
def test_CH11_シナリオと設計に_後の文が先に出ていれば知らせる(tmp_path, rel):
    root = case(tmp_path, main=True)
    p = root / rel
    p.write_text(p.read_text(encoding="utf-8") + f"\n# {ADDED}\n", encoding="utf-8")
    assert codes(root) == ["CH11.似た文"] and rel in msgs(root)
    assert [x[0] for x in CF.check(root)] == ["warn"]


def test_CH11_前からある似た文と_似ていない新しい文と_小さな言い直しでは鳴らない(tmp_path):
    root = case(tmp_path, file=False, ledger=False)
    put(root, "FN-005", "rules", ADDED + "こと")
    dump(root, LEDGER, {"items": [ROW]})
    dump(root, CR, BODY | {"base": "x"})
    commit(root, "起票", main=True)
    assert codes(root) == []
    put(root, "FN-005", "rules", "確定した受注は、課長だけが取り消せる")
    put(root, "FN-001", "rules", "単価は契約の単価を当てる。画面では書き換えない", instead_of="単価は契約の単価を当てる。手で書き換えない")
    assert codes(root) == []


def test_CH11_似た文は_ほかの承認した変更の文なら鳴らない(tmp_path):
    root = case(tmp_path, main=True)
    near = ADDED + "こと"
    second(root, changes=[{"at": "FN-005", "field": "rules", "after": near}], acceptance=BODY["acceptance"])
    approved(root, cid="CR-002")
    reflect(root, cid="CR-002")
    assert codes(root) == []


# ---- CH14 変更の記録なしで原則を変える
P1, P1_NEW = "単価は登録のときにシステムが当てる。営業事務は単価を書き換えない。", "単価は営業事務が直せる"


def level(root, code, release=None):
    return sorted({lv for lv, c, *_ in CF.check(root, release) if c == code})


@pytest.mark.parametrize("act", ["変える", "足す", "やめる"])
def test_CH14_変更の記録なしで原則を変えると_通常は知らせ_凍結では止める(tmp_path, act):
    root = case(tmp_path, main=True)                   # CR-001 の中身には、原則 1 を「守る」と書いてある
    assert level(root, "CH14") == level(root, "CH14", "spec") == []
    doc = read(root, FR)
    row = doc["items"][0]
    if act == "変える":
        row["principles"][0]["text"] = P1_NEW
    elif act == "足す":
        row["principles"].append({"number": 3, "text": "受注の数量は負にしない"})
    else:
        row["principles"].pop(0)
    dump(root, FR, doc)
    commit(root, "原則", main=True)                    # main に入っても、凍結の版と比べるので消えない
    assert (level(root, "CH14"), level(root, "CH14", "spec"), level(root, "CH14", "req")) == (["warn"], ["error"], ["error"])
    assert "FN-001" in msgs(root) and "draft" in msgs(root)


def test_CH14_承認した変更の原則は_重ねても_やめて書き直しても鳴らない(tmp_path):
    p = lambda a, b: {"changes": [{"at": "FN-001", "field": "principles", "before": a, "after": b}],   # noqa: E731
                      "principles": [{"at": "FN-001", "number": 1, "effect": "変える", "how": "x"}], "acceptance": BODY["acceptance"]}
    root = case(tmp_path, body={**p(P1, P1_NEW), "master_values": [], "unchanged": []}, main=True)
    approved(root)
    reflect(root)
    reviewed(root)
    commit(root, "反映", main=True)
    assert quiet(root)
    second(root, **p(P1_NEW, "単価は所長だけが直せる"), withdraws=["CR-001"])
    approved(root, cid="CR-002")
    reflect(root, cid="CR-002")
    reviewed(root, "CR-002")
    assert quiet(root)


def test_CH14_欄の並べ替えと_状態だけの直しと_初めて決める原則では鳴らない(tmp_path):
    root = case(tmp_path, main=True)
    doc = read(root, FR)
    doc["items"][0]["principles"].reverse()
    doc["items"][0]["principles"][0]["status"] = "案"
    doc["items"][1]["principles"] = [{"number": 1, "text": "確定した受注は消さない", "status": "案"}]
    dump(root, FR, doc)
    assert level(root, "CH14", "spec") == []


def test_CH14_は_中身のファイルを使っていない案件と_凍結の前では何も言わない(tmp_path):
    for n, kw in enumerate(({"ledger": False, "file": False}, {"file": False})):
        root = case(tmp_path / str(n), main=True, **kw)
        put(root, "FN-001", "principles", P1_NEW, instead_of=P1)
        assert level(root, "CH14", "spec") == []


# ---- 客先に出る欄の、社内の語
WORDS = {"工数": "工数が足りるか", "人日": "3 人日かかる", "PR": "PR #12 を見る", "commit": "commit を見る", "AI": "AI が作る"}


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("where", ["理由", "案", "後の文", "費用の影響"])
def test_客先に出る欄に社内の語があれば_起票で知らせ_承認を断る(tmp_path, word, where):
    text, body, row = WORDS[word], {}, {}
    if where == "理由":
        row = {"reason": text}
    elif where == "費用の影響":
        row = {"impact": {**ROW["impact"], "cost": text}}
    elif where == "案":
        body = {"questions": [{"ask": "どうするか", "propose": text, "stops": "移行", "answer": "案のとおり"}]}
    else:
        body = {"changes": [{"at": "FN-005", "field": "rules", "after": text}]}
    root = case(tmp_path, body=body, row=row, main=True)
    assert codes(root) == ["CH10.社内の語"] and word in msgs(root) and [x[0] for x in CF.check(root)] == ["warn"]
    with pytest.raises(ValueError, match=word):
        sign(root)


def test_社内の語は_業務の語なら外せ_前の文と社内だけの欄では鳴らない(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "FN-005", "field": "rules", "after": "工数を作業ごとに記録する"}], "unchanged": []}, main=True)
    assert codes(root) == ["CH10.社内の語"]
    dump(root, "docs/00-project/tailoring.yaml", {"words": {"allow": ["工数"]}})
    assert codes(root) == []
    sign(root)
    root = case(tmp_path / "b", row={"impact": {**ROW["impact"], "effort_days": "3 人日"}}, body={"changes": [{"at": "FN-001", "field": "rules", "before": "工数を見る", "after": OLD}]})
    assert "CH10.社内の語" not in codes(root)           # 社内の語を消す変更は、起こせる


def test_社内の語は_承認の記録がある件と_前の形の記録では言わない(tmp_path):
    hand = {"decision": "承認", "decided_by": "b", "decided_on": "2027-01-09", "approved_vendor_by": "a", "approved_vendor_on": "2027-01-08",
            "approved_client_by": "b", "approved_client_on": "2027-01-09", "reason": "工数が増える"}
    assert codes(case(tmp_path, row=hand, file=False, main=True)) == []


# ---- そのほか
def test_入れる版が先の変更でも_原本に入っていれば_影響の確かめを求める(tmp_path):
    root = case(tmp_path, row={"target_version": "spec/v3"}, main=True)
    approved(root)
    gate = lambda: sorted({(lv, c) for lv, c, *_ in CF.check(root, "spec", "spec/v2")} - {("info", "CH12.残り")})   # noqa: E731
    assert gate() == [("info", "CH12.後の版")]
    reflect(root)
    assert gate() == [("error", "CH12")]
    reviewed(root)
    assert gate() == []


@pytest.mark.parametrize("a, b", [("田中 PM", "田中  PM"), ("田中 PM", "田中　PM"), ("田中 PM", "田中PM"), ("田中 PM", "田中 ＰＭ")])
def test_双方の承認の同じ名前は_空白と全角の違いを除いて見る(tmp_path, a, b):
    root = case(tmp_path, main=True)
    sign(root, by=a)
    commit(root, main=True)
    with pytest.raises(ValueError, match="同じ名前"):
        sign(root, "発注元", b, "2027-01-09")


@pytest.mark.parametrize("name", ["CR-002.yml", "CR-002.YAML", "CR-002.yaml.txt"])
def test_CH9_読まない名前のファイルを知らせる(tmp_path, name):
    root = case(tmp_path)
    (root / CF.FOLDER / name).write_text("id: CR-002\n", encoding="utf-8")
    assert codes(root) == ["CH9"] and name in msgs(root)


def test_2_件を順に反映した後の凍結では_先の件も鳴らない(tmp_path):
    root = case(tmp_path, main=True)
    approved(root)
    reflect(root)
    reviewed(root)
    commit(root, "1 件目の反映", main=True)
    second(root, changes=[{"at": "FN-001", "field": "rules", "before": NEW, "after": "与信は翌日に見る"}], acceptance=BODY["acceptance"])
    approved(root, cid="CR-002")
    reflect(root, cid="CR-002")
    reviewed(root, "CR-002")
    assert quiet(root)


def test_新しい機能を_承認して反映した後の凍結では鳴らない(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "新規", "name": "定期の注文", "field": "rules", "after": "毎月 1 日に受注を作る"}], "master_values": [],
                                "principles": [], "unchanged": []}, main=True)
    approved(root)
    assert codes(root, "spec") == ["CH12"]
    doc = read(root, FR)
    doc["items"].append({"id": "FN-007", "name": "定期の注文", "rules": ["毎月 1 日に受注を作る"]})
    dump(root, FR, doc)
    reviewed(root)
    assert quiet(root)


def test_この検査の前に両方とも承認した件は_反映の前に片方をやめる道を示し_反映した件には言わない(tmp_path, monkeypatch):
    root = case(tmp_path, main=True)
    clash(root)
    approved(root)
    with monkeypatch.context() as m:
        m.setattr(CF, "_rivals", lambda *a: {})       # 2 件目の承認を断るようになる前に、記録された形
        approved(root, cid="CR-002")
    said = lambda: {x.split(":")[0]: x for _, c, _, x in CF.check(root) if c == "CH10.重なり"}   # noqa: E731
    assert set(said()) == {"CR-001", "CR-002"} and all("やめる変更" in x for x in said().values())
    second(root, "CR-003", withdraws=["CR-002"])
    approved(root, cid="CR-003")
    assert said() == {}
    reflect(root)
    reviewed(root)
    assert quiet(root)
    root = case(tmp_path / "b", main=True)
    clash(root)
    approved(root)
    with monkeypatch.context() as m:
        m.setattr(CF, "_rivals", lambda *a: {})
        approved(root, cid="CR-002")
    reflect(root)
    assert said() == {} and "CH10" in codes(root)


def test_前の文を言い換えて入れた物は_1_回だけ言う(tmp_path):
    root = case(tmp_path, main=True)
    put(root, "FN-001", "rules", NEW.replace("残した", "残っている"), instead_of=OLD)
    assert codes(root) == ["CH10"] and "承認の前" in msgs(root)
