"""外の部品の版は、固定して取る（汎用版の CI と試験）。

外の部品の新しい版が公開される途中に当たると、ファイルがそろっていない版を取りに行って CI が落ちる。
版を決める所は、次の 3 つだけにする。

  - Python の部品: pyproject.toml（直に使う物。`==`）と uv.lock（その先の物まで）。根と payload の 2 組
  - uv 本体: .tool-versions
  - payload/uv.lock は汎用版の CI と試験のための物で、案件には配らない。案件は自分の uv.lock を持ち、自分で版を上げる

案件へ配る workflow の `--with` は、案件の pyproject.toml に無くても動くように版を書く。その版は payload の pyproject.toml と同じにする。

見るのは、workflow・台本・汎用版の試験と管理コマンドが打つ命令の字である。GitHub の Actions（@v4 等の付け札）・apt の部品・
Node の大きい版・npx で呼ぶ道具の先の部品は、ここでは固定していない。
"""
import pathlib
import re
import subprocess
import sys
import tomllib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bin"))
import harness_lib as hl  # noqa: E402

SIDES = {"根": ROOT, "payload": ROOT / "payload"}
UPGRADE = "版を上げるときは pyproject.toml を直して `uv lock` を打ち、uv.lock と一緒にコミットする"


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _direct(side: pathlib.Path) -> list[str]:
    data = tomllib.loads((side / "pyproject.toml").read_text(encoding="utf-8"))
    groups = data.get("dependency-groups", {}).values()
    return [*data["project"].get("dependencies", []), *(d for g in groups for d in g if isinstance(d, str))]


def pins(side: pathlib.Path) -> dict[str, str]:
    return {_norm(d.split("==")[0]): d.split("==")[1].strip() for d in _direct(side) if "==" in d}


