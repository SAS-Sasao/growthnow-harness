"""改版履歴と表紙の名前のシナリオ（外の輪。features/byname.feature）。人の名前は全部架空。"""
import pathlib
import subprocess

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when

import people
import revisions as REV

HERE = pathlib.Path(__file__).resolve().parent
scenarios(str(HERE / "features/byname.feature"))

SRC = "docs/01-requirements/02-business/business-requirements.yaml"
WHO = {"山田 花子": {"id": "SH-01", "role": "発注元の責任者", "dept": "情報システム部", "side": "発注元"},
       "佐藤 一郎": {"id": "SH-11", "role": "要件定義の担当", "dept": "開発 1 部", "side": "開発側"},
       "鈴木 次郎": {"id": "SH-12", "role": "画面の担当", "dept": "開発 1 部", "side": "開発側"},
       "高橋 三郎": {"id": "SH-13", "role": "開発側の PM", "dept": "PM 部", "side": "開発側"}}


def git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


def write(root, rel, data):
    p = pathlib.Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def names(text):
    return [x.strip() for x in text.split("・")]


@pytest.fixture
def case(tmp_path):
    """root: 案件、ids: 名前 → 人の ID、revs: 改版の記録、rows: 改版履歴の行。"""
    git(tmp_path, "init", "-q")
    write(tmp_path, SRC, "processes: []\n")
    return {"root": tmp_path, "ids": {}, "revs": []}


def save_people(case, rows):
    case["ids"].update({r["name"]: r["id"] for r in rows if r.get("name")})
    write(case["root"], people.PEOPLE_FILE, {"items": rows})


def save_revisions(case, *recs):
    case["revs"] += recs
    write(case["root"], REV.FILE, {"revisions": case["revs"]})


def tag(case, name):
    git(case["root"], "add", "-A")
    git(case["root"], "commit", "-qm", name)
    git(case["root"], "tag", name)


def history(case, doc="DOC-R01", prefix="req", src=SRC, working=None):
    pp = people.load(case["root"])
    return REV.rows(case["root"], doc, prefix, [src], working, "2027-03-01", pp.byname)


@given(parsers.re(r"参画者の表に (?P<who>.+) がいる"))
def _people(case, who):
    save_people(case, [{**WHO[n], "name": n} for n in names(who)])


@given(parsers.re(r"req/v2 で (?P<a>.+?) が「(?P<pa>.+?)」を、(?P<b>.+?) が「(?P<pb>.+?)」を直し、(?P<rv>.+?) が見て、(?P<ap>.+?) が承認した"))
def _two(case, a, pa, b, pb, rv, ap):
    i = case["ids"]
    save_revisions(case,
                   {"version": "req/v1", "date": "2027-01-10", "approved_by": i[ap],
                    "changes": [{"by": i[a], "summary": "初版", "reviewed_by": i[rv]}]},
                   {"version": "req/v2", "date": "2027-02-01", "kind": "内容", "reason": "レビューの指摘", "approved_by": i[ap],
                    "changes": [{"by": i[a], "place": pa, "summary": "業務の流れを足した", "reviewed_by": i[rv]},
                                {"by": i[b], "place": pb, "summary": "画面を 1 つ足した", "reviewed_by": i[rv]}]})
    tag(case, "req/v1")
    write(case["root"], SRC, "processes: [{id: BP-01, name: 受注}]\n")
    tag(case, "req/v2")


@when("業務要件定義書の改版履歴を作る")
def _history(case):
    case["rows"] = history(case)


def of(case, ver):
    return [r for r in case["rows"] if r["version"] == ver]


@then(parsers.re(r"(?P<ver>v\d+) の行は (?P<n>\d+) 行で、改版者は順に (?P<who>.+) である"))
def _authors(case, ver, n, who):
    assert len(of(case, ver)) == int(n) and [r["author"] for r in of(case, ver)] == names(who)


@then(parsers.re(r"(?P<ver>v\d+) の行の改版した所は順に (?P<places>.+) である"))
def _places(case, ver, places):
    assert [r["place"] for r in of(case, ver)] == names(places)


@then(parsers.re(r"(?P<ver>v\d+) のどの行も、レビュー者は (?P<rv>.+?)、承認者は (?P<ap>.+?)、日付は (?P<day>[\d-]+) である"))
def _same(case, ver, rv, ap, day):
    assert {(r["reviewer"], r["approver"], r["date"]) for r in of(case, ver)} == {(rv, ap, day)}
