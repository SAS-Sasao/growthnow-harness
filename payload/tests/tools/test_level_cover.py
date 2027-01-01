"""level_cover（テストの段ごとのシナリオの網羅。LV1〜LV4）のテスト。

結合テストは内部結合（アプリの中で完結する結合）と外部結合（アプリの外のシステムとつなぐ結合）に分け、総合テストは業務の流れを通しで確かめる。
架空の小さな案件で、設計の原本から段ごとに要るシナリオを導き、無い行を ID で出すことを確かめる。
"""
import copy
import os
import pathlib

import level_cover as LC
import spec_check
import pytest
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
    "patterns": [{"id": "P1", "name": "登録できる", "aspect": "正常", "steps": ["数量 1 で登録する"], "expected": ["受注が 1 件確定になる"],
                  "links": ["SC-01→SC-02", "FN-001→FN-003"]}]}]}
# 観点ごとに違う期待値（rev103 A1: 全部の観点に同じ期待値を写した材料を合格にしていた）
EXPECT = {"正常": "相手の取込の件数が 1,100 行", "形式": "相手の取込の誤りの行が 0 行（12 項目・見出しの行あり）",
          "文字コード": "納品先「髙橋医院」が相手の画面で「髙橋医院」と読める", "件数": "0 件の回は見出しだけのファイルが 1 つ置かれる",
          "相手の異常": "送信回数が 1 増え、5 分後に送り直す", "再送": "3 回とも失敗すると出荷指示が送信エラーになり、メールが 1 通届く",
          "二重": "同じファイルを 2 度受けても取込の件数は 50 行のまま"}
P = lambda i, a: {"id": f"P{i}", "name": a, "aspect": a, "steps": ["毎時 0 分の送信を待つ"], "expected": [EXPECT[a]]}
XTS = {"partners": [
    {"interface": "IF-01", "environment": "相手の検証環境", "window": "発注元の物流部", "schedule": "2027-09 第 2 週", "data": "架空の出荷指示 1,100 行"},
    {"interface": "IF-02", "environment": "相手の検証環境", "window": "発注元の物流部", "schedule": "2027-09 第 2 週", "data": "架空の出荷実績 50 行"}],
    "items": [
        {"id": "XT-01", "name": "倉庫出荷指示の送信", "interfaces": ["IF-01"], "fn": ["FN-003"], "scenarios": ["倉庫へ出荷指示を送る"],
         "precondition": "架空の確定した受注 3 件（明細 5 行）",
         "patterns": [P(i, a) for i, a in enumerate(["正常", "形式", "文字コード", "件数", "相手の異常", "再送"], 1)]},
        {"id": "XT-02", "name": "出荷実績の受信", "interfaces": ["IF-02"], "fn": ["FN-002"], "precondition": "架空の出荷指示 50 行を送信済",
         "patterns": [P(1, "正常"), P(2, "形式"), P(3, "二重")]}]}
