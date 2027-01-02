"""二重の輪（外: 受け入れのシナリオの赤 → 内: 単体の 赤・緑・リファクタ → 外: シナリオの緑）が、build の PR の
コミットの履歴に残っているかを確かめる道具（tools/loop_check.py）のテスト（backlog 359。オーナー 2026-12-25
「TDDの思想とBDDの思想は同居できると思っているし守ってほしい」）。

見本の履歴は、試しの案件の build の枝で実際に起きた順（単体のテストを先に書いてからシナリオの手順を書いた・
画面の実装が並んで入り、赤を見ていないテストが残った）を崩した形として持つ。"""
import json
import os
import pathlib
import subprocess
import sys

import pytest

import loop_check as LC
import red_check

ROOT = pathlib.Path(__file__).resolve().parents[2]

FEATURE = """# language: ja
機能: ログイン

  シナリオ: 止めた利用者はログインできない
    前提 利用者「社員 A1」を止めている
    もし 「社員 A1」がログインする
    ならば ログインできない

  シナリオアウトライン: 操作が無いまま 30 分でログアウトさせる
    前提 「社員 A1」がログインしている
    もし <分> 分 操作しない
    ならば <結果>

    例:
      | 分 | 結果 |
      | 30 | ログアウトする |
"""

STEPS = '''from pytest_bdd import scenario

FEATURE = "sales/access.feature"


@scenario(FEATURE, "止めた利用者はログインできない")
def test_止めた利用者はログインできない():
    pass


@scenario(FEATURE, "操作が無いまま 30 分でログアウトさせる")
def test_30_分でログアウト():
    pass
'''

UNIT = "def test_UT_702_止めた利用者は拒む():\n    from app.access import login\n    assert login('A1') is False\n"
RED = "Red-Check: exit=0 対象=2 未実装=2 テストの誤り=0 未確認=0 通る=0 許した=0"


def git(root, *args):
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                       env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid"))
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def commit(root, title, files, body=""):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        git(root, "add", rel)
    git(root, "commit", "-q", "-m", title + (f"\n\n{body}" if body else ""))
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "docs: 凍結した仕様", {"specs/features/sales/access.feature": FEATURE, "src/app/__init__.py": ""})
    git(tmp_path, "switch", "-q", "-c", "build/2026-12-25-access")
    return tmp_path


def outer_red(root, body=RED):
    return commit(root, "test: 赤 シナリオ access（2 本）", {"tests/steps/access/test_access_steps.py": STEPS}, body)


def inner_red(root, body=RED):
    return commit(root, "test: 赤 UT-702", {"tests/unit/access/test_access_login.py": UNIT}, body)


def lock(root):
    return commit(root, "test: 確定 access", {"docs/00-project/test-locks/access.json": json.dumps({"feature": "access"})})


def green(root, title="feat: 緑 UT-702", text="def login(who):\n    return False\n"):
    return commit(root, title, {"src/app/access.py": text})


def codes(res, kind="error"):
    return sorted(i["code"] for i in res["items"] if i["kind"] == kind)


def test_外の輪の赤_内の輪の赤_確定_緑_リファクタ_外の輪の緑の順なら通る(repo):
    outer_red(repo)
    inner_red(repo)
    lock(repo)
    green(repo)
    green(repo, "refactor: 拒む条件を名前にする", "def login(who):\n    stopped = True\n    return not stopped\n")
    green(repo, "feat: 緑 シナリオ「止めた利用者はログインできない」", "def login(who, minutes=0):\n    return False\n")
    res = LC.check(repo, "main")
    assert res["ok"], res["items"]
    assert codes(res) == [] and res["commits"] == 6


def test_単体のテストをシナリオの手順より先に書くと_DL1(repo):
    inner_red(repo)          # 試しの案件の build の枝で起きた順（単体 → シナリオの手順）
    outer_red(repo)
    lock(repo)
    green(repo)
    res = LC.check(repo, "main")
    assert not res["ok"] and codes(res) == ["DL1"]
    assert "access" in res["items"][0]["where"]


