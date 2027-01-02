"""技術の組と置き場所の照らし（tools/tech_fit.py）の試験。仕様は specs/tech_fit.yaml で、表の 1 行が試験 1 件になる。"""
from __future__ import annotations

import copy
import datetime
import importlib
import itertools
import pathlib
import subprocess
import sys

import pytest
import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = yaml.safe_load((HERE / "specs/tech_fit.yaml").read_text(encoding="utf-8"))
TODAY = SPEC["today"]
STACK = "docs/02-design/00-architecture/tech-stack.yaml"
DRAFT = "docs/01-requirements/03-system/tech-stack.yaml"


def tool():
    """試す道具。集める時点でなく試験の中で読む（道具が無いときも、1 件ずつの失敗として見える）。"""
    return importlib.import_module("tech_fit")


def having(key):
    return [pytest.param(i, id=i["id"]) for i in SPEC["items"] if key in i]


def table(today=TODAY, data=None):
    return tool().Table(data or SPEC["table"], today)


def real(today=None):
    """本物の表。日が経っても試験の結果が変わらないよう、一番新しい確かめた日を今日として読む。"""
    data = yaml.safe_load((ROOT / "templates/standards/tech-fit.yaml").read_text(encoding="utf-8"))
    return tool().Table(data, today or max(r["checked"] for r in data["rows"]))


def words(hit):
    return f"{hit.id} {hit.version}" if hit.version else hit.id


@pytest.mark.parametrize("item", having("judge"))
def test_1つの組の結果(item):
    tech, version, place = item["judge"]
    got = table().judge(tech, version, place)
    assert got.state == item["state"], got
    assert item.get("says", "") in got.text()


@pytest.mark.parametrize("item", having("read"))
def test_文の読み取り(item):
    assert [words(h) for h in table().read(item["read"])] == item["found"]


@pytest.mark.parametrize("item", having("rows"))
def test_技術スタックの行(item):
    decisions = {"items": [{"id": d} for d in item.get("decisions", [])]}
    rep = tool().check_stack({"items": item["rows"]}, table(), decisions, conform=None)
    got = [f"{r.tech}{' ' + r.version if r.version else ''} @ {r.place or '-'} = {r.state}" for r in rep.results]
    assert sorted(got) == sorted(item["expect"])
    assert len(rep.stops()) == item.get("stops", 0)
    assert [u.id for u in rep.unread] == item.get("unread", [])
    assert len(rep.problems) == len(item.get("problems", [])), rep.problems
    for w in item.get("problems", []):
        assert any(w in p for p in rep.problems), rep.problems
    assert item.get("says", "") in rep.text()


@pytest.mark.parametrize("item", having("broken"))
def test_表の誤り(item):
    data = copy.deepcopy(SPEC["table"])
    for path, value in item["broken"].items():
        *way, last = [int(x) if x.isdigit() else x for x in path.split(".")]
        at = data
        for k in way:
            at = at[k]
        at[last] = value
    with pytest.raises(tool().TableError) as e:
        table(data=data)
    assert item["says"] in str(e.value)


def test_TF_UT_100_適合の試しに通っていない部品は_使えると数えない():
    """使えるには、公式の頁の根拠と適合の試しの合格の両方が要る。試しの要らない DB には掛けない。"""
    rows = [{"id": "TS-01", "layer": "言語", "choice": "Java 21"}, {"id": "TS-02", "layer": "x", "choice": "Cloud Fn と PgHost"},
            {"id": "TS-03", "layer": "RDB", "choice": "PostgreSQL 17"}]
    for conform, want in (({}, "条件つき"), ({"TS-01": False}, "条件つき"), ({"TS-01": True}, "使える")):
        rep = tool().check_stack({"items": rows}, table(), {}, conform=conform)
        state = {(r.tech, r.place): r.state for r in rep.results}
        assert state["java", "fn"] == want and state["postgresql", "pg"] == "使える", conform
        assert ("適合の試し" in rep.text()) == (want != "使える")


