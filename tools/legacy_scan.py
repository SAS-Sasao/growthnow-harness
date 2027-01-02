#!/usr/bin/env python3
"""legacy_scan — 現行資産の一式を数え、現行資産一覧（DOC-R14）の原本を作る。AI を使わない。

  python tools/legacy_scan.py --source 現行資産のパス            # 数えた結果を表示するだけ
  python tools/legacy_scan.py --source 現行資産のパス --write    # docs/01-requirements/00-input/legacy-assets.yaml に書く
  python tools/legacy_scan.py --source 現行資産のパス --coverage [--write]   # 現行仕様書の根拠の行が覆っていない率
  python tools/legacy_scan.py --source 現行資産のパス --check              # 原本に一式の写しが無いかだけを確かめる

- 資産の種類（プログラム・JCL・画面・コピー句・DDL・データ・文書・種別不明）・行数・呼び先と呼び元（COBOL の CALL・COPY・CICS の
  LINK・XCTL・MAP、JCL の EXEC PGM・PROC）・どこからも呼ばれない資産の印・呼ばれているのに一式に無い資産の行を出す
- 人と担当が書いた項目（業務の名前・移す／移さない・理由の区分と文・備考）は、作り直しても残す。行は消さない
- ソースの本文は原本に写さない（名前・パス・数・呼び先だけを書く）。原本の文にソースの行・日本語の注記・文書の行・データの値が
  そのまま入っていたら、知らせて終わりの値 2 にする（LG2 の一式との突き合わせ。どの使い方でも回る）
- EBCDIC らしいファイルと、UTF-8・Shift_JIS で読めないファイルは「文字コード不明」の印を付ける。EBCDIC は中身を数えない（ASCII 系に変換してから回し直す）
- 一式の外を指すリンクは読まない。大きいファイル（MAX_BYTES 超）は行数だけを数え、呼び先・写し・覆っていない率は見ない
- 拡張子の無いファイルは中身で見分ける（PROC・コピー句も）。見分けられないものは「種別不明」にして、復元の対象（分母）に残す。
  呼ぶ側から種類が分かれば、その種類にする。TSO（IKJEFT01 など）の下で動くプログラムは RUN PROGRAM の指定で追う
- 呼び先は名前で追うので、変数で呼ぶ CALL（動的な呼び出し）は追えない。その資産には備考に印を付ける
- --coverage は、復元の対象の資産ごとに、注記と空の行を除いた行のうち、現行仕様書の根拠の行の範囲に入らない行の率を出す
  （--write で legacy-coverage.yaml に書く。理由の区分と文のある復元しない資産は分母から外す。区分が次の回のものは外さない）
- 終わりの値: 0 = 済んだ / 1 = 一式のパスが使えない（tools/mig_entry.py と同じ確かめ） / 2 = 原本に写しがある（直してから回し直す）
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import re
import sys
import unicodedata
import id_shapes

import source_yaml as yaml

import legacy
import mig_entry

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = legacy.ASSETS
RENDERS = [{"doc": "DOC-R14", "part": p} for p in ("1", "2", "3")]
MIN_COPY = 20   # これより短い行は、たまたま同じ語の並びになるので突き合わせない
MIN_JA = 12   # 日本語の注記は、空白を除いてこの字数から突き合わせる
MIN_VALUE = 8   # データのファイルの行と、区切った値のうち数字か @ を含むものは、この字数から突き合わせる
DATE = re.compile(r"\d{4}[-/]?\d{2}[-/]?\d{2}([ T].*)?")
MAX_BYTES = 5_000_000   # 1 ファイルで中身を読む上限
UNKNOWN = "種別不明"   # 見分けられないファイル。復元の対象（分母）に残す
JA = re.compile(r"[ぁ-んァ-ヶ一-龠々]")
# 注記の印の後ろ（固定の欄の COBOL の 7 桁目、JCL の //*、*>、//、--、/*、続きの *、VB の ' と REM、行の途中の印）
COMMENTS = [re.compile(p, re.I) for p in (
    r"^[0-9 ]{6}[*/](.*)$", r"^\s*(?://\*|\*>|//|--|/\*|\*|'|REM\s)(.*)$", r"(?:\*>|--|//|/\*)(.*)$")]
COVERAGE = "docs/01-requirements/00-input/legacy-coverage.yaml"

EXT_TYPES = {
    ".cbl": "プログラム", ".cob": "プログラム", ".pli": "プログラム", ".rpg": "プログラム", ".rpgle": "プログラム", ".vb": "プログラム",
    ".java": "プログラム", ".c": "プログラム", ".cs": "プログラム", ".asm": "プログラム",
    ".cpy": "コピー句", ".copy": "コピー句",
    ".jcl": "JCL", ".prc": "JCL", ".proc": "JCL",
    ".bms": "画面", ".dds": "画面", ".map": "画面", ".mfs": "画面",
    ".ddl": "DDL", ".sql": "DDL",
    ".dat": "データ", ".csv": "データ",
    ".md": "文書", ".txt": "文書", ".pdf": "文書", ".doc": "文書", ".docx": "文書", ".xls": "文書", ".xlsx": "文書",
}
# 呼び出し先が無くても「足りない」にしない、システムのユーティリティ
UTILITIES = {"IEFBR14", "IEBGENER", "IEBCOPY", "IDCAMS", "SORT", "ICEMAN", "DFSORT", "SYNCSORT", "IKJEFT01", "IKJEFT1A", "IKJEFT1B",
             "ADRDSSU", "IEBCOMPR", "IEBUPDTE", "DSNTIAD", "DSNUTILB", "FTP"}
# 呼び出し先が無くても「足りない」にしない、言語・オンラインの側が用意する名前（CICS・DB2 の共通の取り込み）
BUILTINS = {"SQLCA", "SQLDA", "DFHAID", "DFHBMSCA", "CBLTDLI", "CEEDAYS", "CEE3ABD", "CEESECS", "ILBOABN0"}
HUMAN_KEYS = ("business", "decision", "reason_type", "reason", "note")


def files_in(source: pathlib.Path) -> list[pathlib.Path]:
    """一式のファイル（隠しの名前を除く。パスの順）。"""
    return sorted(x for x in source.rglob("*")
                  if (x.is_file() or x.is_symlink()) and not x.is_dir() and not any(part.startswith(".") for part in x.relative_to(source).parts))


def inside(source: pathlib.Path, p: pathlib.Path) -> bool:
    """リンクをたどった先が一式の中か。"""
    return p.resolve().is_relative_to(source.resolve())


def read_capped(p: pathlib.Path) -> tuple[bytes, bool]:
    """(先頭から MAX_BYTES までの中身, 切ったか)。切るときは行の終わりで切る。"""
    with p.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) <= MAX_BYTES:
        return raw, False
    raw = raw[:MAX_BYTES]
    return raw[:raw.rfind(b"\n") + 1] or raw, True


def count_lines(p: pathlib.Path) -> int:
    """大きいファイルの行数（流して数える）。"""
    n, last = 0, b"\n"
    with p.open("rb") as f:
        while chunk := f.read(1 << 20):
            n += chunk.count(b"\n")
            last = chunk[-1:]
    return n + (last != b"\n")


def looks_ebcdic(head: bytes) -> bool:
    """EBCDIC の文章らしいか。空白が 0x40 で、英字と数字が 0x81 以上に並ぶ。"""
    n = len(head)
    return n >= 16 and head.count(0x40) > n * 0.1 and head.count(0x20) < n * 0.02 and sum(c >= 0x81 for c in head) > n * 0.3


def unreadable(head: bytes) -> bool:
    """中身を文字として扱わないファイル（NUL を含むか EBCDIC らしい）。"""
    return b"\0" in head or looks_ebcdic(head)


def known_encoding(raw: bytes) -> bool:
    for enc in ("utf-8", "cp932"):
        try:
            raw.decode(enc)
            return True
        except UnicodeDecodeError:
            pass
    return False


def decode(raw: bytes) -> str:
    for enc in ("utf-8", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def kind_of(p: pathlib.Path, text: str) -> str:
    t = EXT_TYPES.get(p.suffix.lower())
    if t:
        return t
    head = text[:4000]
    if re.search(r"IDENTIFICATION\s+DIVISION|PROGRAM-ID\.", head, re.I):
        return "プログラム"
    if re.search(r"(?m)^//\S*\s+(JOB|PROC|EXEC)\b", head):
        return "JCL"
    if re.search(r"\bCREATE\s+(TABLE|VIEW|INDEX)\b", head, re.I):
        return "DDL"
    if re.search(r"(?m)^[0-9 ]{0,6}[ \t]+(0[1-9]|[1-4][0-9]|77|88)[ \t]+[A-Z0-9#@$-]+[^\n]*[ \t]PIC(TURE)?[ \t]", head, re.I):
        return "コピー句"
    return UNKNOWN


def code_lines(text: str, kind: str) -> list[str]:
    """呼び出しを探す行（注記の行を除く）。固定の欄の COBOL は 7 桁目の * と /、JCL は //* が注記。"""
    out = []
    for ln in text.splitlines():
        if kind == "JCL":
            if ln.startswith("//*"):
                continue
        elif len(ln) > 6 and ln[6] in "*/" and (ln[:6].strip() == "" or ln[:6].strip().isdigit()):
            continue
        elif ln.lstrip().startswith("*>") or ln.lstrip().startswith("*"):
            continue
        out.append(ln)
    return out


