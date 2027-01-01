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
        want = {"エラーの番号", "時間切れの長さ"} | {k for k, v in {"パス": path, "メソッド": verb, "本文の形": js, "再送の回数": times,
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