STS = {"items": [{
    "id": "ST-01", "name": "電話の注文から請求書の発行まで", "processes": ["BP-01", "BP-02"], "viewpoints": ["受け付け"],
    "scenarios": ["受注から請求まで"],
    "patterns": [
        {"id": "P1", "name": "与信の内の注文", "outcomes": ["BP-01#OC-1", "BP-02#OC-1"],
         "steps": [{"flow": "BP-01-S02", "who": "SH-02", "step": "注文を登録する", "expected": ["受注が確定になる"]},
                   {"flow": "BP-01-S04", "step": "出荷指示を送る", "expected": ["出荷指示が 1 件送信済になる"]},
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


def test_そろった案件は何も言わない_模擬でつなぐ結合テストを並べる知らせだけ出す(tmp_path):
    """見本の IT-01 は外部 IF（IF-01）を模擬でつなぐ内部結合。移し残しを見落とさないよう、止めない知らせ（LV1.模擬）で並べる（決め 2026-12-25）。"""
    got = [(l, c, m) for l, c, w, m in LC.check(repo(make(tmp_path))) if "外した" not in m]
    assert [(l, c) for l, c, m in got] == [("info", "LV1.模擬")] and "IT-01" in got[0][2]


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
    stops = [(lv, m) for lv, c, _, m in graded(LC.check(repo(root), "spec"), "spec") if c == "LV1" and "模擬でつなぐ" not in m]
    assert stops and all(lv == "error" for lv, m in stops)   # 模擬でつなぐ IT を並べる知らせ（LV1.模擬）は止めない（決め 2026-12-25）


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
    # 段 | 要る行 | 確かめた | 両方を含むが通るかは未確認 | 足りない | 外した | 要らない（情報）
    assert "| 内部結合 | 2 | 1 | 0 | 1 | 0 | 0 |" in out and "| 外部結合 | 2 | 2 | 0 | 0 | 0 | 0 |" in out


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


# 配る雛形の中身の確かめ。案件は自分の原本や設定を書き換えるので、汎用版でだけ行う
GENERIC = pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


@GENERIC
def test_段のタグを_pytest_の目印に登録する():
    import tomllib
    marks = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]["markers"]
    assert {"内部結合", "外部結合", "総合"} <= {m.split(":")[0].strip() for m in marks}


# ── 全体テスト計画の段: 分けた段は欠けと言わない（1 段に束ねたら分けよと言うのはフェーズの原本の W12。同じ検査を 2 つ持たない） ──
def _levels(*names):
    return {"levels": [{"name": n, "purpose": "p", "scope": "s", "pairs_with": "基本設計", "owner": "o", "entry": "e", "exit": "x"} for n in names]}


def test_全体テスト計画_内部結合と外部結合に分けていれば段の欠けを言わない():
    import plan_docs
    res = plan_docs.check("test", _levels("単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"))
    assert not any("テストの段に" in m for _, _, m in res)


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


# ── rev103（独立のレビュー 2026-12-25）の直し ──
def lv(root, code, level=None, release=None):
    return [(l, m) for l, c, w, m in LC.check(repo(root), release) if c.split(".")[0] == code and (level is None or l == level)]


def test_A1_空の期待値と空の手順は無いと数え_外部結合のパターンを止める(tmp_path):
    xts = copy.deepcopy(XTS)
    for p in xts["items"][0]["patterns"]:
        p["expected"], p["steps"] = "", []
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    errs = [m for l, m in lv(root, "LV2", "error")]
    assert sum("期待値が無い" in m for m in errs) == 6
    assert sum("手順も入力も無い" in m for l, m in lv(root, "LV2", "warn")) == 6


def test_A1_外部結合と総合の_形だけの期待値と同じ期待値の写しを言う(tmp_path):
    xts = copy.deepcopy(XTS)
    for p in xts["items"][0]["patterns"]:
        p["expected"] = ["正しいこと"]
    sts = copy.deepcopy(STS)
    sts["items"][0]["patterns"][0]["steps"][1]["expected"] = ["確認する"]
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts, f"{D}/06-tests/system-tests.yaml": sts})
    warns = [m for l, m in lv(root, "LV2", "warn")]
    assert sum("具体的でない" in m for m in warns) == 6
    assert any("同じ期待値" in m and "XT-01" in m for m in warns)
    assert any("具体的でない" in m and "確認する" in m for l, m in lv(root, "LV3", "warn"))


def test_A1_外部結合のパターンに前提のデータが無いと言う(tmp_path):
    xts = copy.deepcopy(XTS)
    del xts["items"][1]["precondition"]
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    assert any("XT-02" in m and "前提のデータ" in m for l, m in lv(root, "LV2", "warn"))


def test_A1_総合_1_つのパターンに同じ業務の相反する終わりを並べるとエラー_手順の通らない業務の終わりは数えない(tmp_path):
    sts = copy.deepcopy(STS)
    sts["items"][0]["patterns"] = [{"id": "P1", "name": "全部", "outcomes": ["BP-01#OC-1", "BP-01#OC-2", "BP-02#OC-1"],
                                    "steps": [{"flow": "BP-01-S02", "step": "注文を登録する", "expected": ["受注が 1 件確定になる"]}]}]
    root = make(tmp_path, **{f"{D}/06-tests/system-tests.yaml": sts})
    assert any("BP-01#OC-1" in m and "BP-01#OC-2" in m for l, m in lv(root, "LV3", "error"))
    rows = {r["target"]: r for r in LC.derive(repo(root)) if r["level"] == "総合"}
    assert rows["BP-02#OC-1"]["lack"]                    # BP-02 の手順を 1 つも通らない
    assert any("BP-02#OC-1" in m and "手順" in m for l, m in lv(root, "LV3", "warn"))


def test_A2_内部結合は_links_に書いたつなぎだけを確かめたと数え_両方を含むだけは未確認と別に数える(tmp_path, capsys):
    its = copy.deepcopy(ITS)
    del its["items"][0]["patterns"][0]["links"]
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its})
    rows = {r["target"]: r for r in LC.derive(repo(root)) if r["level"] == "内部結合"}
    r = rows["SC-01→SC-02"]
    assert r["covered_by"] == [] and r["unconfirmed"] == ["IT-01"] and not r["lack"]
    got = [(l, c) for l, c, w, m in LC.check(repo(root)) if c.startswith("LV1")]
    assert ("warn", "LV1.未確認") in got and not any(c == "LV1" for _, c in got)
    assert ("error", "LV1") in [(l, c) for l, c, w, m in graded(LC.check(repo(root), "spec"), "spec") if c.startswith("LV1")]
    LC.main(["--root", str(root), "--counts"])
    out = capsys.readouterr().out
    assert "未確認" in out and "| 内部結合 | 2 | 0 | 2 | 0 | 0 | 0 |" in out


def test_B1_業務をまたぐ受け渡しと同じ手順の中の機能どうしを_CRUD_で渡すデータのある組だけ求める(tmp_path):
    br = copy.deepcopy(BR)
    br["processes"][1]["flow"][1]["fn"] = ["FN-004", "FN-005"]          # 同じ手順に 2 つの機能
    funcs = copy.deepcopy(FUNCS)
    funcs["items"].append({"id": "FN-005", "name": "請求書送付"})
    crud = {"items": [{"fn": "FN-003", "entity": "出荷指示", "ops": "CR"}, {"fn": "FN-004", "entity": "出荷指示", "ops": "R"},
                      {"fn": "FN-004", "entity": "請求", "ops": "C"}, {"fn": "FN-005", "entity": "請求", "ops": "R"},
                      {"fn": "FN-001", "entity": "受注", "ops": "C"}, {"fn": "FN-002", "entity": "受注", "ops": "R"}]}
    root = make(tmp_path, **{f"{R}/02-business/business-requirements.yaml": br, f"{D}/01-functions/functions.yaml": funcs,
                             f"{D}/04-data/crud.yaml": crud})
    rows = {r["target"]: r for r in LC.derive(repo(root)) if r["level"] == "内部結合"}
    assert "BP-01→BP-02: FN-003→FN-004" in rows and not rows["BP-01→BP-02: FN-003→FN-004"].get("optional")
    assert "BP-02: FN-004→FN-005" in rows and not rows["BP-02: FN-004→FN-005"].get("optional")
    assert rows["BP-01: FN-001→FN-003"].get("optional")   # FN-001 が書き FN-003 が読むデータが CRUD に無い → 要らない（情報）
    assert any("FN-001→FN-003" in m for l, c, w, m in LC.check(repo(root)) if l == "info" and c.startswith("LV1"))


def test_B1_メニューの画面との行き来は求めない(tmp_path):
    scr = copy.deepcopy(SCREENS)
    scr["items"].append({"id": "SC-09", "name": "メニュー（社内）", "fn": ["FN-001"], "next": ["SC-01"]})
    scr["items"][0]["next"] = ["SC-02", "SC-09"]
    root = make(tmp_path, **{f"{D}/02-screens/screens.yaml": scr})
    rows = {r["target"]: r for r in LC.derive(repo(root)) if r["level"] == "内部結合"}
    assert rows["SC-09→SC-01"].get("optional") and rows["SC-01→SC-09"].get("optional")
    assert not rows["SC-01→SC-02"].get("optional")


def test_B5_理由が_なし_や短い語の除外は外さず_外した観点は数と表に出す(tmp_path, capsys):
    xts = copy.deepcopy(XTS)
    xts["not_needed"] = [{"target": "IF-02", "reason": "なし"}, {"target": "IF-01#再送", "reason": "-"},
                         {"target": "IF-01#件数", "reason": "1 回の件数が 1 件に決まっている（DC-012）"}]
    xts["items"][0]["patterns"] = [p for p in xts["items"][0]["patterns"] if p["aspect"] not in ("再送", "件数")]
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    rows = {r["target"]: r for r in LC.derive(repo(root)) if r["level"] == "外部結合"}
    assert not rows["IF-02"]["excluded"] and "再送" in rows["IF-01"]["lack"] and "件数" not in rows["IF-01"]["lack"]
    warns = [m for l, m in lv(root, "LV2", "warn")]
    assert any("IF-02" in m and "理由" in m and "なし" in m for m in warns)
    LC.main(["--root", str(root), "--counts"])
    assert "| 外部結合 | 2 | 1 | 0 | 1 | 1 | 0 |" in capsys.readouterr().out   # 足りない 1（IF-01 の再送）・外した 1（IF-01#件数）


def test_B5_模擬の理由が_なし_だけなら言う(tmp_path):
    xts = copy.deepcopy(XTS)
    xts["partners"][1] |= {"environment": "模擬", "reason": "なし"}
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    assert any("IF-02" in m and "模擬" in m for l, m in lv(root, "LV2", "warn"))


def test_B6_原本が読めないと_読めないと言って止める_設計の機能が無ければ見ていないと言う(tmp_path, capsys):
    root = make(tmp_path)
    (root / f"{D}/01-functions/functions.yaml").write_text("items: [\n  - {id: FN-001\n", encoding="utf-8")
    assert LC.main(["--root", str(root), "--check"]) == 1
    assert "読めない" in capsys.readouterr().out
    (root / f"{D}/01-functions/functions.yaml").unlink()
    assert LC.main(["--root", str(root), "--check"]) == 0
    assert "見ていない" in capsys.readouterr().out


def test_B7_自動の再送をしない_IF_には再送を求めない():
    assert "再送" not in LC.needs_of({"id": "IF-08", "method": "API", "retry": {"times": 0, "interval": "なし（自動の再送はしない）"}})
    assert "再送" in LC.needs_of({"id": "IF-01", "method": "API", "retry": {"times": 3, "interval": "5 分"}})
    assert "再送" in LC.needs_of({"id": "IF-01", "method": "API", "retry": {"times": "3 回", "interval": "5 分"}})


def test_B8_相手の窓口と日程も見る_未定なら問合せの番号を求める(tmp_path):
    xts = copy.deepcopy(XTS)
    del xts["partners"][0]["window"]
    xts["partners"][1]["schedule"] = "未定"
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    warns = [m for l, m in lv(root, "LV2", "warn")]
    assert any("IF-01" in m and "窓口" in m for m in warns)
    assert any("IF-02" in m and "日程" in m and "問合せ" in m for m in warns)
    xts["partners"][1]["schedule"] = "未定（INQ-201 の回答待ち）"
    xts["partners"][0]["window"] = "発注元の物流部"
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    assert not [m for l, m in lv(root, "LV2", "warn") if "窓口" in m or "日程" in m]


def test_B9_総合_通っていない業務フローの分岐を情報で数える(tmp_path, capsys):
    sts = copy.deepcopy(STS)
    sts["items"][0]["patterns"] = sts["items"][0]["patterns"][:1]       # 与信を超える枝を通るパターンを外す
    sts["items"].append({"id": "ST-02", "name": "断る", "processes": ["BP-01"], "viewpoints": [], "scenarios": [],
                         "patterns": [{"id": "P1", "name": "断る", "outcomes": ["BP-01#OC-2"],
                                       "steps": [{"flow": "BP-01-S02", "step": "注文を登録する", "expected": ["受注が 1 件登録になる"]}]}]})
    root = make(tmp_path, **{f"{D}/06-tests/system-tests.yaml": sts})
    infos = [m for l, m in lv(root, "LV3", "info")]
    assert any("BP-01-S03" in m and "超える" in m and "分岐" in m for m in infos)
    LC.main(["--root", str(root), "--counts"])
    assert "通っていない分岐（情報）" in capsys.readouterr().out


def test_B3_外部結合を飛ばしたら_未実施_N_本を終わりの要約と_CI_の要約に出す(tmp_path):
    summary = tmp_path / "summary.md"
    os.environ["GITHUB_STEP_SUMMARY"] = str(summary)
    try:
        p = run_external(tmp_path, None)
    finally:
        del os.environ["GITHUB_STEP_SUMMARY"]
    assert "外部結合 未実施 1 本" in p.stdout
    assert "外部結合 未実施 1 本" in summary.read_text(encoding="utf-8")


def test_B3_数の表に外部結合の未実施を出す_相手と回した記録が無いパターンは全部未実施(tmp_path, capsys):
    LC.main(["--root", str(make(tmp_path)), "--counts"])
    assert "外部結合 未実施 9 本" in capsys.readouterr().out    # XT-01 の 6 ＋ XT-02 の 3


# ── build の二重の輪（loop_check）: @外部結合 は tests/external だけ・@総合 は結び付けを求めない（rev103 B2・B4・C1） ──
TAGGED = """# language: ja
機能: 受注

  シナリオ: 受注を登録する
    もし 受注を登録する
    ならば 確定になる

  @外部結合
  シナリオ: 倉庫へ出荷指示を送る
    もし 出荷指示を送る
    ならば 相手が取り込む

  @総合
  シナリオ: 受注から請求まで
    もし 通しで回す
    ならば 請求書が届く
"""


def _tagged_repo(tmp_path, ext_dir):
    import loop_check
    from test_loop_check import RED, commit, git, inner_red, lock, green
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "docs: 凍結した仕様", {"specs/features/sales/access.feature": TAGGED, "src/app/__init__.py": ""})
    git(tmp_path, "switch", "-q", "-c", "build/2026-12-25-access")
    steps = ("from pytest_bdd import scenario\n\n\n@scenario('sales/access.feature', '受注を登録する')\ndef test_a():\n    pass\n")
    ext = ("from pytest_bdd import scenario\n\n\n@scenario('sales/access.feature', '倉庫へ出荷指示を送る')\ndef test_b():\n    pass\n")
    commit(tmp_path, "test: 赤 シナリオ access", {"tests/steps/access/test_access_steps.py": steps,
                                                 f"{ext_dir}/access/test_access_partner.py": ext}, RED)
    inner_red(tmp_path)
    lock(tmp_path)
    green(tmp_path)
    return loop_check.check(tmp_path, "main")