def refs(text: str, kind: str) -> tuple[list[tuple[str, str]], bool]:
    """([(呼び先の名前, 呼び先の種類)], 動的な呼び出しがあるか)。名前は大文字にそろえる。"""
    lines = code_lines(text, kind)
    body = "\n".join(lines)
    found: list[tuple[str, str]] = []
    dynamic = False
    if kind == "JCL":
        for ln in lines:
            m = re.match(r"^//\S*\s+EXEC\s+(.*)$", ln)
            if not m:
                continue
            rest = m.group(1)
            pgm = re.match(r"PGM=([A-Z0-9#@$]+)", rest, re.I)
            if pgm:
                found.append((pgm.group(1).upper(), "プログラム"))
                continue
            proc = re.match(r"(?:PROC=)?([A-Z#@$][A-Z0-9#@$]*)", rest, re.I)
            if proc and "=" not in proc.group(1):
                found.append((proc.group(1).upper(), "JCL"))
        for m in re.finditer(r"\bRUN\s+PROGRAM\s*\(\s*([A-Z0-9#@$]+)\s*\)", body, re.I):   # TSO の下で動く DB2 のプログラム
            found.append((m.group(1).upper(), "プログラム"))
    elif kind in ("プログラム", "コピー句"):
        for m in re.finditer(r"\bCALL\s+(?:(['\"])([A-Z0-9#@$_-]+)\1|([A-Z][A-Z0-9-]*))", body, re.I):
            if m.group(2):
                found.append((m.group(2).upper(), "プログラム"))
            else:
                dynamic = True
        for m in re.finditer(r"\bCOPY\s+(['\"]?)([A-Z0-9#@$_-]+)\1", body, re.I):
            found.append((m.group(2).upper(), "コピー句"))
        for m in re.finditer(r"EXEC\s+SQL\s+INCLUDE\s+([A-Z0-9#@$_-]+)", body, re.I):
            found.append((m.group(1).upper(), "コピー句"))
        for m in re.finditer(r"EXEC\s+CICS\s+(?:LINK|XCTL)\b(.*?)END-EXEC", body, re.I | re.S):
            p = re.search(r"PROGRAM\s*\(\s*(['\"])([A-Z0-9#@$_-]+)\1\s*\)", m.group(1), re.I)
            if p:
                found.append((p.group(2).upper(), "プログラム"))
            else:
                dynamic = True
        for m in re.finditer(r"EXEC\s+CICS\s+(?:SEND|RECEIVE)\s+MAP\b(.*?)END-EXEC", body, re.I | re.S):
            p = re.search(r"MAPSET\s*\(\s*(['\"])([A-Z0-9#@$_-]+)\1\s*\)", m.group(1), re.I) \
                or re.search(r"MAP\s*\(\s*(['\"])([A-Z0-9#@$_-]+)\1\s*\)", m.group(0), re.I)
            if p:
                found.append((p.group(2).upper(), "画面"))
    return list(dict.fromkeys(found)), dynamic


