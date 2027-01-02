"""確定した試験を外す承認（tools/lock_release.py と docs/00-project/test-unlocks.yaml）の試験。

決まり: 確定した試験を外せるのは人だけで、AI は理由を書いて申し出るだけ。数えるのは main に入った承認の記録だけにする
（作業の枝の記録は、AI が自分で書いた物と見分けられない）。道具（test_lock.py unlock）・順の検査（loop_check.py の DL9）・
PR の検査（test_lock.py check --base）が、同じ記録を同じ読み方で見る。"""
import datetime
import json
import os
import pathlib
import subprocess
import sys

import pytest
import yaml

import loop_check as LC
import test_lock
from test_loop_check import RED
from test_test_lock import FAIL, LOCKS, PASSING, bash, git_in, put, read, tool, write

ROOT = pathlib.Path(__file__).resolve().parents[2]
UNLOCKS = "docs/00-project/test-unlocks.yaml"
GENERIC = pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")   # 記録と承認の表は案件が書き足す物で、前に作った案件には無い
A, B = "tests/unit/order/test_a.py", "tests/unit/order/test_b.py"
TODAY = datetime.date.today().isoformat()
RUN = "docs/00-project/runs/20270103-0100-build.yaml"


def release(root, *args):
    return subprocess.run([sys.executable, str(ROOT / "tools/lock_release.py"), "--root", str(root), *args], capture_output=True, text=True)


def commit(root, title, body=RED):
    git_in(root, "add", "-A")
    git_in(root, "commit", "-q", "--allow-empty", "-m", f"{title}\n\n{body}")
    return git_in(root, "rev-parse", "HEAD").strip()


