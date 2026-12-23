"""試しの案件の写しに汎用版を当てる E2E（backlog 123 の成果物の置き場所の組み替え。定義の 6.7）。

通常の CI では回さない（長い）。GROWTHNOW_E2E=1（公開の試しの案件を clone する）か GROWTHNOW_TRIAL_PATH（手元の clone から写す）
を指定したときだけ回る。手元の clone は写すだけで書き換えない。

手順: 写しを作る → 基準の版（GROWTHNOW_BASE_REF。既定 origin/main）の汎用版を同期する（これが「前」）→ 手元の汎用版を同期する
（これが「後」）→ 前と後で検査の結果を比べる → もう一度作り直して差が無いことを見る → 案件の CI の手順（workflow の run:）を回す。

環境変数:
  GROWTHNOW_E2E_SAME_OUTPUT=1  出力を変えない PR で、前と後の成果物が同じ（Office の中の作成日などを除く）ことを失敗にする
  GROWTHNOW_E2E_VISUAL=0       visual_check を回さない
  GROWTHNOW_E2E_JOBS=<n>       案件の pytest を n 並列で回す（手元で短くする。指定しなければ CI と同じ 1 本）
  GROWTHNOW_E2E_REPORT=<path>  結果の表（PR の本文に貼る Markdown）を書く
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import zipfile

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TRIAL_URL = "https://github.com/SAS-Sasao/growthnow-trial-app.git"
BASE_REF = os.environ.get("GROWTHNOW_BASE_REF", "origin/main")
ENABLED = os.environ.get("GROWTHNOW_E2E") == "1" or bool(os.environ.get("GROWTHNOW_TRIAL_PATH"))

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not ENABLED, reason="GROWTHNOW_E2E=1 か GROWTHNOW_TRIAL_PATH のときだけ回す")]

REPORT: list[str] = []
INNER_TMP: list[str] = []
JOBS = int(os.environ.get("GROWTHNOW_E2E_JOBS") or 0)


def sh(cmd, cwd: pathlib.Path, check: bool = True, timeout: int = 3600) -> subprocess.CompletedProcess:
    # 汎用版の venv と、外側の pytest の印を案件に持ち込まない
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTEST_CURRENT_TEST")}
    if INNER_TMP:   # 中で回す pytest が、外側の一時ディレクトリ（写し）を片付けないように分ける
        env["PYTEST_DEBUG_TEMPROOT"] = INNER_TMP[0]
    for k, v in {"GIT_AUTHOR_NAME": "e2e", "GIT_AUTHOR_EMAIL": "e2e@example.invalid",
                 "GIT_COMMITTER_NAME": "e2e", "GIT_COMMITTER_EMAIL": "e2e@example.invalid"}.items():
        env.setdefault(k, v)
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, shell=isinstance(cmd, str),
                       executable="/bin/bash" if isinstance(cmd, str) else None)
    if check and r.returncode != 0:
        raise AssertionError(f"{cmd} が失敗（終了コード {r.returncode}）\n{(r.stdout + r.stderr)[-4000:]}")
    return r


def note(line: str) -> None:
    REPORT.append(line)
    print(line, flush=True)


def content_digest(path: pathlib.Path) -> str:
    """ファイルの中身の指紋。Office は中の部品ごとに見て、作成日などのプロパティと生成器の指紋は除く。"""
    h = hashlib.sha256()
    if path.suffix in (".pptx", ".xlsx", ".docx"):
        with zipfile.ZipFile(path) as z:
            for n in sorted(z.namelist()):
                if n.startswith("docProps/"):
                    continue
                h.update(n.encode() + z.read(n))
    else:
        h.update(path.read_bytes())
    return h.hexdigest()


def outputs(project: pathlib.Path) -> dict[str, str]:
    out = project / "deliverables"
    return {p.relative_to(out).as_posix(): content_digest(p) for p in out.rglob("*") if p.is_file()}


def checks(project: pathlib.Path, tmp: pathlib.Path, label: str) -> dict:
    """render --check・spec_check・build_pages とリンク切れ。"""
    r = sh(["uv", "run", "python", "tools/render.py", "--check"], project, check=False)
    s = sh(["uv", "run", "python", "tools/spec_check.py"], project, check=False)
    site = tmp / f"site-{label}"
    sh(["uv", "run", "python", "tools/build_pages.py", "--main", "deliverables", "--out", str(site)], project)
    links = sh(["uv", "run", "python", str(ROOT / "payload/tools/site_links.py"), str(site)], project, check=False)   # openpyxl は案件の venv
    m = re.search(r"リンク切れ (\d+) 件", links.stdout)
    assert m, links.stdout + links.stderr
    codes = sorted(re.findall(r"^(?:エラー|ERROR)[^A-Z]*([A-Z]+\d+)", s.stdout, re.M))
    return {"check_rc": r.returncode, "check": r.stdout.strip().splitlines(), "spec_rc": s.returncode, "spec_codes": codes,
            "broken": int(m.group(1)), "links": links.stdout, "site": site}


def sync(harness: pathlib.Path, project: pathlib.Path) -> str:
    r = sh([sys.executable, str(harness / "bin/sync_projects.py"), "--harness", str(harness), "--path", str(project), "--no-pr"], ROOT)
    sh(["uv", "sync"], project)
    return r.stdout


def workflow_steps(project: pathlib.Path, name: str) -> list[str]:
    """案件の workflow の run: のうち、手元で回せるもの（GitHub の式・gh・apt を使わないもの）。"""
    wf = yaml.safe_load((project / ".github/workflows" / name).read_text(encoding="utf-8"))
    out = []
    for job in wf["jobs"].values():
        for step in job.get("steps") or []:
            run = step.get("run")
            if run and "${{" not in run + str(step.get("env") or "") and not re.search(r"(^|\s)(gh|apt-get|sudo)\s", run):
                out.append(run)
    return out


@pytest.fixture(scope="module")
def trial(tmp_path_factory):
    """写しを作り、基準の版を同期して「前」の状態にする。"""
    tmp = tmp_path_factory.mktemp("relayout-e2e")
    project = tmp / "trial"
    (tmp / "inner-tmp").mkdir()
    INNER_TMP.append(str(tmp / "inner-tmp"))
    src = os.environ.get("GROWTHNOW_TRIAL_PATH") or TRIAL_URL
    r = sh(["git", "clone", "-q", "--no-hardlinks", src, str(project)], tmp, check=False)
    if r.returncode != 0:
        pytest.skip(f"試しの案件を clone できない: {r.stderr.strip()[-300:]}")
    if os.environ.get("GROWTHNOW_TRIAL_PATH"):   # 手元の clone からは、そこが最後に取り込んだリモートの main を写す
        if sh(["git", "fetch", "-q", src, "refs/remotes/origin/main"], project, check=False).returncode == 0:
            sh(["git", "checkout", "-q", "-B", "main", "FETCH_HEAD"], project)
    # render は GitHub の URL から原本へのリンクを作るので、origin は本物の URL にする（このテストは push しない）
    sh(["git", "remote", "set-url", "origin", TRIAL_URL], project)
    base = tmp / "base-harness"
    sh(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(base)], tmp)
    ref = sh(["git", "rev-parse", BASE_REF], ROOT).stdout.strip()
    sh(["git", "checkout", "-q", "--detach", ref], base)
    note(f"- 試しの案件: {sh(['git', 'log', '-1', '--format=%h'], project).stdout.strip()}・基準の版: {BASE_REF}（{ref[:7]}）")
    sync(base, project)
    before_commit = sh(["git", "rev-parse", "HEAD"], project).stdout.strip()
    yield {"tmp": tmp, "project": project, "before_commit": before_commit}
    report = os.environ.get("GROWTHNOW_E2E_REPORT")
    if report:
        pathlib.Path(report).write_text("### E2E（試しの案件の写し）\n\n" + "\n".join(REPORT) + "\n", encoding="utf-8")


@pytest.fixture(scope="module")
def synced(trial):
    """手元の版を同期し、前と後の検査の結果と、中身が変わった成果物を返す。"""
    project, tmp = trial["project"], trial["tmp"]
    before, files_before = checks(project, tmp, "before"), outputs(project)
    text = sync(ROOT, project)
    after, files_after = checks(project, tmp, "after"), outputs(project)
    note(f"- 同期: {next((x for x in text.splitlines() if 'ファイルを別のコミットにした' in x or '成果物の差は無い' in x), '作り直し無し')}")
    note(f"- render --check: 前 {before['check_rc']} → 後 {after['check_rc']}")
    note(f"- spec_check: エラー 前 {len(before['spec_codes'])} → 後 {len(after['spec_codes'])}")
    note(f"- _site のリンク切れ: 前 {before['broken']} → 後 {after['broken']}")
    added, gone = sorted(set(files_after) - set(files_before)), sorted(set(files_before) - set(files_after))
    changed = sorted(k for k in set(files_before) & set(files_after) if files_before[k] != files_after[k])
    note(f"- 成果物: {len(files_before)} → {len(files_after)} 件（増えた {len(added)}・消えた {len(gone)}・中身が変わった {len(changed)}。"
         "Office の作成日などは比べない）")
    for k in (added + gone + changed)[:20]:
        note(f"  - {k}")
    return {"before": before, "after": after, "added": added, "gone": gone, "changed": changed}


def test_同期の前後で検査が悪くならない(synced):
    before, after = synced["before"], synced["after"]
    assert after["check_rc"] == 0, after["check"]
    assert len(after["spec_codes"]) <= len(before["spec_codes"]), (before["spec_codes"], after["spec_codes"])
    assert after["broken"] <= before["broken"], after["links"]
    if os.environ.get("GROWTHNOW_E2E_SAME_OUTPUT") == "1":
        diff = synced["added"] + synced["gone"] + synced["changed"]
        assert not diff, ("出力を変えない PR なのに成果物が変わった", diff[:20])


def test_Pages_に出さないものが_site_に無い(synced):
    site = synced["after"]["site"]
    bad = [p.relative_to(site).as_posix() for p in site.rglob("*") if any(x.startswith("_") for x in p.relative_to(site).parts)]
    assert not bad, bad[:20]


def test_もう一度作り直しても差が出ない(trial, synced):
    project = trial["project"]
    sh(["uv", "run", "python", "tools/render.py", "--office-fit", "off"], project, check=False)
    dirty = sh(["git", "status", "--porcelain", "--", "deliverables"], project).stdout
    note(f"- 2 回目の render の差: {len(dirty.splitlines())} 件")
    assert not dirty, dirty[:2000]


def failed_ids(text: str) -> list[str]:
    return sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+)", text, re.M)))


def test_案件の_CI_の手順が通る(trial, synced):
    project = trial["project"]
    failed = []
    for name in ("ci.yml", "spec-check.yml"):
        for run in workflow_steps(project, name):
            last = run.strip().splitlines()[-1]
            cmd = run
            if JOBS and last == "uv run pytest -q":
                cmd = run.replace(last, f"uv run --with pytest-xdist pytest -q -n {JOBS}")
            r = sh(cmd, project, check=False, timeout=7200)
            note(f"- {name}: `{cmd.strip().splitlines()[-1][:60]}` → {r.returncode}")
            if r.returncode != 0:
                ids = failed_ids(r.stdout)
                for i in ids[:20]:
                    note(f"  - 失敗: {i}")
                failed.append((name, cmd, ids, (r.stdout + r.stderr)[-1500:]))
    if failed:   # 基準の版でも落ちる手順・テストは、この変更のせいではない
        base = trial["tmp"] / "before-copy"
        shutil.copytree(project, base, symlinks=True, ignore=shutil.ignore_patterns(".venv"))
        sh(["git", "checkout", "-q", "-f", trial["before_commit"]], base)
        sh(["git", "clean", "-qfd"], base)
        sh(["uv", "sync"], base)
        new = []
        for name, cmd, ids, log in failed:
            old = [i for i in ids if (base / i.split("::")[0]).is_file()]
            if ids and len(old) == len(ids):   # 落ちたテストだけを基準の版で回す
                again = sh(["uv", "run", "pytest", "-q", *ids], base, check=False)
                extra = sorted(set(ids) - set(failed_ids(again.stdout)))
            elif ids:
                extra = sorted(set(ids) - set(old))   # 基準の版に無いテストが落ちた
            else:
                extra = [cmd] if sh(cmd, base, check=False).returncode == 0 else []
            note(f"  - {name}: 基準の版では通る失敗 {len(extra)} 件")
            if extra:
                new.append((name, extra, log))
    assert not (failed and new), new


@pytest.mark.skipif(os.environ.get("GROWTHNOW_E2E_VISUAL") == "0", reason="GROWTHNOW_E2E_VISUAL=0")
def test_変わった文書の見かけに致命が無い(trial, synced):
    """中身が変わった文書だけを見る（道具を変えた PR で --changed-from を使うと全部になり、1 時間を超えるため）。"""
    project = trial["project"]
    files = [str(project / "deliverables" / k) for k in synced["added"] + synced["changed"]
             if k.rsplit(".", 1)[-1] in ("html", "pptx", "xlsx", "docx") and not any(x.startswith("_") for x in k.split("/")[:-1])]
    if not files:
        note("- visual_check: 中身が変わった文書は無いので、回していない")
        return
    r = sh(["uv", "run", "python", "tools/visual_check.py", "--engine", "libreoffice", "--files", *files,
            "--out", str(trial["tmp"] / "visual")], project, check=False, timeout=10800)
    fatal = [x for x in r.stdout.splitlines() if x.startswith("致命")]
    note(f"- visual_check（中身が変わった {len(files)} 文書）: 終了コード {r.returncode}・致命 {len(fatal)} 行")
    assert r.returncode == 0, "\n".join(fatal[:40]) or r.stdout[-3000:]


@pytest.mark.usefixtures("synced")
def test_移し替えの道具があれば_移して戻せる(trial):
    """前の構成の写し（同期の前のコミット）に migrate を途中で止めて掛け、--undo で全部戻ることを見る。PR-3 から回る。"""
    if not (ROOT / "payload/tools/deliverable_paths.py").is_file() \
            or "def migrate(" not in (ROOT / "payload/tools/deliverable_paths.py").read_text(encoding="utf-8"):
        pytest.skip("移し替えの道具（deliverable_paths.migrate）はまだ無い（PR-3 で足す）")
    project = trial["project"]
    copy = trial["tmp"] / "undo-copy"
    shutil.copytree(project, copy, symlinks=True, ignore=shutil.ignore_patterns(".venv"))
    sh(["git", "checkout", "-q", "-f", trial["before_commit"]], copy)
    shutil.copy(ROOT / "payload/tools/deliverable_paths.py", copy / "tools/deliverable_paths.py")
    shutil.copy(ROOT / "payload/docs/documents.yaml", copy / "docs/documents.yaml")
    sh(["uv", "sync"], copy)
    before = {p.relative_to(copy).as_posix(): content_digest(p) for p in (copy / "deliverables").rglob("*") if p.is_file()}
    stop = ("import os, sys; sys.path.insert(0, 'tools'); import deliverable_paths as D; real = os.replace; n = [0]\n"
            "def failing(a, b):\n    n[0] += 1\n    if n[0] > 40: raise SystemExit('途中で止めた')\n    real(a, b)\n"
            "D.os.replace = failing\nD.main(['migrate'])")
    assert sh(["uv", "run", "python", "-c", stop], copy, check=False).returncode != 0
    sh(["uv", "run", "python", "tools/deliverable_paths.py", "migrate", "--undo"], copy)
    after = {p.relative_to(copy).as_posix(): content_digest(p) for p in (copy / "deliverables").rglob("*") if p.is_file()}
    after.pop("deliverables/_移動の記録.yaml", None)
    assert after == before
