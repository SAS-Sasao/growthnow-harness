"""技術の組と置き場所の照らし（tools/tech_fit.py）の試験。仕様は specs/tech_fit.yaml で、表の 1 行が試験 1 件になる。"""
from __future__ import annotations

import copy
import datetime
import importlib
import itertools
import pathlib
import re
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
OWN = "docs/00-project/tech-fit.yaml"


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
    got = table().judge(tech, version, place, item.get("min_of", ()))
    assert got.state == item["state"], got
    assert item.get("says", "") in got.text()


@pytest.mark.parametrize("item", having("read"))
def test_文の読み取り(item):
    assert [words(h) for h in table().read(item["read"])] == item["found"]


def rows_of(rows):
    """仕様の行に、原本の行としての欄（id・choice）を足す。"""
    return [{"id": f"TS-{n:02d}", "layer": "x", "choice": "（文は見ない）", **r} for n, r in enumerate(rows, 1)]


@pytest.mark.parametrize("item", having("rows"))
def test_技術スタックの行(item):
    decisions = {"items": [d if isinstance(d, dict) else {"id": d} for d in item.get("decisions", [])]}
    doc = {"items": rows_of(item["rows"]), **({"fit_required": item["required"]} if "required" in item else {})}
    rep = tool().check_stack(doc, table(), decisions, conform=None)
    got = [f"{r.tech}{' ' + r.version if r.version else ''} @ {r.place or '-'} = {r.state}" for r in rep.results]
    assert sorted(got) == sorted(item["expect"])
    assert len(rep.stops()) == item.get("stops", 0)
    for kind in ("problems", "notices"):
        have = getattr(rep, kind)
        assert len(have) == len(item.get(kind, [])), have
        for w in item.get(kind, []):
            assert any(w in p for p in have), have
    assert item.get("says", "") in rep.text()


@pytest.mark.parametrize("item", having("draft"))
def test_fit_の下書き(item):
    got, = tool().draft({"items": rows_of([item["draft"]])}, table())
    assert got.fit == item["fit"] and got.unread == item.get("unread", []), got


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
    rows = rows_of([{"fit": {"tech": ["java@21"]}}, {"fit": {"place": ["fn", "pg"]}}, {"fit": {"tech": ["postgresql@17"]}}])
    for conform, want in (({}, "条件つき"), ({"TS-01": False}, "条件つき"), ({"TS-01": True}, "使える")):
        rep = tool().check_stack({"items": rows}, table(), {}, conform=conform)
        state = {(r.tech, r.place): r.state for r in rep.results}
        assert state["java", "fn"] == want and state["postgresql", "pg"] == "使える", conform
        assert ("適合の試し" in rep.text()) == (want != "使える")


def below(a, b):
    a, b = ([int(x) for x in v.split(".")] + [0, 0] for v in (a, b))
    return a[:3] < b[:3]


def test_TF_UT_101_総当たりで_使えるは根拠のある新しい行からだけ出る():
    """技術 × 置き場所 × 版 × 日の全部で、表の生の行から別に求めた上限を超えない。"""
    for data, days in ((SPEC["table"], (0, 60, 200, 900)), (real().data, (0, 60, 90, 91, 200, 900))):
        rows = {(r["tech"], r["at"]): r for r in data["rows"]}
        base = max(r["checked"] for r in data["rows"])
        seen = 0
        for d in days:
            today = base + datetime.timedelta(days=d)
            t = table(today, data)
            for tech, place in itertools.product(data["techs"], data["places"]):
                if data["places"][place].get("members"):
                    continue
                r, kind = rows.get((tech, place)), data["techs"][tech]["kind"]
                vers, least = list((r or {}).get("versions") or {}), (r or {}).get("min") or {}
                for v in [None, "0", "999", *vers, *(f"{x}.7" for x in vers), *least.values()]:
                    got = t.judge(tech, v, place, ("999",))
                    assert got.state in tool().STATES
                    fresh = r and (today - r["checked"]).days <= data["stale_days"]
                    if got.state == "使える":
                        seen += 1
                        assert r and r["state"] == "使える" and fresh and not r.get("beta")
                        until = [r["versions"][x] for x in vers if v and (v == x or v.startswith(x + "."))]
                        assert all(u is None or u > today for u in until)
                        assert until or (not vers and tech in least and v and not below(v, least[tech])) or (kind == "組み込みDB" and v is None)
                        assert not (tech in least and below(v, least[tech]))
                    if not r:
                        assert got.state == "未確認"
                    elif r["state"] == "使えない":
                        assert got.state == "使えない"
                    elif not fresh:
                        assert got.state == "未確認", (tech, v, place)
        assert seen


def shaken(name):
    """名前の大小・つなぎ方の揺れ。"""
    bare = name if name.startswith(".") else name.replace(".", "")
    return {name, name.lower(), name.upper(), name.capitalize(), name.replace(" ", ""), name.replace(" ", "-"), bare, bare.lower()}


def test_TF_UT_102_本物の表の名前は_揺れても_どの文脈でも_自分の番号だけに読める():
    t = real()
    exact = set(t.data["exact"])
    for kind in ("techs", "places"):
        for key, v in t.data[kind].items():
            for name in [*v["names"], *v.get("bare", [])]:
                for x in {name} if name in exact else shaken(name):
                    for text in (x, f"言語は{x}とする", f"（{x}）", f"A・{x}、B", f"| {x} |"):
                        assert [h.id for h in t.read(text)] == [key], (name, text)
            for name in v.get("ignore", []):
                for x in shaken(name):
                    assert t.read(f"次に{x}をする") == [], x
    for text, want in (("nextjs", "nextjs"), ("nodejs", "node"), ("node.js", "node"), ("postgres", "postgresql"), ("golang", "go"), ("dotnet", "dotnet"),
                       ("Typescript", "node"), ("ExpressJS", "express"), ("ReactJS", "react"), ("ASP.NET", "aspnet-core"), ("aws lambda", "aws-lambda"),
                       ("AWS FARGATE", "aws-ecs"), ("neon", "neon"), ("vercel", "vercel"), ("sqlite", "sqlite")):
        assert [h.id for h in t.read(text)] == [want], text


