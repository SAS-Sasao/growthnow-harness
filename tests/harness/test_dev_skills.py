"""Skill の形（Agent Skills の仕様）と、汎用版を直す作業の Skill（harness-dev）の台本の検査（backlog 344）。

- 仕様: name は小文字・数字・ハイフンで 64 字まで、親のフォルダの名前と同じ。description は 1〜1024 字。SKILL.md は 500 行未満。
  SKILL.md から指す references/・scripts/ のファイルがある
- Skill に書いた決めの「止める」に挙げたテストが、実在する（名前が変わって指す先が消えたら落ちる）
- 台本に手元のパスを書かない（公開リポジトリ）
- 台本の決め: changed-tests.sh は変えた道具を読むテストを選ぶ／heavy.sh は payload の全件の pytest を止める／
  safe-push.sh は衝突の印・手元のパス・公開しない語・一覧への載せ忘れがあれば push しない／check-before-push.sh は検査だけで push しない
- 汎用版の根の CLAUDE.md が harness-dev と食い違わない（版を PR で上げる・全件を手元で回す、と書かない）
- 汎用版を直す Skill・決まりに、改版履歴の断片（docs/changes/）より前の流れの文（未リリースの変更に書く等）が無く、断片を指す
"""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import time

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
SKILL_DIRS = [ROOT / ".claude/skills", ROOT / "payload/.claude/skills", ROOT / "payload-infra/.claude/skills"]
SKILLS = sorted(p for d in SKILL_DIRS for p in d.glob("*/SKILL.md"))
DEV = ROOT / ".claude/skills/harness-dev"
SCRIPTS = DEV / "scripts"
TEST_DIRS = [ROOT / "tests", ROOT / "payload/tests"]
# 決めを書いた Skill（「止める」にテストの名前を挙げる）
RULE_SKILLS = [DEV, ROOT / "payload/.claude/skills/customer-docs"]


def front(path: pathlib.Path) -> dict:
    m = re.match(r"\A---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    assert m, f"{path.relative_to(ROOT)} に frontmatter が無い"
    return yaml.safe_load(m.group(1))


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.relative_to(ROOT).parent.as_posix())
def test_Skill_は仕様の形に合う(path):
    meta = front(path)
    name = meta.get("name", "")
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64, name
    assert name == path.parent.name
    desc = meta.get("description", "")
    assert 1 <= len(desc) <= 1024, len(desc)
    assert len(path.read_text(encoding="utf-8").splitlines()) < 500
    body = path.read_text(encoding="utf-8")
    for rel in re.findall(r"\]\(((?:references|scripts|assets)/[^)#]+)\)", body):
        assert (path.parent / rel).is_file(), rel


def cited(skill: pathlib.Path) -> set[tuple[str, str | None]]:
    """Skill の文（SKILL.md と references）が挙げる (テストのファイル名, 関数名) の組。"""
    out = set()
    for f in [skill / "SKILL.md", *sorted((skill / "references").glob("*.md"))]:
        text = f.read_text(encoding="utf-8")
        for file, func in re.findall(r"(test_[\w]+\.py)(?:::(test_[^\s`（）()・、。|]+))?", text):
            out.add((file, func or None))
    return out


def test_決めを書いた_Skill_が挙げるテストは実在する():
    defined: dict[str, set[str]] = {}
    for d in TEST_DIRS:
        for f in d.rglob("test_*.py"):
            names = set(re.findall(r"^def (test_\w+)", f.read_text(encoding="utf-8"), re.M))
            defined.setdefault(f.name, set()).update(names)
    missing = []
    for skill in RULE_SKILLS:
        if not skill.is_dir():
            continue
        for file, func in sorted(cited(skill), key=str):
            if file not in defined or (func and func not in defined[file]):
                missing.append(f"{skill.name}: {file}::{func}")
    assert missing == []


@pytest.mark.parametrize("skill", RULE_SKILLS, ids=lambda p: p.name)
def test_決めを書いた_Skill_は決めごとに止めるを書く(skill):
    body = (skill / "SKILL.md").read_text(encoding="utf-8")
    rules = [ln for ln in body.splitlines() if re.match(r"^(- |\d+\. )", ln)]
    assert rules and all("止める" in ln for ln in rules), [ln for ln in rules if "止める" not in ln]


# 絶対パスの頭だけを見る（.claude/state の下の tmp のような、相対のパスの中の tmp は数えない）
LOCAL = re.compile(r"(?<![\w./-])/" + "home" + r"/[a-z]|(?<![\w./-])/" + "tmp" + r"/[a-zA-Z]|@(gmail|yahoo|outlook)\.")


def test_Skill_の台本と文に手元のパスを書かない():
    found = []
    for d in SKILL_DIRS:
        for f in d.rglob("*"):
            if f.is_file() and f.suffix in {".sh", ".py", ".md"}:
                for n, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                    if LOCAL.search(ln):
                        found.append(f"{f.relative_to(ROOT)}:{n}")
    assert found == []


def sh(*args, cwd, env=None, check=False):
    e = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
         "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid", **(env or {})}
    return subprocess.run(list(args), cwd=cwd, env=e, capture_output=True, text=True, check=check)


