#!/usr/bin/env python3
"""外に出す鍵の置き場と、GitHub の人の承認の設定を確かめる（HARNESS.md「脅威の見方」）。値は出さず、名前と場所だけを出す。

  uv run python tools/publish_keys.py                  # 手元の鍵と、GitHub の environment・secret の設定
                                                       # モードが poc・aws なら、要る secret と変数の名前が登録されているかも
  uv run python tools/publish_keys.py --local          # 手元の鍵だけ（GitHub を読まない）
  uv run python tools/publish_keys.py --target poc     # 確かめる出し先（既定は project.yaml のモード。local なら poc と aws の両方）

secret と変数は名前だけを見る。値を読むのは、秘密でない設定の DEPLOY_APPROVAL（本番の承認の例外。tools/approval_gate.py）だけ。
終了コード: 0 = 問題なし / 1 = 手元に鍵があるか、設定が足りない / 2 = 読めず「未確認」だけがある。
見られる範囲は下の名前とファイルだけ（OS の鍵の保管庫・ほかの道具の設定・組織の secret は見ない）。"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

import approval_gate
import deploy_gate
import gh_rest as GR

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV_KEYS = ("VERCEL_TOKEN", "NEON_API_KEY", "NETLIFY_AUTH_TOKEN", "NGROK_AUTHTOKEN", "NGROK_API_KEY", "CLOUDFLARE_API_TOKEN",
            "FLY_API_TOKEN", "RAILWAY_TOKEN", "FIREBASE_TOKEN", "NPM_TOKEN", "NODE_AUTH_TOKEN", "UV_PUBLISH_TOKEN",
            "TWINE_PASSWORD", "DOCKER_PASSWORD")
PUBLISH_SECRETS = ("VERCEL_TOKEN", "NEON_API_KEY")     # 承認つきの environment にだけ置く secret
TIMEOUT = 5


def _json(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _line(pattern: str):
    return lambda text: re.search(pattern, text, re.M) is not None


# (呼び名, 場所〈{data}・{config} は XDG の置き場。ほかはホームから〉, 鍵があるかの見分け)
FILES = (
    ("Vercel の CLI の認証", ("{data}/com.vercel.cli/auth.json", "Library/Application Support/com.vercel.cli/auth.json",
                          "AppData/Roaming/xdg.data/com.vercel.cli/auth.json", ".vercel/auth.json"),
     lambda t: bool(_json(t).get("token"))),
    ("ngrok の authtoken", ("{config}/ngrok/ngrok.yml", "Library/Application Support/ngrok/ngrok.yml",
                           "AppData/Local/ngrok/ngrok.yml", ".ngrok2/ngrok.yml"),
     _line(r"^\s*(authtoken|api_key)\s*:\s*['\"]?[^\s'\"#$]")),
    ("コンテナのレジストリの認証", (".docker/config.json", "{config}/containers/auth.json"), lambda t: bool(_json(t).get("auths"))),
    ("npm のレジストリの認証", (".npmrc",), _line(r"^[^#;\n]*_(authToken|auth|password)\s*=\s*[^\s$]")),
    ("PyPI の認証", (".pypirc",), _line(r"^\s*password\s*[:=]\s*\S")),
)


def _has(path: pathlib.Path, test) -> bool:
    try:
        return path.is_file() and test(path.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return False


def local_keys(root: pathlib.Path, environ=None) -> list[str]:
    """手元にある、外に出す鍵の名前と場所。"""
    environ = os.environ if environ is None else environ
    home = pathlib.Path(environ.get("HOME") or environ.get("USERPROFILE") or pathlib.Path.home())
    places = {"data": environ.get("XDG_DATA_HOME") or str(home / ".local/share"),
              "config": environ.get("XDG_CONFIG_HOME") or str(home / ".config")}
    found = [f"環境変数 {k}" for k in ENV_KEYS if environ.get(k)]
    for label, paths, test in FILES:
        for p in paths:
            path = home / p.format(**places)
            if _has(path, test):
                found.append(f"{label}（{path}）")
    names = "|".join(ENV_KEYS)
    for path in sorted([*root.glob(".env*"), *root.glob("poc/.env*")]):
        if path.name.endswith((".example", ".sample", ".template")):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        keys = sorted(set(re.findall(rf"^[ \t]*(?:export[ \t]+)?({names})[ \t]*=[ \t]*['\"]?[^\s'\"#$]", text, re.M)))
        if keys:
            found.append(f"{path.relative_to(root).as_posix()} の {'・'.join(keys)}")
    return found


def _api(root: pathlib.Path, path: str, run) -> tuple[dict | None, str]:
    """gh api の読み取り。(中身, 読めなかった理由)。"""
    def via(cmd, cwd, timeout):
        got = run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return got.returncode, got.stdout
    try:
        where = GR.repo(root, via)            # {owner}/{repo} の置き換えは代理の URL で解けない見込み（backlog 353）
        p = run(["gh", "api", f"repos/{where}/{path}"], cwd=root, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, type(e).__name__
    except GR.GhError as e:
        return None, str(e)[:120]
    if p.returncode:
        return None, (p.stderr.strip().splitlines() or ["gh が失敗した"])[0][:120]
    data = _json(p.stdout)
    return (data, "") if data else (None, "応答を読めない")


def _reader(root: pathlib.Path, run):
    """承認の門番（tools/approval_gate.py）の判定に渡す読み取り。path は repos/<owner>/<repo> から始まる。"""
    def read(path: str):
        try:
            p = run(["gh", "api", path], cwd=root, capture_output=True, text=True, timeout=TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, type(e).__name__
        if p.returncode:
            return None, (p.stderr.strip().splitlines() or ["gh が失敗した"])[0][:120]
        data = _json(p.stdout)
        return (data, "") if data else (None, "応答を読めない")
    return read


def _excepted(root: pathlib.Path, name: str, run) -> bool:
    """本番の門番が「承認する人なし」の例外として通す設定か。読む値は、秘密でない設定の DEPLOY_APPROVAL だけ。"""
    def via(cmd, cwd, timeout):
        got = run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return got.returncode, got.stdout
    try:
        repo = GR.repo(root, via)
    except (OSError, subprocess.TimeoutExpired, GR.GhError):
        return False
    read = _reader(root, run)
    value = ""
    for where in (f"environments/{name}/variables", "actions/variables"):   # environment の値が勝つ
        data, _ = read(f"repos/{repo}/{where}/DEPLOY_APPROVAL")
        if data is not None:
            value = str(data.get("value", ""))
            break
    return approval_gate.judge(repo, name, value, read)[0] == approval_gate.EXCEPTED


def environment_names(root: pathlib.Path, target: str | None = None) -> list[str]:
    mode = target or deploy_gate.default_mode(root)
    rows = deploy_gate.environments(root)[0] or []
    out = []
    for t in [mode] if mode in ("poc", "aws") else ["poc", "aws"]:
        env = next((r for r in rows if str(r.get("name", "")).strip().lower() == t), {})
        out.append(deploy_gate.github_needs(t, env)["environment"])
    return out


def github_settings(root: pathlib.Path, target: str | None = None, run=subprocess.run) -> list[tuple[str, str]]:
    """(設定あり・未設定・未確認・注意, 文) の並び。"""
    out = []
    production = environment_names(root, "aws")   # 本番の門番（承認の例外がある）を通る environment
    for name in environment_names(root, target):
        data, why = _api(root, f"environments/{name}", run)
        if data is None:
            out.append(("未確認", f"environment {name}: 読めない（無いか、読む権限が無い）: {why}"))
            continue
        found = approval_gate.has_reviewers(data.get("protection_rules") or [])
        if found is None:
            out.append(("未確認", f"environment {name}: 承認する人の応答の形が違う。GitHub の画面で見る"))
        elif found:
            out.append(("設定あり", f"environment {name}: 人の承認（Required reviewers）"))
            for note in approval_gate.weak_points(data):
                more = "（AI がその人の認証を使うと AI も承認できる）" if note == approval_gate.SELF_REVIEW else ""
                out.append(("注意", f"environment {name}: {note}{more}"))
        elif name in production and _excepted(root, name, run):
            out.append(("注意", f"environment {name}: 承認する人なしで反映する設定（DEPLOY_APPROVAL={approval_gate.EXCEPTION}。"
                              "使える枝は main だけ）"))
        else:
            out.append(("未設定", f"environment {name}: 人の承認（Required reviewers）が無い。承認なしで外に出る"))
        if data.get("deployment_branch_policy") is None:
            out.append(("未設定", f"environment {name}: 使える枝が絞られていない（Deployment branches を main だけにする）"))
        if not found and data.get("can_admins_bypass"):
            out.append(("注意", f"environment {name}: 管理者は承認を飛ばせる"))
    data, why = _api(root, "actions/secrets?per_page=100", run)
    if data is None:
        out.append(("未確認", f"リポジトリの secret の一覧を読めない: {why}"))
    else:
        for s in data.get("secrets") or []:
            if s.get("name") in PUBLISH_SECRETS:
                out.append(("未設定", f"リポジトリの secret {s['name']} がある。承認の無い job からも読める。environment の secret に移して消す"))
    return out


def _names(root: pathlib.Path, path: str, key: str, run) -> tuple[list[str] | None, str]:
    """secret か変数の名前の一覧。--jq で名前だけを受け取り、値はこの道具に入れない。"""
    def via(cmd, cwd, timeout):
        got = run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return got.returncode, got.stdout
    try:
        where = GR.repo(root, via)
        p = run(["gh", "api", "--paginate", f"repos/{where}/{path}", "--jq", f".{key}[].name"],
                cwd=root, capture_output=True, text=True, timeout=TIMEOUT * 3)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, type(e).__name__
    except GR.GhError as e:
        return None, str(e)[:120]
    if p.returncode:
        return None, (p.stderr.strip().splitlines() or ["gh が失敗した"])[0][:120]
    return p.stdout.split(), ""


def github_names(root: pathlib.Path, target: str | None = None, run=subprocess.run) -> list[tuple[str, str]]:
    """デプロイに要る secret と変数の名前が登録されているか。名前は deploy_gate.py と同じ（環境の記録の github が勝つ）。
    モードが local で出し先の指定が無ければ見ない（使わない案件で何も登録していないのはふつう）。組織に置いた物は見ない。"""
    mode = target or deploy_gate.default_mode(root)
    if mode not in ("poc", "aws"):
        return []
    rows = deploy_gate.environments(root)[0] or []
    need = deploy_gate.github_needs(mode, next((r for r in rows if str(r.get("name", "")).strip().lower() == mode), {}))
    name = need["environment"]
    out = []
    if need["secrets"]:
        have, why = _names(root, f"environments/{name}/secrets?per_page=100", "secrets", run)
        if have is None:
            out.append(("未確認", f"environment {name} の secret の名前を読めない: {why}"))
        elif missing := [n for n in need["secrets"] if n not in have]:
            out.append(("未設定", f"environment {name} の secret が足りない: {'・'.join(missing)}"))
        else:
            out.append(("設定あり", f"environment {name} の secret の名前: {'・'.join(need['secrets'])}"))
    if need["vars"]:
        have, why = _names(root, "actions/variables?per_page=30", "variables", run)
        if have is None:
            return out + [("未確認", f"リポジトリの変数の名前を読めない: {why}")]
        missing = [n for n in need["vars"] if n not in have]
        if missing:
            inside = _names(root, f"environments/{name}/variables?per_page=30", "variables", run)[0] or []
            if only := [n for n in missing if n in inside]:
                out.append(("注意", f"environment {name} にだけある変数: {'・'.join(only)}。deploy の最初の job は environment を"
                                  "使わないので読めない。リポジトリの変数に置く"))
            if gone := [n for n in missing if n not in inside]:
                out.append(("未設定", f"リポジトリの変数が足りない（environment {name} の反映で使う）: {'・'.join(gone)}"))
        elif not need["secrets"]:
            out.append(("設定あり", f"リポジトリの変数の名前: {'・'.join(need['vars'])}"))
    return out


def session_lines(root: pathlib.Path, environ=None, run=subprocess.run, mode: str | None = None) -> list[str]:
    """SessionStart に足す行（問題があるときだけ）。GitHub の設定は、モードが poc・aws のときだけ読む。"""
    out = []
    if keys := local_keys(root, environ):
        out.append(f"- 注意: 手元に外に出す鍵がある {len(keys)} 件（{keys[0]} ほか）。置かない（uv run python tools/publish_keys.py）"
                   if len(keys) > 1 else f"- 注意: 手元に外に出す鍵がある（{keys[0]}）。置かない（HARNESS.md「脅威の見方」）")
    mode = mode or deploy_gate.default_mode(root)
    if mode != "local":
        found = github_settings(root, mode, run=run)
        missing, unread = (sum(1 for s, _ in found if s == state) for state in ("未設定", "未確認"))
        if missing or unread:
            out.append(f"- 注意: 外に出す前の人の承認の設定が 未設定 {missing} 件・未確認 {unread} 件（uv run python tools/publish_keys.py）")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    ap.add_argument("--local", action="store_true", help="手元の鍵だけを見る")
    ap.add_argument("--target", choices=("poc", "aws"))
    a = ap.parse_args(argv)
    keys = local_keys(a.root)
    print("## 手元の鍵（置かない決まり）")
    print("\n".join(f"- 警告: {k}" for k in keys) if keys else "- 見つからない（見る範囲はこの道具の先頭の説明）")
    found = [] if a.local else github_settings(a.root, a.target)
    if not a.local:
        print("## GitHub の人の承認と secret の置き場")
        print("\n".join(f"- {state}: {text}" for state, text in found))
        names = github_names(a.root, a.target)
        print("## デプロイに要る secret と変数の名前（値は読まない。組織に置いた物は見ない）")
        print("\n".join(f"- {state}: {text}" for state, text in names) if names
              else "- 見ていない（モードが local。--target poc か aws を付けると見る）")
        found += names
    if keys or any(s == "未設定" for s, _ in found):
        return 1
    return 2 if any(s == "未確認" for s, _ in found) else 0


if __name__ == "__main__":
    sys.exit(main())
