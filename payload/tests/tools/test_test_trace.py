"""test_trace（テストの側の点検。TC1〜TC3）のテスト。オーナー指摘 2026-12-21「テストも同様だよ！」。

架空の小さな案件で、要件と設計の部品 → 総合・結合・単体のテストの表と、抜け・異常系・書き方の検査を確かめる。
"""
import copy
import pathlib

import pytest
import spec_check
import test_trace as TT
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
D = "docs/02-design"
R = "docs/01-requirements"

FUNCS = {"items": [
    {"id": "FN-001", "name": "受注登録", "input": [{"name": "数量", "required": True, "min": 1, "max": 9999}],
     "screens": ["SC-01"], "apis": ["API-001"], "rules": ["RL-01"],
     "errors": [{"code": "NO_MASTER", "when": "商品がマスタに無い", "message": "マスタに無いコードです"}]},
    {"id": "FN-002", "name": "受注照会", "screens": ["SC-02"]},
]}
SCREENS = {"items": [{"id": "SC-01", "name": "受注登録", "fn": ["FN-001"], "roles": ["SH-01"]},
                     {"id": "SC-02", "name": "受注照会", "fn": ["FN-002"]}]}
CRUD = {"items": [{"fn": "FN-001", "entity": "受注", "ops": "C"}, {"fn": "FN-001", "entity": "受注の明細", "ops": "C"},
                  {"fn": "FN-002", "entity": "受注", "ops": "R"}]}
ITS = {"items": [{
    "id": "IT-01", "name": "電話の注文の登録から照会まで", "fn": ["FN-001", "FN-002"], "screens": ["SC-01", "SC-02"],
    "precondition": "架空の医療機関「テスト病院 A」と商品「テスト品 X」",
    "patterns": [
        {"id": "P1", "name": "登録できる", "aspect": "正常", "steps": ["数量 1 で登録する"], "input": ["数量 1"],
         "expected": ["受注が登録の状態で 1 件できる", "照会の画面に 1 件出る"]},
        {"id": "P2", "name": "マスタに無い商品", "aspect": "入力の誤り", "error": "NO_MASTER", "steps": ["商品 ZZZ で登録する"], "input": ["商品 ZZZ"],
         "expected": ["メッセージ「マスタに無いコードです」", "受注は 0 件のまま"]},
        {"id": "P3", "name": "二度押し", "aspect": "二重登録", "steps": ["登録を 2 回押す"], "input": ["数量 1"], "expected": ["受注は 1 件だけできる"]},
        {"id": "P4", "name": "明細の途中で止まる", "aspect": "途中で止まったときの戻し", "steps": ["明細の書き込みで止める"], "input": ["数量 1"],
         "expected": ["受注も明細も 0 件のまま"]},
        {"id": "P5", "name": "役割の外", "aspect": "権限", "steps": ["倉庫の担当で開く"], "input": ["倉庫の担当"], "expected": ["メッセージ「使えません」"]},
    ]}]}
UNITS = {"items": [
    {"id": "UT-001", "target": {"module": "MD-01", "function": "check_qty"}, "fn": ["FN-001"], "technique": "境界値", "from": "SC-01#数量",
     "input": {"数量": 0}, "expected": "エラー"},
    {"id": "UT-002", "target": {"module": "MD-01", "function": "check_qty"}, "fn": ["FN-001"], "technique": "境界値", "from": "SC-01#数量",
     "input": {"数量": 1}, "expected": "通る"},
    {"id": "UT-003", "target": {"module": "MD-01", "function": "find"}, "fn": ["FN-002"], "input": {"受注番号": "M1"}, "expected": "1 件"},
]}
OPENAPI = {"openapi": "3.1.0", "paths": {"/orders": {"post": {"x-id": "API-001", "summary": "受注の登録"}}}}
RULE = {"id": "RL-01", "name": "数量の確認", "rules": [{"id": "R1", "when": "数量 <= 9999", "then": "通す"}]}
BR = {"items": [{"id": "BR-001", "label": "電話の注文の受け付け", "rules": ["数量は 9999 まで"]}],
      "processes": [{"id": "BP-01", "name": "受注", "states": {"of": "受注", "transitions": [
          {"from": "（始まり）", "to": "登録"}, {"from": "登録", "to": "確定"}]}}]}
FR = {"items": [{"id": "FN-001", "name": "受注登録", "br": ["BR-001"], "roles": ["SH-01"]}, {"id": "FN-002", "name": "受注照会"}]}
TP = {"system_test": {"viewpoints": [{"label": "受け付け", "req": ["BR-001"], "viewpoint": "電話の注文を登録できるか", "method": "20 件",
                                      "criteria": "20 件が確定の状態になる"}]}}


