"""case_type — 案件種別（スクラッチ・マイグレ・混在・未定）とデータ移行の印を、project.yaml から読む（backlog 140・PJ 管理）。

- 原本は project.yaml の project: の 3 つ
  - project_type: standard（スクラッチ） / migration（マイグレ・混在）。2 値のまま
  - scopes: 混在のときの、まとまりごとの種別。[{area, type: スクラッチ|マイグレ, method, data_migration, basis: [RFP の ID]}]
    method は移し替えの方式（rehost・rewrite・rebuild・replace・platform）で、マイグレの段 0 の後に人が確定する（空でよい）
  - data_migration: 有 / 無（書かなければ有）。種別とは別の印。無にするのは人だけで、理由は決定の記録（DC）に残す
- 種別は持たずに導く: project_type と scopes から スクラッチ / マイグレ / 混在 / 未定（project_type が未記入）
- 検査（Q1〜Q3）は spec_check の check_project、テーラリングの初期値は tools/tailor.py が使う
"""
from __future__ import annotations

import pathlib

import source_yaml as yaml

TYPES = ("standard", "migration")
SCOPE_TYPES = ("スクラッチ", "マイグレ")
METHODS = ("rehost", "rewrite", "rebuild", "replace", "platform")
DATA_MIGRATION = ("有", "無")
DEFAULT_DATA_MIGRATION = "有"
KINDS = ("スクラッチ", "マイグレ", "混在", "未定")


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def load(root: pathlib.Path) -> dict:
    """project.yaml の project:。読めなければ空。"""
    p = pathlib.Path(root) / "project.yaml"
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, yaml.YAMLError):
        return {}
    pr = doc.get("project") if isinstance(doc, dict) else None
    return pr if isinstance(pr, dict) else {}


def project_type(project: dict) -> str:
    """standard / migration。未記入・作る前の置き換え前（{{…}}）は空。"""
    v = _s(project.get("project_type"))
    return "" if v.startswith("{{") else v


def data_migration(project: dict) -> str:
    """有 / 無。未記入と、決まっていない語は有（検査 Q3 が知らせる）。"""
    v = _s(project.get("data_migration"))
    return v if v in DATA_MIGRATION else DEFAULT_DATA_MIGRATION


def scopes(project: dict) -> list[dict]:
    v = project.get("scopes")
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def kind(project: dict) -> str:
    """スクラッチ / マイグレ / 混在 / 未定。"""
    t = project_type(project)
    if t == "standard":
        return "スクラッチ"
    if t == "migration":
        have = {_s(x.get("type")) for x in scopes(project)}
        return "混在" if set(SCOPE_TYPES) <= have else "マイグレ"
    return "未定"
