"""技術と置き場所の対応の表を、週 1 回、公式の頁と見直す workflow（tech-fit-recheck.yml）。run の中身を、偽の uv と gh で本当に動かして見る。"""
import json
import os
import pathlib
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
NAME = "tech-fit-recheck.yml"
FLOW = ROOT / ".github/workflows" / NAME


def flow():
    return yaml.safe_load(FLOW.read_text(encoding="utf-8"))


def script(job, key):
    """job の中で、run に key の字がある段の (run, env)。"""
    got, = [s for s in flow()["jobs"][job]["steps"] if key in s.get("run", "")]
    return got["run"], got.get("env") or {}


def fake(tmp_path, name, body):
    p = tmp_path / "bin" / name
    p.parent.mkdir(exist_ok=True)
    p.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
    p.chmod(0o755)


def bash(tmp_path, text, **env):
    base = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HOME": str(tmp_path), "RUNNER_TEMP": str(tmp_path), "LANG": "C.UTF-8",
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"), "GITHUB_OUTPUT": str(tmp_path / "output"), "GITHUB_REPOSITORY": "o/r"}
    return subprocess.run(["bash", "-c", text], cwd=tmp_path, env={**base, **env}, capture_output=True, text=True, encoding="utf-8")


def outputs(tmp_path):
    out, lines = {}, (tmp_path / "output").read_text(encoding="utf-8").splitlines()
    while lines:
        key = lines.pop(0)
        if "<<" in key:
            key, end = key.split("<<")
            n = lines.index(end)
            out[key], lines = "\n".join(lines[:n]), lines[n + 1:]
        else:
            k, _, v = key.partition("=")
            out[k] = v
    return out


def test_週に_1_回_日曜の夜と_手で起動する():
    on = flow()[True]                                                       # YAML の on は真偽値に読まれる
    assert set(on) == {"schedule", "workflow_dispatch"}
    (minute, hour, day, month, week), = [x["cron"].split() for x in on["schedule"]]
    assert (day, month, week) == ("*", "*", "0") and 9 <= int(hour) <= 14 and 0 < int(minute) < 60      # UTC。日本の日曜 18〜23 時台


def test_権限は要る物だけで_外の頁を読む_job_は書けない():
    data = flow()
    assert data["permissions"] == {}
    assert {k: v["permissions"] for k, v in data["jobs"].items()} == {"recheck": {"contents": "read"}, "report": {"issues": "write"}}
    assert all(v["timeout-minutes"] <= 20 for v in data["jobs"].values())
    checkout, = [s for s in data["jobs"]["recheck"]["steps"] if s.get("uses", "").startswith("actions/checkout")]
    assert checkout["with"]["persist-credentials"] is False


def test_案件には配らない():
    for d in ("payload", "payload-infra"):
        assert not list((ROOT / d).rglob(NAME))
    assert NAME not in (ROOT / "payload/.claude/HARNESS.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("code,ok,says", [(0, True, ""), (1, True, ""), (3, True, "確かめられなかった"), (2, False, ""), (70, False, "")])
def test_頁が取れないだけでは赤にせず_道具が動かない時は赤にする(tmp_path, code, ok, says):
    fake(tmp_path, "uv", f"""if [ "$1" = sync ]; then exit 0; fi
echo "$*" >> "{tmp_path}/asked"
echo '見直す行 `x` $(date) $HOME 件'
exit {code}
""")
    text, env = script("recheck", "tech_fit.py recheck")
    p = bash(tmp_path, text, **env)
    assert (p.returncode == 0) == ok, p.stderr
    assert "tech_fit.py recheck" in (tmp_path / "asked").read_text()
    shown = p.stdout + (tmp_path / "summary").read_text(encoding="utf-8")
    assert "見直す行 `x` $(date) $HOME 件" in shown and says in shown and ("確かめられなかった" in shown) == bool(says)
    if ok:
        got = outputs(tmp_path)
        assert got["code"] == str(code) and "見直す行 `x` $(date) $HOME 件" in got["text"]


def test_知らせる_job_は_見直す行か期限がある時だけ動く():
    job = flow()["jobs"]["report"]
    assert job["needs"] in ("recheck", ["recheck"]) and "needs.recheck.outputs.code == '1'" in job["if"]
    assert flow()["jobs"]["recheck"]["outputs"] == {k: f"${{{{ steps.recheck.outputs.{k} }}}}" for k in ("code", "text")}


@pytest.mark.parametrize("found", ["", "12"])
def test_Issue_は同じ題が開いていれば足し_無ければ_1_つ立てる(tmp_path, found):
    fake(tmp_path, "gh", f'printf "%s\\n" "$@" > "{tmp_path}/args.$2"\nif [ "$2" = list ]; then echo "{found}"; exit 0; fi\n'
         f'while [ $# -gt 0 ]; do if [ "$1" = --body-file ]; then cp "$2" "{tmp_path}/body"; fi; shift; done\n')
    text, env = script("report", "gh issue")
    assert "${{" not in text                                                # 頁から来た字を、台本の中へじかに広げない
    bad = "行 `a` $(touch pwned) @someone\n~~~\n" + "あ" * 5000
    p = bash(tmp_path, text, **{**{k: str(v) for k, v in env.items()}, "TEXT": bad, "RUN_URL": "https://example.com/run"})
    assert p.returncode == 0, p.stderr
    done = {x.suffix[1:] for x in tmp_path.glob("args.*")} - {"list"}
    assert done == ({"comment"} if found else {"create"}) and not (tmp_path / "pwned").exists()
    args = (tmp_path / f"args.{done.pop()}").read_text(encoding="utf-8").splitlines()
    assert "o/r" in args and (found in args if found else env["TITLE"] in args)
    body = (tmp_path / "body").read_text(encoding="utf-8")
    assert "https://example.com/run" in body and "$(touch pwned)" in body and len(body) < 65536
    fence = max((x for x in body.splitlines() if set(x) == {"~"}), key=len)
    assert len(fence) > 3 and body.index(fence) < body.index("@someone") < body.rindex(fence)        # 囲みの中なので、@ の名前に知らせが飛ばない


def test_本文は_Issue_の上限に収まる(tmp_path):
    fake(tmp_path, "uv", 'if [ "$1" = sync ]; then exit 0; fi\npython3 -c "print(\'あ\' * 90000)"\nexit 1\n')
    text, env = script("recheck", "tech_fit.py recheck")
    assert bash(tmp_path, text, **env).returncode == 0
    got = outputs(tmp_path)["text"]
    assert 1000 < len(got) <= 30100 and len(got.encode()) < 131072 and json.dumps(got)