def make(tmp: pathlib.Path, **over) -> pathlib.Path:
    files = {f"{D}/01-functions/functions.yaml": FUNCS, f"{D}/02-screens/screens.yaml": SCREENS, f"{D}/04-data/crud.yaml": CRUD,
             f"{D}/06-tests/integration-tests.yaml": ITS, "specs/unit/main/order.yaml": UNITS, "specs/design/main/openapi.yaml": OPENAPI,
             "specs/design/main/rules/RL-01.yaml": RULE, f"{R}/02-business/business-requirements.yaml": BR,
             f"{R}/03-system/functional-requirements.yaml": FR, f"{R}/04-plan/test-plan.yaml": TP}
    files |= over
    (tmp / "project.yaml").write_text("project: {business: main}\n", encoding="utf-8")
    for rel, body in files.items():
        if body is None:
            continue
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(body, allow_unicode=True), encoding="utf-8")
    return tmp


def repo(root):
    return spec_check.Repo(root, spec_check.Report())


def found(root, code=None, release=None):
    return [m for lv, c, w, m in TT.check(repo(root), release) if code is None or c == code]


def test_そろった案件は何も言わない(tmp_path):
    assert found(make(tmp_path)) == []


def test_表は部品ごとに総合_結合_単体のテストを並べる(tmp_path):
    rows = {r["id"]: r for r in TT.table(repo(make(tmp_path)))}
    fn1 = rows["FN-001"]
    assert [t["key"] for t in fn1["got"]["T02"]] == ["受け付け（観点 No.1）"]   # 業務要件 BR-001 を指す観点 → その機能要件の機能
    assert len(fn1["got"]["T03"]) == 5 and {t["key"] for t in fn1["got"]["T04"]} == {"UT-001", "UT-002"}
    assert set(fn1["aspects"]) == {"入力の誤り", "境界値", "二重登録", "途中で止まったときの戻し", "権限"}
    assert rows["API-001"]["got"]["T03"] and rows["RL-01"]["kind"] == "決定表"
    assert rows["BP-01#登録->確定"]["kind"] == "業務の状態の移り"
    md = TT.markdown(TT.table(repo(make(tmp_path))))
    assert "| 機能 | 受注登録（FN-001） |" in md and ".yaml" not in md


def test_結合テストで通らない部品と_単体テストの無い機能を言い_release_spec_ではエラー(tmp_path):
    its = copy.deepcopy(ITS)
    its["items"][0]["fn"] = ["FN-001"]
    its["items"][0]["screens"] = ["SC-01"]
    units = copy.deepcopy(UNITS)
    units["items"] = units["items"][:2]
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its, "specs/unit/main/order.yaml": units})
    msgs = found(root, "TC1")
    assert any("FN-002" in m and "結合テスト" in m for m in msgs) and any("SC-02" in m for m in msgs)
    assert any("FN-002" in m and "単体テスト" in m for m in msgs)
    assert all(lv == "error" for lv, c, _, _ in TT.check(repo(root), "spec") if c == "TC1")


def test_単体テストは仕様を書き始めるまで求めない(tmp_path):
    root = make(tmp_path, **{"specs/unit/main/order.yaml": {"items": []}})
    assert not any("単体テスト" in m for m in found(root, "TC1"))


def test_業務ルールと業務の状態の移りの抜け(tmp_path):
    tp = {"system_test": {"viewpoints": []}}
    root = make(tmp_path, **{f"{R}/04-plan/test-plan.yaml": tp})
    msgs = found(root, "TC1")
    assert any("BR-001" in m and "総合テスト" in m for m in msgs)
    assert any("登録 → 確定" in m for m in msgs)   # 確定を期待するテストがどこにも無い
    assert not any("（始まり）" in m for m in msgs)


def test_異常系の観点の種類とエラーの抜け(tmp_path):
    its = copy.deepcopy(ITS)
    its["items"][0]["patterns"] = its["items"][0]["patterns"][:1]
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its})
    msgs = found(root, "TC2")
    for a in ("入力の誤り", "二重登録", "途中で止まったときの戻し", "権限"):
        assert any(f"「{a}」" in m and "FN-001" in m for m in msgs), a
    assert any("NO_MASTER" in m for m in msgs)
    assert not any("「境界値」" in m for m in msgs)   # 単体テストの技法「境界値」で足りる


def test_直す機能は排他の衝突_方式の排他は全体のどこかで(tmp_path):
    crud = copy.deepcopy(CRUD)
    crud["items"].append({"fn": "FN-002", "entity": "受注", "ops": "U"})
    arch = {"crosscutting": [{"topic": "排他", "decision": "受注は版の番号で楽観排他にする"}]}
    root = make(tmp_path, **{f"{D}/04-data/crud.yaml": crud, f"{D}/00-architecture/architecture.yaml": arch})
    msgs = found(root, "TC2")
    assert any("FN-002" in m and "排他の衝突" in m for m in msgs) and any("方式の横断「排他」" in m for m in msgs)