def test_B2_外部結合のシナリオを_tests_steps_に結び付けても数えず_DL5(tmp_path):
    res = _tagged_repo(tmp_path, "tests/steps")
    msgs = [i["msg"] for i in res["items"] if i["code"] == "DL5" and i["kind"] == "error"]
    assert any("倉庫へ出荷指示を送る" in m and "tests/external" in m for m in msgs)


def test_B4_総合のシナリオは結び付けを求めず_総合_未実施として別に数える(tmp_path):
    import loop_check
    res = _tagged_repo(tmp_path, "tests/external")
    assert res["ok"], res["items"]
    assert res["pending_system"] == ["sales/access.feature: 受注から請求まで"]
    assert "総合 未実施 1 本" in loop_check.to_markdown(res)


def test_C1_tests_external_だけを変えたコミットでも_DL5_を見る(tmp_path):
    import loop_check
    from test_loop_check import commit, git
    _tagged_repo(tmp_path, "tests/external")
    base = git(tmp_path, "rev-parse", "HEAD")
    commit(tmp_path, "test: 外部結合の結び付けを外す", {"tests/external/access/test_access_partner.py": "x = 1\n"})
    assert any(i["code"] == "DL5" for i in loop_check.check(tmp_path, base)["items"])   # この 1 本だけの範囲でも見る


