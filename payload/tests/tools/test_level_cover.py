"""level_cover（テストの段ごとのシナリオの網羅。LV1〜LV4）のテスト。

オーナー（2026-12-25）「内部と外部結合の分けは必須だね調査して知見取ってそれぞれに必要なシナリオ起こす必要がある /
内部結合：アプリ内部で完結する結合テスト　外部結合：アプリの外のシステムと連携するテストがメインだね　総合は業務シナリオに近い形で全体通すテスト」。
架空の小さな案件で、設計の原本から段ごとに要るシナリオを導き、無い行を ID で出すことを確かめる。
"""
import copy
import pathlib

import level_cover as LC
import spec_check
import yaml
from conftest import graded

D = "docs/02-design"
R = "docs/01-requirements"

FUNCS = {"items": [
    {"id": "FN-001", "name": "受注登録", "screens": ["SC-01"]},
    {"id": "FN-002", "name": "受注照会", "screens": ["SC-02"]},
    {"id": "FN-003", "name": "出荷指示連携", "batches": ["BT-01"]},
    {"id": "FN-004", "name": "請求書発行"},
]}
SCREENS = {"items": [{"id": "SC-01", "name": "受注登録", "fn": ["FN-001"], "next": ["SC-02"]},
                     {"id": "SC-02", "name": "受注照会", "fn": ["FN-002"]}]}
IFS = {"items": [
    {"id": "IF-01", "name": "倉庫出荷指示", "partner": "倉庫管理システム", "direction": "送る", "method": "CSV のファイル",
     "format": "UTF-8 の CSV。1 行 = 出荷指示明細 1 行", "frequency": "毎時 0 分。1 日 1,100 件", "fn": ["FN-003"],
     "errors": [{"when": "置けない", "action": "再送に回す"}], "retry": {"times": 3, "interval": "5 分", "then": "知らせる"}},
    {"id": "IF-02", "name": "出荷実績受信", "partner": "倉庫管理システム", "direction": "受ける", "method": "API", "fn": ["FN-002"]},
]}
BR = {"items": [{"id": "BR-001", "label": "電話の注文の受け付け"}], "processes": [
    {"id": "BP-01", "name": "受注", "outcomes": [{"id": "OC-1", "result": "受注が確定する"}, {"id": "OC-2", "result": "受注を断る"}],
     "next_process": ["BP-02"],
     "flow": [
         {"id": "BP-01-S01", "kind": "start", "actor": "SH-08"},
         {"id": "BP-01-S02", "kind": "task", "actor": "SH-02", "means": "screen", "fn": "FN-001", "step": "注文を受注として登録する"},
         {"id": "BP-01-S03", "kind": "decision", "actor": "AR-01", "step": "与信の限度を超えるか",
          "branch": [{"when": "超えない", "to": "S04"}, {"when": "超える", "to": "OC-2"}]},
         {"id": "BP-01-S04", "kind": "system", "actor": "AR-01", "means": "auto", "fn": "FN-003", "step": "出荷指示を送る"},
         {"id": "BP-01-S05", "kind": "end", "outcome": "OC-1"}]},
    {"id": "BP-02", "name": "請求", "outcomes": [{"id": "OC-1", "result": "請求書が届く"}],
     "flow": [{"id": "BP-02-S01", "kind": "start", "actor": "AR-01"},
              {"id": "BP-02-S02", "kind": "system", "actor": "AR-01", "means": "auto", "fn": "FN-004", "step": "請求書を発行する"},
              {"id": "BP-02-S03", "kind": "end", "outcome": "OC-1"}]},
]}
TP = {"system_test": {"viewpoints": [{"label": "受け付け", "req": ["BR-001"], "viewpoint": "電話の注文を登録できるか", "method": "20 件",
                                      "criteria": "20 件が確定の状態になる"}]}}
ITS = {"items": [{
    "id": "IT-01", "name": "電話の注文の登録から出荷指示まで", "fn": ["FN-001", "FN-002", "FN-003"], "screens": ["SC-01", "SC-02"],
    "interfaces": ["IF-01"], "scenarios": ["受注を登録すると確定する"],
    "patterns": [{"id": "P1", "name": "登録できる", "aspect": "正常", "steps": ["数量 1 で登録する"], "expected": ["受注が 1 件確定になる"]}]}]}