def test_TF_UT_103_行は_どれも結果か誤りか置き場所のどれかに必ず出る():
    """黙って落ちる行が無いこと。本物の表の技術と置き場所の 2 行の組を全部作って見る。"""
    t = real()
    fits = [{"tech": [f"{k}@1"]} for k in t.data["techs"]] + [{"place": [k]} for k in t.data["places"]]
    fits += [{"tech": ["other"], "name": "知らない製品"}, {"place": ["other"], "name": "知らない場所"}, {"tech": ["x"]}, {}, {"none": "対象外"}]
    for a, b in itertools.product(fits, fits):
        rep = tool().check_stack({"items": rows_of([{"fit": a}, {"fit": b}])}, t, {}, conform=None)
        shown = {i for r in rep.results for i in r.rows} | {i for i, _ in rep.places + rep.away + rep.nones} | {p.split(":")[0] for p in rep.problems}
        assert shown == {"TS-01", "TS-02"}, (a, b)


@pytest.mark.listing
def test_TF_UT_104_本物の表は誤りが無く_言語と置き場所の全部の組に行がある():
    t = real()
    langs = ("java", "dotnet", "python", "node", "go")
    have = {(r["tech"], r["at"]) for r in t.data["rows"]}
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


NG_FIT = {"tech": ["mysql@8.4"]}
BAD = {"fit_required": True, "items": [{"id": "TS-01", "layer": "RDB", "choice": "MySQL 8.4", "fit": NG_FIT},
                                       {"id": "TS-02", "layer": "RDB の置き場所", "choice": "Neon", "fit": {"place": ["neon"]}}]}
OLD = {"items": [{k: v for k, v in r.items() if k != "fit"} for r in BAD["items"]]}        # 前の版から来た案件（fit も印も無い）


def test_TF_UT_110_要件の案は知らせるだけ_設計の確定は止める(tmp_path):
    put(tmp_path, DRAFT, BAD)
    p = run(tmp_path, "check")
    assert p.returncode == 0 and "使えない" in p.stdout and "https://neon.com/" in p.stdout, p.stderr
    put(tmp_path, STACK, BAD)
    assert run(tmp_path, "check").returncode == 1
    assert run(tmp_path, "check", "--stage", "req").returncode == 0
    put(tmp_path, STACK, {**BAD, "items": [{**BAD["items"][0], "fit": {}}, BAD["items"][1]]})
    assert run(tmp_path, "check").returncode == 1


def test_TF_UT_111_RFP_の文は行と文を添えて知らせるだけ(tmp_path):
    put(tmp_path, "rfp.md", "# 条件\n\nサーバは java 21 とする。\n画面は nextjs、DB は mysql。Vercel と Neon に置く。\n")
    p = run(tmp_path, "rfp", str(tmp_path / "rfp.md"))
    assert p.returncode == 0 and "使えない（1 件）" in p.stdout and "4 行目" in p.stdout and "サーバは java 21 とする。" in p.stdout, p.stderr
    put(tmp_path, "rfp.md", "サーバは java 21 とする。\n")
    assert "照らした組 0 件" in run(tmp_path, "rfp", str(tmp_path / "rfp.md")).stdout


def test_TF_UT_112_走らせられないときは_2_で終わる(tmp_path):
    assert run(tmp_path, "check").returncode == 2
    assert run(tmp_path, "rfp", str(tmp_path / "無い.md")).returncode == 2
    put(tmp_path, STACK, "items: [")
    assert run(tmp_path, "check").returncode == 2


OFFICIAL = "https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.md"


def own_row(**over):
    return {"tech": "ruby", "at": "aws-lambda", "state": "使える", "versions": {"4.0": datetime.date(2029, 3, 31)}, "checked": datetime.date(2027, 1, 2),
            "evidence": [{"url": OFFICIAL, "quote": "| Ruby 4.0 | `ruby4.0` | Amazon Linux 2023 | Mar 31, 2029 |"}], **over}


def test_TF_UT_113_案件が確かめた行を足せる_形の誤りは止める(tmp_path):
    put(tmp_path, STACK, {"items": rows_of([{"fit": {"tech": ["ruby@4.0"]}}, {"fit": {"place": ["aws-lambda"]}}])})
    assert "未確認" in run(tmp_path, "check").stdout
    put(tmp_path, OWN, {"rows": [own_row()]})
    p = run(tmp_path, "check")
    assert p.returncode == 0 and "Ruby 4.0 × AWS Lambda" in p.stdout and "案件" in p.stdout
    row = own_row()
    del row["evidence"]
    put(tmp_path, OWN, {"rows": [row]})
    p = run(tmp_path, "check")
    assert p.returncode == 2 and "evidence" in p.stderr


def test_TF_UT_114_頁の見直しは_消えた引用と変わった日付を出し_表を書き換えない():
    t = table()
    t.data["rows"] = [
        {"tech": "java", "at": "fn", "evidence": [{"url": "https://e/1", "quote": "Runs  **Java** 21", "page": datetime.date(2026, 12, 1)}]},
        {"tech": "java", "at": "box", "evidence": [{"url": "https://e/2", "quote": "gone"}]},
        {"tech": "node", "at": "fn", "evidence": [{"url": "https://e/3", "quote": "x"}]},
        {"tech": "node", "at": "box", "evidence": [{"url": "https://e/1", "quote": "Runs **Java** 21", "page": datetime.date(2026, 11, 1)}]}]
    before = copy.deepcopy(t.data)
    pages, asked = {"https://e/1": "lastUpdated: 2026-12-01\nRuns\n**Java**   21 now", "https://e/2": "other"}, []

    def fetch(url):
        asked.append(url)
        if url not in pages:
            raise OSError("404")
        return pages[url]
    got = {(r["tech"], r["at"]): why for r, why in tool().recheck(t, fetch)}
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


def codes(root, today=TODAY):
    return [(level, code, where) for level, code, where, _ in tool().spec_findings(root, today) if level != "info"]


def test_TF_UT_115_仕様の凍結の検査が_使えない組で止まる(tmp_path):
    import check_levels
    levels = check_levels.load_table(ROOT)["levels"]
    assert levels["TF1"]["level"] == "高" and levels["TF1"]["from"] == "spec" and levels["TF2"]["level"] == "低"
    put(tmp_path, DRAFT, BAD)
    assert codes(tmp_path) == [("warn", "TF2", DRAFT)]
    put(tmp_path, STACK, BAD)
    assert codes(tmp_path) == [("warn", "TF1", STACK)]
    text = [m for level, *_, m in tool().spec_findings(tmp_path, TODAY) if level == "warn"][0]
    assert "MySQL" in text and "at" in text and "accept" in text          # 止めた文に、直し方の両方が出る
    import spec_check
    rep = spec_check.run(tmp_path, "spec", False)
    assert any(i["code"] == "TF1" and i["level"] == "error" for i in rep.items)


