"""実装の範囲を業務機能で決め、始める前に作る機能の一覧を出して人に聞く（tools/build_scope.py）。"""
import itertools
import json
import pathlib
import re
import subprocess

import pytest
import yaml
from test_lead_hooks import LEAD, bash, project  # noqa: F401  同じ守りの呼び方を使う

import build_scope as BS

ROOT = pathlib.Path(__file__).resolve().parents[2]
SKILL = ROOT / ".claude/skills/build-loop/SKILL.md"

MODULES = [
    {"id": "MD-01", "name": "order", "label": "受注", "layer": "domain", "fn": ["FN-001", "FN-002", "FN-009"]},
    {"id": "MD-02", "name": "inventory", "label": "在庫", "layer": "domain", "fn": ["FN-003"]},
    {"id": "MD-03", "name": "billing", "label": "請求", "layer": "domain", "fn": ["FN-004"]},
    {"id": "MD-04", "name": "access", "label": "利用者と権限", "layer": "domain", "fn": ["FN-005"]},
    {"id": "MD-05", "name": "order_app", "label": "受注の処理", "layer": "application", "fn": ["FN-001", "FN-002", "FN-006"]},
    {"id": "MD-06", "name": "persistence", "label": "DB のリポジトリ", "layer": "adapter", "fn": ["FN-001", "FN-003"]},
]
FUNCTIONS = [("FN-001", "受注登録", ["SC-01"]), ("FN-002", "受注確定", ["SC-02"]), ("FN-003", "在庫照会", ["SC-03"]), ("FN-004", "締め", []),
             ("FN-005", "ログイン", ["SC-04"]), ("FN-006", "EDI 注文取込", []), ("FN-009", "受注一覧", ["SC-05"])]
MODULES_YAML = "docs/02-design/05-modules/modules.yaml"
FEATURES = {
    "order": [("登録する", "FN-001"), ("確定する", "FN-001 FN-002"), ("締めた月は直せない", "FN-002 FN-004"), ("ログインした人だけ", "FN-001 FN-005")],
    "edi": [("取り込む", "FN-006"), ("二重に取り込まない", "FN-006")],
    "inventory": [("在庫を見る", "FN-003")],
    "reports": [("受注の一覧", "FN-009"), ("請求の一覧", "FN-004"), ("請求の帳票", "FN-004"), ("締めの帳票", "FN-004")],
    "access": [("ログインする", "FN-005")],
}


def put(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if isinstance(text, str) else yaml.safe_dump(text, allow_unicode=True), encoding="utf-8")


def feature(name, scenarios):
    return f"# language: ja\n機能: {name}\n" + "".join(
        f"\n  {' '.join('@' + t for t in tags.split())}\n  シナリオ: {title}\n    前提 何かがある\n" for title, tags in scenarios)


def git(root, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=root, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def case(tmp_path, monkeypatch):
    put(tmp_path, "docs/02-design/05-modules/modules.yaml", {"items": MODULES})
    put(tmp_path, "docs/02-design/01-functions/functions.yaml", {"items": [{"id": i, "name": n, "screens": s} for i, n, s in FUNCTIONS]})
    put(tmp_path, "docs/02-design/02-screens/screens.yaml", {"items": [{"id": f"SC-0{k}", "name": f"画面{k}"} for k in range(1, 6)]})
    for name, scenarios in FEATURES.items():
        put(tmp_path, f"specs/features/sales/{name}.feature", feature(name, scenarios))
    put(tmp_path, "docs/00-project/test-locks/access.json", json.dumps({"files": {}}))
    put(tmp_path, "tests/steps/access/test_access.py", "from pytest_bdd import scenarios\nscenarios('sales/access.feature')\n")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "x")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    freeze(tmp_path, 1)
    for k in ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD", "CLAUDE_CODE_ENTRYPOINT"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def freeze(root, n, features="features: all"):
    git(root, "tag", "-a", f"spec/v{n}", "-m", "設計の承認", "-m", features)


def plan(root, *words, **kw):
    return BS.plan(root, BS.parse(root, list(words)), **kw)


def ids(rows):
    return [r.id for r in rows]