P = lambda i, a: {"id": f"P{i}", "name": a, "aspect": a, "steps": ["送る"], "expected": ["相手の取込の件数が 1,100 行"]}
XTS = {"partners": [
    {"interface": "IF-01", "environment": "相手の検証環境", "window": "発注元の物流部", "schedule": "2027-09 第 2 週", "data": "架空の出荷指示 1,100 行"},
    {"interface": "IF-02", "environment": "相手の検証環境", "window": "発注元の物流部", "schedule": "2027-09 第 2 週", "data": "架空の出荷実績 50 行"}],
    "items": [
        {"id": "XT-01", "name": "倉庫出荷指示の送信", "interfaces": ["IF-01"], "fn": ["FN-003"], "scenarios": ["倉庫へ出荷指示を送る"],
         "patterns": [P(i, a) for i, a in enumerate(["正常", "形式", "文字コード", "件数", "相手の異常", "再送"], 1)]},
        {"id": "XT-02", "name": "出荷実績の受信", "interfaces": ["IF-02"], "fn": ["FN-002"],
         "patterns": [P(1, "正常"), P(2, "形式"), P(3, "二重")]}]}
STS = {"items": [{
    "id": "ST-01", "name": "電話の注文から請求書の発行まで", "processes": ["BP-01", "BP-02"], "viewpoints": ["受け付け"],
    "scenarios": ["受注から請求まで"],
    "patterns": [
        {"id": "P1", "name": "与信の内の注文", "outcomes": ["BP-01#OC-1", "BP-02#OC-1"],
         "steps": [{"flow": "BP-01-S02", "who": "SH-02", "step": "注文を登録する", "expected": ["受注が確定になる"]},
                   {"flow": "BP-02-S02", "step": "締めて請求書を出す", "expected": ["請求書が 1 通できる"]}]},
        {"id": "P2", "name": "与信を超える注文", "outcomes": ["BP-01#OC-2"],
         "steps": [{"flow": "BP-01-S03", "step": "与信を超える注文を登録する", "expected": ["受注は保留になる"]}]}]}]}
FEATURE = """# language: ja
機能: 受注

  @FN-001
  シナリオ: 受注を登録すると確定する
    もし 受注を登録する
    ならば 確定になる

  @FN-003 @外部結合
  シナリオ: 倉庫へ出荷指示を送る
    もし 出荷指示を送る
    ならば 相手が取り込む

  @FN-001 @総合
  シナリオ: 受注から請求まで
    もし 受注から請求まで通す
    ならば 請求書が届く
"""


def make(tmp: pathlib.Path, feature: str = FEATURE, **over) -> pathlib.Path:
    files = {f"{D}/01-functions/functions.yaml": FUNCS, f"{D}/02-screens/screens.yaml": SCREENS,
             f"{D}/03-interfaces/interfaces.yaml": IFS, f"{D}/06-tests/integration-tests.yaml": ITS,
             f"{D}/06-tests/external-tests.yaml": XTS, f"{D}/06-tests/system-tests.yaml": STS,
             f"{R}/02-business/business-requirements.yaml": BR, f"{R}/04-plan/test-plan.yaml": TP}
    files |= over
    (tmp / "project.yaml").write_text("project: {business: main}\n", encoding="utf-8")
    for rel, body in files.items():
        if body is None:
            continue
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(body, allow_unicode=True), encoding="utf-8")
    if feature:
        f = tmp / "specs/features/main/order.feature"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(feature, encoding="utf-8")
    return tmp


def repo(root):
    return spec_check.Repo(root, spec_check.Report())


def found(root, code=None, release=None, level=None):
    return [m for lv, c, w, m in LC.check(repo(root), release)
            if (code is None or c.split(".")[0] == code) and (level is None or lv == level)]


def test_そろった案件は何も言わない(tmp_path):
    assert [m for m in found(make(tmp_path)) if "外した" not in m] == []


def test_設計の原本から段ごとに要るシナリオの行を導く(tmp_path):
    rows = {(r["level"], r["target"]): r for r in LC.derive(repo(make(tmp_path)))}
    assert ("内部結合", "SC-01→SC-02") in rows                     # 画面の遷移
    assert ("内部結合", "BP-01: FN-001→FN-003") in rows            # 業務フローの機能の受け渡し（判断の手順を飛び越えてつなぐ）
    assert set(rows[("外部結合", "IF-01")]["needs"]) == {"正常", "形式", "文字コード", "件数", "相手の異常", "再送"}
    assert set(rows[("外部結合", "IF-02")]["needs"]) == {"正常", "形式", "二重"}   # 受ける IF は同じものを 2 度受ける
    for key in ("BP-01", "BP-02", "BP-01#OC-2", "観点「受け付け」"):
        assert ("総合", key) in rows
    assert rows[("内部結合", "SC-01→SC-02")]["covered_by"] == ["IT-01"]
    assert rows[("外部結合", "IF-01")]["covered_by"] == ["XT-01"]


