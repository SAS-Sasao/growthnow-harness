"""外部結合の相手の模擬（tools/partner_mock.py）のテスト。

模擬は外部 IF の原本（DOC-D15・D25）から作る。原本に無い値は「仮」と出し、模擬で回した分が、どの道からも本物の相手で済んだ分に数えられないことを確かめる。
方法の台帳は MT-TS-16。
"""
import copy
import itertools
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest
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


def ran(w, result="合格", date="2027-08-01"):
    return {"with": w, "date": date, "result": result}


def test_模擬で済んだ数と本物の相手でまだ回していない数を段ごとの表に出す(tmp_path, capsys):
    xts = copy.deepcopy(XTS)
    pats = xts["items"][0]["patterns"]
    pats[0]["ran"] = [ran("模擬"), ran("本物", date="2027-09-10")]
    pats[1]["ran"] = [ran("模擬")]
    pats[2]["ran"] = [ran("模擬"), ran("模擬", "不合格")]
    pats[3]["mock_only"] = "相手の検証環境では上限の件数を出せない（相手の仕様書の写しで確かめる）"
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    total = sum(len(t["patterns"]) for t in xts["items"])
    assert LC.main(["--root", str(root), "--counts"]) == 0
    out = capsys.readouterr().out
    assert f"外部結合 未実施 {total - 1} 本・不合格 0 本" in out          # 模擬だけと決めた分も、本物で回すまで未実施のまま
    assert f"模擬で合格 1 本・模擬で不合格 1 本・記録が読めない 0 本・模擬でもまだ {total - 3} 本" in out
    assert "模擬だけと決めた 1 本" in out
    assert any("本物の相手でまだ" in m and f"{total - 1} 本" in m for m in found(root, "LV2", level="info"))   # 隠さず出す


@pytest.mark.parametrize("rows", [None, [{"with": "ここに回した相手を書く", "date": "2027-09-10", "result": "ここに結果を書く"}]])
def test_模擬の記録も決めも無い案件では_未実施の内訳を足さない(tmp_path, capsys, rows):
    """空の雛形のように、相手も結果もまだ書いていない行は、模擬の記録に数えない（書き方の誤りは LV2 のエラーが言う）。"""
    xts = copy.deepcopy(XTS)
    if rows:
        xts["items"][0]["patterns"][0]["ran"] = rows
    LC.main(["--root", str(make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})), "--counts"])
    assert "内訳" not in capsys.readouterr().out


def test_回した記録の相手と結果は決めた語だけ_模擬だけの理由が無いと警告(tmp_path):
    xts = copy.deepcopy(XTS)
    pats = xts["items"][0]["patterns"]
    pats[0]["ran"] = [ran("試し", "よい")]
    for p, why in zip(pats[1:4], ("", "なし", "無理")):
        p["mock_only"] = why
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    errs = found(root, "LV2", level="error")
    assert any("試し" in m for m in errs) and any("よい" in m for m in errs)
    assert sum("mock_only" in m for m in found(root, "LV2", level="warn")) == 3
    assert LC.mock_counts(repo(root))["模擬だけと決めた"] == 0


class Docs:
    """原本を置かずに数え方だけを回す口（level_cover は d(名前) だけを使う）。"""

    def __init__(self, xts, items=None):
        self.docs = {"external-tests.yaml": xts, "interfaces.yaml": {"items": items or IFS["items"]}}

    def d(self, name):
        return self.docs.get(name) or {}


REAL_ENVS = ("相手の検証環境", "本番の相手")
ENVS = (*REAL_ENVS, "模擬", "モック", "", None)          # None は相手と環境の行が無い
RANS = {"無し": [], "模擬": [ran("模擬")], "本物": [ran("本物")], "本物の後に模擬": [ran("本物"), ran("模擬")],
        "模擬の後に本物": [ran("模擬"), ran("本物")], "本物の不合格の後に模擬の合格": [ran("本物", "不合格"), ran("模擬")],
        "相手の欠け": [{"date": "2027-08-01", "result": "合格"}], "別の語": [ran("本番")], "本物と別の語": [ran("本物"), ran("モック")]}


def test_済みになるのは_通す外部_IF_が全部本物の環境で_本物の合格の記録があるときだけ():
    """環境 2 本・記録・模擬だけの決めの組み合わせを全部作り、模擬で回した分が済みに数えられる道が無いことを確かめる。"""
    done = 0
    for e1, e2, (name, rows), only in itertools.product(ENVS, ENVS, RANS.items(), (False, True)):
        pat = {"id": "P1", "name": "x", "aspect": "正常", "expected": ["1 行"], "ran": copy.deepcopy(rows)}
        if only:
            pat["mock_only"] = "相手の検証環境では上限の件数を出せない"
        xts = {"partners": [{"interface": i, "environment": e} for i, e in (("IF-01", e1), ("IF-02", e2)) if e is not None],
               "items": [{"id": "XT-01", "interfaces": ["IF-01", "IF-02"], "patterns": [pat]}]}
        st = LC.run_states(Docs(xts))
        assert sum(map(len, st.values())) == 1
        want = e1 in REAL_ENVS and e2 in REAL_ENVS and name in ("本物", "本物の後に模擬", "模擬の後に本物")
        assert bool(st["済み"]) == want, (e1, e2, name, only)
        done += want
    assert done == 2 * 2 * 3 * 2


def test_環境が模擬の外部_IF_に本物の記録があれば止める(tmp_path):
    xts = copy.deepcopy(XTS)
    xts["partners"][0] |= {"environment": "模擬", "reason": "相手が検証環境を出せない（INQ-012 の回答）"}
    xts["items"][0]["patterns"][0]["ran"] = [ran("本物")]
    xts["items"][1]["patterns"][0]["ran"] = [ran("本物")]           # IF-02 は相手の検証環境なので、止めない
    root = make(tmp_path, **{f"{D}/06-tests/external-tests.yaml": xts})
    errs = [m for m in found(root, "LV2", level="error") if "本物" in m]
    assert len(errs) == 1 and "XT-01" in errs[0] and "IF-01" in errs[0] and "模擬" in errs[0]


def test_通す外部_IF_の無いシナリオの本物の記録は_済みに数えない():
    xts = {"partners": [], "items": [{"id": "XT-01", "patterns": [{"id": "P1", "ran": [ran("本物")]}]}]}
    assert LC.run_states(Docs(xts))["記録の不足"] == ["XT-01 P1"]


def test_未実施の内訳を足すと未実施の数になり_仮の値のある模擬で合格した数も出す():
    pats = [{"id": f"P{i}", "ran": r} for i, r in enumerate(copy.deepcopy(list(RANS.values())), 1)]
    xts = {"partners": [{"interface": "IF-03", "environment": "相手の検証環境"}],
           "items": [{"id": "XT-01", "interfaces": ["IF-03"], "patterns": pats}]}
    for itf, kari in ((DECIDED, 0), (dict(DECIDED, format="CSV"), 1)):
        docs = Docs(xts, [itf])
        n = LC.mock_counts(docs)
        assert sum(n[k] for k in ("模擬で合格", "模擬で不合格", "記録が読めない", "模擬でもまだ")) == len(LC.run_states(docs)["未実施"])
        assert n["模擬で合格"] == 1 and n["仮の値のある模擬で合格"] == kari
        assert (f"仮に置いた値のある外部 IF を通る {kari} 本" in LC.run_line(docs)) == bool(kari)