def name_of(p: pathlib.Path, text: str, kind: str) -> str:
    if kind == "プログラム":
        m = re.search(r"PROGRAM-ID\.\s*['\"]?([A-Z0-9#@$_-]+)", "\n".join(code_lines(text, kind)), re.I)
        if m:
            return m.group(1).upper()
    return p.stem.upper()


def scan(source: pathlib.Path) -> list[dict]:
    """一式を読んで資産の行を作る（呼び元・使っていない印・足りない資産の行を含む）。行の順は、パスの順の後に足りない資産。"""
    source = pathlib.Path(source)
    rows = []
    for p in files_in(source):
        rel = p.relative_to(source).as_posix()
        notes, text, calls, lines, readable = [], "", [], 0, False
        if not inside(source, p) or not p.is_file():
            notes.append("一式の外を指すリンクか、先の無いリンクなので読んでいない")
        else:
            raw, cut = read_capped(p)
            if looks_ebcdic(raw[:4096]):
                notes.append("文字コード不明（EBCDIC の可能性）。行数と呼び先を数えていないので、UTF-8 か Shift_JIS に変換してから数え直す")
            elif b"\0" in raw[:4096]:
                lines = count_lines(p) if cut else len(raw.splitlines())
                notes.append("文字として読めないので、呼び先を数えていない")
            else:
                if not known_encoding(raw):
                    notes.append("文字コード不明（UTF-8・Shift_JIS で読めない）。名前と呼び先が足りないことがある")
                text, readable = decode(raw), True
                lines = count_lines(p) if cut else len(text.splitlines())
                if cut:
                    notes.append("大きいので、呼び先は先頭だけを見た。写しと覆っていない率は見ていない")
        kind = kind_of(p, text)
        calls, dynamic = refs(text, kind)
        if dynamic:
            notes.insert(0, "変数で呼ぶ呼び出しがあり、呼び先の一覧は足りないことがある")
        rows.append({"name": name_of(p, text, kind) if readable else p.stem.upper(), "type": kind, "file": rel,
                     "lines": lines, "_calls": calls, "_text": text, "auto_note": "。".join(notes),
                     "online": bool(re.search(r"EXEC\s+CICS", text, re.I))})
    by_key: dict[tuple[str, str], dict] = {}
    for r in rows:
        by_key.setdefault((r["name"], r["type"]), r)
    changed = True
    while changed:   # 呼ぶ側から、種別不明のファイルの種類を決める
        changed = False
        for name, kind in [key for r in rows for key in r["_calls"]]:
            hit = by_key.get((name, UNKNOWN))
            if hit is None or (name, kind) in by_key:
                continue
            del by_key[(name, UNKNOWN)]
            hit["type"] = kind
            hit["_calls"], dynamic = refs(hit["_text"], kind)
            hit["auto_note"] = "。".join(x for x in (hit["auto_note"], "呼ぶ側から種類を決めた",
                                                    "変数で呼ぶ呼び出しがあり、呼び先の一覧は足りないことがある" if dynamic else "") if x)
            by_key[(name, kind)] = hit
            changed = True
    missing: dict[tuple[str, str], dict] = {}
    for r in rows:
        for name, kind in r["_calls"]:
            if (name, kind) in by_key:
                continue
            if name in UTILITIES or name in BUILTINS:
                continue
            missing.setdefault((name, kind), {"name": name, "type": kind, "file": "", "lines": 0, "_calls": [], "auto_note": "", "online": False,
                                              "missing": True})
    by_key.update(missing)
    called: dict[tuple[str, str], list[str]] = {}
    for r in rows:
        for key in r["_calls"]:
            if key in by_key:
                called.setdefault(key, []).append(r["name"])
    out = []
    for r in rows + list(missing.values()):
        key = (r["name"], r["type"])
        called_by = sorted(set(called.get(key, [])))
        unused = not r.get("missing") and r["type"] in ("プログラム", "コピー句", "画面") and not called_by
        note = r["auto_note"]
        if unused and r["online"]:
            note = "。".join(x for x in (note, "オンライン（CICS）のプログラムは、取引から起こされることがある") if x)
        out.append({"name": r["name"], "type": r["type"], "file": r["file"], "lines": r["lines"],
                    "calls": sorted({n for n, _ in r["_calls"]}), "called_by": called_by,
                    "unused": unused, "missing": bool(r.get("missing")), "auto_note": note})
    return out


