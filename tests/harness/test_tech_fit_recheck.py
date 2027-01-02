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


@pytest.mark.parametrize("code,ok,says", [(0, True, ""), (4, True, ""), (3, True, "確かめられなかった"), (1, False, ""), (2, False, ""), (70, False, "")])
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


@pytest.mark.parametrize("code", [0, 3, 4])
def test_結果の行が無ければ_終わりの値によらず赤にする(tmp_path, code):
    """道具が途中で落ちた。中身の無い知らせを渡さない。"""
    fake(tmp_path, "uv", f'if [ "$1" = sync ]; then exit 0; fi\necho "Traceback" >&2\nexit {code}\n')
    text, env = script("recheck", "tech_fit.py recheck")
    assert bash(tmp_path, text, **env).returncode != 0 and not (tmp_path / "output").exists()


def test_制御文字は_落としてから渡す(tmp_path):
    fake(tmp_path, "uv", 'if [ "$1" = sync ]; then exit 0; fi\nprintf "a × b: x\\r~~~~~~~~~~~~~~~~~~~~\\r@name \\033[31m\\n見直す行 1 件\\n"\nexit 4\n')
    text, env = script("recheck", "tech_fit.py recheck")
    assert bash(tmp_path, text, **env).returncode == 0
    with (tmp_path / "output").open(encoding="utf-8", newline="") as f:
        raw = f.read() + (tmp_path / "summary").read_bytes().decode()
    assert "\r" not in raw and "\x1b" not in raw and "見直す行 1 件" in raw and not any(x.startswith("~") and "name" in x for x in raw.splitlines())


def test_知らせる_job_は_見直す行か期限がある時だけ動く():
    job = flow()["jobs"]["report"]
    assert job["needs"] in ("recheck", ["recheck"]) and "needs.recheck.outputs.code == '4'" in job["if"]
    assert flow()["jobs"]["recheck"]["outputs"] == {k: f"${{{{ steps.recheck.outputs.{k} }}}}" for k in ("code", "text")}


GH = """printf '%s\\n' "$@" > "{d}/args.$2"
case "$2" in
  list) echo "{found}" ;;
  view) cat "{d}/last" 2>/dev/null || true ;;
  *) while [ $# -gt 0 ]; do if [ "$1" = --body-file ]; then cp "$2" "{d}/body"; fi; shift; done ;;
esac
"""


def report(tmp_path, found, text):
    """report の段を動かし、（終わり, した事, 本文）を返す。"""
    for f in ("args.create", "args.comment", "body"):
        (tmp_path / f).unlink(missing_ok=True)
    fake(tmp_path, "gh", GH.format(d=tmp_path, found=found))
    run, env = script("report", "gh issue")
    assert "${{" not in run                                                 # 頁から来た字を、台本の中へじかに広げない
    p = bash(tmp_path, run, **{**{k: str(v) for k, v in env.items()}, "TEXT": text, "RUN_URL": "https://example.com/run"})
    done = [k for k in ("create", "comment") if (tmp_path / f"args.{k}").exists()]
    return p, done, (tmp_path / "body").read_text(encoding="utf-8") if done else ""


@pytest.mark.parametrize("found", ["", "12"])
def test_Issue_は同じ題が開いていれば足し_無ければ_1_つ立てる(tmp_path, found):
    p, done, body = report(tmp_path, found, "行 `a` $(touch pwned) @someone\n~~~\n" + "あ" * 5000)
    assert p.returncode == 0 and done == (["comment"] if found else ["create"]) and not (tmp_path / "pwned").exists(), p.stderr
    args = (tmp_path / f"args.{done[0]}").read_text(encoding="utf-8").splitlines()
    assert "o/r" in args and (found in args if found else script("report", "gh issue")[1]["TITLE"] in args)
    assert "https://example.com/run" in body and "$(touch pwned)" in body and len(body) < 65536
    fence = max((x for x in body.splitlines() if set(x) == {"~"}), key=len)
    assert len(fence) > 3 and body.index(fence) < body.index("@someone") < body.rindex(fence)        # 囲みの中なので、@ の名前に知らせが飛ばない


def test_前の知らせと同じ中身なら足さない(tmp_path):
    _, done, first = report(tmp_path, "", "見直す行 1 件\n")
    assert done == ["create"]
    (tmp_path / "last").write_text(first, encoding="utf-8")                 # 前の知らせ（Issue の本文か、最後のコメント）
    p, done, _ = report(tmp_path, "12", "見直す行 1 件\n")
    assert p.returncode == 0 and done == []
    assert report(tmp_path, "12", "見直す行 2 件\n")[1] == ["comment"]
    (tmp_path / "last").write_text("人が書いたコメント", encoding="utf-8")
    assert report(tmp_path, "12", "見直す行 1 件\n")[1] == ["comment"]
    view, = [x for x in script("report", "gh issue")[0].splitlines() if "--jq" in x and "comments" in x]
    assert "body" in view                                                   # 本文とコメントの両方から、道具が書いた最後の物を探す


@pytest.mark.parametrize("text", ["", "  \n \n"])
def test_中身の無い_Issue_を立てない(tmp_path, text):
    p, done, _ = report(tmp_path, "", text)
    assert p.returncode != 0 and not done


def test_本文は_Issue_の上限に収まる(tmp_path):
    fake(tmp_path, "uv", 'if [ "$1" = sync ]; then exit 0; fi\npython3 -c "print(\'見直す行 1 件\' + \'あ\' * 90000)"\nexit 4\n')
    text, env = script("recheck", "tech_fit.py recheck")
    assert bash(tmp_path, text, **env).returncode == 0
    got = outputs(tmp_path)["text"]
    assert 1000 < len(got) <= 30100 and len(got.encode()) < 131072 and json.dumps(got)
