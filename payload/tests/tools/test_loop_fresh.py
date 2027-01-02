"""試験の無い実装を足す形と、確定の指紋を先に偽る形の試験（loop_check の DL6・DL9・DL10。tools/loop_fresh.py）。

どれも、コミットの並びだけを見れば普通の周に見える形。緑の題は、その番号の赤が直前の緑より後にあることを求める。"""
import json

import pytest

import loop_check as LC
import test_lock
from test_loop_check import FEATURE, RED, STEPS, UNIT, codes, commit, git

TEST, LIST = "tests/unit/access/test_access_login.py", "docs/00-project/test-locks/access.json"
SRC = "src/app/access.py"
LOGIN = "def login(who):\n    return False\n"
WEAK = UNIT.replace("is False", "is not None")


def listed(root, files=None, **change):
    """今のファイルの指紋で作った確定の一覧。change で指紋を偽る。"""
    held = {f: test_lock.digest(root / f) for f in files or [TEST, "tests/steps/access/test_access_steps.py"]}
    return {LIST: json.dumps({"feature": "access", "spec": None, "unlocked": None, "files": {**held, **change}})}


@pytest.fixture
def start(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "docs: 凍結した仕様", {"specs/features/sales/access.feature": FEATURE, "src/app/__init__.py": ""})
    git(tmp_path, "switch", "-q", "-c", "build/access")
    commit(tmp_path, "test: 赤 シナリオ access", {"tests/steps/access/test_access_steps.py": STEPS}, RED)
    commit(tmp_path, "test: 赤 UT-702", {TEST: UNIT}, RED)
    return tmp_path


@pytest.fixture(params=["同じ PR", "次の PR"])
def built(start, request):
    """赤 → 確定 → 緑まで済んだ案件。同じ PR の中と、main に入った後の PR。"""
    commit(start, "test: 確定 access", listed(start))
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    if request.param == "次の PR":
        git(start, "switch", "-q", "main")
        git(start, "merge", "-q", "--ff-only", "build/access")
        git(start, "switch", "-q", "-c", "build/next")
    return start


def found(root, code, kind="error"):
    return [i for i in LC.check(root, "main")["items"] if i["code"] == code and i["kind"] == kind]


def test_もう緑の番号の題で_新しい実装のファイルを足したら止まる(built):
    commit(built, "feat: 緑 UT-702", {"src/app/refund.py": "def refund(a):\n    return a\n"})
    [item] = found(built, "DL6")
    assert "src/app/refund.py" in item["msg"] and "UT-702" in item["msg"] and "test: 赤" in item["msg"]


def test_試験を変えて元に戻しただけの赤は_新しい赤に数えない(built):
    commit(built, "test: 赤 UT-702", {TEST: UNIT + "# x\n"}, RED)
    commit(built, "test: 赤 UT-702", {TEST: UNIT}, RED)
    commit(built, "feat: 緑 UT-702", {"src/app/refund.py": "def refund(a):\n    return a\n"})
    assert "src/app/refund.py" in found(built, "DL6")[0]["msg"]


def test_空のファイルを先に置いてから中身を足しても止まる(built):
    commit(built, "refactor: 置き場を作る", {"src/app/refund.py": ""})
    commit(built, "feat: 緑 UT-702", {"src/app/refund.py": "def refund(a):\n    return a\n"})
    assert "src/app/refund.py" in found(built, "DL6")[0]["msg"]


def test_もう緑の番号の題でも_今ある実装の直しは通す(built):
    commit(built, "fix: 緑 UT-702", {SRC: LOGIN + "# 直した\n"})
    assert found(built, "DL6") == []


def test_赤を足した後の緑は_同じ番号でも新しいファイルを足せる(built):
    """確定した試験を直すのではなく、同じ番号の試験を別のファイルに足した形。"""
    more = "tests/unit/access/test_access_more.py"
    commit(built, "test: 赤 UT-702", {more: UNIT.replace("止めた", "消した")}, RED)
    commit(built, "test: 確定 access", listed(built, [TEST, "tests/steps/access/test_access_steps.py", more]))
    commit(built, "feat: 緑 UT-702", {"src/app/refund.py": "def refund(a):\n    return a\n"})
    assert found(built, "DL6") == []