def test_内部結合_画面の遷移と業務フローの受け渡しを確かめるシナリオが無いと言い_設計の承認ではエラー(tmp_path):
    its = copy.deepcopy(ITS)
    its["items"][0]["screens"] = ["SC-01"]
    its["items"][0]["fn"] = ["FN-001", "FN-002"]
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its})
    msgs = found(root, "LV1")
    assert any("SC-01→SC-02" in m for m in msgs)
    assert any("FN-001→FN-003" in m and "BP-01" in m for m in msgs)
    assert all(lv == "error" for lv, c, _, _ in graded(LC.check(repo(root), "spec"), "spec") if c == "LV1")


def test_外部結合_IF_ごとのシナリオと要る観点の抜けを_IF_の_ID_で言う(tmp_path):
    xts = copy.deepcopy(XTS)
    xts["items"] = xts["items"][:1]
    xts["items"][0]["patterns"] = [p for p in xts["items"][0]["patterns"] if p["aspect"] != "再送"]
    msgs = found(make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts}), "LV2")
    assert any("IF-02" in m and "外部結合のシナリオが無い" in m for m in msgs)
    assert any("IF-01#再送" in m for m in msgs)


def test_外部結合_知らない観点と知らない_IF_はいつもエラー(tmp_path):
    xts = copy.deepcopy(XTS)
    xts["items"][0]["patterns"][0]["aspect"] = "うまく動く"
    xts["items"][1]["interfaces"] = ["IF-99"]
    errs = found(make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts}), "LV2", level="error")
    assert any("うまく動く" in m for m in errs) and any("IF-99" in m for m in errs)


def test_外部結合_相手と環境の決まっていない_IF_と_理由の無い模擬を言う(tmp_path):
    xts = copy.deepcopy(XTS)
    xts["partners"] = [{"interface": "IF-01", "environment": "模擬"}]
    msgs = found(make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts}), "LV2")
    assert any("IF-02" in m and "相手と環境" in m for m in msgs)
    assert any("IF-01" in m and "模擬" in m and "理由" in m for m in msgs)


def test_総合_業務フロー_終わり_観点ごとのシナリオの抜けを言う(tmp_path):
    sts = copy.deepcopy(STS)
    sts["items"][0]["processes"] = ["BP-01"]
    sts["items"][0]["viewpoints"] = []
    sts["items"][0]["patterns"] = sts["items"][0]["patterns"][:1]
    sts["items"][0]["patterns"][0]["outcomes"] = ["BP-01#OC-1"]
    sts["items"][0]["patterns"][0]["steps"] = sts["items"][0]["patterns"][0]["steps"][:1]
    msgs = found(make(tmp_path, **{f"{D}/06-tests/system-tests.yaml": sts}), "LV3")
    assert any("BP-02" in m and "総合テストのシナリオが無い" in m for m in msgs)
    assert any("BP-01#OC-2" in m for m in msgs)
    assert any("受け付け" in m for m in msgs)


def test_総合_手順が指す業務フローの手順が無いとエラー(tmp_path):
    sts = copy.deepcopy(STS)
    sts["items"][0]["patterns"][0]["steps"][0]["flow"] = "BP-01-S99"
    assert any("BP-01-S99" in m for m in found(make(tmp_path, **{f"{D}/06-tests/system-tests.yaml": sts}), "LV3", level="error"))


def test_段のタグ_仕様書の段とシナリオのタグが食い違うとエラー_2_つの段のタグもエラー(tmp_path):
    feature = FEATURE.replace("@FN-003 @外部結合", "@FN-003").replace("@FN-001\n  シナリオ: 受注を登録", "@FN-001 @内部結合 @総合\n  シナリオ: 受注を登録")
    errs = found(make(tmp_path, feature=feature), "LV4", level="error")
    assert any("倉庫へ出荷指示を送る" in m and "@外部結合" in m for m in errs)
    assert any("受注を登録すると確定する" in m and "2 つ" in m for m in errs)


def test_段のタグ_仕様書に無い段のシナリオと_無いシナリオの名前を言う(tmp_path):
    sts = copy.deepcopy(STS)
    sts["items"][0]["scenarios"] = ["無いシナリオ"]
    msgs = found(make(tmp_path, **{f"{D}/06-tests/system-tests.yaml": sts}), "LV4")
    assert any("受注から請求まで" in m and "ST" in m for m in msgs)
    assert any("無いシナリオ" in m for m in msgs)