# ---------------------------------------------------------------- 止める・通すの総当たり
PLACES = {  # 置き場所の書き方: (足す行, その行が正しいか, 原本の全体で照らす置き場所)
    "1 つ": ([{"fit": {"place": ["neon"]}}], True, {"neon"}),
    "2 つを 1 行": ([{"fit": {"place": ["neon", "aws-rds"]}}], True, {"neon", "aws-rds"}),
    "2 つを 2 行": ([{"fit": {"place": ["neon"]}}, {"fit": {"place": ["local"]}}], True, {"neon", "local"}),
    "まとめの名前": ([{"fit": {"place": ["aws"]}}], True, {"aws"}),
    "表に無い場所": ([{"fit": {"place": ["other"], "name": "社内のサーバ"}}], True, set()),
    "書いていない": ([], True, set()),
    "番号の間違い": ([{"fit": {"place": ["Neon"]}}], False, set()),
    "文字だけ": ([{"fit": {"place": "neon"}}], False, set()),
    "fit が無い": ([{"choice": "Neon"}], None, set()),
}
MY, PG = "mysql@8.4", "postgresql@17"
ACCEPT = {"tech": "mysql", "at": "neon", "decision": "DC-001"}
# fit の形: (行の fit, 正しい形か, MySQL を置く場所。"*" は原本の全体・None は MySQL でない, Neon で使う決定があるか)
FITS = {
    "使える技術": ({"tech": [PG]}, True, None, False), "使える技術と at": ({"tech": [PG], "at": ["neon"]}, True, None, False),
    "使えない技術": ({"tech": [MY]}, True, "*", False), "使えない技術と at": ({"tech": [MY], "at": ["neon"]}, True, {"neon"}, False),
    "ほかへ置く at": ({"tech": [MY], "at": ["aws-rds"]}, True, {"aws-rds"}, False), "at が 2 つ": ({"tech": [MY], "at": ["aws-rds", "neon"]}, True, {"aws-rds", "neon"}, False),
    "2 つの技術": ({"tech": [PG, MY]}, True, "*", False),
    "決定つき": ({"tech": [MY], "accept": [ACCEPT]}, True, "*", True), "決定と at": ({"tech": [MY], "at": ["neon"], "accept": [ACCEPT]}, True, {"neon"}, True),
    "無い決定": ({"tech": [MY], "accept": [{**ACCEPT, "decision": "DC-009"}]}, False, "*", False),
    "取り消した決定": ({"tech": [MY], "accept": [{**ACCEPT, "decision": "DC-002"}]}, False, "*", False),
    "決定の欄が足りない": ({"tech": [MY], "accept": [{"tech": "mysql", "decision": "DC-001"}]}, False, "*", False),
    "別の組の決定": ({"tech": [MY], "accept": [{**ACCEPT, "at": "vercel"}]}, True, "*", False),
    "表に無い技術": ({"tech": ["other"], "name": "COBOL"}, True, None, False), "対象外": ({"none": "認証の仕組み"}, True, None, False),
    "空": ({}, False, None, False), "値なし": (None, False, None, False), "並び": ([MY], False, None, False), "文字": (MY, False, None, False),
    "at だけ": ({"at": ["neon"]}, False, None, False), "技術が空": ({"tech": []}, False, None, False), "技術が文字": ({"tech": MY}, False, None, False),
    "知らない番号": ({"tech": ["MySQL@8.4"]}, False, None, False), "版なし": ({"tech": ["mysql"]}, False, "*", False), "latest": ({"tech": ["mysql@latest"]}, False, None, False),
    "知らない欄": ({"tech": [PG], "plase": ["neon"]}, False, None, False), "真偽値の欄": ({"tech": [PG], True: ["neon"]}, False, None, False),
    "名前の無い other": ({"tech": ["other"]}, False, None, False), "none と技術": ({"none": "x", "tech": [MY]}, False, None, False), "空の理由": ({"none": " "}, False, None, False),
    "fit が無い": ("無し", None, None, False),
}


def test_TF_UT_130_総当たりで_止まるべきが通らず_通るべきが止まらない(tmp_path):
    """fit の形 × 置き場所の書き方 × 印 × {全部・部分} の凍結。正しい答えは、上の 2 つの表から別に求める。"""
    import check_levels
    import freeze_scope
    import spec_check
    put(tmp_path, "docs/00-project/decisions.yaml", {"items": [{"id": "DC-001"}, {"id": "DC-002"}, {"id": "DC-003", "supersedes": ["DC-002"]}]})
    put(tmp_path, "docs/01-requirements/03-system/functional-requirements.yaml", {"items": [{"id": "FN-001", "br": ["BR-001"]}, {"id": "FN-002", "br": ["BR-002"]}]})
    for fn in ("1", "2"):
        put(tmp_path, f"specs/features/f{fn}.feature", f"# language: ja\n機能: x\n\n  @FN-00{fn}\n  シナリオ: x\n    もし x\n    ならば y\n")
    repo = spec_check.Repo(tmp_path, spec_check.Report())
    wrong, seen = [], {True: 0, False: 0}
    for (form, (fit, good, mysql, dc)), (way, (more, fine, where)), flag in itertools.product(FITS.items(), PLACES.items(), (True, None)):
        rows = rows_of([{"choice": "文", "br": ["BR-002"], **({} if fit == "無し" else {"fit": copy.deepcopy(fit)})}, *more])
        put(tmp_path, STACK, {"items": rows, **({"fit_required": True} if flag else {})})
        ng = "neon" in (where if mysql == "*" else mysql or set()) and not dc
        want = ng or good is False or fine is False or bool(flag and (good is None or fine is None))
        found = [{"level": a, "code": b, "where": c, "msg": m} for a, b, c, m in tool().spec_findings(tmp_path, TODAY)]
        graded = check_levels.grade(found, "spec", tmp_path)
        seen[want] += 1
        for scope, items in (("全部", graded), ("部分", freeze_scope.apply(repo, graded, ["f1"]))):
            stop = any(i["level"] == "error" and i["code"] == "TF1" for i in items)
            if stop != want:
                wrong.append((form, way, flag, scope, "止まるべきが通る" if want else "通るべきが止まる"))
    assert not wrong, (len(wrong), wrong[:10])
    assert min(seen.values()) > 100


