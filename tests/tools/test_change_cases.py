"""同じ文を、消す・戻す・却下する・やめるの組で続けた件を、git のある本物の形の案件で 1 つずつ起こす（総当たりは test_change_replay.py）。"""
import subprocess

import change_file as CF
import change_log as CL
import change_record as REC
import impact
import pytest
from anchor_case import FR, freeze, git
from change_case import BODY, LEDGER, OLD, approved, case, commit, dump, file_of, read, second, set_row, sign, to_main
from test_change_file import codes

B, C, D = "限度を超える受注は課長が見てから確定する", "出荷の指示は毎日 17 時に締める", "返品は七日のうちに受け付ける"
ENTITY = "specs/design/main/entities/EN-001.yaml"
KEEP = [{"at": "EN-001", "fk": "商品", "keep": ["商品名"], "into": ["商品名"], "when": "受注が確定した時点", "reason": "x"}]
ACC = {"acceptance": BODY["acceptance"]}


def rule(before, after, at="FN-001"):
    return {"at": at, "field": "rules", **({"before": before} if before else {}), **({"after": after} if after else {})}


def first(tmp_path, *changes, main=True, **more):
    return case(tmp_path, body={"changes": list(changes), **{k: [] for k in ("master_values", "principles", "unchanged")}, **more}, main=main)


def raise_(root, cid, *changes, **more):
    second(root, cid, changes=list(changes), **ACC, **more)


def move(root, before, after, fid="FN-001", main=True):
    """要件の原本の文を 1 つ変えて commit する（before が空なら足し、after が空なら消す）。"""
    doc = read(root, FR)
    row = next(r for r in doc["items"] if r["id"] == fid)
    have = row.get("rules") or []
    row["rules"] = [*have, after] if not before else [x for t in have for x in ([t] if t != before else [after] if after else [])]
    dump(root, FR, doc)
    commit(root, "原本の直し", main=main)


def record(root, cid):
    CF.reviewed(root, cid, "設計の担当", today="2027-01-12")
    commit(root, f"{cid} の確かめ", main=True)


def reject(root, cid="CR-001"):
    sign(root, "発注元", "発注元の PM", "2027-01-09", cid=cid, verdict="却下")
    commit(root, "却下", main=True)


def by_hand(root, *cids):
    """承認の道具を通さずに、台帳へ承認を書いて main に入れる。"""
    doc = read(root, LEDGER)
    for row in doc["items"]:
        if row["id"] in cids:
            row.update(approved_vendor_by="a", approved_vendor_on="2027-01-08", approved_client_by="b", approved_client_on="2027-01-09",
                       approved_file=REC.fingerprint(read(root, file_of(row["id"])), row))
    dump(root, LEDGER, doc)
    commit(root, "手で書いた承認", main=True)


def stops(root, release=None):
    return [(c, m.split(":")[0]) for lv, c, _, m in CF.check(root, release, "spec/v9" if release else None) if lv == "error"]


def passes(root):
    """依頼も凍結も締めも通る。"""
    return stops(root) == stops(root, "spec") == CF.unreflected(root)[1] == []


FUNCTIONS = "docs/02-design/01-functions/functions.yaml"
FRESH = {"at": "新規", "name": "定期の注文", "field": "rules", "after": B}


def numbers(root, cid="CR-001"):
    """承認の時に割り当てた、新しい機能の番号。"""
    return next(r for r in CL.load(root) if r["id"] == cid).get("new_ids")


def create(root, fid, name, *rules, main=True):
    doc = read(root, FR)
    doc["items"].append({"id": fid, "name": name, "rules": [*rules]})
    dump(root, FR, doc)
    commit(root, f"{fid} を作る", main=main)


def delete(root, fid, rels=(FR, FUNCTIONS), main=True):
    """機能を、要件と設計の一覧から消す。"""
    for rel in rels:
        doc = read(root, rel)
        dump(root, rel, {**doc, "items": [r for r in doc["items"] if r["id"] != fid]})
    commit(root, f"{fid} を消す", main=main)


def said(root, code, release=None, gate=None):
    """その記号の知らせか誤り [(重さ, 文)]。"""
    return [(lv, m) for lv, c, _, m in CF.check(root, release, gate) if c == code]


def refused(root, cid):
    """確かめの記録を残せない。"""
    with pytest.raises(ValueError) as e:
        CF.reviewed(root, cid, "設計の担当", today="2027-01-12")
    return str(e.value)


def done(root, cid, before, after):
    move(root, before, after, main=False)
    assert stops(root) == [], f"{cid} の反映の依頼"
    to_main(root)
    record(root, cid)
    assert passes(root), f"{cid} の反映の後"