def test_知らない観点の種類はエラー(tmp_path):
    its = copy.deepcopy(ITS)
    its["items"][0]["patterns"][0]["aspect"] = "異常"
    res = TT.check(repo(make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its})))
    assert any(lv == "error" and c == "TC2" and "「異常」" in m for lv, c, _, m in res)


@pytest.mark.parametrize("expected", ["正しく登録されること", "正常に終わる", "想定どおりに動く", "問題なく表示される"])
def test_正しく動くことの形の期待を言う(tmp_path, expected):
    its = copy.deepcopy(ITS)
    its["items"][0]["patterns"][0]["expected"] = [expected]
    assert any(expected in m for m in found(make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its}), "TC3"))


def test_前提のデータ_入力_データの状態_外への送り_呼ぶ所の欠け(tmp_path):
    its = copy.deepcopy(ITS)
    sc = its["items"][0]
    sc["precondition"] = "医療機関がある"
    sc["interfaces"] = ["IF-01"]
    sc["patterns"][0]["input"] = []
    for p in sc["patterns"]:
        p["expected"] = ["画面にメッセージが出る"]
    units = copy.deepcopy(UNITS)
    units["items"][2]["target"] = {"module": "MD-01"}
    units["items"][2]["input"] = {}
    msgs = found(make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its, "specs/unit/main/order.yaml": units}), "TC3")
    assert any("前提のデータ「医療機関がある」が具体的でない" in m for m in msgs)
    assert any("P1" in m and "入力の値が無い" in m for m in msgs)
    assert any("データの状態" in m for m in msgs) and any("外への送り" in m for m in msgs)
    assert any("UT-003" in m and "呼ぶ所" in m for m in msgs) and any("UT-003" in m and "入力の値が無い" in m for m in msgs)


def test_総合テストの観点の合否の基準(tmp_path):
    tp = copy.deepcopy(TP)
    tp["system_test"]["viewpoints"][0]["criteria"] = "正しく登録できること"
    assert any("合否の基準" in m for m in found(make(tmp_path, **{f"{R}/04-plan/test-plan.yaml": tp}), "TC3"))


def test_設計の機能が無い案件は見ない(tmp_path):
    root = make(tmp_path, **{f"{D}/01-functions/functions.yaml": None})
    assert found(root) == []


def test_spec_check_から呼ばれる(tmp_path):
    its = copy.deepcopy(ITS)
    its["items"][0]["patterns"][0]["expected"] = ["正しく登録されること"]
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its})
    rep = spec_check.run(root, None, False)
    assert any(i["code"] == "TC3" and i["level"] == "warn" for i in rep.items)
    rep = spec_check.run(root, "spec", False)
    assert any(i["code"] == "TC3" and i["level"] == "error" for i in rep.items)


def test_点検表は機械で見る項目の検査の記号を持つ():
    d = yaml.safe_load((ROOT / "templates/checklists/test-design.yaml").read_text(encoding="utf-8"))
    checks = {i.get("check") for i in d["items"] if i.get("check")}
    assert {"TC1", "TC2", "TC3", "人"} <= checks <= {"TC1", "TC2", "TC3", "人", "D6", "U1", "Z2"}
    aspects = " ".join(i["name"] for i in d["items"])
    assert all(a in aspects for a in TT.ASPECTS if a != "正常")


def test_データの保護の決め_DP_を方式の横断として拾い_引く機能に観点を求める(tmp_path):
    # 設計の側の点検（D16）と同じ置き場: architecture.yaml の data_protection。機能は backend.protection で DP-NN を引く
    funcs = copy.deepcopy(FUNCS)
    funcs["items"][1]["backend"] = {"steps": [{"name": "読む", "protection": ["DP-01"]}]}
    arch = {"data_protection": [{"id": "DP-01", "topic": "排他", "method": "楽観ロック", "decision": "版の番号で比べる"},
                                {"id": "DP-02", "topic": "二重登録の防止", "method": "画面の二度押しを止める"}]}
    root = make(tmp_path, **{f"{D}/01-functions/functions.yaml": funcs, f"{D}/00-architecture/architecture.yaml": arch})
    rows = {r["id"]: r for r in TT.table(repo(root))}
    assert rows["DP-01"]["kind"] == "方式の横断" and "排他の衝突" in rows["DP-01"]["aspects"]
    assert "排他の衝突" in rows["FN-002"]["aspects"]
    msgs = found(root, "TC2")
    assert any("DP-01" in m for m in msgs) and any("FN-002" in m and "排他の衝突" in m for m in msgs)
    assert not any("DP-02" in m for m in msgs)   # 二重登録は結合テストの P3 で確かめている