def test_B10_段の原本の前に凍結した仕様の_build_は止めず_後に凍結した仕様は止める(tmp_path, capsys):
    """build の入口（--build）は、凍結した仕様（最後の spec/vN）に段の原本（外部結合・総合）が 1 つも無ければ、
    この検査の入る前の作り方で凍結した仕様とみなし、数を出して進める。原本があれば設計の承認と同じ重さで止める。"""
    from test_loop_check import commit, git
    its = copy.deepcopy(ITS)
    del its["items"][0]["patterns"][0]["links"]                        # 通るかは未確認が 2 行（設計の承認ではエラー）
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its,
                             f"{D}/06-tests/external-tests.yaml": None, f"{D}/06-tests/system-tests.yaml": None})
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "docs: 凍結")
    git(root, "tag", "spec/v1")
    assert LC.main(["--root", str(root), "--check", "--build"]) == 0
    out = capsys.readouterr().out
    assert "spec/v1" in out and "止めない" in out and "LV1" in out
    commit(root, "docs: 段の原本", {f"{D}/06-tests/external-tests.yaml": yaml.safe_dump(XTS, allow_unicode=True),
                                   f"{D}/06-tests/system-tests.yaml": yaml.safe_dump(STS, allow_unicode=True)})
    git(root, "tag", "spec/v2")
    assert LC.main(["--root", str(root), "--check", "--build"]) == 1