def test_理由つきで外した行は数えず情報で出す_理由の無い行は外さない(tmp_path):
    xts = copy.deepcopy(XTS)
    xts["items"] = xts["items"][:1]
    xts["not_needed"] = [{"target": "IF-02", "reason": "相手が月 1 回の手作業で取り込む。仕組みのつなぎが無い（DC-001）"},
                         {"target": "IF-01#再送", "reason": ""}]
    xts["items"][0]["patterns"] = [p for p in xts["items"][0]["patterns"] if p["aspect"] != "再送"]
    res = LC.check(repo(make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})))
    assert not any(lv == "warn" and "IF-02" in m for lv, c, _, m in res)
    assert any(lv == "info" and "IF-02" in m and "外した" in m for lv, c, _, m in res)
    assert any(lv == "warn" and "IF-01#再送" in m for lv, c, _, m in res)
    assert any("理由" in m and "IF-01#再送" in m for lv, c, _, m in res)


def test_設計の原本がまだ無い案件は見ない(tmp_path):
    root = make(tmp_path, **{f"{D}/01-functions/functions.yaml": None})
    assert LC.check(repo(root)) == []


def test_仕様書の原本がまだ無い段は_1_行で言う(tmp_path):
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": None, f"{D}/06-tests/system-tests.yaml": None})
    msgs = found(root)
    assert any("external-tests.yaml" in m for m in found(root, "LV2"))
    assert any("system-tests.yaml" in m for m in found(root, "LV3"))
    assert len([m for m in found(root, "LV2") if "IF-0" in m]) == 0   # 原本が無いときは IF ごとに並べない（数は --counts）
    assert msgs


def test_spec_check_が段の網羅を出す(tmp_path):
    xts = copy.deepcopy(XTS)
    xts["items"] = xts["items"][:1]
    rep = spec_check.run(make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts}), None, False)
    assert any(i["code"] == "LV2" and "IF-02" in i["msg"] for i in rep.items)


def test_段ごとの足りない数を出す(tmp_path, capsys):
    its = copy.deepcopy(ITS)
    its["items"][0]["screens"] = ["SC-01"]
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its})
    assert LC.main(["--root", str(root), "--counts"]) == 0
    out = capsys.readouterr().out
    assert "| 内部結合 | 2 | 1 |" in out and "| 外部結合 | 2 | 0 |" in out


def test_外部結合と総合の_ID_は参照を確かめる種類に入る():
    import id_shapes
    assert {"XT", "ST"} <= set(id_shapes.CHECKED_KINDS)


def test_総合_同じ名前の観点は_1_行にまとめる(tmp_path):
    tp = copy.deepcopy(TP)
    tp["system_test"]["viewpoints"].append(dict(tp["system_test"]["viewpoints"][0], req=["FN-001"]))
    rows = [r for r in LC.derive(repo(make(tmp_path, **{f"{R}/04-plan/test-plan.yaml": tp}))) if r["kind"] == "総合テストの観点"]
    assert [r["target"] for r in rows] == ["観点「受け付け」"]


# ── 外部結合のテスト（tests/external/）は、相手の検証環境があるとき（EXTERNAL_IF_MODE=partner）だけ回す ──
ROOT = pathlib.Path(__file__).resolve().parents[2]
FAILING = "def test_相手へ送る():\n    assert False, '相手の検証環境が要る'\n"


def run_external(tmp_path, env_mode):
    import os
    import subprocess
    import sys
    (tmp_path / "tests/external").mkdir(parents=True)
    (tmp_path / "tests/conftest.py").write_text((ROOT / "tests/conftest.py").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "tests/external/test_if01.py").write_text(FAILING, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\ntestpaths = ['tests']\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "EXTERNAL_IF_MODE"} | ({"EXTERNAL_IF_MODE": env_mode} if env_mode else {})
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "tests"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=120)


def test_外部結合のテストは相手の環境が無いと理由つきで飛ぶ(tmp_path):
    p = run_external(tmp_path, None)
    assert p.returncode == 0 and "1 skipped" in p.stdout and "EXTERNAL_IF_MODE=partner" in p.stdout


def test_外部結合のテストは相手の環境があると回る(tmp_path):
    assert "1 failed" in run_external(tmp_path, "partner").stdout


def test_段のタグを_pytest_の目印に登録する():
    import tomllib
    marks = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]["markers"]
    assert {"内部結合", "外部結合", "総合"} <= {m.split(":")[0].strip() for m in marks}