def merge(old: dict, found: list[dict]) -> tuple[dict, list[str]]:
    """前の原本に数えた結果を重ねる。人が書いた項目と ID は残す。(原本, 今回の一式に無い行の ID)。行は消さない。"""
    old = old if isinstance(old, dict) else {}
    items = [x for x in old.get("items") or [] if isinstance(x, dict)]
    by_key = {(str(x.get("name") or "").upper(), str(x.get("type") or "")): x for x in items}
    used = [int(m.group(1)) for x in items if (m := re.fullmatch(id_shapes.of("LA", capture=True), str(x.get("id") or "")))]
    seq = max(used, default=0)
    seen: set[int] = set()
    out = list(items)
    for f in found:
        row = by_key.get((f["name"], f["type"]))
        if row is None:
            seq += 1
            row = {"id": f"LA-{seq:03d}", "name": f["name"], "type": f["type"], "business": "", "decision": "未定", "reason_type": "", "reason": "", "note": ""}
            out.append(row)
        seen.add(id(row))
        row.update({k: f[k] for k in ("file", "lines", "calls", "called_by", "unused", "missing", "auto_note")})
    gone = [str(x.get("id")) for x in items if id(x) not in seen and str(x.get("status") or "") != "削除"]
    meta = dict(old.get("meta") or {"title": "現行資産一覧"})
    meta.setdefault("renders_to", [dict(t) for t in RENDERS])
    doc = {"meta": meta, "items": out,
           "survey": old.get("survey") or [], "data": old.get("data") or []}
    doc.update({k: v for k, v in old.items() if k not in doc})
    return doc, gone