def test_テストを確定する前に実装すると_DL2(repo):
    outer_red(repo)
    inner_red(repo)
    green(repo)
    lock(repo)
    res = LC.check(repo, "main")
    assert codes(res) == ["DL2"]


def test_確定の一覧が無いまま実装すると_DL2(repo):
    outer_red(repo)
    inner_red(repo)
    green(repo)
    assert codes(LC.check(repo, "main")) == ["DL2"]


def test_テストと実装を同じコミットに混ぜると_DL3(repo):
    outer_red(repo)
    lock(repo)
    commit(repo, "feat: 緑 UT-702", {"tests/unit/access/test_access_login.py": UNIT,
                                     "src/app/access.py": "def login(who):\n    return False\n"}, RED)
    res = LC.check(repo, "main")
    assert "DL3" in codes(res)


def test_赤の記録の無いテストのコミットと_赤を確かめられなかった記録は_DL4(repo):
    outer_red(repo, body="")                                   # 記録が無い
    inner_red(repo, body=RED.replace("exit=0", "exit=1").replace("通る=0", "通る=2"))   # 並んで入った実装で通ってしまった
    lock(repo)
    green(repo)
    res = LC.check(repo, "main")
    assert codes(res) == ["DL4", "DL4"]
    assert any("exit=1" in i["msg"] for i in res["items"])


def test_実装のコミットの題が緑かリファクタでないと_緑の_UT_の赤が先に無いと_DL6(repo):
    outer_red(repo)
    inner_red(repo)
    lock(repo)
    green(repo, "feat: ログインを作る")
    green(repo, "feat: 緑 UT-999", "def login(who):\n    return None\n")
    res = LC.check(repo, "main")
    assert codes(res) == ["DL6", "DL6"]
    assert any("UT-999" in i["msg"] for i in res["items"])


def test_結び付いていないシナリオは_DL5_実行の記録に理由があれば許す(repo):
    one = STEPS.split("\n\n\n@scenario(FEATURE, \"操作が")[0] + "\n"
    commit(repo, "test: 赤 シナリオ access（1 本）", {"tests/steps/access/test_access_steps.py": one}, RED)
    inner_red(repo)
    lock(repo)
    green(repo)
    res = LC.check(repo, "main")
    assert codes(res) == ["DL5"] and "操作が無いまま 30 分でログアウトさせる" in res["items"][0]["msg"]
    commit(repo, "chore: 実行の記録", {"docs/00-project/runs/20261225-0100-build.yaml": (
        "loop_allow:\n"
        "  - {rule: DL5, target: '操作が無いまま 30 分でログアウトさせる', reason: 画面の周で結び付ける（時計を進める部品が要る）}\n")})
    res = LC.check(repo, "main")
    assert res["ok"] and codes(res) == [] and codes(res, "allowed") == ["DL5"]


def test_scenarios_で集めたシナリオは結び付いたとみなす(repo):
    commit(repo, "test: 赤 シナリオ access（2 本）",
           {"tests/steps/access/test_access_steps.py": "from pytest_bdd import scenarios\n\nscenarios('sales')\n"}, RED)
    inner_red(repo)
    lock(repo)
    green(repo)
    assert LC.check(repo, "main")["ok"]


def test_依存の定義だけを変えたコミットは実装に数えない(repo):
    commit(repo, "chore: 手元の環境を凍結した設計に合わせる", {"src/web/package.json": "{}\n", "src/web/package-lock.json": "{}\n"})
    outer_red(repo)
    inner_red(repo)
    lock(repo)
    green(repo)
    assert LC.check(repo, "main")["ok"]   # 試しの案件で環境の担当の依存の直しが DL2・DL6 に出た