def test_TF_UT_101_総当たりで_使えるは根拠のある新しい行からだけ出る():
    """技術 × 置き場所 × 版 × 日の全部で、表の生の行から別に求めた上限を超えない。"""
    for data, days in ((SPEC["table"], (0, 60, 200, 900)), (real().data, (0, 60, 200, 900))):
        rows = {(r["tech"], r["on"]): r for r in data["rows"]}
        base = max(r["checked"] for r in data["rows"])
        seen = 0
        for d in days:
            today = base + datetime.timedelta(days=d)
            t = table(today, data)
            for tech, place in itertools.product(data["techs"], data["places"]):
                if data["places"][place].get("members"):
                    continue
                r = rows.get((tech, place))
                vers = list((r or {}).get("versions") or {})
                for v in [None, "0", "999", *vers, *(f"{x}.7" for x in vers)]:
                    got = t.judge(tech, v, place)
                    assert got.state in tool().STATES
                    fresh = r and (today - r["checked"]).days <= data["stale_days"]
                    if got.state == "使える":
                        seen += 1
                        assert r and r["state"] == "使える" and fresh and not r.get("beta")
                        if vers:
                            until = [r["versions"][x] for x in vers if v and (v == x or v.startswith(x + "."))]
                            assert until and all(u is None or u > today for u in until)
                    if not r:
                        assert got.state == "未確認"
                    elif r["state"] == "使えない":
                        assert got.state == "使えない"
                    elif not fresh and got.state != "使えない":
                        assert got.state == "未確認"
        assert seen


def test_TF_UT_102_本物の表の名前は_どの文脈でも自分の番号だけに読める():
    t = real()
    for kind in ("techs", "places"):
        for key, v in t.data[kind].items():
            for name in [*v["names"], *v.get("bare", [])]:
                for text in (name, f"言語は{name}とする", f"（{name}）", f"A・{name}、B", f"| {name} |"):
                    assert [h.id for h in t.read(text)] == [key], (name, text)
            for name in v.get("ignore", []):
                assert t.read(f"次に{name}をする") == [], name


def test_TF_UT_103_行は_どれも結果か読めない名前のどちらかに必ず出る():
    """黙って落ちる行が無いこと。本物の表の技術と置き場所の 2 行の組を全部作って見る。"""
    t = real()
    names = [v["names"][0] for k in ("techs", "places") for v in t.data[k].values()] + ["知らない製品 3"]
    for a, b in itertools.product(names, names):
        rows = [{"id": "TS-01", "layer": "x", "choice": a}, {"id": "TS-02", "layer": "x", "choice": b}]
        rep = tool().check_stack({"items": rows}, t, {}, conform=None)
        shown = {i for r in rep.results for i in r.rows} | {u.id for u in rep.unread} | {i for i, _ in rep.places}
        assert shown == {"TS-01", "TS-02"}, (a, b)


@pytest.mark.listing
def test_TF_UT_104_本物の表は誤りが無く_言語と置き場所の全部の組に行がある():
    t = real()
    langs = ("java", "dotnet", "python", "node", "go")
    have = {(r["tech"], r["on"]) for r in t.data["rows"]}
    need = set(itertools.product(langs, ("local", "aws-lambda", "aws-ecs", "vercel", "neon")))
    assert not need - have
    assert len(t.data["rows"]) >= 30


@pytest.mark.parametrize("tech,version,place,state,says", [
    ("java", "21", "vercel", "条件つき", "コンテナ"), ("dotnet", "10", "vercel", "条件つき", "コンテナ"), ("go", "1.27", "vercel", "条件つき", "ベータ"),
    ("python", "3.14", "vercel", "使える", ""), ("java", "21", "aws-lambda", "使える", ""), ("mysql", "8.4", "neon", "使えない", "Postgres"),
    ("sqlite", None, "vercel", "使えない", "instance"), ("postgresql", "13", "neon", "使えない", "13"), ("postgresql", "18", "neon", "使える", "")])
def test_TF_UT_105_公式の頁で確かめた代表の組(tech, version, place, state, says):
    got = real(datetime.date(2027, 1, 2)).judge(tech, version, place)
    assert got.state == state and says in got.text()