def write(root: pathlib.Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    """origin（bare）と、main を持つ clone。汎用版の形（bin・payload/tools・payload/tests・tests）だけ。"""
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path, check=True)
    sh("git", "clone", "-q", str(origin), str(work), cwd=tmp_path, check=True)
    write(work, "bin/build_docs.py", "")   # 生成物の検査が通る汎用版の形
    write(work, "payload/tools/alpha.py", "X = 1\n")
    write(work, "payload/tools/beta.py", "Y = 1\n")
    write(work, "payload/tests/tools/test_alpha.py", "import alpha\n")
    write(work, "payload/tests/tools/test_uses_alpha.py", "from alpha import X\n")
    write(work, "payload/tests/tools/test_list.py", "NAME = 'lists.yaml'\n")
    for i in range(7):
        write(work, f"payload/tests/tools/test_other{i}.py", "import beta\n")
    write(work, "tests/harness/test_root.py", "\n")
    write(work, "docs/lists.yaml", "a: 1\n")
    sh("git", "add", "-A", cwd=work, check=True)
    sh("git", "commit", "-q", "-m", "base", cwd=work, check=True)
    sh("git", "push", "-q", "origin", "HEAD:main", cwd=work, check=True)
    sh("git", "fetch", "-q", "origin", cwd=work, check=True)
    sh("git", "switch", "-q", "-c", "feat/x", cwd=work, check=True)
    return work


def changed_tests(work):
    r = sh("bash", str(SCRIPTS / "changed-tests.sh"), cwd=work)
    assert r.returncode == 0, r.stderr
    return sorted(ln for ln in r.stdout.splitlines() if ln)


def test_changed_tests_は変えた道具を読むテストと変えた一覧を名指しするテストを出す(repo):
    write(repo, "payload/tools/alpha.py", "X = 2\n")
    write(repo, "docs/lists.yaml", "a: 2\n")
    assert changed_tests(repo) == ["payload/tests/tools/test_alpha.py", "payload/tests/tools/test_list.py",
                                   "payload/tests/tools/test_uses_alpha.py"]


def test_changed_tests_は_3_割を超えると変えたテストと同じ名前のテストだけにする(repo):
    write(repo, "payload/tools/beta.py", "Y = 2\n")
    write(repo, "payload/tests/tools/test_alpha.py", "import alpha  # changed\n")
    r = sh("bash", str(SCRIPTS / "changed-tests.sh"), cwd=repo)
    assert "3 割を超える" in r.stderr
    assert r.stdout.split() == ["payload/tests/tools/test_alpha.py"]


def heavy(cwd, *cmd, env=None):
    locks = next(p for p in [cwd, *cwd.parents] if (p / "origin.git").exists()) / "locks"   # 作業場所の外
    locks.mkdir(exist_ok=True)
    (locks / "limits").write_text("1 0 100000\n", encoding="utf-8")   # 試しでは PC の混み具合で待たせない
    return sh("bash", str(SCRIPTS / "heavy.sh"), *cmd, cwd=cwd, env={"HARNESS_LOCK_DIR": str(locks), "HEAVY_FAST": "", "HEAVY_FULL": "", **(env or {})})   # 外から受け継いだ値を消す


def test_heavy_は_payload_の中の名指しの無い_pytest_を止める(repo):
    r = heavy(repo / "payload", "pytest", "-q")
    assert r.returncode == 3 and "全件" in r.stderr
    assert "全件" not in heavy(repo / "payload", "pytest", "--version", "tests/tools/test_alpha.py").stderr


def test_heavy_は中のコマンドの終了コードを返し_待ちと実行を記録する(repo):
    assert heavy(repo, "false").returncode == 1
    assert heavy(repo, "true", env={"HEAVY_FAST": "1"}).returncode == 0
    log = (repo.parent / "locks/timing.tsv").read_text(encoding="utf-8")
    assert "rc=1" in log and "速い列" in log


def push(repo, *args, env=None):
    return sh("bash", str(SCRIPTS / "safe-push.sh"), *args, cwd=repo, env=env)


def commit(repo, rel, text):
    write(repo, rel, text)
    sh("git", "add", rel, cwd=repo, check=True)
    sh("git", "commit", "-q", "-m", rel, cwd=repo, check=True)


def test_safe_push_は衝突の印があれば_push_しない(repo):
    commit(repo, "docs/a.md", "<<<<<<< HEAD\na\n=======\nb\n>>>>>>> main\n")
    r = push(repo, "-q", "origin", "HEAD")
    assert r.returncode == 1 and "衝突の印" in r.stderr
    assert "feat/x" not in sh("git", "ls-remote", "origin", cwd=repo).stdout


def test_safe_push_は手元のパスがあれば_push_しない(repo):
    commit(repo, "docs/a.md", "置き場は " + "/" + "home" + "/someone/work にある\n")
    r = push(repo, "-q", "origin", "HEAD")
    assert r.returncode == 1 and "手元のパス" in r.stderr


def test_safe_push_は公開しない語の一覧の語があれば_push_しない(repo, tmp_path):
    words = tmp_path / "private.txt"
    words.write_text("架空の社内の呼び名\n", encoding="utf-8")
    commit(repo, "docs/a.md", "架空の社内の呼び名で決めた\n")
    r = push(repo, "-q", "origin", "HEAD", env={"HARNESS_PRIVATE_WORDS_FILE": str(words)})
    assert r.returncode == 1 and "公開しない語" in r.stderr