def test_画面を通す結合の_tests_e2e_で結び付けたシナリオも数える(repo):
    one = STEPS.split("\n\n\n@scenario(FEATURE, \"操作が")[0] + "\n"
    commit(repo, "test: 赤 シナリオ access（1 本）", {"tests/steps/access/test_access_steps.py": one}, RED)
    inner_red(repo)
    lock(repo)
    green(repo)
    commit(repo, "test: 画面のシナリオを結び付ける", {"tests/e2e/access/test_access_screens.py": (
        "from pytest_bdd import scenario\n\n\n@scenario('sales/access.feature', '操作が無いまま 30 分でログアウトさせる')\n"
        "def test_30_分でログアウト():\n    pass\n")})
    assert LC.check(repo, "main")["ok"]


def test_許しは規則とコミットと理由が合うものだけに効く(repo):
    outer_red(repo)
    lock(repo)
    sha = commit(repo, "feat: 緑 UT-702", {"tests/unit/access/test_access_login.py": UNIT,
                                           "src/app/access.py": "def login(who):\n    return False\n"}, RED)
    runs = "docs/00-project/runs/20261225-0100-build.yaml"
    commit(repo, "chore: 実行の記録", {runs: f"loop_allow:\n  - {{rule: DL3, commit: {sha[:7]}, reason: ''}}\n"})
    assert "DL3" in codes(LC.check(repo, "main"))                     # 理由が空
    commit(repo, "chore: 実行の記録", {runs: f"loop_allow:\n  - {{rule: DL1, commit: {sha[:7]}, reason: 別の規則}}\n"})
    assert "DL3" in codes(LC.check(repo, "main"))                     # 規則が違う
    commit(repo, "chore: 実行の記録", {runs: f"loop_allow:\n  - {{rule: DL3, commit: {sha[:7]}, reason: 改訂で名前だけ直した}}\n"})
    res = LC.check(repo, "main")
    assert "DL3" not in codes(res) and "DL3" in codes(res, "allowed")


@pytest.mark.parametrize("written", ["0102342", "1234567", "1e12345", "12_3456", "'0102342'"])
def test_許しのコミットの番号は_数の形でも書いた字のまま読む(tmp_path, written):
    """番号の頭 7 字が数字だけだと YAML は数に読み、頭の 0 が消えて許しが効かなかった。"""
    p = tmp_path / LC.RUNS / "20261227-0100-build.yaml"
    p.parent.mkdir(parents=True)
    p.write_text(f"loop_allow:\n  - {{rule: DL3, commit: {written}, reason: 名前だけ直した}}\n", encoding="utf-8")
    sha = written.strip("'")
    assert [a["commit"] for a in LC.allowances(tmp_path)] == [sha]
    assert LC._allowed(LC.allowances(tmp_path), "DL3", sha + "abcdef")


def test_main_が進んだ後の枝でも_PR_のコミットだけを数え_浅い履歴なら数えずに止める(repo, tmp_path_factory):
    """比べる元を --depth=1 で取ると、main の前の履歴が切れ、過去のコミットの全部を PR の物と数えていた。"""
    commit(repo, "docs: PR の変更", {"docs/a.md": "a\n"})
    git(repo, "switch", "-q", "main")
    commit(repo, "docs: 先に main に入った変更", {"docs/b.md": "b\n"})
    git(repo, "switch", "-q", "build/2026-12-25-access")
    assert LC.check(repo, "main")["commits"] == 1
    ci = tmp_path_factory.mktemp("ci") / "clone"
    git(repo, "clone", "-q", "--branch", "build/2026-12-25-access", f"file://{repo}", str(ci))
    git(ci, "fetch", "-q", "--no-tags", "origin", "main")
    assert LC.check(ci, "FETCH_HEAD")["commits"] == 1
    git(ci, "fetch", "-q", "--no-tags", "--depth=1", "origin", "main")
    with pytest.raises(LC.GitError, match="浅い"):
        LC.check(ci, "FETCH_HEAD")


