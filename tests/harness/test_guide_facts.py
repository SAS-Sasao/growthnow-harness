"""手引きに写した版・節の名前・表の行が、元の物とそろっている。頁を書き直すと消えやすく、消えても読む人は気づけない。"""
import pathlib
import re
import subprocess
import tomllib

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def page(stem: str) -> str:
    return (ROOT / f"docs/{stem}.md").read_text(encoding="utf-8")


def part(stem: str, heading: str) -> str:
    """見出しから、同じ深さか浅い次の見出しまで。"""
    depth = len(heading) - len(heading.lstrip("#"))
    body = page(stem).split(f"\n{heading}", 1)[1]
    return re.split(rf"\n#{{1,{depth}}} ", body)[0]


@pytest.mark.listing
def test_足す依存の版は_配る_pyproject_と同じ():
    """1 つでも抜けると、同期の後の作り直しと道具のテストが ModuleNotFoundError で落ちる。"""
    dev = tomllib.loads((ROOT / "payload/pyproject.toml").read_text(encoding="utf-8"))["dependency-groups"]["dev"]
    command = re.search(r"uv add --dev ((?:[^\n]*\\\n)*[^\n]*)", part("guide-ops", "### 依存が増えたとき")).group(1)
    assert set(command.replace("\\\n", " ").split()) == set(dev)


def test_増えた依存は_同期のブランチで足してから_マージする():
    """依存が無いと、同期の PR の必須の検査が落ちて、マージに進めない。"""
    body = part("guide-ops", "### 依存が増えたとき")
    order = [body.index(w) for w in ("git switch", "uv add --dev", "tools/render.py", "git add pyproject.toml uv.lock", "git push origin HEAD", "マージする**")]
    assert order == sorted(order)
    steps = part("guide-ops", "## 汎用版を直したとき").split("\n### ")[0]
    assert steps.index("#s-依存が増えたとき") < steps.index("マージする**")


@pytest.mark.listing
def test_同期の_PR_に出る節は_することの表に全部ある():
    source = (ROOT / "bin/sync_projects.py").read_text(encoding="utf-8")
    heads = {h.strip() for h in re.findall(r"### ([^（\\\n{\"]+)", source)} - {""}
    assert len(heads) >= 9, heads
    table = "\n".join(x for x in part("guide-ops", "## 汎用版を直したとき").splitlines() if x.startswith("|"))
    assert not {h for h in heads if h not in table}


def test_権限をゆるめる例は_写さないことと_足した後の条件を書く():
    """同期の PR に出る例の行（W12）を写すと、案件リードが main へマージするようになる。承認者の合格は、足した後も要る（lead_merge.py）。"""
    table = part("guide-ops", "## 汎用版を直したとき").split("| 出る行 | 足すか |", 1)[1].split("\n\n", 1)[0]
    row = next(x for x in table.splitlines() if "W12" in x)
    assert "足さない" in row and "承認者の合格" in row
    assert "承認者の合格が無い" in (ROOT / "payload/tools/lead_merge.py").read_text(encoding="utf-8")


@pytest.mark.listing
def test_Actions_のループに要る_App_は_手引きと配る物で同じことを書く():
    """`build-loop.yml` は `github_token` を渡さないので、Claude の GitHub App が無いと認証で失敗する。secret だけを書くと、入れ忘れる。"""
    workflow = (ROOT / "payload/.github/workflows/build-loop.yml").read_text(encoding="utf-8")
    assert "github_token:" not in workflow
    url = "https://github.com/apps/claude"
    guide = next(x for x in page("guide-start").splitlines() if url in x)
    assert "Claude の GitHub App" in guide and "リポジトリの管理" in guide
    readme = (ROOT / "payload/README.md").read_text(encoding="utf-8").split("\n## Actions に要るもの", 1)[1].split("\n## ", 1)[0]
    skill = (ROOT / ".claude/skills/new-project/SKILL.md").read_text(encoding="utf-8").split("\n## 3. 終わったら", 1)[1]
    places = {"build-loop.yml の先頭の注記": workflow.split("\non:", 1)[0], "案件の README": readme, "new-project の次の手順": skill}
    for name, text in places.items():
        for word in ("Claude の GitHub App", url, "リポジトリの管理者", "入れないと"):
            assert word in text, (name, word)


