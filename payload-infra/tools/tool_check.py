#!/usr/bin/env python3
"""tool_check — インフラのチームの道具の確かめと用意（AI を使わないプログラム。標準ライブラリだけで動く。オーナー指示 2026-12-20）。

道具（版は固定。下の TOOLS）:
  aws        AWS CLI v2（aws の環境）。手元に無ければ公式の版つきの zip を、署名（PGP）を確かめてから利用者の場所に入れる
  terraform  Terraform（両方の環境）。公式の zip を、SHA256SUMS の署名と checksum を確かめてから利用者の場所に入れる
  node       Node.js（poc の環境。Vercel CLI が 22 以上を求める）。このスクリプトは入れない（人が nvm などで入れる）
  vercel     Vercel CLI（npm の vercel。poc の環境）
  neonctl    Neon CLI（npm の neonctl。neon と neonctl の 2 つの名前が入る。poc の環境）
  vercel と neonctl は専用の場所に npm で版を固定して入れ、`npm audit signatures` で registry の署名を確かめてから ~/.local/bin につなぐ

決まり:
  - sudo を使わない。入れる先は利用者の場所（~/.local/aws-cli・~/.local/share/terraform・~/.local/share/infra-tools/npm、コマンドは ~/.local/bin）
  - 入れるのは `install --yes` のときだけ（Skill が先に `plan` を人に見せて AskUserQuestion で承認を取る。人がいないなら入れずに止める）
  - Actions（GITHUB_ACTIONS か CI が true）では入れない。版だけ確かめる（AWS CLI と Node は runner に入っている。Terraform は workflow の setup-terraform が入れる。
    Vercel CLI・Neon CLI と、それに要る Node.js はインフラの workflow では使わないので見ない）
  - 認証（aws configure・SSO・OIDC・vercel login・neon login）はしない。秘密情報を書かない・読まない。`--auth` は環境変数の名前の有無だけを見る

使い方:
  python3 tools/tool_check.py check --env aws|poc|all [--ci] [--auth] [--json]   # 足りなければ終了コード 1 と、やること
  python3 tools/tool_check.py plan --env aws|poc|all                              # 何をどこへ入れるか（人に見せる）
  python3 tools/tool_check.py install --tool aws|terraform|vercel|neonctl --yes   # 入れる（人の承認の後だけ）
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
KEYS = pathlib.Path(__file__).resolve().parent / "keys"
ENVS = ("aws", "poc")

# 版と出典（公式の文書の原文を curl で確かめた。2026-12-20）
TOOLS: dict[str, dict] = {
    "aws": {
        "label": "AWS CLI v2", "pin": "2.44.0", "min": "2.0.0", "envs": ("aws",),
        "cmd": ["aws", "--version"], "re": r"aws-cli/(\d+\.\d+\.\d+)",
        "ci": "runner", "install": "aws",
        "doc": "https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html",
        "doc_versions": "https://docs.aws.amazon.com/cli/latest/userguide/getting-started-version.html",
        "key": "aws-cli.asc", "fingerprint": "FB5DB77FD5C118B80511ADA8A6310ACC4672475C",
        "why_min": "v1 は使わない（v2 と同じ aws の名前）",
    },
    "terraform": {
        "label": "Terraform", "pin": "1.9.8", "min": "1.9.0", "envs": ("aws", "poc"),
        "cmd": ["terraform", "version"], "re": r"Terraform v(\d+\.\d+\.\d+)",
        "ci": "setup", "install": "terraform",
        "doc": "https://developer.hashicorp.com/well-architected-framework/operational-excellence/verify-hashicorp-binary",
        "key": "hashicorp.asc", "fingerprint": "C874011F0AB405110D02105534365D9472D7468F",
        "why_min": "envs/*/main.tf の required_version（>= 1.9）",
    },
    "node": {
        "label": "Node.js", "pin": None, "min": "22.0.0", "envs": ("poc",),
        "cmd": ["node", "--version"], "re": r"v(\d+\.\d+\.\d+)",
        "ci": "skip", "install": None,
        "doc": "https://vercel.com/docs/cli",
        "why_min": "Vercel CLI の npm の版が Node.js 22 以上を求める（Neon CLI は 20.19.0 以上）",
    },
    "vercel": {
        "label": "Vercel CLI", "pin": "69.5.1", "min": "69.5.1", "envs": ("poc",),
        "cmd": ["vercel", "--version"], "re": r"(\d+\.\d+\.\d+)",
        "ci": "skip", "install": "npm", "npm": "vercel", "bins": ("vercel", "vc"),
        "doc": "https://vercel.com/docs/cli",
        "why_min": "版を固定する（ほかの版で動くかは確かめていない）",
    },
    "neonctl": {
        "label": "Neon CLI", "pin": "9.22.2", "min": "9.22.2", "envs": ("poc",),
        "cmd": ["neonctl", "--version"], "re": r"(\d+\.\d+\.\d+)",
        "ci": "skip", "install": "npm", "npm": "neonctl", "bins": ("neonctl", "neon"),
        "doc": "https://neon.com/docs/reference/cli-install",
        "why_min": "版を固定する（ほかの版で動くかは確かめていない）",
    },
}
# 入れるのに要る道具（無ければ人が入れる）
PREREQ = {"aws": ("curl", "gpg"), "terraform": ("curl", "gpg"), "npm": ("npm",)}
# 認証の環境変数（名前は公式の文書の原文で確かめた。値は読まない）
AUTH = {
    "aws": {"names": ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_ROLE_ARN"),
            "how": "AWS の認証（手元は aws configure sso などで人が設定する。Actions は OIDC で vars の AWS_ROLE_ARN）"},
    "vercel": {"names": ("VERCEL_TOKEN",),
               "how": "Vercel のトークン（手元は vercel login か環境変数 VERCEL_TOKEN。Actions は secrets から渡す）"},
    "neonctl": {"names": ("NEON_API_KEY",),
                "how": "Neon の API キー（手元は neon login か環境変数 NEON_API_KEY。Actions は secrets から渡す）"},
}


def home() -> pathlib.Path:
    return pathlib.Path(os.environ.get("HOME") or pathlib.Path.home())


def places(h: pathlib.Path | None = None) -> dict:
    h = h or home()
    return {"bin": h / ".local" / "bin", "aws": h / ".local" / "aws-cli",
            "terraform": h / ".local" / "share" / "terraform", "npm": h / ".local" / "share" / "infra-tools" / "npm"}


def in_ci(environ: dict | None = None) -> bool:
    e = os.environ if environ is None else environ
    return any(str(e.get(k, "")).lower() == "true" for k in ("GITHUB_ACTIONS", "CI"))


def vtuple(v: str | None) -> tuple:
    n = [int(x) for x in re.findall(r"\d+", v or "")[:3]]
    return tuple(n + [0] * (3 - len(n))) if n else ()


def arch(machine: str | None = None) -> str | None:
    m = (machine or platform.machine()).lower()
    return {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(m)


# ---------------------------------------------------------------- 確かめる
def probe(name: str, run=subprocess.run, which=shutil.which, h: pathlib.Path | None = None) -> dict:
    """道具の場所と版。利用者の場所（~/.local/bin）を先に見る。"""
    t = TOOLS[name]
    mine = places(h)["bin"] / t["cmd"][0]
    exe = str(mine) if mine.exists() else which(t["cmd"][0])
    if not exe:
        return {"path": None, "version": None}
    try:
        r = run([exe, *t["cmd"][1:]], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return {"path": exe, "version": None}
    m = re.search(t["re"], (r.stdout or "") + (r.stderr or ""))
    return {"path": exe, "version": m.group(1) if m else None}


def wanted(env: str, ci: bool) -> list[str]:
    envs = ENVS if env == "all" else (env,)
    names = [n for n, t in TOOLS.items() if set(t["envs"]) & set(envs)]
    return [n for n in names if not (ci and TOOLS[n]["ci"] == "skip")]


def judge(name: str, found: dict, ci: bool) -> dict:
    """1 つの道具の状態: ok・warn（動くが固定の版と違う）・missing・old（足りない・違う）。"""
    t = TOOLS[name]
    v = found.get("version")
    row = {"tool": name, "label": t["label"], "pin": t["pin"], "min": t["min"], "path": found.get("path"), "version": v}
    if not found.get("path"):
        row["state"] = "missing"
    elif not v:
        row["state"] = "old"
        row["why"] = "版を読めない"
    elif vtuple(v) < vtuple(t["min"]):
        row["state"] = "old"
        row["why"] = f"{t['min']} 以上が要る（{t['why_min']}）"
    elif t["pin"] and v != t["pin"]:
        row["state"] = "old" if t["min"] == t["pin"] else "warn"
        row["why"] = f"固定の版は {t['pin']}"
    else:
        row["state"] = "ok"
    if row["state"] in ("missing", "old"):
        if ci:
            row["action"] = {"runner": "runner の image に入っている前提が崩れた。workflow で版を入れる step を足すか、runner の image を確かめる",
                             "setup": "workflow の setup-terraform の版を確かめる"}.get(t["ci"], "")
        elif t["install"] is None:
            row["action"] = f"人が {t['label']} {t['min']} 以上を入れる（nvm など。このスクリプトは入れない）"
        else:
            row["action"] = f"python3 tools/tool_check.py install --tool {name} --yes（人の承認の後）"
    return row


def auth_rows(env: str, environ: dict | None = None) -> list[dict]:
    """認証の環境変数の名前の有無だけを見る（値は読まない・出さない）。"""
    e = os.environ if environ is None else environ
    envs = ENVS if env == "all" else (env,)
    out = []
    for name, a in AUTH.items():
        if not set(TOOLS[name]["envs"]) & set(envs):
            continue
        have = [n for n in a["names"] if str(e.get(n, "")).strip()]
        out.append({"tool": name, "ok": bool(have), "names": list(a["names"]), "how": a["how"]})
    return out


def check(env: str = "all", ci: bool = False, auth: bool = False, probe_fn=probe, environ: dict | None = None) -> dict:
    rows = [judge(n, probe_fn(n), ci) for n in wanted(env, ci)]
    res = {"env": env, "ci": ci, "rows": rows, "auth": auth_rows(env, environ) if auth else []}
    res["ok"] = all(r["state"] in ("ok", "warn") for r in rows) and all(a["ok"] for a in res["auth"])
    return res


def report(res: dict) -> str:
    st = {"ok": "合う", "warn": "動く（版が違う）", "missing": "無い", "old": "足りない"}
    lines = [f"道具の確かめ（環境: {res['env']}{'・Actions' if res['ci'] else ''}）", "",
             "| 道具 | 固定の版 | 見つかった版 | 状態 | やること |", "|---|---|---|---|---|"]
    for r in res["rows"]:
        note = r.get("why", "")
        act = r.get("action", "")
        lines.append(f"| {r['label']} | {r['pin'] or (r['min'] + ' 以上')} | {r['version'] or '—'} | {st[r['state']]}"
                     f"{'（' + note + '）' if note else ''} | {act or '—'} |")
    for a in res["auth"]:
        if not a["ok"]:
            lines.append(f"- 認証が無い: {a['how']}。このスクリプトは設定しない（人が用意する）")
    lines.append("")
    lines.append("通った" if res["ok"] else "止めた: 上の「やること」を済ませてから、もう一度確かめる")
    return "\n".join(lines)


# ---------------------------------------------------------------- 入れる
def aws_urls(ver: str, a: str) -> dict:
    zip_ = f"https://awscli.amazonaws.com/awscli-exe-linux-{a}-{ver}.zip"
    return {"zip": zip_, "sig": zip_ + ".sig"}


def terraform_urls(ver: str, a: str) -> dict:
    tf = {"x86_64": "amd64", "aarch64": "arm64"}[a]
    base = f"https://releases.hashicorp.com/terraform/{ver}/terraform_{ver}"
    return {"zip": f"{base}_linux_{tf}.zip", "sums": f"{base}_SHA256SUMS", "sig": f"{base}_SHA256SUMS.sig",
            "zipname": f"terraform_{ver}_linux_{tf}.zip"}


def plan(env: str = "all", h: pathlib.Path | None = None, machine: str | None = None, probe_fn=probe) -> list[dict]:
    """入れる必要のある道具ごとに: 何を・どこから・どう確かめ・どこへ。人に見せる。"""
    p = places(h)
    a = arch(machine)
    out = []
    for n in wanted(env, False):
        row = judge(n, probe_fn(n), False)
        if row["state"] in ("ok", "warn"):
            continue
        t = TOOLS[n]
        item = {"tool": n, "label": t["label"], "version": t["pin"] or f"{t['min']} 以上", "doc": t["doc"]}
        if t["install"] is None:
            item.update({"how": "人が入れる（このスクリプトは入れない）", "where": "—", "verify": "—"})
        elif t["install"] == "npm":
            item.update({"from": f"npm の registry（{t['npm']}@{t['pin']}）",
                         "verify": "npm audit signatures（registry の署名）",
                         "where": f"{p['npm']}（コマンドは {p['bin']} に {'・'.join(t['bins'])}）"})
        elif a is None or (machine is None and platform.system() != "Linux"):
            item.update({"how": "この OS・CPU は未対応。公式の手順で人が入れる", "where": "—", "verify": "—"})
        elif t["install"] == "aws":
            u = aws_urls(t["pin"], a)
            item.update({"from": u["zip"], "verify": f"PGP の署名（{u['sig']}。鍵の指紋 {t['fingerprint']}。鍵は tools/keys/{t['key']}）",
                         "where": f"{p['aws']}（コマンドは {p['bin']}/aws。./aws/install -i {p['aws']} -b {p['bin']}）"})
        elif t["install"] == "terraform":
            u = terraform_urls(t["pin"], a)
            item.update({"from": u["zip"], "verify": f"SHA256SUMS の PGP の署名（鍵の指紋 {t['fingerprint']}。鍵は tools/keys/{t['key']}）と checksum",
                         "where": f"{p['terraform']}/{t['pin']}/terraform（コマンドは {p['bin']}/terraform）"})
        out.append(item)
    return out


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} が失敗した: {(r.stderr or r.stdout).strip()[:400]}")
    return r


def _fetch(url: str, dest: pathlib.Path) -> None:
    _run(["curl", "-fsSL", "--max-time", "600", "-o", str(dest), url])


def gpg_verify(key: pathlib.Path, fingerprint: str, sig: pathlib.Path, data: pathlib.Path, work: pathlib.Path) -> None:
    """一時の鍵束に鍵を入れ、指紋が固定のものと合い、署名が正しい（GOODSIG・VALIDSIG）ことを確かめる。"""
    gh = work / "gnupg"
    gh.mkdir(mode=0o700)
    env = {**os.environ, "GNUPGHOME": str(gh)}
    _run(["gpg", "--batch", "--import", str(key)], env=env)
    fprs = re.findall(r"^fpr:+([0-9A-F]{40}):", _run(["gpg", "--batch", "--with-colons", "--fingerprint"], env=env).stdout, re.M)
    if fingerprint not in fprs:
        raise RuntimeError(f"鍵の指紋が固定のもの（{fingerprint}）と合わない")
    r = subprocess.run(["gpg", "--batch", "--status-fd", "1", "--verify", str(sig), str(data)], capture_output=True, text=True, env=env)
    st = r.stdout
    valid = [ln.split() for ln in st.splitlines() if ln.startswith("[GNUPG:] VALIDSIG ")]
    by_key = any(fingerprint in (f[2], f[-1]) for f in valid)   # 署名した鍵（副鍵）か、その主鍵の指紋
    if r.returncode != 0 or "[GNUPG:] GOODSIG" not in st or not by_key:
        why = "鍵の期限が切れている" if "EXPKEYSIG" in st else "署名を確かめられない"
        raise RuntimeError(f"{data.name} の{why}。入れずに止めた")


def unzip(z: pathlib.Path, dest: pathlib.Path, only: tuple[str, ...] = ()) -> None:
    """zip を展開する（unzip のコマンドが無くてよい）。実行の権限と symlink を保つ。外へ出るパスは止める。"""
    import stat
    import zipfile
    dest = dest.resolve()
    with zipfile.ZipFile(z) as zf:
        for info in zf.infolist():
            if only and info.filename not in only:
                continue
            out = (dest / info.filename).resolve()
            if dest != out and dest not in out.parents:
                raise RuntimeError(f"{z.name} に外へ出るパスがある（{info.filename}）。入れずに止めた")
            mode = info.external_attr >> 16
            if info.is_dir():
                out.mkdir(parents=True, exist_ok=True)
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            if stat.S_ISLNK(mode):
                if out.is_symlink() or out.exists():
                    out.unlink()
                out.symlink_to(zf.read(info).decode())
                continue
            out.write_bytes(zf.read(info))
            if mode & 0o777:
                out.chmod(mode & 0o777)


def _link(target: pathlib.Path, link: pathlib.Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(target)


def install(name: str, yes: bool = False, h: pathlib.Path | None = None, environ: dict | None = None) -> str:
    """1 つの道具を入れる。人の承認（--yes）が無い・Actions の中・sudo が要る形は止める。"""
    if name not in TOOLS or TOOLS[name]["install"] is None:
        raise SystemExit(f"{name} はこのスクリプトでは入れない（{TOOLS.get(name, {}).get('label', name)} は人が入れる）")
    if in_ci(environ):
        raise SystemExit("Actions の中では入れない（版だけ確かめる: check --ci）")
    if not yes:
        raise SystemExit("入れる前に人の承認が要る。plan を見せて承認を取ってから --yes を付ける（人がいなければ入れずに止める）")
    t = TOOLS[name]
    p = places(h)
    need = PREREQ[t["install"]]
    lack = [c for c in need if not shutil.which(c)]
    if lack:
        raise SystemExit(f"入れるのに要る道具が無い: {'・'.join(lack)}（人が入れる）")
    a = arch()
    if t["install"] in ("aws", "terraform") and (platform.system() != "Linux" or a is None):
        raise SystemExit(f"この OS・CPU（{platform.system()}・{platform.machine()}）は未対応。公式の手順で人が入れる: {t['doc']}")
    p["bin"].mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tool_check-") as d:
        work = pathlib.Path(d)
        if t["install"] == "aws":
            u = aws_urls(t["pin"], a)
            z, s = work / "awscliv2.zip", work / "awscliv2.sig"
            _fetch(u["zip"], z)
            _fetch(u["sig"], s)
            gpg_verify(KEYS / t["key"], t["fingerprint"], s, z, work)
            unzip(z, work)
            cmd = [str(work / "aws" / "install"), "-i", str(p["aws"]), "-b", str(p["bin"])]
            if (p["aws"] / "v2").exists():
                cmd.append("--update")
            _run(cmd)
        elif t["install"] == "terraform":
            u = terraform_urls(t["pin"], a)
            z, sums, sig = work / u["zipname"], work / "SHA256SUMS", work / "SHA256SUMS.sig"
            for url, dest in ((u["zip"], z), (u["sums"], sums), (u["sig"], sig)):
                _fetch(url, dest)
            gpg_verify(KEYS / t["key"], t["fingerprint"], sig, sums, work)
            want = next((ln.split()[0] for ln in sums.read_text().splitlines() if ln.endswith(" " + u["zipname"])), None)
            import hashlib
            got = hashlib.sha256(z.read_bytes()).hexdigest()
            if not want or want != got:
                raise RuntimeError(f"{u['zipname']} の checksum が合わない。入れずに止めた")
            dest = p["terraform"] / t["pin"]
            dest.mkdir(parents=True, exist_ok=True)
            unzip(z, dest, only=("terraform",))
            _link(dest / "terraform", p["bin"] / "terraform")
        else:   # npm
            p["npm"].mkdir(parents=True, exist_ok=True)
            pins = [f"{TOOLS[n]['npm']}@{TOOLS[n]['pin']}" for n in TOOLS if TOOLS[n]["install"] == "npm"]
            _run(["npm", "install", "--prefix", str(p["npm"]), "--save-exact", "--no-fund", "--no-audit", *pins])
            _run(["npm", "audit", "signatures", "--prefix", str(p["npm"])])
            for n in TOOLS:
                if TOOLS[n]["install"] == "npm":
                    for b in TOOLS[n]["bins"]:
                        _link(p["npm"] / "node_modules" / ".bin" / b, p["bin"] / b)
    got = probe(name, h=h)
    if got.get("version") != t["pin"]:
        raise RuntimeError(f"入れた後の版が {got.get('version')}（固定の版は {t['pin']}）")
    on_path = str(p["bin"]) in os.environ.get("PATH", "").split(os.pathsep)
    return (f"{t['label']} {t['pin']} を入れた（{got['path']}）。" +
            ("" if on_path else f"{p['bin']} が PATH に無い。シェルの設定に足す（このスクリプトは書き換えない）"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="道具と版を確かめる（足りなければ終了コード 1）")
    c.add_argument("--env", choices=(*ENVS, "all"), default="all")
    c.add_argument("--ci", action="store_true", help="Actions: 入れずに版だけ。インフラの workflow で使わない道具は見ない")
    c.add_argument("--auth", action="store_true", help="認証の環境変数の名前の有無も見る（値は読まない）")
    c.add_argument("--json", action="store_true")
    pl = sub.add_parser("plan", help="何をどこへ入れるか（人に見せる）")
    pl.add_argument("--env", choices=(*ENVS, "all"), default="all")
    pl.add_argument("--json", action="store_true")
    i = sub.add_parser("install", help="入れる（人の承認の後だけ）")
    i.add_argument("--tool", choices=[n for n, t in TOOLS.items() if t["install"]], required=True)
    i.add_argument("--yes", action="store_true", help="人が plan を見て承認した")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        res = check(a.env, ci=a.ci or in_ci(), auth=a.auth)
        print(json.dumps(res, ensure_ascii=False, indent=2) if a.json else report(res))
        return 0 if res["ok"] else 1
    if a.cmd == "plan":
        items = plan(a.env)
        if a.json:
            print(json.dumps(items, ensure_ascii=False, indent=2))
        elif not items:
            print("入れるものは無い")
        else:
            print("入れるもの（sudo は使わない。認証は設定しない）:")
            for it in items:
                print(f"- {it['label']} {it['version']}: 取得元 {it.get('from', '—')}／確かめ方 {it['verify']}／入れる先 {it['where']}"
                      f"{'／' + it['how'] if it.get('how') else ''}（公式の手順: {it['doc']}）")
        return 0
    try:
        print(install(a.tool, yes=a.yes))
    except RuntimeError as e:
        print(f"止めた: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