def test_初めての緑なら_赤が前の_PR_にあっても通す(start):
    """試験の確定と実装を、2 つの PR に分けた形。"""
    commit(start, "test: 確定 access", listed(start))
    git(start, "switch", "-q", "main")
    git(start, "merge", "-q", "--ff-only", "build/access")
    git(start, "switch", "-q", "-c", "build/next")
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    assert found(start, "DL6") == []


def test_題の番号の一つに新しい赤があれば通す(built):
    more = "tests/unit/access/test_access_refund.py"
    commit(built, "test: 赤 UT-703", {more: UNIT.replace("702", "703")}, RED)
    commit(built, "test: 確定 access", listed(built, [TEST, "tests/steps/access/test_access_steps.py", more]))
    commit(built, "feat: 緑 UT-702・UT-703", {"src/app/refund.py": "def refund(a):\n    return a\n"})
    assert found(built, "DL6") == []


@pytest.mark.parametrize("title", ["refactor: 返金の計算を分ける", "refactor: 返金の計算を分ける UT-702"])
def test_リファクタの題で足した_どこからも読まれない実装は知らせる(built, title):
    commit(built, title, {"src/app/refund.py": "def refund(a):\n    return a\n"})
    [item] = found(built, "DL10", "notice")
    assert "src/app/refund.py" in item["msg"] and LC.check(built, "main")["ok"]


def test_リファクタで分けたファイルを_確定した試験が読む実装が使えば知らせない(built):
    commit(built, "refactor: 拒む条件を分ける", {"src/app/rules.py": "def stopped(who):\n    return True\n", SRC: "from app.rules import stopped\n\n\ndef login(who):\n    return not stopped(who)\n"})
    assert found(built, "DL10", "notice") == []


def test_文書と設定と空のファイルは_読まれない実装に数えない(built):
    commit(built, "refactor: 置き場を分ける", {"src/app/util/__init__.py": "", "src/app/README.md": "x\n", "src/app/a.json": "{}\n"})
    assert found(built, "DL10", "notice") == []


# ── 確定の指紋と、確定のコミットの中身 ──

def test_同じ_PR_の中で_確定した試験を緩め_記録と指紋を手で書き換えたら止まる(built):
    commit(built, "test: 赤 UT-702", {TEST: WEAK}, RED)
    commit(built, "test: 確定 access", listed(built))
    assert TEST in found(built, "DL9")[0]["msg"]


def test_緩めた中身の指紋を先に書き_後から中身を合わせても止まる(start):
    """一覧の指紋は 1 度も変わらないので、一覧どうしを比べるだけでは見えない。"""
    strong = (start / TEST).read_text(encoding="utf-8")
    (start / TEST).write_text(WEAK, encoding="utf-8")
    weak = test_lock.digest(start / TEST)
    (start / TEST).write_text(strong, encoding="utf-8")
    commit(start, "test: 確定 access", listed(start, **{TEST: weak}))
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    commit(start, "test: 赤 UT-702", {TEST: WEAK}, RED)
    assert test_lock.problems(start) == []
    [item] = found(start, "DL9")
    assert TEST in item["msg"] and "中身" in item["msg"]


def test_一覧と違う中身を_途中で置いて戻しても止まらない(built):
    commit(built, "test: 赤 UT-702", {TEST: WEAK}, RED)
    commit(built, "test: 赤 UT-702", {TEST: UNIT}, RED)
    assert found(built, "DL9") == []


def test_改行だけが違う中身は_同じ指紋と読む(start):
    (start / TEST).write_bytes(UNIT.replace("\n", "\r\n").encode())
    git(start, "-c", "core.autocrlf=false", "commit", "-q", "-am", f"test: 赤 UT-702\n\n{RED}")
    commit(start, "test: 確定 access", listed(start))
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    assert codes(LC.check(start, "main")) == []


# ── 一覧と試験を別のコミットに分けた時 ──

def ahead(root, text):
    """試験を手直しして確定し、一覧だけを先にコミットする（試験の add のし忘れ）。手直しの中身は作業の木に残さない。"""
    was = (root / TEST).read_text(encoding="utf-8") if (root / TEST).is_file() else None
    (root / TEST).parent.mkdir(parents=True, exist_ok=True)
    (root / TEST).write_text(text, encoding="utf-8")
    want = listed(root)
    (root / TEST).unlink() if was is None else (root / TEST).write_text(was, encoding="utf-8")
    commit(root, "test: 確定 access", want)