# ── 2 回目の独立のレビュー（D1・D2・E1） ──
def _ran(xts, rec):
    xts = copy.deepcopy(xts)
    for t in xts["items"]:
        for p in t["patterns"]:
            p["ran"] = [rec]
    return xts


def test_D1_済みに数えるのは日付と合格のある本物の記録だけ_不合格と記録の不足を別に出す(tmp_path, capsys):
    # 日付のキーは date（on は書けるキーに無い）
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": _ran(XTS, {"with": "本物", "date": "2027-09-10", "result": "不合格"})})
    LC.main(["--root", str(root), "--counts"])
    assert "外部結合 未実施 0 本・不合格 9 本・記録の不足 0 本" in capsys.readouterr().out
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": _ran(XTS, {"with": "本物"})})
    LC.main(["--root", str(root), "--counts"])
    assert "外部結合 未実施 0 本・不合格 0 本・記録の不足 9 本" in capsys.readouterr().out
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": _ran(XTS, {"with": "本物", "date": "2027-09-10", "result": "合格"})})
    LC.main(["--root", str(root), "--counts"])
    assert "外部結合 未実施 0 本・不合格 0 本・記録の不足 0 本" in capsys.readouterr().out
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": _ran(XTS, {"with": "模擬", "date": "2027-09-10", "result": "合格"})})
    LC.main(["--root", str(root), "--counts"])
    assert "外部結合 未実施 9 本" in capsys.readouterr().out                      # 模擬は済みに数えない


def test_D1_回した記録の知らないキーと値は誤り(tmp_path):
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": _ran(XTS, {"with": "本番", "on": "2027-09-10", "result": "OK"})})
    errs = [m for l, m in lv(root, "LV2", "error")]
    assert sum("ran" in m and "with" in m and "本番" in m for m in errs) == 9
    assert sum("ran" in m and "result" in m and "OK" in m for m in errs) == 9
    assert sum("ran" in m and "知らないキー" in m and "on" in m for m in errs) == 9
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": _ran(XTS, {"with": "本物", "date": "9 月 10 日", "result": "合格"})})
    assert sum("日付" in m and "9 月 10 日" in m for l, m in lv(root, "LV2", "error")) == 9


