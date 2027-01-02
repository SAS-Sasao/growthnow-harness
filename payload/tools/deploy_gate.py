#!/usr/bin/env python3
"""deploy_gate — 実装チームのデプロイのモードのフェーズゲート（AI を使わないプログラム。オーナー指示 2026-12-20）。

実装チーム（/build-loop）のデプロイ先は 3 つのモードで決める（既定は local）:
  local  ローカルで実施まで。テストとエビデンスを手元で取り、どこにも出さない（いつも通る）
  poc    Vercel + Neon の簡易デプロイまで。インフラのチームが PoC の環境（Vercel のプロジェクト・Neon・秘密情報）を用意していること
  aws    AWS へのデプロイ。インフラのチームが AWS の環境を構築し、反映の記録を残していること。無ければ**強制的に止める**

用意済みかの判定の材料（AI の判断に任せない）:
  1. アプリのリポジトリの docs/00-project/environments.yaml（環境の記録。インフラのチームが反映のたびに書く）に、
     そのモードの環境があり、状態が「反映済」で、URL・反映日・IaC の版・インフラのリポジトリの反映の記録がある
  2. aws は project.yaml の infra_repo（インフラのリポジトリ）がある
  3. Actions（--ci）では、環境の記録の github に書いた vars・secrets が、workflow から渡された環境変数に入っている（空でない）
  4. Actions（--ci）では、デプロイに使う道具がある: poc は Node.js 22 以上と npx（Vercel CLI は版を固定して npx で呼ぶ。VERCEL_CLI）、
     aws は AWS CLI v2（runner の image に入っている前提。入れずに版だけ見る）。手元のモードの判定では見ない（デプロイは Actions だけが行う）

使い方:
  python tools/deploy_gate.py check --target aws            # 止まるなら終了コード 1 と、先にやること
  python tools/deploy_gate.py check --target aws --ci       # Actions: vars・secrets の有無も見る
  python tools/deploy_gate.py check --target poc --ci --no-secrets   # environment を使わない job（secret は読めない）
  python tools/deploy_gate.py check --issue-body body.md     # Issue の本文の「デプロイ先: aws」を読む（無ければ local）
  python tools/deploy_gate.py smoke --target aws [--url URL] [--out evidence.json]   # 疎通を確かめ、エビデンス（URL・版・結果）を出す
    期待する番号（環境の記録の health_status。200〜299。既定 200）と、本文の手がかり（health_text。無ければ、出したはずのコミット）の両方を見る。
    本文のコミットが出したはずの物と違えば「落ちた」（前の版が動いている）。凍結の版は前の版の本文にも出るので数えない。
    200 のまま本文で異常を返す health は見分けられない（異常なら 200 以外を返すか、health_text を書く）。
    別の URL へ転送されたら「落ちた」。何を見るかが決まらない・URL が無いときは「確かめていない」（合格にしない）
終了コード: check は通れば 0・止めれば 1。smoke は疎通が通れば 0・落ちるか確かめていなければ 1。
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV_FILE = "docs/00-project/environments.yaml"
MODES = ("local", "poc", "aws")
UNSURE = "確かめていない"   # 疎通の結果。合格にも不合格にも数えず、終了コードは 1
UNVERSIONED = "通った（版は未確認）"   # 手がかりの語は合ったが、本文に出したコミットが無い。終了コードは 3（合格の 0・不合格の 1 と分ける）。aws では使わず UNSURE にする
CLUE_MIN = 3                 # 本文の手がかり（health_text）の最短の文字数
BODY_LIMIT = 1_000_000       # 疎通で読む本文の上限（バイト）
DEFAULT_MODE = "local"
READY = "反映済"
STATUSES = ("未構築", "構築中", READY, "止めた")
# 環境ごとの名前と、Actions に要るものの既定（環境の記録の github に書けばそちらが勝つ）。名前は仮（infra の README と同じ）
LABEL = {"poc": "PoC（Vercel + Neon）", "aws": "AWS"}
INFRA_ENV = {"poc": "poc", "aws": "aws"}   # インフラのチームの --env の値
DEFAULT_GITHUB = {
    "poc": {"environment": "poc", "vars": ["VERCEL_ORG_ID", "VERCEL_PROJECT_ID", "NEON_PROJECT_ID"],
            "secrets": ["VERCEL_TOKEN", "NEON_API_KEY"]},
    "aws": {"environment": "production", "vars": ["AWS_DEPLOY_ROLE_ARN"], "secrets": []},
}
REQUIRED = [("url", "URL"), ("applied_on", "反映日"), ("iac_version", "IaC の版"), ("infra_run", "インフラのリポジトリの反映の記録")]
# デプロイに使う道具（インフラのリポジトリの tools/tool_check.py の固定の版と同じにする。汎用版のテストが突き合わせる）
VERCEL_VERSION = "69.5.1"
VERCEL_CLI = f"vercel@{VERCEL_VERSION}"   # workflow deploy は npx --yes で毎回この版を呼ぶ
NODE_MIN = "22.0.0"                       # Vercel CLI の npm の版が Node.js 22 以上を求める（https://vercel.com/docs/cli）
TOOL_LABEL = {"node": "Node.js", "npx": "npx", "aws": "AWS CLI v2"}
ISSUE_RE = re.compile(r"デプロイ先\s*[:：]\s*`?\s*(local|poc|aws)\b", re.I)


def _load_yaml(path: pathlib.Path):
    import source_yaml as yaml
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def environments(root: pathlib.Path) -> tuple[list[dict] | None, str | None]:
    """環境の記録の行と、読めなかった理由。"""
    p = root / ENV_FILE
    if not p.exists():
        return None, f"環境の記録（{ENV_FILE}）が無い"
    try:
        d = _load_yaml(p)
    except Exception as e:  # 壊れた YAML は止める理由として返す
        return None, f"環境の記録（{ENV_FILE}）を読めない（{type(e).__name__}）"
    rows = d.get("environments") if isinstance(d, dict) else None
    if not isinstance(rows, list):
        return None, f"環境の記録（{ENV_FILE}）に environments の一覧が無い"
    return [r for r in rows if isinstance(r, dict)], None


def infra_repo(root: pathlib.Path) -> str:
    p = root / "project.yaml"
    if not p.exists():
        return ""
    try:
        d = _load_yaml(p)
    except Exception:
        return ""
    v = _s(((d or {}).get("project") or {}).get("infra_repo"))
    return "" if v.startswith("{{") else v


def default_mode(root: pathlib.Path) -> str:
    """project.yaml の run.deploy（無ければ local）。"""
    p = root / "project.yaml"
    try:
        v = _s((((_load_yaml(p) or {}).get("run") or {}) if p.exists() else {}).get("deploy")).lower()
    except Exception:
        v = ""
    return v if v in MODES else DEFAULT_MODE


def mode_from_issue(text: str, default: str = DEFAULT_MODE) -> str:
    """Issue の本文の「デプロイ先: aws」。書いていなければ既定の local。"""
    m = ISSUE_RE.search(text or "")
    return m.group(1).lower() if m else default


def github_needs(target: str, env: dict) -> dict:
    g = env.get("github") if isinstance(env.get("github"), dict) else {}
    base = DEFAULT_GITHUB.get(target, {})
    return {"environment": _s(g.get("environment")) or base.get("environment", ""),
            "vars": [str(x) for x in (g.get("vars") if isinstance(g.get("vars"), list) else base.get("vars", []))],
            "secrets": [str(x) for x in (g.get("secrets") if isinstance(g.get("secrets"), list) else base.get("secrets", []))]}


def _vt(v: str | None) -> tuple:
    n = [int(x) for x in re.findall(r"\d+", v or "")[:3]]
    return tuple(n + [0] * (3 - len(n))) if n else ()


def probe_tool(name: str) -> str | None:
    """道具の版（無ければ None。npx は在れば "ok"）。"""
    import shutil
    exe = shutil.which(name)
    if not exe:
        return None
    if name == "npx":
        return "ok"
    args = {"node": ["--version"], "aws": ["--version"]}[name]
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"(?:aws-cli/|v)?(\d+\.\d+\.\d+)", (r.stdout or "") + (r.stderr or ""))
    return m.group(1) if m else None


def tool_missing(target: str, probe=probe_tool) -> list[str]:
    """Actions でデプロイに使う道具の足りないもの（人が読む文）。"""
    out = []
    if target == "poc":
        v = probe("node")
        if not v or _vt(v) < _vt(NODE_MIN):
            out.append(f"Node.js が {NODE_MIN} 以上でない（{v or '無い'}）。workflow の setup-node の版を確かめる（{VERCEL_CLI} が求める）")
        if not probe("npx"):
            out.append(f"npx が無い（{VERCEL_CLI} を呼べない）")
    elif target == "aws":
        v = probe("aws")
        if not v or _vt(v) < (2,):
            out.append(f"AWS CLI v2 が無い（{v or '無い'}）。runner の image に入っている前提が崩れた。workflow で版を固定して入れる step を足す")
    return out


def check(root: pathlib.Path, target: str, ci: bool = False, environ: dict | None = None, probe=probe_tool,
          secrets: bool = True) -> dict:
    """{target, ok, missing, env, hint}。missing は足りないものの文（人が読む）。"""
    environ = os.environ if environ is None else environ
    if target not in MODES:
        return {"target": target, "ok": False, "missing": [f"知らないデプロイのモード「{target}」（使えるもの: {'・'.join(MODES)}）"],
                "env": None, "hint": ""}
    if target == "local":
        return {"target": target, "ok": True, "missing": [], "env": None,
                "hint": "ローカルで実施まで（テストとエビデンスを手元で取り、どこにも出さない）"}
    missing: list[str] = []
    repo = infra_repo(root)
    if target == "aws" and not repo:
        missing.append("インフラのリポジトリが無い（project.yaml の infra_repo が空）。汎用版の /new-project でインフラのリポジトリを作る")
    rows, why = environments(root)
    env = None
    if rows is None:
        missing.append(why or "環境の記録が無い")
    else:
        env = next((r for r in rows if _s(r.get("name")).lower() == target), None)
        if env is None:
            missing.append(f"環境の記録に {LABEL[target]} の環境（name: {target}）が無い")
    if env is not None:
        st = _s(env.get("status"))
        if (st[:-1] if st.endswith("済み") else st) != READY:   # 前の「反映済み」の記録も通す
            missing.append(f"{LABEL[target]} の環境の状態が「{st or '空'}」（「{READY}」になっていない）")
        for k, label in REQUIRED:
            if not _s(env.get(k)):
                missing.append(f"{LABEL[target]} の環境の{label}（{k}）が空")
        url = _s(env.get("url"))
        if url and not url.startswith("https://"):
            missing.append(f"{LABEL[target]} の環境の URL が https:// で始まらない（{url}）")
        if wrong := status_wanted(env)[1]:
            missing.append(wrong)
    if ci:
        need = github_needs(target, env or {})
        for kind in ("vars", "secrets") if secrets else ("vars",):
            for name in need[kind]:
                if not _s(environ.get(name)):
                    missing.append(f"GitHub の {'変数' if kind == 'vars' else 'secret'} {name} が無い（environment「{need['environment']}」か"
                                   "リポジトリに置く。インフラのチームが用意する）")
        missing += tool_missing(target, probe)
    where = f"インフラのリポジトリ（{repo}）" if repo else "インフラのリポジトリ"
    hint = (f"先に{where}で `/infra-team --env {INFRA_ENV[target]}` を回して {LABEL[target]} の環境を"
            f"{'構築' if target == 'aws' else '用意'}し、反映の記録をこのリポジトリの {ENV_FILE} に書いてもらう"
            "（状態「反映済」・URL・反映日・IaC の版・反映の記録）。用意ができてから、もう一度デプロイのモードを選ぶ")
    return {"target": target, "ok": not missing, "missing": missing, "env": env, "hint": hint if missing else ""}


def message(res: dict) -> str:
    t = res["target"]
    if res["ok"]:
        if t == "local":
            return f"デプロイのモード: local。{res['hint']}"
        env = res.get("env") or {}
        return (f"デプロイのモード: {t}。{LABEL.get(t, t)} の環境は用意済み（URL {env.get('url')}・反映日 {env.get('applied_on')}・"
                f"IaC の版 {env.get('iac_version')}）。デプロイに進んでよい")
    lines = [f"止めた: デプロイのモード {t} の環境がまだ用意されていない。"
             + (f"AWS へのデプロイは、インフラのチームが AWS の環境を構築するまで進めない。" if t == "aws" else ""),
             "足りないもの:"]
    lines += [f"- {m}" for m in res["missing"]]
    if res.get("hint"):
        lines.append(f"先にやること: {res['hint']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 疎通とエビデンス
def _git(root: pathlib.Path, *a) -> str:
    r = subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def app_version(root: pathlib.Path) -> dict:
    """デプロイしたアプリの版: 最新の凍結の版（spec/vN）とコミット。"""
    tags = _git(root, "tag", "--list", "spec/v*", "--sort=-v:refname").splitlines()
    return {"spec": tags[0] if tags else "", "commit": _git(root, "rev-parse", "--short", "HEAD")}


def _has(body: str, text: str) -> bool:
    """本文に手がかりの語があるか。HTML・JSON での書き換えも読む。数字で始まる・終わる語は、続きの数字（rev-2 と rev-20）に当てない。"""
    left, right = r"(?<!\d)" if text[0].isdigit() else "", r"(?!\.?\d)" if text[-1].isdigit() else ""
    return any(re.search(left + re.escape(c) + right, body) for c in (text, html.escape(text), json.dumps(text)[1:-1]))


# 本文でコミットに付く名前（commit・git_sha・commitHash・revision など）と値。previousCommit のように、前に語の付く名前と、日付（20261231）は数えない
NAMED_COMMIT = re.compile(r"(?i)(?<![\w-])((?:git[_-]?)?(?:commit|sha|revision)(?:[_-]?(?:hash|sha|id|ref))?)\b\W{1,5}(?:<\w+>)?(?!20\d{6}\b)([0-9a-f]{7,40})\b")


def _version(body: str, app: dict) -> tuple[bool, str]:
    """(本文に出したはずのコミットがあるか, コミットの名前で書いてある別のコミット「名前 が 値」)。省く長さの違いは同じと読む。
    revision は DB の改版の番号（Alembic など）の名前でもあるので、出したはずのコミットがほかに無いときだけ見る。
    凍結の版（spec/vN）は、同じ版のまま出し直した前の本文にも出るので、手がかりにしない。"""
    commit = (app.get("commit") or "").lower()
    if not commit:
        return False, ""

    def same(x: str) -> bool:
        return x.startswith(commit) or commit.startswith(x)

    found = re.findall(r"(?<![\w-])[0-9a-f]{7,40}(?![\w-])", body.lower())
    here = any(map(same, found))
    return here, next((f"{name} が {x[:12]}" for name, x in NAMED_COMMIT.findall(body)
                       if not same(x.lower()) and not (here and "revision" in name.lower())), "")


def status_wanted(env: dict) -> tuple[int | None, str]:
    """(疎通で期待する番号, 設定の誤り)。404 や 500 を合格にする書き方は受けない。"""
    raw = _s(env.get("health_status")) or "200"
    if not re.fullmatch(r"2\d\d", raw):
        return None, f"環境の記録の health_status は 200〜299 だけ（{raw}）"
    return int(raw), ""


def judge(status: int, body: str, env: dict, app: dict) -> tuple[str, str]:
    """応答の (結果, 注記)。番号と本文の手がかりの両方が合ったときだけ「通った」。"""
    want, wrong = status_wanted(env)
    if want is None:
        return UNSURE, f"設定の誤り: {wrong}"
    if status != want:
        return "落ちた", f"応答の番号が {status}（期待は {want}）"
    same, other = _version(body, app)
    if other:            # ほかに正しいコミットや手がかりの語があっても、前の版が動いている
        return "落ちた", f"本文の {other}（出したはずの版は {app.get('commit')}）。前の版が動いている"
    text = _s(env.get("health_text"))
    if text and len(text) < CLUE_MIN:
        return UNSURE, f"環境の記録の health_text（{text}）が短く、どの頁にも当たる。{CLUE_MIN} 文字以上の語にする"
    if text:
        if not _has(body, text):
            return "落ちた", f"本文に手がかり「{text}」が無い（別の頁が返っている）"
        if same:
            return "通った", ""
        unseen = "本文に出したはずのコミットが無いので、前の版が動いたままかは見ていない"
        if _s(env.get("name")).lower() == "aws":
            return UNSURE, f"{unseen}。aws では、health の本文に出したコミット（commit）を必ず出す"
        return UNVERSIONED, unseen
    if same:
        return "通った", ""
    return UNSURE, (f"番号は {status} だが、本文に出したはずのコミットが無く、このアプリの今の版が動いているか分からない"
                    "（案件の名前はエラーの頁にも、凍結の版は前の版の本文にも出るので数えない）。"
                    "本文にコミットを出すか、環境の記録の health_text に、正しく動いているときだけ本文に出る語を書く")


def smoke(root: pathlib.Path, target: str, url: str | None = None, timeout: float = 15.0, opener=None) -> dict:
    """デプロイの後の疎通。URL（+ 環境の記録の health のパス）に GET し、番号と本文を judge で見る。エビデンスの dict を返す。"""
    env = None
    if target in ("poc", "aws"):
        rows, _ = environments(root)
        env = next((r for r in rows or [] if _s(r.get("name")).lower() == target), None)
    base = _s(url) or _s((env or {}).get("url"))
    health = _s((env or {}).get("health"))
    full = base.rstrip("/") + ("/" + health.lstrip("/") if health else "") if base else ""
    ev = {"target": target, "url": full, "checked_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
          "app": app_version(root), "iac_version": _s((env or {}).get("iac_version")),
          "applied_on": _s((env or {}).get("applied_on")), "status": None, "result": "落ちた", "note": ""}
    if target == "local":
        ev.update(result="対象外", note="local はデプロイしない（疎通は手元の docker compose のヘルスチェックで見る）")
        return ev
    if not full:
        ev.update(result=UNSURE, note="URL が無いので疎通を見ていない（環境の記録の url か --url を渡す。URL の無いバッチなどは、別の手で動いたことを確かめて記録する）")
        return ev
    try:
        op = opener or urllib.request.urlopen
        with op(urllib.request.Request(full, headers={"User-Agent": "growthnow-deploy-gate"}), timeout=timeout) as r:
            ev["status"], body, at = int(getattr(r, "status", 200)), r.read(BODY_LIMIT), r.geturl()
    except urllib.error.HTTPError as e:
        ev["status"], body, at = int(e.code), e.read(BODY_LIMIT), e.geturl()
    except Exception as e:  # 届かない: 落ちたとして記録する（握り潰さない）
        ev["note"] = f"届かない（{type(e).__name__}: {e}）"
        return ev
    if at and at != full and status_wanted(env or {})[0]:
        ev["note"] = f"{at} へ転送された（入口の頁などの応答で、確かめたい頁ではない）。環境の記録の url・health を、転送されない先にする"
        return ev
    ev["result"], ev["note"] = judge(ev["status"], body.decode("utf-8", "replace"), env or {}, ev["app"])
    return ev


def evidence_md(ev: dict) -> str:
    """PR の本文・実行の記録に貼るエビデンスの表（人が読む）。"""
    app = ev.get("app") or {}
    rows = [("デプロイのモード", ev.get("target")), ("URL", ev.get("url") or "—"),
            ("アプリの版", " / ".join(x for x in (app.get("spec"), app.get("commit")) if x) or "—"),
            ("インフラの版（IaC）", ev.get("iac_version") or "—"), ("環境の反映日", ev.get("applied_on") or "—"),
            ("確かめた日時", ev.get("checked_at")), ("応答", ev.get("status") if ev.get("status") is not None else "—"),
            ("結果", ev.get("result")), ("注記", ev.get("note") or "—")]
    return "| 項目 | 値 |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="デプロイのモードのフェーズゲート")
    c.add_argument("--target", choices=MODES)
    c.add_argument("--issue-body", help="Issue の本文のファイル（「デプロイ先: aws」を読む。--target が勝つ）")
    c.add_argument("--ci", action="store_true", help="GitHub の vars・secrets の有無も見る（workflow が環境変数で渡す）")
    c.add_argument("--no-secrets", action="store_true",
                   help="secret の有無は見ない（environment の secret は、その environment を使う job でしか読めない）")
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("smoke", help="デプロイの後の疎通とエビデンス")
    s.add_argument("--target", choices=MODES, required=True)
    s.add_argument("--url", help="環境の記録の URL の代わり（Vercel のプレビューの URL など）")
    s.add_argument("--out", help="エビデンスの JSON を書くファイル")
    s.add_argument("--md", action="store_true", help="エビデンスを表（Markdown）で出す")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    if a.cmd == "check":
        target = a.target
        if not target and a.issue_body:
            target = mode_from_issue(pathlib.Path(a.issue_body).read_text(encoding="utf-8"), default_mode(root))
        res = check(root, target or default_mode(root), ci=a.ci, secrets=not a.no_secrets)
        if a.json:
            print(json.dumps({k: v for k, v in res.items() if k != "env"} | {"message": message(res)}, ensure_ascii=False))
        else:
            print(message(res))
        return 0 if res["ok"] else 1
    ev = smoke(root, a.target, a.url)
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(ev, ensure_ascii=False, indent=2), encoding="utf-8")
    print(evidence_md(ev) if a.md else json.dumps(ev, ensure_ascii=False))
    return 3 if ev["result"] == UNVERSIONED else 0 if ev["result"] in ("通った", "対象外") else 1


if __name__ == "__main__":
    sys.exit(main())
