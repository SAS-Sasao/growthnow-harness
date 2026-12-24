"""外部結合の相手の模擬（tools/partner_mock.py）のテスト。

オーナー（2026-12-25）「今回のお試し案件は外部システムと接続は出来ないからシナリオ作るまでになる気がする ※moc作ってテストしてもいいけど」。
統括の決め: 相手の模擬を外部 IF の原本（DOC-D15・D25）から作り、異常・遅延・再送・文字コードの崩れを起こせる形にする。
模擬で済んだ数と、本物の相手でまだ回していない数を隠さず出す。方法の台帳は MT-TS-16。
"""
import copy
import json
import os
import pathlib
import subprocess
import sys

import yaml

import partner_mock as PM
from test_level_cover import D, IFS, XTS, LC, found, make, repo

FILE_RECV = {"id": "IF-03", "name": "在庫受信", "partner": "倉庫管理システム", "direction": "受ける", "method": "CSV のファイル（SFTP の口から取る）",
             "format": "Shift_JIS の CSV。見出しの行あり", "frequency": "15 分ごと",
             "fields": [{"name": "ITEM_CD", "type": "string(13)", "required": True}, {"name": "QTY", "type": "int", "required": True}],
             "errors": [{"when": "同じファイルがもう一度置かれた", "action": "読み飛ばす"}], "retry": {"times": 3, "interval": "1 分"}}
API_SEND = {"id": "IF-04", "name": "与信照会", "partner": "与信の会社", "direction": "送る", "method": "API（HTTPS・JSON）", "path": "/credit/check",
            "fields": [{"name": "customer", "type": "string(10)"}, {"name": "amount", "type": "int"}],
            "errors": [{"when": "相手が時間切れ", "action": "再送に回す"}], "retry": {"times": 2, "interval": "10 秒"}}


def ifs(*more):
    d = copy.deepcopy(IFS)
    d["items"] += [copy.deepcopy(x) for x in more]
    return d


def test_外部_IF_の方式から模擬の種類を決め_要る観点ごとに起こすことを並べる():
    got = {p["id"]: p for p in PM.plan(ifs(FILE_RECV, API_SEND)["items"])}
    assert got["IF-01"]["mock"] == "sftp" and got["IF-03"]["mock"] == "sftp" and got["IF-04"]["mock"] == "wiremock"
    assert {c["aspect"] for c in got["IF-03"]["cases"]} >= {"正常", "形式", "文字コード", "件数", "二重", "相手の異常", "再送"}
    assert {c["aspect"] for c in got["IF-04"]["cases"]} >= {"正常", "形式", "相手の異常", "再送"}
    assert all(c["how"] for p in got.values() for c in p["cases"])   # どう起こすかを 1 行で


def test_受ける_IF_の見本のファイル_正常は読め_文字コードの崩れは読めず_二重は同じ中身(tmp_path):
    PM.write(tmp_path, ifs(FILE_RECV)["items"])
    d = tmp_path / "IF-03"
    ok = (d / "normal.csv").read_bytes().decode("shift_jis")
    assert ok.splitlines()[0] == "ITEM_CD,QTY" and len(ok.splitlines()) > 1
    try:
        (d / "broken-encoding.csv").read_bytes().decode("shift_jis")
        decoded = True
    except UnicodeDecodeError:
        decoded = False
    assert not decoded
    assert (d / "duplicate-1.csv").read_bytes() == (d / "duplicate-2.csv").read_bytes()
    assert len((d / "empty.csv").read_bytes().decode("shift_jis").splitlines()) == 1   # 見出しだけ
    wrong = (d / "wrong-format.csv").read_bytes().decode("shift_jis").splitlines()[1]
    assert wrong.count(",") != 1   # 項目の数が違う


def test_API_の相手は_WireMock_の対応で正常_遅延_接続断_N_回失敗の後の成功を返す(tmp_path):
    PM.write(tmp_path, ifs(API_SEND)["items"])
    maps = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((tmp_path / "wiremock/mappings").glob("IF-04-*.json"))]
    resp = [m["response"] for m in maps]
    assert any(r.get("status") == 200 for r in resp)
    assert any(r.get("fault") == "CONNECTION_RESET_BY_PEER" for r in resp)
    assert any(r.get("fixedDelayMilliseconds", 0) >= 30000 for r in resp)
    retry = [m for m in maps if m.get("scenarioName")]
    assert len(retry) == 2 + 1 and retry[-1]["response"]["status"] == 200   # 決めた回数だけ失敗し、その後に通る
    assert all(m["request"]["urlPath"] == "/credit/check" for m in maps)


