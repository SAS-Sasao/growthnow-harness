"""同じ文を、消す・戻す・却下する・やめるの組で続けた件を、git のある本物の形の案件で 1 つずつ起こす（総当たりは test_change_replay.py）。"""
import subprocess

import change_file as CF
import change_log as CL
import change_record as REC
import impact
import pytest
from anchor_case import FR, freeze, git
from change_case import BODY, LEDGER, OLD, approved, case, commit, dump, file_of, read, second, sign, to_main
from test_change_file import codes

B, C, D = "限度を超える受注は課長が見てから確定する", "出荷の指示は毎日 17 時に締める", "返品は七日のうちに受け付ける"
ACC = {"acceptance": BODY["acceptance"]}


def rule(before, after, at="FN-001"):
    return {"at": at, "field": "rules", **({"before": before} if before else {}), **({"after": after} if after else {})}


def first(tmp_path, *changes, **more):
    return case(tmp_path, body={"changes": list(changes), "master_values": [], "principles": [], "unchanged": [], **more}, main=True)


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


def test_新しい機能は_確かめの記録に番号を残し_後で名前を変えても番号で見る(tmp_path):
    root = first(tmp_path, {"at": "新規", "name": "定期の注文", "field": "rules", "after": B})
    approved(root)
    doc = read(root, FR)
    doc["items"].append({"id": "FN-090", "name": "定期の注文", "rules": [B]})
    dump(root, FR, doc)
    commit(root, "反映", main=True)
    record(root, "CR-001")
    assert impact._ledger(root)["changes"][0]["ids"] == ["FN-090"] and passes(root)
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