def run_mock(tmp_path, mode, body="def test_x():\n    assert True\n\n\ndef test_y():\n    assert False\n"):
    t = tmp_path / "tests/external/x/test_x.py"
    t.parent.mkdir(parents=True)
    t.write_text(body, encoding="utf-8")
    (tmp_path / "tests/test_inner.py").write_text("def test_z():\n    assert True\n", encoding="utf-8")
    (tmp_path / "tests/conftest.py").write_text((pathlib.Path(__file__).resolve().parents[1] / "conftest.py").read_text(encoding="utf-8"),
                                                encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\ntestpaths = ['tests']\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "EXTERNAL_IF_MODE"} | {"EXTERNAL_IF_MODE": mode, "GITHUB_STEP_SUMMARY": str(tmp_path / "sum.md")}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rs", "tests"], cwd=tmp_path,
                       capture_output=True, text=True, env=env, timeout=120)
    f = tmp_path / "sum.md"
    return r.stdout, f.read_text(encoding="utf-8") if f.exists() else ""


def test_外部結合のテストは模擬の相手でも回り_本物で済んだと読めない要約を出す(tmp_path):
    out, summary = run_mock(tmp_path, "mock")
    assert "2 passed" in out and "1 failed" in out, out
    for text in (out, summary):
        assert "外部結合 模擬の相手で回した 2 本（合格 1 本・不合格 1 本）" in text and "本物の相手では未実施" in text


@pytest.mark.parametrize("mode", ["MOCK", "模擬", "stub", "yes"])
def test_知らない相手の指定では外部結合を回さない(tmp_path, mode):
    out, _ = run_mock(tmp_path, mode)
    assert "2 skipped" in out and "模擬の相手で回した" not in out, out


def test_CLI_は原本から模擬を書き出す(tmp_path):
    root = make(tmp_path, **{f"{D}/03-interfaces/interfaces.yaml": ifs(FILE_RECV, API_SEND)})
    assert PM.main(["--root", str(root), "write"]) == 0
    out = root / "tests/external/mocks"
    assert (out / "IF-03/normal.csv").exists() and not (out / "compose.yaml").exists()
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


# ── 原本に無い値は「仮」と出す。決まっている・いないの組み合わせを全部作って照らす ──
DECIDED = {"id": "IF-03", "name": "在庫受信", "direction": "受ける", "method": "ファイル（SFTP）",
           "format": "CSV。Shift_JIS。見出しの行あり。改行は CRLF。1 回の上限 500 件", "fields": FILE_RECV["fields"], "retry": {"times": 3}}
NOISE = "1 日平均 60 件"      # 上限ではない件数


def assumed(itf):
    return {a["item"] for a in PM.plan([itf])[0]["assumed"]}


def test_受けるファイルの_IF_で原本に無い値だけを仮と出す_全部の組み合わせ():
    parts = {"ファイルの形": "CSV", "文字コード": "Shift_JIS", "見出しの行": "見出しの行あり", "改行コード": "改行は CRLF", "件数の上限": "1 回の上限 500 件"}
    for on in itertools.product((False, True), repeat=len(parts) + 2):
        have = dict(zip([*parts, "項目の型", "向き"], on))
        itf = {"id": "IF-09", "name": "x", "method": "ファイル（SFTP）", "format": "。".join([parts[k] for k in parts if have[k]] + [NOISE]),
               "fields": [{"name": "A", "type": "int"} if have["項目の型"] else {"name": "A"}]}
        itf["direction"] = "受ける" if have["向き"] else "受ける（か双方向）"
        assert assumed(itf) == {k for k, v in have.items() if not v}, itf


def test_呼ぶ_API_の_IF_で原本に無い値だけを仮と出す_全部の組み合わせ():
    for path, verb, js, times, limit, fields in itertools.product((False, True), repeat=6):
        itf = {"id": "IF-09", "name": "x", "direction": "送る", "method": "API（HTTPS" + ("・POST" if verb else "") + ("・JSON" if js else "") + "）",
               "note": "1 回の上限 500 件" if limit else NOISE, "retry": {"times": 2} if times else {"interval": "1 分"},
               "fields": [{"name": "A", "type": "int"}] if fields else []} | ({"path": "/a"} if path else {})
        want = {"エラーの番号", "時間切れの長さ", "応答の項目"} | {k for k, v in {"パス": path, "メソッド": verb, "本文の形": js, "再送の回数": times,
                                                         "件数の上限": limit, "項目": fields}.items() if not v}
        assert assumed(itf) == want, itf


@pytest.mark.parametrize("change, item", [
    ({"format": DECIDED["format"] + "。文字コードは UTF-8 か Shift_JIS か未定"}, "文字コード"),
    ({"format": "仮。" + DECIDED["format"]}, "文字コード"),
    ({"format": DECIDED["format"].replace("Shift_JIS", "EBCDIC")}, "文字コード"),
    ({"format": DECIDED["format"].replace("CSV", "固定長")}, "ファイルの形"),
    ({"format": DECIDED["format"].replace("CSV", "CSV か TSV")}, "ファイルの形"),
    ({"format": DECIDED["format"].replace("1 回の上限 500 件", "上限は未定。60 件")}, "件数の上限"),
    ({"format": DECIDED["format"].replace("1 回の上限 500 件", "毎日 18 時まで。60 件")}, "件数の上限"),
    ({"format": DECIDED["format"].replace("1 回の上限 500 件", "1 回の上限 1 万件")}, "件数の上限"),
    ({"format": DECIDED["format"] + "。1 日の最大 10,000 件"}, "件数の上限"),
    ({"method": "MQ", "format": "電文"}, "模擬の種類"),
    ({"method": "HTTPS でファイルを取る"}, "模擬の種類"),
    ({"method": ""}, "模擬の種類"),
    ({"direction": ""}, "向き"),
    ({"fields": []}, "項目"),
    ({"fields": [{"name": "A", "type": "日付"}]}, "項目の型"),
    ({"fields": [{"name": "A", "type": "date"}]}, "項目の型"),      # 日付の並べ方（YYYY-MM-DD か YYYYMMDD か）は型だけでは決まらない
])
def test_決まっているように見えて決まっていない書き方も仮と出す(change, item):
    assert assumed(DECIDED) == set()
    assert item in assumed(DECIDED | change)


