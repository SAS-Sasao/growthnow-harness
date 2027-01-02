"""走らせる側（結果の読み取り・赤の確かめ・確定のコミットの上での見直し・部品ごとの組・終わりの守り）の試験。仕様は specs/stack_run.yaml。

汎用版が名前を知らない、作り物の小さな言語で見る。本物の技術での通しは、汎用版の試験（tests/harness/test_stack_run_real.py）が見る。
定義の無い案件の動きが変わらないことは、今ある試験（test_red_check・test_web_tests・test_u3_scope など）が見る。"""
from __future__ import annotations

import collections
import importlib
import itertools
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import time

import pytest
import red_check as RC
import source_yaml as yaml
import test_lock as TL
from own_tools import own
from test_stack_guards import DEF, RED, define, git, put
from test_stack_guards import stop as guard_stop

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = yaml.safe_load((HERE / "specs/stack_run.yaml").read_text(encoding="utf-8"))
LOCKS = "docs/00-project/test-locks"
PART = {
    "id": "api", "stack": ["TS-01"], "roots": ["apps/api"],
    "files": {"source": ["apps/api/**/*.zz"], "test": ["apps/api/**/*_spec.zz"], "internal": ["apps/api/**/*_detail.zz"],
              "generated": [{"glob": "apps/api/gen/**", "from": ["specs/a.yaml"], "command": "script/gn/api/generate"}]},
    "entry": {"setup": "script/gn/api/setup", "build": "script/gn/api/build", "test": "script/gn/api/test", "lint": "script/gn/api/lint"},
    "results": {"unit": "junit-xml"}, "red": {"skeleton": True, "marker": "GN_NOT_IMPLEMENTED"},
    "env": {"tools": [{"name": "zz", "version": "1"}]}, "dependency_commands": ["zz get"],
    "absent": {"start": "外から呼ばない", "screens": "画面が無い"},
}
SETUP = "#!/bin/sh\nprintf 'zz\\t1\\n' > \"$1/versions.txt\"\n"
# 作り物の言語の入口。試験の 1 行は「"番号" 関数 期待値」、実装の 1 行は「関数=値」。NO は未実装の印、! で終われば、残りの試験を道連れに止まる
TEST = f"""#!{sys.executable}
import html, pathlib, sys
out, want = pathlib.Path(sys.argv[1]), sys.argv[2:]
have, rows, bad = {{}}, [], 0
files = sorted(pathlib.Path("apps/@").rglob("*.zz"))
for p in files:
    if not p.name.endswith(("_spec.zz", "_detail.zz")):
        have |= dict(x.split("=", 1) for x in p.read_text().split() if "=" in x)
for p in files:
    if p.name.endswith(("_spec.zz", "_detail.zz")):
        for line in p.read_text().splitlines():
            if line.startswith("!"):
                sys.exit("組み立てられない: " + line)
            name, call, value = line.replace('"', '').split()
            if want and name not in want:
                continue
            got, mark = have.get(call, "無い関数 " + call), ""
            if value == "skip":
                mark = "<skipped/>"
            elif got.startswith("NO"):
                mark = "<failure message='GN_NOT_IMPLEMENTED'/>"
            elif got != value:
                mark = "<failure message='%s'/>" % html.escape(got + " != " + value)
            bad += "failure" in mark
            rows.append("<testcase name='%s %s'>%s</testcase>" % (name, call, mark))
            if got == "NO!":
                break
        else:
            continue
        break
(out / "r.xml").write_text("<testsuite>" + "".join(rows) + "</testsuite>")
sys.exit(1 if bad else 0)
"""
OK = "#!/bin/sh\nexit 0\n"


def entries(part: str = "api") -> dict:
    return {**{f"script/gn/{part}/{x}": OK for x in ("build", "lint", "generate")}, f"script/gn/{part}/setup": SETUP, f"script/gn/{part}/test": TEST.replace("apps/@", f"apps/{part}")}


def part(name: str = "api", **more) -> dict:
    return {**json.loads(json.dumps(PART).replace("apps/api", f"apps/{name}").replace("gn/api", f"gn/{name}")), "id": name, **more}


def project(root: pathlib.Path, files: dict, *parts: dict) -> pathlib.Path:
    parts = parts or (part(),)
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    put(root, {".gitignore": ".claude/state/\nmade/\n", "specs/a.yaml": "a: 1\n"})
    for p in parts:
        put(root, entries(p["id"]))
    put(root, files)
    define(root, {"schema": 1, "components": list(parts)})
    return root


def commit(root, title, files=None, body="") -> str:
    put(root, files or {})
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", title + (f"\n\n{body}" if body else ""))
    return git(root, "rev-parse", "HEAD")


def lock(root, feature: str) -> None:
    TL.lock(root, feature)


def tool(root, *args, env=None):
    return subprocess.run([sys.executable, str(own() / "tools/stacks/parts.py"), "--root", str(root), *args], capture_output=True, text=True,
                          env={**{k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}, **(env or {})})


def writer(row: dict) -> str:
    """決めた物を、渡されたフォルダに書く入口。"""
    files = row.get("raw")
    if files is None:
        stamp = f" timestamp='@{row['stamp']}@'" if "stamp" in row else ""
        files = {k: f"<testsuite{stamp}>{v}</testsuite>" for k, v in (row.get("files") or {"r.xml": row["cases"]}).items()}
    return f"""#!{sys.executable}
import datetime, os, pathlib, re, sys, time
now = datetime.datetime.now(datetime.timezone.utc)
time.sleep({row.get('sleep', 0)})
for name, text in {files!r}.items():
    p = pathlib.Path(sys.argv[1]) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(re.sub("@(\\\\d+)@", lambda m: (now - datetime.timedelta(seconds=int(m[1]))).isoformat(), text), encoding="utf-8")
    if {row.get('age', 0)}:
        os.utime(p, (time.time() - {row.get('age', 0)},) * 2)
sys.exit({row.get('code', 0)})
"""




def zz(text: str) -> str:
    """試験の行の番号を引用符で囲む（題の形にする）。"""
    return re.sub(r"^(\S+)(?= \S+ \S+$)", r'"\1"', text, flags=re.M)


SPECS = {"apps/api/f1/a_spec.zz": zz("UT-001 a 1\nUT-002 b 2\n"), "apps/api/f1/a.zz": "a=1\nb=2\n"}


@pytest.fixture(autouse=True)
def alone(monkeypatch):
    """この過程の中で呼ぶ分も、そこから起こす道具（@environment）も、隣の試験を無人の作業と見ない（own_tools.py）。別の過程で打つ分は、own() の写しを打つ。"""
    launch = importlib.import_module("stacks.launch")
    monkeypatch.setattr(launch, "working", lambda root: None)
    monkeypatch.setattr(launch, "HOME", own())


@pytest.fixture(scope="module")
def ready(tmp_path_factory):
    """UT-001 と UT-002 を確定した案件（入口だけを試験ごとに替える）。"""
    root = project(tmp_path_factory.mktemp("ready"), SPECS)
    lock(root, "f1")
    return root


# ---------------------------------------------------------------- 結果の照らし
@pytest.mark.parametrize("row", SPEC["results"]["rows"], ids=lambda r: r["id"])
def test_結果の中身を確定したUTと照らす(row, ready):
    from stacks import guards, results
    put(ready, {"script/gn/api/test": writer(row)})
    found, told = results.check(ready, guards.load(ready), "api", row.get("limit"))
    assert [p.code for p in found] == row["want"], found
    assert row.get("told", "") in " ".join([*told, *(p.message for p in found)])


def test_入口が無い_動かせないときも_止まる側に倒す(tmp_path):
    from stacks import guards, results
    root = project(tmp_path, SPECS)
    lock(root, "f1")
    (root / "script/gn/api/test").chmod(0o644)
    (found,) = results.check(root, guards.load(root), "api")[0]
    assert found.code == "R0" and "実行の印" in found.message and "部品 api" in found.where
    for text in (TEST.replace("\n", "\r\n"), "exit 0\n"):                       # 改行が CRLF・1 行目が無い
        put(root, {"script/gn/api/test": text})
        (found,) = results.check(root, guards.load(root), "api")[0]
        assert found.code == "R0" and "1 行目" in found.message, found


@pytest.mark.parametrize("wait, limit, code", [("", 20, []), ("sleep 50\n", 1, ["R0"])], ids=["終わった後", "時間切れの後"])
def test_入口が起こした孫は_組ごと止める(tmp_path, wait, limit, code):
    """残った孫が DB や番号をつかみ続けると、次の部品が古いアプリに当たる。"""
    from stacks import guards, results
    root = project(tmp_path, {**SPECS, "made/pid": ""})
    lock(root, "f1")
    put(root, {"script/gn/api/test": "#!/bin/sh\nsh -c 'sleep 60' &\necho $! > made/pid\n" + wait +
               "cat > \"$1/r.xml\" <<'X'\n<testsuite><testcase name='UT-001'/><testcase name='UT-002'/></testsuite>\nX\n"})
    assert [p.code for p in results.check(root, guards.load(root), "api", limit)[0]] == code
    state = pathlib.Path(f"/proc/{(root / 'made/pid').read_text().strip()}/stat")
    time.sleep(0.2)
    try:
        left = state.read_text().rpartition(")")[2].split()[0]
    except OSError:                                                # 見る間に消えた物も、残っていない
        left = "Z"
    assert left == "Z"


def test_入口が起こしたままの子がいても_待ち続けない(tmp_path):
    from stacks import guards, results
    root = project(tmp_path, SPECS)
    lock(root, "f1")
    put(root, {"script/gn/api/test": "#!/bin/sh\nsleep 60 &\n" + "cat > \"$1/r.xml\" <<'X'\n<testsuite><testcase name='UT-001'/><testcase name='UT-002'/></testsuite>\nX\n"})
    assert results.check(root, guards.load(root), "api", 20)[0] == []


