#!/usr/bin/env python3
"""gen_ddl — エンティティ定義の YAML から PostgreSQL の DDL（db/schema.sql）を作る（08 §5.6）。

AI を使わないプログラム。db/schema.sql は手で直さない（hooks が止める）。
データ設計の標準（templates/standards/data.yaml。tools/data_std.py）に従い、全テーブルに共通カラム（作成日時・作成者・作成プログラム・
更新日時・更新者・更新プログラム・版）を足し、履歴の持ち方が「履歴テーブル」のエンティティには {table}_history を作る
（オーナー指摘 2026-12-21。エンティティの YAML には共通カラムを書かせない。書き忘れ・列の名前の揺れを無くすため）。
スキーマの版（db/migrations/）を差分から作る道具は未決（GrowthNow の N15）なので、ここでは作らない。

  python tools/gen_ddl.py          # db/schema.sql を書く
  python tools/gen_ddl.py --check  # YAML と db/schema.sql が合っているか（合っていなければ 1）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import data_std  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def sql_type(t: str) -> tuple[str, str | None]:
    t = str(t).strip()
    if m := re.fullmatch(r"string\((\d+)\)", t):
        return f"varchar({m.group(1)})", None
    if m := re.fullmatch(r"decimal\((\d+),\s*(\d+)\)", t):
        return f"numeric({m.group(1)},{m.group(2)})", None
    if m := re.fullmatch(r"enum\((.+)\)", t):
        vals = [v.strip() for v in m.group(1).split(",")]
        return "varchar(32)", ", ".join("'" + v.replace("'", "''") + "'" for v in vals)
    simple = {"integer": "integer", "bigint": "bigint", "date": "date", "timestamp": "timestamptz", "boolean": "boolean", "text": "text"}
    if t in simple:
        return simple[t], None
    raise ValueError(f"知らない型: {t}")


def load(root: pathlib.Path) -> list[dict]:
    proj = yaml.safe_load((root / "project.yaml").read_text(encoding="utf-8"))
    biz = ((proj or {}).get("project") or {}).get("business", "main")
    ents = []
    for p in sorted((root / "specs/design" / biz / "entities").glob("*.yaml")):
        ents.append(yaml.safe_load(p.read_text(encoding="utf-8")))
    return ents


def order(ents: list[dict]) -> list[dict]:
    """外部キーの先を先に作る。"""
    by_id = {e["id"]: e for e in ents}
    done, out = set(), []

    def visit(e, stack=()):
        if e["id"] in done:
            return
        if e["id"] in stack:
            raise ValueError(f"外部キーが循環している: {' -> '.join(stack + (e['id'],))}")
        for a in e.get("attributes", []):
            if a.get("fk"):
                dep = a["fk"].split(".")[0]
                if dep in by_id and dep != e["id"]:
                    visit(by_id[dep], stack + (e["id"],))
        done.add(e["id"])
        out.append(e)

    for e in sorted(ents, key=lambda x: x["id"]):
        visit(e)
    return out


def generate(ents: list[dict], std: dict | None = None) -> str:
    std = data_std.load_standard() if std is None else std
    by_id = {e["id"]: e for e in ents}
    lines = ["-- 生成物。手で直さない（tools/gen_ddl.py がエンティティ定義の YAML から作る）", ""]
    for e in order(ents):
        lines += _table(e, data_std.physical_attributes(e, std), by_id)
        h = data_std.history_table(e, std)
        if h:
            lines += _history(h)
    return "\n".join(lines)


def _default(a: dict) -> str:
    d = str(a.get("default") or "").strip()
    return f" DEFAULT {d}" if d else ""


def _history(h: dict) -> list[str]:
    """履歴テーブル: 履歴番号（自動で振る）・操作・元の列・共通カラム。外部キーは付けない（元の行が消えても残す）。"""
    t = h["table"]
    cols, cons, comments = [], [], []
    if h.get("tenant"):
        cols.append("  tenant_id varchar(36) NOT NULL")
    for a in h["attributes"] + h["_common"]:
        typ, enum = sql_type(a["type"])
        if a.get("column") == "history_no":
            cols.append(f"  {a['column']} {typ} GENERATED ALWAYS AS IDENTITY")
            cons.insert(0, f"  CONSTRAINT {t}_pk PRIMARY KEY ({a['column']})")
        else:
            null = " NOT NULL" if a.get("required") or a.get("_key") else ""
            cols.append(f"  {a['column']} {typ}{null}{_default(a) if a.get('_common') else ''}")
        if enum:
            cons.append(f"  CONSTRAINT {t}_{a['column']}_ck CHECK ({a['column']} IN ({enum}))")
        comments.append(f"COMMENT ON COLUMN {t}.{a['column']} IS '{a['name']}';")
    keys = [a["column"] for a in h["attributes"] if a.get("_key")]
    out = [f"-- {h['id']} {h['name']}（履歴テーブル）", f"CREATE TABLE {t} (", ",\n".join(cols + cons), ");",
           f"COMMENT ON TABLE {t} IS '{h['name']}';"] + comments
    if keys:
        out.append(f"CREATE INDEX {t}_key ON {t} ({', '.join((['tenant_id'] if h.get('tenant') else []) + keys)});")
    return out + [""]


def _table(e: dict, attributes: list[dict], by_id: dict) -> list[str]:
    """本体のテーブル: 属性（共通カラムを足した物理の列）・主キー・一意・CHECK・外部キー・コメント・RLS。"""
    lines: list[str] = []
    cols, cons, comments = [], [], []
    t = e["table"]
    if e.get("tenant"):
        cols.append("  tenant_id varchar(36) NOT NULL")
    pks = []
    for a in attributes:
        typ, enum = sql_type(a["type"])
        null = " NOT NULL" if a.get("required") or a.get("pk") else ""
        cols.append(f"  {a['column']} {typ}{null}{_default(a) if a.get('_common') else ''}")
        if a.get("pk"):
            pks.append(a["column"])
        if a.get("unique"):
            cons.append(f"  CONSTRAINT {t}_{a['column']}_uq UNIQUE ({a['column']})")
        if enum:
            cons.append(f"  CONSTRAINT {t}_{a['column']}_ck CHECK ({a['column']} IN ({enum}))")
        if a.get("fk"):
            ref_e, ref_c = a["fk"].split(".")
            if ref_e not in by_id:
                raise ValueError(f"{e['id']}.{a['column']} の外部キー先 {ref_e} が無い")
            cons.append(f"  CONSTRAINT {t}_{a['column']}_fk FOREIGN KEY ({a['column']}) REFERENCES {by_id[ref_e]['table']} ({ref_c})")
        comments.append(f"COMMENT ON COLUMN {t}.{a['column']} IS '{a['name']}';")
    if pks:
        key = (["tenant_id"] if e.get("tenant") else []) + pks
        cons.insert(0, f"  CONSTRAINT {t}_pk PRIMARY KEY ({', '.join(key)})")
    lines.append(f"-- {e['id']} {e['name']}")
    lines.append(f"CREATE TABLE {t} (")
    lines.append(",\n".join(cols + cons))
    lines.append(");")
    lines.append(f"COMMENT ON TABLE {t} IS '{e['name']}';")
    lines += comments
    if e.get("tenant"):
        lines.append(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;")
        lines.append(f"CREATE POLICY {t}_tenant ON {t} USING (tenant_id = current_setting('app.tenant_id'));")
    lines.append("")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    ents = load(root)
    out = root / "db/schema.sql"
    if not ents:
        print("gen_ddl: エンティティ定義が無い（何もしない）")
        return 0
    sql = generate(ents)
    if a.check:
        cur = out.read_text(encoding="utf-8") if out.exists() else ""
        if cur != sql:
            print("gen_ddl: db/schema.sql がエンティティ定義の YAML と合っていない。`python tools/gen_ddl.py` で作り直す")
            return 1
        print("gen_ddl: 合っている")
        return 0
    out.write_text(sql, encoding="utf-8")
    print(f"gen_ddl: {out.relative_to(root)} を書いた（{len(ents)} 表）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