def effective_lines(text: str, kind: str) -> set[int]:
    """注記と空の行を除いた行の番号（1 から）。"""
    out = set()
    for n, ln in enumerate(text.splitlines(), 1):
        if ln.strip() and code_lines(ln, kind):
            out.add(n)
    return out


def coverage(source: pathlib.Path, assets: dict, spec: dict, lim: dict | None = None) -> list[dict]:
    """復元の対象の資産ごとの {asset, name, total, covered, uncovered_rate, missing_file}。復元しない理由のある資産は入れない。

    広すぎる根拠（legacy.wide_evidence）は覆った行に数えない（ファイル全体を引いて率を 0% にできないように）。
    """
    by_id = {legacy.s(x.get("id")): x for x in legacy.rows(assets)}
    skip = legacy.excluded(spec)
    ranges: dict[str, list[tuple[int, int]]] = {}
    for row in legacy.spec_rows(spec):
        skip_wide = legacy.wide_evidence(row, by_id, lim or legacy.WIDE)
        for e in legacy.evidences(row):
            got = legacy.line_range(e.get("lines"))
            if got and legacy.s(e.get("asset")) not in skip_wide:
                ranges.setdefault(legacy.s(e.get("asset")), []).append(got)
    out = []
    for x in legacy.in_scope(assets):
        aid = legacy.s(x.get("id"))
        if aid in skip:
            continue
        p = pathlib.Path(source) / legacy.s(x.get("file"))
        row = {"asset": aid, "name": legacy.s(x.get("name")), "total": 0, "covered": 0, "uncovered_rate": None}
        if not legacy.s(x.get("file")) or not p.is_file() or not inside(pathlib.Path(source), p):
            out.append({**row, "missing_file": True})
            continue
        raw, cut = read_capped(p)
        if cut or unreadable(raw[:4096]):
            out.append({**row, "unreadable": True})
            continue
        lines = effective_lines(decode(raw), legacy.s(x.get("type")))
        hit = {n for n in lines if any(a <= n <= b for a, b in ranges.get(aid, []))}
        rate = round(100 * (len(lines) - len(hit)) / len(lines)) if lines else 0
        out.append({"asset": aid, "name": legacy.s(x.get("name")), "total": len(lines), "covered": len(hit), "uncovered_rate": rate})
    return out


def overall(rows: list[dict]) -> int | None:
    total = sum(r["total"] for r in rows)
    return round(100 * (total - sum(r["covered"] for r in rows)) / total) if total else None


def squeeze(t: str) -> str:
    return " ".join(t.split())


def flat(t: str) -> str:
    """日本語の突き合わせ用（全角と半角をそろえて空白を除く）。"""
    return "".join(unicodedata.normalize("NFKC", t).split())


