"""統括の振る舞いの源と、配る進め方（conduct.md の L 行・根の統括の R 行）の対応表を確かめる。

源（人の手元の決まり・記憶・改善の台帳・指摘の台帳）は非公開なので、対応表は人の手元に置き、
この道具だけを汎用版に置く。源の行が足されたのに進め方に入っていない、を落として止める（backlog 346）。

対応表（YAML）の形:

    conduct: payload/.claude/skills/lead/references/conduct.md   # 汎用版の根からの場所
    root: .claude/rules/root-lead.md
    principles: payload/.claude/skills/lead/references/principles.md   # 核の考え（P の行。無くてもよい）
    sources:
      - {label: G, path: 決まりの md, kind: md}          # 箇条書き・番号つき・地の文を 1 行 1 件
      - {label: K, path: 改善の台帳の md, kind: kaizen}   # md に加え、K の表の行と「## K45 …」の節
      - {label: F, path: 指摘の台帳の yaml, kind: ledger} # items の id と said
      - {label: M, path: 記憶のフォルダ, kind: memory}    # metadata.type が feedback・user の md
    rules:
      - {key: G-1a2b3c4d, text: 源の文, to: [L3, R2], why: ""}   # to か why のどちらかが要る

使い方:

    uv run python bin/conduct_map.py sync 対応表.yaml           # 源に増えた行を空の行き先で足す
    uv run python bin/conduct_map.py check 対応表.yaml [--harness 根]
    uv run python bin/conduct_map.py stats 対応表.yaml
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import pathlib
import re
import sys

import yaml

BULLET = re.compile(r"^(?:[-*]|\d+\.)\s+(.*)$")
ID_HEAD = re.compile(r"^#{2,4}\s+([LRP]\d+)\b", re.M)
K_ID = re.compile(r"^(K\d+[a-z]?)")
K_HEAD = re.compile(r"^##\s+(K\d+[a-z]?)\s+(.*)$")
LINK_ONLY = re.compile(r"^→\s*\[")
DATE_CELL = re.compile(r"^\d{1,2}[-:]\d")
MEMORY_KINDS = ("feedback", "user")


@dataclasses.dataclass
class Rule:
    key: str
    text: str


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _hash(s: str) -> str:
    return hashlib.sha1(_norm(s).encode("utf-8")).hexdigest()[:8]


def _md_items(text: str, kaizen: bool = False) -> list[tuple[str | None, str]]:
    """md を 1 件ずつに割る。(固有の ID か None, 文)。表・引用・見出し・コード・リンクだけの行は数えない。"""
    items: list[list] = []   # [id, [文の断片]]
    fence = False
    header: list[str] | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if s.startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        if not s:
            header = None                 # 表は空行で終わる
            continue
        if kaizen and (m := K_HEAD.match(s)):
            items.append([m.group(1), [f"{m.group(1)} {m.group(2)}"], "kh"])
            continue
        if s.startswith("#"):
            items.append([None, [], "head"])
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                continue
            if kaizen and (m := K_ID.match(cells[0])):
                if header and "問題" in header:
                    col = header.index("問題")
                else:                     # 見出しの無い表（節の後に続けた行）は、日時の列を飛ばす
                    col = 2 if len(cells) > 2 and DATE_CELL.match(cells[1]) else 1
                body = cells[col] if col < len(cells) else ""
                items.append([m.group(1), [f"{m.group(1)} {body}".strip()], "row"])
            elif header is None:
                header = cells
            continue
        if s.startswith(">"):
            continue
        indented = line[:1] in (" ", "\t")
        m = BULLET.match(s)
        body = m.group(1) if m else s
        if LINK_ONLY.match(body):
            continue
        last = items[-1] if items else None
        if last and last[2] == "kh" and m:
            last[1].append(body)          # 「## K45」の節の箇条書きは節にまとめる
        elif indented and last and last[2] in ("item", "kh"):
            last[1].append(body)          # 字下げの続きは前の件に足す
        else:
            items.append([None, [body], "item"])
    return [(i, _norm(" ".join(parts))) for i, parts, kind in items if kind != "head" and parts]


def extract(source: dict, base: pathlib.Path | None = None) -> list[Rule]:
    """源 1 つから、1 行 1 件の決まりを取り出す。鍵は表の ID か、文の短い指紋。"""
    path = pathlib.Path(source["path"]).expanduser()
    if base and not path.is_absolute():
        path = base / path
    label, kind = source["label"], source.get("kind", "md")
    out: list[Rule] = []
    if kind in ("md", "kaizen"):
        for ident, text in _md_items(path.read_text(encoding="utf-8"), kaizen=kind == "kaizen"):
            out.append(Rule(f"{label}-{ident or _hash(text)}", text))
    elif kind == "ledger":
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for it in data.get("items") or []:
            out.append(Rule(f"{label}-{it['id']}", _norm(str(it.get("said", "")))))
    elif kind == "memory":
        for p in sorted(path.glob("*.md")):
            if p.name == "MEMORY.md":
                continue
            m = re.match(r"^---\n(.*?)\n---", p.read_text(encoding="utf-8"), re.S)
            meta = yaml.safe_load(m.group(1)) if m else {}
            meta = meta or {}
            mk = (meta.get("metadata") or {}).get("type") or meta.get("type")
            if mk in MEMORY_KINDS:
                out.append(Rule(f"{label}-{p.name}", _norm(str(meta.get("description", "")))))
    else:
        raise ValueError(f"源の種類が分からない: {kind}")
    seen: dict[str, int] = {}
    for r in out:                         # 同じ鍵（同じ文・同じ K の再発の行）には番号を足す
        n = seen.get(r.key, 0)
        seen[r.key] = n + 1
        if n:
            r.key = f"{r.key}~{n + 1}"
    return out


def _load(map_path: pathlib.Path) -> dict:
    data = yaml.safe_load(map_path.read_text(encoding="utf-8")) or {}
    data.setdefault("rules", [])
    return data


def _source_rules(data: dict, base: pathlib.Path) -> list[Rule]:
    return [r for s in data.get("sources") or [] for r in extract(s, base)]


def known_ids(harness: pathlib.Path, data: dict) -> set[str]:
    """進め方の文書の見出し（## L12 …・## R3 …・## P5 …）にある ID。"""
    ids: set[str] = set()
    for k in ("conduct", "root", "principles"):
        if data.get(k):
            ids |= set(ID_HEAD.findall((harness / data[k]).read_text(encoding="utf-8")))
    return ids