# ── 全体テスト計画の段: 結合テストは内部結合テストと外部結合テストに分ける（Z1） ──
def _levels(*names):
    return {"levels": [{"name": n, "purpose": "p", "scope": "s", "pairs_with": "基本設計", "owner": "o", "entry": "e", "exit": "x"} for n in names]}


def test_全体テスト計画_内部結合と外部結合に分けていれば段の欠けを言わない():
    import plan_docs
    res = plan_docs.check("test", _levels("単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"))
    assert not any("テストの段に" in m for _, _, m in res)


EXT_REQ = {"functional-requirements": {"items": [{"id": "FN-005", "name": "EDI 注文受信", "kind": "外部IF"}]}}


def test_全体テスト計画_外のシステムとつなぐ案件で結合テストが_1_段だけなら分けるよう言う():
    """外部 IF の機能要件がある案件だけ（つなぐ相手が無ければ外部結合の段は要らない）。"""
    import plan_docs
    res = plan_docs.check("test", _levels("単体テスト", "結合テスト", "総合テスト", "受入テスト"), data=EXT_REQ)
    assert any(c == "Z1" and "内部結合テスト" in m and "外部結合テスト" in m for _, c, m in res)
    res = plan_docs.check("test", _levels("単体テスト", "内部結合テスト", "総合テスト", "受入テスト"), data=EXT_REQ)
    assert any(c == "Z1" and "外部結合テスト" in m for _, c, m in res)
    res = plan_docs.check("test", _levels("単体テスト", "結合テスト", "総合テスト", "受入テスト"))
    assert not any("外部結合テスト" in m for _, _, m in res)


# ── build の二重の輪の検査（loop_check）: 外部結合のステップ定義（tests/external）も結び付けと混ぜないの対象 ──
def test_外部結合の_tests_external_で結び付けたシナリオも数え_実装と混ぜると_DL3(tmp_path):
    import loop_check as LC
    from test_loop_check import FEATURE, RED, STEPS, commit, git, inner_red, lock, green
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "docs: 凍結した仕様", {"specs/features/sales/access.feature": FEATURE, "src/app/__init__.py": ""})
    git(tmp_path, "switch", "-q", "-c", "build/2026-12-25-access")
    one = STEPS.split("\n\n\n@scenario(FEATURE, \"操作が")[0] + "\n"
    commit(tmp_path, "test: 赤 シナリオ access（1 本）", {"tests/steps/access/test_access_steps.py": one}, RED)
    inner_red(tmp_path)
    lock(tmp_path)
    green(tmp_path)
    ext = ("from pytest_bdd import scenario\n\n\n@scenario('sales/access.feature', '操作が無いまま 30 分でログアウトさせる')\n"
           "def test_30_分でログアウト():\n    pass\n")
    commit(tmp_path, "test: 赤 外部結合のシナリオを結び付ける", {"tests/external/access/test_access_partner.py": ext}, RED)
    assert LC.check(tmp_path, "main")["ok"]
    commit(tmp_path, "feat: 緑 UT-702 相手の口", {"tests/external/access/test_access_partner.py": ext + "\n# 相手の口\n",
                                              "src/app/access.py": "def login(who):\n    return None\n"}, RED)
    assert "DL3" in [i["code"] for i in LC.check(tmp_path, "main")["items"] if i["kind"] == "error"]


def test_成果物の一覧に段の原本がまだ載っていない間は_原本の無いことを設計の承認で止めない(tmp_path):
    """成果物の一覧（documents.yaml の layout）に載る前の原本は meta.renders_to を書けない（M2）。載ったら止める。"""
    layout = {"layout": {"docs/02-design": {"06-tests": ["integration-tests.yaml"]}}, "documents": []}
    root = make(tmp_path, **{f"{D}/06-tests/system-tests.yaml": None, "docs/documents.yaml": layout})
    got = [(lv, c) for lv, c, w, m in LC.check(repo(root), "spec") if "system-tests.yaml" in m and "原本" in m]
    assert got and all(lv == "info" for lv, _ in got)
    layout["layout"]["docs/02-design"]["06-tests"].append("system-tests.yaml")
    root = make(tmp_path, **{f"{D}/06-tests/system-tests.yaml": None, "docs/documents.yaml": layout})
    got = [(lv, c) for lv, c, w, m in LC.check(repo(root), "spec") if "system-tests.yaml" in m and "原本" in m]
    assert got and all(lv == "warn" and c == "LV3" for lv, c in got)