def comment_body(line: str) -> str:
    """その行の注記の本文。注記でなければ空。"""
    for p in COMMENTS:
        m = p.search(line)
        if m:
            body = re.sub(r"\s{2,}[A-Z0-9-]{1,8}\s*$", "", m.group(1))   # 固定の欄の 73 桁目からの識別の欄
            return body.strip().strip("*=-#/ 　").strip()
    return ""


def data_values(line: str) -> list[str]:
    """データのファイルの 1 行から、写しを確かめる値（行そのものと、区切った値のうち番号・電話番号・メールアドレスの形）。"""
    out = [squeeze(line)] if len(squeeze(line)) >= MIN_VALUE else []
    for v in re.split(r"[,\t|;]", line):
        v = v.strip().strip("\"'").strip()
        if len(v) >= MIN_VALUE and re.search(r"[0-9@]", v) and not DATE.fullmatch(v):
            out.append(v)
    return out


def copied(source: pathlib.Path, docs: dict[str, dict]) -> list[str]:
    """原本の文に、一式の行や値がそのまま入っている所。[「原本の場所: 資産のファイル 行」]。

    行は空白をそろえて MIN_COPY 字以上を見る。日本語の注記は、注記の印を除いた本文を MIN_JA 字以上で見る。データのファイルは
    行と値を MIN_VALUE 字以上で見る。文書の行は、根拠（basis。文書の名前を書く）の欄には当てない。
    """
    lines: dict[str, str] = {}
    notes: dict[str, str] = {}
    texts: dict[str, str] = {}   # 文書の行
    values: dict[str, str] = {}   # データの行と値
    source = pathlib.Path(source)
    for p in files_in(source):
        if not inside(source, p) or not p.is_file():
            continue
        raw, _ = read_capped(p)   # 大きいファイルは先頭だけを突き合わせる
        if unreadable(raw[:4096]):
            continue
        kind = EXT_TYPES.get(p.suffix.lower())
        for n, ln in enumerate(decode(raw).splitlines(), 1):
            at = f"{p.relative_to(source).as_posix()} {n} 行"
            if kind == "データ":
                for v in data_values(ln):
                    values.setdefault(v, at)
                continue
            into = texts if kind == "文書" else lines
            if len(squeeze(ln)) >= MIN_COPY:
                into.setdefault(squeeze(ln), at)
            body = comment_body(ln) if kind != "文書" else ""
            if JA.search(body) and len(flat(body)) >= MIN_JA:
                notes.setdefault(flat(body), at)
            elif len(squeeze(body)) >= MIN_COPY:
                lines.setdefault(squeeze(body), at)
    out = []
    for rel, doc in docs.items():
        for where, text in legacy.walk(doc, rel):
            t, f = squeeze(text), flat(text)
            hit = next((at for v, at in values.items() if v in t), None) if len(t) >= MIN_VALUE else None
            if not hit and len(t) >= MIN_COPY:
                hit = next((at for ln, at in lines.items() if ln in t), None)
                if not hit and ".basis" not in where:
                    hit = next((at for ln, at in texts.items() if ln in t), None)
            if not hit and len(f) >= MIN_JA:
                hit = next((at for ln, at in notes.items() if ln in f), None)
            if hit:
                out.append(f"{rel} の {where}: {hit}と同じ")
    return out


def report_copied(root: pathlib.Path, source: pathlib.Path) -> int:
    """写しを標準エラーに出し、終わりの値（0 = 無い / 2 = ある）を返す。"""
    hits = copied(source, {rel: legacy.load(root, rel) for rel in legacy.DOCS})
    for h in hits:
        print(f"legacy_scan: LG2 一式の中身が写っている。{h}", file=sys.stderr)
    return 2 if hits else 0