def test_再送の回数が_1_つに決まらないときは数字をつなげて読まない(tmp_path):
    itf = dict(API_SEND, retry={"times": "2〜3 回"})
    assert "再送の回数" in assumed(itf)
    PM.write(tmp_path, [itf])
    assert len(list((tmp_path / "wiremock/mappings").glob("IF-04-retry-*.json"))) <= 4


def test_仮の数を_CLI_と_README_に_IF_ごとと合計で出す(tmp_path, capsys):
    root = make(tmp_path, **{f"{D}/03-interfaces/interfaces.yaml": {"items": [DECIDED, dict(DECIDED, id="IF-07", format="CSV。Shift_JIS")]}})
    for cmd in ("plan", "write"):
        assert PM.main(["--root", str(root), cmd]) == 0
        out = capsys.readouterr().out
        assert "仮に置いた値 3 件（外部 IF 2 本のうち 1 本）" in out and "見出しの行" in out and "件数の上限" in out, out
    readme = (root / "tests/external/mocks/README.md").read_text(encoding="utf-8")
    assert "仮に置いた値 3 件（外部 IF 2 本のうち 1 本）" in readme
    assert re.search(r"\| IF-07 \| 件数の上限 \| [^|]+ \| [^|]+ \|", readme) and "| IF-03 |" not in readme


def test_README_の_IF_ごとの見出しの仮は_数えた仮と食い違わない(tmp_path):
    """API の JSON は UTF-8 と決まっている（RFC 8259 8.1）。見出しにだけ仮と出て、数に入らない物を作らない。"""
    called = dict(API_SEND, id="IF-08", direction="受ける")
    sjis = dict(API_SEND, id="IF-09", note="文字コードは Shift_JIS")
    plans = PM.write(tmp_path, [DECIDED, dict(DECIDED, id="IF-07", format="CSV"), API_SEND, called, sjis])
    heads = {ln.split()[1]: ln for ln in (tmp_path / "README.md").read_text(encoding="utf-8").splitlines() if ln.startswith("### ")}
    assert {i for i, h in heads.items() if "仮" in h} == {p["id"] for p in plans if "文字コード" in {a["item"] for a in p["assumed"]}} == {"IF-07", "IF-09"}
    assert "Toxiproxy" in heads["IF-04"] and "Toxiproxy" not in heads["IF-08"]      # 相手から呼ばれる API に、間の代理の口は無い


# ── 起こし方に書いた物が、作った物の中に全部ある ──
def test_起こし方に書いた見本と要求の頭は_全部作られている(tmp_path):
    api = dict(API_SEND, note="1 回の上限 20 件。文字コード UTF-8")
    called = dict(api, id="IF-08", direction="受ける")
    plans = PM.plan([FILE_RECV, api, called])
    PM.write(tmp_path, [FILE_RECV, api, called])
    seen = 0
    for p in plans:
        for c in p["cases"]:
            for name in re.findall(r"[\w-]+\.(?:csv|tsv|json)", c["how"]):
                assert (tmp_path / p["id"] / name).exists(), (p["id"], name)
                seen += 1
            for case in re.findall(r"X-Mock-Case: (\w+)", c["how"]):
                maps = [json.loads(f.read_text(encoding="utf-8")) for f in (tmp_path / "wiremock/mappings").glob(f"{p['id']}-*.json")]
                assert any((m["request"].get("headers") or {}).get("X-Mock-Case") == {"equalTo": case} for m in maps), case
                seen += 1
    assert seen >= 12
    many = json.loads((tmp_path / "wiremock/mappings/IF-04-many.json").read_text(encoding="utf-8"))
    assert len(many["response"]["jsonBody"]) == 21


@pytest.mark.parametrize("typ, ok", [
    ("string(1)", r".{1}"), ("string(4)", r".{1,4}"), ("string(13)", r".{1,13}"), ("int", r"\d+"), ("integer(3)", r"\d{1,3}"),
    ("decimal(5,2)", r"\d{1,3}(\.\d{1,2})?"), ("date", r"\d{4}-\d{2}-\d{2}"), ("enum(登録,確定)", r"登録|確定")])
def test_正常の見本の値は_項目の型と桁に収まる(tmp_path, typ, ok):
    PM.write(tmp_path, [dict(DECIDED, fields=[{"name": "A", "type": typ}])])
    for name in ("normal.csv", "many.csv"):
        rows = (tmp_path / "IF-03" / name).read_bytes().decode("shift_jis").splitlines()[1:]
        assert rows and all(re.fullmatch(ok, r) for r in rows), (typ, name, rows[:3])


# ── 置き場の守りと作り直し ──
def test_固定の合言葉の置き場は_手元からだけつなげ_置き場に書く利用者を選べる(tmp_path):
    PM.write(tmp_path, ifs(FILE_RECV, API_SEND)["items"])
    comp = yaml.safe_load((tmp_path / "compose.yaml").read_text(encoding="utf-8"))
    ports = [x for s in comp["services"].values() for x in s["ports"]]
    assert ports and all(x.startswith("127.0.0.1:") for x in ports)
    assert "${MOCK_UID:-1000}" in comp["services"]["sftp"]["command"]   # 送る IF の置き場に書けるよう、手元の利用者の番号に合わせる


def test_作り直すと_前に作って今は要らない物だけを消し_人が足した物は残す(tmp_path):
    PM.write(tmp_path, [FILE_RECV, dict(API_SEND, retry={"times": 3})])
    hand = tmp_path / "IF-03/hand.csv"
    hand.write_text("x\n", encoding="utf-8")
    PM.write(tmp_path, [dict(API_SEND, retry={"times": 1})])
    assert sorted(f.name for f in (tmp_path / "wiremock/mappings").glob("IF-04-retry-*")) == ["IF-04-retry-1.json", "IF-04-retry-2.json"]
    assert hand.exists() and not (tmp_path / "IF-03/normal.csv").exists()


def test_外部_IF_が_1_本も無ければ_何も書かずに知らせる(tmp_path, capsys):
    root = make(tmp_path, **{f"{D}/03-interfaces/interfaces.yaml": {"items": []}})
    assert PM.main(["--root", str(root), "write"]) == 1
    assert "外部 IF" in capsys.readouterr().out and not (root / "tests/external/mocks").exists()


def test_模擬だけの理由の項目に日本語の見出しがある():
    import render
    assert render.LABELS.get("mock_only")


def test_compose_は_人がいない間の守りが認める_docker_の下に置き_見本の置き場を正しく指す(tmp_path):
    """docker compose に渡せるのは、案件の根・docker/・.devcontainer/ のファイルだけ（.claude/hooks/_unattended.py）。守りは変えずに、置き場を合わせる。"""
    root = make(tmp_path, **{f"{D}/03-interfaces/interfaces.yaml": ifs(FILE_RECV, API_SEND)})
    assert PM.main(["--root", str(root), "write"]) == 0
    f = root / PM.COMPOSE
    assert PM.COMPOSE.startswith("docker/")
    comp = yaml.safe_load(f.read_text(encoding="utf-8"))
    vols = [v.split(":")[0] for s in comp["services"].values() for v in s["volumes"]]
    assert len(vols) == 4 and all(v.startswith("../") for v in vols)
    for v in vols:
        got = (f.parent / v).resolve()
        assert got.exists() and got.is_relative_to((root / PM.OUT).resolve()), v
    readme = (root / PM.OUT / "README.md").read_text(encoding="utf-8")
    assert f"docker compose -f {PM.COMPOSE} up -d" in readme