def test_safe_push_は検査が通れば_push_し_引数が無ければ_push_しない(repo):
    commit(repo, "docs/a.md", "ふつうの文\n")
    assert push(repo).returncode == 2
    check = sh("bash", str(SCRIPTS / "check-before-push.sh"), cwd=repo)
    assert check.returncode == 0 and "通った" in check.stderr
    assert "feat/x" not in sh("git", "ls-remote", "origin", cwd=repo).stdout
    r = push(repo, "-q", "origin", "HEAD:refs/heads/feat/x")
    assert r.returncode == 0, r.stderr
    assert "feat/x" in sh("git", "ls-remote", "origin", cwd=repo).stdout


def test_safe_push_は案件のリポジトリでは生成物の検査を飛ばしたと出して_push_する(repo):
    (repo / "bin/build_docs.py").unlink()
    commit(repo, ".harness/lock.yaml", "harness_version: 0.0.0\n")
    r = push(repo, "-q", "origin", "HEAD")
    assert r.returncode == 0 and "build_docs の検査は飛ばした" in r.stderr, r.stderr
    assert "feat/x" in sh("git", "ls-remote", "origin", cwd=repo).stdout


def test_safe_push_は汎用版でも案件でもない場所では_push_しない(repo):
    """作業の場所に cd し忘れて、別のリポジトリから送るのを止める。"""
    (repo / "bin/build_docs.py").unlink()
    commit(repo, "docs/a.md", "ふつうの文\n")
    r = push(repo, "-q", "origin", "HEAD")
    assert r.returncode == 1 and "汎用版でも案件でもない" in r.stderr, r.stderr
    assert "feat/x" not in sh("git", "ls-remote", "origin", cwd=repo).stdout


def test_safe_push_は下のフォルダから回しても生成物の検査を飛ばさない(repo):
    commit(repo, "bin/build_docs.py", "import sys\nsys.exit(1)\n")
    commit(repo, "docs/a.md", "ふつうの文\n")
    r = sh("bash", str(SCRIPTS / "safe-push.sh"), "-q", "origin", "HEAD", cwd=repo / "docs")
    assert r.returncode == 1 and "build_docs が古い" in r.stderr, r.stderr


# ---------------------------------------------------------------- 一覧への載せ忘れ（push の前に、印 listing の付いた速いテストだけを回す）
def fake_uv(tmp_path, code: int, wait: int = 0) -> dict:
    """uv の代わり。受け取った引数を calls に残し、pytest のときだけ code で終わる。"""
    write(tmp_path, "bin-stub/uv", f'#!/bin/sh\necho "$*" >> "{tmp_path}/calls"\ncase "$*" in *pytest*) sleep {wait}; echo "FAILED test_x"; exit {code};; esac\n')
    (tmp_path / "bin-stub/uv").chmod(0o755)
    return {"PATH": f"{tmp_path}/bin-stub:{os.environ['PATH']}"}


def pytest_calls(tmp_path) -> list[str]:
    return [ln for ln in (tmp_path / "calls").read_text(encoding="utf-8").splitlines() if "pytest" in ln]


MARKED = "import pytest\n\n\n@pytest.mark.listing\ndef test_a():\n    pass\n"


def test_check_before_push_は印の付いたテストのファイルだけを回し_落ちたら止める(repo, tmp_path):
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    r = push(repo, "-q", "origin", "HEAD", env=fake_uv(tmp_path, 1))
    assert r.returncode == 1 and "一覧への載せ忘れ" in r.stderr and "FAILED test_x" in r.stderr, r.stderr
    assert "feat/x" not in sh("git", "ls-remote", "origin", cwd=repo).stdout
    (call,) = pytest_calls(tmp_path)
    assert "-m listing" in call and "tests/tools/test_marked.py" in call and "test_alpha.py" not in call


def test_check_before_push_は_payload_に変更が無ければ一覧の検査を飛ばす(repo, tmp_path):
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    sh("git", "push", "-q", "origin", "HEAD:main", cwd=repo, check=True)
    commit(repo, "docs/a.md", "ふつうの文\n")
    r = sh("bash", str(SCRIPTS / "check-before-push.sh"), cwd=repo, env=fake_uv(tmp_path, 1))
    assert r.returncode == 0, r.stderr
    assert pytest_calls(tmp_path) == []


def test_check_before_push_は一覧の検査が目安の秒を超えたら知らせるが止めない(repo, tmp_path):
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    env = fake_uv(tmp_path, 0)
    r = sh("bash", str(SCRIPTS / "check-before-push.sh"), cwd=repo, env={**env, "HARNESS_LISTING_SECONDS": "-1"})
    assert r.returncode == 0 and "目安の -1 秒を超えた" in r.stderr, r.stderr
    assert "超えた" not in sh("bash", str(SCRIPTS / "check-before-push.sh"), cwd=repo, env=env).stderr


KEEP = ("test_render_labels.py", "test_deliverable_spec.py", "test_id_shapes_methods.py")   # 下で確かめる 3 つの載せ忘れを見るテスト