def test_D2_前か後の機能が業務の表に書かない組は_CRUD_では決められないので要る行に残す(tmp_path):
    br = copy.deepcopy(BR)
    br["processes"][0]["flow"].insert(2, {"id": "BP-01-S02b", "kind": "system", "actor": "AR-01", "means": "auto", "fn": "FN-005",
                                          "step": "販売許可を確かめる"})
    funcs = copy.deepcopy(FUNCS)
    funcs["items"].append({"id": "FN-005", "name": "販売許可確認"})
    crud = {"items": [{"fn": "FN-001", "entity": "受注", "ops": "C"}, {"fn": "FN-005", "entity": "販売許可", "ops": "R"},
                      {"fn": "FN-003", "entity": "出荷指示", "ops": "CR"}]}
    root = make(tmp_path, **{f"{R}/02-business/business-requirements.yaml": br, f"{D}/01-functions/functions.yaml": funcs,
                             f"{D}/04-data/crud.yaml": crud})
    rows = {r["target"]: r for r in LC.derive(repo(root)) if r["level"] == "内部結合"}
    assert not rows["BP-01: FN-001→FN-005"]["optional"] and not rows["BP-01: FN-005→FN-003"]["optional"]


def test_E1_内部結合の数と表は_links_の申告であって手順との照合はしていないと書く(tmp_path, capsys):
    LC.main(["--root", str(make(tmp_path)), "--counts"])
    out = capsys.readouterr().out
    assert "つなぎを申告した（手順との照合はしていない）" in out and "| 確かめた |" not in out
    import design_books as DB
    from test_level_books import model
    _, _, note = DB.view_rows(model(), "it_links")
    assert "申告" in note and "手順との照合はしていない" in note


def _hand_ran(tmp_path, ran_text: str) -> pathlib.Path:
    """外部結合の原本を、人が手で書いた形の文字の YAML で置く（safe_dump を通さない。キーに引用符が付かず、日付は date 型で読まれる）。"""
    xts = copy.deepcopy(XTS)
    for x in xts["items"]:
        for pat in x["patterns"]:
            pat["ran"] = "RAN_HERE"
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    f = root / D / "06-tests/external-tests.yaml"
    text = f.read_text(encoding="utf-8")
    assert "ran: RAN_HERE" in text
    f.write_text(text.replace("ran: RAN_HERE", f"ran: {ran_text}"), encoding="utf-8")
    return root


def test_D1_手で書いた原本の回した記録を読む_日付は_date_型でも済みに数える(tmp_path, capsys):
    root = _hand_ran(tmp_path, "[{with: 本物, date: 2027-09-10, result: 合格, by: SH-12}]")
    LC.main(["--root", str(root), "--counts"])
    assert "外部結合 未実施 0 本・不合格 0 本・記録の不足 0 本" in capsys.readouterr().out
    assert [m for l, m in lv(root, "LV2", "error") if "ran" in m] == []


def test_D1_手で書いた原本の_on_は知らないキーとして止め_date_が無いと言う(tmp_path):
    root = _hand_ran(tmp_path, "[{with: 本物, on: 2027-09-10, result: 合格}]")
    errs = [m for l, m in lv(root, "LV2", "error") if "ran" in m]
    assert len([m for m in errs if "知らないキー「on」" in m]) == 9 and len([m for m in errs if "の date（回した日付）" in m]) == 9 and len(errs) == 18


def test_手順は文の_list_だけ_手順の中に書いた_links_は数えない(tmp_path):
    # 決め（2026-12-25）: 手順は文の list にし、links はシナリオかパターンの側に書く（テストの証跡の入口と同じ受け取り方）
    its = copy.deepcopy(ITS)
    pat = its["items"][0]["patterns"][0]
    pat["steps"] = [{"step": "数量 1 で登録する", "links": pat.pop("links")}]
    rows = [r for r in LC.derive(repo(make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its}))) if r["level"] == "内部結合"]
    assert rows and all("IT-01" not in r["covered_by"] for r in rows)
    assert any("IT-01" in r["unconfirmed"] for r in rows)


# ── 3 回目の見直し: 回した記録は書いた順。いちばん下が今の状態。上の行の誤りも済みに数えない ──
REC = lambda result=None, date=None, w="本物": {k: v for k, v in {"with": w, "date": date, "result": result}.items() if v is not None}


def _ran_errors(tmp_path, rows):
    xts = copy.deepcopy(XTS)
    xts["items"] = xts["items"][:1]
    xts["items"][0]["patterns"] = xts["items"][0]["patterns"][:1]
    xts["items"][0]["patterns"][0]["ran"] = rows
    return [m for l, m in lv(make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts}), "LV2", "error") if "ran" in m]


@pytest.mark.parametrize("rows, line", [
    ([REC("合格", "2027-09-10"), REC("不合格", "2027-09-10")], None),       # 同じ日の合格 → 不合格: 今は不合格
    ([REC("合格", "2027-09-10"), REC("不合格")], 2),                         # 合格の後の日付の無い不合格
    ([REC("合格", "2027-09-10"), REC(None, "2027-09-11")], 2),               # 合格の後の結果の無い記録
    ([REC("合格", "2027-13-45")], 1),                                      # 実在しない日付
    ([REC("合格", "2027-09-11"), REC("合格", "2027-09-10")], 2),             # 日付が前の行より戻る
    ([REC("合格", "2027-09-10", "模擬"), REC("合格")], 2),                   # 模擬の行も同じ形を求める（いちばん下は日付が無い）
])
def test_回した記録の並び_いちばん下が合格で全部の行が正しい形のときだけ済み(tmp_path, rows, line):
    assert LC.run_state({"ran": rows}) != "済み"
    errs = _ran_errors(tmp_path, rows)
    if line is None:
        assert LC.run_state({"ran": rows}) == "不合格" and errs == []
    else:
        assert errs and all(f"ran の {line} 行目" in m for m in errs)