def test_手引きの_docker_compose_の置き場は_道具の置き場と同じ():
    root = pathlib.Path(__file__).resolve().parents[2]
    for rel in (".claude/rules/testing.md", ".claude/skills/build-loop/SKILL.md", ".claude/skills/design-docs/references/schemas.md"):
        text = (root / rel).read_text(encoding="utf-8")
        got = set(re.findall(r"docker compose -f (\S+partner\S*|\S*mocks\S*)", text))
        assert got == {PM.COMPOSE}, rel


def test_像の版は道具の中でなく表に持つ():
    assert "@sha256:" not in pathlib.Path(PM.__file__).read_text(encoding="utf-8")


# ── 作った模擬は、原本から作り直した物と同じか（手で期待に合わせて書き換えた模擬を通さない） ──
def mocked(tmp_path, *more):
    root = make(tmp_path, **{f"{D}/03-interfaces/interfaces.yaml": ifs(*(more or (FILE_RECV, API_SEND)))})
    assert PM.main(["--root", str(root), "write"]) == 0
    return root


def drift(root):
    """案件の検査（spec_check。CI と、担当が終わるときの検査が回す）が出す、模擬の食い違いのエラー。"""
    import spec_check
    rep = spec_check.run(root, None, False)
    return [i["msg"] for i in rep.items if i["level"] == "error" and "模擬" in i["msg"] and "作り直" in i["msg"]]


def test_作ったままの模擬は検査を通り_模擬を作っていない案件には何も言わない(tmp_path):
    (tmp_path / "a").mkdir()
    assert drift(make(tmp_path / "a")) == []
    (tmp_path / "b").mkdir()
    root = mocked(tmp_path / "b")
    assert drift(root) == [] and PM.main(["--root", str(root), "check"]) == 0


@pytest.mark.parametrize("rel", ["IF-03/normal.csv", "IF-03/many.csv", "wiremock/mappings/IF-04-normal.json", "toxiproxy.json", "README.md", ".made",
                                 ".gitignore", ".gitattributes", "compose"])
def test_手で書き換えた模擬はエラー(tmp_path, rel):
    root = mocked(tmp_path)
    f = root / PM.COMPOSE if rel == "compose" else root / PM.OUT / rel
    f.write_bytes(f.read_bytes().replace(b"\n", b"\nX", 1) if f.read_bytes().count(b"\n") > 1 else f.read_bytes() + b"X\n")
    got = drift(root)
    assert len(got) == 1 and f.name in got[0], got
    assert PM.main(["--root", str(root), "check"]) == 1


def test_模擬の一覧に手の物を足しても消しても通さない(tmp_path):
    """一覧に載った物は指紋から外れるので、一覧そのものも原本と照らす。"""
    root = mocked(tmp_path)
    made = root / PM.OUT / ".made"
    keep = made.read_text(encoding="utf-8")
    made.write_text(keep + "IF-03/hand.csv\n", encoding="utf-8")
    assert drift(root)
    made.write_text(keep.replace("IF-03/normal.csv\n", ""), encoding="utf-8")
    assert drift(root)
    made.unlink()
    assert drift(root)


def test_アプリが取り込んで消した見本は通し_対応や口の設定が無ければエラー(tmp_path):
    root = mocked(tmp_path)
    (root / PM.OUT / "IF-03/normal.csv").unlink()
    assert drift(root) == []
    (root / PM.OUT / "wiremock/mappings/IF-04-normal.json").unlink()
    assert drift(root)


# 置き場の中身は、道具が作り直した物と「ファイルの集まりごと」照らす
@pytest.mark.parametrize("rel", ["wiremock/mappings/zz.json", "wiremock/mappings/.zz.json", "wiremock/mappings/sub/zz.json", "wiremock/__files/body.json", "wiremock/extensions/x.jar",
                                 "IF-03/normal2.csv", "IF-03/done/normal.csv", "IF-99/normal.csv", "extra.json", "conftest.py"])
def test_道具が作っていない物が置き場にあればエラー(tmp_path, rel):
    root = mocked(tmp_path)
    f = root / PM.OUT / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("手で期待に合わせた中身\n", encoding="utf-8")
    got = drift(root)
    assert len(got) == 1 and rel in got[0], got
    assert PM.main(["--root", str(root), "check"]) == 1


def test_置き場の中のフォルダを外へのリンクに替えた物もエラー(tmp_path):
    root = mocked(tmp_path)
    maps = root / PM.OUT / "wiremock/mappings"
    maps.rename(tmp_path / "elsewhere")
    maps.symlink_to(tmp_path / "elsewhere")
    (tmp_path / "elsewhere/zz.json").write_text("{}", encoding="utf-8")
    assert drift(root)


def test_受ける_IF_の置き場の中のリンクと_compose_だけ残る形もエラー(tmp_path):
    for n in ("a", "b"):
        (tmp_path / n).mkdir()
    root = mocked(tmp_path / "a")
    (root / PM.OUT / "IF-03/done").symlink_to(tmp_path)
    assert "IF-03/done" in drift(root)[0]
    root = mocked(tmp_path / "b")
    (root / PM.OUT).rename(tmp_path / "gone")
    assert drift(root)


def test_作った跡をどう消しても_残った見本と対応を照らす(tmp_path):
    """印・README・compose・口の設定・手引きのどれを消しても（全部の組み合わせ）、模擬が残る限りエラー。"""
    marks = [PM.OUT + "/.made", PM.OUT + "/README.md", PM.COMPOSE, PM.OUT + "/toxiproxy.json", PM.OUT + "/.gitignore", PM.OUT + "/.gitattributes"]
    for n, gone in enumerate(itertools.product((False, True), repeat=len(marks))):
        if not any(gone):
            continue
        d = tmp_path / str(n)
        d.mkdir()
        root = mocked(d, FILE_RECV)
        for rel, x in zip(marks, gone):
            if x:
                (root / rel).unlink()
        assert PM.drift(repo(root)), gone


def test_取り込んだ見本を移した物は_作った見本と中身が同じときだけ通す(tmp_path):
    root = mocked(tmp_path)
    d = root / PM.OUT / "IF-03"
    (d / "done").mkdir()
    (d / "normal.csv").rename(d / "done/normal_20270102.csv")
    (d / "empty.csv").rename(d / "empty.csv.done")
    assert drift(root) == []
    (d / "done/normal_20270102.csv").write_text("x\n", encoding="utf-8")
    assert drift(root)