def check(map_path: pathlib.Path, harness: pathlib.Path) -> list[str]:
    map_path = pathlib.Path(map_path)
    data = _load(map_path)
    src = {r.key: r for r in _source_rules(data, map_path.parent)}
    ids = known_ids(pathlib.Path(harness), data)
    fails: list[str] = []
    mapped = {}
    for row in data["rules"]:
        key = str(row.get("key", ""))
        if key in mapped:
            fails.append(f"同じ鍵が 2 行ある: {key}")
        mapped[key] = row
        if key not in src:
            fails.append(f"源に無い行（源が変わった。sync で足し直し、古い行を消す）: {key} {row.get('text', '')[:40]}")
            continue
        to, why = row.get("to") or [], str(row.get("why") or "").strip()
        if not to and not why:
            fails.append(f"行き先（L・R の行）も当てない理由も無い: {key} {src[key].text[:50]}")
        for t in to:
            if t not in ids:
                fails.append(f"進め方に無い行を指している: {key} → {t}")
    for key, r in src.items():
        if key not in mapped:
            fails.append(f"対応表に無い源の行（sync で足して行き先を書く）: {key} {r.text[:50]}")
    return fails


def sync(map_path: pathlib.Path) -> tuple[int, list[str]]:
    """源に増えた行を、空の行き先で対応表の末尾に足す。古い行は消さずに返す（人が見て消す）。"""
    map_path = pathlib.Path(map_path)
    data = _load(map_path)
    have = {str(r.get("key")) for r in data["rules"]}
    src = _source_rules(data, map_path.parent)
    added = 0
    for r in src:
        if r.key not in have:
            data["rules"].append({"key": r.key, "text": r.text, "to": [], "why": ""})
            added += 1
    keys = {r.key for r in src}
    stale = [str(r.get("key")) for r in data["rules"] if str(r.get("key")) not in keys]
    map_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    return added, stale


def stats(map_path: pathlib.Path) -> dict:
    data = _load(pathlib.Path(map_path))
    rows = data["rules"]
    per: dict[str, int] = {}
    for r in rows:
        for t in r.get("to") or []:
            per[t] = per.get(t, 0) + 1
    return {"rows": len(rows), "mapped": sum(1 for r in rows if r.get("to")),
            "why_only": sum(1 for r in rows if not r.get("to") and str(r.get("why") or "").strip()),
            "per_id": dict(sorted(per.items(), key=lambda kv: (kv[0][0], int(re.sub(r"\D", "", kv[0]) or 0))))}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("check", "sync", "stats"))
    ap.add_argument("map")
    ap.add_argument("--harness", default=str(pathlib.Path(__file__).resolve().parents[1]))
    a = ap.parse_args(argv)
    if a.cmd == "sync":
        added, stale = sync(pathlib.Path(a.map))
        print(f"足した行: {added}・源に無い行: {len(stale)}")
        for k in stale:
            print(f"  古い: {k}")
        return 0
    if a.cmd == "stats":
        print(yaml.safe_dump(stats(pathlib.Path(a.map)), allow_unicode=True, sort_keys=False))
        return 0
    fails = check(pathlib.Path(a.map), pathlib.Path(a.harness))
    for f in fails:
        print(f"NG {f}")
    print(f"対応表の検査: {'0 件' if not fails else f'{len(fails)} 件'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
