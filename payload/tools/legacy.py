"""legacy — 現行の引き継ぎの原本（現行資産一覧・現行仕様書）の読み方と検査。spec_check から呼ぶ。

- LG1: 現行資産一覧の行に、業務の名前も unknown も無い
- LG2: 原本にソースの本文（プログラム・JCL・SQL の行の形）が写っている。一式と突き合わせる確かめは
  tools/legacy_scan.py（--source）で行う。ここは形で見るので、ソースが無い所（CI）でも回る
"""
from __future__ import annotations

import re

import yaml

ASSETS = "docs/01-requirements/00-input/legacy-assets.yaml"
SPEC = "docs/01-requirements/00-input/legacy-spec.yaml"
# ソースの行の形。日本語の文には出ない並びだけを大文字で見る
CODE_SHAPES = [re.compile(p, re.M) for p in (
    r"\b(?:MOVE|ADD|SUBTRACT)\s+\S+\s+(?:TO|FROM)\s+[A-Z]",
    r"\bCOMPUTE\s+[A-Z0-9-]+\s*=",
    r"\bPIC\s+[X9SV]",
    r"\b(?:END-IF|END-PERFORM|END-EVALUATE|END-EXEC|END-READ)\b",
    r"\bPERFORM\s+UNTIL\b",
    r"\bIF\s+[A-Z][A-Z0-9]*-[A-Z0-9-]+\s*(?:=|>|<|NOT\b)",
    r"(?:IDENTIFICATION|PROCEDURE|ENVIRONMENT|DATA)\s+DIVISION",
    r"^\s*//\S*\s+(?:EXEC|DD|JOB)\s",
    r"\bSELECT\s+[A-Z_*][A-Z0-9_*, ]*\s+FROM\s+[A-Z]",
)]
TOOL_KEYS = {"name", "file", "calls", "called_by", "auto_note"}   # 道具が名前とパスだけを書く項目


def load(root, rel: str) -> dict:
    p = root / rel
    if not p.is_file():
        return {}
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}   # 壊れた YAML は spec_check の別の検査で出る
    return d if isinstance(d, dict) else {}


def rows(doc: dict, key: str = "items") -> list[dict]:
    v = doc.get(key)
    return [x for x in v if isinstance(x, dict) and str(x.get("status") or "") != "削除"] if isinstance(v, list) else []


def s(v) -> str:
    return "" if v is None else str(v).strip()


def walk(v, path: str = ""):
    """(場所, 文) の並び。道具が書く名前とパスの項目は見ない。"""
    if isinstance(v, dict):
        for k, x in v.items():
            if str(k) not in TOOL_KEYS:
                yield from walk(x, f"{path}.{k}" if path else str(k))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            label = x.get("id") if isinstance(x, dict) and x.get("id") else i + 1
            yield from walk(x, f"{path}[{label}]")
    elif isinstance(v, str):
        yield path, v


def looks_like_code(text: str) -> bool:
    return any(p.search(text) for p in CODE_SHAPES)


def check(repo, rep) -> None:
    """spec_check の LG1・LG2。原本が無ければ何もしない。"""
    assets = load(repo.root, ASSETS)
    for x in rows(assets):
        if not s(x.get("business")):
            rep.warn("LG1", ASSETS, f"{s(x.get('id'))}（{s(x.get('name'))}）に業務の名前も unknown も無い")
    for rel, doc in ((ASSETS, assets), (SPEC, load(repo.root, SPEC))):
        for where, text in walk(doc):
            if looks_like_code(text):
                rep.err("LG2", rel, f"{where} にソースの本文の形の行がある。業務の言葉の文にし、根拠は資産の ID と行の範囲で指す")