def test_別の外部_IF_の見本や_ほかの種類の置き場へ移した物は通さない(tmp_path):
    root = mocked(tmp_path, FILE_RECV, API_SEND, dict(API_SEND, id="IF-08", direction="受ける"))
    out = root / PM.OUT
    body = (out / "IF-03/normal.csv").read_bytes()
    for rel in ("wiremock/mappings/normal.csv", "IF-08/normal.csv"):
        (out / rel).write_bytes(body)
        assert drift(root), rel
        (out / rel).unlink()
    (out / "IF-08/request-normal.json").unlink()      # 相手から呼ばれる API の見本は、アプリが取り込んで消す物ではない
    assert drift(root)


def test_送る_IF_の置き場にアプリが置いた物は_照らす相手にしない(tmp_path):
    root = mocked(tmp_path)
    (root / PM.OUT / "IF-01/out.csv").write_text("x\n", encoding="utf-8")
    assert drift(root) == []


def test_道具を使わずに手で_README_だけを置いた案件には何も言わない(tmp_path):
    root = make(tmp_path)
    (root / PM.OUT).mkdir(parents=True)
    (root / PM.OUT / "README.md").write_text("手で書いた\n", encoding="utf-8")
    assert drift(root) == []


def test_原本を変えたら_作り直すまでエラー(tmp_path):
    root = mocked(tmp_path)
    f = root / D / "03-interfaces/interfaces.yaml"
    f.write_text(yaml.safe_dump(ifs(dict(FILE_RECV, format="Shift_JIS の CSV。見出しの行なし"), API_SEND), allow_unicode=True), encoding="utf-8")
    assert drift(root)
    assert PM.main(["--root", str(root), "write"]) == 0
    assert drift(root) == []


def test_アプリが置いた物と移した見本は_Git_にも確定にも入れない(tmp_path):
    import test_lock
    root = mocked(tmp_path)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / PM.OUT / "IF-03/done").mkdir()
    for rel in ("IF-01/out_20270102.csv", "IF-03/done/normal.csv", "IF-03/normal.csv.done"):
        (root / PM.OUT / rel).write_text("x\n", encoding="utf-8")
    assert [f for f in test_lock.lock_files(root) if f.startswith(PM.OUT)] == []
    (root / PM.OUT / "wiremock/mappings/zz.json").write_text("{}", encoding="utf-8")
    assert [f for f in test_lock.lock_files(root) if f.startswith(PM.OUT)] == [f"{PM.OUT}/wiremock/mappings/zz.json"]


# ── compose はほかの案件とぶつからない ──
def compose_of(tmp_path, project, name="c"):
    d = tmp_path / name
    PM.write(d, ifs(FILE_RECV, API_SEND)["items"], project=project)
    return yaml.safe_load((d / "compose.yaml").read_text(encoding="utf-8"))