def test_compose_は版を固定し_模擬と遅延の道具を_IF_ごとに起こせる(tmp_path):
    PM.write(tmp_path, ifs(FILE_RECV, API_SEND)["items"])
    comp = yaml.safe_load((tmp_path / "compose.yaml").read_text(encoding="utf-8"))
    images = [s["image"] for s in comp["services"].values()]
    assert all("latest" not in i and (":" in i.split("/")[-1] or "@sha256:" in i) for i in images)
    assert {"wiremock", "sftp", "toxiproxy"} <= set(comp["services"])
    tox = json.loads((tmp_path / "toxiproxy.json").read_text(encoding="utf-8"))
    assert {p["name"] for p in tox} >= {"IF-01", "IF-03", "IF-04"}   # 遅延・切断は IF ごとの口に挟む
    assert "確かめられないこと" in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_模擬で済んだ数と本物の相手でまだ回していない数を段ごとの表に出す(tmp_path, capsys):
    xts = copy.deepcopy(XTS)
    pats = xts["items"][0]["patterns"]
    pats[0]["ran"] = [{"with": "模擬", "on": "2027-08-01", "result": "合格"}, {"with": "本物", "on": "2027-09-10", "result": "合格"}]
    pats[1]["ran"] = [{"with": "模擬", "on": "2027-08-01", "result": "合格"}]
    pats[2]["mock_only"] = "相手の検証環境では外字の見本が作れない（相手の仕様書の写しで確かめる）"
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    c = LC.run_counts(repo(root))["外部結合"]
    total = sum(len(t["patterns"]) for t in xts["items"])
    assert c["模擬で済んだ"] == 1 and c["本物で済んだ"] == 1 and c["模擬だけと決めた"] == 1
    assert c["本物でまだ"] == total - 1 - 1
    LC.main(["--root", str(root), "--counts"])
    out = capsys.readouterr().out
    assert "模擬で済んだ" in out and "本物でまだ" in out
    assert any("本物の相手でまだ" in m for m in found(root, "LV2"))   # 隠さず出す


def test_回した記録の相手と結果は決めた語だけ_模擬だけの理由が無いと警告(tmp_path):
    xts = copy.deepcopy(XTS)
    pats = xts["items"][0]["patterns"]
    pats[0]["ran"] = [{"with": "試し", "on": "2027-08-01", "result": "よい"}]
    pats[1]["mock_only"] = ""
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    errs = found(root, "LV2", level="error")
    assert any("試し" in m for m in errs) and any("よい" in m for m in errs)
    assert any("mock_only" in m for m in found(root, "LV2", level="warn"))


def test_外部結合のテストは模擬の相手でも回る(tmp_path):
    t = tmp_path / "tests/external/x/test_x.py"
    t.parent.mkdir(parents=True)
    t.write_text("def test_x():\n    assert True\n", encoding="utf-8")
    (tmp_path / "tests/conftest.py").write_text((pathlib.Path(__file__).resolve().parents[1] / "conftest.py").read_text(encoding="utf-8"),
                                                encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "EXTERNAL_IF_MODE"} | {"EXTERNAL_IF_MODE": "mock"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rs", str(tmp_path / "tests")], cwd=tmp_path,
                       capture_output=True, text=True, env=env)
    assert "1 passed" in r.stdout, r.stdout


def test_CLI_は原本から模擬を書き出す(tmp_path):
    root = make(tmp_path, **{f"{D}/03-interfaces/interfaces.yaml": ifs(FILE_RECV, API_SEND)})
    assert PM.main(["--root", str(root), "write"]) == 0
    out = root / "tests/external/mocks"
    assert (out / "compose.yaml").exists() and (out / "IF-03/normal.csv").exists()
    assert PM.main(["--root", str(root), "plan"]) == 0


def test_文字コードが原本で決まっていないときは仮と出し_平均の件数を上限と読まない(tmp_path):
    undecided = dict(FILE_RECV, id="IF-05", format="仮。文字コード・区切りは連携の口の仕様書に合わせる", frequency="15 分ごと。1 日平均 60 件")
    limited = dict(FILE_RECV, id="IF-06", format="UTF-8 の CSV。1 回の上限 500 件")
    got = {p["id"]: p for p in PM.plan([undecided, limited, FILE_RECV])}
    assert got["IF-05"]["encoding"] == "utf-8" and not got["IF-05"]["encoding_decided"]
    assert got["IF-03"]["encoding"] == "shift_jis" and got["IF-03"]["encoding_decided"]
    PM.write(tmp_path, [undecided, limited])
    assert len((tmp_path / "IF-05/many.csv").read_text(encoding="utf-8").splitlines()) - 1 == PM.OVER_LIMIT
    assert len((tmp_path / "IF-06/many.csv").read_text(encoding="utf-8").splitlines()) - 1 == 501
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "IF-05" in readme and "文字コードが原本で決まっていない" in readme


def test_模擬の像は全部_digest_で固定し_道具の表にライセンスと最後の更新を持つ():
    """同じ物で何度でも回せるように、版の名前だけでなく digest で固定する。更新が止まった物を既定にしないよう、確かめた日を残す。"""
    assert all("@sha256:" in i for i in PM.IMAGES.values())
    assert set(PM.TOOLS) == set(PM.IMAGES)
    for name, row in PM.TOOLS.items():
        assert row["license"] and row["last_update"] and row["checked"], name