@pytest.mark.listing
def test_CI_の合格だけで_main_に入ると読める例を_書かない():
    """`lead_merge.py` は、W12 を notify にしても、承認者の合格を求める。「CI 合格なら」だけの例は、承認が要らないと読める。"""
    listed = subprocess.run(["git", "ls-files", "bin", ".claude", "docs/*.md", "payload", "payload-infra"],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    files = [p for p in listed if p.endswith((".py", ".md", ".yaml", ".yml")) and p != "docs/changelog.md"]
    assert "bin/sync_projects.py" in files and "docs/guide-lead.md" in files
    bad = [f"{p}:{n}" for p in files for n, line in enumerate((ROOT / p).read_text(encoding="utf-8").splitlines(), 1)
           if re.search(r"CI ?(の|に)?合格なら", line)]
    assert not bad, bad


@pytest.mark.parametrize("name", ["ci", "nightly", "relayout-e2e"])
def test_汎用版の_CI_の表に_どの_workflow_もある(name):
    assert (ROOT / f".github/workflows/{name}.yml").is_file()
    assert re.search(rf"^\|.*`{name}\.yml`", part("harness-design", "## 13. "), re.M)


def test_配置換えの_E2E_が回る条件は_workflow_と同じ():
    flow = (ROOT / ".github/workflows/relayout-e2e.yml").read_text(encoding="utf-8")
    label = re.search(r"labels\.\*\.name, '([^']+)'", flow).group(1)
    row = next(x for x in part("harness-design", "## 13. ").splitlines() if "relayout-e2e.yml" in x)
    assert f"`{label}`" in row


@pytest.mark.listing
def test_環境に依るテストの目印は_どこで回るかの表に全部ある():
    marks = set(re.findall(r'^\s+"(needs_\w+)":', (ROOT / "payload/tests/conftest.py").read_text(encoding="utf-8"), re.M))
    rows = set(re.findall(r"^\| `(needs_\w+)`", part("harness-design", "### 13.1 "), re.M))
    assert len(marks) >= 4 and rows == marks


@pytest.mark.listing
def test_原本の置き場所の木に_目録のフォルダが全部ある():
    layout = yaml.safe_load((ROOT / "payload/docs/documents.yaml").read_text(encoding="utf-8"))["layout"]
    tree = part("harness-design", "## 4. ")
    for base, subs in layout.items():
        for name in [base.rsplit("/", 1)[-1], *(s for s in subs if s != ".")]:
            assert f"── {name}/" in tree, name
    for name in layout["docs/03-operations"]["."]:
        assert name in tree, name


def test_発注元の様式が合わないときの知らせを_様式の節に書く():
    body = part("deliverable-specs", "## 公的な様式と発注元の様式")
    assert "X1" in body and "警告" in body


def test_クラウドの頁は_案件の_main_に人の承認が要ると書く():
    text = page("guide-cloud")
    assert re.search(r"案件の PR は[^。\n]*人の承認", text)
    for line in text.splitlines():
        if "統括がマージ" in line or "マージは統括" in line:
            assert "汎用版の PR" in line, line


@pytest.mark.parametrize("stem", ["guide-cloud-map", "guide-cloud-map-narrow", "guide-cloud-day", "guide-cloud-day-narrow"])
def test_クラウドの図は_案件の_main_の前に人の承認がある(stem):
    svg = (ROOT / f"docs/img/{stem}.svg").read_text(encoding="utf-8")
    human = re.findall(r'<g class="bx" data-n="[^"]*"><rect class="hum".*?</g>\s*(?=<|$)', svg, re.S)
    assert any("案件" in b and ("承認" in b) for b in human)


# ---------------- 外に出す鍵の置き場と、本番の承認（workflow と道具が正） ----------------

HOWTO = sorted(p.stem for p in (ROOT / "docs").glob("guide-*.md")) + ["runbook", "harness-design"]
KEYS_HEAD = "### GitHub の secret と変数"


def secrets_by_environment(*workflows: str) -> dict[str, set[str]]:
    """environment を使う job が読む secret の名前。"""
    out: dict[str, set[str]] = {}
    for path in workflows:
        for job in yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["jobs"].values():
            env = job.get("environment")
            if env:
                name = env["name"] if isinstance(env, dict) else env
                out.setdefault(name, set()).update(re.findall(r"secrets\.([A-Z_]+)", str(job)))
    return {env: names for env, names in out.items() if names}


REPOS = {"アプリ": ("payload/.github/workflows/poc-deploy.yml", "payload/.github/workflows/deploy.yml"),
         "インフラ": ("payload-infra/.github/workflows/infra-plan.yml", "payload-infra/.github/workflows/infra-apply.yml")}


@pytest.mark.listing
@pytest.mark.parametrize("repo", REPOS)
def test_secret_の表の置く所は_workflow_が使う_environment_と同じ(repo):
    """置き場所が違うと、鍵が渡らず、反映が止まるか plan が飛ぶ。"""
    table = part("guide-start", KEYS_HEAD).split(f"\n**{repo}のリポジトリ**\n", 1)[1].split("\n**", 1)[0]
    rows = [[c.strip() for c in x.strip("|").split("|")] for x in table.splitlines() if x.startswith("| `")]
    want = secrets_by_environment(*REPOS[repo])
    assert want
    for env, names in want.items():
        for name in sorted(names):
            where = [r[2] for r in rows if f"`{name}`" in r[0]]
            assert f"environment `{env}`" in where, (repo, env, name, where)
    lines = part("guide-start", KEYS_HEAD).split("**environment（人の承認の壁）**", 1)[1].splitlines()
    row = next(x for x in lines if x.startswith(f"| {repo} |"))
    assert not [e for e in want if f"`{e}`" not in row], row


def test_本番の承認の例外は_入れる値と_使えないときを書く():
    """承認する人を置けないプランの案件は、この値が無いと本番へ反映できない。公開のリポジトリと非公開の Free では使えない。"""
    value = re.search(r'(?m)^EXCEPTION = "([^"]+)"', (ROOT / "payload/tools/approval_gate.py").read_text(encoding="utf-8")).group(1)
    body = part("guide-start", KEYS_HEAD)
    for word in ("`DEPLOY_APPROVAL`", f"`{value}`", "GitHub Pro・Team", "非公開の GitHub Free", "承認する人を設定できる案件では使わない"):
        assert word in body, word


def test_承認する人が無くても反映されると_読める文は_PoC_だけにある():
    """本番（AWS）の反映は、承認する人が無ければ止まる。承認を待たずに進むのは PoC だけである。"""
    for path in ("payload/.github/workflows/deploy.yml", "payload-infra/.github/workflows/infra-apply.yml"):
        assert "tools/approval_gate.py --environment production" in (ROOT / path).read_text(encoding="utf-8"), path
    stale = re.compile(r"承認を待たず|マージ(?:した)?だけで")
    found = [(stem, x) for stem in HOWTO for x in page(stem).splitlines() if stale.search(x) and not re.search(r"`poc`|PoC", x)]
    assert found == []


def test_足りない_secret_と変数は_publish_keys_が出すと書く():
    """前の版の手引きは「このコマンドでは分からない」と書いていた。今の道具は、足りない名前を出す。"""
    assert "def github_names(" in (ROOT / "payload/tools/publish_keys.py").read_text(encoding="utf-8")
    for stem in HOWTO:
        assert not re.search(r"そろっているかを見ない|登録の漏れは、このコマンドでは分からない", page(stem)), stem
    for body in (part("guide-start", KEYS_HEAD), part("runbook", "### 特定の機能を実装して、テストする")):
        assert "足りない名前" in body


def test_並びの了承の後に足す線の書き方が_手引きと_schemas_にある():
    """`late: true` を知らずに feeds を足すと、了承した関連の図の箱の並びが変わる。"""
    assert 'f.get("late")' in (ROOT / "payload/tools/doc_map.py").read_text(encoding="utf-8")
    schemas = (ROOT / "payload/.claude/skills/req-docs/references/schemas.md").read_text(encoding="utf-8")
    assert "late: true" in schemas.split("\n## 目録の文書の項目", 1)[1].split("\n## ", 1)[0]
    assert "late: true" in part("deliverable-specs", "## 位置づけの図と成果物の関連の図")