def test_実装もテストも変えない範囲は何も言わない(repo):
    commit(repo, "docs: 設計の直し", {"docs/02-design/x.yaml": "a: 1\n"})
    res = LC.check(repo, "main")
    assert res["ok"] and res["items"] == []


def test_赤の確かめの記録の行を_red_check_が出し_loop_check_が読む():
    res = {"ok": True, "rows": [{}, {}, {}], "counts": {red_check.MISSING: 2, red_check.BROKEN: 0, red_check.UNSURE: 0,
                                                       red_check.GREEN: 0, red_check.ALLOWED: 1}}
    line = red_check.trailer(res)
    assert line == "Red-Check: exit=0 対象=3 未実装=2 テストの誤り=0 未確認=0 通る=0 許した=1"
    assert LC.red_record(f"test: 赤 UT-702\n\n{line}\n") == {"exit": 0, "対象": 3, "未実装": 2, "テストの誤り": 0,
                                                              "未確認": 0, "通る": 0, "許した": 1}
    assert LC.red_record("test: 赤 UT-702\n") is None


def test_CLI_は誤りで_1_を返し_比べる枝が無いと_2(repo):
    inner_red(repo)
    outer_red(repo)
    tool = ROOT / "tools/loop_check.py"
    p = subprocess.run([sys.executable, str(tool), "--root", str(repo), "--base", "main"], capture_output=True, text=True)
    assert p.returncode == 1 and "DL1" in p.stdout
    p = subprocess.run([sys.executable, str(tool), "--root", str(repo), "--base", "no-such-ref"], capture_output=True, text=True)
    assert p.returncode == 2


def test_案件の_CI_と_build_の手順が二重の輪の検査を回す():
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "tools/loop_check.py --base" in ci
    assert "--depth" not in "".join(x.split("#")[0] for x in ci.splitlines() if "git fetch" in x)   # 浅く取ると、PR のコミットを数えられない
    skill = (ROOT / ".claude/skills/build-loop/SKILL.md").read_text(encoding="utf-8")
    for word in ("二重の輪", "loop_check.py", "test: 赤", "feat: 緑", "refactor:", "red_check.py", "--trailer"):
        assert word in skill, word
    steps = [skill.index(f"**{w}**") for w in ("外の輪の赤", "内の輪の赤", "内の輪（1 件ずつ）", "外の輪の緑")]
    assert steps == sorted(steps)
    for agent, word in (("test-writer", "外の輪"), ("implementer", "1 件ずつ")):
        assert word in (ROOT / f".claude/agents/{agent}.md").read_text(encoding="utf-8"), agent


# ---------------------------------------------------------------- DL7: 仕様もテストも変えずに実装だけを変えた PR（知らせるだけ）
SCOPE = {"project.yaml": "project: {name: 試し, anchor_businesses: [受注]}\n"}
REFACTOR = "def login(who):\n    stopped = True\n    return not stopped\n"


@pytest.fixture
def built(repo):
    """テストと実装が main に入った後の枝（範囲の設定つき）。"""
    outer_red(repo)
    inner_red(repo)
    lock(repo)
    green(repo)
    commit(repo, "docs: 範囲の設定", SCOPE)
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "build/2026-12-25-access")
    git(repo, "switch", "-q", "-c", "build/2027-01-05-access")
    return repo


def test_実装だけを変えて理由が無い_PR_は_DL7_で知らせ_止めない(built):
    green(built, "refactor: 拒む条件を名前にする", REFACTOR)
    res = LC.check(built, "main")
    assert codes(res, "notice") == ["DL7"] and codes(res) == [] and res["ok"]
    md = LC.to_markdown(res)
    assert "DL7" in md and "仕様を変えない理由" in md and "通った" in md


def test_理由の行があれば_DL7_は出ない(built):
    commit(built, "refactor: 拒む条件を名前にする", {"src/app/access.py": REFACTOR}, "仕様を変えない理由: 動きは同じで、名前だけを直した")
    assert codes(LC.check(built, "main"), "notice") == []