def test_TF_UT_131_部分の凍結でも_技術の組は対象外に下がらない(tmp_path):
    """技術は全体の物で、機能の範囲では分けられない。行に BR を書いても、止まり方が変わらない。"""
    import spec_check
    put(tmp_path, "docs/01-requirements/03-system/functional-requirements.yaml", {"items": [{"id": "FN-001", "br": ["BR-001"]}, {"id": "FN-002", "br": ["BR-002"]}]})
    put(tmp_path, "docs/01-requirements/02-business/business-requirements.yaml", {"items": [{"id": "BR-001", "title": "a"}, {"id": "BR-002", "title": "b"}]})
    for fn in ("1", "2"):
        put(tmp_path, f"specs/features/f{fn}.feature", f"# language: ja\n機能: x\n\n  @FN-00{fn}\n  シナリオ: x\n    もし x\n    ならば y\n")
    for features, br in itertools.product((None, ["f1"], ["f2"]), ([], ["BR-001"], ["BR-002"])):
        put(tmp_path, STACK, {**BAD, "items": [{**BAD["items"][0], "br": br}, BAD["items"][1]]})
        rep = spec_check.run(tmp_path, "spec", False, features=features)
        assert [i["level"] for i in rep.items if i["code"] == "TF1"] == ["error"], (features, br)


def test_TF_UT_132_前の版から来た案件は_知らせるだけで_前と同じに通る(tmp_path):
    """fit も印も無い原本。使えない組の名前が文にあっても、決定の記録が読めなくても、止める指摘を足さない。"""
    put(tmp_path, STACK, OLD)
    for dec in (None, "- {id: DC-001}\n"):
        if dec:
            put(tmp_path, "docs/00-project/decisions.yaml", dec)
        got = tool().spec_findings(tmp_path, TODAY)
        assert codes(tmp_path) == [] and any("fit の無い行 2 件" in m for *_, m in got) and any("照らした組 0 件" in m for *_, m in got), got
    assert run(tmp_path, "check").returncode == 0


def test_TF_UT_133_凍結の時にも_未確認と条件つきの件数と名前を出す(tmp_path):
    put(tmp_path, STACK, {"fit_required": True, "items": rows_of([{"fit": {"tech": ["go@1.27", "rust@1"], "at": ["vercel"]}}, {"fit": {"tech": ["other"], "name": "COBOL 2014"}}])})
    text = "\n".join(m for *_, m in tool().spec_findings(tmp_path, TODAY))
    assert codes(tmp_path) == [] and "条件つき 1 件" in text and "Go 1.27 × Vercel" in text and "未確認 2 件" in text and "Rust 1 × Vercel" in text and "COBOL 2014" in text


@pytest.mark.parametrize("rel,body,says", [
    ("templates/standards/tech-fit.yaml", "schema: 1\nrows: [", "tech-fit.yaml"), (OWN, "rows: [ruby]\n", "rows"), (OWN, "row: []\n", "row"),
    (OWN, "- a\n", "tech-fit.yaml"), ("docs/00-project/decisions.yaml", "- {id: DC-001}\n", "decisions.yaml"), (STACK, "- a\n", "tech-stack.yaml")])
def test_TF_UT_134_読めない表と記録は_黙って消えず_指摘になる(tmp_path, rel, body, says):
    row = {**BAD["items"][0], "fit": {**NG_FIT, "accept": [ACCEPT]}}
    put(tmp_path, STACK, {**BAD, "items": [row, BAD["items"][1]]})
    put(tmp_path, rel, body)
    got = [(code, m) for level, code, _, m in tool().spec_findings(tmp_path, TODAY) if level in ("error", "warn")]
    assert got and all(c == "TF1" for c, _ in got) and any(says in m for _, m in got), got


def test_TF_UT_149_壊れた案件の表は_凍結の時だけでなく_ふだんの検査でもエラーになる(tmp_path):
    import spec_check
    put(tmp_path, STACK, BAD)
    levels = lambda: [i["level"] for i in spec_check.run(tmp_path, None, False).items if i["code"] == "TF1"]      # noqa: E731
    assert levels() == ["warn"]
    put(tmp_path, OWN, "rows: [ruby]\n")
    assert levels() == ["error"]


def nodes(at, way=()):
    yield way
    for k, v in at.items() if isinstance(at, dict) else enumerate(at) if isinstance(at, list) else ():
        yield from nodes(v, (*way, k))


def test_TF_UT_135_表のどこを書き間違えても_落ちずに誤りを言う():
    """表の欄を 1 つずつ、違う形の値に替える・消す。読めたときは、照らしも最後まで動く。"""
    wrong = [None, 1, 1.5, True, "x", "", [], {}, [1], [None], ["x"], {"x": 1}, {1: None}, datetime.datetime(2027, 1, 1), datetime.date(2027, 1, 1)]
    mine = {"techs": {"perl": {"kind": "言語", "name": "Perl", "names": ["Perl"], "bare": ["PERL6"]}},
            "places": {"heroku": {"name": "Heroku", "names": ["Heroku"], "checks": ["言語"], "docs": "https://devcenter.heroku.com/"}},
            "hosts": ["devcenter.heroku.com"], "rows": [own_row(min={"ruby": "3.0"}), own_row(at="heroku", condition="x", others="未確認", beta=False)]}
    std = copy.deepcopy(SPEC["table"])
    std["rows"] = std["rows"][:3]
    real_data = real().data
    rows = rows_of([{"fit": {"tech": ["java@21", "ruby@4.0", "spring@4"], "at": ["fn", "heroku"]}}])
    count = 0
    for data, build in ((std, lambda d: tool().Table(d, TODAY)), (mine, lambda d: tool().Table(real_data, TODAY, d))):
        for way in list(nodes(data)):
            for value in [*wrong, "消す"]:
                d = copy.deepcopy(data)
                if way:
                    at = d
                    for k in way[:-1]:
                        at = at[k]
                    if value != "消す":
                        at[way[-1]] = value
                    else:
                        del at[way[-1]]
                elif value == "消す":
                    continue
                else:
                    d = value
                count += 1
                try:
                    t = build(d)
                except tool().TableError as e:
                    assert str(e).strip()
                    continue
                except Exception as e:
                    raise AssertionError(f"{way} を {value!r} にすると {type(e).__name__}: {e}") from e
                try:
                    tool().check_stack({"items": rows}, t, {}).text()
                    t.read("Java 21 を Perl と Cloud Fn で")
                except Exception as e:
                    raise AssertionError(f"{way} を {value!r} にすると、照らしが {type(e).__name__}: {e}") from e
    assert count > 1000


