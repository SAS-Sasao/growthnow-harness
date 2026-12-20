#!/usr/bin/env python3
"""infra_check — インフラのリポジトリの検査（AI を使わないプログラム。標準ライブラリだけで動く）。

見るもの:
  I1  infra.yaml の形（meta・environments、環境ごとの platform と approval）
  I2  infra.yaml の環境ごとに envs/{環境}/ がある
  I3  秘密情報らしき文字列が IaC・workflow・infra.yaml に無い
  I4  tfvars・tfstate がリポジトリに無い
  I5  出典（source。アプリのリポジトリのインフラ設計の行の ID）の無い環境（警告）
終了コード: エラーが 1 件でもあれば 1。
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SECRET = re.compile(r"(AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|aws_secret_access_key\s*=|"
                    r"(api[_-]?key|token|password)\s*=\s*\"[^\"$]{12,}\")", re.I)


def load_infra(path: pathlib.Path) -> dict:
    try:
        import yaml  # 任意（無ければ形の検査を簡単にする）
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except ImportError:
        text = path.read_text(encoding="utf-8")
        envs = re.findall(r"^  ([a-z0-9-]+):\s*$", text.split("environments:", 1)[-1].split("\nopen_questions", 1)[0], re.M)
        return {"meta": {"title": "?"} if "meta:" in text else None,
                "environments": {e: {"platform": "?", "approval": "?", "source": ["?"]} for e in envs}}


def main() -> int:
    errs: list[str] = []
    warns: list[str] = []
    infra = ROOT / "infra.yaml"
    if not infra.exists():
        errs.append("I1 infra.yaml が無い")
        envs = {}
    else:
        d = load_infra(infra)
        if not d.get("meta"):
            errs.append("I1 infra.yaml に meta が無い")
        envs = d.get("environments") or {}
        if not envs:
            errs.append("I1 infra.yaml に environments が無い")
        for name, e in envs.items():
            e = e or {}
            for k in ("platform", "approval"):
                if not e.get(k):
                    errs.append(f"I1 環境 {name} に {k} が無い")
            if not (ROOT / "envs" / name).is_dir():
                errs.append(f"I2 環境 {name} の envs/{name}/ が無い")
            if not e.get("source"):
                warns.append(f"I5 環境 {name} の値に出典（source。アプリのリポジトリのインフラ設計の行の ID）が無い")
    for p in list(ROOT.glob("envs/**/*")) + list(ROOT.glob("modules/**/*")) + list(ROOT.glob(".github/workflows/*")) + [infra]:
        if not p.is_file() or ".terraform" in p.parts:
            continue
        if p.suffix == ".tfvars" or ".tfstate" in p.name:
            errs.append(f"I4 {p.relative_to(ROOT)} はリポジトリに置かない")
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if SECRET.search(line) and "${{" not in line:
                errs.append(f"I3 {p.relative_to(ROOT)}:{i} に秘密情報らしき文字列がある")
    for m in errs:
        print("エラー", m)
    for m in warns:
        print("警告", m)
    print(f"infra-check: エラー {len(errs)} 件 / 警告 {len(warns)} 件")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