def test_理由が空の行は理由に数えない(built):
    commit(built, "refactor: 拒む条件を名前にする", {"src/app/access.py": REFACTOR}, "仕様を変えない理由:\n\n続きの文")
    assert codes(LC.check(built, "main"), "notice") == ["DL7"]


def test_DL7_は実装のコミットごとに見る(built):
    """1 つのコミットに理由があっても、ほかのコミットの理由にはならない。"""
    shas = []
    for i in range(3):
        green(built, f"refactor: 拒む条件を直す {i}", REFACTOR + f"# {i}\n")
        shas.append(git(built, "rev-parse", "HEAD").strip()[:7])
    commit(built, "refactor: 名前だけを直す", {"src/app/access.py": REFACTOR}, "仕様を変えない理由: 名前だけを直した")
    res = LC.check(built, "main")
    assert [i["where"] for i in res["items"] if i["code"] == "DL7"] == shas
    assert codes(res, "notice") == ["DL7"] * 3 and codes(res) == [] and res["ok"]


@pytest.mark.parametrize("title", ["feat: 緑 UT-702", "feat: 緑 シナリオ「止めた利用者はログインできない」"])
def test_凍結した_UT_かシナリオを題に書いた実装は_それが理由になる(built, title):
    green(built, title, REFACTOR)
    assert codes(LC.check(built, "main"), "notice") == []


@pytest.mark.parametrize("rel", ["docs/01-requirements/03-system/functional-requirements.yaml", "docs/02-design/01-functions/functions.yaml",
                                 "specs/unit/main/access.yaml", "tests/unit/access/test_access_more.py"])
def test_仕様かテストも変えた_PR_では_DL7_は出ない(built, rel):
    commit(built, "test: 赤 UT-703" if rel.startswith("tests/") else "docs: 仕様を直す", {rel: "# 直した\n"}, RED)
    green(built, "refactor: 拒む条件を名前にする", REFACTOR)
    assert codes(LC.check(built, "main"), "notice") == []


@pytest.mark.parametrize("text", ["project: {name: 試し}\n", "project: {name: 試し, anchor_businesses: []}\n"])
def test_範囲の設定の無い案件では_DL7_は出ない(built, text):
    commit(built, "docs: 範囲の設定を外す", {"project.yaml": text})
    green(built, "refactor: 拒む条件を名前にする", REFACTOR)
    assert codes(LC.check(built, "main"), "notice") == []


def test_実装を変えない_PR_では_DL7_は出ない(built):
    commit(built, "docs: 控え", {"docs/00-project/memo.md": "控え\n"})
    assert codes(LC.check(built, "main"), "notice") == []


# ── 画面の単体の試験（src/web の *.test.*）は src/ の下にあるが、実装ではなくテスト ──

WEB = "src/web/shared/money.test.ts"


def test_画面の単体の試験だけのコミットは_実装に数えない(repo):
    commit(repo, "test: 赤 画面の単体 桁区切り", {WEB: "test('x', () => {});\n"})
    assert LC.check(repo, "main")["items"] == []


def test_画面の単体の試験と実装を同じコミットに混ぜると_DL3(repo):
    commit(repo, "feat: 緑 シナリオ「x」", {WEB: "test('x', () => {});\n", "src/web/shared/money.ts": "export {};\n"})
    assert "DL3" in {i["code"] for i in LC.check(repo, "main")["items"]}


def test_外部結合のテスト_tests_external_だけのコミットは赤の記録が無くても_DL4_にしない(repo):
    """相手（本物・模擬）の無い所では外部結合の赤を見られないので、赤の記録は周の報告に書く（build-loop 2.5 の 1）。"""
    outer_red(repo)
    inner_red(repo)
    lock(repo)
    green(repo)
    ext = ("from pytest_bdd import scenario\n\n\n@scenario('sales/access.feature', '操作が無いまま 30 分でログアウトさせる')\n"
           "def test_30_分でログアウト():\n    pass\n")
    commit(repo, "test: 外部結合のシナリオを結び付ける", {"tests/external/access/test_access_partner.py": ext})
    assert "DL4" not in codes(LC.check(repo, "main"))