# ---------------------------------------------------------------- 呼び方
@pytest.mark.parametrize("words, want", [
    (["12"], {"issue": 12}),                                                                  # 今までの呼び方
    (["#12"], {"issue": 12}),
    (["12", "--mode", "続き"], {"issue": 12, "mode": "続き"}),
    (["12", "--mode", "改訂", "--deploy", "poc", "--limit", "90"], {"issue": 12, "mode": "改訂", "deploy": "poc", "limit": 90}),
    (["specs/features/sales/order.feature"], {"features": ["specs/features/sales/order.feature"]}),
    (["sales/order.feature", "--deploy", "aws"], {"features": ["specs/features/sales/order.feature"], "deploy": "aws"}),
    (["12", "sales/order"], {"issue": 12, "features": ["specs/features/sales/order.feature"]}),
    (["受注"], {"units": ["受注"]}),                                                           # 足した呼び方
    (["受注", "在庫"], {"units": ["受注", "在庫"]}),
    (["受注・在庫"], {"units": ["受注", "在庫"]}),
    (["受注、在庫", "--mode=初回"], {"units": ["受注", "在庫"], "mode": "初回"}),
    (["FN-001", "在庫"], {"units": ["在庫"], "fns": ["FN-001"]}),
    (["受注登録"], {"fns": ["FN-001"]}),
    (["　受注 ", "在庫"], {"units": ["受注", "在庫"]}),                                          # 書き方の揺れ
    (["受注　在庫"], {"units": ["受注", "在庫"]}),
    (["ＦＮ－００１", "１２"], {"fns": ["FN-001"], "issue": 12}),
    (["fn-001"], {"fns": ["FN-001"]}),
    (["受注", "--limit", "180分"], {"units": ["受注"], "limit": 180}),
    (["受注", "--limit", "180", "分"], {"units": ["受注"], "limit": 180}),
    (["受注", "--limit=１８０"], {"units": ["受注"], "limit": 180}),
    (["受注", "--until", "build", "--env", "none", "--input", "docs/x.yaml"], {"units": ["受注"]}),   # /pj の答えが付いてきても読める
])
def test_今の呼び方を残したまま_業務機能と機能の番号でも呼べる(case, words, want):
    call = BS.parse(case, words)
    empty = {"units": [], "fns": [], "features": [], "issue": None, "mode": None, "deploy": None, "limit": None}
    assert {k: getattr(call, k) for k in empty} == {**empty, **want}


@pytest.mark.parametrize("words, say", [
    (["経理"], "受注・在庫・請求・利用者と権限"),              # 無い名前なら、選べる名前を出す
    (["FN-999"], "FN-999"),
    (["sales/none.feature"], "none"),
    (["受注", "--mode", "急ぎ"], "初回"),
    (["受注", "--deploy", "gcp"], "local"),
    (["受注", "--limit", "長め"], "分"),
    (["受注", "--limt", "90"], "--limt"),
])
def test_読めない呼び方は_選べる物を出して止まる(case, words, say):
    with pytest.raises(BS.ScopeError, match=re.escape(say)):
        BS.parse(case, words)


def test_2_つに当たる名前は_選ばずに両方を出して聞く(case):
    put(case, MODULES_YAML, {"items": [*MODULES, {"id": "MD-07", "name": "order2", "label": "受注", "layer": "domain", "fn": ["FN-003"]},
                                       {"id": "MD-08", "name": "login", "label": "ログイン", "layer": "domain", "fn": ["FN-005"]}]})
    with pytest.raises(BS.ScopeError, match="MD-01.*MD-07"):
        BS.parse(case, ["受注"])
    with pytest.raises(BS.ScopeError, match="MD-08.*FN-005"):
        BS.parse(case, ["ログイン"])
    assert ids(plan(case, "MD-07").make) == ["FN-003"]                     # 番号で書けば選べる


def test_空白や中黒の入った名前も読める(case):
    put(case, MODULES_YAML, {"items": [*MODULES, {"id": "MD-07", "name": "x", "label": "返品 受付", "layer": "domain", "fn": ["FN-003"]},
                                       {"id": "MD-08", "name": "y", "label": "締め・督促", "layer": "domain", "fn": ["FN-004"]}]})
    assert BS.parse(case, ["返品", "受付", "受注"]).units == ["返品 受付", "受注"]
    assert BS.parse(case, ["締め・督促"]).units == ["締め・督促"]


def test_引数の説明と_Skill_の引数の欄が_道具の表と同じ():
    head = yaml.safe_load(SKILL.read_text(encoding="utf-8").split("---\n")[1])
    assert head["argument-hint"] == BS.hint()
    for old in ("[Issue 番号]", "[feature のファイル]", "[--mode 初回|改訂|続き]", "[--deploy local|poc|aws]", "[--limit 分]"):
        assert old in head["argument-hint"], old
    assert "業務機能" in head["description"] and "loop:ok" in head["description"]


# ---------------------------------------------------------------- 一覧
def test_業務機能から_作る機能と_シナリオの数と_画面と_状態を出す(case):
    p = plan(case, "受注")
    assert ids(p.make) == ["FN-001", "FN-002", "FN-006"]                 # 業務の機能と、その処理が受け持つ機能。受注一覧は帳票の側
    assert p.features == {"specs/features/sales/edi.feature": None, "specs/features/sales/order.feature": None}
    assert p.total == 6
    first = p.make[0]
    assert (first.name, first.screens, first.scenarios, first.state) == ("受注登録", ["画面1"], 3, "これから作る")


def test_入っていない機能を_わけとおすすめを付けて出す(case):
    ask = {r.id: r for r in plan(case, "受注").ask}
    assert list(ask) == ["FN-009", "FN-004"]
    assert ask["FN-009"].add and "reports" in ask["FN-009"].why and "1 本" in ask["FN-009"].why
    assert not ask["FN-004"].add and "1 本" in ask["FN-004"].why and "まだ無い" in ask["FN-004"].why


