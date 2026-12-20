"""インフラのリポジトリの道具の確かめ（payload-infra/tools/tool_check.py）と、アプリのリポジトリのデプロイの門番との版の突き合わせ。
ネットワークには出ない（入れる処理は、承認・Actions・署名の確かめの止め方だけを見る）。"""
from __future__ import annotations

import importlib.util
import pathlib
import re
import shutil
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
INFRA = ROOT / "payload-infra"
APP = ROOT / "payload"


def _load(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tc = _load("tool_check", INFRA / "tools" / "tool_check.py")
dg = _load("deploy_gate_for_harness", APP / "tools" / "deploy_gate.py")


def fake(found: dict):
    """道具の名前 → 版（None は無い）。"""
    def probe(name, **_):
        v = found.get(name)
        return {"path": f"/x/{name}" if v else None, "version": v if v != "?" else None}
    return probe


ALL_OK = {"aws": "2.44.0", "terraform": "1.9.8", "node": "24.24.0", "vercel": "69.5.1", "neonctl": "9.22.2"}


def test_check_all_ok_and_tools_per_env():
    assert tc.check("all", probe_fn=fake(ALL_OK))["ok"]
    assert [r["tool"] for r in tc.check("aws", probe_fn=fake(ALL_OK))["rows"]] == ["aws", "terraform"]
    assert [r["tool"] for r in tc.check("poc", probe_fn=fake(ALL_OK))["rows"]] == ["terraform", "node", "vercel", "neonctl"]


@pytest.mark.parametrize("tool,ver,state", [
    ("aws", None, "missing"), ("aws", "1.33.0", "old"), ("aws", "2.40.0", "warn"),
    ("terraform", "1.8.5", "old"), ("terraform", "1.10.0", "warn"),
    ("node", "20.19.0", "old"), ("vercel", "70.0.0", "old"), ("neonctl", "?", "old"),
])
def test_judge_states(tool, ver, state):
    res = tc.check("all", probe_fn=fake({**ALL_OK, tool: ver}))
    row = next(r for r in res["rows"] if r["tool"] == tool)
    assert row["state"] == state
    assert res["ok"] == (state in ("ok", "warn"))
    if state in ("missing", "old"):
        act = row["action"]
        assert ("人が" in act) if tool == "node" else (f"install --tool {tool} --yes" in act)


def test_ci_does_not_install_and_skips_cli_for_vercel_neon():
    res = tc.check("poc", ci=True, probe_fn=fake({"terraform": "1.9.8"}))
    assert [r["tool"] for r in res["rows"]] == ["terraform"] and res["ok"]
    res = tc.check("aws", ci=True, probe_fn=fake({"terraform": "1.9.8"}))
    row = next(r for r in res["rows"] if r["tool"] == "aws")
    assert not res["ok"] and "install" not in row["action"] and "runner" in row["action"]


def test_auth_only_looks_at_names_and_stops():
    res = tc.check("poc", auth=True, probe_fn=fake(ALL_OK), environ={})
    assert not res["ok"] and {a["tool"] for a in res["auth"]} == {"vercel", "neonctl"}
    assert "人が用意する" in tc.report(res)
    res = tc.check("poc", auth=True, probe_fn=fake(ALL_OK), environ={"VERCEL_TOKEN": "x", "NEON_API_KEY": "y"})
    assert res["ok"]


def test_plan_says_what_where_and_how_without_sudo(tmp_path):
    items = tc.plan("all", h=tmp_path, machine="x86_64", probe_fn=fake({"node": "24.0.0"}))
    by = {i["tool"]: i for i in items}
    assert set(by) == {"aws", "terraform", "vercel", "neonctl"}
    assert "awscli-exe-linux-x86_64-2.44.0.zip" in by["aws"]["from"] and "FB5DB77F" in by["aws"]["verify"]
    assert f"-i {tmp_path}/.local/aws-cli -b {tmp_path}/.local/bin" in by["aws"]["where"]
    assert "terraform_1.9.8_linux_amd64.zip" in by["terraform"]["from"] and "checksum" in by["terraform"]["verify"]
    assert "npm audit signatures" in by["vercel"]["verify"]
    src = (INFRA / "tools" / "tool_check.py").read_text(encoding="utf-8")
    assert not re.search(r"[\"']sudo[\"' ]", src)   # コマンドの引数に sudo を置かない（説明の文には出てよい）


def test_install_needs_approval_and_refuses_in_ci(tmp_path):
    with pytest.raises(SystemExit, match="承認"):
        tc.install("terraform", yes=False, h=tmp_path, environ={})
    with pytest.raises(SystemExit, match="Actions"):
        tc.install("terraform", yes=True, h=tmp_path, environ={"GITHUB_ACTIONS": "true"})
    with pytest.raises(SystemExit, match="人が入れる"):
        tc.install("node", yes=True, h=tmp_path, environ={})


def test_unzip_keeps_mode_and_blocks_escape(tmp_path):
    import zipfile
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as zf:
        info = zipfile.ZipInfo("aws/install")
        info.external_attr = (0o100755 << 16)
        zf.writestr(info, "#!/bin/sh\n")
    tc.unzip(z, tmp_path / "out")
    assert (tmp_path / "out" / "aws" / "install").stat().st_mode & 0o111
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil", "x")
    with pytest.raises(RuntimeError, match="外へ出る"):
        tc.unzip(bad, tmp_path / "out2")


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg が無い")
@pytest.mark.parametrize("tool", ["aws", "terraform"])
def test_embedded_keys_match_pinned_fingerprints(tool, tmp_path):
    t = tc.TOOLS[tool]
    gh = tmp_path / "g"
    gh.mkdir(mode=0o700)
    env = {"GNUPGHOME": str(gh), "PATH": "/usr/bin:/bin"}
    subprocess.run(["gpg", "--batch", "--import", str(tc.KEYS / t["key"])], env=env, capture_output=True, check=True)
    out = subprocess.run(["gpg", "--batch", "--with-colons", "--fingerprint"], env=env, capture_output=True, text=True).stdout
    assert t["fingerprint"] in re.findall(r"^fpr:+([0-9A-F]{40}):", out, re.M)


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg が無い")
def test_gpg_verify_rejects_unsigned_data(tmp_path):
    data, sig = tmp_path / "x.zip", tmp_path / "x.zip.sig"
    data.write_bytes(b"not signed")
    sig.write_bytes(b"not a signature")
    w1, w2 = tmp_path / "w1", tmp_path / "w2"
    w1.mkdir()
    w2.mkdir()
    with pytest.raises(RuntimeError, match="止めた"):
        tc.gpg_verify(tc.KEYS / "aws-cli.asc", tc.TOOLS["aws"]["fingerprint"], sig, data, w1)
    with pytest.raises(RuntimeError, match="指紋"):
        tc.gpg_verify(tc.KEYS / "aws-cli.asc", "0" * 40, sig, data, w2)


def test_terraform_pin_matches_workflows_and_required_version():
    pin = tc.TOOLS["terraform"]["pin"]
    for wf in ("infra-plan.yml", "infra-apply.yml"):
        text = (INFRA / ".github" / "workflows" / wf).read_text(encoding="utf-8")
        assert set(re.findall(r"terraform_version:\s*([\d.]+)", text)) == {pin}
        assert "tools/tool_check.py check" in text and "--ci" in text
    for main in INFRA.glob("envs/*/main.tf"):
        req = re.search(r'required_version\s*=\s*">=\s*([\d.]+)"', main.read_text()).group(1)
        assert tc.vtuple(tc.TOOLS["terraform"]["min"]) >= tc.vtuple(req)


def test_app_deploy_gate_uses_same_vercel_pin_and_node_min():
    assert dg.VERCEL_VERSION == tc.TOOLS["vercel"]["pin"]
    assert tc.vtuple(dg.NODE_MIN) == tc.vtuple(tc.TOOLS["node"]["min"])
    wf = yaml.safe_load((APP / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8"))
    assert wf["jobs"]["poc"]["env"]["VERCEL_CLI"] == dg.VERCEL_CLI