def test_TF_UT_136_原本のどこを書き間違えても_落ちない():
    wrong = [None, 1, 3.1, True, "x", "", [], {}, [1], [None], {"x": 1}, {1: None}, datetime.date(2027, 1, 1)]
    doc = {"fit_required": True, "items": [{"id": "TS-01", "layer": "x", "choice": "MySQL 8 と PgHost", "version": "8", "status": "確定",
                                          "fit": {"tech": ["mysql@8"], "at": ["pg"], "accept": [{"tech": "mysql", "at": "pg", "decision": "DC-001"}]}},
                                         {"id": "TS-02", "choice": "x", "fit": {"tech": ["other"], "name": "x"}}, {"id": "TS-03", "choice": "x", "fit": {"none": "x"}}]}
    dec = {"items": [{"id": "DC-001", "supersedes": []}]}
    for way in [w for w in nodes({"doc": doc, "dec": dec}) if w]:
        for value in wrong:
            both = copy.deepcopy({"doc": doc, "dec": dec})
            at = both
            for k in way[:-1]:
                at = at[k]
            at[way[-1]] = value
            try:
                rep = tool().check_stack(both["doc"], table(), both["dec"])
                tool().draft(both["doc"], table())
                rep.text()
            except tool().CannotRun:
                continue
            except Exception as e:
                raise AssertionError(f"{way} を {value!r} にすると {type(e).__name__}: {e}") from e


def over(**kw):
    row = own_row(tech="sqlite", at="vercel", evidence=[{"url": OFFICIAL, "quote": "SQLite files are kept between requests."}], **kw)
    return {k: v for k, v in row.items() if k != "versions"}


def test_TF_UT_137_案件の表で公式の使えないを弱めるには_決定の番号が要る(tmp_path):
    stack = {"fit_required": True, "items": rows_of([{"fit": {"tech": ["sqlite"], "at": ["vercel"]}}])}
    put(tmp_path, STACK, stack)
    assert codes(tmp_path) == [("warn", "TF1", STACK)]
    put(tmp_path, OWN, {"rows": [over()]})
    assert codes(tmp_path) == [("error", "TF1", OWN)]
    put(tmp_path, OWN, {"rows": [over(decision="DC-001")]})
    assert codes(tmp_path) == [("warn", "TF1", STACK)]                      # 決定の記録に無い番号
    put(tmp_path, "docs/00-project/decisions.yaml", {"items": [{"id": "DC-001"}]})
    got = tool().spec_findings(tmp_path, TODAY)
    assert codes(tmp_path) == [] and any("SQLite × Vercel" in m and "DC-001" in m for *_, m in got), got
    # 「ほかの版は使えない」の行も同じ。強める行・同じ強さの行には要らない
    pg = own_row(tech="postgresql", at="neon", versions={"20": None}, evidence=[{"url": OFFICIAL, "quote": "PostgreSQL 18 and 20 are supported."}])
    for row, bad in ((pg, True), ({**pg, "versions": {"18": None}}, True), ({**pg, "versions": {"18": None}, "others": "使えない"}, False),
                     ({**pg, "state": "使えない", "condition": "x"}, False), ({**pg, "decision": "DC-001"}, False)):
        put(tmp_path, OWN, {"rows": [row]})
        assert (("error", "TF1", OWN) in codes(tmp_path)) == bad, row


@pytest.mark.parametrize("url,quote,says", [
    ("https://example.com/", "| Ruby 4.0 | `ruby4.0` | Amazon Linux 2023 |", "example.com"), ("https://docs.aws.amazon.com.example.com/a", "| Ruby 4.0 | `ruby4.0` | Amazon Linux |", "example.com"),
    ("https://raw.githubusercontent.com/someone/x/main/README.md", "| Ruby 4.0 | `ruby4.0` | Amazon Linux |", "someone"), (OFFICIAL, "Ruby", "20 字"), (OFFICIAL, "Amazon Linux 2023 is the base image.", "名前")])
def test_TF_UT_138_案件の表の根拠は_公式の頁のホストと_中身のある引用だけ(url, quote, says):
    data = real().data
    with pytest.raises(tool().TableError) as e:
        tool().Table(data, TODAY, {"rows": [own_row(evidence=[{"url": url, "quote": quote}])]})
    assert says in str(e.value)
    row = own_row(evidence=[{"url": "https://www.ruby-lang.org/en/", "quote": "Ruby 4.0 is the current stable version."}])
    with pytest.raises(tool().TableError):
        tool().Table(data, TODAY, {"rows": [row]})
    tool().Table(data, TODAY, {"hosts": ["www.ruby-lang.org"], "rows": [row]})


def test_TF_UT_139_下書きを貼れば_番号の誤りは出ない():
    """本物の表の名前を全部、揺らして下書きにし、そのまま fit に貼る。残る誤りは、人が決める版だけ。"""
    t = real()
    exact = set(t.data["exact"])
    for kind in ("techs", "places"):
        for v in t.data[kind].values():
            for name in (n for x in [*v["names"], *v.get("bare", [])] for n in ({x} if x in exact else shaken(x))):
                d, = tool().draft({"items": rows_of([{"choice": name}])}, t)
                rep = tool().check_stack({"items": rows_of([{"choice": name, "fit": d.fit}])}, t, {})
                assert d.fit and not d.unread and not [p for p in rep.problems if "@版" not in p] and not rep.notices, (name, d, rep.problems, rep.notices)


def test_TF_UT_140_下書きの命令は_貼れる行と_読めない語を出し_原本を書き換えない(tmp_path):
    put(tmp_path, STACK, {"items": [{"id": "TS-01", "choice": "nextjs 16 と Vite 7"}, {"id": "TS-02", "choice": "Neon", "fit": {"place": ["neon"]}}]})
    before = (tmp_path / STACK).read_text(encoding="utf-8")
    p = run(tmp_path, "draft")
    line = next(x for x in p.stdout.splitlines() if "fit:" in x)
    assert p.returncode == 0 and yaml.safe_load(line) == {"fit": {"tech": ["nextjs@16"]}} and "読めない: Vite 7" in p.stdout and "TS-02" not in p.stdout
    assert (tmp_path / STACK).read_text(encoding="utf-8") == before


def test_TF_UT_141_古くなる_30_日前から知らせる_注意の古さにも印を付ける(tmp_path):
    data = real().data
    rows = rows_of([{"fit": {"tech": ["python@3.14"], "at": ["vercel"]}}])
    for days, soon, old in ((59, False, False), (60, True, False), (90, True, False), (91, False, True)):
        rep = tool().check_stack({"items": rows}, tool().Table(data, datetime.date(2027, 1, 2) + datetime.timedelta(days=days)), {})
        assert any("2027-04-02" in n and "recheck" in n for n in rep.notices) == soon, days
        assert (rep.results[0].state == "未確認") == old and ("古い注意" in rep.text()) == old, days