def test_一覧の検査は_本物の載せ忘れで止まり_載せ忘れが無ければ通る(tmp_path):
    """今の汎用版の写しで、載せ忘れを 3 つ作る。ほかの印のテストは CI の全件が元の場所で回すので、写しでは印を外して回さない。"""
    work = tmp_path / "work"
    for rel in sh("git", "ls-files", "-z", cwd=ROOT, check=True).stdout.split("\0"):
        if rel and (ROOT / rel).is_file():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, work / rel)
    for d in ("payload/tests/tools", "tests/harness"):
        for t in (work / d).glob("test_*.py"):
            text = t.read_text(encoding="utf-8")
            if t.name not in KEEP and "pytest.mark.listing" in text:
                t.write_text(text.replace("pytest.mark.listing", "pytest.mark.filterwarnings"), encoding="utf-8")
    sh("git", "init", "-q", "-b", "main", cwd=work, check=True)
    sh("git", "add", "-A", "-f", cwd=work, check=True)
    sh("git", "commit", "-q", "-m", "base", cwd=work, check=True)

    def check():
        r = sh("bash", str(SCRIPTS / "check-before-push.sh"), cwd=work, env={"HARNESS_BASE": "HEAD~1", "VIRTUAL_ENV": ""})
        return r.returncode, r.stderr
    commit(work, "payload/tools/memo.txt", "一覧に関わらない変更\n")
    code, err = check()
    assert code == 0 and "一覧への載せ忘れは無い" in err, err
    schema = next(p for p in sorted((work / "payload/.claude/skills").glob("*/references/schemas.md")) if "```yaml\nitems:\n" in p.read_text(encoding="utf-8"))
    text = schema.read_text(encoding="utf-8").replace("```yaml\nitems:\n", "```yaml\nitems:\n  - {id: X-001, forgotten_label: 載せ忘れ}\n", 1)
    commit(work, schema.relative_to(work).as_posix(), text)
    shapes = work / "payload/tools/id_shapes.py"
    commit(work, shapes.relative_to(work).as_posix(), shapes.read_text(encoding="utf-8") + '\nNEW_RE = re.compile(r"[A-Z]{2}-[0-9]{2}")\n')
    # 定義は commit しない（templates の下を commit すると、数分かかる blank_templates --check まで回る。テストは作業中のファイルを読む）
    defs = work / "payload/templates/standards/deliverable-definitions.yaml"
    body, n = re.subn(r"(?m)^    short_purpose: .*\n", "", defs.read_text(encoding="utf-8"), count=1)
    assert n == 1
    defs.write_text(body, encoding="utf-8")
    code, err = check()
    assert code == 1 and "一覧への載せ忘れ" in err, err
    for word in ("forgotten_label", "deliverable-definitions.yaml", "short_purpose", "NOT_IN_METHOD"):
        assert word in err, err


MARKED_ROOT = "tests/harness/test_marked_root.py"


def check(repo, env):
    return sh("bash", str(SCRIPTS / "check-before-push.sh"), cwd=repo, env=env)


def test_check_before_push_は_tests_harness_の印の付いたテストも回し_落ちたら止める(repo, tmp_path):
    commit(repo, MARKED_ROOT, MARKED)
    r = check(repo, fake_uv(tmp_path, 1))
    assert r.returncode == 1 and "一覧への載せ忘れ" in r.stderr, r.stderr
    (call,) = pytest_calls(tmp_path)   # payload は変えていないので、根だけ
    assert "-m listing" in call and MARKED_ROOT in call and "test_root.py" not in call


def test_check_before_push_は_payload_を変えると_payload_と根の両方を回す(repo, tmp_path):
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    commit(repo, MARKED_ROOT, MARKED)
    r = check(repo, fake_uv(tmp_path, 0))
    assert r.returncode == 0, r.stderr
    first, second = pytest_calls(tmp_path)
    assert "tests/tools/test_marked.py" in first and MARKED_ROOT in second


def test_check_before_push_は_payload_を変えたのに印の付いたテストが_1_つも無ければ落とす(repo, tmp_path):
    """印の名前を変える・探し方が壊れると、何も回さずに通ってしまう。"""
    commit(repo, "payload/tools/alpha.py", "X = 2\n")
    r = check(repo, fake_uv(tmp_path, 0))
    assert r.returncode == 1 and "印 listing の付いたテストが 1 つも無い" in r.stderr, r.stderr


def test_check_before_push_は時間切れの一覧のテストを打ち切って止める(repo, tmp_path):
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    r = check(repo, {**fake_uv(tmp_path, 0, wait=5), "HARNESS_LISTING_TIMEOUT": "1"})
    assert r.returncode == 1 and "一覧への載せ忘れがある（か、一覧のテストを回せなかった）" in r.stderr, r.stderr
    assert 'HARNESS_LISTING_TIMEOUT:-300' in (SCRIPTS / "check-before-push.sh").read_text(encoding="utf-8")