def test_消す変更を却下した後に_別の件で直し_やめて直し直しても止まらない(tmp_path):
    root = first(tmp_path, rule(OLD, None))
    reject(root)
    raise_(root, "CR-002", rule(OLD, B))
    approved(root, cid="CR-002")
    done(root, "CR-002", OLD, B)
    raise_(root, "CR-003", rule(B, C), withdraws=["CR-002"])
    assert stops(root) == []
    approved(root, cid="CR-003")
    assert stops(root) == [] and stops(root, "spec") == [("CH12", "CR-003")]
    done(root, "CR-003", B, C)


@pytest.mark.parametrize("how", ["却下", "承認の後にやめる"])
def test_効かなくなった消す変更は_同じ文の小さな直しを止めない(tmp_path, how):
    root = first(tmp_path, rule(OLD, None))
    if how == "却下":
        reject(root)
    else:
        approved(root)
        raise_(root, "CR-002", withdraws=["CR-001"])
        approved(root, cid="CR-002")
    assert passes(root)
    move(root, OLD, OLD + "。", main=False)
    assert stops(root) == []
    to_main(root)
    assert passes(root)


def test_却下した消す変更のとおりに_文を消せば止まる(tmp_path):
    root = first(tmp_path, rule(OLD, None))
    reject(root)
    move(root, OLD, None, main=False)
    assert stops(root) == [("CH11", "CR-001")]


@pytest.mark.parametrize("numbered", [False, True])
def test_消した文をもう一度足す件は_足すまで反映していないと言う(tmp_path, numbered):
    root = first(tmp_path, rule(OLD, None))
    approved(root)
    done(root, "CR-001", OLD, None)
    raise_(root, "CR-002", rule(None, OLD), **({"withdraws": ["CR-001"]} if numbered else {}))
    told = [m for lv, c, _, m in CF.check(root) if c == "CH10.戻す"]
    assert stops(root) == [] and (told == []) is numbered and all("CR-001" in m and "withdraws" in m for m in told)
    approved(root, cid="CR-002")
    with pytest.raises(ValueError, match="反映していない"):
        CF.reviewed(root, "CR-002", "設計の担当")
    assert stops(root) == [] and stops(root, "spec") == [("CH12", "CR-002")] and CF.unreflected(root) == ((1, ["CR-002"]) if numbered else (2, ["CR-002"]))
    done(root, "CR-002", None, OLD)


def test_却下した件だけを通って_承認していない文が通ることはない(tmp_path):
    root = first(tmp_path, rule(OLD, None))
    reject(root)
    raise_(root, "CR-002", rule(OLD, B))
    approved(root, cid="CR-002")
    done(root, "CR-002", OLD, B)
    raise_(root, "CR-003", rule(B, OLD), withdraws=["CR-002"])
    reject(root, "CR-003")
    assert passes(root)
    move(root, B, "だれも承認していない文", main=False)
    assert "CR-002" in {c for _, c in stops(root)} and "CR-002" in {c for _, c in stops(root, "spec")} and CF.unreflected(root)[1] == ["CR-002"]


def test_直して消した後に_番号を全部書いて元の文へ戻せる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    raise_(root, "CR-002", rule(B, None))
    approved(root, cid="CR-002")
    done(root, "CR-002", B, None)
    raise_(root, "CR-003", rule(None, OLD), withdraws=["CR-001", "CR-002"])
    approved(root, cid="CR-003")
    assert stops(root) == [] and stops(root, "spec") == [("CH12", "CR-003")]
    done(root, "CR-003", None, OLD)