def test_回した記録の並び_同じ日に何度も回しても_いちばん下が今の状態(tmp_path):
    rows = [REC("不合格", "2027-09-10"), REC("合格", "2027-09-10")]
    assert LC.run_state({"ran": rows}) == "済み" and _ran_errors(tmp_path, rows) == []


def test_回した記録の並びを乱数で作り_最後の本物が合格で全部の行が正しい形のときだけ済み():
    import datetime
    import random
    rnd = random.Random(20261225)
    days = ["2027-09-08", "2027-09-09", "2027-09-10", "2027-09-11", "2027-02-30", "2027-13-45", None, datetime.date(2027, 9, 10)]
    def ok_day(d):
        try:
            return d if isinstance(d, datetime.date) else datetime.date.fromisoformat(d)
        except (TypeError, ValueError):
            return None
    done = 0
    for _ in range(3000):
        rows = [REC(rnd.choice(["合格", "不合格", None]), rnd.choice(days), rnd.choice(["本物", "本物", "模擬"])) for _ in range(rnd.randint(1, 5))]
        dates = [ok_day(r.get("date")) for r in rows]
        well = all(d is not None for d in dates) and all(r.get("result") for r in rows) and all(a <= b for a, b in zip(dates, dates[1:]))
        real = [r for r in rows if r["with"] == "本物"]
        want = well and bool(real) and real[-1]["result"] == "合格"
        assert (LC.run_state({"ran": rows}) == "済み") == want, rows
        done += want
    assert done > 50     # 済みになる並びも十分に出ている


def test_回した記録_引用符の無い時刻つきの日付は行の誤りにし_日付だけの行と混ざっても落ちない(tmp_path, capsys):
    root = _hand_ran(tmp_path, "[{with: 本物, date: 2027-09-10, result: 合格}, {with: 本物, date: 2027-09-10 10:00:00, result: 合格}]")
    errs = [m for l, m in lv(root, "LV2", "error") if "ran" in m]
    assert len(errs) == 9 and all("ran の 2 行目" in m and "時刻" in m for m in errs)
    assert LC.main(["--root", str(root), "--counts"]) == 0
    assert "記録の不足 9 本" in capsys.readouterr().out


def test_回した記録_知らないキーは原本に書いた字を言う(tmp_path):
    root = _hand_ran(tmp_path, "[{with: 本物, on: 2027-09-10, result: 合格, no: 1}]")
    errs = [m for l, m in lv(root, "LV2", "error") if "ran" in m]
    assert any("知らないキー「on」" in m for m in errs) and any("知らないキー「no」" in m for m in errs) and not any("True" in m or "False" in m for m in errs)


# ---------------------------------------------------------------- 段を返す所（1 つ。design_books・wbs_plan・test_trace・level_cover と証跡が呼ぶ）
def test_段を返す所_外部結合の原本がある案件では_結合テストの原本は全部内部結合():
    lv = LC.scenario_levels(ITS, XTS)
    assert [t["id"] for t in lv["内部結合"]] == ["IT-01"]   # 外部 IF は模擬でつなぐ
    assert [t["id"] for t in lv["外部結合"]] == ["XT-01", "XT-02"] and lv["moved"] == [] and lv["errors"] == []


def test_段を返す所_前の版の形_外部結合の原本が無ければ_外部_IF_を通る結合テストを外部結合に数え_移すよう知らせる():
    its = {"items": [ITS["items"][0], {"id": "IT-02", "name": "受注の確定", "fn": ["FN-001"], "patterns": []}]}
    lv = LC.scenario_levels(its, None)
    assert [t["id"] for t in lv["内部結合"]] == ["IT-02"] and [t["id"] for t in lv["外部結合"]] == ["IT-01"]
    assert lv["moved"] == [("IT-01", ["IF-01"])] and lv["errors"] == []


def test_段を返す所_同じ_ID_が両方の原本にあれば外部結合の原本を採り_誤りで知らせる():
    xts = copy.deepcopy(XTS)
    xts["items"].append({"id": "IT-01", "name": "移した", "interfaces": ["IF-01"], "patterns": []})
    lv = LC.scenario_levels(ITS, xts)
    assert "IT-01" not in [t["id"] for t in lv["内部結合"]] and lv["外部結合"][-1]["name"] == "移した"
    assert any("IT-01" in e and "external-tests.yaml" in e for e in lv["errors"])