# ---------------------------------------------------------------- 命令
def put(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def run(root, *args):
    return subprocess.run([sys.executable, str(ROOT / "tools/tech_fit.py"), "--root", str(root), "--today", "2027-01-02", *args],
                          capture_output=True, text=True, encoding="utf-8")


BAD = {"items": [{"id": "TS-01", "layer": "RDB", "choice": "MySQL 8.4"}, {"id": "TS-02", "layer": "RDB の置き場所", "choice": "Neon"}]}


def test_TF_UT_110_要件の案は知らせるだけ_設計の確定は止める(tmp_path):
    put(tmp_path, DRAFT, BAD)
    p = run(tmp_path, "check")
    assert p.returncode == 0 and "使えない" in p.stdout and "https://neon.com/" in p.stdout, p.stderr
    put(tmp_path, STACK, BAD)
    assert run(tmp_path, "check").returncode == 1
    assert run(tmp_path, "check", "--stage", "req").returncode == 0


def test_TF_UT_111_RFP_の文は行と文を添えて知らせるだけ(tmp_path):
    put(tmp_path, "rfp.md", "# 条件\n\nサーバは Java 21 とする。\n画面は Vercel に置く。\n")
    p = run(tmp_path, "rfp", str(tmp_path / "rfp.md"))
    assert p.returncode == 0 and "条件つき" in p.stdout and "3 行目" in p.stdout and "サーバは Java 21 とする。" in p.stdout, p.stderr


def test_TF_UT_112_走らせられないときは_2_で終わる(tmp_path):
    assert run(tmp_path, "check").returncode == 2
    assert run(tmp_path, "rfp", str(tmp_path / "無い.md")).returncode == 2
    put(tmp_path, STACK, "items: [")
    assert run(tmp_path, "check").returncode == 2


def test_TF_UT_113_案件が確かめた行を足せる_形の誤りは止める(tmp_path):
    rows = {"items": [{"id": "TS-01", "layer": "言語", "choice": "Ruby 4.0"}, {"id": "TS-02", "layer": "x", "choice": "AWS Lambda"}]}
    put(tmp_path, STACK, rows)
    assert "未確認" in run(tmp_path, "check").stdout
    own = {"rows": [{"tech": "ruby", "on": "aws-lambda", "state": "使える", "versions": {"4.0": datetime.date(2029, 3, 31)}, "checked": datetime.date(2027, 1, 2),
                     "evidence": [{"url": "https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.md", "quote": "Ruby 4.0"}]}]}
    put(tmp_path, "docs/00-project/tech-fit.yaml", own)
    p = run(tmp_path, "check")
    assert p.returncode == 0 and "Ruby 4.0 × AWS Lambda" in p.stdout and "案件" in p.stdout
    del own["rows"][0]["evidence"]
    put(tmp_path, "docs/00-project/tech-fit.yaml", own)
    p = run(tmp_path, "check")
    assert p.returncode == 2 and "evidence" in p.stderr


def test_TF_UT_114_頁の見直しは_消えた引用と変わった日付を出し_表を書き換えない():
    t = table()
    t.data["rows"] = [
        {"tech": "java", "on": "fn", "evidence": [{"url": "https://e/1", "quote": "Runs  **Java** 21", "page": datetime.date(2026, 12, 1)}]},
        {"tech": "java", "on": "box", "evidence": [{"url": "https://e/2", "quote": "gone"}]},
        {"tech": "node", "on": "fn", "evidence": [{"url": "https://e/3", "quote": "x"}]},
        {"tech": "node", "on": "box", "evidence": [{"url": "https://e/1", "quote": "Runs **Java** 21", "page": datetime.date(2026, 11, 1)}]}]
    before = copy.deepcopy(t.data)
    pages, asked = {"https://e/1": "lastUpdated: 2026-12-01\nRuns\n**Java**   21 now", "https://e/2": "other"}, []

    def fetch(url):
        asked.append(url)
        if url not in pages:
            raise OSError("404")
        return pages[url]
    got = {(r["tech"], r["on"]): why for r, why in tool().recheck(t, fetch)}
    assert set(got) == {("java", "box"), ("node", "fn"), ("node", "box")}
    assert "引用" in got["java", "box"] and "404" in got["node", "fn"] and "2026-12-01" in got["node", "box"]
    assert sorted(asked) == ["https://e/1", "https://e/2", "https://e/3"] and t.data == before


def test_TF_UT_116_今日は日本の日付で数える(monkeypatch):
    """CI の時計（UTC）では前の日の朝でも、日本でその日に確かめた行を「先の日」の誤りにしない。"""
    class At(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.datetime(2027, 1, 1, 22, 0, tzinfo=datetime.timezone.utc).astimezone(tz)
    monkeypatch.setattr(tool().datetime, "datetime", At)
    assert tool().today_jst() == datetime.date(2027, 1, 2)


def test_TF_UT_115_仕様の凍結の検査が_使えない組で止まる(tmp_path):
    import check_levels
    levels = check_levels.load_table(ROOT)["levels"]
    assert levels["TF1"]["level"] == "高" and levels["TF1"]["from"] == "spec" and levels["TF2"]["level"] == "低"
    put(tmp_path, DRAFT, BAD)
    assert [(c, w) for _, c, w, _ in tool().spec_findings(tmp_path, TODAY)] == [("TF2", DRAFT)]
    put(tmp_path, STACK, BAD)
    got = tool().spec_findings(tmp_path, TODAY)
    assert [(c, w) for _, c, w, _ in got] == [("TF1", STACK)] and "MySQL" in got[0][3]
    import spec_check
    rep = spec_check.run(tmp_path, "spec", False)
    assert any(i["code"] == "TF1" for i in rep.items)