def test_前の件をやめて消した文を_もう一度足す件も_足すまで通らない(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    raise_(root, "CR-002", rule(B, None), withdraws=["CR-001"])
    approved(root, cid="CR-002")
    done(root, "CR-002", B, None)
    raise_(root, "CR-003", rule(None, OLD))
    approved(root, cid="CR-003")
    with pytest.raises(ValueError, match="反映していない"):
        CF.reviewed(root, "CR-003", "設計の担当")
    assert stops(root, "spec") == [("CH12", "CR-003")] and CF.unreflected(root)[1] == ["CR-003"]


def test_消す変更を却下した後に_番号を書かずに続けて直しても止まらない(tmp_path):
    root = first(tmp_path, rule(OLD, None))
    reject(root)
    for cid, a, b in (("CR-002", OLD, B), ("CR-003", B, C)):
        raise_(root, cid, rule(a, b))
        approved(root, cid=cid)
        done(root, cid, a, b)


def test_やめる件をやめると_元の件がまた効く(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    raise_(root, "CR-002", rule(B, OLD), withdraws=["CR-001"])
    approved(root, cid="CR-002")
    assert stops(root, "spec") == [("CH12", "CR-002")]
    raise_(root, "CR-003", withdraws=["CR-002"])
    approved(root, cid="CR-003")
    assert passes(root) and CF.unreflected(root)[0] == 2
    assert "でやめた" not in CF.show(root, "CR-001") and "CR-003 でやめた" in CF.show(root, "CR-002")


def test_承認が_main_に入った順に当てる_番号の順ではない(tmp_path):
    root = first(tmp_path, rule(None, D, "FN-005"))
    raise_(root, "CR-002", rule(OLD, B))
    approved(root, cid="CR-002")
    done(root, "CR-002", OLD, B)
    dump(root, file_of("CR-001"), {**read(root, file_of("CR-001")), "changes": [rule(B, C)]})      # 先に起票した件を、今の文から書き直して承認を受ける
    commit(root, "CR-001 の書き直し", main=True)
    approved(root)
    assert stops(root, "spec") == [("CH12", "CR-001")]
    done(root, "CR-001", B, C)
    move(root, C, B, main=False)                         # 番号の順に当てると、B が正しい文に見える
    assert "CR-001" in {c for _, c in stops(root)} and "CR-001" in {c for _, c in stops(root, "spec")}


def test_反映の前に次の件を承認し_2_件を_1_つの依頼でまとめて反映できる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    raise_(root, "CR-002", rule(B, C))
    assert stops(root) == []
    approved(root, cid="CR-002")
    assert {c for _, c in stops(root, "spec")} == {"CR-001", "CR-002"}
    move(root, OLD, C, main=False)
    assert stops(root) == []
    for cid in ("CR-001", "CR-002"):
        CF.reviewed(root, cid, "設計の担当")
    commit(root, "まとめて反映", main=True)
    assert passes(root)


def test_確かめの記録は_効く件が全部入ってから残せる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    raise_(root, "CR-002", rule(None, C, "FN-005"))
    approved(root)
    approved(root, cid="CR-002")
    move(root, OLD, B)
    with pytest.raises(ValueError, match="CR-002"):
        CF.reviewed(root, "CR-001", "設計の担当")
    move(root, None, C, "FN-005")
    record(root, "CR-001")
    record(root, "CR-002")
    assert passes(root)


def test_承認の前に入れた文は_承認と確かめの記録がそろうまで通らない(tmp_path):
    """起票の後に入った文は、承認が main に入れば反映した文とみなす（承認と原本の直しが 1 つの依頼で入ると、どちらが先かは履歴に残らない）。"""
    root = first(tmp_path, rule(OLD, B))
    move(root, OLD, B, main=False)
    assert stops(root) == [("CH11", "CR-001")]
    to_main(root)                                        # 止めたのに main に入った
    with pytest.raises(ValueError, match="承認"):
        CF.reviewed(root, "CR-001", "設計の担当")
    approved(root)
    assert stops(root) == [] and stops(root, "spec") == [("CH12", "CR-001")]
    record(root, "CR-001")
    assert passes(root)


def test_起票の前からあった文を足す件は_入れ直すまで反映とみなさない(tmp_path):
    root = first(tmp_path, rule(None, C, "FN-005"))
    raise_(root, "CR-002", rule(None, OLD))              # もう原本にある文を足す件（起票の検査は止めるが、main に入った）
    assert ("CH10", "CR-002") in [(c, m.split(":")[0]) for _, c, _, m in CF.check(root)]
    by_hand(root, "CR-002")
    with pytest.raises(ValueError, match="起票の後"):
        CF.reviewed(root, "CR-002", "設計の担当")
    assert ("CH12", "CR-002") in stops(root, "spec")
    move(root, OLD, None)
    move(root, None, OLD)
    record(root, "CR-002")
    assert passes(root)


def test_打ち消し合う_2_件は_1_つずつ入れるまで反映とみなさない(tmp_path):
    root = first(tmp_path, rule(OLD, None))
    approved(root)
    raise_(root, "CR-002", rule(None, OLD))
    approved(root, cid="CR-002")
    for cid in ("CR-001", "CR-002"):
        with pytest.raises(ValueError, match="起票の後"):
            CF.reviewed(root, cid, "設計の担当")
    move(root, OLD, None)
    move(root, None, OLD)
    for cid in ("CR-001", "CR-002"):
        record(root, cid)
    assert passes(root)


def test_履歴が足りない写しでは_分からないと言って止める(tmp_path):
    root = first(tmp_path / "a", rule(OLD, B))
    approved(root)
    raise_(root, "CR-002", rule(B, C))
    approved(root, cid="CR-002")
    move(root, OLD, C)
    shallow = tmp_path / "s"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{root}", str(shallow)], check=True, capture_output=True)
    said = [m for lv, c, _, m in CF.check(shallow, "spec") if lv == "error"]
    assert said and any("分からない" in m and "履歴" in m for m in said)
    with pytest.raises(ValueError, match="分からない"):
        CF.reviewed(shallow, "CR-001", "設計の担当")


def test_同じ文を続けて直す_2_件の承認が同時に入れば_分からないと言って止め_やめる件で解ける(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    raise_(root, "CR-002", rule(B, C))
    by_hand(root, "CR-001", "CR-002")
    move(root, OLD, C)
    assert any("分からない" in m and "同じ commit" in m for lv, c, _, m in CF.check(root, "spec") if lv == "error")
    with pytest.raises(ValueError, match="分からない"):
        CF.reviewed(root, "CR-001", "設計の担当")
    raise_(root, "CR-003", withdraws=["CR-002"])
    approved(root, cid="CR-003")
    assert stops(root, "spec") and not any("分からない" in m for *_, m in CF.check(root, "spec"))
    move(root, C, B)
    record(root, "CR-001")
    assert passes(root)


def test_main_で増えた効く件を知らない古い枝では_凍結しない(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    git(root, "branch", "old")
    raise_(root, "CR-002", rule(None, C, "FN-005"))
    approved(root, cid="CR-002")
    git(root, "switch", "-q", "old")
    assert stops(root) == [] and ("CH12", "CR-002") in stops(root, "spec") and CF.unreflected(root)[1] == ["CR-002"]


def test_新しい機能は_承認で割り当てた番号で見て_記録の後に名前を変えても番号で見る(tmp_path):
    root = first(tmp_path, FRESH)
    approved(root)
    assert numbers(root) == ["FN-007"]
    create(root, "FN-007", "定期の注文", B)
    record(root, "CR-001")
    assert "ids" not in impact._ledger(root)["changes"][0] and passes(root)
    doc = read(root, FR)
    doc["items"][-1]["name"] = "月ぎめの注文"
    dump(root, FR, doc)
    commit(root, "名前の小さな直し", main=True)
    assert passes(root)


def test_前の件の文へ戻す件は_やめる番号が無ければ_起票で知らせる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    raise_(root, "CR-002", rule(B, OLD))
    assert set(codes(root)) - {"CH12.残り"} == {"CH10.戻す"} and {lv for lv, c, *_ in CF.check(root) if c == "CH10.戻す"} == {"warn"}
    sign(root, cid="CR-002")                             # 知らせるだけで、承認は断らない


def test_凍結の後の小さな直しは_その後の件の始まりの文になる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    freeze(root, "spec/v2")
    to_main(root)
    move(root, B, B + "。", main=False)
    assert stops(root) == []
    to_main(root)
    assert stops(root) == [] and stops(root, "spec") == [] and CF.unreflected(root)[1] == []
    raise_(root, "CR-002", rule(B + "。", D))
    approved(root, cid="CR-002")
    done(root, "CR-002", B + "。", D)
    assert CL.settled(root, CL.load(root))[0]["decision"] == "承認"


# ---- 新しい機能は、名前でなく、承認の時に割り当てた番号で見る
def test_番号は_初めの承認で割り当て_もう一方の承認では変えず_消した番号は使い回さない(tmp_path):
    root = first(tmp_path, FRESH)
    sign(root)
    commit(root, "受託側の承認", main=True)
    assert numbers(root) == ["FN-007"]
    sign(root, "発注元", "発注元の PM", "2027-01-09")
    commit(root, "発注元の承認", main=True)
    assert numbers(root) == ["FN-007"] and stops(root) == []
    create(root, "FN-007", "定期の注文", B)
    record(root, "CR-001")
    raise_(root, "CR-002", {"at": "FN-007", "field": "name", "before": "定期の注文"})
    approved(root, cid="CR-002")
    delete(root, "FN-007")
    record(root, "CR-002")
    raise_(root, "CR-003", {"at": "新規", "name": "返品の受付", "field": "rules", "after": D}, {"at": "新規", "name": "締めの確認", "field": "rules", "after": C})
    approved(root, cid="CR-003")
    assert numbers(root, "CR-003") == ["FN-008", "FN-009"] and not numbers(root, "CR-002")


def test_台帳に起こさずに作って消した機能の番号も_使い回さない(tmp_path):
    root = first(tmp_path, FRESH)
    create(root, "FN-020", "試しの機能")
    delete(root, "FN-020")
    approved(root)
    assert numbers(root) == ["FN-021"]


def test_割り当てた番号を手で変えた台帳と_番号の無い承認は止める(tmp_path):
    root = first(tmp_path, FRESH)
    approved(root)
    set_row(root, new_ids=["FN-001"])
    assert ("CH13", "CR-001") in stops(root)
    root = first(tmp_path / "b", FRESH)
    by_hand(root, "CR-001")
    create(root, "FN-007", "定期の注文", B)
    assert ("CH12", "CR-001") in stops(root, "spec") and "番号" in refused(root, "CR-001")


def test_消す件を承認した機能と同じ名前で作り直す件は_作るまで反映にならない(tmp_path):
    root = first(tmp_path, {"at": "FN-004", "field": "name", "before": "医療機関登録"})
    approved(root)
    raise_(root, "CR-002", {"at": "新規", "name": "医療機関登録", "field": "rules", "after": B})
    delete(root, "FN-004")
    record(root, "CR-001")
    approved(root, cid="CR-002")
    assert "反映していない" in refused(root, "CR-002")
    assert ("CH12", "CR-002") in stops(root, "spec") and CF.unreflected(root)[1] == ["CR-002"]
    create(root, "FN-007", "医療機関登録", "だれも承認していない文")
    assert "反映していない" in refused(root, "CR-002") and ("CH12", "CR-002") in stops(root, "spec") and CF.unreflected(root)[1] == ["CR-002"]


def test_作った機能を消し_同じ名前で作り直して_またやめられる(tmp_path):
    root = first(tmp_path, FRESH)
    approved(root)
    create(root, "FN-007", "定期の注文", B)
    record(root, "CR-001")
    raise_(root, "CR-002", {"at": "FN-007", "field": "name", "before": "定期の注文"})
    approved(root, cid="CR-002")
    delete(root, "FN-007")
    record(root, "CR-002")
    raise_(root, "CR-003", {**FRESH, "after": C})
    approved(root, cid="CR-003")
    create(root, "FN-008", "定期の注文", C)
    record(root, "CR-003")
    assert passes(root)
    raise_(root, "CR-004", withdraws=["CR-003"])
    approved(root, cid="CR-004")
    assert stops(root) == [] and "CR-003" in {c for _, c in stops(root, "spec")} and CF.unreflected(root)[1] == ["CR-003"]
    delete(root, "FN-008")
    record(root, "CR-004")
    assert passes(root)


def test_名前を変えた機能の_前の名前で別の機能を作れる(tmp_path):
    root = first(tmp_path, FRESH)
    approved(root)
    create(root, "FN-007", "定期の注文", B)
    record(root, "CR-001")
    raise_(root, "CR-002", {"at": "FN-007", "field": "name", "before": "定期の注文", "after": "月ぎめの注文"})
    approved(root, cid="CR-002")
    doc = read(root, FR)
    doc["items"][-1]["name"] = "月ぎめの注文"
    dump(root, FR, doc)
    commit(root, "名前を変える", main=True)
    record(root, "CR-002")
    raise_(root, "CR-003", {**FRESH, "after": C})
    approved(root, cid="CR-003")
    assert ("CH12", "CR-003") in stops(root, "spec")
    create(root, "FN-008", "定期の注文", C)
    record(root, "CR-003")
    assert passes(root)


def test_作る機能の名前が承認した物と違えば_反映にならない(tmp_path):
    root = first(tmp_path, FRESH)
    approved(root)
    create(root, "FN-007", "勝手に付けた名前", B)
    assert "反映していない" in refused(root, "CR-001") and ("CH12", "CR-001") in stops(root, "spec")


def test_新しい機能の行に前の文があれば_番号で指すように言う(tmp_path):
    root = first(tmp_path, {**FRESH, "before": OLD})
    assert [c for _, c, _, m in CF.check(root) if "番号で" in m] == ["CH10"]


def test_判定は_名前から番号を引かない(tmp_path, monkeypatch):
    def never(*a):
        raise AssertionError("判定が、名前から番号を引いた")

    monkeypatch.setattr(CF.Source, "by_name", never)
    root = first(tmp_path, FRESH)
    approved(root)
    assert ("CH12", "CR-001") in stops(root, "spec")
    create(root, "FN-007", "定期の注文", B)
    record(root, "CR-001")
    assert passes(root)


# ---- 反映した版・入れる版
@pytest.mark.parametrize("wrote", ["1.0", "第 2 版", "spec v2", "v2", "2027-02-01", "リリース済み", "設計第2版", "spec/v2（予定）", "spec/v2", "設計の第 2 版"])
def test_反映した版に何を書いても_未反映の件は凍結と締めで止まる(tmp_path, wrote):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    set_row(root, fixed_version=wrote)
    unread = wrote not in ("spec/v2", "設計の第 2 版")
    assert ("CH12", "CR-001") in stops(root) and any("spec/v" in m and "読めない" in m for _, m in said(root, "CH12")) is unread
    commit(root, "版", main=True)
    assert stops(root) == [] and ("CH12", "CR-001") in stops(root, "spec") and CF.unreflected(root)[1] == ["CR-001"]


@pytest.mark.parametrize("wrote", ["次の版", "spec/v3 か v4", "第 3 版"])
def test_入れる版が読めなければ_無い物として次の凍結で止め_書き方を言う(tmp_path, wrote):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    set_row(root, target_version=wrote)
    assert ("CH12.後の版", "CR-001") in stops(root)
    commit(root, "版", main=True)
    assert stops(root) == [] and {("CH12", "CR-001"), ("CH12.後の版", "CR-001")} <= set(stops(root, "spec")) and CF.unreflected(root)[1] == ["CR-001"]


def test_確かめの記録の無い版を_反映した版に書けば止める(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    move(root, OLD, B)
    freeze(root, "spec/v2")
    to_main(root)
    record(root, "CR-001")
    set_row(root, fixed_version="spec/v2")
    assert ("CH12", "CR-001") in stops(root)
    freeze(root, "spec/v3")
    set_row(root, fixed_version="spec/v3")
    commit(root, "版")
    to_main(root)
    assert passes(root)


def test_後の版に送った件は_間の凍結で終わったことにならない(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    set_row(root, target_version="spec/v3")
    commit(root, "後の版へ", main=True)
    gate = lambda n: [(c, m.split(":")[0]) for lv, c, _, m in CF.check(root, "spec", f"spec/v{n}") if lv == "error"]   # noqa: E731
    assert gate(2) == [] and ("CH12", "CR-001") in gate(3)
    freeze(root, "spec/v2")
    to_main(root)
    assert ("CH12", "CR-001") in gate(3)
    move(root, OLD, D)
    assert ("CH10", "CR-001") in gate(3) and "CR-001" in CF.unreflected(root)[1]


NEXT = lambda root: [(c, m.split(":")[0]) for lv, c, _, m in CF.check(root, "spec", "spec/v2") if lv == "error"]   # noqa: E731


def test_やめた件の文が残ったまま_後の版に入れる件が続いても_次の凍結と締めは止まる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    raise_(root, "CR-002", withdraws=["CR-001"])
    approved(root, cid="CR-002")
    assert NEXT(root), "やめた件の文が残っている"
    raise_(root, "CR-003", rule(OLD, D))
    set_row(root, cid="CR-003", target_version="spec/v3")
    approved(root, cid="CR-003")
    assert ("CH12", "CR-001") in NEXT(root) and CF.unreflected(root)[1] == ["CR-001"]
    move(root, B, OLD)                      # 元の文へ戻せば、後の版の件は待たずに通る
    assert NEXT(root) == [] == CF.unreflected(root)[1]


def test_後の版に入れる件の_1_行だけが原本に見えていれば_残りの行も要る(tmp_path):
    root = first(tmp_path, rule(OLD, B), rule(None, D))
    set_row(root, target_version="spec/v3")
    approved(root)
    assert NEXT(root) == []
    move(root, OLD, B)
    assert ("CH12", "CR-001") in NEXT(root) and CF.unreflected(root)[1] == ["CR-001"]
    move(root, "", D)
    record(root, "CR-001")
    assert NEXT(root) == [] == CF.unreflected(root)[1]


def test_後の版に入れる件の後の文を_前の文を残したまま足すと_次の凍結も止まる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    set_row(root, target_version="spec/v3")
    approved(root)
    move(root, "", B, main=False)
    assert ("CH10", "CR-001") in stops(root), "足す依頼"
    to_main(root)
    assert "CR-001" in [c for _, c in NEXT(root)] and CF.unreflected(root)[1] == ["CR-001"]


def test_待つ件は_次の凍結で_求めていない変更を知らせる(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    set_row(root, target_version="spec/v3")
    approved(root)
    assert NEXT(root) == [] and [lv for lv, m in said(root, "CH12.後の版", "spec", "spec/v2") if "変更 1" in m] == ["info"]
    assert said(root, "CH12.後の版", "spec", "spec/v3") == []


def test_止めるときの文は_後の版に回す書き方を言う(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    assert any("target_version" in m and "spec/v" in m for _, m in said(root, "CH12", "spec", "spec/v2"))


# ---- 凍結の後に、承認した文が無くなったとき
def test_凍結の後に承認した文が消えるか別の文になれば_止めずに知らせ_字句の直しは黙って通す(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    freeze(root, "spec/v2")
    to_main(root)
    for after, told in ((None, True), ("送料は地域ごとの表で決める", True), (B + "。", False)):
        move(root, B, after, main=False)
        assert stops(root) == stops(root, "spec") == [] and [lv for lv, _ in said(root, "CH12.凍結の後")] == ["warn"] * told, after
        git(root, "revert", "--no-edit", "HEAD")
    delete(root, "FN-001", main=False)
    assert [lv for lv, _ in said(root, "CH12.凍結の後")] == ["warn"]


# ---- 同じ文に寄せる変更
def test_同じ後の文に寄せる_2_行は起票で止め_2_件は知らせる(tmp_path):
    root = first(tmp_path, rule(OLD, B), main=False)
    assert said(root, "CH10.重なり") == []
    raise_(root, "CR-002", rule(None, B))
    assert {m.split(":")[0] for _, m in said(root, "CH10.重なり")} == {"CR-001", "CR-002"} and stops(root) == []
    raise_(root, "CR-003", rule(None, C))
    assert "CR-003" not in {m.split(":")[0] for _, m in said(root, "CH10.重なり")}
    root = first(tmp_path / "b", rule(None, B), rule(None, B), main=False)
    assert ("CH10", "CR-001") in stops(root)
    with pytest.raises(ValueError, match="承認する前に直す"):
        sign(root)


# ---- 次の一手の文
def test_記録の後に文を変えた依頼では_先に原本を戻すように言う(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    done(root, "CR-001", OLD, B)
    move(root, B, D, main=False)
    (_, text), = said(root, "CH10")
    assert "承認した後の文に戻す" in text and "やめる変更" not in text


def test_機能ごと消す件は_残っているファイルを言う(tmp_path):
    root = first(tmp_path, {"at": "FN-006", "field": "name", "before": "受注一覧"})
    approved(root)
    delete(root, "FN-006", rels=(FR,))
    assert any(FUNCTIONS in m for _, m in said(root, "CH12", "spec")) and FUNCTIONS in refused(root, "CR-001")


# ---- 残す項目
def keeps(root, name):
    doc = read(root, ENTITY)
    doc["attributes"].append({"name": name})
    dump(root, ENTITY, doc)
    commit(root, f"{name}を残す", main=True)


def test_残す項目は_終わりの字が同じだけの別の項目では_反映にならない(tmp_path):
    root = first(tmp_path, master_values=KEEP)
    approved(root)
    keeps(root, "仮の商品名")
    assert ("CH12", "CR-001") in stops(root, "spec") and "反映していない" in refused(root, "CR-001")
    keeps(root, "商品名")
    record(root, "CR-001")
    assert passes(root)


def test_残す項目の件をやめたら_項目を消すまで凍結で止める(tmp_path):
    root = first(tmp_path, master_values=KEEP)
    approved(root)
    keeps(root, "商品名")
    record(root, "CR-001")
    raise_(root, "CR-002", withdraws=["CR-001"])
    approved(root, cid="CR-002")
    assert stops(root) == [] and ("CH12", "CR-001") in stops(root, "spec") and CF.unreflected(root)[1] == ["CR-001"]
    doc = read(root, ENTITY)
    doc["attributes"] = [a for a in doc["attributes"] if a["name"] != "商品名"]
    dump(root, ENTITY, doc)
    commit(root, "項目を消す", main=True)
    assert passes(root)


def items(*pairs, fk="商品"):
    """残す値の行。pairs は (残す値, 残す先の項目の名前)。名前が None なら、書かない。"""
    return [{"at": "EN-001", "fk": fk, "keep": [v], **({"into": [n]} if n else {}), "when": "受注が確定した時点", "reason": "x"} for v, n in pairs]


@pytest.mark.parametrize("word", ["商品名", "商品の商品名"])
def test_起票の前からある名前の項目へ残す件は_起票と承認で断る(tmp_path, word):
    root = first(tmp_path)
    keeps(root, "商品名")
    raise_(root, "CR-002", master_values=items((word, "商品名")))
    assert any("前から" in m for _, m in said(root, "CH10")) and ("CH10", "CR-002") not in stops(root)
    with pytest.raises(ValueError, match="承認する前に直す"):
        sign(root, cid="CR-002")
    raise_(root, "CR-003", main=False, master_values=items((word, "商品名")))
    assert ("CH10", "CR-003") in stops(root)
    by_hand(root, "CR-002")                 # 道具を通さない承認でも、記録は残せない
    assert "起票の後に" in refused(root, "CR-002") and ("CH12", "CR-002") in stops(root, "spec")


def test_残す_2_つの項目は_1_つの名前では起こせず_片方だけでは反映にならない(tmp_path):
    root = first(tmp_path, master_values=items(("商品名", "商品名"), ("メーカー名", "商品名")), main=False)
    assert ("CH10", "CR-001") in stops(root)
    root = first(tmp_path / "b", master_values=items(("商品名", "確定時の商品名"), ("メーカー名", "確定時のメーカー名")))
    approved(root)
    keeps(root, "確定時の商品名")
    assert "確定時のメーカー名" in refused(root, "CR-001") and ("CH12", "CR-001") in stops(root, "spec")
    keeps(root, "確定時のメーカー名")
    record(root, "CR-001")
    assert passes(root)


def test_残す先の名前が_効いているほかの件と重なれば起票で止め_やめて起こし直す件は通す(tmp_path):
    root = first(tmp_path, master_values=KEEP)
    approved(root)
    raise_(root, "CR-002", main=False, master_values=items(("メーカー名", "商品名")))
    assert ("CH10", "CR-002") in stops(root)
    root = first(tmp_path / "b", master_values=KEEP)
    approved(root)
    keeps(root, "商品名")
    record(root, "CR-001")
    raise_(root, "CR-003", master_values=KEEP, withdraws=["CR-001"])
    assert stops(root) == []
    approved(root, cid="CR-003")
    record(root, "CR-003")
    assert passes(root)


def test_残す先の名前を書き忘れた件は_候補の名前を出して止める(tmp_path):
    root = first(tmp_path, master_values=items(("商品の商品名", None)), main=False)
    assert any("into" in m and "商品名" in m for _, m in said(root, "CH10")) and ("CH10", "CR-001") in stops(root)
    to_main(root)
    by_hand(root, "CR-001")                 # 前の書き方のまま承認した件
    keeps(root, "商品名")
    assert any("into" in m and "商品名" in m for _, m in said(root, "CH12", "spec")) and "into" in refused(root, "CR-001")


def test_残す項目を別の名前で足すと_どの名前で足すかを言う(tmp_path):
    root = first(tmp_path, master_values=KEEP)
    approved(root)
    keeps(root, "確定時の商品名")
    assert "「商品名」の名前で足す" in refused(root, "CR-001")


def test_残す項目を足す依頼で_設計のほかの項目を一緒に足しても止めない(tmp_path):
    root = first(tmp_path, master_values=KEEP)
    approved(root)
    doc = read(root, ENTITY)
    doc["attributes"] += [{"name": "商品名"}, {"name": "更新した日時"}]
    dump(root, ENTITY, doc)
    assert stops(root) == []


@pytest.mark.parametrize("keep", [True, False])
def test_凍結の後に_足した文か残した項目が消えても知らせる(tmp_path, keep):
    root = first(tmp_path, *([] if keep else [rule(None, B)]), master_values=KEEP if keep else [])
    approved(root)
    keeps(root, "商品名") if keep else move(root, None, B)
    record(root, "CR-001")
    freeze(root, "spec/v2")
    to_main(root)
    assert said(root, "CH12.凍結の後") == []
    if keep:
        doc = read(root, ENTITY)
        doc["attributes"].pop()
        dump(root, ENTITY, doc)
    else:
        move(root, B, None, main=False)
    assert stops(root) == [] and [lv for lv, _ in said(root, "CH12.凍結の後")] == ["warn"]


# ---- 割り当てた番号
def test_割り当てた番号を別の機能が先に使う依頼は_止めて付け替えを言う(tmp_path):
    root = first(tmp_path, FRESH)
    approved(root)
    create(root, "FN-007", "返品の受付", main=False)
    assert ("CH10", "CR-001") in stops(root) and any("付け替える" in m and "FN-007" in m for _, m in said(root, "CH10"))
    to_main(root)
    assert stops(root) == [] and ("CH10", "CR-001") in stops(root, "spec")
    raise_(root, "CR-002", withdraws=["CR-001"])      # 作る件をやめれば、その番号の機能は、やめた件の物ではない
    approved(root, cid="CR-002")
    assert passes(root)


def test_同じ番号が付いた_2_件は_片方をやめれば抜けられ_残りの件は作るまで反映にならない(tmp_path):
    root = first(tmp_path, FRESH)
    raise_(root, "CR-002", {**FRESH, "name": "返品の受付", "after": D})
    for cid in ("CR-001", "CR-002"):
        set_row(root, cid, new_ids=["FN-007"])
        by_hand(root, cid)
    assert any("別の件にも割り当て" in m for _, m in said(root, "CH12", "spec"))
    raise_(root, "CR-003", withdraws=["CR-002"])
    approved(root, cid="CR-003")
    assert stops(root, "spec") == [("CH12", "CR-001")] and "反映していない" in refused(root, "CR-001")
    create(root, "FN-007", "定期の注文", B)
    record(root, "CR-001")
    assert passes(root)


# ---- もう無い文を消す件・機能が消えて戻った件
def test_もう無い文を消す件は_起票で前の文が無いと言い_機能が消えて戻っても反映とみない(tmp_path):
    root = first(tmp_path, rule(None, C, "FN-005"))
    move(root, OLD, None)
    raise_(root, "CR-002", rule(OLD, None))
    assert any("前の文が原本に無い" in m for _, m in said(root, "CH10"))
    with pytest.raises(ValueError, match="前の文が原本に無い"):
        sign(root, cid="CR-002")
    by_hand(root, "CR-002")
    whole = {rel: read(root, rel) for rel in (FR, FUNCTIONS)}
    delete(root, "FN-001")
    for rel, doc in whole.items():
        dump(root, rel, doc)
    commit(root, "機能を戻す", main=True)
    assert "起票の後に" in refused(root, "CR-002")


def test_消す件の起票と_同じ文を直す件の反映が別々に_main_へ入っても_関係の無い依頼は止めない(tmp_path):
    root = first(tmp_path, rule(OLD, B))
    approved(root)
    raise_(root, "CR-002", rule(OLD, None))
    move(root, OLD, B)
    assert stops(root) == [] and [(lv, m.split(":")[0]) for lv, m in said(root, "CH10")] == [("warn", "CR-002")]
    with pytest.raises(ValueError, match="前の文が原本に無い"):
        sign(root, cid="CR-002")