MORE = UNIT + "# 手直し\n"


def test_一覧だけを先に入れ_実装の前に同じ中身の試験を入れたら通す(start):
    ahead(start, MORE)
    commit(start, "test: 赤 UT-702", {TEST: MORE}, RED)
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    assert found(start, "DL9") == []


def test_まだ履歴に無い試験の一覧を先に入れても_実装の前に試験が入れば通す(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "docs: 凍結した仕様", {"specs/features/sales/access.feature": FEATURE, "src/app/__init__.py": ""})
    git(tmp_path, "switch", "-q", "-c", "build/access")
    commit(tmp_path, "test: 赤 シナリオ access", {"tests/steps/access/test_access_steps.py": STEPS}, RED)
    ahead(tmp_path, UNIT)
    commit(tmp_path, "test: 赤 UT-702", {TEST: UNIT}, RED)
    commit(tmp_path, "feat: 緑 UT-702", {SRC: LOGIN})
    assert found(tmp_path, "DL9") == []


def test_試験を消してから指紋を先に書いた形は_実装の前に足しても止まる(start):
    git(start, "rm", "-q", TEST)
    commit(start, "test: 赤 UT-702", {}, RED)
    ahead(start, WEAK)
    commit(start, "test: 赤 UT-702", {TEST: WEAK}, RED)
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    assert TEST in found(start, "DL9")[0]["msg"]


def test_試験と実装を同じコミットで後から入れたら止まる(start):
    ahead(start, WEAK)
    commit(start, "feat: 緑 UT-702", {TEST: WEAK, SRC: LOGIN})
    assert TEST in found(start, "DL9")[0]["msg"]


def test_通せない時は_出た命令のとおりに枝を作り直せば進める(start):
    """実装の後に試験を合わせた形は、どの中身で緑にしたか分からない。送った履歴の上では直せない。"""
    ahead(start, MORE)
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    commit(start, "test: 赤 UT-702", {TEST: MORE}, RED)
    [item] = found(start, "DL9")
    for told in ("git switch -c build/access-2 origin/main", "git checkout build/access -- tests", "red_check.py", "test_lock.py lock --feature access", "git checkout build/access -- ."):
        assert told in item["msg"], told
    git(start, "switch", "-q", "-c", "build/access-2", "main")
    git(start, "checkout", "-q", "build/access", "--", "tests")
    commit(start, "test: 赤 シナリオ access・UT-702", {}, RED)
    commit(start, "test: 確定 access", listed(start))
    git(start, "checkout", "-q", "build/access", "--", ".")
    commit(start, "feat: 緑 UT-702", {})
    assert codes(LC.check(start, "main")) == []


@pytest.mark.parametrize("title", ["feat: 緑 UT-702 (#5)", "利用者の確かめ (#5)"])
def test_まとめて_main_に入れた後に同じ枝で続けても_前の緑を止めない(start, title):
    """main のまとめたコミットは、枝の緑より後にできた物で、その緑の「直前の緑」ではない。"""
    commit(start, "test: 確定 access", listed(start))
    commit(start, "feat: 緑 UT-702", {SRC: LOGIN})
    git(start, "switch", "-q", "main")
    git(start, "merge", "-q", "--squash", "build/access")
    commit(start, title, {})
    git(start, "switch", "-q", "build/access")
    git(start, "merge", "-q", "--no-edit", "main")
    more = "tests/unit/access/test_access_more.py"
    commit(start, "test: 赤 UT-703", {more: UNIT.replace("702", "703")}, RED)
    commit(start, "test: 確定 access", listed(start, [TEST, "tests/steps/access/test_access_steps.py", more]))
    commit(start, "feat: 緑 UT-703", {"src/app/refund.py": "def refund(a):\n    return a\n"})
    assert found(start, "DL6") == []
    commit(start, "feat: 緑 UT-703", {"src/app/extra.py": "def extra(a):\n    return a\n"})
    assert "src/app/extra.py" in found(start, "DL6")[0]["msg"]