def test_前の版の形の案件は_外部_IF_の観点を前の結合テストで足りたことにせず_原本が無い行と移す先を言う(tmp_path):
    """前の版の IT を外部結合に数えるのは、仕様書・WBS・実績の本数のため。観点が足りたことには数えない（決め 2026-12-25）。"""
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": None})
    rows = LC.derive(repo(root))
    r = next(r for r in rows if r["level"] == "外部結合" and r["target"] == "IF-01")
    assert r["covered_by"] == [] and r["lack"] == ["シナリオ"]
    msgs = [m for l, m in lv(root, "LV2", "warn")]
    assert any("行要る" in m and "IT-01" in m and "external-tests.yaml" in m and "ran ごと移す" in m for m in msgs), msgs


def _old_its(n=9, ran=True, level=True):
    """お試し案件の形: 外部 IF のある IT が n 件。level: 外部結合 と、相手と回した記録（ran）つき。"""
    rec = [{"with": "本物", "date": "2027-09-10", "result": "合格"}] if ran else None
    items = []
    for k in range(1, n + 1):
        it = {"id": f"IT-{k:02d}", "name": f"連携 {k}", "fn": ["FN-003"], "interfaces": ["IF-01" if k % 2 else "IF-02"],
              "patterns": [{"id": "P1", "name": "送る", "steps": ["送る"], "expected": [f"相手の取込の件数が {k} 行"], **({"ran": rec} if rec else {})}]}
        if level:
            it["level"] = "外部結合"
        items.append(it)
    return {"items": items}


def test_段を返す所_前の版の形の_level_外部結合_と外部_IF_の_IT_を全部外部結合に数え_実績も数える(tmp_path):
    its = _old_its()
    its["items"].append({"id": "IT-10", "name": "相手の代わりでつなぐ", "fn": ["FN-003"], "interfaces": ["IF-01"], "level": "内部結合", "patterns": []})
    its["items"].append({"id": "IT-11", "name": "外部 IF は無いが外部結合", "fn": ["FN-003"], "level": "外部結合", "patterns": []})
    lv_ = LC.scenario_levels(its, None)
    assert [t["id"] for t in lv_["外部結合"]] == [f"IT-{k:02d}" for k in range(1, 10)] + ["IT-11"]
    assert [t["id"] for t in lv_["内部結合"]] == ["IT-10"] and len(lv_["moved"]) == 10 and lv_["errors"] == []
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": None, f"{D}/06-tests/integration-tests.yaml": _old_its()})
    assert len(LC.run_states(repo(root))["済み"]) == 9   # 前の版の IT の ran も外部結合の実績として数える
    msg = next(m for l, m in lv(root, "LV2", "warn") if "ran ごと移す" in m)
    assert all(f"IT-{k:02d}" in msg for k in range(1, 10)), msg


def test_段を返す所_外部結合の原本がある案件では_level_外部結合_の移し残しは誤り_外部_IF_だけの_IT_は並べて知らせる():
    its = {"items": [
        {"id": "IT-01", "name": "倉庫へ送る（移し残し）", "interfaces": ["IF-01"], "level": "外部結合", "patterns": []},
        {"id": "IT-02", "name": "倉庫へ送る（2 本目。移していない）", "interfaces": ["IF-01"], "patterns": []},
        {"id": "IT-03", "name": "模擬でつなぐ", "interfaces": ["IF-02"], "level": "内部結合", "patterns": []}]}
    lv_ = LC.scenario_levels(its, XTS)   # IF-01 の 1 本目は XT-01 に移した
    assert any("IT-01" in e and "移し残し" in e for e in lv_["errors"])
    assert [i for i, _ in lv_["mock"]] == ["IT-02"]   # level の無い外部 IF の IT（止めない。模擬でつなぐ内部結合ならこのままでよい）
    assert "IT-02" in [t["id"] for t in lv_["内部結合"]] and "IT-03" in [t["id"] for t in lv_["内部結合"]]


def test_段を返す所_知らない_level_は誤り(tmp_path):
    its = {"items": [{"id": "IT-01", "name": "x", "interfaces": ["IF-01"], "level": "外部", "patterns": []}]}
    assert any("IT-01" in e and "外部" in e for e in LC.scenario_levels(its, XTS)["errors"])
    root = make(tmp_path, **{f"{D}/06-tests/integration-tests.yaml": its})
    assert any("IT-01" in m for m in found(root, "LV1", level="error"))
    mock = {"items": [{"id": "IT-02", "name": "y", "interfaces": ["IF-01"], "patterns": []}]}
    (tmp_path / "b").mkdir()
    root2 = make(tmp_path / "b", **{f"{D}/06-tests/integration-tests.yaml": mock})
    assert any("IT-02" in m and "模擬" in m for m in found(root2, "LV1", level="info"))