def test_先に要る機能は_できているかを付けて別に出す(case):
    p = plan(case, "受注")
    assert [(r.id, r.state) for r in p.needs] == [("FN-005", "作成済み")]


def test_main_に入っていない確定と_結び付いていないシナリオは_途中と出す(case):
    put(case, "docs/00-project/test-locks/order.json", json.dumps({"files": {}}))
    assert plan(case, "FN-001").make[0].state == "途中"                   # 手元にだけある
    git(case, "add", "-A")
    git(case, "commit", "-q", "-m", "y")
    git(case, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert plan(case, "FN-001").make[0].state == "途中"                   # シナリオが試験に結び付いていない
    put(case, "tests/steps/order/test_order.py", "from pytest_bdd import scenarios\nscenarios('sales/order.feature')\n")
    assert plan(case, "FN-001").make[0].state == "作成済み"


def test_足すと_別の業務のシナリオは_その機能の分だけ入る(case):
    p = plan(case, "受注", add=["受注一覧"])
    assert ids(p.make) == ["FN-001", "FN-002", "FN-006", "FN-009"]
    assert p.features["specs/features/sales/reports.feature"] == ["FN-009"]
    assert p.total == 7 and "FN-009" not in ids(p.ask)


def test_外すと_その機能だけのシナリオが抜け_空のシナリオのファイルは消える(case):
    p = plan(case, "受注", drop=["FN-006"])
    assert ids(p.make) == ["FN-001", "FN-002"] and p.total == 4
    assert list(p.features) == ["specs/features/sales/order.feature"]
    with pytest.raises(BS.ScopeError, match="作る機能が無い"):
        plan(case, "在庫", drop=["FN-003"])


def test_タグの半分以上が範囲に入るシナリオのファイルだけを採る(case):
    put(case, "specs/features/sales/mixed.feature", feature("mixed", [("a", "FN-003"), ("b", "FN-004")]))
    assert "specs/features/sales/mixed.feature" in plan(case, "在庫").features
    put(case, "specs/features/sales/mixed.feature", feature("mixed", [("a", "FN-003"), ("b", "FN-004"), ("c", "FN-005")]))
    assert "specs/features/sales/mixed.feature" not in plan(case, "在庫").features


def test_シナリオのファイルで呼ぶと_そのファイルだけが範囲になる(case):
    p = plan(case, "sales/order")
    assert p.features == {"specs/features/sales/order.feature": None} and ids(p.make) == ["FN-001", "FN-002"]
    with pytest.raises(BS.ScopeError, match="範囲"):
        plan(case, "--mode", "初回")


def test_シナリオの無い機能は_作れないと出す(case):
    data = yaml.safe_load((case / "docs/02-design/01-functions/functions.yaml").read_text(encoding="utf-8"))
    data["items"].append({"id": "FN-010", "name": "受注の取込の取消"})
    put(case, "docs/02-design/01-functions/functions.yaml", data)
    mods = [dict(m, fn=[*m["fn"], "FN-010"]) if m["id"] == "MD-01" else m for m in MODULES]
    put(case, "docs/02-design/05-modules/modules.yaml", {"items": mods})
    row = {r.id: r for r in plan(case, "受注").ask}["FN-010"]
    assert not row.add and "シナリオが無い" in row.why
    with pytest.raises(BS.ScopeError, match="シナリオが無い"):
        plan(case, "FN-010")


def test_出す文に_一覧と問いと4つの答えがある(case):
    text = BS.to_text(plan(case, "受注"))
    for word in ("作る予定の機能: 3 件（シナリオ 6 本）", "FN-001", "受注登録", "画面1", "これから作る", "足すか決めてほしいもの", "先に要る機能: ログイン（作成済み）",
                 "これでよいですか。追加しますか。", "このまま始める", "おすすめのとおり足して始める（受注一覧）", "自分で選んで足す・外す", "やめる", "確かめの番号: "):
        assert word in text, word
    added = BS.to_text(plan(case, "受注", add=["FN-009"], drop=["FN-006"]))
    assert "足した: 受注一覧" in added and "外した: EDI 注文取込" in added
    assert "おすすめのとおり" not in BS.to_text(plan(case, "在庫"))         # 足すおすすめが無ければ、その答えを出さない


# ---------------------------------------------------------------- 設計が欠けている案件
LACKS = {
    "モジュールの表が無い": lambda r: (r / MODULES_YAML).unlink(),
    "業務の段が無い": lambda r: put(r, MODULES_YAML, {"items": [m for m in MODULES if m["layer"] != "domain"]}),
    "業務の名前が空": lambda r: put(r, MODULES_YAML, {"items": [dict(m, label="") for m in MODULES]}),
    "機能のタグが無い": lambda r: [put(r, f"specs/features/sales/{n}.feature", feature(n, [(t, "") for t, _ in rows]).replace("@\n", "\n")) for n, rows in FEATURES.items()],
    "シナリオが無い": lambda r: [p.unlink() for p in (r / "specs/features").rglob("*.feature")],
}


@pytest.mark.parametrize("lack", LACKS)
@pytest.mark.parametrize("words", [["受注"], ["FN-001"], ["sales/order.feature"], ["12"]])
def test_設計が欠けていても_落ちずに_空の範囲では聞かない(case, lack, words, capsys, monkeypatch):
    LACKS[lack](case)
    monkeypatch.setattr(BS.gh_rest, "api", lambda *a, **k: {"body": "- feature: `specs/features/sales/order.feature`\n"})
    monkeypatch.setenv("GH_REPO", "o/r")
    code = BS.main(["--root", str(case), "show", *words])
    out = capsys.readouterr()
    if words[0] in ("sales/order.feature", "12") and lack != "シナリオが無い":      # シナリオのファイルでの呼び方は、今までどおり動く
        assert code == 0 and "（シナリオ 4 本）" in out.out and "これでよいですか" in out.out
    elif code == 0:
        assert words == ["FN-001"] and "作る予定の機能: 1 件" in out.out
    else:
        assert code == 1 and out.err.strip() and "Traceback" not in out.err and "これでよいですか" not in out.out


# ---------------------------------------------------------------- 凍結した版
@pytest.mark.parametrize("line, missing", [
    ("features: all", []), ("features: sales/order sales/edi", []), ("features: sales", []), ("（古い形で、行が無い）", []),
    ("features: sales/order", ["edi"]), ("features: sales/access", ["edi", "order"]),
])
def test_凍結した版に入っていないシナリオのファイルは_名前を出して始めない(case, line, missing):
    freeze(case, 2, line)
    p = plan(case, "受注")
    assert [pathlib.Path(f).stem for f in p.unfrozen] == missing
    if missing:
        assert all(m in BS.to_text(p).split("凍結した版（spec/v2）に入っていない", 1)[1] for m in missing)
        with pytest.raises(BS.ScopeError, match="凍結"):
            BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
        assert gate(case, "loop:run", body())["go"] is False
    else:
        BS.record(case, case / RUN, p, by="hanako", seen=p.seen)


def test_凍結のタグが手元に無ければ_始めずに_取り寄せ方を出す(case):
    git(case, "tag", "-d", "spec/v1")
    p = plan(case, "受注")
    assert "git fetch --tags" in BS.to_text(p)
    with pytest.raises(BS.ScopeError, match="git fetch --tags"):
        BS.record(case, case / RUN, p, by="hanako", seen=p.seen)


# ---------------------------------------------------------------- 答えの記録と、続き
RUN = "docs/00-project/runs/20270102-1500-build.yaml"


def test_答えた人と日時と範囲を_実行の記録に残す(case):
    put(case, RUN, "run_id: x   # 注記\nstages: []\n")
    p = plan(case, "受注", add=["FN-009"])
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    text = (case / RUN).read_text(encoding="utf-8")
    assert "# 注記" in text                                             # ほかの行は書き換えない
    got = yaml.safe_load(text)
    scope = got["scope"]
    assert got["stages"] == [] and scope["units"] == ["受注"] and scope["fn"] == ["FN-001", "FN-002", "FN-006", "FN-009"]
    assert scope["answered_by"] == "hanako" and scope["answered_at"] and scope["seen"] == p.seen and scope["paths"]
    BS.record(case, case / RUN, plan(case, "在庫"), by="hanako", seen=plan(case, "在庫").seen)
    again = yaml.safe_load((case / RUN).read_text(encoding="utf-8"))
    assert again["scope"]["units"] == ["在庫"] and again["run_id"] == "x"   # 変えたら書き直し、2 つにしない


def test_見せた一覧と違う範囲は記録しない(case):
    p = plan(case, "受注")
    with pytest.raises(BS.ScopeError, match="もう一度"):
        BS.record(case, case / RUN, p, by="hanako", seen="000000000000")
    with pytest.raises(BS.ScopeError, match="答えた人"):
        BS.record(case, case / RUN, p, by=" ", seen=p.seen)
    assert not (case / RUN).exists()


def test_続きは範囲が同じなら聞かず_機能かシナリオが増減したら聞く(case):
    p = plan(case, "受注")
    assert BS.answered(case, BS.parse(case, ["受注", "--mode", "続き"]), p) is None     # まだ答えが無い
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    go_on = BS.parse(case, ["受注", "--mode", "続き"])
    assert BS.answered(case, go_on, p)["answered_by"] == "hanako"
    assert BS.answered(case, BS.parse(case, ["受注"]), p) is None                        # 続きでなければ、いつも聞く
    put(case, "specs/features/sales/order.feature", feature("order", FEATURES["order"] + [("取り消す", "FN-001")]))
    assert BS.answered(case, go_on, plan(case, "受注")) is None


def test_続きで範囲を書かなければ_前の記録の範囲を使う(case, capsys):
    p = plan(case, "受注", add=["FN-009"])
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    assert BS.main(["--root", str(case), "show", "--mode", "続き"]) == 0
    out = capsys.readouterr().out
    assert "受注一覧" in out and "聞かずに始めてよい" in out and "hanako" in out and "これでよいですか" not in out


def test_命令で一覧を出し_答えを記録できる(case, capsys):
    root = ["--root", str(case)]
    assert BS.main([*root, "show", "受注", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["ask_person"] is True and [r["id"] for r in got["make"]] == ["FN-001", "FN-002", "FN-006"]
    assert BS.main([*root, "record", "受注", "--run", RUN, "--by", "hanako", "--seen", got["seen"]]) == 0
    assert yaml.safe_load((case / RUN).read_text(encoding="utf-8"))["scope"]["answered_by"] == "hanako"
    assert BS.main([*root, "show", "経理"]) == 1
    assert "選べる" in capsys.readouterr().err


CHANGES = {
    "モジュールの表": lambda r: put(r, MODULES_YAML, {"items": [dict(m, fn=[*m["fn"], "FN-003"]) if m["id"] == "MD-01" else m for m in MODULES]}),
    "シナリオのタグ": lambda r: put(r, "specs/features/sales/order.feature", feature("order", [*FEATURES["order"][:3], ("ログインした人だけ", "FN-001")])),
    "シナリオの増減": lambda r: put(r, "specs/features/sales/order.feature", feature("order", FEATURES["order"][:3])),
    "凍結の版": lambda r: freeze(r, 2),
}


@pytest.mark.parametrize("what", CHANGES)
def test_見せた後に設計が変わったら_記録も_始めた後の続きも止まる(case, what):
    p = plan(case, "受注")
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    CHANGES[what](case)
    with pytest.raises(BS.ScopeError, match="もう一度"):                     # 見せた後
        BS.record(case, case / "docs/00-project/runs/20270102-1600-build.yaml", plan(case, "受注"), by="hanako", seen=p.seen)
    with pytest.raises(BS.ScopeError, match="もう一度"):                     # 始めた後
        BS.todo(case, case / RUN)


def test_作る物は_記録から読む(case, capsys):
    p = plan(case, "受注", add=["FN-009"], drop=["FN-002"])
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    rows = {pathlib.Path(r["feature"]).stem: r for r in BS.todo(case, case / RUN)}
    assert list(rows) == ["edi", "order", "reports"]
    assert rows["reports"]["scenarios"] == ["受注の一覧"]                    # 足した機能の分だけ
    assert rows["order"]["left_out"] == ["締めた月は直せない"]                # 外した機能だけのシナリオは、名前を出す
    assert BS.main(["--root", str(case), "todo", "--run", RUN]) == 0
    assert "締めた月は直せない" in capsys.readouterr().out
    put(case, RUN, "run_id: y\n")
    assert BS.main(["--root", str(case), "todo", "--run", RUN]) == 1           # 答えの記録が無ければ、作る物を出さない


@pytest.mark.parametrize("locked, done, want", [
    ([], [], ["これから", "これから"]),
    (["edi"], [], ["続きから", "これから"]),                                 # 1 本目の途中
    (["edi"], ["edi"], ["済み", "これから"]),                               # 1 本目の後
    (["edi", "order"], ["edi"], ["済み", "続きから"]),                       # 2 本目の途中
    (["edi", "order"], ["edi", "order"], ["済み", "済み"]),
])
def test_止まった所から_次に作るシナリオのファイルが分かる(case, locked, done, want):
    p = plan(case, "受注")
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    for name in locked:
        put(case, f"docs/00-project/test-locks/{name}.json", json.dumps({"files": {}}))
    for name in done:
        BS.finish(case, case / RUN, f"specs/features/sales/{name}.feature")
    assert [r["state"] for r in BS.todo(case, case / RUN)] == want
    later = "docs/00-project/runs/20270103-0900-build.yaml"                  # 続きの記録に、済んだ物を引き継ぐ
    again = plan(case, "受注")
    BS.record(case, case / later, again, by="hanako", seen=again.seen)
    assert [r["state"] for r in BS.todo(case, case / later)] == want


@pytest.mark.parametrize("env", [{"GROWTHNOW_LOOP": "1"}, {"GROWTHNOW_LEAD": "1"}, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}])
def test_人がいない時は_答えが無ければ_0_でない値で止まる(case, env, monkeypatch, capsys):
    p = plan(case, "受注")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    root = ["--root", str(case)]
    assert BS.main([*root, "show", "受注"]) == 3
    out = capsys.readouterr().out
    assert "作る予定の機能" in out and "自分で答えない" in out
    assert BS.main([*root, "record", "受注", "--run", RUN, "--by", "hanako", "--seen", p.seen]) == 1       # 自分で書いた答えは受けない
    assert not (case / RUN).exists()
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    assert BS.main([*root, "show", "受注", "--mode", "続き"]) == 0                                        # 前に人が答えた範囲と同じ
    later = "docs/00-project/runs/20270103-0900-build.yaml"
    assert BS.main([*root, "record", "受注", "--run", later]) == 1
    assert BS.main([*root, "record", "受注", "--mode", "続き", "--run", later]) == 0                       # 続きの記録には、前に答えた人を写す
    assert yaml.safe_load((case / later).read_text(encoding="utf-8"))["scope"]["answered_by"] == "hanako"


# ---------------------------------------------------------------- 範囲の外
def work(case, **files):
    p = plan(case, "受注")
    BS.record(case, case / RUN, p, by="hanako", seen=p.seen)
    for rel, text in files.items():
        put(case, rel, text)
    git(case, "add", "-A")
    git(case, "commit", "-q", "-m", "work")


def test_範囲の外を変えた所だけを_理由の有無を付けて出す(case):
    work(case, **{"src/app/domain/order/model.py": "", "src/app/application/order_app/change.py": "", "tests/unit/order/test_a.py": "",
                  "src/web/internal/src/screens/edi/List.tsx": "", "src/app/adapter/persistence/rows.py": "", "db/migrations/0001.sql": "",
                  "src/app/domain/inventory/stock.py": "", "src/app/domain/billing/close.py": ""})
    assert BS.outside(case, "origin/main") == [("src/app/domain/billing/close.py", ""), ("src/app/domain/inventory/stock.py", "")]
    run = case / RUN
    run.write_text(run.read_text(encoding="utf-8") + 'scope_allow:\n  - {path: src/app/domain/inventory/, reason: 取消で引当を戻すため}\n', encoding="utf-8")
    assert BS.outside(case, "origin/main") == [("src/app/domain/billing/close.py", ""), ("src/app/domain/inventory/stock.py", "取消で引当を戻すため")]
    text = BS.outside_text(BS.outside(case, "origin/main"))
    assert "理由なし" in text and "取消で引当を戻すため" in text


def test_範囲の記録が無い変更では_外を数えない(case):
    put(case, "src/app/domain/billing/close.py", "")
    git(case, "add", "-A")
    git(case, "commit", "-q", "-m", "work")
    assert BS.outside(case, "origin/main") is None
    assert BS.main(["--root", str(case), "outside", "--base", "origin/main"]) == 0


# ---------------------------------------------------------------- Actions（Issue に一覧を書いて止まり、人の答えで始める）
BOT = "github-actions[bot]"


def body(units="受注", feature_="", mode="初回", add="", drop=""):
    return (f"- 入口: {mode}\n- 業務機能: {units}\n- 足す機能: {add}\n- 外す機能: {drop}\n- デプロイ先: local\n\n- feature: {feature_}\n")


def gate(case, label, text, comments=(), who="hanako", kind="User", may="write", at="2027-01-02T12:00:00Z"):
    return BS.issue_gate(case, label=label, body=text, comments=list(comments), sender=who, sender_type=kind, permission=may, at=at)


def said(got, at, login=BOT):
    return {"login": login, "body": got["comment"], "at": at}


def shown(case, text=None, at="2027-01-02T10:00:00Z", login=BOT):
    return said(gate(case, "loop:run", text or body()), at, login)


def test_loop_run_では_一覧を_Issue_に書いて止まる(case):
    got = gate(case, "loop:run", body())
    assert got["go"] is False and "受注登録" in got["comment"] and "`loop:ok`" in got["comment"]
    assert got["add"] == ["loop:blocked"]                                # 人を待っている印
    assert "ラベルが無いとき" in got["comment"]                            # 今ある案件にラベルが無くても、始め方が分かる


def test_loop_ok_で見せた一覧のとおりなら_その記録を渡して始める(case, monkeypatch):
    text = body(add="FN-009", drop="FN-006")
    got = gate(case, "loop:ok", text, [shown(case, text)])
    assert got["go"] is True and "hanako" in got["comment"] and "loop:blocked" in got["remove"]
    scope = json.loads(got["scope"])
    assert "\n" not in got["scope"] and scope["by"] == "hanako" and scope["fn"] == ["FN-001", "FN-002", "FN-009"]
    monkeypatch.setenv("GROWTHNOW_LOOP", "1")
    put(case, ".claude/state/build-scope.json", got["scope"])
    root = ["--root", str(case)]
    assert BS.main([*root, "record", "--run", RUN, "--approved", ".claude/state/build-scope.json"]) == 0
    have = yaml.safe_load((case / RUN).read_text(encoding="utf-8"))["scope"]
    assert have["fn"] == scope["fn"] and have["seen"] == scope["seen"] and have["answered_by"] == "hanako"
    put(case, ".claude/state/build-scope.json", json.dumps({**scope, "fn": ["FN-001", "FN-003"]}))         # 番号の並びと指紋が合わない
    assert BS.main([*root, "record", "--run", RUN, "--approved", ".claude/state/build-scope.json"]) == 1


@pytest.mark.parametrize("why, kw", [
    ("機械が付けた", {"kind": "Bot", "who": "github-actions[bot]"}), ("App が付けた", {"kind": "Bot", "who": "claude[bot]"}),
    ("種類が分からない", {"kind": ""}), ("書く権限が無い", {"may": "read"}), ("権限を読めない", {"may": ""}), ("名前の形でない", {"who": "x; rm"}),
    ("一覧より先に付けた", {"at": "2027-01-02T09:59:59Z"}), ("同じ時刻に付けた", {"at": "2027-01-02T10:00:00Z"}),
])
def test_書ける人が一覧の後に付けた_loop_ok_でなければ始めない(case, why, kw):
    got = gate(case, "loop:ok", body(), [shown(case)], **kw)
    assert got["go"] is False and not got["scope"] and "loop:ok" in got["remove"] and got["add"] == ["loop:blocked"], why


@pytest.mark.parametrize("what", ["本文", "デプロイ先", *CHANGES])
def test_見せた後に何か変われば_出し直して始めない(case, what):
    before, text = [shown(case)], body()
    if what in CHANGES:
        CHANGES[what](case)
    else:
        text = body("受注・在庫") if what == "本文" else text.replace("local", "aws")
    got = gate(case, "loop:ok", text, before)
    assert got["go"] is False and "作る予定の機能" in got["comment"] and "変わった" in got["comment"]
    assert gate(case, "loop:ok", text, [*before, said(got, "2027-01-02T11:00:00Z")])["go"] is True        # 出し直した一覧に答えれば始まる


def test_loop_ok_だけ先に付けた時と_ほかの人が一覧に似せた時は始めない(case):
    assert gate(case, "loop:ok", body())["go"] is False
    assert gate(case, "loop:ok", body(), [shown(case, login="taro")])["go"] is False


def test_loop_ok_を2回付けても_始まるのは1回(case):
    notes = [shown(case)]
    first = gate(case, "loop:ok", body(), notes)
    second = gate(case, "loop:ok", body(), [*notes, said(first, "2027-01-02T12:00:10Z")], at="2027-01-02T12:01:00Z")
    assert first["go"] is True and second["go"] is False and "もう始めている" in second["comment"]


def test_Issue_の続きは_答えた範囲と同じなら聞かずに始める(case):
    notes = [shown(case, body(mode="続き"))]
    assert gate(case, "loop:run", body(mode="続き"), notes)["go"] is False           # 一覧を出しただけで、答えはまだ
    notes.append(said(gate(case, "loop:ok", body(mode="続き"), notes), "2027-01-02T12:00:10Z"))
    got = gate(case, "loop:run", body(mode="続き"), notes, who="taro")
    assert got["go"] is True and json.loads(got["scope"])["by"] == "hanako"          # 答えた人は、前に答えた人
    assert gate(case, "loop:run", body(), notes)["go"] is False
    assert gate(case, "loop:run", body("受注・在庫", mode="続き"), notes)["go"] is False
    CHANGES["シナリオの増減"](case)
    assert gate(case, "loop:run", body(mode="続き"), notes)["go"] is False


def test_始めるのは_今の一覧と同じ番号に人が答えた時だけ(case):
    """入口 × 範囲の書き方 × 前の記録 × 答え の総当たり。正しい答えは 1 つの式で決まる。"""
    texts = {"無し": body(units=""), "業務": body(), "番号": body("FN-001"), "シナリオ": body("", "`specs/features/sales/order.feature`"), "混ぜた": body("受注", "sales/inventory")}
    other_note = shown(case, body("請求"))
    for (name, text), mode, label, note, answer in itertools.product(
            texts.items(), ("初回", "改訂", "続き"), ("loop:run", "loop:ok"), ("無し", "同じ", "違う", "読めない", "答えた"), ("人", "Bot", "古い")):
        text = text.replace("入口: 初回", f"入口: {mode}")
        same = shown(case, text)
        notes = {"無し": [], "同じ": [same], "違う": [other_note], "読めない": [{"login": BOT, "body": "<!-- build-loop:asked {壊れた -->", "at": "x"}],
                 "答えた": [same, said(gate(case, "loop:ok", text, [same]), "2027-01-02T10:30:00Z")]}[note]
        kw = {"人": {}, "Bot": {"kind": "Bot"}, "古い": {"at": "2027-01-02T09:00:00Z"}}[answer]
        want = name != "無し" and (label == "loop:ok" and note == "同じ" and answer == "人" or label == "loop:run" and mode == "続き" and note == "答えた")
        assert gate(case, label, text, notes, **kw)["go"] is want, (name, mode, label, note, answer)


def test_Issue_の足す機能と外す機能と_今までの_feature_の欄を読む(case):
    got = gate(case, "loop:run", body(add="FN-009、在庫照会", drop="FN-006"))
    assert "足した: 受注一覧・在庫照会" in got["comment"] and "外した: EDI 注文取込" in got["comment"]
    old = "- 入口: 初回\n- 上限（分）: 180\n- デプロイ先: local\n\n## 対象\n\n- feature: `specs/features/sales/order.feature`\n- 仕様の版: `spec/v1`\n"
    assert "作る予定の機能: 2 件" in gate(case, "loop:run", old)["comment"]


@pytest.mark.parametrize("text", [body(units=""), (ROOT / ".github/ISSUE_TEMPLATE/build-loop.md").read_text(encoding="utf-8"), body(units="経理"), ""])
def test_Issue_の範囲が読めなければ_選べる名前を出して人を呼ぶ(case, text):
    got = gate(case, "loop:run", text)
    assert got["go"] is False and got["add"] == ["loop:blocked"] and "受注・在庫・請求・利用者と権限" in got["comment"]


def test_Issue_の字を_知らせにそのまま流さない(case):
    got = gate(case, "loop:run", body(units="受注 $(touch x) `id` @everyone --> <!-- build-loop:asked {} -->"))
    assert got["go"] is False and "@everyone" not in got["comment"] and "$(" not in got["comment"] and "-->" not in got["comment"]


def test_workflow_は_一覧の答えが出てから_ループの_job_を動かす():
    wf = yaml.load((ROOT / ".github/workflows/build-loop.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    jobs = wf["jobs"]
    assert "loop:run" in jobs["confirm"]["if"] and "loop:ok" in jobs["confirm"]["if"]
    assert jobs["loop"]["needs"] == "confirm" and "needs.confirm.outputs.go == 'true'" in jobs["loop"]["if"]
    runs = "\n".join(s.get("run", "") for s in jobs["confirm"]["steps"])
    assert "tools/build_scope.py issue" in runs and not any("claude-code-action" in s.get("uses", "") for s in jobs["confirm"]["steps"])
    assert runs.index("gh label create loop:ok") < runs.index("gh issue comment") and "collaborators/$SENDER/permission" in runs
    told = [s for s in jobs["confirm"]["steps"] if s.get("if") == "failure()"]
    assert told and "gh issue comment" in told[0]["run"] and "loop:blocked" in told[0]["run"]      # 判定の途中で落ちても、黙って止まらない
    assert "startsWith" not in jobs["confirm"]["concurrency"]["group"]                          # ほかのラベルが、待っている loop:ok を消さない
    for job in jobs.values():
        assert "${{" not in "\n".join(s.get("run", "") for s in job["steps"])      # 人が書いた字を、命令の中へ直に入れない
        assert job["concurrency"]["cancel-in-progress"] == "false" and "github.event.issue.number" in job["concurrency"]["group"]
    assert jobs["loop"]["concurrency"]["group"] != jobs["confirm"]["concurrency"]["group"]
    steps = jobs["loop"]["steps"]
    save = next(i for i, s in enumerate(steps) if "build-scope.json" in s.get("run", ""))
    ai = next(i for i, s in enumerate(steps) if "claude-code-action" in s.get("uses", ""))
    assert save < ai and steps[save]["env"]["SCOPE"] == "${{ needs.confirm.outputs.scope }}"
    prompt = steps[ai]["with"]["prompt"]
    assert "/build-loop ${{ github.event.issue.number }}" in prompt and "--approved .claude/state/build-scope.json" in prompt


def test_Skill_は_範囲と重なりと答えを_段1_の前に通す():
    text = SKILL.read_text(encoding="utf-8")
    at = [text.index(w) for w in ("tools/build_scope.py show", "tools/work_overlap.py start", "tools/build_scope.py record", "tools/build_scope.py todo", "## 1. 読む")]
    assert at == sorted(at)
    assert "references/scope.md" in text and "tools/work_overlap.py push" in text and (SKILL.parent / "references/scope.md").is_file()
    assert "答えるまで" in text and "pr-create --draft" in text


@pytest.mark.parametrize("agent, env", [("", LEAD), ("", {"GROWTHNOW_LOOP": "1"}), ("implementer", {}), ("env-engineer", {"GROWTHNOW_LOOP": "1"})])
@pytest.mark.parametrize("cmd, want", [
    ("uv run python tools/gh_rest.py issue-labels 5 --add loop:ok", "deny"),
    ("gh issue edit 5 --add-label loop:ok", "deny"),
    ("gh issue edit 5 --add-label=bug,loop:ok", "deny"),
    ("gh issue edit 5 --add-label 'loop:'ok", "deny"),
    ("gh issue create --title x --label loop:ok", "deny"),
    ("gh api repos/o/r/issues/5/labels -f 'labels[]=loop:ok'", "deny"),
    ("gh api -X PATCH repos/o/r/issues/5 -f labels[]=loop:ok", "deny"),
    ("uv run python tools/gh_rest.py issue-labels 5 --add loop:blocked", "allow"),
    ("uv run python tools/gh_rest.py issue-comment 5 --body '一覧を読んで loop:ok を付けてください'", "allow"),
    ("uv run python tools/build_scope.py show 受注", "allow"),
    ("uv run python tools/work_overlap.py start 受注", "allow"),
])
def test_人のいない間と担当は_人の代わりに_loop_ok_を付けられない(project, agent, env, cmd, want):  # noqa: F811
    assert bash(cmd, agent=agent, env=env, root=project) == want


def test_人と話している会話では_人に頼まれて付けられる(project):  # noqa: F811
    assert bash("gh issue edit 5 --add-label loop:ok", env={}, root=project) == "allow"