def slow_uv(tmp_path, word: str) -> dict:
    """uv の代わり。word を含む呼び出しだけが 60 秒かかる。自分・孫・止める合図を聞かない孫の番号を pids に残す。"""
    write(tmp_path, "bin-stub/uv", f"""#!/bin/sh
echo "$*" >> "{tmp_path}/calls"
case "$*" in *{word}*)
  sleep 60 & a=$!
  (trap '' TERM INT; exec sleep 60) & b=$!
  echo "$$ $a $b" > "{tmp_path}/pids.new"; mv "{tmp_path}/pids.new" "{tmp_path}/pids"
  wait;;
esac
""")
    (tmp_path / "bin-stub/uv").chmod(0o755)
    return {"PATH": f"{tmp_path}/bin-stub:{os.environ['PATH']}"}


def running(pid: int) -> bool:
    try:   # 終わって片付けを待っているだけの物（Z）は数えない
        return pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def left_after(tmp_path, seconds: float = 15) -> list[int]:
    """seconds 待っても残っている処理。確かめた後に止める。止めようとして相手がもういない物は、残っていなかったと数える。"""
    pids, end = [int(x) for x in (tmp_path / "pids").read_text().split()], time.monotonic() + seconds
    while time.monotonic() < end and any(map(running, pids)):
        time.sleep(0.05)
    left = []
    for p in [p for p in pids if running(p)]:
        try:
            os.kill(p, signal.SIGKILL)
        except ProcessLookupError:   # 混んだ機械では、待ち時間を超えた片付けがここで終わる
            continue
        left.append(p)
    return left


STAGES = {"build_docs": "bin/build_docs.py", "pytest": "payload/tests/tools/test_marked.py", "blank_templates": "payload/tools/blank_templates.py",
          "methods": "payload/tools/methods.py"}   # 検査の段（uv の引数の語）→ その段を回させるファイル