def test_手元の_1_段の関数で結び付けたシナリオも読む(tmp_path):
    """画面の試験は、印を付けるために scenario を呼ぶだけの関数を手元に置く。読めないと、結び付いた物を全部「結び付いていない」と出す。"""
    (tmp_path / "tests/e2e").mkdir(parents=True)
    (tmp_path / "tests/e2e/test_a.py").write_text('''from pytest_bdd import scenario
F = "a.feature"


def bind(name):
    return pytest.mark.e2e(scenario(F, name))


def bind_in(feature, name=None):
    wrapped = scenario(feature, name)
    return wrapped


def check(name):
    return name


@bind("受注を登録する")
def test_x():
    pass


test_y = bind_in("b.feature", name="取り消す")
check("呼ぶだけの別の関数")
table.bind("同じ名前の別の物の持ち物")


@scenario(F, "直接")
def test_z():
    pass
''', encoding="utf-8")
    pairs, places = LC.bindings(tmp_path)
    assert pairs == {("a.feature", "受注を登録する"), ("b.feature", "取り消す"), ("a.feature", "直接")} and places == []


# ── git が引用符で包む名前（日本語・引用符）と、空白の入る名前 ──

NAMES = ["受注", "受注 入力", 'a"b', "与信（限度）"]


def named(root, name, **change):
    """名前 name の機能を、二重の輪の順で作る。change で段を崩す。"""
    import test_lock
    feature = FEATURE.replace("sales/access", f"sales/{name}")
    git(root, "switch", "-q", "main")
    commit(root, "docs: 凍結した仕様", {f"specs/features/sales/{name}.feature": feature})
    git(root, "switch", "-q", "-C", "build/named")
    steps = {f"tests/steps/{name}/test_{name}_steps.py": STEPS.replace('"sales/access.feature"', repr(f"sales/{name}.feature"))}
    commit(root, "test: 赤 シナリオ", change.get("steps", steps), change.get("red", RED))
    commit(root, "test: 赤 UT-702", {f"tests/unit/{name}/test_{name}.py": UNIT}, RED)
    locks = {test_lock.path_of(root, name).relative_to(root).as_posix(): json.dumps({"feature": name, "files": {}})}
    src = {f"src/app/{change.get('src', name)}.py": "def login(who):\n    return False\n"}
    if change.get("late"):
        commit(root, "feat: 緑 UT-702", src)
        commit(root, "test: 確定", locks)
    else:
        commit(root, "test: 確定", locks)
        commit(root, "feat: 緑 UT-702", {**src, **change.get("with_src", {})}, RED)
    return LC.check(root, "main")


@pytest.mark.parametrize("name", NAMES)
def test_日本語と空白と引用符の名前でも_順のとおりなら通る(repo, name):
    res = named(repo, name)
    assert res["ok"], res["items"]


@pytest.mark.parametrize("name", NAMES)
def test_一覧の名前だけが日本語でも_確定が先にあると読む(repo, name):
    res = named(repo, name, src="order")
    assert res["ok"], res["items"]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("code, change", [
    ("DL4", {"red": ""}), ("DL2", {"late": True}), ("DL3", {"with_src": {"tests/unit/与信/test_与信.py": UNIT}}),
    ("DL5", {"steps": {"tests/steps/a/test_a.py": "def test_a():\n    pass\n"}})], ids=["DL4", "DL2", "DL3", "DL5"])
def test_日本語と空白と引用符の名前でも_崩した順は見つかる(repo, name, code, change):
    assert code in codes(named(repo, name, **change))