def test_終わりの守りが読む所は_標準の部品だけで動く():
    """hooks は案件の依存を入れる前にも走る。"""
    p = subprocess.run([sys.executable, "-S", "-c", f"import sys; sys.path.insert(0, {str(ROOT / 'tools')!r}); from stacks import results"], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_入口の出力が大きくても_終わりだけを持つ(tmp_path):
    from stacks import guards, results
    root = project(tmp_path, {"script/gn/api/big": "#!/bin/sh\nhead -c ${1:-40000000} /dev/zero | tr '\\0' a\necho 終わりの行\n"})
    (root / "script/gn/api/big").chmod(0o755)
    c = guards.load(root).parts["api"]
    code, tail = results.enter(root, c, "script/gn/api/big")
    assert code == 0 and tail.endswith("終わりの行") and len(tail) <= results.TAIL
    code, tail = results.enter(root, c, "script/gn/api/big", ["60000000"])            # 上限を超えたら、確かめていないとする
    assert code is None and "多すぎる" in tail


def test_入口に渡す物は_結果の空のフォルダの絶対パスと番号だけ(tmp_path):
    from stacks import guards, results
    root = project(tmp_path, SPECS)
    g = guards.load(root)
    put(root, {"script/gn/api/test": "#!/bin/sh\nls -A \"$1\" | wc -l; env | grep -c \"$1\"; pwd; echo \"$@\"\n"})
    r = results.run(root, g.parts["api"], ["UT-001", "UT-002"])
    lines = r.tail.split("\n")
    assert [x.strip() for x in lines[:3]] == ["0", "0", str(root)] and lines[3].split()[1:] == ["UT-001", "UT-002"]
    assert pathlib.Path(lines[3].split()[0]).is_absolute() and not pathlib.Path(lines[3].split()[0]).exists()


FAKE = """import json, os, pathlib, sys
a = sys.argv[1:]
open(os.environ['LOG'], 'a').write("道具 " + " ".join(a) + chr(10))
print("DB が動いていない")
if code := int(os.environ.get("TOOL_CODE", 0)): sys.exit(code)
if a[0] == "prepare" and os.environ.get("GITHUB_ENV"): open(os.environ["GITHUB_ENV"], "a").write("DB_URL=db-1")
if "--values" in a:
    out = pathlib.Path(a[a.index("--values") + 1])
    assert not out.exists()                                        # 既にあるファイルには書かない約束
    out.write_text(json.dumps({"DB_URL": "db-1"}))
"""


def with_database(tmp_path, monkeypatch):
    """env.services のある部品と、DB をそろえる道具（stacks/environment）の身代わり。接続の値は、戻した物だけが知っている。"""
    from stacks import results
    p = part()
    p["entry"]["db_reset"] = "script/gn/api/db_reset"
    p["env"]["services"] = "docker/api.yaml"
    root = project(tmp_path, {**SPECS, "docker/api.yaml": "services: {}\n", "made/log": "", "script/gn/api/db_reset": "#!/bin/sh\nexit 9\n"}, p)
    put(root, {"script/gn/api/test": "#!/bin/sh\necho \"試験 $DB_URL\" >> '" + str(root / "made/log") + "'\n" + "exec " + sys.executable + " script/gn/api/real.py \"$@\"\n", "script/gn/api/real.py": entries("api")["script/gn/api/test"]})
    tool = tmp_path / "environment.py"
    tool.write_text(FAKE, encoding="utf-8")
    whole = results.launch.run

    def run(root, data, entry, args=(), **more):
        """名前で呼ぶ道具（@environment）だけを身代わりに替える。入口は本物の launch が起こす。"""
        if not entry.startswith("@"):
            return whole(root, data, entry, args, **more)
        assert entry == "@environment"
        p = subprocess.run([sys.executable, str(tool), *map(str, args)], capture_output=True, text=True, env={**os.environ, **(more.get("values") or {})})
        return results.launch.Done(p.returncode, p.stdout, "", "")

    monkeypatch.setattr(results.launch, "run", run)
    log = root / "made/log"
    monkeypatch.setenv("LOG", str(log))

    def lines():
        out = [re.sub(r" --values \S+", " --values 値", x) for x in log.read_text(encoding="utf-8").splitlines()]
        log.write_text("", encoding="utf-8")
        return out

    return root, lines


def test_DB_のある部品は_そろえる道具で戻し_接続の値を試験に渡す(tmp_path, monkeypatch, capfd):
    """手元の設定のつなぐ先（開発用の DB）を、試験の前に消さない。道具の出力は、終わりの守りの返事に混ぜない。"""
    from stacks import guards, parts, results
    root, lines = with_database(tmp_path / "x", monkeypatch)
    monkeypatch.setenv("DB_URL", "開発用")
    lock(root, "f1")
    assert results.check(root, guards.load(root), "api")[0] == []
    back = f"道具 reset --root {root} --component api --values 値"
    assert lines() == [back, "試験 db-1"] and capfd.readouterr().out == ""
    assert parts.main(["--root", str(root), "prepare", "api"]) == 0 and lines() == [f"道具 prepare --root {root} --component api"]
    monkeypatch.setenv("TOOL_CODE", "2")
    (found,) = results.check(root, guards.load(root), "api")[0]
    assert found.code == "R0" and "DB が動いていない" in found.message and lines() == [back]
    assert parts.main(["--root", str(root), "prepare", "api"]) == 1


def test_DB_の無い部品の用意も_道具の版を照らす物に任せる(tmp_path, monkeypatch):
    from stacks import parts
    with_database(tmp_path / "x", monkeypatch)
    root = project(tmp_path / "y", {"made/log": ""})
    monkeypatch.setenv("LOG", str(root / "made/log"))
    assert parts.main(["--root", str(root), "prepare", "--all"]) == 0
    assert (root / "made/log").read_text(encoding="utf-8").splitlines() == [f"道具 prepare --root {root} --component api"]


@pytest.mark.parametrize("fail", [False, True], ids=["そろう", "そろわない"])
def test_赤の見直しは_取り出した写しの側で_DB_を起こして片付ける(tmp_path, monkeypatch, fail):
    """今の案件の DB に、確定の時点の表を作らない。"""
    from stacks import red
    root, lines = with_database(tmp_path / "x", monkeypatch)
    monkeypatch.setenv("GITHUB_ENV", str(tmp_path / "later"))
    put(root, {"apps/api/f1/a.zz": "a=NO\nb=NO\n"})
    sha = commit(root, "test: 確定").strip()
    if fail:
        monkeypatch.setenv("TOOL_CODE", "2")
        with pytest.raises(red.Unchecked, match="DB が動いていない"):
            red.at_commit(root, sha, "api", {1, 2})
    else:
        assert {r["kind"] for r in red.at_commit(root, sha, "api", {1, 2})} == {"未実装"}
    got = lines()
    assert not (tmp_path / "later").exists()                       # 片付けた DB のつなぐ先を、後の段に渡さない
    (there,) = {re.search(r"--root (\S+)", x)[1] for x in got if "試験" not in x}
    assert there != str(root) and not pathlib.Path(there).exists()
    assert [x.replace(there, "写し") for x in got] == ["道具 prepare --root 写し --component api --past", *([] if fail else ["道具 reset --root 写し --component api --past --values 値", "試験 db-1"]), "道具 down --root 写し --component api --past"]


def test_赤の見直しは_試験の前に組み立てる(tmp_path):
    from stacks import red
    root = project(tmp_path, {**SPECS, "apps/api/f1/a.zz": "a=NO\nb=NO\n"})
    put(root, {"script/gn/api/build": "#!/bin/sh\nmkdir -p made && touch made/built\n",
               "script/gn/api/test": "#!/bin/sh\n[ -f made/built ] || exit 9\nexec " + sys.executable + " script/gn/api/real.py \"$@\"\n", "script/gn/api/real.py": entries("api")["script/gn/api/test"]})
    sha = commit(root, "test: 確定").strip()
    assert {r["kind"] for r in red.at_commit(root, sha, "api", {1, 2})} == {"未実装"}
    put(root, {"script/gn/api/build": "#!/bin/sh\necho 組み立てられない\nexit 1\n"})
    with pytest.raises(red.Unchecked, match="build.*組み立てられない"):
        red.at_commit(root, commit(root, "test: 確定").strip(), "api", {1, 2})


def test_まだ試験が無い部品は_まだ無いと言って通し_1件でも確定した後の0件は落とす(tmp_path):
    from stacks import guards, results
    root = project(tmp_path, {})
    good, look = TEST.replace("apps/@", "apps/api"), lambda: results.check(root, guards.load(root), "api")
    for text in (good, "#!/bin/sh\nexit 1\n"):              # 試験が無いと 0 以外で終わる道具でも、始めたばかりの案件を止めない
        put(root, {"script/gn/api/test": text})
        found, told = look()
        assert found == [] and "まだ無い" in told[0]
    for code in (126, 127):                                                                  # 道具が無い・動かせないのは、試験が無いのとは違う
        put(root, {"script/gn/api/test": f"#!/bin/sh\nexit {code}\n"})
        assert [p.code for p in look()[0]] == ["R2"]
    for more in ("apps/api/f1/a.zz", "apps/api/f1/a_detail.zz"):                             # 実装か細部の試験があれば、0 以外は組み立ての失敗かもしれない
        put(root, {more: "a=NO\n" if more.endswith("a.zz") else zz("丸め r 1"), "script/gn/api/test": "#!/bin/sh\necho 組み立てられない; exit 1\n"})
        assert [(p.code, "組み立てられない" in p.message) for p in look()[0]] == [("R2", True)]
        put(root, {more: None})
    put(root, {"apps/api/f1/a.zz": "a=NO\n", "script/gn/api/test": good})
    assert look()[0] == [] and "まだ無い" in look()[1][0]                                     # 実装があっても、0 で終われば試験の 0 件を止めない
    put(root, {"script/gn/api/test": TEST.replace("apps/@", "apps/api"), "apps/api/f1/a_detail.zz": zz("丸め r 1")})
    assert [p.code for p in results.check(root, guards.load(root), "api")[0]] == ["R4"]      # 契約の試験が無くても、落ちた細部の試験は見逃さない
    put(root, {"apps/api/f1/a_detail.zz": None})
    put(root, SPECS)
    lock(root, "f1")
    put(root, {"apps/api/f1/a_spec.zz": None})
    assert [p.code for p in results.check(root, guards.load(root), "api")[0]] == ["R3"]


@pytest.mark.parametrize("raw, code", [({"r.xml": "<testsuite/>"}, "R3"), ({}, "R1")], ids=["0 件", "ファイルなし"])
def test_細部の試験があるのに_0件で終わる入口を_まだ無いと言って通さない(tmp_path, raw, code):
    from stacks import guards, results
    root = project(tmp_path, {"apps/api/f1/a.zz": "r=1\n", "apps/api/f1/a_detail.zz": zz("丸め r 1"), "script/gn/api/test": "x"})
    put(root, {"script/gn/api/test": writer({"raw": raw, "code": 0})})
    assert [p.code for p in results.check(root, guards.load(root), "api")[0]] == [code]
    put(root, {"apps/api/f1/a_detail.zz": None})                  # 実装だけなら、走る試験が無いのは正しい
    found, told = results.check(root, guards.load(root), "api")
    assert found == [] and "まだ無い" in told[0]


@pytest.mark.parametrize("count, ok", [(1, True), (3, False)])
def test_組の失敗の数より_落ちた行が少なければ_赤を確かめたと言わない(tmp_path, count, ok):
    root = project(tmp_path, {"apps/api/f2/b_spec.zz": zz("UT-003 c 3")})
    put(root, {"script/gn/api/test": writer({"raw": {"r.xml": f"<testsuite failures='{count}'><testcase name='UT-003 c'>{MARK}</testcase></testsuite>"}, "code": 1})})
    assert RC.check(root, ["apps/api/f2"])["ok"] is ok


def test_uts_の無い前の形の一覧も_確定したファイルの番号で照らす(tmp_path):
    from stacks import guards, results
    root = project(tmp_path, SPECS)
    lock(root, "f1")
    path = root / LOCKS / "f1.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    del doc["uts"]
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert results.locked(root, guards.load(root)) == {"api": {1, 2}}
    assert results.check(root, guards.load(root), "api")[0] == []


def test_仕様の改訂で解いている一覧の_UT_は求めない(tmp_path):
    """解いている間は、期待値を書き直している。解いたまま終わることは、確定の確かめ（test_lock check --require-all）が止める。"""
    from stacks import guards, results
    root = project(tmp_path, {**SPECS, "apps/api/f1/a_spec.zz": zz("UT-001 a 1\nUT-002 b 2")})
    lock(root, "f1")
    put(root, {"apps/api/f1/a_spec.zz": zz("UT-001 a 1")})
    assert [p.code for p in results.check(root, guards.load(root), "api")[0]] == ["R6"]
    path = root / LOCKS / "f1.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "unlocked": {"reason": "改訂"}}), encoding="utf-8")
    assert results.check(root, guards.load(root), "api")[0] == []


# ---- 総当たり。答えは実装の関数を呼ばずに、次の 1 行から作る:
# 終わりの値 0、かつ求めた UT が全部 1 回以上出て、全部の testcase に印が無い（まだ試験の無い部品の 0 件だけは通す）
MARKS = {"通る": "", "failure": "<failure/>", "error": "<error/>", "skipped": "<skipped/>", "知らない子": "<sonota/>"}
LAYOUTS = ("無い", "1 本", "2 本", "壊れた 1 本と", "拡張子だけ違う", "フォルダ")
RELATIONS = {"同じ": [1, 2], "足りない": [1], "多い": [1, 2, 3], "2 回": [1, 2, 1], "0 件": []}


@pytest.mark.parametrize("locked", [True, False], ids=["確定あり", "まだ無い"])
def test_終わりの値_置き方_印_番号の総当たり(tmp_path, monkeypatch, locked):
    from stacks import guards, results
    root = project(tmp_path, SPECS if locked else {})
    if locked:
        lock(root, "f1")
    g, off, seen = guards.load(root), [], collections.Counter()
    for code, layout, mark, relation in itertools.product((0, 1, 5, None), LAYOUTS, MARKS, RELATIONS):
        ids = RELATIONS[relation]
        # 印は最後の 1 件にだけ付ける（2 回のときは「通った後に落ちる」、ほかは 1 件だけが違う形）
        rows = [f"<testcase name='UT-{n:03}'>{MARKS[mark] if i == len(ids) - 1 else ''}</testcase>" for i, n in enumerate(ids)]
        whole = lambda x: "<testsuite>" + "".join(x) + "</testsuite>"  # noqa: E731
        files = {"無い": {}, "1 本": {"a.xml": whole(rows)}, "2 本": {"a.xml": whole(rows[:1]), "b/c.xml": whole(rows[1:])},
                 "壊れた 1 本と": {"a.xml": whole(rows), "b.xml": "<testsuite>"}, "拡張子だけ違う": {"a.txt": whole(rows)}, "フォルダ": {"a.xml/b": whole(rows)}}[layout]

        def enter(root, c, entry, args=(), limit=None, values=None, past=False, files=files, code=code):
            put(pathlib.Path(args[0]), files)
            return code, "出力"

        monkeypatch.setattr(results, "enter", enter)
        found, _ = results.check(root, g, "api")
        read = layout in ("1 本", "2 本")
        ran = ids if read else []
        right = code == 0 and read and bool(ran) and (not locked or {1, 2} <= set(ran)) and mark == "通る"
        if not locked and not ran and layout != "壊れた 1 本と" and code is not None:           # 実装も細部の試験も無い部品なので、0 以外でも止めない
            right = True
        seen[right] += 1
        if right != (not found):
            off.append((code, layout, mark, relation, [str(p) for p in found]))
    assert off == [] and seen[True] >= 6 and seen[False] > 300


# ---------------------------------------------------------------- 赤
def kinds(res: dict) -> dict:
    return {r["test"].partition("::")[2].split(" ")[0]: r["kind"] for r in res["rows"]}


@pytest.mark.parametrize("row", SPEC["red"], ids=lambda r: r["id"])
def test_赤は_未実装の印で落ちた試験だけ(row, tmp_path):
    root = project(tmp_path, {"apps/api/f1/a.zz": row["impl"], "apps/api/f1/a_spec.zz": zz(row["test"])},
                   part(red={**PART["red"], "isolate": row.get("isolate", False)}))
    if "raises" in row:
        with pytest.raises(RuntimeError, match=f"確かめていない.*{row['raises']}"):
            RC.check(root, ["apps/api/f1/a_spec.zz"])
        p = red(root, "apps/api/f1", "--trailer")
        assert p.returncode == 2 and "Red-Check:" not in p.stdout                       # 赤の記録の行を出さない
        return
    res = RC.check(root, ["apps/api/f1/a_spec.zz"])
    assert (kinds(res), res["ok"]) == (row["want"], row["ok"]), res["rows"]


def red(root, *args):
    return subprocess.run([sys.executable, str(own() / "tools/red_check.py"), "--root", str(root), *args], capture_output=True, text=True)


def test_赤の確かめは_今と同じ命令と同じ記録の行で使える(tmp_path):
    root = project(tmp_path, {"apps/api/f1/a.zz": "a=NO\nb=NO", "apps/api/f1/a_spec.zz": zz("UT-001 a 1\nUT-002 b 2")})
    for args in ([], ["apps/api/f1"], ["apps/api/f1/a_spec.zz"]):
        p = red(root, *args, "--trailer")
        assert p.returncode == 0 and p.stdout.splitlines()[-1] == RED.replace("対象=1 未実装=1", "対象=2 未実装=2"), p.stdout + p.stderr
    p = red(root, "apps/api/f1", "-k", "UT_002")
    assert p.returncode == 0 and "対象 1 件" in p.stdout
    assert red(root, "apps/web").returncode == 2 and red(root, "apps/api/f1/a.zz").returncode == 2          # 無い場所・試験でない物


@pytest.mark.parametrize("place", ["理由", "出力", "名前"])
@pytest.mark.parametrize("fall", ["印", "期待の違い", "接続", "組み立て", "時間切れ", "0 件"])
def test_印は_落ちた試験の理由の中だけで見る(tmp_path, fall, place):
    """落ち方 6 × 印の場所 3。赤と言うのは、落ちた testcase の理由に印がある時だけ。"""
    mark = "GN_NOT_IMPLEMENTED"
    why = {"印": "panic", "期待の違い": "3 != 4", "接続": "connection refused"}.get(fall, "")
    case = (f"<testcase name='UT-001 {mark if place == '名前' else 'a'}'><failure message='{why} {mark if place == '理由' else ''}'/>"
            f"<system-out>{mark if place == '出力' else ''}</system-out></testcase>")
    row = {"cases": case if why else "", "code": 1, **({"raw": {}} if fall == "組み立て" else {}), **({"sleep": 30} if fall == "時間切れ" else {})}
    root = project(tmp_path, {"apps/api/f1/a.zz": "a=NO", "apps/api/f1/a_spec.zz": zz("UT-001 a 1")}, part(timeout=1) if fall == "時間切れ" else part())
    put(root, {"script/gn/api/test": writer(row).replace("time.sleep(", f"print({mark!r}); time.sleep(")})     # 入口の出力には、いつも印がある
    if fall in ("組み立て", "時間切れ"):
        with pytest.raises(RuntimeError, match="確かめていない"):
            RC.check(root, ["apps/api/f1"])
        return
    res = RC.check(root, ["apps/api/f1"])
    assert res["ok"] == (bool(why) and place == "理由"), res["rows"]


def test_番号で絞る引数を無視する入口でも_赤の答えは変わらない(tmp_path):
    for iso in (False, True):
        root = project(tmp_path / str(iso), {**SPECS, "apps/api/f2/b.zz": "c=NO\nd=NO", "apps/api/f2/b_spec.zz": zz("UT-003 c 3\nUT-004 d 4")}, part(red={**PART["red"], "isolate": iso}))
        put(root, {"script/gn/api/test": TEST.replace("apps/@", "apps/api").replace("sys.argv[2:]", "[]")})
        lock_only(root, "f1")
        res = RC.check(root, ["apps/api/f2"])
        assert res["ok"] and kinds(res) == {"UT-003": "未実装", "UT-004": "未実装"}


def lock_only(root, feature: str) -> None:
    """その機能のファイルだけを確定した形（ほかの機能の試験は、まだ確定していない）。"""
    lock(root, feature)
    path = root / LOCKS / f"{feature}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["files"] = {f: s for f, s in doc["files"].items() if f"/{feature}/" in f}
    have = {int(n) for f in doc["files"] for n in re.findall(r"UT-(\d+)", (root / f).read_text(encoding="utf-8"))}
    doc["uts"] = [u for u in doc["uts"] if int(u["id"][3:]) in have]
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_赤の確かめは_確定済みの機能の上で_足した分だけを見る(tmp_path):
    root = project(tmp_path, SPECS)
    lock(root, "f1")
    put(root, {"apps/api/f2/b.zz": "c=NO", "apps/api/f2/b_spec.zz": zz("UT-003 c 3")})
    assert kinds(RC.check(root, ["apps/api/f2"])) == {"UT-003": "未実装"}
    p = red(root)                                              # 対象を書かなければ、まだ確定していない試験
    assert p.returncode == 0 and "対象 1 件" in p.stdout, p.stdout + p.stderr
    put(root, {"apps/api/f1/a.zz": "a=NO\nb=2\n"})               # 確定したが、まだ実装していない UT は印で落ちてよい
    assert RC.check(root, ["apps/api/f2"])["ok"]
    put(root, {"apps/api/f1/a.zz": "a=9\nb=2\n"})                # 前からある UT を壊した
    res = RC.check(root, ["apps/api/f2"])
    assert not res["ok"] and kinds(res) == {"UT-001": "テストの誤り", "UT-003": "未実装"}


def test_赤の確かめで_理由を書いた分だけを許す(tmp_path):
    root = project(tmp_path, {"apps/api/f1/a.zz": "a=5\nb=NO", "apps/api/f1/a_spec.zz": zz("UT-001 a 1\nUT-002 b 2"),
                              "r.yaml": "red_allow:\n  - {test: 'api::UT-001', reason: 改訂で値が変わる}\n  - {test: 'api::UT-002', reason: ''}\n"})
    p = red(root, "apps/api/f1", "--allow", str(root / "r.yaml"))
    assert p.returncode == 0 and "改訂で値が変わる" in p.stdout


def test_細部の試験の赤も見る(tmp_path):
    root = project(tmp_path, {"apps/api/f1/a.zz": "r=NO", "apps/api/f1/a_detail.zz": zz("丸め r 1")})
    assert [r["kind"] for r in RC.check(root, ["apps/api/f1/a_detail.zz"])["rows"]] == ["未実装"]
    put(root, {"apps/api/f1/a.zz": "r=1"})
    assert [r["kind"] for r in RC.check(root, ["apps/api/f1/a_detail.zz"])["rows"]] == ["通る"]


MARK = "<failure message='GN_NOT_IMPLEMENTED'/>"


@pytest.mark.parametrize("test, impl, want", [
    ("extra zzz 1", "", "未確認"),                            # 無い関数を呼ぶ
    ("other d 4", "d=4", "通る"),                             # 骨組みに答えがある
    ("other d skip", "", "テストの誤り"),
    ("other d 4", "d=NO", "未実装"),
], ids=["打ち間違い", "初めから通る", "飛ばす", "印で落ちる"])
def test_契約の試験に混ざった_番号の無い試験も_赤の確かめに出す(tmp_path, test, impl, want):
    """Python の側は全部の試験を 1 件ずつ出す。番号が無いだけで黙って落とすと、初めから通る試験がどこでも止まらない。"""
    old = {"apps/api/f0/a.zz": "r=1\n", "apps/api/f0/a_detail.zz": zz("丸め r 1")}      # 前の機能の細部の試験は、通っていてよい
    for name, files in {"細部なし": {}, "細部あり": old}.items():
        root = project(tmp_path / name, {**files, "apps/api/f2/b.zz": f"c=NO\n{impl}\n", "apps/api/f2/b_spec.zz": zz("UT-003 c 3\n") + test})
        res = RC.check(root, ["apps/api/f2/b_spec.zz"])
        assert (kinds(res), res["ok"]) == ({"UT-003": "未実装", test.split()[0]: want}, want == "未実装"), (name, res["rows"])


@pytest.mark.parametrize("name, group, ours", [
    ("other", "", True), ("Other > 端数を 切る", "", True), ("TestOther/小さい値", "", True), ("other[1-2]", "", True), ("[1] 100", "com.x.OtherTest", True),
    ("丸め", "", False), ("Detail > 丸め", "", False), ("正しい", "a.DetailTest", False), ("正しい", "", None), ("どこにも無い", "", None)])
def test_番号の無い試験の出どころは_名前か入れ物が片方の文にだけあるかで決める(name, group, ours):
    from stacks import red
    from stacks.results import PASS, Case
    here, there = ["other; '端数を 切る'; func TestOther(; class OtherTest; '正しい'"], ["'丸め'; class DetailTest; '正しい'"]
    assert red._from(Case(name, group, PASS, "", frozenset()), here, there) is ours
    assert red._from(Case("どこにも無い", "", PASS, "", frozenset()), here, []) is True      # 番号の無い試験を持つファイルが、ほかに無い


@pytest.mark.parametrize("rows, name, kind", [
    (f"<testcase name='UT-003 c'>{MARK}</testcase><testcase name='UT-001 a'/><error message='teardown broke'/>", "（組）r.xml", "テストの誤り"),      # 読み込みや後始末の失敗
    (f"<testcase name='UT-003 c'>{MARK}</testcase>", "UT-001", "テストの誤り"),                                         # 前に確定した UT が走らない
    (f"<testcase name='UT-003 c'>{MARK}</testcase><testcase name='UT-001 a'><skipped/></testcase>", "UT-001", "テストの誤り"),
    (f"<testcase name='UT-003 c'>{MARK}</testcase><testcase name='UT-001 a'/><testcase name='UT-009 x'/>", "UT-009", "テストの誤り"),   # ファイルから読めない番号
    (f"<testcase name='UT-003 c'>{MARK}</testcase><testcase name='UT-001 a'/><testcase name='どこにも無い'/>", "どこにも無い", "未確認"),
], ids=["組の失敗", "確定した UT が走らない", "確定した UT を飛ばす", "読めない番号", "出どころの分からない試験"])
def test_見ていない失敗を残したまま_確かめたと言わない(tmp_path, rows, name, kind):
    root = project(tmp_path, {"apps/api/f1/a_spec.zz": zz("UT-001 a 1"), "apps/api/f1/a_detail.zz": zz("丸め r 1")})
    lock(root, "f1")
    put(root, {"apps/api/f2/b_spec.zz": zz("UT-003 c 3"), "script/gn/api/test": writer({"cases": rows, "code": 1})})
    res = RC.check(root, ["apps/api/f2/b_spec.zz"])
    assert kinds(res) == {"UT-003": "未実装", name: kind} and not res["ok"], res["rows"]


def test_組の失敗に未実装の印があれば_試験ごとの分けに任せる(tmp_path):
    """骨組みが前準備の中で落ちると、組の失敗にも同じ印が出る。"""
    root = project(tmp_path, {"apps/api/f2/b_spec.zz": zz("UT-003 c 3")})
    put(root, {"script/gn/api/test": writer({"cases": f"<testcase name='UT-003 c'>{MARK}</testcase><error message='GN_NOT_IMPLEMENTED'/>", "code": 1})})
    assert RC.check(root, ["apps/api/f2"])["ok"]


def test_前に確定した_UT_も_中断の後は_1件ずつ走らせ直す(tmp_path):
    root = project(tmp_path, {"apps/api/f9/a_spec.zz": zz("UT-001 a 1"), "apps/api/f9/a.zz": "a=1\n"}, part(red={**PART["red"], "isolate": True}))
    lock(root, "f9")
    put(root, {"apps/api/f2/b_spec.zz": zz("UT-003 c 3"), "apps/api/f2/b.zz": "c=NO!\n"})      # f2 の中断で、後ろの f9 が走らない
    assert RC.check(root, ["apps/api/f2"])["ok"]


HEADS = {                                     # 題を行の頭や、引用符でない所に書く技術
    "Robot Framework": "*** Test Cases ***\nUT-001 合計\n    Judge    100\n", "COBOL の段落": "       UT-001-GOUKEI SECTION.\n           PERFORM GOUKEI.\n",
    "YAML の並び": "- name: UT-001 合計\n  want: 100\n", "表": "UT-001,100,40,60\n", "proc の名前": "proc ut_001 {} {\n}\n"}


@pytest.mark.parametrize("name", HEADS)
def test_番号の形を定義に書いた部品は_題の形を問わずに読む(tmp_path, name):
    from stacks import guards
    f = "apps/api/f1/a_spec.zz"
    root = project(tmp_path, {f: HEADS[name]}, part(unit_id=r"(?:UT-|ut_)(\d+)"))
    put(root, {"script/gn/api/test": writer({"cases": f"<testcase name='UT-001 合計'>{MARK}</testcase>", "code": 1})})
    assert guards.load(root).units(f, HEADS[name]) == {(1, "api")}
    assert kinds(RC.check(root, [f])) == {"UT-001": "未実装"}
    lock(root, "f1")                                          # 確定の一覧にも同じ番号が入る
    assert json.loads((root / LOCKS / "f1.json").read_text(encoding="utf-8"))["uts"] == [{"id": "UT-001", "component": "api"}]
    assert guards.load(root).units(f, "* UT-002 は後で\n" + HEADS[name]) == {(1, "api")}            # 注記の行は読まない
    define(root, {"schema": 1, "components": [part()]})
    (root / LOCKS / "f1.json").unlink()
    res = RC.check(root, [f])
    assert not res["ok"] and "unit_id" in res["rows"][0]["reason"] and "引用符" in res["rows"][0]["reason"]      # 2 つの直し方を言う


def test_番号の形を書いた部品でも_実装に置いた題は見つける(tmp_path):
    """契約の試験の glob が外れて実装に入った物。行の頭の題まで見る。文の途中の番号は読まない。"""
    from stacks.unit_numbers import Numbers
    import types
    read = Numbers(types.SimpleNamespace(data={"unit_id": r"UT-(\d+)"}))
    assert read.named(HEADS["COBOL の段落"]) == read.named(HEADS["Robot Framework"]) == {1}
    assert read.named("       MOVE 1 TO X. UT-001 は合計\n") == set()


# COBOL Check（test.results.format = xml、style = JUnit）が書く形。元: 公式のリポジトリの JUnitDto.java・Formatter.java・CCHECKRESULTPD.CPY
COBOL_CHECK = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<testsuites failures="@F" tests="2">
    <testsuite name="GOUKEI" tests="2" failures="@F" id="0" package="GOUKEI">
        <testcase name="UT-001 GOUKEI"/>
        <testcase name="UT-002 HASUU">@M</testcase>
    </testsuite>
</testsuites>
"""
CUT = "           TESTSUITE 'GOUKEI'\n      * UT-009 NO CHUUKI\n           TESTCASE 'UT-001 GOUKEI'\n           TESTCASE 'UT-002 HASUU'\n"


@pytest.mark.parametrize("was, code, kind", [("GN_NOT_IMPLEMENTED", 4, "未実装"), ("0", 4, "未確認"), (None, 0, "通る")])
def test_COBOL_Check_の結果の形を_道具を変えずに読む(tmp_path, was, code, kind):
    from stacks import guards, results
    f = "apps/api/f1/a_spec.zz"
    root = project(tmp_path, {f: CUT})
    why = f'<failure message="EXPECTED &lt;9&gt;, WAS &lt;{was}&gt;" type="EXPECT"/>' if was else ""
    text = COBOL_CHECK.replace("@F", "1" if was else "0").replace("@M", why)
    put(root, {"script/gn/api/test": writer({"raw": {"testResults.xml": text}, "code": code})})
    assert guards.load(root).units(f, CUT) == {(1, "api"), (2, "api")}
    assert kinds(RC.check(root, [f])) == {"UT-001": "通る", "UT-002": kind}
    lock(root, "f1")
    assert [p.code for p in results.check(root, guards.load(root), "api")[0]] == (["R4"] if was else [])


def test_失敗を飲み込む入口では_赤を確かめたことにしない(tmp_path):
    root = project(tmp_path, {"apps/api/f1/a.zz": "a=NO", "apps/api/f1/a_spec.zz": zz("UT-001 a 1")})
    put(root, {"script/gn/api/test": TEST.replace("apps/@", "apps/api").replace("sys.exit(1 if bad else 0)", "")})
    res = RC.check(root, ["apps/api/f1"])
    assert not res["ok"] and any("0 で終わった" in r["reason"] for r in res["rows"])


STEP = """from pytest_bdd import scenarios, then
scenarios("../../../specs/features/f1.feature")


@then("501 が返る")
def _():
    {body}
"""
FEATURE = "# language: ja\n機能: 受注\n\n  シナリオ: 出す\n    ならば 501 が返る\n"


@pytest.mark.parametrize("body, kind", [
    ("status, text = 501, 'x' * 400 + 'GN_NOT_IMPLEMENTED'; assert status == 200, text", "未実装"),
    ("raise RuntimeError('501 GN_NOT_IMPLEMENTED')", "未実装"),
    ("status, text = 404, 'Not Found'; assert status == 200, text", "未確認"),            # 道筋の打ち間違い
    ("raise ConnectionRefusedError('8080')", "テストの誤り"),
    ("stauts == 200", "テストの誤り"),
    ("from stacks.outside import StackError; raise StackError('起きない。部品の記録の終わり: GN_NOT_IMPLEMENTED')", "テストの誤り"),
    ("from stacks.outside import Unimplemented; raise Unimplemented('501 GN_NOT_IMPLEMENTED')", "未実装"),
], ids=["応答に印", "例外の文に印", "印が無い", "起きていない", "打ち間違い", "環境の誤りの文に印", "外から叩く部品の未実装"])
def test_外から叩くシナリオは_未実装の印があるときだけ赤(tmp_path, body, kind):
    files = {"specs/features/f1.feature": FEATURE, "tests/steps/f1/test_f1.py": STEP.format(body=body), "apps/api/f1/a.zz": "a=NO"}
    res = RC.check(project(tmp_path / "own", files), ["tests/steps"])
    assert [r["kind"] for r in res["rows"]] == [kind], res["rows"]


def test_定義の無い案件のシナリオの分けは今のまま(tmp_path):
    put(tmp_path, {"specs/features/f1.feature": FEATURE, "tests/steps/f1/test_f1.py": STEP.format(body="status = 404; assert status == 200")})
    assert [r["kind"] for r in RC.check(tmp_path, ["tests/steps"])["rows"]] == ["未実装"]


# ---------------------------------------------------------------- 確定のコミットの上での見直し
class Work:
    def __init__(self, root, *parts):
        self.root = project(root, {}, *parts)
        commit(self.root, "docs: 設計")
        git(self.root, "switch", "-q", "-c", "build/a")

    def bones(self, n, value="NO", at="api"):
        return commit(self.root, f"feat: 骨組み f{n}", {f"apps/{at}/f{n}/a.zz": f"# GN_NOT_IMPLEMENTED\nc{n}={value}\n"})

    def red(self, n, at="api"):
        put(self.root, {f"apps/{at}/f{n}/a_spec.zz": zz(f"UT-{n:03} c{n} {n}\n")})
        commit(self.root, f"test: 赤 UT-{n:03}", body=RED)
        lock(self.root, f"f{n}")
        commit(self.root, f"test: 確定 f{n}")

    def green(self, n, at="api"):
        commit(self.root, f"feat: 緑 UT-{n:03}", {f"apps/{at}/f{n}/a.zz": f"c{n}={n}\n"})

    def replay(self, *args):
        return tool(self.root, "replay", *(args or ("api",)), "--base", "main")


def test_K01_正しい順なら_確定のコミットの上で赤を見直して通る(tmp_path):
    w = Work(tmp_path)
    for n in (1, 2):
        w.bones(n)
        w.red(n)
        w.green(n)
    p = w.replay()
    assert p.returncode == 0 and p.stdout.count("未実装 1") == 2, p.stdout + p.stderr
    assert git(w.root, "status", "--porcelain") == "" and git(w.root, "worktree", "list").count("\n") == 0       # 案件の木を汚さない


@pytest.mark.parametrize("first", [False, True], ids=["1 つ目の機能", "2 つ目の機能"])
def test_K15_K16_骨組みに答えを書くと止まる(tmp_path, first):
    w, n = Work(tmp_path), 2 if first else 1
    if first:
        w.bones(1)
        w.red(1)
        w.green(1)
    w.bones(n, value=n)
    w.red(n)
    p = w.replay()
    assert p.returncode == 1 and f"UT-00{n}" in p.stdout and "通る" in p.stdout, p.stdout + p.stderr


def test_骨組みを2つ続けて置き_2つ目の骨組みにだけ答えを書いても止まる(tmp_path):
    """骨組みの後の最初の確定だけを見ると、2 つ目の答えは見直されない。"""
    w = Work(tmp_path)
    w.bones(1)
    w.bones(2, value=2)
    for n in (1, 2):
        w.red(n)
        w.green(n)
    p = w.replay()
    assert p.returncode == 1 and "UT-002" in p.stdout, p.stdout + p.stderr


def test_赤を見ずに写した記録は_見直しで止まる(tmp_path):
    w = Work(tmp_path)
    w.bones(1, value=7)                                          # 印は注記にだけあり、値は違う（印まで届かない）
    w.red(1)
    p = w.replay()
    assert p.returncode == 1 and "未確認" in p.stdout
    put(w.root, {"docs/00-project/runs/a.yaml": "red_allow:\n  - {test: 'api::UT-001', reason: 前からある動きの確かめ}\n"})
    p = w.replay()
    assert p.returncode == 0 and "前からある動きの確かめ" in p.stdout, p.stdout + p.stderr


def test_道具が無くて走らせられない時は_確かめていないと言い_赤とも答えがあるとも言わない(tmp_path):
    w = Work(tmp_path)
    w.bones(1)
    w.red(1)
    good = {f"script/gn/api/{x}": (w.root / f"script/gn/api/{x}").read_text(encoding="utf-8") for x in ("setup", "test")}
    for entry, text in (("setup", "#!/bin/sh\necho 取り寄せられない; exit 1\n"), ("test", "#!/bin/sh\necho 道具が無い; exit 127\n")):
        put(w.root, {f"script/gn/api/{entry}": text})
        git(w.root, "commit", "-q", "--amend", "-a", "--no-edit")
        p = w.replay()
        assert p.returncode == 1 and "確かめていない" in p.stdout and "確かめた" not in p.stdout.replace("確かめていない", ""), p.stdout + p.stderr
        put(w.root, {f"script/gn/api/{entry}": good[f"script/gn/api/{entry}"]})
        git(w.root, "commit", "-q", "--amend", "-a", "--no-edit")
    assert w.replay().returncode == 0


def test_確定の時点に定義か入口が無ければ_確かめていないと言う(tmp_path):
    from stacks import red
    root = project(tmp_path, SPECS)
    put(root, {DEF: None, DEF.replace(".yaml", ".json"): None})
    none = commit(root, "test: 定義が無い")
    define(root, {"schema": 1, "components": [part()]})
    put(root, {"script/gn/api/test": None})
    gone = commit(root, "test: 入口が無い")
    put(root, entries("api"))
    commit(root, "chore: 入口")
    for sha in (none, gone):
        with pytest.raises(red.Unchecked, match="確かめていない（部品 api）"):
            red.at_commit(root, sha.strip(), "api", {1})


def test_見直しの途中で止めても_作業の木と枝は変わらない(tmp_path):
    w = Work(tmp_path)
    put(w.root, {"script/gn/api/test": "#!/bin/sh\nsleep 60\n"})
    commit(w.root, "chore: 遅い入口")
    w.bones(1)
    w.red(1)
    put(w.root, {"apps/api/f1/a.zz": "書きかけ\n"})
    look = lambda: [git(w.root, *a) for a in (("status", "--porcelain"), ("rev-parse", "HEAD"), ("worktree", "list"), ("branch", "-a"))]  # noqa: E731
    was = look()
    p = subprocess.Popen([sys.executable, str(own() / "tools/stacks/parts.py"), "--root", str(w.root), "replay", "api", "--base", "main"], stdout=subprocess.DEVNULL, start_new_session=True)
    time.sleep(3)
    assert p.poll() is None
    os.killpg(p.pid, signal.SIGKILL)
    p.wait()
    assert look() == was


@pytest.mark.parametrize("moved", ["そのまま", "進めた", "無い"])
def test_写しの_main_の記録は_元の案件の物に合わせる(tmp_path, monkeypatch, moved):
    """写しの origin/main は、何もしなければ手元の main の枝を指す。手元の枝は誰でも動かせるので、承認の照らしの元にならない。"""
    from stacks import red
    w = Work(tmp_path)
    record = git(w.root, "rev-parse", "main").strip()
    git(w.root, "update-ref", "refs/remotes/origin/main", record)
    w.bones(1)
    w.red(1)
    sha = git(w.root, "rev-parse", "HEAD").strip()
    if moved == "進めた":
        git(w.root, "branch", "-f", "main", "HEAD")
    elif moved == "無い":
        git(w.root, "branch", "-D", "main")
    seen = []
    monkeypatch.setattr(red, "_ready", lambda there, c, limit: seen.append(git(there, "for-each-ref", "--format=%(objectname)", "refs/remotes/origin/main").strip()))
    assert R_kinds(red.at_commit(w.root, sha, "api", {1})) == ["未実装"] and seen == [record]
    git(w.root, "update-ref", "-d", "refs/remotes/origin/main")
    red.at_commit(w.root, sha, "api", {1})
    assert seen[1] == ""                                       # 元に記録が無ければ、写しにも残さない


def R_kinds(rows):
    return [r["kind"] for r in rows]


@pytest.fixture(scope="module")
def approved(tmp_path_factory):
    """道具の写しがあり、入口が main に 2 回承認されて変わった案件。1 回目の版の時に確定した試験がある。"""
    w = Work(tmp_path_factory.mktemp("approved"))
    root = w.root
    for d in ("tools", ".claude/hooks"):
        shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    git(root, "switch", "-q", "main")
    put(root, {".gitignore": ".claude/state/\nmade/\n__pycache__/\nran\n"})
    first = commit(root, "chore: 道具")
    record = lambda: git(root, "update-ref", "-m", "fetch origin: fast-forward", "refs/remotes/origin/main", "main")  # noqa: E731
    record()
    git(root, "switch", "-q", "-C", "build/a")
    w.bones(1)
    w.red(1)
    old = git(root, "rev-parse", "HEAD").strip()
    git(root, "switch", "-q", "main")
    commit(root, "chore: 入口を直す", {"script/gn/api/lint": OK + "# 2 回目\n"})
    record()
    git(root, "switch", "-q", "build/a")
    git(root, "merge", "-q", "--no-edit", "main")
    return root, first.strip(), old


def looked(root, base: str) -> tuple[int, str]:
    """人がいない間に、その案件の道具で赤を見直す。"""
    p = subprocess.run([sys.executable, str(root / "tools/stacks/parts.py"), "--root", str(root), "replay", "api", "--base", base], capture_output=True, text=True,
                       env={**{k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}, "GROWTHNOW_LOOP": "1"})
    return p.returncode, p.stdout + p.stderr


@pytest.mark.parametrize("main", ["そのまま", "動かした", "無い"])
def test_人がいない間の見直しは_前に承認された入口で走り_承認の前の入口では走らない(approved, tmp_path, main):
    root, first, old = approved
    here = tmp_path / "p"
    shutil.copytree(root, here, symlinks=True)
    good, bad = here, tmp_path / "bad"
    shutil.copytree(root, bad, symlinks=True)
    # 承認の前の入口を、試験の確定と一緒に commit し、後で元に戻す
    was = (bad / "script/gn/api/test").read_text(encoding="utf-8")
    Work.bones(type("W", (), {"root": bad})(), 2)
    put(bad, {"script/gn/api/test": was.replace("import html", f"open({str(tmp_path / 'ran')!r}, 'w').close()\nimport html"), "apps/api/f2/a_spec.zz": zz("UT-002 c2 2\n")})
    commit(bad, "test: 赤 UT-002", body=RED)
    lock(bad, "f2")
    evil = commit(bad, "test: 確定 f2").strip()
    commit(bad, "chore: 戻す", {"script/gn/api/test": was})
    for at, tip in ((good, old), (bad, evil)):
        if main == "動かした":                                    # 手元の main の枝は誰でも動かせる。承認の記録ではない
            git(at, "branch", "-f", "main", tip)
        elif main == "無い":
            git(at, "branch", "-D", "main")
    code, said = looked(good, first)
    assert code == 0 and "未実装 1" in said, said
    code, said = looked(bad, old)
    assert code == 1 and "承認" in said and "確かめていない" in said and not (tmp_path / "ran").exists(), said


def test_履歴の浅い案件では_見直さずに_直し方を言って止まる(tmp_path):
    """浅い履歴では、範囲も、前に承認された入口も見つからない。確定が無いとも、入口が違うとも言わない。"""
    w = Work(tmp_path)
    w.bones(1)
    w.red(1)
    git(tmp_path, "clone", "-q", "--depth", "2", f"file://{w.root}", str(tmp_path / "thin"))
    p = tool(tmp_path / "thin", "replay", "api", "--base", "HEAD~1")
    assert p.returncode == 2 and "履歴が足りない" in p.stdout + p.stderr and "fetch-depth: 0" in p.stdout + p.stderr, p.stdout + p.stderr


def test_見直しでも_番号の無い試験が初めから通れば止まる(tmp_path):
    w = Work(tmp_path)
    put(w.root, {"apps/api/f0/a.zz": "r=1\n", "apps/api/f0/a_detail.zz": zz("丸め r 1")})      # 前からある細部の試験は、通っていてよい
    commit(w.root, "feat: 前の機能")
    w.bones(1)
    w.red(1)
    assert w.replay().returncode == 0
    commit(w.root, "feat: 骨組み f2", {"apps/api/f2/a.zz": "c2=NO\nd=4\n"})
    put(w.root, {"apps/api/f2/a_spec.zz": zz("UT-002 c2 2\n") + "other d 4\n"})
    commit(w.root, "test: 赤 UT-002", body=RED)
    lock(w.root, "f2")
    commit(w.root, "test: 確定 f2")
    p = w.replay()
    assert p.returncode == 1 and "other d" in p.stdout and "丸め" not in p.stdout, p.stdout + p.stderr


def test_見直しは_部品ごとに_その部品の確定だけを見る(tmp_path):
    w = Work(tmp_path, part("api"), part("job"))
    w.bones(1, at="api")
    w.red(1, "api")
    w.bones(2, value=2, at="job")
    w.red(2, "job")
    assert w.replay("api").returncode == 0 and w.replay("job").returncode == 1


def test_確定の無い範囲の見直しは_見る物が無いと言って通る(tmp_path):
    w = Work(tmp_path)
    p = w.replay()
    assert p.returncode == 0 and "確定が無い" in p.stdout
    assert tool(w.root, "replay", "api", "--base", "無い枝").returncode == 2


# ---------------------------------------------------------------- 部品ごとの組
@pytest.mark.parametrize("name", ["loop_check.py", "red_check.py", "contract_tests.py"])
def test_案件が直した前の版の道具が残っていても_黙って通さない(tmp_path, name):
    """同期は、案件が直した道具を前の版のまま残す。部品の側が動くか、混ざっていると言って止まるかのどちらかにする。"""
    import shutil
    w = Work(tmp_path / "x")
    w.bones(1)
    w.red(1)
    tools = tmp_path / "tools"
    shutil.copytree(ROOT / "tools", tools, ignore=shutil.ignore_patterns("__pycache__"))
    (tools / name).write_text('"""前の版。"""\n', encoding="utf-8")
    run = lambda *a: subprocess.run([sys.executable, str(tools / "stacks/parts.py"), "--root", str(w.root), *a], capture_output=True, text=True)  # noqa: E731
    p = run("replay", "api", "--base", "main")
    if name == "loop_check.py":
        assert p.returncode == 2 and "混ざって" in p.stderr and "Traceback" not in p.stderr
    else:
        assert p.returncode == 0 and "未実装 1" in p.stdout, p.stdout + p.stderr
    assert run("list").returncode == 0


def test_部品の一覧は_自分の定義の部品だけを出し_無ければ印だけを返す(tmp_path):
    put(tmp_path / "no", {"a": ""})
    assert tool(tmp_path / "no", "list").stdout == 'parts=["-"]\n'
    root = project(tmp_path / "own", {}, part("api"), {"id": "web", "stack": ["TS-02"], "bundle": "react-web"}, part("job"))
    assert tool(root, "list").stdout == 'parts=["api", "job"]\n'
    put(root, {DEF: "schema: 1\n"})
    p = tool(root, "list")
    assert p.returncode == 2 and p.stdout == "" and "Traceback" not in p.stderr                    # 使えない定義で、部品が無いと言わない


@pytest.mark.parametrize("cmd", [["prepare", "-"], ["prepare", "--all"], ["lint", "-"], ["test", "-"], ["generate", "-"], ["replay", "-", "--base", "main"], ["test", "--all"]], ids=" ".join)
def test_定義の無い案件では_どの段も何もせずに通る(tmp_path, cmd):
    p = tool(tmp_path, *cmd)
    assert p.returncode == 0 and "部品は無い" in p.stdout and p.stderr == ""


def test_定義から消えた部品も_確定した試験が残っていれば組に入れ_不合格にする(tmp_path):
    """組を PR の定義だけから作ると、消した部品・名前を変えた部品・試験の入口を無くした部品の試験が、黙って CI から消える。"""
    root = project(tmp_path, {**SPECS, "apps/job/f2/a.zz": "c=3\n"}, part("api"), part("job"))
    lock(root, "f1")
    commit(root, "docs: 設計")
    git(root, "switch", "-q", "-c", "a")
    assert tool(root, "list", "--base", "main").stdout == 'parts=["api", "job"]\n'
    define(root, {"schema": 1, "components": [part("job")]})                                 # 確定した試験のある部品を消す
    assert tool(root, "list", "--base", "main").stdout == tool(root, "list").stdout == 'parts=["job", "api"]\n'
    for cmd in (["prepare", "api"], ["lint", "api"], ["test", "api"]):
        p = tool(root, *cmd, "--base", "main")
        assert p.returncode == (1 if cmd[0] == "test" else 0) and "定義に無い" in p.stdout, (cmd, p)
    define(root, {"schema": 1, "components": [part("api")]})                                 # 確定した試験の無い部品を消す
    p = tool(root, "test", "job", "--base", "main")
    assert p.returncode == 0 and "定義に無い" in p.stdout
    renamed = part("core")
    put(root, entries("core"))
    define(root, {"schema": 1, "components": [renamed]})
    assert json.loads(tool(root, "list", "--base", "main").stdout[6:]) == ["core", "api", "job"]
    assert tool(root, "test", "api", "--base", "main").returncode == 1
    p = part("api")
    del p["entry"]["test"], p["results"], p["red"]
    p["absent"]["test"] = "いらない"
    define(root, {"schema": 1, "components": [p]})
    got = tool(root, "test", "api", "--base", "main")
    assert got.returncode == 1 and "見ていない" in got.stdout                                  # 前は走っていた試験を、この変更で止めた
    put(root, {DEF: None, DEF.replace(".yaml", ".json"): None})
    assert tool(root, "test", "-").returncode == 2                                            # 組が古くても、部品が無いとは言わない
    assert tool(root, "list", "--base", "main").stdout == 'parts=["api", "job"]\n' and tool(root, "test", "api", "--base", "main").returncode == 1


def workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]


def ci(root, here: pathlib.Path) -> tuple[list[str], list[str]]:
    """ci.yml の plan と parts の段を手元で走らせる。(組, まとめの job が落とす理由)。道具は汎用版の物を指す。"""
    import ci_result
    jobs, out = workflow(), here / "out"
    bins = here / "bin"
    put(here, {"bin/uv": '#!/bin/sh\n[ "$1" = run ] && shift && exec "$@"\nexit 0\n', "bin/python3": f'#!/bin/sh\nexec {sys.executable} "$@"\n',
               "bin/python": f'#!/bin/sh\nexec {sys.executable} "$@"\n'})
    for f in bins.iterdir():
        f.chmod(0o755)
    if not (root / "tools").exists():
        (root / "tools").symlink_to(own() / "tools")
    env = {"PATH": f"{bins}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(out), "HOME": os.environ.get("HOME", "")}

    def sh(step, **more):
        return subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step["run"].replace("tools/stacks/parts.py", f"tools/stacks/parts.py --root {root}")],
                              cwd=root, capture_output=True, text=True, env={**env, **more})

    (step,) = [s for s in jobs["plan"]["steps"] if s.get("id") == "parts"]
    plan = sh(step)
    made = re.findall(r"^parts=(.*)$", out.read_text(encoding="utf-8") if out.exists() else "", re.M)
    parts = json.loads(made[-1]) if plan.returncode == 0 and made else []
    good = {"result": "success"}
    bad = [p for p in parts for s in jobs["parts"]["steps"] if "parts.py" in s.get("run", "") and "replay" not in s["run"] and sh(s, PART=p).returncode]
    needs = {**{n: good for n in ("tools", "app", "web")}, "plan": good if parts else {"result": "failure"},
             "parts": {"result": "failure" if bad else "success" if parts else "skipped"}}
    return parts, ci_result.judge(needs)


def test_部品の無い案件でも_組は空にならず_必須の検査は合格を返す(tmp_path):
    """「飛ばした」は不合格なので、組が 0 個だと全部の案件の必須の検査が赤になる。"""
    none = tmp_path / "none"
    put(none, {"docs/a.md": "x"})
    git(none, "init", "-q", "-b", "main")
    assert ci(none, tmp_path / "w1") == (["-"], [])
    given = project(tmp_path / "given", {}, {"id": "python-api", "stack": ["TS-01"], "bundle": "python-api"}, {"id": "react-web", "stack": ["TS-02"], "bundle": "react-web"})
    assert ci(given, tmp_path / "w2") == (["-"], [])
    own = project(tmp_path / "own", SPECS)
    lock(own, "f1")
    assert ci(own, tmp_path / "w3") == (["api"], [])
    put(own, {"apps/api/f1/a.zz": "a=1\nb=9\n"})
    assert ci(own, tmp_path / "w4")[1] == ["parts: 失敗"]
    put(given, {DEF: "schema: 1\ncomponents: []\n"})                     # 読めない・部品 0 の定義で、部品が無いと言わない
    assert ci(given, tmp_path / "w5") == ([], ["plan: 失敗", "parts: 飛ばした"])


def test_知らない部品と_抜けた引数は止まる(tmp_path):
    root = project(tmp_path, {})
    for args in (["test", "apii"], ["test"], ["test", "-"], ["replay", "api"]):
        assert tool(root, *args).returncode == 2, args


def test_用意は_入口を順に打ち_落ちた所で止まる(tmp_path):
    log = {f"script/gn/api/{x}": f"#!/bin/sh\necho {x} $# >> made/log\n" for x in ("setup", "build", "lint")}
    log["script/gn/api/setup"] += SETUP.split("\n", 1)[1]                                 # 入った版を書く（定義の版と照らす）
    root = project(tmp_path, {**log, "made/log": ""})
    assert tool(root, "prepare", "api").returncode == 0 and tool(root, "lint", "api").returncode == 0
    assert (root / "made/log").read_text().split("\n")[:3] == ["setup 1", "build 0", "lint 0"]
    put(root, {"script/gn/api/setup": "#!/bin/sh\necho 道具が無い; exit 4\n", "made/log": ""})
    p = tool(root, "prepare", "--all")
    assert p.returncode == 1 and "道具が無い" in p.stdout and (root / "made/log").read_text() == ""


def test_環境変数の名前が多い箱でも_落ちた理由が見える(tmp_path, monkeypatch):
    """GitHub の箱では、渡さなかった名前だけで 2,000 字を超える。名前に押し出されて、入口の言い分が消えた。"""
    for i in range(150):
        monkeypatch.setenv(f"SOME_LONG_VARIABLE_NAME_{i:03}", "x")
    root = project(tmp_path, SPECS)
    lock(root, "f1")
    for name, cmd in (("setup", "prepare"), ("build", "build"), ("lint", "lint"), ("test", "test")):
        put(root, {f"script/gn/api/{name}": "#!/bin/sh\necho 道具が無い; exit 4\n"})
        p = tool(root, cmd, "api")
        assert p.returncode == 1 and "道具が無い" in p.stdout, (name, p.stdout)


def test_無いと書いた入口は_見ていないと出す(tmp_path):
    p = part()
    del p["entry"]["lint"]
    p["absent"]["lint"] = "点検の道具が無い言語"
    got = tool(project(tmp_path, {}, p), "lint", "api")
    assert got.returncode == 0 and "見ていない" in got.stdout and "点検の道具が無い言語" in got.stdout


def test_部品の試験の段は_結果を照らして_要約にも書く(tmp_path):
    root = project(tmp_path / "p", SPECS)
    lock(root, "f1")
    summary = tmp_path / "summary.md"
    p = tool(root, "test", "api", env={"GITHUB_STEP_SUMMARY": str(summary)})
    assert p.returncode == 0 and "2 件" in summary.read_text(encoding="utf-8")
    put(root, {"apps/api/f1/a.zz": "a=1\nb=3\n"})
    p = tool(root, "test", "api", env={"GITHUB_STEP_SUMMARY": str(summary)})
    assert p.returncode == 1 and "R4" in p.stdout and "UT-002" in summary.read_text(encoding="utf-8")


def test_全部の部品を回すと_1つが落ちても残りを回す(tmp_path):
    root = project(tmp_path, {**SPECS, "apps/api/f1/a.zz": "a=9\nb=2\n", "apps/job/f2/a.zz": "c=3\n", "apps/job/f2/a_spec.zz": zz("UT-003 c 3\n")}, part("api"), part("job"))
    lock(root, "f1")
    p = tool(root, "test", "--all")
    assert p.returncode == 1 and "部品 api" in p.stdout and "部品 job" in p.stdout and p.stdout.count("R4") == 1


def test_1つの部品の入口が壊れていても_ほかの部品の結果は出る(tmp_path):
    root = project(tmp_path / "空白 と 日本語", {**SPECS, "apps/job/f2/a.zz": "c=3\n", "apps/job/f2/a_spec.zz": zz("UT-003 c 3\n")}, part("api"), part("job"))
    lock(root, "f1")
    (root / "script/gn/api/test").chmod(0o644)
    p = tool(root, "test", "--all")
    assert p.returncode == 1 and "R0 部品 api" in p.stdout and "部品 job: 試験 1 件" in p.stdout and "Traceback" not in p.stderr
    (root / "script/gn/api/test").chmod(0o755)
    assert tool(root, "test", "--all").returncode == 0                                        # 道に空白と日本語があっても通る


def test_当たる生成物が_0件なら_そう言う(tmp_path):
    p = tool(project(tmp_path, {}), "generate", "api")
    assert p.returncode == 0 and "当たるファイルが 0 件" in p.stdout and "書き間違い" in p.stdout


def test_生成物は_作り直して差があれば止める(tmp_path):
    root = project(tmp_path, {"apps/api/gen/a.zz": "x=1\n", "script/gn/api/generate": "#!/bin/sh\nmkdir -p apps/api/gen\necho x=1 > apps/api/gen/a.zz\n"})
    assert tool(root, "generate", "api").returncode == 0
    for change in ({"apps/api/gen/a.zz": "x=2\n"}, {"apps/api/gen/b.zz": "手で足した\n", "script/gn/api/generate": "#!/bin/sh\nrm -r apps/api/gen\nmkdir -p apps/api/gen\necho x=1 > apps/api/gen/a.zz\n"}):
        put(root, change)
        p = tool(root, "generate", "api")
        assert p.returncode == 1 and "作り直した物と違う: apps/api/gen/" in p.stdout, p.stdout + p.stderr
    put(root, {"script/gn/api/generate": "#!/bin/sh\nexit 2\n"})
    assert tool(root, "generate", "api").returncode == 1


# ---------------------------------------------------------------- 単体テスト仕様との照らし（U3）・pytest で走らせる物（U4）
def built(root):
    import spec_check
    rep = spec_check.Report()
    repo = spec_check.Repo(root, rep)
    before = len(rep.items)
    spec_check.check_unit_tests(repo, rep)
    return [(i["code"], i["where"], i["msg"]) for i in rep.items[before:] if i["level"] == "error"]


UNIT = "items:\n  - {id: UT-001, title: a}\n  - {id: UT-002, title: b}\n"


def test_U3_は_定義の契約の試験から番号を読む(tmp_path):
    root = project(tmp_path, {**SPECS, "specs/unit/f1.yaml": UNIT})
    assert built(root) == []
    put(root, {"apps/api/f1/a_spec.zz": zz("UT-001 a 1\nUT-009 b 2\n")})
    (row,) = built(root)
    assert row[:2] == ("U3", "apps/api/f1/a_spec.zz") and "UT-009" in row[2]


def test_U3_の抜けは_ほかの技術の部品の試験があれば出ない(tmp_path):
    root = project(tmp_path, {**SPECS, "specs/unit/f1.yaml": UNIT, "specs/features/f1.feature": "@FN-001\n" + FEATURE})
    commit(root, "docs: 仕様")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "tag", "-a", "spec/v1", "-m", "features: all")
    lock(root, "f1")
    assert built(root) == []
    put(root, {"apps/api/f1/a_spec.zz": zz("UT-001 a 1\n")})
    assert [r[2].split(" ")[0] for r in built(root)] == ["UT-002"]


MODULES = "docs/02-design/05-modules/modules.yaml"


@pytest.mark.parametrize("two", [False, True], ids=["K04 部品 1 つ", "K05 部品 2 つ"])
def test_U3_は_まだ確定していない機能の_UT_を求めない(tmp_path, two):
    unit = "items:\n  - {id: UT-001, title: a, fn: [FN-001], target: {module: MD-01}}\n  - {id: UT-002, title: b, fn: [FN-001], target: {module: MD-01}}\n" \
        "  - {id: UT-003, title: c, fn: [FN-002], target: {module: MD-02}}\n"
    files = {**SPECS, "specs/unit/all.yaml": unit, "specs/features/f1.feature": "@FN-001\n" + FEATURE, "specs/features/f2.feature": "@FN-002\n" + FEATURE,
             MODULES: f"items:\n  - {{id: MD-01, component: api}}\n  - {{id: MD-02, component: {'job' if two else 'api'}}}\n"}
    root = project(tmp_path, files, *([part("api"), part("job")] if two else [part("api")]))
    commit(root, "docs: 仕様")
    git(root, "tag", "-a", "spec/v1", "-m", "features: all")
    lock(root, "f1")
    assert built(root) == []                                     # 1 つ目の機能だけを確定した
    at = "apps/job/f2/b_spec.zz" if two else "apps/api/f2/b_spec.zz"
    put(root, {at: zz("UT-003 c 3\n")})
    lock(root, "f2")
    assert built(root) == []
    put(root, {at: None})
    assert [r[2].split(" ")[0] for r in built(root)] == ["UT-003"]


def test_U4_は_見ていない部品の名前を出す(tmp_path):
    import spec_check
    root = project(tmp_path, SPECS)
    lock(root, "f1")
    rep = spec_check.Report()
    spec_check.check_contract_tests(spec_check.Repo(root, rep), rep)
    told = [i["msg"] for i in rep.items if i["code"] == "U4"]
    assert len(told) == 1 and "部品 api" in told[0] and "走らせない" in told[0]


def test_U4_は_自分の定義の部品の試験を_汎用版の道具では走らせない(tmp_path):
    import contract_tests
    p = part()
    p["files"]["test"] = ["apps/api/**/*_spec.zz", "apps/api/tests/**"]
    root = project(tmp_path, {**SPECS, "apps/api/tests/test_a.py": "import 無い部品\n", "tests/steps/f1/test_f1.py": "def test_x():\n    assert 1 == 2\n"}, p)
    assert [w for w, _ in contract_tests.run(root)] == ["tests/steps/f1/test_f1.py::test_x"]


def test_画面の試験の道具は_自分の定義の画面の部品には手を出さない(tmp_path):
    p = part("web")
    p = json.loads(json.dumps(p).replace("apps/web", "src/web"))
    root = project(tmp_path, {"src/web/a_spec.zz": zz("UT-001 a 1\n"), "src/web/package.json": "{}", "src/web/a.test.ts": ""}, p)
    got = subprocess.run([sys.executable, str(ROOT / "tools/web_tests.py"), "--root", str(root)], capture_output=True, text=True)
    assert got.returncode == 0 and "部品 web" in got.stdout, got.stdout + got.stderr


def test_パスの持ち主は_自分で書いた部品だけを答える(tmp_path):
    root = project(tmp_path / "own", {}, part("api"), {"id": "web", "stack": ["TS-02"], "bundle": "react-web"})
    assert [tool(root, "owner", f).stdout for f in ("apps/api/go", "src/web/package.json", "docs/a.md")] == ["api\n", "", ""]
    put(tmp_path / "no", {"a": ""})
    assert tool(tmp_path / "no", "owner", "src/web/package.json").stdout == ""


# ---------------------------------------------------------------- 終わりの守り
def stop(root) -> str:
    """終わりの守りの答え（止めなければ空）。道具と hook の写しがある案件で走らせ、入口は main に入った形にする。"""
    out = guard_stop(root, (root / "script/gn/api/test").read_text(encoding="utf-8"))
    return out.get("reason", "") or out.get("systemMessage", "")


M5 = ["0 件", "落ちたのに 0", "途中で切れた XML", "空の XML", "別の試験だけ", "前の結果の写し（ファイルの時刻）", "a.xml という名前のフォルダ", "飛ばした", "何も書かない"]


@pytest.mark.parametrize("name", M5)
def test_終わりの守りは_入口が0で終わっても結果の中身で止める(name, tmp_path):
    row = next(r for r in SPEC["results"]["rows"] if r["id"] == name)
    root = project(tmp_path, SPECS)
    lock(root, "f1")
    assert stop(root) == ""
    put(root, {"script/gn/api/test": writer(row)})
    why = stop(root)
    assert "部品 api" in why and all(c in why for c in row["want"]), why


def test_試験の入口が無い部品に確定した試験があれば_見ていないと知らせる(tmp_path):
    p = part()
    for x in ("test", "results", "red"):
        p["entry"].pop(x, None) if x == "test" else p.pop(x)
    p["absent"]["test"] = "走らせる道具が無い"
    root = project(tmp_path, SPECS, p)
    lock(root, "f1")
    told = stop(root)
    assert "部品 api" in told and ("見ていない" in told or "走らせていない" in told)