def test_TF_UT_142_新しい案件の雛形の原本に_印と_fit_がある():
    for rel in (STACK, DRAFT):
        doc = yaml.safe_load((ROOT / "templates/blank/原本" / rel).read_text(encoding="utf-8"))
        assert doc["fit_required"] is True and all("fit" in i for i in doc["items"]), rel
    for name in ("design-docs", "req-docs"):                                # 説明の例は、そのまま写しても誤りにならない
        text = (ROOT / f".claude/skills/{name}/references/schemas.md").read_text(encoding="utf-8")
        body = text.split("\n## tech-stack.yaml")[1].split("```yaml\n")[1].split("```")[0]
        rep = tool().check_stack(yaml.safe_load(body), real(), {})
        assert rep.required and not rep.problems and not rep.stops(), (name, rep.problems)


@pytest.mark.listing
def test_TF_UT_143_版の期限の引用は_版と年の両方を含む():
    """日付だけの引用は、頁の版と期限の組が入れ替わっても当たり、見直しで気づけない。"""
    bad = []
    for r in real().data["rows"]:
        quotes = [q for e in r["evidence"] for q in (e["quote"] if isinstance(e["quote"], list) else [e["quote"]])]
        for v, until in (r.get("versions") or {}).items():
            year = [str(until.year)] if until else []
            if not any(re.search(rf"(?<![\d.]){re.escape(v)}(?!\d)", q) and all(y in q for y in year) for q in quotes):
                bad.append((r["tech"], r["at"], v, *year))
    assert not bad, bad


def test_TF_UT_144_引用の途中を省ける_離れすぎた文には当てない():
    t = table()
    t.data["rows"] = [{"tech": "java", "at": "fn", "evidence": [{"url": "https://e/1", "quote": "Java 25 (LTS) … Sep 2033"}]}]
    near, far = "Java 25 (LTS) Sep 2025 jdk-25.0.6 At least Sep 2033", "Java 25 (LTS) Sep 2025 jdk-25.0.6 At least Sep 2031 | Java 21 (LTS) Sep 2023 jdk-21.0.14 At least Sep 2033"
    assert list(tool().recheck(t, lambda url: near)) == [] and len(list(tool().recheck(t, lambda url: far))) == 1


def test_TF_UT_145_照らす欄は_客先の文書に出ない(tmp_path):
    """fit・fit_required・fit_off は、道具が読む値。文書の表の列が増え、読む人に要る列（捨てた案など）が押し出される。"""
    import render
    row = {"id": "TS-01", "layer": "RDB", "choice": "MySQL 8.4", "reason": "理由", "rejected": ["捨てた案の文"]}
    for rel in (STACK, DRAFT):
        put(tmp_path, rel, {"items": [row]})
        plain = render.sources(tmp_path)[rel]
        put(tmp_path, rel, {"fit_required": True, "fit_off": OFF, "items": [{**row, "fit": {"tech": ["other"], "name": "fit の中の名前"}}]})
        doc = render.sources(tmp_path)[rel]
        assert doc == plain, rel
        text = render.body_html(rel, doc)
        assert "捨てた案の文" in text and "fit" not in text, rel


def test_TF_UT_146_空の原本の_fit_は_番号と版で書くと分かる():
    for rel in (STACK, DRAFT):
        row = yaml.safe_load((ROOT / "templates/blank/原本" / rel).read_text(encoding="utf-8"))["items"][0]["fit"]
        text = str(row)
        assert "java@21" in text and "日時" not in text and "none を" not in text, (rel, row)


def test_TF_UT_147_頁の見直しは_変わった行と_読めなかった行を分ける(tmp_path, monkeypatch, capsys):
    """読めない頁（429・時間切れ・途中で切れた・壊れた返事）を「変わりなし」とも「文が消えた」とも言わない。終わりの値も分ける。"""
    import http.client
    import urllib.error
    import urllib.request
    fails = [urllib.error.HTTPError("https://e", 429, "Too Many Requests", {}, None), urllib.error.URLError("x"), TimeoutError("時間切れ"),
             http.client.IncompleteRead(b""), http.client.BadStatusLine("x"), ConnectionResetError("切れた")]
    fresh = copy.deepcopy(SPEC["table"])
    for r in fresh["rows"]:
        r["checked"] = datetime.date(2027, 1, 1)
    monkeypatch.setattr(tool(), "load", lambda root, today: tool().Table(fresh, today))

    def every(page, today="2027-01-02"):
        def fetch(*a, **k):
            if isinstance(page, Exception):
                raise page
            import io
            return io.BytesIO(page)
        monkeypatch.setattr(urllib.request, "urlopen", fetch)
        code = tool().main(["--root", str(tmp_path), "--today", today, "recheck"])
        return code, capsys.readouterr().out
    for f in fails:
        code, out = every(f)
        assert code == 3 and "見直す行 0 件" in out and "読めなかった行" in out and "読めなかった行 0 件" not in out, f
    code, out = every(b"<html>\\xe5\\xbc\\x95\\xe7\\x94\\xa8</html>")
    assert code == 4 and "見直す行 0 件" not in out and "読めなかった行 0 件" in out
    code, out = every(b"a q b")
    assert code == 0 and "見直す行 0 件" in out and "読めなかった行 0 件" in out and "期限" not in out
    for gone in (404, 410):                                                # 頁が無くなったのは、読めないのでなく根拠が消えた
        code, out = every(urllib.error.HTTPError("https://e", gone, "x", {}, None))
        assert code == 4 and "読めなかった行 0 件" in out and "無くなった" in out, gone
    # 未確認へ落ちる 30 日前から、同じ終わりの値で知らせる（頁が読めない時も）
    for page, today, want, text in ((b"a q b", "2027-03-01", 0, None), (b"a q b", "2027-03-02", 4, "2027-04-01"), (b"a q b", "2027-04-01", 4, "2027-04-01"),
                                    (b"a q b", "2027-04-02", 4, "すでに"), (fails[0], "2027-03-02", 4, "2027-04-01")):
        code, out = every(page, today)
        assert code == want and (("期限" not in out) if text is None else ("期限" in out and text in out)), (today, out)


def test_TF_UT_148_照らした時は_見ていない項目の名前を毎回出す():
    rep = tool().check_stack({"items": rows_of([{"fit": {"tech": ["java@21"], "at": ["fn"]}}])}, table(), {})
    line = next(x for x in rep.text().splitlines() if x.startswith("見ていない物"))
    assert all(w in line for w in ("使用許諾", "大きさ", "時間", "地域"))