def test_compose_の組の名前は案件ごとに違い_口は案件で変えられ_127_0_0_1_は変えられない(tmp_path):
    rows = [{"name": "販売管理", "repo": "a/sales"}, {"name": "在庫管理", "repo": "a/stock"}, {"name": "販売管理"}, {"name": "在庫管理"}, {"name": "販売管理", "repo": "b/sales"}]
    names = [compose_of(tmp_path, x, f"c{i}")["name"] for i, x in enumerate(rows)]
    assert len(set(names)) == len(rows) and all(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", n) for n in names), names
    assert compose_of(tmp_path, rows[0], "again")["name"] == names[0]
    ports = [x for s in compose_of(tmp_path, rows[0], "p")["services"].values() for x in s["ports"]]
    got = [re.fullmatch(r"127\.0\.0\.1:\$\{(MOCK_PORT_\w+):-(\d+)\}:\d+", x) for x in ports]
    assert ports and all(got), ports
    assert len({m.group(1) for m in got}) == len({m.group(2) for m in got}) == len(ports)
    readme = (tmp_path / "p/README.md").read_text(encoding="utf-8")
    assert all(m.group(1) in readme for m in got)


def test_外部_IF_を削除にしても_後ろの口の番号は変わらない():
    rows = [DECIDED, dict(DECIDED, id="IF-07"), dict(DECIDED, id="IF-08")]
    before = {p["id"]: p["port"] for p in PM.plan(rows)}
    after = {p["id"]: p["port"] for p in PM.plan([rows[0], dict(rows[1], status="削除"), rows[2]])}
    assert after == {k: v for k, v in before.items() if k != "IF-07"}


# ── API のパスは、WireMock の対応の書き方に合わせる ──
def request_of(tmp_path, path, **more):
    PM.write(tmp_path, [dict(API_SEND, path=path, **more)])
    return json.loads((tmp_path / "wiremock/mappings/IF-04-normal.json").read_text(encoding="utf-8"))["request"]


@pytest.mark.parametrize("path, want", [
    ("/orders", {"urlPath": "/orders"}),
    ("/v1/orders:cancel", {"urlPath": "/v1/orders:cancel"}),
    ("/orders/{id}", {"urlPathTemplate": "/orders/{id}"}),
    ("/orders/{order-id}/lines/{注文番号}", {"urlPathTemplate": "/orders/{order-id}/lines/{注文番号}"}),
    ("/orders/{id}.json", {"urlPathTemplate": "/orders/{id}.json"}),
    ("/x?kind=1", {"urlPath": "/x", "queryParameters": {"kind": {"equalTo": "1"}}}),
    ("/x/{id}?kind=1&day={day}", {"urlPathTemplate": "/x/{id}", "queryParameters": {"kind": {"equalTo": "1"}, "day": {"matches": ".+"}}}),
    ("https://api.example.com/v1/x", {"urlPath": "/v1/x"}),
    ("GET /a", {"urlPath": "/a", "method": "GET"}),
])
def test_読めるパスは_WireMock_の対応に直す(tmp_path, path, want):
    got = request_of(tmp_path, path)
    assert got == {"method": "ANY"} | want
    assert "パス" not in assumed(dict(API_SEND, path=path))


@pytest.mark.parametrize("path", ["/orders/:id", "/orders/<id>", "/orders/[id]", "/a*", "/a/**", "/a/{+rest}", "/a{?q}", "/a/{x*}", "/a/{b", "/a/b}", "/a/{}", "orders",
                                  "/a と /b", "/a, /b", "/a（仮）", "未定", "/a#b", "/a//b", "/a?x", "/a?x=1&x=2", "/a?x=%20", "https://api.example.com", "/a b", "/a/../b"])
def test_読めないパスは仮と出し_そのままの字を対応に入れない(tmp_path, path):
    assert "パス" in assumed(dict(API_SEND, path=path))
    assert request_of(tmp_path, path) == {"method": "ANY", "urlPath": "/IF-04"}


def test_パスの前のメソッドが方式と食い違えば仮():
    assert "メソッド" in assumed(dict(API_SEND, method="API（HTTPS・POST・JSON）", path="GET /a"))
    assert "メソッド" not in assumed(dict(API_SEND, method="API（HTTPS・GET・JSON）", path="GET /a"))


def test_同じ要求になる_API_が_2_本あれば_見分けられないと出す():
    def two(a, b):
        return [{x["item"] for x in p["assumed"]} for p in PM.plan([dict(API_SEND, path=a), dict(API_SEND, id="IF-05", path=b)])]
    for a, b in (("/a", "/a"), ("/a/{id}", "/a/b"), ("/a/{x}", "/a/{y}")):
        assert all("要求の見分け" in x for x in two(a, b)), (a, b)
    for a, b in (("/a", "/b"), ("/a/{id}", "/a"), ("GET /a", "POST /a")):
        assert not any("要求の見分け" in x for x in two(a, b)), (a, b)


# ── 読んだ値と仮の値は、合わせて漏れも重なりも無い。原本の値を機械で変えて、黙って決める所が 0 であることを照らす（K182） ──
FILE_ITEMS = {"模擬の種類", "向き", "受け渡しの手段", "文字コード", "ファイルの形", "見出しの行", "改行コード", "項目", "項目の型", "件数の上限"}
API_ITEMS = {"模擬の種類", "向き", "呼ぶ側", "文字コード", "本文の形", "項目", "項目の型"}


def values(itf):
    """(読んだ値 {項目: 値}, 仮の項目の集まり)。同じ項目が両方に出たら失敗。"""
    p = PM.plan([itf])[0]
    got, kari = {x["item"]: x["value"] for x in p["read"]}, {x["item"] for x in p["assumed"]}
    assert not set(got) & kari, (itf, set(got) & kari)
    assert all(x["source"] for x in p["read"]), p["read"]
    return got, kari


def check(itf, item, truth, items):
    """truth が None なら仮。値なら、その値を読んだか、仮と出したか。黙って違う値に決めていれば失敗。"""
    got, kari = values(itf)
    assert items <= set(got) | kari, (itf, items - set(got) - kari)
    if truth is None:
        assert item in kari, (itf, item, got.get(item))
    else:
        assert got.get(item) == truth, (itf, item, got.get(item), truth)


# 項目 → [(原本の書き方, 読むべき値。1 つに決まらない・道具で作れない物は None)]
WAYS = {
    "文字コード": [("Shift_JIS", "shift_jis"), ("SJIS", "shift_jis"), ("Shift-JIS", "shift_jis"), ("Ｓｈｉｆｔ＿ＪＩＳ", "shift_jis"), ("CP932", "cp932"), ("EUC-JP", "euc_jp"),
              ("UTF-8（BOM なし）", "utf-8"), ("UTF-8（BOM あり）", "utf-8-sig"), ("UTF-8 BOM つき", "utf-8-sig"), ("BOM 付きの UTF-8", "utf-8-sig"),
              ("UTF-8", None), ("UTF-8 BOM", None), ("UTF-16", None), ("EBCDIC", None), ("EUC-KR", None), ("EUC", None), ("Shift_JIS-2004", None), ("Shift_JISX0213", None),
              ("ISO-2022-JP", None), ("Shift_JIS か UTF-8", None), ("Shift_JIS または CP932", None), ("Shift_JIS 以外", None), ("Shift_JIS ではない", None),
              ("Shift_JIS（BOM あり）", None), ("文字コードは相手に合わせる", None)],
    "ファイルの形": [("CSV", "CSV"), ("TSV", "TSV"), ("CSV（区切りはタブ）", "CSV（区切りはタブ）"), ("タブ区切りの CSV", "CSV（区切りはタブ）"), ("カンマ区切りの CSV", "CSV"),
               ("ＣＳＶ", "CSV"), ("CSV（区切りはセミコロン）", None), ("CSV（区切りは |）", None), ("パイプ区切りの CSV", None), ("CSV か TSV", None), ("CSV（月末だけ TSV）", None),
               ("TSV（区切りはカンマ）", None), ("固定長", None), ("XML", None), ("CSV を ZIP で固めた物", None), ("CSV ではない", None), ("Excel", None)],
    "見出しの行": [("見出しの行あり", "あり"), ("見出しの行なし", "なし"), ("ヘッダーあり", "あり"), ("ヘッダ行は無い", "なし"), ("見出し付き", "あり"), ("見出しの行は 2 行あり", None),
              ("見出しの行は付けない", None), ("締め日だけ見出しの行あり", None), ("見出しの行ありとは限らない", None), ("見出しの行あり、見出しの行なし", None), ("見出しの行は相手に合わせる", None)],
    "改行コード": [("改行は CRLF", "CRLF"), ("改行は CR+LF", "CRLF"), ("改行は CR/LF", "CRLF"), ("改行は CR LF", "CRLF"), ("改行は CR＋LF", "CRLF"), ("改行は LF", "LF"), ("改行コード: LF", "LF"),
              ("改行は CR", "CR"), ("改行は CRLF か LF", None), ("改行は LF ではない", None), ("改行は LF 以外", None), ("改行なし", None), ("改行は Windows の形", None), ("CREDIT の区分", None)],
    "件数の上限": [("1 回の上限 5 件", "5 件"), ("最大 1,000 件", "1,000 件"), ("1 ファイル 5 件まで", "5 件"), ("5 行以内", "5 件"), ("件数の上限は 5 件", "5 件"), ("上限 １０ 件", "10 件"),
              ("1 日の上限 5 件", None), ("毎月の上限 5 件", None), ("1 万 500 件まで", None), ("上限 1 万件", None), ("上限 5〜10 件", None), ("約 5 件まで", None), ("許すエラーは 5 件まで", None),
              ("上限 5 件、上限 9 件", None), ("上限 0 件", None), ("上限 2,000,000 件", None), ("1 日平均 60 件", None), ("上限は 5 MB", None)],
}
BASE = {"文字コード": "Shift_JIS", "ファイルの形": "CSV", "見出しの行": "見出しの行あり", "改行コード": "改行は CRLF", "件数の上限": "1 回の上限 500 件"}


def file_if(parts, key="format"):
    return {"id": "IF-03", "name": "在庫受信", "direction": "受ける", "method": "ファイル（SFTP）", "fields": FILE_RECV["fields"], key: "。".join(parts)}


@pytest.mark.parametrize("item", list(WAYS))
def test_ファイルの_IF_の書き方を機械で変えても_違う値を黙って決めない(item):
    for way, truth in WAYS[item]:
        for where in ("中", "頭", "備考", "未定の欄"):
            rest = [v for k, v in BASE.items() if k != item]
            itf = file_if([way, *rest] if where == "頭" else [*rest, way])
            want = truth
            if where == "備考":
                itf = file_if(rest) | {"note": way}
            if where == "未定の欄":
                itf, want = file_if(["仮", *rest, way]), None
            check(itf, item, want, FILE_ITEMS)


def test_決まった形の文に_知らない語を_1_つ足すと_どこに足しても必ず仮が出る():
    """読み手の知らない語を読み飛ばして「決まっている」と言わない。足す所は全部の字の間、足す語は打ち消し・条件・別の形。"""
    itf = file_if(BASE.values())
    assert values(itf)[1] == set()
    text, seen = itf["format"], 0
    for junk in ("ではない", "だけ", "月末", "以外", "予定", "ZIP", "囲みは二重引用符", "か"):
        for i in range(len(text) + 1):
            got = values(dict(itf, format=text[:i] + junk + text[i:]))[1]
            assert got, (junk, text[:i] + junk + text[i:])
            seen += 1
    assert seen > 300


@pytest.mark.parametrize("more", ["末尾に合計の行", "囲みは二重引用符", "ZIP で固める", "1 行目は処理日"])
def test_読んだ項目に当たらない決まりも_読めない記述として仮に数える(more):
    for key in ("format", "method"):
        itf = file_if(BASE.values())
        itf[key] += "。" + more
        assert values(itf)[1] == {"読めない記述"}, (key, more)
    api = {"id": "IF-09", "name": "x", "direction": "送る", "method": "API（HTTPS・GET・JSON・OAuth 2.0）", "path": "/a", "fields": [{"name": "A", "type": "int"}]}
    assert "読めない記述" in values(api)[1]


@pytest.mark.parametrize("item", list(BASE))
def test_同じ値が_2_か所にあり_片方に読めない条件が付いていれば仮(item):
    itf = file_if(BASE.values()) | {"note": "月末だけは " + BASE[item]}
    assert item in values(itf)[1], itf


def test_決まった形の文から_1_字落としても_違う値を黙って決めない():
    itf = file_if(BASE.values())
    base = values(itf)[0]
    for i, ch in enumerate(itf["format"]):
        if not ch.isdigit():      # 数の字を落とした物は、別の正しい数
            got, _ = values(dict(itf, format=itf["format"][:i] + itf["format"][i + 1:]))
            assert all(base[k] == v for k, v in got.items()), (i, ch, got)


def test_読んだ値のとおりの_bytes_を作る_全部の組み合わせ(tmp_path):
    codes = {"Shift_JIS": ("shift_jis", b""), "CP932": ("cp932", b""), "EUC-JP": ("euc_jp", b""), "UTF-8（BOM なし）": ("utf-8", b""), "UTF-8（BOM あり）": ("utf-8", b"\xef\xbb\xbf")}
    forms = {"CSV": ("csv", ","), "TSV": ("tsv", "\t"), "CSV（区切りはタブ）": ("csv", "\t")}
    eols = {"改行は CR+LF": "\r\n", "改行は LF": "\n", "改行は CR": "\r"}
    for n, (code, form, eol, head) in enumerate(itertools.product(codes, forms, eols, (True, False))):
        itf = file_if([code, form, eol, "見出しの行" + ("あり" if head else "なし"), "上限 3 件"]) | {"fields": [{"name": "品目", "type": "string(8)"}, {"name": "数", "type": "int"}]}
        assert values(itf)[1] == set(), itf
        PM.write(tmp_path / str(n), [itf])
        (codec, bom), (ext, sep), end = codes[code], forms[form], eols[eol]
        for name, rows in (("normal", 3), ("empty", 0), ("many", 4)):
            lines = ([f"品目{sep}数"] if head else []) + [f"T{i:05d}{sep}{i}" for i in range(1, rows + 1)]
            assert (tmp_path / str(n) / f"IF-03/{name}.{ext}").read_bytes() == bom + "".join(x + end for x in lines).encode(codec), (itf, name)


@pytest.mark.parametrize("method, ok", [
    ("ファイル（SFTP）", True), ("CSV のファイル（SFTP の口から取る）", True), ("CSV のファイル", False), ("ファイル（FTP）", False), ("ファイル（FTPS）", False), ("ファイル（SFTP か HULFT）", False),
    ("共有フォルダに置くファイル", False), ("メールに付けるファイル", False), ("相手がこちらのサーバーに SFTP で置くファイル", False)])
def test_ファイルの受け渡しの手段が_SFTP_と読めなければ仮(method, ok):
    for way in ("受ける", "送る"):
        got, kari = values(DECIDED | {"method": method, "direction": way})
        assert ("受け渡しの手段" in got) is ok and ("受け渡しの手段" in kari) is not ok, method


@pytest.mark.parametrize("way, text, mock, ok", [
    ("送る", "", "wiremock", True), ("受ける", "", "caller", False),
    ("受ける", "こちらから 15 分ごとに GET で取りに行く", "wiremock", True), ("受ける", "こちらから呼ぶ", "wiremock", True),
    ("受ける", "相手から呼ばれる", "caller", True), ("受ける", "相手が POST で送る", "caller", True), ("受ける", "Webhook", "caller", True),
    ("送る", "相手がこちらの口を呼んで取りに来る", "caller", False), ("受ける", "相手から GET で取る", "wiremock", False), ("受ける", "GET", "wiremock", False),
    ("受ける", "こちらからは呼ばない", None, False), ("受ける", "こちらから呼ぶか相手から呼ばれる", None, False)])
def test_API_をどちらが呼ぶかは_書いてあるとおりに読み_書いていなければ仮(way, text, mock, ok):
    itf = {"id": "IF-09", "name": "x", "direction": way, "method": "API（REST・JSON）" + (f"。{text}" if text else ""), "fields": [{"name": "A", "type": "int"}]}
    got, kari = values(itf)
    assert ("呼ぶ側" in kari) is not ok, (got, kari)
    assert mock is None or PM.plan([itf])[0]["mock"] == mock


API_WAYS = {
    "本文の形": [("JSON", "JSON"), ("XML", None), ("JSON か XML", None), ("JSON ではない", None), ("SOAP", None), ("CSV", None), ("フォーム", None), ("", None)],
    "メソッド": [("GET", "GET"), ("GETで取る", "GET"), ("POST", "POST"), ("GET か POST", None), ("GET 以外", None), ("get", None), ("", None)],
    "文字コード": [("UTF-8", "utf-8"), ("", "utf-8"), ("Shift_JIS", None), ("UTF-8（BOM あり）", None), ("UTF-8 か Shift_JIS", None)],
}


@pytest.mark.parametrize("item", list(API_WAYS))
def test_呼ぶ_API_の書き方を機械で変えても_違う値を黙って決めない(item):
    base = {"本文の形": "JSON", "メソッド": "GET", "文字コード": ""}
    for way, truth in API_WAYS[item]:
        rest = [v for k, v in base.items() if k != item and v]
        for key in ("method", "format", "note"):
            itf = {"id": "IF-09", "name": "x", "direction": "送る", "method": "API（HTTPS）", "path": "/a", "fields": [{"name": "A", "type": "int"}]}
            itf["method"] += "。" + "。".join(rest)
            itf[key] = "。".join(x for x in (itf.get(key), way) if x)
            check(itf, item, truth, API_ITEMS | {"パス", "メソッド", "エラーの番号", "時間切れの長さ", "応答の項目"})


@pytest.mark.parametrize("field, ok", [
    ({"type": "string(5)"}, True), ({"type": "int"}, True), ({"type": "int(3)"}, True), ({"type": "decimal(5,2)"}, True), ({"type": "enum(登録,確定)"}, True),
    ({"type": "string"}, False), ({"type": "string(0)"}, False), ({"type": "string(最大 10)"}, False), ({"type": "decimal"}, False), ({"type": "enum(登録・確定)"}, False),
    ({"type": "enum(1:登録,2:確定)"}, False), ({"type": "enum(登録,確定など)"}, False), ({"type": "varchar2(5)"}, False), ({"type": "整数(5)"}, False), ({}, False),
    ({"type": "string(5)", "format": "0 埋め"}, False), ({"type": "string(5)", "convert": "相手のコードへ置き換える", "to": "受注.番号", "required": True}, True)])
def test_項目の型は_桁と値の並びが決まる書き方だけを読む(field, ok):
    got, kari = values(DECIDED | {"fields": [{"name": "A"} | field]})
    assert ("項目の型" in got) is ok and ("項目の型" in kari) is not ok


def test_同じ名前の項目が_2_つあれば仮():
    assert "項目" in assumed(DECIDED | {"fields": [{"name": "A", "type": "int"}, {"name": "A", "type": "int"}]})


@pytest.mark.parametrize("times, want", [(3, 3), ("3", 3), ("3 回", 3), ("３回", 3), ("3 回まで", None), ("2〜3", None), (1000, None), ("無制限", None)])
def test_再送の回数は_1_つの数だけを読む(times, want):
    got, kari = values(dict(API_SEND, retry={"times": times, "interval": "1 分"}))
    assert got.get("再送の回数") == (f"{want} 回失敗した後に通る" if want else None) and ("再送の回数" in kari) is (want is None)


def test_読んだ値を_元の文と並べて_plan_と_README_に出す(tmp_path, capsys):
    root = mocked(tmp_path, dict(DECIDED, note="1 行目は合計の行"))
    readme = (root / PM.OUT / "README.md").read_text(encoding="utf-8")
    capsys.readouterr()
    assert PM.main(["--root", str(root), "plan"]) == 0
    out = capsys.readouterr().out
    for text in (readme, out):
        assert "改行は CRLF" in text and "1 行目は合計の行" in text
    part = readme.split("### IF-03 ")[1].split("### ")[0]
    assert "| 改行コード | CRLF | 改行は CRLF |" in part      # IF ごとの節に、項目・読んだ値・元の文


def test_WireMock_が自分で作る置き場を_先に作っておく(tmp_path):
    """起こした WireMock は __files が無ければ自分で作り、Git に入る置き場に余計な物が残る（夜の試験で起こして分かった）。"""
    PM.write(tmp_path, [API_SEND])
    assert (tmp_path / "wiremock/__files/.keep").exists() and "wiremock/__files/.keep" in (tmp_path / ".made").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("more, item", [({"key": "ファイルの名前は STOCK_YYYYMMDD.csv"}, "置き場とファイルの名前"), ({"path": "/out/stock"}, "置き場とファイルの名前"),
                                        ({"compression": "gzip"}, "読めない欄")])
def test_道具が読まない欄に書いてあれば_仮と出す(more, item):
    for way in ("受ける", "送る"):
        got, kari = values(DECIDED | {"direction": way} | more)
        assert kari == {item}, (way, kari)
    api = {"id": "IF-09", "name": "x", "direction": "送る", "method": "API（HTTPS・GET・JSON）", "path": "/a", "fields": [{"name": "A", "type": "int"}]}
    assert "読めない欄" in values(api | {"key": "受注番号"})[1] and "読めない欄" not in values(api)[1]


def test_頻度の読めない句も_模擬に入れていない文に並べる():
    p = PM.plan([DECIDED | {"frequency": "15 分ごと。1 回に 3 本のファイルに分ける"}])[0]
    assert p["unused"] == ["1 回に 3 本のファイルに分ける"] and p["assumed"] == []


# ── 見本の中身 ──
def test_外字の見本は文字の項目にだけ入れ_桁に収める(tmp_path):
    f = [{"name": "氏名", "type": "string(2)"}, {"name": "数", "type": "int"}]
    PM.write(tmp_path, [dict(API_SEND, fields=f), dict(API_SEND, id="IF-08", direction="受ける", fields=f)])
    for got in (json.loads((tmp_path / "wiremock/mappings/IF-04-charset.json").read_text(encoding="utf-8"))["response"]["jsonBody"],
                json.loads((tmp_path / "IF-08/request-charset.json").read_text(encoding="utf-8"))):
        assert got == {"氏名": "髙﨑", "数": "1"}


def test_上限が大きすぎる_IF_の見本は_大きさを抑えて仮と出す(tmp_path):
    itf = file_if([*list(BASE.values())[:4], "上限 2,000,000 件"])
    assert "件数の上限" in assumed(itf)
    PM.write(tmp_path, [itf])
    assert len((tmp_path / "IF-03/many.csv").read_bytes().splitlines()) - 1 == PM.MANY_MAX


def test_再送の回を戻す命令を_README_と手引きに書く(tmp_path):
    PM.write(tmp_path, [API_SEND])
    guide = pathlib.Path(__file__).resolve().parents[2] / ".claude/skills/design-docs/references/schemas.md"
    for f in (tmp_path / "README.md", guide):
        assert "/__admin/scenarios/reset" in f.read_text(encoding="utf-8"), f


def test_ID_が置き場の外を指す外部_IF_は書かない(tmp_path):
    with pytest.raises(SystemExit):
        PM.write(tmp_path / "m", [dict(DECIDED, id="../x")])
    assert not (tmp_path / "x").exists()


# ── 環境の行が 2 つある外部 IF は、どちらが正か決まるまで済みにしない ──
@pytest.mark.parametrize("envs", [("模擬", "相手の検証環境"), ("相手の検証環境", "模擬"), ("相手の検証環境", "相手の検証環境"), ("相手の検証環境", "本番の相手")])
def test_同じ_IF_の環境の行が_2_つあればエラーにし_済みに数えない(tmp_path, envs):
    xts = copy.deepcopy(XTS)
    row = next(x for x in xts["partners"] if x["interface"] == "IF-01")
    xts["partners"] = [x for x in xts["partners"] if x is not row] + [row | {"environment": e} for e in envs]
    for ran_on in (False, True):
        xts["items"][0]["patterns"][0]["ran"] = ran("本物") if ran_on else []
        (tmp_path / str(ran_on)).mkdir()
        root = make(tmp_path / str(ran_on), **{f"{D}/06-tests/external-tests.yaml": xts})
        got = [m for m in found(root, "LV2", level="error") if "IF-01" in m and "2 行" in m]
        assert got, ran_on
        assert not LC.run_states(repo(root))["済み"]
