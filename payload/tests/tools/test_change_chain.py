"""同じ所を続けて直した件のつながり（change_file の Chain）。正しい順（起票 → 双方の承認 → 反映 → 確かめ）で続けた件は、反映の PR・設計の凍結・
フェーズの締め・反映した版を書いた後のどこでも止まらない。次の件が本当に入っていないときは、その件で止まる。"""
import copy

import change_file as CF
import phase_close as PC
import pytest
from anchor_case import FR, freeze
from change_case import BODY, OLD, approved, case, commit, dump, fixed, put, read, reflect, reviewed, second, sign
from test_change_file import P1, codes, msgs

B, C, D, E, F = (f"与信の決まりの {x} 版の文" for x in "BCDEF")
NAME, MONTHLY = "定期の注文", "月ぎめの注文"
ACC = {"acceptance": BODY["acceptance"]}


def rule(before, after, at="FN-001", field="rules"):
    """決まりの 1 行。before が空なら足す、after が空なら消す。"""
    return {"at": at, "field": field, **({"before": before} if before else {}), **({"after": after} if after else {})}


def principle(before, after, number=1):
    effect = "変える" if before and after else "足す" if after else "やめる"
    return {"changes": [rule(before, after, field="principles")], "principles": [{"at": "FN-001", "number": number, "effect": effect, "how": "x"}]}


def rules(*changes, **more):
    return {"changes": list(changes), **more}


ADD_FN = rules({"at": "新規", "name": NAME, "field": "rules", "after": B})
CHAINS = {
    "決まり 2 件": [rules(rule(OLD, B)), rules(rule(B, C))],
    "決まり 3 件": [rules(rule(OLD, B)), rules(rule(B, C)), rules(rule(C, D))],
    "決まり 5 件": [rules(rule(OLD, B)), rules(rule(B, C)), rules(rule(C, D)), rules(rule(D, E)), rules(rule(E, F))],
    "3 件目が 2 件目をやめて直す": [rules(rule(OLD, B)), rules(rule(B, C)), rules(rule(C, D), withdraws=["CR-002"])],
    "3 件目が前の 2 件をやめて直す": [rules(rule(OLD, B)), rules(rule(B, C)), rules(rule(C, D), withdraws=["CR-001", "CR-002"])],
    "3 件目が 1 件目だけをやめて直す": [rules(rule(OLD, B)), rules(rule(B, C)), rules(rule(C, D), withdraws=["CR-001"])],
    "3 件目で前の 2 件をやめた後に直す": [rules(rule(OLD, B)), rules(rule(B, C)), rules(rule(C, D), withdraws=["CR-001", "CR-002"]), rules(rule(D, E))],
    "足した決まりを 3 件目でまとめてやめて直す": [rules(rule("", B, "FN-005")), rules(rule(B, C, "FN-005")), rules(rule(C, D, "FN-005"), withdraws=["CR-001", "CR-002"])],
    "原則の 3 件目が前の 2 件をやめて直す": [principle(P1, B), principle(B, C), {**principle(C, D), "withdraws": ["CR-001", "CR-002"]}],
    "決まりを足して 2 件直す": [rules(rule("", B, "FN-005")), rules(rule(B, C, "FN-005")), rules(rule(C, D, "FN-005"))],
    "決まりを 2 回直して消す": [rules(rule(OLD, B)), rules(rule(B, C)), rules(rule(C, ""))],
    "新しい機能を 1 件直す": [ADD_FN, rules(rule(B, C, "FN-090"))],
    "新しい機能を 2 件直す": [ADD_FN, rules(rule(B, C, "FN-090")), rules(rule(C, D, "FN-090"))],
    "新しい機能を、番号でなく名前で指して直す": [ADD_FN, rules({**rule(B, C, "新規"), "name": NAME}), rules(rule(C, D, "FN-090"))],
    "新しい機能の名前を変えて直す": [ADD_FN, rules(rule(NAME, MONTHLY, "FN-090", "name")), rules(rule(B, C, "FN-090"))],
    "新しい機能をやめる": [ADD_FN, rules(rule(NAME, "", "FN-090", "name"))],
    "決まりを 2 回直して機能ごと消す": [rules(rule("", B, "FN-005")), rules(rule(B, C, "FN-005")), rules(rule("受注確定", "", "FN-005", "name"))],
    "原則 2 件": [principle(P1, B), principle(B, C)],
    "原則 3 件": [principle(P1, B), principle(B, C), principle(C, D)],
    "原則を足して 2 件直す": [principle("", B, 3), principle(B, C, 3), principle(C, D, 3)],
    "原則を 2 回直してやめる": [principle(P1, B), principle(B, C), principle(C, "")],
}