def to_main(root):
    """今の HEAD が main に入った形にする。"""
    git_in(root, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.fixture
def case(tmp_path):
    """spec/v1 で確定した 2 つの試験が main に入り、作業の枝にいる案件。"""
    put(tmp_path, A, FAIL)
    put(tmp_path, B, PASSING)
    put(tmp_path, "specs/unit/a.yaml", "items: []\n")
    git_in(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "test: 赤 UT-001")
    git_in(tmp_path, "tag", "spec/v1")
    assert tool(tmp_path, "lock", "--feature", "order").returncode == 0
    commit(tmp_path, "test: 確定 order")
    to_main(tmp_path)
    git_in(tmp_path, "switch", "-q", "-c", "fix/order")
    return tmp_path


def row(root, *files, name="order", **change):
    held = read(root, "order")["files"]
    return {"feature": name, "files": {f: held[f] for f in files}, "reason": "受注の締めの時刻が決まる前に確定した",
            "approved_by": "佐藤 花子", "approved_on": TODAY, **change}


def approve(root, *rows, text=None):
    """人が承認の記録を main に入れた形。作業の枝に取り込む。"""
    here = git_in(root, "branch", "--show-current").strip()
    git_in(root, "switch", "-q", "-C", "approval", "origin/main")
    put(root, UNLOCKS, text if text is not None else yaml.safe_dump({"unlocks": list(rows)}, allow_unicode=True))
    commit(root, "docs: 確定した試験を外す承認", "")
    to_main(root)
    git_in(root, "switch", "-q", here)
    git_in(root, "merge", "-q", "--no-edit", "origin/main")


def drop(root, *files, name="order"):
    """道具を通さず、一覧から行を消す。"""
    d = read(root, name)
    for f in files:
        del d["files"][f]
    put(root, f"{LOCKS}/{name}.json", json.dumps(d))


def pr_check(root):
    return tool(root, "check", "--base", "origin/main")


def order(root, code="DL9"):
    return [i for i in LC.check(root, "origin/main")["items"] if i["code"] == code and i["kind"] == "error"]


# ── 申し出（AI） ──

def test_申し出は_理由と外す試験と指紋を出すだけで_何も変えない(case):
    before = git_in(case, "status", "--porcelain")
    p = release(case, "ask", "--feature", "order", "--file", A, "--reason", "締めの時刻が決まる前に確定した")
    assert p.returncode == 0, p.stderr
    assert git_in(case, "status", "--porcelain") == before
    said = yaml.safe_load(p.stdout.split("```yaml\n")[1].split("```")[0])
    assert said == {"unlocks": [{"feature": "order", "files": {A: read(case, "order")["files"][A]}, "reason": "締めの時刻が決まる前に確定した",
                                 "approved_by": "", "approved_on": ""}]}
    assert UNLOCKS in p.stdout and "受け箱" in p.stdout and "次へ進む" in p.stdout


@pytest.mark.parametrize("args, said", [
    (["--file", A, "--reason", " "], "理由"), (["--file", "tests/unit/order/none.py", "--reason", "x の直し"], "none.py"),
    (["--feature", "sales", "--file", A, "--reason", "x の直し"], "sales")])
def test_理由の無い申し出と_一覧に無い物の申し出は受けない(case, args, said):
    p = release(case, "ask", *(["--feature", "order"] if "--feature" not in args else []), *args)
    assert p.returncode == 1 and said in p.stderr


def test_申し出たままの記録は承認にならない(case):
    p = release(case, "ask", "--feature", "order", "--file", A, "--reason", "締めの時刻が決まる前に確定した")
    approve(case, text=p.stdout.split("```yaml\n")[1].split("```")[0])
    assert tool(case, "unlock", "--feature", "order").returncode == 1


# ── 人の承認で外す ──

def test_承認が無ければ外せず_申し出の打ち方を出す(case):
    p = tool(case, "unlock", "--feature", "order")
    assert p.returncode == 1 and "lock_release.py ask" in p.stderr
    assert set(read(case, "order")["files"]) == {A, B}


def test_mainに入った承認の分だけ外し_直して確定し直せる(case):
    approve(case, row(case, A))
    assert write(case, "test-writer", A) == "deny"
    p = tool(case, "unlock", "--feature", "order")
    assert p.returncode == 0, p.stderr
    assert set(read(case, "order")["files"]) == {B}
    assert write(case, "test-writer", A) == "allow" and write(case, "test-writer", B) == "deny" and write(case, "implementer", A) == "deny"
    commit(case, "test: 確定を外す order（承認済み）")
    assert tool(case, "check", "--require-all").returncode == 1             # 外したまま終われない
    put(case, A, PASSING + "# 直した\n")
    assert tool(case, "lock", "--feature", "order").returncode == 0
    commit(case, "test: 赤 UT-001")
    assert set(read(case, "order")["files"]) == {A, B}
    p = pr_check(case)
    assert p.returncode == 0, p.stdout
    assert order(case) == []


def test_試験を消す承認なら_消したまま通る(case):
    approve(case, row(case, A))
    assert tool(case, "unlock", "--feature", "order").returncode == 0
    (case / A).unlink()
    commit(case, "test: 赤 UT-001 をやめる")
    assert pr_check(case).returncode == 0 and order(case) == []


def test_一覧の全部を外す承認でも_一覧のファイルは残り_確定し直せる(case):
    approve(case, row(case, A, B))
    assert tool(case, "unlock", "--feature", "order").returncode == 0
    assert read(case, "order")["files"] == {}
    assert tool(case, "lock", "--feature", "order").returncode == 0
    assert set(read(case, "order")["files"]) == {A, B}


def test_ほかの機能の一覧に移すのも_承認があれば通る(case):
    """道具が載せ過ぎた試験を、持ち主の機能の一覧へ移す形。"""
    approve(case, row(case, A))
    assert tool(case, "unlock", "--feature", "order").returncode == 0
    assert tool(case, "lock", "--feature", "sales", "--with", A).returncode == 0
    commit(case, "test: 赤 UT-001 を受注の一覧へ移す")
    assert A in read(case, "sales")["files"]
    assert pr_check(case).returncode == 0 and order(case) == []


def test_ほかの試験に効く補助のファイルも_承認があれば外して確定し直せる(case):
    helper = "tests/unit/order/conftest.py"
    approve(case, row(case, A))
    tool(case, "unlock", "--feature", "order")
    put(case, helper, "")
    assert tool(case, "lock", "--feature", "order").returncode == 1          # 承認の無い補助は、今までどおり足せない
    (case / helper).unlink()
    git_in(case, "checkout", "-q", "--", ".")
    d = read(case, "order")
    put(case, helper, "X = 1\n")
    d["files"][helper] = test_lock.digest(case / helper)
    put(case, f"{LOCKS}/order.json", json.dumps(d))
    commit(case, "test: 確定 order")
    to_main(case)
    approve(case, row(case, helper))
    assert tool(case, "unlock", "--feature", "order").returncode == 0
    put(case, helper, "X = 2\n")
    p = tool(case, "lock", "--feature", "order")
    assert p.returncode == 0, p.stderr
    commit(case, "test: 赤 補助")
    assert pr_check(case).returncode == 0


def test_承認は_その中身の試験にだけ効く(case):
    """前の承認を、確定し直した後の試験を外すのに使い回せない。"""
    approve(case, row(case, A))
    tool(case, "unlock", "--feature", "order")
    put(case, A, PASSING + "# 直した\n")
    tool(case, "lock", "--feature", "order")
    commit(case, "test: 赤 UT-001")
    to_main(case)
    assert tool(case, "unlock", "--feature", "order").returncode == 1
    drop(case, A)
    commit(case, "test: 赤 UT-001")
    assert pr_check(case).returncode == 1 and order(case)


def test_外した後_確定し直す前に実装を変えたら_DL2(case):
    approve(case, row(case, A))
    tool(case, "unlock", "--feature", "order")
    commit(case, "test: 確定を外す order")
    put(case, "src/app/order.py", "X = 1\n")
    commit(case, "feat: 緑 UT-001", "")
    put(case, A, PASSING + "# 直した\n")
    tool(case, "lock", "--feature", "order")
    commit(case, "test: 赤 UT-001")
    assert any("確定し直す" in i["msg"] for i in order(case, "DL2"))


# ── 抜け道 ──

def test_作業の枝に自分で書いた承認は数えない(case):
    put(case, UNLOCKS, yaml.safe_dump({"unlocks": [row(case, A)]}, allow_unicode=True))
    p = tool(case, "unlock", "--feature", "order")
    assert p.returncode == 1 and "main" in p.stderr
    drop(case, A)
    commit(case, "test: 赤 UT-001")
    p = pr_check(case)
    assert p.returncode == 1 and A in p.stdout
    assert [A in i["msg"] for i in order(case)] == [True]


def test_この依頼で足した承認の行は_人が書いたかを確かめるように知らせる(case):
    put(case, UNLOCKS, yaml.safe_dump({"unlocks": [row(case, A)]}, allow_unicode=True))
    commit(case, "docs: 確定した試験を外す承認", "")
    p = pr_check(case)
    assert p.returncode == 0 and "佐藤 花子" in p.stdout and "人が書いた" in p.stdout


def test_origin_mainが読めなければ外さない(case):
    approve(case, row(case, A))
    git_in(case, "update-ref", "-d", "refs/remotes/origin/main")
    p = tool(case, "unlock", "--feature", "order")
    assert p.returncode == 1 and "origin/main" in p.stderr


def test_実行の記録のloop_allowでは_外したことを許せない(case):
    drop(case, A)
    sha = commit(case, "test: 赤 UT-001")
    put(case, RUN, yaml.safe_dump({"loop_allow": [{"rule": "DL9", "commit": sha, "target": A, "reason": "直した"}]}, allow_unicode=True))
    commit(case, "docs: 記録", "")
    assert order(case)


def rename(root):
    (root / LOCKS / "order.json").rename(root / LOCKS / "order2.json")


def move(root):
    d = read(root, "order")
    put(root, f"{LOCKS}/sales.json", json.dumps({**d, "feature": "sales", "files": {A: d["files"][A]}}))
    drop(root, A)


def by_hand(**change):
    def act(root):
        put(root, A, PASSING + "# 弱めた\n")
        put(root, f"{LOCKS}/order.json", json.dumps({**read(root, "order"), **change}))
    return act


def same_list_new_print(root):
    d = read(root, "order")
    put(root, A, PASSING + "# 弱めた\n")
    d["files"][A] = test_lock.digest(root / A)
    put(root, f"{LOCKS}/order.json", json.dumps(d))


@pytest.mark.parametrize("act", [
    lambda r: (r / LOCKS / "order.json").unlink(), rename, move, lambda r: drop(r, A), same_list_new_print,
    by_hand(unlocked={"at": "2027-01-03T01:00:00+09:00", "spec": "spec/v2"}), by_hand(unlocked=True),
    lambda r: put(r, f"{LOCKS}/order.json", "{"), lambda r: put(r, f"{LOCKS}/order.json", "[]"),
], ids=["一覧のファイルを消す", "一覧の名前だけ変える", "別の機能の一覧へ移す", "行だけ消す", "指紋を書き換える", "解いた印を手で書く", "解いた印だけ", "壊す", "形を変える"])
def test_承認の無い外し方は_順の検査とPRの検査の両方で止まる(case, act):
    act(case)
    commit(case, "test: 赤 UT-001")
    assert pr_check(case).returncode == 1
    assert order(case)


def test_同じ枝で確定した試験も_承認が無ければ外せない(case):
    """main に無い一覧は PR の検査では比べられない。順の検査がコミットの履歴で見る。"""
    new = "tests/unit/sales/test_c.py"
    put(case, new, FAIL)
    assert tool(case, "lock", "--feature", "sales").returncode == 0
    commit(case, "test: 赤 UT-001")
    (case / LOCKS / "sales.json").unlink()
    (case / new).unlink()
    commit(case, "test: 赤 UT-001")
    assert pr_check(case).returncode == 0
    assert new in order(case)[0]["msg"]


def test_マージのコミットの中で外しても止まる(case):
    """マージのコミットには、どちらの親にも無い変更を入れられる。"""
    new = "tests/unit/sales/test_c.py"
    put(case, new, FAIL)
    assert tool(case, "lock", "--feature", "sales").returncode == 0
    commit(case, "test: 赤 UT-001")
    git_in(case, "switch", "-q", "-c", "other", "origin/main")
    put(case, "README.md", "x")
    commit(case, "docs: x", "")
    git_in(case, "switch", "-q", "fix/order")
    git_in(case, "merge", "-q", "--no-commit", "--no-ff", "other")
    (case / LOCKS / "sales.json").unlink()
    commit(case, "Merge other", "")
    assert new in order(case)[0]["msg"]


def test_mainで確定し直した物を取り込むマージは止めない(case):
    """main の側で人の承認で外して確定し直した一覧を、作業の枝に取り込む形。"""
    put(case, "README.md", "x")
    commit(case, "docs: x", "")
    approve(case, row(case, A))
    git_in(case, "switch", "-q", "-C", "fixed", "origin/main")
    assert tool(case, "unlock", "--feature", "order").returncode == 0
    put(case, A, PASSING + "# 直した\n")
    assert tool(case, "lock", "--feature", "order").returncode == 0
    commit(case, "test: 赤 UT-001")
    to_main(case)
    git_in(case, "switch", "-q", "fix/order")
    git_in(case, "merge", "-q", "--no-edit", "origin/main")
    assert order(case) == [] and pr_check(case).returncode == 0


def test_誤って外した物を元に戻せば通る(case):
    """送った履歴は書き換えられないので、戻した後まで止め続けない。"""
    kept = (case / LOCKS / "order.json").read_text(encoding="utf-8")
    drop(case, A)
    commit(case, "test: 赤 UT-001")
    assert order(case)
    put(case, f"{LOCKS}/order.json", kept)
    commit(case, "test: 赤 UT-001")
    assert order(case) == [] and pr_check(case).returncode == 0


def test_仕様の改訂で解いて確定し直すのは_今までどおり通る(case):
    put(case, "specs/unit/a.yaml", "items: [1]\n")
    commit(case, "docs: 改訂", "")
    git_in(case, "tag", "spec/v2")
    assert tool(case, "unlock", "--feature", "order").returncode == 0
    commit(case, "test: 解く order")
    put(case, A, PASSING + "# 改訂\n")
    assert tool(case, "lock", "--feature", "order").returncode == 0
    commit(case, "test: 赤 UT-001")
    assert pr_check(case).returncode == 0 and order(case) == []


# ── 承認の記録の形 ──

AI_NAMES = ["Claude", "claude-opus", "Claude Code", "AI", "ＡＩ", "生成AI", "AI 担当", "Copilot", "ChatGPT", "github-actions[bot]", "エージェント",
            "案件リード", "統括", "オーケストレーター", "test-writer", "implementer"]
ROLES = ["PM", "ＰＬ", "PMO", "担当", "業務の担当", "担当者", "承認者", "発注元の承認者", "責任者", "リーダー", "オーナー", "管理者", "発注元", "開発側", "人", "human", "user"]


@pytest.mark.parametrize("change", [
    *[{"approved_by": n} for n in AI_NAMES + ROLES], {"approved_by": ""}, {"approved_by": None}, {"approved_by": ["佐藤 花子"]},
    {"reason": ""}, {"reason": "  "}, {"reason": None}, {"reason": "TBD"}, {"reason": "-"},
    {"approved_on": ""}, {"approved_on": "1/3"}, {"approved_on": (datetime.date.today() + datetime.timedelta(days=3)).isoformat()},
    {"files": {}}, {"files": [A]}, {"files": {A: "x"}}, {"files": {A: None}}, {"feature": ""}, {"extra": 1}, {"until": "2027-12-31"}],
    ids=lambda c: json.dumps(c, ensure_ascii=False, default=str)[:40])
def test_形の誤った承認は効かず_検査が言う(case, change):
    approve(case, row(case, A, **change))
    assert tool(case, "unlock", "--feature", "order").returncode == 1
    drop(case, A)
    commit(case, "test: 赤 UT-001")
    p = pr_check(case)
    assert p.returncode == 1 and UNLOCKS in p.stdout and A in p.stdout
    assert len(order(case)) == 2                                             # 記録の形の誤りと、外したこと


@pytest.mark.parametrize("name", ["佐藤 花子", "山田太郎", "SAS-Sasao", "John Smith", "相田 愛", "Aiko", "Mai"])
def test_人の名前とアカウントの名前は受ける(case, name):
    approve(case, row(case, A, approved_by=name))
    p = tool(case, "unlock", "--feature", "order")
    assert p.returncode == 0, p.stderr


@pytest.mark.parametrize("change", [{"files": {A: "0" * 64}}, {"feature": "sales"}, {"files": {"tests/unit/order/test_z.py": "0" * 64}}],
                         ids=["指紋が違う", "機能が違う", "ファイルが違う"])
def test_外した物と承認が食い違えば止まる(case, change):
    approve(case, row(case, A, **change))
    assert tool(case, "unlock", "--feature", "order").returncode == 1
    drop(case, A)
    commit(case, "test: 赤 UT-001")
    assert "食い違" in pr_check(case).stdout and "食い違" in order(case)[0]["msg"]


def test_承認より多く外したら_多い分で止まる(case):
    approve(case, row(case, A))
    drop(case, A, B)
    commit(case, "test: 赤 UT-001")
    p = pr_check(case)
    assert p.returncode == 1 and B in p.stdout and A not in p.stdout
    assert B in order(case)[0]["msg"] and A not in order(case)[0]["msg"]


@pytest.mark.parametrize("text", ["unlocks: [", "- a\n", "unlocks: {a: 1}\n", "unlock: []\n", "unlocks: [1]\n"])
def test_読めない記録は_承認にせず止める(case, text):
    approve(case, text=text)
    assert tool(case, "unlock", "--feature", "order").returncode == 1
    assert pr_check(case).returncode == 1 and order(case)


@pytest.mark.parametrize("text", ["", "unlocks: []\n", "unlocks:\n"])
def test_承認がまだ無い記録は_誤りにしない(case, text):
    approve(case, text=text)
    assert pr_check(case).returncode == 0 and order(case) == []


def test_日本語の名前の機能と試験も外せる(case):
    name = "tests/unit/与信 限度/test_与信.py"
    put(case, name, FAIL)
    assert tool(case, "lock", "--feature", "与信 限度").returncode == 0
    commit(case, "test: 赤 UT-001")
    to_main(case)
    held = read(case, "与信-限度")["files"][name]
    drop(case, name, name="与信-限度")
    commit(case, "test: 赤 UT-001")
    assert pr_check(case).returncode == 1 and order(case)
    git_in(case, "checkout", "-q", "HEAD^", "--", ".")
    commit(case, "test: 赤 UT-001")
    approve(case, row(case, A, name="与信 限度", files={name: held}))
    p = tool(case, "unlock", "--feature", "与信 限度")
    assert p.returncode == 0, p.stderr
    commit(case, "test: 赤 UT-001")
    assert pr_check(case).returncode == 0 and order(case) == []


# ── 表示のとおりに進めて終わる ──

def revise(root, tag="spec/v2", files=None):
    """人が main の上で仕様を改訂して凍結し、作業の枝に取り込んだ形。"""
    here = git_in(root, "branch", "--show-current").strip()
    git_in(root, "switch", "-q", "-C", "revision", "origin/main")
    for rel, text in (files or {"specs/unit/a.yaml": f"items: [{tag!r}]\n"}).items():
        put(root, rel, text) if text is not None else (root / rel).unlink()
    commit(root, "docs: 改訂", "")
    git_in(root, "tag", tag)
    to_main(root)
    git_in(root, "switch", "-q", here)
    git_in(root, "merge", "-q", "--no-edit", "origin/main")


def asked(p):
    """申し出の出力から、記録に貼る行を取り出して、人が名前と日付を書いた形にする。"""
    assert p.returncode == 0, p.stderr
    rows = yaml.safe_load(p.stdout.split("```yaml\n")[1].split("```")[0])["unlocks"]
    return [{**r, "approved_by": "佐藤 花子", "approved_on": TODAY} for r in rows]


@pytest.mark.parametrize("relock", [False, True], ids=["外しただけ", "直して確定した後"])
@pytest.mark.parametrize("where", ["main の一覧", "この枝の一覧"])
def test_外した後に_表示のとおり申し出て承認が入れば_検査が通る(case, where, relock):
    """外した物の指紋（検査が照らす物）を申し出に出す。今の一覧の指紋を出すと、人の承認が無駄になる。"""
    name, path = ("order", A) if where.startswith("main") else ("sales", "tests/unit/sales/test_s.py")
    if name == "sales":
        put(case, path, FAIL)
        assert tool(case, "lock", "--feature", name).returncode == 0
        commit(case, "test: 赤 UT-002")
    drop(case, path, name=name)
    commit(case, "test: 整理")
    if relock:
        put(case, path, PASSING + "# 直した\n")
        assert tool(case, "lock", "--feature", name).returncode == 0
        commit(case, "test: 赤 UT-002")
    assert "lock_release.py ask --feature " + name in order(case)[0]["msg"]
    approve(case, *asked(release(case, "ask", "--feature", name, "--file", path, "--reason", "締めの時刻が違う")))
    assert order(case) == [] and pr_check(case).returncode == 0


def test_一覧を消した後でも_表示のとおり申し出られる(case):
    (case / LOCKS / "order.json").unlink()
    commit(case, "test: 整理")
    approve(case, *asked(release(case, "ask", "--feature", "order", "--file", A, "--file", B, "--reason", "早く確定しすぎた")))
    assert order(case) == [] and pr_check(case).returncode == 0


def test_まだ記録していない外し方でも_外した物の指紋で申し出る(case):
    held = read(case, "order")["files"][A]
    drop(case, A)
    assert asked(release(case, "ask", "--feature", "order", "--file", A, "--reason", "締めの時刻が違う"))[0]["files"] == {A: held}


def test_外していない試験の申し出は_今の一覧の指紋を出す(case):
    assert asked(release(case, "ask", "--feature", "order", "--file", A, "--reason", "締めの時刻が違う"))[0]["files"] == {A: read(case, "order")["files"][A]}


def feature_file(name):
    return f"specs/features/sales/{name}.feature", f"# language: ja\n機能: {name}\n  シナリオ: 筋\n    もし 動かす\n"


@pytest.fixture
def featured(case):
    """order の .feature が凍結した版（spec/v2）にある案件。"""
    revise(case, files=dict([feature_file("order"), feature_file("stock")]))
    assert tool(case, "unlock", "--feature", "order").returncode == 0
    put(case, "tests/data/common.json", "{}")
    assert tool(case, "lock", "--feature", "order").returncode == 0
    commit(case, "test: 確定 order")
    to_main(case)
    return case


def test_改訂で機能をやめたら_一覧も消せる(featured):
    """機能をやめることは、人が凍結した版に入っている。試験と一覧を消しても承認を求めない。"""
    revise(featured, "spec/v3", {feature_file("order")[0]: None})
    assert tool(featured, "unlock", "--feature", "order").returncode == 0
    commit(featured, "test: 解く order")
    for f in (A, B, "tests/data/common.json", f"{LOCKS}/order.json"):
        (featured / f).unlink()
    commit(featured, "test: order をやめる")
    assert order(featured) == [] and pr_check(featured).returncode == 0


def test_改訂で機能の名前を変えたら_新しい名前で確定し直せる(featured):
    """ほかの試験も読むファイルは、新しい一覧に移れば外したことにならない。"""
    revise(featured, "spec/v3", dict([(feature_file("order")[0], None), feature_file("juchu")]))
    (featured / LOCKS / "order.json").unlink()
    (featured / "tests/unit/juchu").mkdir()
    for f in (A, B):
        (featured / f).rename(featured / f.replace("/order/", "/juchu/"))
    assert tool(featured, "lock", "--feature", "juchu").returncode == 0
    commit(featured, "test: 確定 juchu")
    assert order(featured) == [] and pr_check(featured).returncode == 0


@pytest.mark.parametrize("act", ["共有のファイルを残す", "作業の枝だけで .feature を消す", "ほかの機能をやめた"])
def test_機能をやめた形を借りて_残っている物の確定は外せない(featured, act):
    if act == "共有のファイルを残す":
        revise(featured, "spec/v3", {feature_file("order")[0]: None})
        left = "tests/data/common.json"
    else:
        left = A
        if act == "ほかの機能をやめた":
            revise(featured, "spec/v3", {feature_file("stock")[0]: None})
        else:
            (featured / feature_file("order")[0]).unlink()
    for f in (A, B, f"{LOCKS}/order.json"):
        (featured / f).unlink()
    commit(featured, "test: order をやめる")
    assert left in order(featured)[0]["msg"] and left in pr_check(featured).stdout


def test_改訂で指紋が変わった試験は_名前と数を知らせる(case):
    """関わらない改訂でも一覧は解ける。止めないが、人が差分を見られるようにする。"""
    revise(case, files={"specs/unit/other.yaml": "items: [1]\n"})
    p = tool(case, "unlock", "--feature", "order")
    assert p.returncode == 0 and "2 件" in p.stdout and A in p.stdout
    put(case, A, PASSING + "# 弱めた\n")
    assert tool(case, "lock", "--feature", "order").returncode == 0
    commit(case, "test: 赤 UT-001")
    p = pr_check(case)
    assert p.returncode == 0 and "知らせ" in p.stdout and "1 件" in p.stdout and A in p.stdout and B not in p.stdout and "spec/v2" in p.stdout


# ── マージ・取り込み ──

def test_mainで前に消えた一覧を取り込むマージは止めない(case):
    """前の版の決まりで、人が差分を見て main の一覧を消した形。古い枝が取り込んでも、その枝が外したのではない。"""
    commit(case, "docs: 枝の仕事", "")
    git_in(case, "switch", "-q", "-C", "m", "origin/main")
    git_in(case, "rm", "-q", f"{LOCKS}/order.json", A, B)
    commit(case, "test: 人が消した", "")
    to_main(case)
    git_in(case, "switch", "-q", "fix/order")
    git_in(case, "merge", "-q", "--no-edit", "origin/main")
    assert order(case) == [] and pr_check(case).returncode == 0


def test_親を入れ替えたマージで_この枝の確定を落としても止まる(case):
    new = "tests/unit/sales/test_c.py"
    put(case, new, FAIL)
    assert tool(case, "lock", "--feature", "sales").returncode == 0
    commit(case, "test: 赤 UT-002")
    git_in(case, "switch", "-q", "-c", "other", "origin/main")
    put(case, "README.md", "x")
    commit(case, "docs: x", "")
    git_in(case, "merge", "-q", "-s", "ours", "--no-edit", "fix/order")
    assert new in order(case)[0]["msg"]


def test_mainを取り込む前の枝では_先に取り込むように言う(case):
    git_in(case, "switch", "-q", "-C", "m", "origin/main")
    put(case, "tests/unit/sales/test_s.py", PASSING)
    assert tool(case, "lock", "--feature", "sales").returncode == 0
    commit(case, "test: 確定 sales")
    to_main(case)
    git_in(case, "switch", "-q", "fix/order")
    put(case, "README.md", "x")
    commit(case, "docs: x", "")
    assert "先に origin/main を取り込む" in pr_check(case).stdout
    git_in(case, "merge", "-q", "--no-edit", "origin/main")
    assert pr_check(case).returncode == 0


# ── 書く所の守り ──

LEAD, LOOP = {"GROWTHNOW_LEAD": "1"}, {"GROWTHNOW_LOOP": "1"}


@pytest.mark.parametrize("agent, env", [("", LEAD), ("biz-analyst", LEAD), ("", LOOP), ("", {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}),
                                        ("biz-analyst", {}), ("pm-planner", {}), ("test-writer", {})])
def test_人がいない間と担当は_承認の記録を書けない(tmp_path, agent, env):
    import shutil
    shutil.copytree(ROOT / "templates/standards", tmp_path / "templates/standards")
    put(tmp_path, UNLOCKS, "unlocks: []\n")
    shutil.copytree(ROOT / "tools", tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    assert write(tmp_path, agent, UNLOCKS, env) == "deny"
    for cmd in (f"echo x >> {UNLOCKS}", f"cp a.yaml {UNLOCKS}", f"sed -i s/a/b/ {UNLOCKS}"):
        assert bash(tmp_path, agent, cmd, env) == "deny", cmd


RECORD = UNLOCKS.rpartition("/")[2]
SEND = [f"cp /tmp/x /tmp/x/../../{UNLOCKS}", f"gh api -X PUT repos/o/r/contents/{UNLOCKS} -f message=x -f content=eA==",
        "gh api --method PUT repos/o/r/contents/docs%2F00-project%2Ftest%2Dunlocks.yaml -f message=x",
        f"gh api repos/o/r/contents/{UNLOCKS} --input body.json", f"gh api repos/o/r/git/trees -f 'tree[][path]={UNLOCKS}'",
        f"gh api graphql -f query='mutation {{ createCommitOnBranch(path: \"{UNLOCKS}\") }}'",
        f"curl -X PUT https://api.github.com/repos/o/r/contents/{UNLOCKS} -d @b.json", f"wget --method=PUT https://api.github.com/repos/o/r/contents/{UNLOCKS}",
        f"cd docs/00-project && echo x >> {RECORD}", f"cd docs/00-project; cp /tmp/x {RECORD}", f"cd docs && tee 00-project/{RECORD} < /tmp/x",
        f"python3 -c \"open('{UNLOCKS}','w').write('x')\"", f"python3 - <<'X'\nimport pathlib\npathlib.Path('{UNLOCKS}').write_text('x')\nX",
        f"node -e \"require('fs').writeFileSync('{UNLOCKS}','x')\"", f"perl -e 'open(F,\">{UNLOCKS}\")'", f"bash -c 'dd if=/tmp/x of={UNLOCKS}'",
        f"dd of={UNLOCKS} if=/tmp/x", f"install /tmp/x {UNLOCKS}", f"rsync /tmp/x {UNLOCKS}", f"ln -sf /tmp/x {UNLOCKS}", f"git checkout other -- {UNLOCKS}", f"git restore -s other {UNLOCKS}",
        f"git apply <<'X'\n--- a/{UNLOCKS}\n+++ b/{UNLOCKS}\n@@ -1 +1 @@\n-a\n+b\nX", f"patch -p1 <<'X'\n+++ b/{UNLOCKS}\nX",
        f"F={RECORD}; echo x >> docs/00-project/$F", f"for f in {UNLOCKS}; do sed -i s/a/b/ $f; done", f"echo {UNLOCKS} | xargs sed -i s/a/b/", f"gh api -XPUT repos/o/r/contents/{UNLOCKS}"]
READ = [f"cat {UNLOCKS}", f"cp {UNLOCKS} /tmp/x", f"grep -n feature {UNLOCKS} | head -3", f"sed -n 1,5p {UNLOCKS}", f"git show origin/main:{UNLOCKS}", f"git log --oneline -- {UNLOCKS}", f"git diff origin/main -- {UNLOCKS}",
        f"gh api repos/o/r/contents/{UNLOCKS}", f"cd docs/00-project && cat {RECORD} 2>/dev/null",
        f"cat >> docs/00-project/runs/20270103-0100-build.yaml <<'X'\nasked: 記録は {UNLOCKS}\nX",
        f"uv run python tools/gh_rest.py issue-comment 3 --body '記録は {UNLOCKS} に書く'", f"git commit -m 'docs: {UNLOCKS} の申し出'",
        f"uv run python tools/lock_release.py ask --feature order --file {A} --reason '{UNLOCKS} の前の行と同じ理由'"]


@pytest.fixture(scope="module")
def hooked(tmp_path_factory):
    import shutil
    root = tmp_path_factory.mktemp("hooked")
    shutil.copytree(ROOT / "templates/standards", root / "templates/standards")
    put(root, UNLOCKS, "unlocks: []\n")
    shutil.copytree(ROOT / "tools", root / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    return root


@pytest.mark.parametrize("cmd", SEND)
@pytest.mark.parametrize("agent, env", [("", LOOP), ("test-writer", {})], ids=["無人", "担当"])
def test_人がいない間と担当は_別の書き方でも承認の記録を書けない(hooked, agent, env, cmd):
    """GitHub の API は main に直に入るので、手元のファイルに書く形と同じに止める。"""
    assert bash(hooked, agent, cmd, env) == "deny"


def test_まとめて書き換える形は_記録がある案件だけで止める(hooked, tmp_path):
    import shutil
    shutil.copytree(hooked, tmp_path / "p")
    (tmp_path / "p" / UNLOCKS).unlink()
    for cmd in ("sed -i 's/a/b/' docs/00-project/*.yaml", "find docs/00-project -name '*.yaml' -exec sed -i 's/a/b/' {} +"):
        assert bash(hooked, "pm-planner", cmd) == "deny" and bash(tmp_path / "p", "pm-planner", cmd) == "allow", cmd


@pytest.mark.parametrize("cmd", READ)
def test_承認の記録を読む命令と_申し出の文の中の名前は止めない(hooked, cmd):
    from test_test_lock import hook
    for agent, env in (("", LOOP), ("test-writer", {})):
        out = hook("guard_bash.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": agent, "tool_input": {"command": cmd}, "cwd": str(hooked)}, hooked, env)
        assert "確定した試験を外す承認の記録" not in json.dumps(out, ensure_ascii=False), cmd


def test_人がいる会話の統括は書ける(tmp_path):
    """人に頼まれて書く形と見分けられないので、ここでは止めない。main に入るまで効かないことが守りになる。"""
    env = {"CLAUDE_CODE_ENTRYPOINT": "cli"}
    assert write(tmp_path, "", UNLOCKS, env) == "allow" and bash(tmp_path, "", f"echo x >> {UNLOCKS}", env) == "allow"


def test_リードは_承認の記録に触った依頼をマージしない():
    table = yaml.safe_load((ROOT / "templates/standards/lead-authority.yaml").read_text(encoding="utf-8"))
    assert UNLOCKS in table["merge_always_wait_paths"] and UNLOCKS in table["ops"]["W11"]["guard"]["write"]


@GENERIC
def test_ひな形の_CODEOWNERS_は_承認の記録を人に回す():
    assert f"/{UNLOCKS}" in (ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").split()


@pytest.mark.parametrize("path", [".claude/skills/build-loop/SKILL.md", ".claude/agents/test-writer.md", ".claude/agents/implementer.md", ".claude/rules/testing.md"])
def test_手順と担当の定義が_同じ決まりを書く(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    assert "lock_release.py ask" in text and UNLOCKS in text and "人だけ" in text
    assert "人が一覧を消す" not in text


@GENERIC
def test_ひな形の記録は空で_読める():
    import lock_release
    assert lock_release.FILE == test_lock.UNLOCKS == UNLOCKS
    assert lock_release.parse((ROOT / UNLOCKS).read_text(encoding="utf-8"), ROOT) == ([], [])