@pytest.mark.skipif(not pathlib.Path("/proc/self/stat").exists(), reason="残った処理を /proc で数える")
@pytest.mark.parametrize("script", ["check-before-push.sh", "safe-push.sh"])
@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
@pytest.mark.parametrize("stage", STAGES)
def test_検査を途中で止めると_0_以外で終わり_次の段へ進まず_処理を残さない(repo, tmp_path, script, sig, stage):
    """途中で止めたつもりの push が出ない。SIGINT は端末の Ctrl+C と同じく、台本の組の全体へ送る。SIGTERM は台本だけに届く。"""
    for word, rel in STAGES.items():
        if word != "build_docs":
            commit(repo, rel, MARKED if word == "pytest" else "\n")
    p = subprocess.Popen(["bash", str(SCRIPTS / script), *(["-q", "origin", "HEAD"] if script == "safe-push.sh" else [])], cwd=repo,
                         env={**os.environ, **slow_uv(tmp_path, stage)}, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         text=True, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    end = time.monotonic() + 20
    while not (tmp_path / "pids").exists():
        assert time.monotonic() < end and p.poll() is None, "止める段まで進まなかった"
        time.sleep(0.05)
    calls = (tmp_path / "calls").read_text(encoding="utf-8")
    os.killpg(p.pid, sig) if sig == signal.SIGINT else os.kill(p.pid, sig)
    try:
        err, late = p.communicate(timeout=20)[1], False
    except subprocess.TimeoutExpired:
        err, late = "", True
    left = left_after(tmp_path)
    p.kill()
    p.wait()
    assert not late and left == [], f"止まらない: 台本 {late}・残った処理 {left}"
    assert p.returncode in (128 + sig, -sig), (p.returncode, err)
    assert (tmp_path / "calls").read_text(encoding="utf-8") == calls, "止めた後の段へ進んだ"
    assert "途中で止めた" in err and "検査は通った" not in err, err
    assert "feat/x" not in sh("git", "ls-remote", "origin", cwd=repo).stdout


def slow_git(tmp_path) -> dict:
    """git の代わり。fetch だけが 60 秒かかる（自分・孫・止める合図を聞かない孫）。ほかは本物へ渡す。uv は何もせず合格する。"""
    env = slow_uv(tmp_path, "__none__")
    write(tmp_path, "bin-stub/git", f"""#!/bin/sh
case " $* " in *" fetch "*)
  sleep 60 & a=$!
  (trap '' TERM INT; exec sleep 60) & b=$!
  echo "$$ $a $b" > "{tmp_path}/pids.new"; mv "{tmp_path}/pids.new" "{tmp_path}/pids"
  wait;;
esac
exec {shutil.which("git")} "$@"
""")
    (tmp_path / "bin-stub/git").chmod(0o755)
    return env


@pytest.mark.skipif(not pathlib.Path("/proc/self/stat").exists(), reason="残った処理を /proc で数える")
@pytest.mark.parametrize("script", ["check-before-push.sh", "safe-push.sh"])
@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_始めの_fetch_の途中で止めても_すぐに終わり_処理を残さない(repo, tmp_path, script, sig):
    p = subprocess.Popen(["bash", str(SCRIPTS / script), *(["-q", "origin", "HEAD"] if script == "safe-push.sh" else [])], cwd=repo,
                         env={**os.environ, **slow_git(tmp_path)}, start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, text=True, preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    end = time.monotonic() + 20
    while not (tmp_path / "pids").exists():
        assert time.monotonic() < end and p.poll() is None, "fetch まで進まなかった"
        time.sleep(0.05)
    os.killpg(p.pid, sig) if sig == signal.SIGINT else os.kill(p.pid, sig)
    try:
        err, late = p.communicate(timeout=20)[1], False
    except subprocess.TimeoutExpired:
        err, late = "", True
    left = left_after(tmp_path)
    p.kill()
    p.wait()
    assert not late and left == [], f"止まらない: 台本 {late}・残った処理 {left}"
    assert p.returncode in (128 + sig, -sig), (p.returncode, err)
    assert "途中で止めた" in err and "検査は通った" not in err, err
    assert not (tmp_path / "calls").exists(), "止めた後の段へ進んだ"
    assert "feat/x" not in sh("git", "ls-remote", "origin", cwd=repo).stdout


@pytest.mark.skipif(not pathlib.Path("/proc/self/stat").exists(), reason="残った処理を /proc で数える")
def test_始めの_fetch_が返らなければ_打ち切って手元の基準で検査を続ける(repo, tmp_path):
    started = time.monotonic()
    r = check(repo, {**slow_git(tmp_path), "HARNESS_FETCH_TIMEOUT": "1"})
    assert time.monotonic() - started < 40 and left_after(tmp_path) == []
    assert r.returncode == 0 and "fetch できなかった" in r.stderr, r.stderr


@pytest.mark.skipif(not pathlib.Path("/proc/self/stat").exists(), reason="残った処理を /proc で数える")
def test_一覧の検査が時間切れになると_push_せず_処理を残さない(repo, tmp_path):
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    r = push(repo, "-q", "origin", "HEAD", env={**slow_uv(tmp_path, "pytest"), "HARNESS_LISTING_TIMEOUT": "1"})
    assert left_after(tmp_path) == []
    assert r.returncode == 1 and "一覧への載せ忘れがある（か、一覧のテストを回せなかった）" in r.stderr, r.stderr
    assert "feat/x" not in sh("git", "ls-remote", "origin", cwd=repo).stdout


def test_check_before_push_は一覧の検査を_雛形の作り直しの確かめより先に回す(repo, tmp_path):
    """blank_templates --check は数分かかる。後に置くと、載せ忘れが分かるまで約 4 分待つ。"""
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    commit(repo, "payload/tools/blank_templates.py", "\n")
    check(repo, fake_uv(tmp_path, 0))
    calls = (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    at = lambda word: next(i for i, c in enumerate(calls) if word in c)   # noqa: E731
    assert at("-m listing") < at("blank_templates.py --check"), calls


def test_check_before_push_は_commit_していない変更を知らせるが止めない(repo, tmp_path):
    """テストは作業中のファイルを読む。直しを commit し忘れると、送る中身が落ちるのに検査は通る。"""
    commit(repo, "payload/tests/tools/test_marked.py", MARKED)
    env = fake_uv(tmp_path, 0)
    assert "commit していない" not in check(repo, env).stderr
    write(repo, "payload/tools/alpha.py", "X = 3\n")
    r = check(repo, env)
    assert r.returncode == 0 and "commit していない変更がある" in r.stderr and "payload/tools/alpha.py" in r.stderr, r.stderr


def test_harness_dev_は_push_の前の一覧の検査と_CI_の見張りの使い分けを書く():
    text = (DEV / "SKILL.md").read_text(encoding="utf-8")
    line = next((ln for ln in text.splitlines() if "bin/ci_quick.py" in ln), "")
    assert "印 listing" in line and "tests/harness" in line, line


def test_check_before_push_は_push_を打たない():
    code = [ln for ln in (SCRIPTS / "check-before-push.sh").read_text(encoding="utf-8").splitlines()
            if not ln.lstrip().startswith("#")]
    assert not any(re.search(r"\bgit\s+push\b", ln) for ln in code)


def test_changed_tests_は当たるテストが無くても_0_で終わり_そう知らせる(repo):
    write(repo, "docs/readme.md", "x\n")
    r = sh("bash", str(SCRIPTS / "changed-tests.sh"), cwd=repo)
    assert r.returncode == 0 and r.stdout.strip() == "" and "無い" in r.stderr


def test_changed_tests_は変えた_bin_の道具を読むテストを出す(repo):
    write(repo, "bin/gamma.py", "Z = 1\n")
    write(repo, "tests/harness/test_gamma.py", "import gamma\n")
    sh("git", "add", "-A", cwd=repo, check=True)
    sh("git", "commit", "-q", "-m", "gamma", cwd=repo, check=True)
    sh("git", "push", "-q", "origin", "HEAD:main", cwd=repo, check=True)
    sh("git", "fetch", "-q", "origin", cwd=repo, check=True)
    write(repo, "bin/gamma.py", "Z = 2\n")
    assert changed_tests(repo) == ["tests/harness/test_gamma.py"]


def test_heavy_は根の_pytest_の全件を速い列に入れない(repo):
    write(repo, "harness.yaml", "version: 0.0.0\n")
    heavy(repo, "pytest", "--version")
    heavy(repo, "pytest", "--version", "tests/harness/test_root.py")
    lines = (repo.parent / "locks/timing.tsv").read_text(encoding="utf-8").splitlines()
    last = [ln.split("\t")[-1] for ln in lines[-2:]]   # 置き場のパスに試しの名前が入るので、最後の欄だけ見る
    assert not last[0].startswith("速い列") and last[1].startswith("速い列")


def test_根の_CLAUDE_md_は_harness_dev_と食い違わない():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert ".claude/skills/harness-dev" in text
    assert "4. 版を上げる" not in text   # 版は区切りで統括が版を出す PR で上げる（harness-dev 6 章）


# 改版履歴の断片の流れ（docs/changes/README.md・根の CLAUDE.md 手順 4）より前の文。担当が読む Skill・決まりに残ると、
# 次の PR がまた改版履歴と版を触って release.py check で落ちる
OLD_FLOW = ("未リリースの変更", "マージの直前に統括が番号", "版はマージの直前に", "版の節へ移す")
# 汎用版を直す担当と統括が読むもの（payload の下は案件の文書の改版履歴の話なので見ない）
ROOT_GUIDES = sorted([*(ROOT / ".claude/skills").glob("*/SKILL.md"), *(ROOT / ".claude/skills").glob("*/references/*.md"),
                      *(ROOT / ".claude/rules").glob("*.md"), *(ROOT / ".claude/agents").glob("*.md")])


@pytest.mark.parametrize("path", ROOT_GUIDES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_汎用版を直す_Skill_と決まりに_断片より前の流れの文が無い(path):
    text = path.read_text(encoding="utf-8")
    assert not [w for w in OLD_FLOW if w in text], path.relative_to(ROOT)


@pytest.mark.parametrize("rel", [".claude/skills/harness-dev/SKILL.md", ".claude/rules/root-lead.md"])
def test_版と改版履歴の決めは_断片の置き場と書き方を指す(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert "docs/changes/" in text and "docs/changes/README.md" in text, rel


def test_heavy_は並びの置き場の指定が無いと知らせる(repo, tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "HARNESS_LOCK_DIR"}
    env["XDG_STATE_HOME"] = str(tmp_path / "state")
    r = subprocess.run(["bash", str(SCRIPTS / "heavy.sh"), "true"], cwd=repo, env={**env, "HEAVY_FAST": "1"},
                       capture_output=True, text=True)
    assert r.returncode == 0 and "HARNESS_LOCK_DIR" in r.stderr
    assert "HARNESS_LOCK_DIR" not in heavy(repo, "true").stderr


def test_heavy_は並びの置き場が作業場所の中なら止める(repo):
    for inner in (repo / "out/lock", repo / ".git/harness-dev"):
        r = sh("bash", str(SCRIPTS / "heavy.sh"), "true", cwd=repo,
               env={"HARNESS_LOCK_DIR": str(inner), "HEAVY_FAST": "1"})
        assert r.returncode == 4 and "作業場所の中" in r.stderr
    assert heavy(repo, "true", env={"HEAVY_FAST": "1"}).returncode == 0   # 外の置き場は通す


# ---- 守りの hook（guard.py）: heavy.sh を通さない重い処理と、/tmp への書き込み・読み出しを止める ----
GUARD = SCRIPTS / "guard.py"


def guard(tool: str, tool_input: dict, tmp_path, env=None, agent="agent-x", args=()):
    import json
    data = {"tool_name": tool, "tool_input": tool_input, "cwd": str(tmp_path)}
    if agent:
        data |= {"agent_id": agent, "agent_type": "harness-worker"}
    payload = json.dumps(data)
    e = {k: v for k, v in os.environ.items() if k != "HARNESS_SCRATCH_DIR"}
    return subprocess.run(["python3", str(GUARD), *args], input=payload, capture_output=True, text=True,
                          cwd=tmp_path, env={**e, **(env or {})})


@pytest.mark.parametrize("command", [
    "uv run python bin/build_docs.py --check",
    "cd payload && uv run pytest -q tests/tools/test_x.py",
    "HEAVY_FAST=1 timeout 60 uv run --with pytest-xdist pytest -q -n 2 tests/a.py",
    "uv --project payload run python payload/tools/blank_templates.py --check",
    "soffice --headless --convert-to pdf a.pptx",
    "python3 -m pytest -q tests/a.py",
])
def test_guard_は_heavy_sh_を通さない重い処理を止める(command, tmp_path):
    r = guard("Bash", {"command": command}, tmp_path)
    assert r.returncode == 2 and "heavy.sh" in r.stderr, (command, r.returncode, r.stderr)


@pytest.mark.parametrize("command", [
    "bash .claude/skills/harness-dev/scripts/heavy.sh uv run pytest -q tests/a.py 2>&1 | tail -3",
    "cd payload && HEAVY_FAST=1 bash ../.claude/skills/harness-dev/scripts/heavy.sh uv run python bin/build_docs.py --check",
    "timeout 590 bash .claude/skills/harness-dev/scripts/heavy.sh uv run pytest -q tests/a.py",
    "grep -n pytest pyproject.toml; cat bin/build_docs.py",
    "git status && git log --oneline -3",
    "mktemp -d -p out/scratch",
    "TMPDIR=out/scratch mktemp -d",
    'git diff origin/main... | grep -nE "/' + 'home/|/' + 'tmp/|@' + 'gmail"',
    "d=$(mktemp -d -p \"$HARNESS_SCRATCH_DIR\") && echo ok > \"$d/a.txt\"",
])
def test_guard_は_heavy_sh_を通した処理と軽い処理を通す(command, tmp_path):
    r = guard("Bash", {"command": command}, tmp_path)
    assert r.returncode == 0, (command, r.stderr)


@pytest.mark.parametrize("tool,tool_input", [
    ("Bash", {"command": "mktemp -d"}),
    ("Bash", {"command": "echo x > " + "/" + "tmp/a.txt"}),
    ("Bash", {"command": "cp out/a.png " + "/" + "tmp/x/"}),
    ("Bash", {"command": "d=$(mktemp -d) && echo ok > $d/a.txt"}),
    ("Bash", {"command": "grep -n x " + "/" + "tmp/a.txt"}),
    ("Bash", {"command": "cat --x=" + "/" + "tmp/r"}),
    ("Read", {"file_path": "/" + "tmp/tmp.abc/pg1.png"}),
    ("Write", {"file_path": "/" + "tmp/a.md", "content": "x"}),
    ("Edit", {"file_path": "/" + "tmp/a.md", "old_string": "x", "new_string": "y"}),
])
def test_guard_は一時の置き場の外の_tmp_を止め_置き場を知らせる(tool, tool_input, tmp_path):
    r = guard(tool, tool_input, tmp_path, env={"HARNESS_SCRATCH_DIR": str(tmp_path / "scratch")})
    assert r.returncode == 2 and str(tmp_path / "scratch") in r.stderr, (tool, tool_input, r.stderr)


def test_guard_は裏で回した処理の出力の読み出しを通す(tmp_path):
    out = "/" + "tmp/claude-1000/-home-x/abc/tasks/b1.output"
    assert guard("Read", {"file_path": out}, tmp_path).returncode == 0
    assert guard("Bash", {"command": f"tail -5 {out}"}, tmp_path).returncode == 0


def test_guard_は置き場の指定が無ければ作業場所の_out_scratch_を知らせる(tmp_path):
    r = guard("Bash", {"command": "mktemp -d"}, tmp_path)
    assert r.returncode == 2 and "out/scratch" in r.stderr


def test_guard_は設定の_hook_では統括の会話を止めず_Skill_の_hook_では止める(tmp_path):
    lead = guard("Bash", {"command": "mktemp -d"}, tmp_path, agent=None)
    assert lead.returncode == 0, lead.stderr
    skill = guard("Bash", {"command": "mktemp -d"}, tmp_path, agent=None, args=("--all",))
    assert skill.returncode == 2


def test_設定の_hook_が担当の呼び出しに守りを掛ける():
    import json
    hooks = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    matchers = {h["matcher"] for h in hooks}
    assert "Bash" in matchers and any("Read" in m and "Write" in m for m in matchers), matchers
    commands = [x["command"] for h in hooks for x in h["hooks"]]
    assert all("scripts/guard.py" in c and "--all" not in c for c in commands), commands


def test_harness_dev_は守りの_hook_を持つ():
    hooks = front(DEV / "SKILL.md").get("hooks", {}).get("PreToolUse", [])
    matchers = {h.get("matcher", "") for h in hooks}
    assert any("Bash" in m for m in matchers) and any("Read" in m and "Write" in m for m in matchers), matchers
    commands = [x.get("command", "") for h in hooks for x in h.get("hooks", [])]
    assert commands and all("scripts/guard.py" in c and "--all" in c for c in commands), commands


def test_汎用版を直す担当の定義は_harness_dev_を前もって読む():
    path = ROOT / ".claude/agents/harness-worker.md"
    meta = front(path)
    assert meta.get("name") == "harness-worker"
    assert 1 <= len(meta.get("description", "")) <= 1024
    skills = meta.get("skills") or []
    assert "harness-dev" in skills, skills
    for name in skills:
        sk = ROOT / ".claude/skills" / name / "SKILL.md"
        assert sk.is_file(), name
        # 前もって読ませる Skill は、モデルが呼べない設定（disable-model-invocation）にしない
        assert not front(sk).get("disable-model-invocation"), name


@pytest.mark.skipif(not pathlib.Path("/proc/self/stat").exists(), reason="残った処理を /proc で数える")
def test_残りの数えは_止める瞬間に自分で終わった処理を数えない(tmp_path, monkeypatch):
    """混んだ機械では片付けが待ち時間を超え、止めようとした瞬間に終わることがある。残っていなかったと数える。"""
    (tmp_path / "pids").write_text("999999\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "running", lambda p: True)

    def gone(pid, sig):
        raise ProcessLookupError(pid)
    monkeypatch.setattr(os, "kill", gone)
    assert left_after(tmp_path, seconds=0.1) == []


@pytest.mark.skipif(not pathlib.Path("/proc/self/stat").exists(), reason="残った処理を /proc で数える")
def test_残りの数えは_本当に残る処理を返して止める(tmp_path):
    p = subprocess.Popen(["sleep", "60"])
    (tmp_path / "pids").write_text(f"{p.pid}\n", encoding="utf-8")
    assert left_after(tmp_path, seconds=0.2) == [p.pid]
    assert p.wait(timeout=10) == -signal.SIGKILL