def remove(root, fid):
    """機能の行を、要件のほかの原本（設計の機能の一覧）からも消す。"""
    for p in root.glob("docs/02-design/**/*.yaml"):
        rel = p.relative_to(root).as_posix()
        doc = read(root, rel)
        if any(r.get("id") == fid for r in doc.get("items") or []):
            dump(root, rel, {**doc, "items": [r for r in doc["items"] if r.get("id") != fid]})


def apply(root, body):
    """後の文を、決まりのとおりに要件の原本へ移す（新しい機能は番号を振る・機能ごと消すなら行を消す・やめた原則は欠番に残す）。"""
    doc = read(root, FR)
    for c in body["changes"]:
        row = next((r for r in doc["items"] if r["id"] == c["at"] or c["at"] == "新規" and r["name"] == c["name"]), None)
        if row is None:
            doc["items"].append({"id": "FN-090", "name": c["name"], c["field"]: [c["after"]]})
        elif c["field"] == "name":
            if "after" in c:
                row["name"] = c["after"]
            else:
                remove(root, c["at"])
                doc["items"].remove(row)
        elif c["field"] == "principles" and "after" not in c:
            gone = next(p for p in row["principles"] if p["text"] == c["before"])
            row["principles"].remove(gone)
            row["principles_retired"] = [{"number": gone["number"], "reason": "やめた"}]
        elif c["field"] == "principles" and "before" not in c:
            row["principles"].append({"number": 3, "text": c["after"], "status": "採用"})
        else:
            have = [x["text"] if isinstance(x, dict) else x for x in row.get(c["field"]) or []]
            if "before" not in c:
                row[c["field"]] = [*have, c["after"]]
            elif "after" not in c:
                row[c["field"]].pop(have.index(c["before"]))
            elif c["field"] == "principles":
                row["principles"][have.index(c["before"])]["text"] = c["after"]
            else:
                row[c["field"]][have.index(c["before"])] = c["after"]
    dump(root, FR, doc)


def raise_(root, cid, body):
    body = {**ACC, **copy.deepcopy(body)}
    if cid == "CR-001":
        dump(root, CF.path_of(cid), {"id": cid, "base": "spec/v1", **body})
        commit(root, f"{cid} の起票", main=True)
    else:
        second(root, cid, **body)


def stops(root, release=None):
    """知らせるだけの物のほかに出た、検査の文。"""
    return [(c, m) for lv, c, _, m in CF.check(root, release, "spec/v2" if release else None) if lv != "info"]


def closing(root):
    """フェーズの締めの「変更の反映」の欄の結果。"""
    row, conds = PC._rows(root, "PH-1")
    return [r for c, r, _ in PC.evaluate(root, row, conds, None)[2].values() if c.get("check") == "変更の反映"]


def started(tmp_path):
    root = case(tmp_path, file=False, main=True)
    dump(root, PC.PLAN, {"meta": {"title": "PJ 計画"}, "master_schedule": {"phases": [{"id": "PH-1", "name": "設計", "start": "2027-01", "end": "2027-03", "wbs": ["1"]}]}})
    assert PC.init(root, False) == 0
    return root


@pytest.mark.parametrize("name", CHAINS)
def test_正しい順で続けた件は_どの段でも止まらない(tmp_path, name):
    root, cids = started(tmp_path), []
    for n, body in enumerate(CHAINS[name], 1):
        cid = f"CR-{n:03d}"
        cids.append(cid)
        raise_(root, cid, body)
        assert stops(root) == [], f"{cid} の起票"
        approved(root, cid=cid)
        assert stops(root) == [], f"{cid} の承認"
        assert closing(root) == [PC.UNMET]
        apply(root, body)
        commit(root, f"{cid} の反映")
        assert stops(root) == [], f"{cid} の反映の PR"
        reviewed(root, cid)
        commit(root, f"{cid} の確かめ", main=True)
        assert stops(root, "spec") == [], f"{cid} の後の設計の凍結"
        assert closing(root) == [PC.MET], f"{cid} の後のフェーズの締め"
    freeze(root, "spec/v2")
    dropped = {x for b in CHAINS[name] for x in b.get("withdraws", ())}
    for cid in cids:
        if cid not in dropped:
            fixed(root, rid=cid)
    commit(root, "反映した版", main=True)
    assert stops(root) == stops(root, "spec") == [] and closing(root) == [PC.MET]