def locked(side: pathlib.Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for p in tomllib.loads((side / "uv.lock").read_text(encoding="utf-8"))["package"]:
        out.setdefault(_norm(p["name"]), set()).add(p.get("version", ""))
    return out


def tracked() -> list[str]:
    return subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")


# ---------------------------------------------------------------- lock がある

@pytest.mark.listing
def test_uv_lock_は根と_payload_の両方を置いてある():
    assert {"uv.lock", "payload/uv.lock"} <= set(tracked()), "uv.lock が無いと、CI はそのときの最新の版を取りに行く"


@pytest.mark.listing
@pytest.mark.parametrize("side", SIDES, ids=list(SIDES))
def test_直に使う部品は版を固定し_uv_lock_と同じ(side):
    at = SIDES[side]
    free = [d for d in _direct(at) if "==" not in d]
    assert not free, f"{side}の pyproject.toml に版を固定していない部品がある: {free}"
    lock = locked(at)
    wrong = {n: (v, sorted(lock.get(n, []))) for n, v in pins(at).items() if lock.get(n) != {v}}
    assert not wrong, f"{side}の pyproject.toml と uv.lock の版が違う: {wrong}。{UPGRADE}"


@pytest.mark.listing
@pytest.mark.parametrize("side", SIDES, ids=list(SIDES))
def test_試験を並べて回す部品も_uv_lock_に入っている(side):
    """--with で足す部品は、uv.lock にあれば同じ版が使われる。無ければ、その先の部品が最新の版になる。"""
    missing = {"pytest-xdist", "execnet"} - set(locked(SIDES[side]))
    assert not missing, f"{side}の uv.lock に無い: {sorted(missing)}。{UPGRADE}"


def test_payload_の_uv_lock_は案件へ配らない():
    pdef = hl.payload_def(hl.load_manifest(ROOT), "app")
    shipped = hl.classify(ROOT / "payload", pdef)
    assert "uv.lock" not in [*shipped["sync"], *shipped["template"]]


# ---------------------------------------------------------------- 取り方の検査

def sources() -> list[pathlib.Path]:
    """命令を打つ所。workflow・台本・汎用版の試験と管理コマンド。"""
    keep = re.compile(r"^((payload|payload-infra)/)?\.github/(workflows|actions)/.+\.ya?ml$|^(payload|payload-infra)/tools/.+\.sh$|"
                      r"^(bin|tests/harness)/.+\.(py|sh)$")
    return [ROOT / f for f in tracked() if keep.match(f) and f != "tests/harness/test_pinned_fetches.py"]


# 命令でなく、試験の材料として書いてある字（ファイル・行の中の字・理由）
DATA = (
    ("tests/harness/test_dev_skills.py", "HEAVY_FAST=1 timeout 60 uv run --with pytest-xdist", "守りの hook に読ませる命令の例。打たない"),
    ("tests/harness/test_stack_run_real.py", '"dependency_commands": ["npm install", "go get"]', "定義に書く、依存を変える命令の名前の一覧。打たない"),
    ("tests/harness/test_conform_real.py", '"dependency_commands": ["pip install"]', "定義に書く、依存を変える命令の名前の一覧。打たない"),
)

_VERSION = r"(==\d[\w.]*|@\d+\.\d+\.\d+[\w.-]*)"


def unpinned(text: str, allowed: dict[str, str], variables: dict[str, str] | None = None) -> list[str]:
    """版を固定していない取り方（1 行の命令）。allowed は --with に書いてよい版。"""
    out: list[str] = []
    if text.lstrip().startswith("#"):
        return out
    # Python の試験が引数の列で渡す形（"--with", "x"）も、命令の字にそろえる
    line = re.sub(r"""["']\s*,\s*f?["']""", " ", text)
    for m in re.finditer(r"""(?<![\w-])(--with|--with-editable|--with-requirements)[= ]+["']?([^\s"';|&)]+)""", line):
        option, spec = m.group(1), m.group(2)
        name, sep, version = spec.partition("==")
        if option != "--with" or not sep:
            out.append(f"{option} {spec}: 版が無い（`--with 名前==版` で書く）")
        elif "{" not in version and allowed.get(_norm(name)) != version:
            out.append(f"--with {spec}: pyproject.toml の版（{allowed.get(_norm(name), '無い')}）と違う")
    for m in re.finditer(r"(?<![\w./-])(uvx|pipx|uv tool (?:run|install)|pip3? install|uv pip install|npm exec|pnpm dlx|yarn dlx)(?![\w-])([^;|&\n]*)", line):
        if not re.search(_VERSION, m.group(2)):
            out.append(f"{m.group(1)}: 版が無い")
    for m in re.finditer(r"(?<![\w./-])npm (?:install|i|add)(?![\w-])([^;|&\n]*)", line):
        named = [w for w in m.group(1).split() if not w.startswith("-")]
        if named and not all(re.search(_VERSION, w) for w in named):
            out.append(f"npm install {' '.join(named)}: 版が無い（lock のとおりに入れるときは npm ci）")
    for m in re.finditer(r"(?<![\w./-])npx(?![\w-])((?:\s+-\S+)*)\s+([\"']?\$?\{?[@\w][^\s\"';|&)]*)", line):
        target = m.group(2).strip("\"'")
        if target.startswith("$"):
            target = (variables or {}).get(target.strip("${}"), target)
        if not re.search(_VERSION, target):
            out.append(f"npx {target}: 版が無い")
    return out


def _variables(text: str) -> dict[str, str]:
    return dict(re.findall(r"^\s*([A-Z][A-Z0-9_]*):\s*([@\w][^\s#]*)", text, re.M))


def test_版を固定していない取り方が無い():
    allowed = {side: pins(at) for side, at in SIDES.items()}
    found = []
    for path in sources():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        side = "payload" if rel.startswith("payload") else "根"
        for number, line in enumerate(text.splitlines(), 1):
            if any(rel == f and part in line for f, part, _ in DATA):
                continue
            found += [f"{rel}:{number}: {why}" for why in unpinned(line, allowed[side], _variables(text))]
    assert not found, "版を固定していない取り方がある:\n" + "\n".join(found)


@pytest.mark.parametrize("line", [
    "uv run --with pytest-xdist pytest -q",
    'subprocess.run(["uv", "run", "--with", "pytest-xdist", "pytest"])',
    "uv run --with=pytest-xdist pytest",
    "uv run --with 'pytest-xdist>=3' pytest",
    "uv run --with pytest-xdist==3.0.0 pytest",
    "uv run --with pillow==13.0.0 python a.py",
    "uv run --with-requirements requirements.txt pytest",
    "run: uvx ruff check",
    "pip install pillow",
    "sudo pip3 install -U pip",
    "uv pip install pillow",
    "uv tool install ruff",
    "pipx run black .",
    "npx prettier --check .",
    "npx --yes vercel pull",
    'npx --yes "$CLI" pull',
    "npm install react",
    "npm i -g vercel",
])
def test_検査は版の無い取り方を見つける(line):
    assert unpinned(line, {"pytest-xdist": "3.8.0"}), line


@pytest.mark.parametrize("line", [
    "uv run --with pytest-xdist==3.8.0 pytest -q",
    'subprocess.run(["uv", "run", "--with", f"pytest-xdist=={XDIST}", "pytest"])',
    "uvx ruff@0.9.1 check",
    "pip install pillow==13.0.0",
    'npx --yes "$CLI" pull',
    "npx prettier@3.4.2 --check .",
    "npm ci --no-audit --no-fund",
    "npm install",
    "# uvx ruff は使わない",
])
def test_検査は版を固定した取り方を通す(line):
    assert not unpinned(line, {"pytest-xdist": "3.8.0"}, {"CLI": "vercel@69.5.1"}), line


# ---------------------------------------------------------------- 汎用版の workflow

def harness_workflows() -> list[pathlib.Path]:
    return sorted((ROOT / ".github/workflows").glob("*.yml"))


def test_汎用版の_CI_は_uv_lock_のとおりに入れる():
    """`uv sync` だけだと、pyproject.toml と lock がずれたときに黙って取り直す。--locked はそこで落ちる。"""
    loose = [f"{p.name}: {line.strip()}" for p in harness_workflows() for line in p.read_text(encoding="utf-8").splitlines()
             if re.search(r"(?<![\w-])uv sync(?![\w-])(?!.*--(locked|frozen))", line) and not line.lstrip().startswith("#")]
    assert not loose, "uv sync --locked にする:\n" + "\n".join(loose)


def test_汎用版の_CI_は_uv_の版を固定して入れる():
    text = (ROOT / ".tool-versions").read_text(encoding="utf-8")
    assert re.search(r"^uv \d+\.\d+\.\d+$", text, re.M), ".tool-versions に uv の版を書く"
    loose = []
    for path in harness_workflows():
        for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values():
            loose += [path.name for s in job.get("steps") or [] if str(s.get("uses", "")).startswith("astral-sh/setup-uv@")
                      and (s.get("with") or {}).get("version-file") != ".tool-versions"]
    assert not loose, f"setup-uv に `with: {{version-file: .tool-versions}}` を付ける: {sorted(set(loose))}"


def test_配る_workflow_も_uv_の版を固定して入れる():
    """案件には .tool-versions を配らないので、版は workflow に直に書く。汎用版の版（.tool-versions）を上げたら、ここも同じにする。"""
    version = re.search(r"^uv (\d+\.\d+\.\d+)$", (ROOT / ".tool-versions").read_text(encoding="utf-8"), re.M)[1]
    loose, seen = [], 0
    for path in sorted(ROOT.glob("payload*/.github/workflows/*.yml")):
        for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values():
            for s in job.get("steps") or []:
                if str(s.get("uses", "")).startswith("astral-sh/setup-uv@"):
                    seen += 1
                    if (s.get("with") or {}).get("version") != version:
                        loose.append(str(path.relative_to(ROOT)))
    assert seen and not loose, f"setup-uv に `with: {{version: \"{version}\"}}` を付ける: {sorted(set(loose))}"