def run_coverage(root: pathlib.Path, source: pathlib.Path, write: bool) -> int:
    assets, spec = legacy.load(root, legacy.ASSETS), legacy.load(root, legacy.SPEC)
    if not legacy.rows(assets):
        print(f"legacy_scan: {legacy.ASSETS} が無い。先に --write で現行資産一覧を作る", file=sys.stderr)
        return 1
    rows = coverage(source, assets, spec, legacy.limits(root))
    print(f"legacy_scan: 復元していない行の率（注記と空の行・広すぎる根拠を除く）。全体 {overall(rows) if rows else 0}%・対象 {len(rows)} 資産")
    for r in rows:
        if r.get("missing_file"):
            print(f"- {r['asset']} {r['name']}: 一式にファイルが無い")
        elif r.get("unreadable"):
            print(f"- {r['asset']} {r['name']}: 文字として読めないか大きいので数えていない")
        else:
            print(f"- {r['asset']} {r['name']}: {r['uncovered_rate']}%（{r['total']} 行のうち {r['total'] - r['covered']} 行）")
    out = legacy.left_out(assets, spec)
    print(f"legacy_scan: 分母から外した資産 {len(out)} 件" + (f"（{legacy.by_reason(out)}）" if out else ""))
    for x in out:
        print(f"- {x['asset']} {x['name']}: {x['how']}。{x['reason_type']}（{x['reason']}）")
    code = report_copied(root, source)
    if write:
        path = root / COVERAGE
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = {"meta": {"title": "現行仕様の復元していない率", "scanned_on": datetime.date.today().isoformat(),
                        "renders_to": [{"doc": "DOC-R05", "part": "5"}]}, "items": rows}
        path.write_text("# tools/legacy_scan.py --coverage が書く。手で直さない\n" + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
        print(f"legacy_scan: {COVERAGE} に書いた")
    return code


HEADER = """# 現行資産一覧（DOC-R14）の原本。items の file・lines・calls・called_by・unused・missing・auto_note は
# tools/legacy_scan.py が書き直す。業務の名前（business。分からなければ unknown）・移す／移さない（decision）・理由・備考は人と担当が書く。
# ソースの本文は写さない
"""


def dump(doc: dict) -> str:
    return HEADER + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=1000)


def summary(found: list[dict]) -> str:
    by: dict[str, list[int]] = {}
    for f in found:
        if not f["missing"]:
            c = by.setdefault(f["type"], [0, 0])
            c[0] += 1
            c[1] += f["lines"]
    out = [f"- {k}: {n} 件・{ln} 行" for k, (n, ln) in sorted(by.items())]
    miss = [f["name"] for f in found if f["missing"]]
    unused = [f["name"] for f in found if f["unused"]]
    out.append(f"- 足りない資産（呼ばれているのに一式に無い）: {len(miss)} 件 {' '.join(miss)}".rstrip())
    out.append(f"- どこからも呼ばれない資産: {len(unused)} 件 {' '.join(unused)}".rstrip())
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--source", required=True, help="現行資産を置いたディレクトリ（案件のリポジトリの外）")
    ap.add_argument("--coverage", action="store_true", help="現行仕様書の根拠の行が覆っていない率を出す")
    ap.add_argument("--check", action="store_true", help="原本に一式の写しが無いかだけを確かめる（何も書かない）")
    ap.add_argument("--write", action="store_true", help=f"{OUT}（--coverage では {COVERAGE}）に書く")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    why = [w for w in mig_entry.check(root, a.source)[0] if "現行資産のパス" in w]   # 種別の確かめは mig_entry で行う
    if why:
        for w in why:
            print(f"legacy_scan: {w}", file=sys.stderr)
        return 1
    if a.check:
        code = report_copied(root, pathlib.Path(a.source).expanduser())
        print("legacy_scan: 原本に写しは無い" if not code else "legacy_scan: 原本に写しがある。業務の言葉の文に直す")
        return code
    if a.coverage:
        return run_coverage(root, pathlib.Path(a.source).expanduser(), a.write)
    found = scan(pathlib.Path(a.source).expanduser())
    print("legacy_scan: 数えた結果")
    print(summary(found))
    if not a.write:
        print("（--write を付けると原本に書く）")
        return 0
    path = root / OUT
    old = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    doc, gone = merge(old or {}, found)
    doc["meta"]["scanned_on"] = datetime.date.today().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(doc), encoding="utf-8")
    code = report_copied(root, pathlib.Path(a.source).expanduser())
    print(f"legacy_scan: {OUT} に {len(doc['items'])} 行を書いた")
    if gone:
        print(f"legacy_scan: 今回の一式に無い行が {len(gone)} 件ある（消していない）: {' '.join(gone)}")
    return code


if __name__ == "__main__":
    sys.exit(main())