# ---------------------------------------------------------------- 印（fit_required）と、行ごとの扱い
OFF = {"reason": "試しに作るだけの案件のため", "approved_by": "承認した人"}


def test_TF_UT_150_印は_要件と設計のどちらかにあれば効き_外すには理由と承認が要る(tmp_path):
    """要件の原本 × 設計の原本 × 外した理由 の総当たり。fit の無い行だけの案件が、凍結で止まるか。"""
    marks = {"無し": {}, "true": {"fit_required": True}, "false": {"fit_required": False}, "空": {"fit_required": None}, "文字": {"fit_required": "true"},
             "書き間違い": {"fit_requierd": True}, "書き間違い 2": {"Fit-Required": True}}
    offs = {"無し": None, "正しい": OFF, "理由だけ": {"reason": "x"}, "承認が未定": {**OFF, "approved_by": "TBD"}, "文字": "外す"}
    wrong, seen = [], set()
    for (r, req), (d, design), (o, off), side in itertools.product([("原本が無い", None), *marks.items()], marks.items(), offs.items(), ("req", "design")):
        if side == "req" and req is None:
            continue
        files = {DRAFT: req, STACK: design}
        for rel, mark in files.items():
            (tmp_path / rel).unlink(missing_ok=True)
            if mark is not None:
                put(tmp_path, rel, {**OLD, **mark, **({"fit_off": off} if off is not None and rel == (DRAFT if side == "req" else STACK) else {})})
        both = {r, d} - {"無し", "原本が無い"}
        want = bool(both - {"false"}) or ("false" in both and o != "正しい") or (not both and o not in ("無し", "正しい"))
        got = bool(codes(tmp_path))
        seen.add(want)
        if got != want:
            wrong.append((r, d, o, side, "止まるべきが通る" if want else "通るべきが止まる"))
        if not want and o == "正しい":
            assert any("外している" in m and OFF["reason"] in m and OFF["approved_by"] in m for *_, m in tool().spec_findings(tmp_path, TODAY)), (r, d)
    assert not wrong and seen == {True, False}, (len(wrong), wrong[:10])


def test_TF_UT_151_印のある案件で_行が_1_つも無ければ止める(tmp_path):
    for items in ([], None, [{"id": "TS-01", "choice": "x", "status": "削除"}]):
        put(tmp_path, STACK, {"fit_required": True, "items": items})
        assert codes(tmp_path) == [("warn", "TF1", STACK)], items


def test_TF_UT_152_凍結の時は_全部の行の扱いを_1_行ずつ出す():
    """本物の表の名前を揺らし、none・違う番号・other・違う版を書いた全部の形で、文と、書いた扱いが並んで出る。黙る形が無い。"""
    t, count = real(), 0
    names = {(k, x) for kind in ("techs", "places") for k, v in t.data[kind].items() for n in [*v["names"], *v.get("bare", [])] for x in shaken(n)} | {("?", "COBOL 2014"), ("?", "社内の共通基盤")}
    for key, name in sorted(names):
        for fit, says in (({"none": "この行は対象外"}, "照らさない: この行は対象外"), ({"tech": ["other"], "name": "自社の部品"}, "自社の部品"), ({"place": ["gcp"]}, "gcp"),
                          ({"tech": ["mysql@8.4"], "at": ["aws-rds"]}, "mysql@8.4"), ({"tech": ["sqlite"], "at": ["local"]}, "sqlite"), ({}, "誤り"), ("無し", "fit が無い")):
            row = {"id": "TS-07", "choice": name, "version": "8", **({} if fit == "無し" else {"fit": fit})}
            rep = tool().check_stack({"fit_required": True, "items": [row, {"id": "TS-08", "choice": "x", "fit": {"none": "y"}}]}, t, {})
            line, _ = rep.rows
            count += 1
            assert line.startswith("TS-07") and name in line and "版「8」" in line and says in line and "\n" not in line, line
            assert line in rep.text()
    assert count > 1000


def test_TF_UT_153_行ごとの扱いは_凍結の検査にだけ出し_前の版の案件では件数だけにする(tmp_path):
    import spec_check

    def lines(release, features=None):
        return [i["msg"] for i in spec_check.run(tmp_path, release, False, features=features).items if i["code"] == "TF2" and i["level"] == "info"]
    put(tmp_path, STACK, {"fit_required": True, "items": rows_of([{"choice": "認証の仕組み", "fit": {"none": "技術でない"}}, {"choice": "COBOL 2014", "fit": {"tech": ["other"], "name": "COBOL 2014"}}])})
    frozen = "\n".join(lines("spec"))
    assert "TS-01「認証の仕組み」" in frozen and "照らさない: 技術でない" in frozen and "TS-02「COBOL 2014」" in frozen and "表に無い" in frozen
    assert not any("TS-02「" in m for m in lines(None)) and any("照らさない行 1 件（TS-01）" in m for m in lines(None))
    put(tmp_path, STACK, OLD)
    assert len(lines("spec")) == 2


@pytest.mark.parametrize("choice,version,tech,shown", [
    ("Java", "8", "java@21", True), ("Java 8", None, "java@21", True), ("java", 3.1, "java@21", True), ("Java 21.0.3", None, "java@21", False), ("Java", "21", "java@21.0", False),
    ("C#", "13", "dotnet@10", True), ("何かの言語 8", None, "java@21", True), ("Java", None, "java@21", False), ("Java 8 から 21 へ", None, "java@21", False)])
def test_TF_UT_154_文の版と番号の版が違えば_名前を読まずに知らせる(choice, version, tech, shown):
    row = {"id": "TS-01", "choice": choice, "fit": {"tech": [tech], "at": ["fn"]}, **({} if version is None else {"version": version})}
    rep = tool().check_stack({"items": [row]}, table(), {})
    assert any(tech in n and "版が" in n for n in rep.notices) == shown, rep.notices


def test_TF_UT_155_other_の名前と_none_の理由に表の名前が出れば知らせる():
    for fit in ({"tech": ["other"], "name": "sqlite"}, {"none": "SQLite を使う"}):
        rep = tool().check_stack({"items": [{"id": "TS-01", "choice": "組み込みの DB", "fit": fit}]}, table(), {})
        assert any("SQLite" in n for n in rep.notices) and not rep.problems, fit


