"""実装の範囲を業務機能で決め、始める前に作る機能の一覧を出して人に聞く（tools/build_scope.py）。"""
import json
import pathlib
import re
import subprocess

import pytest
import yaml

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
def case(tmp_path):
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
    return tmp_path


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


def test_引数の説明と_Skill_の引数の欄が_道具の表と同じ():
    head = yaml.safe_load(SKILL.read_text(encoding="utf-8").split("---\n")[1])
    assert head["argument-hint"] == BS.hint()
    for old in ("[Issue 番号]", "[feature のファイル]", "[--mode 初回|改訂|続き]", "[--deploy local|poc|aws]", "[--limit 分]"):
        assert old in head["argument-hint"], old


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


def gate(case, label, text, comments=(), who="hanako", kind="User"):
    return BS.issue_gate(case, label=label, body=text, comments=list(comments), sender=who, sender_type=kind)


def test_loop_run_では_一覧を_Issue_に書いて止まる(case):
    got = gate(case, "loop:run", body())
    assert got["go"] is False and "受注登録" in got["comment"] and "loop:ok" in got["comment"]
    assert got["add"] == ["loop:blocked"]                                # 人を待っている印


def test_loop_ok_で_見せた一覧のとおりなら始める(case):
    asked = {"login": BOT, "body": gate(case, "loop:run", body())["comment"]}
    got = gate(case, "loop:ok", body(), [asked])
    assert got["go"] is True and "hanako" in got["comment"]
    assert "loop:blocked" in got["remove"]
    words = got["args"].split()
    assert words[words.index("--by") + 1] == "hanako" and words[words.index("--seen") + 1] == plan(case, "受注").seen


@pytest.mark.parametrize("why", ["一覧をまだ出していない", "本文を後から変えた", "ほかの人が一覧に似せて書いた", "機械が付けた"])
def test_loop_ok_でも_見せた一覧への人の答えでなければ始めない(case, why):
    shown = gate(case, "loop:run", body())["comment"]
    comments = {"一覧をまだ出していない": [], "ほかの人が一覧に似せて書いた": [{"login": "taro", "body": shown}]}.get(why, [{"login": BOT, "body": shown}])
    got = gate(case, "loop:ok", body("受注・在庫") if why == "本文を後から変えた" else body(), comments, kind="Bot" if why == "機械が付けた" else "User")
    assert got["go"] is False and "作る予定の機能" in got["comment"] and "loop:ok" in got["remove"]


def test_Issue_の続きは_答えた範囲と同じなら聞かずに始める(case):
    shown = {"login": BOT, "body": gate(case, "loop:run", body())["comment"]}
    started = {"login": BOT, "body": gate(case, "loop:ok", body(), [shown])["comment"]}
    assert gate(case, "loop:run", body(mode="続き"), [shown])["go"] is False           # 一覧を出しただけで、答えはまだ
    got = gate(case, "loop:run", body(mode="続き"), [shown, started], who="taro")
    assert got["go"] is True and "--by hanako" in got["args"]                          # 答えた人は、前に答えた人
    assert gate(case, "loop:run", body(mode="初回"), [shown, started])["go"] is False
    assert gate(case, "loop:run", body("受注・在庫", mode="続き"), [shown, started])["go"] is False


def test_Issue_の足す機能と外す機能と_今までの_feature_の欄を読む(case):
    got = gate(case, "loop:run", body(add="FN-009、在庫照会", drop="FN-006"))
    assert "足した: 受注一覧・在庫照会" in got["comment"] and "外した: EDI 注文取込" in got["comment"]
    old = "- 入口: 初回\n- 上限（分）: 180\n- デプロイ先: local\n\n## 対象\n\n- feature: `specs/features/sales/order.feature`\n- 仕様の版: `spec/v1`\n"
    assert "作る予定の機能: 2 件" in gate(case, "loop:run", old)["comment"]


@pytest.mark.parametrize("text", [body(units=""), (ROOT / ".github/ISSUE_TEMPLATE/build-loop.md").read_text(encoding="utf-8"), body(units="経理"), ""])
def test_Issue_の範囲が読めなければ_選べる名前を出して人を呼ぶ(case, text):
    got = gate(case, "loop:run", text)
    assert got["go"] is False and got["add"] == ["loop:blocked"] and "受注・在庫・請求・利用者と権限" in got["comment"]


def test_Issue_の字を_命令の引数や知らせにそのまま流さない(case):
    evil = body(units="受注 $(touch x) `id` @everyone")
    got = gate(case, "loop:run", evil)
    assert got["go"] is False and "@everyone" not in got["comment"] and "$(" not in got["comment"]
    shown = {"login": BOT, "body": gate(case, "loop:run", body())["comment"]}
    got = gate(case, "loop:ok", body(), [shown], who="x; rm")
    assert got["go"] is False or re.fullmatch(r"[\w :・./\[\]-]*", got["args"])


def test_workflow_は_一覧の答えが出てから_ループの_job_を動かす():
    wf = yaml.load((ROOT / ".github/workflows/build-loop.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    jobs = wf["jobs"]
    assert "loop:run" in jobs["confirm"]["if"] and "loop:ok" in jobs["confirm"]["if"]
    assert jobs["loop"]["needs"] == "confirm" and "needs.confirm.outputs.go == 'true'" in jobs["loop"]["if"]
    runs = "\n".join(s.get("run", "") for s in jobs["confirm"]["steps"])
    assert "tools/build_scope.py issue" in runs and not any("claude-code-action" in s.get("uses", "") for s in jobs["confirm"]["steps"])
    assert "${{" not in runs                                              # 人が書いた字を、命令の中へ直に入れない
    prompt = next(s for s in jobs["loop"]["steps"] if "claude-code-action" in s.get("uses", ""))["with"]["prompt"]
    assert "/build-loop ${{ github.event.issue.number }}" in prompt and "needs.confirm.outputs.args" in prompt


def test_Skill_は_範囲と重なりと答えを_段1_の前に通す():
    text = SKILL.read_text(encoding="utf-8")
    at = [text.index(w) for w in ("tools/build_scope.py show", "tools/work_overlap.py start", "tools/build_scope.py record", "## 1. 読む")]
    assert at == sorted(at)
    assert "references/scope.md" in text and "tools/work_overlap.py push" in text and (SKILL.parent / "references/scope.md").is_file()
    assert "答えるまで" in text and "pr-create --draft" in text