@pytest.mark.parametrize("name, at", [("決まり 3 件", "CR-003"), ("新しい機能を 2 件直す", "CR-003"), ("原則 3 件", "CR-003"), ("決まり 5 件", "CR-005")])
def test_最後の件が入っていなければ_その件だけで凍結が止まる(tmp_path, name, at):
    root = started(tmp_path)
    for n, body in enumerate(CHAINS[name], 1):
        cid = f"CR-{n:03d}"
        raise_(root, cid, body)
        approved(root, cid=cid)
        if cid != at:
            apply(root, body)
            reviewed(root, cid)
            commit(root, f"{cid} の反映", main=True)
    got = stops(root, "spec")
    assert [(c, m.split(":")[0]) for c, m in got] == [("CH12", at)] and closing(root) == [PC.UNMET]


def test_つながりの先にない文が入っていれば止まる(tmp_path):
    root = started(tmp_path)
    for n, body in enumerate(CHAINS["決まり 3 件"], 1):
        raise_(root, f"CR-{n:03d}", body)
        approved(root, cid=f"CR-{n:03d}")
        apply(root, body)
        commit(root, "反映", main=True)
    put(root, "FN-001", "rules", "誰も承認していない文", instead_of=D)
    assert "CR-003" in msgs(root) and "CH10" in codes(root) and "CH10" in codes(root, "spec")


def test_足した決まりが入る前に_次の件の案があっても_入ったとはみなさない(tmp_path):
    root = started(tmp_path)
    raise_(root, "CR-001", CHAINS["決まりを足して 2 件直す"][0])
    approved(root)
    second(root, **rules(rule(B, C, "FN-005")), **ACC)
    assert ("CH12", "CR-001") in [(c, m.split(":")[0]) for c, m in stops(root, "spec")]


@pytest.mark.parametrize("loop", [[(OLD, B), (B, C), (C, B)], [(OLD, B), (B, C), (C, D), (D, B)], [(OLD, B), (B, B)]])
def test_輪になったつながりでも_検査が終わる(tmp_path, loop):
    """前の文へ戻す件（後の文が、前の件の前の文と同じ）があっても、たどるのを終える。どこにも無い文が入っていれば止める。"""
    root = started(tmp_path)
    for n, (a, b) in enumerate(loop, 1):
        raise_(root, f"CR-{n:03d}", rules(rule(a, b)))
    put(root, "FN-001", "rules", "どの件にも無い文", instead_of=OLD)
    assert "CH10" in codes(root) and CF.check(root, "spec")


def test_前の件が_2_件続いた後に機能ごと消す件は_先の件の反映を待てと言われない(tmp_path):
    root = started(tmp_path)
    steps = CHAINS["決まりを 2 回直して機能ごと消す"]
    for n, body in enumerate(steps[:2], 1):
        raise_(root, f"CR-{n:03d}", body)
        approved(root, cid=f"CR-{n:03d}")
        apply(root, body)
        commit(root, "反映", main=True)
    raise_(root, "CR-003", steps[2])
    assert "CH10.重なり" not in codes(root)
    sign(root, cid="CR-003")


def test_承認の前の件は_機能ごと消されても_入ったとはみなさない(tmp_path):
    """承認の前の件が指す機能を、承認した別の件が消した。承認の前の件は、CH11（先に入れた）でなく、指す先が無いと言う。"""
    root = started(tmp_path)
    raise_(root, "CR-001", rules(rule("受注確定", "", "FN-005", "name")))
    approved(root)
    second(root, **rules(rule("", B, "FN-005")), **ACC)
    apply(root, rules(rule("受注確定", "", "FN-005", "name")))
    got = [(c, m) for c, m in stops(root) if m.startswith("CR-002")]
    assert {c for c, _ in got} == {"CH10"} and "FN-005 が原本に無い" in got[0][1]


def test_続けた_2_件のどちらも承認の前なら_先に入れた文で止まる(tmp_path):
    root = started(tmp_path)
    raise_(root, "CR-001", rules(rule(OLD, B)))
    raise_(root, "CR-002", rules(rule(B, C)))
    put(root, "FN-001", "rules", C, instead_of=OLD)
    assert "CH11" in codes(root) and "CH11" in codes(root, "spec")