def test_TF_UT_156_読めない理由の改行と制御文字は_1_行に直す(tmp_path, monkeypatch, capsys):
    import urllib.request
    monkeypatch.setattr(tool(), "load", lambda root, today: table())

    def fetch(*a, **k):
        raise OSError("x\r~~~~~~~~~~~~~~~~\r\n@name\x1b[31m\u2028y")
    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    tool().main(["--root", str(tmp_path), "--today", "2027-01-02", "recheck"])
    out = capsys.readouterr().out
    assert not set(out) & set("\r\x1b\u2028") and all(" × " in x or x.startswith(("見直す行", "期限")) for x in out.splitlines())


def frozen(root, release="spec"):
    """凍結の検査が出す、技術の組の指摘（重さ, 番号, 文）。"""
    import spec_check
    return [(i["level"], i["code"], i["msg"]) for i in spec_check.run(root, release, False).items if i["code"] in ("TF1", "TF2")]


def test_TF_UT_157_要件に印があるのに_設計の原本がファイルごと無ければ_凍結を止める(tmp_path):
    stops = lambda release="spec": [m for level, code, m in frozen(tmp_path, release) if (level, code) == ("error", "TF1")]      # noqa: E731
    for mark in ({"fit_required": True}, {"fit_required": "true"}, {"required_fit": True}, {"fit_required": False}):
        put(tmp_path, DRAFT, {**BAD, **mark})
        assert len(stops()) == 1 and STACK in stops()[0], mark
        assert not stops(None) and not stops("req"), mark                       # 設計を書く前の段では言わない
    put(tmp_path, OWN, "rows: [ruby]\n")                                        # 表が読めなくても消えない
    assert any(STACK in m for m in stops())
    (tmp_path / OWN).unlink()
    for mark in ({}, {"fit_required": False, "fit_off": OFF}):                  # 前の版の案件と、理由をつけて外した案件
        put(tmp_path, DRAFT, {**OLD, **mark})
        assert not stops(), mark
    put(tmp_path, DRAFT, {**OLD, "fit_required": True})
    put(tmp_path, STACK, {"items": [{"id": "TS-01", "choice": "x", "fit": {"none": "技術でない"}}]})
    assert not stops()


def test_TF_UT_158_決定で通した行は_一覧に決定の番号が出る(tmp_path):
    """使えない組の、決定の有無・在る決定か・行の組み合わせの総当たりで、一覧の行と、実際の判定が合う。"""
    told = {"items": [{"id": "DC-001"}, {"id": "DC-002"}, {"id": "DC-003", "supersedes": ["DC-002"]}]}
    accepts = [None, "DC-001", "DC-002", "DC-009"]
    seen = set()
    for first, second in itertools.product(accepts, accepts):
        fits = [{**NG_FIT, **({"accept": [{**ACCEPT, "decision": dc}]} if dc else {})} for dc in (first, second)]
        rep = tool().check_stack({"fit_required": True, "items": [{**BAD["items"][0], "id": "TS-01", "fit": fits[0]}, {**BAD["items"][0], "id": "TS-02", "fit": fits[1]},
                                                                  {**BAD["items"][1], "id": "TS-03"}]}, real(), told)
        for rid, dc, line in zip(("TS-01", "TS-02"), (first, second), rep.rows):
            passed = not any(rid in r.rows for r in rep.stops())
            seen.add(passed)
            assert passed == (dc == "DC-001") and "使えない（" in line, line
            assert line.count("決定 DC-001 で通した") == passed and ("で通した" in line) == passed, line
    assert seen == {True, False}
    put(tmp_path, "docs/00-project/decisions.yaml", told)
    put(tmp_path, STACK, {**BAD, "items": [{**BAD["items"][0], "fit": {**NG_FIT, "accept": [ACCEPT]}}, BAD["items"][1]]})
    assert any("決定 DC-001 で通した" in m for _, _, m in frozen(tmp_path))


def test_TF_UT_159_一覧と知らせの文は_長くても切らない(tmp_path):
    long = "あ" * 300
    put(tmp_path, STACK, {"fit_required": True, "items": [
        {"id": "TS-01", "choice": f"{long} COBOL 2014 を使う", "version": f"{long} 8.4", "fit": {"none": f"{long} 対象外の理由"}},
        {"id": "TS-02", "choice": f"{long} 7.1", "fit": {"tech": ["other"], "name": f"{long} 社内の部品"}},
        {"id": "TS-03", "choice": f"{long} Java 8", "fit": {"tech": ["java@21"]}}]})
    got = [m for _, _, m in frozen(tmp_path)]
    line = {i: next(m for m in got if m.startswith(f"{i}「")) for i in ("TS-01", "TS-02", "TS-03")}
    assert all(x in line["TS-01"] for x in ("COBOL 2014 を使う", "8.4", "対象外の理由")) and "社内の部品" in line["TS-02"]
    assert any(m.startswith("TS-03: fit の java@21 の版が") and "Java 8" in m for m in got)
    put(tmp_path, STACK, {**OLD, "fit_required": False, "fit_off": {"reason": f"{long} 外した訳", "approved_by": "承認した人"}})
    assert any("外した訳" in m for _, _, m in frozen(tmp_path))


@pytest.mark.parametrize("top,row", [({"required_fit": True}, {}), ({"must_fit": True}, {}), ({"meta": {"fit_required": True}}, {}), ({"meta": {"requires_fit": True}}, {}), ({}, {"fit_required": True})],
                         ids=["required_fit", "must_fit", "meta の中", "meta の中の似た名前", "行の中"])
@pytest.mark.parametrize("rel", [STACK, DRAFT])
def test_TF_UT_160_印の場所か名前が違えば_1_行で知らせ_凍結では止める(tmp_path, rel, top, row):
    put(tmp_path, STACK, OLD)
    assert not [x for x in frozen(tmp_path) if x[0] == "error"]
    put(tmp_path, rel, {**OLD, **top, "items": [{**OLD["items"][0], **row}, *OLD["items"][1:]]})
    got = [m for level, code, m in frozen(tmp_path) if (level, code) == ("error", "TF1")]
    assert len(got) == 1 and "印の場所か名前が違う" in got[0] and list({**top.get("meta", top), **row})[0] in got[0], got


def test_TF_UT_161_印に似ていない欄は_止めない(tmp_path):
    put(tmp_path, STACK, {**OLD, "meta": {"title": "x", "benefit": "y", "required": True}, "profit": 1, "items": [{**r, "outfit": "x", "required": True} for r in OLD["items"]]})
    assert not [x for x in frozen(tmp_path) if x[0] == "error"]
