#!/usr/bin/env python3
"""ui_parts — 画面の型と共通部品（docs/02-design/02-screens/ui-parts.yaml）の読み方・検査・繰り返しの数え方。

  uv run python tools/ui_parts.py scan                # 画面の仕様から繰り返しを数えて、共通にする候補を出す
  uv run python tools/ui_parts.py uses                # 型・部品・共通メッセージを使う画面と呼ぶ API（直すときの影響）
  uv run python tools/ui_parts.py uses PT-01 MSG-C01  # ID を絞る

原本の雛形は templates/standards/ui-parts.yaml。検査の番号（spec_check から呼ぶ）:
  UI1  原本が無い・画面に型（pattern）が無い・知らない型・型に無い区画が slots に無い・型が要る部品が欠けている
  UI2  共通メッセージの場面なのに ref でなく文言を書いている（画面だけの文言にする理由は own）・無い共通メッセージを指す（エラー）
  UI3  一覧の上限（page.max）が無い・呼ぶ API に page・size・sort が無い・sortable の列が API の並べ替えの列挙に無い
  UI4  呼ぶ API が返す共通のエラーの扱いが、型の既定にも画面にも無い
  UI5  型に操作の帯があるのに actions が無い・取り返せない操作に確認が無い・主の操作が 2 つ以上
  UI6  差し込みの書き方が placeholder と違う
  UI7  画面の区分の値の写しが、エンティティの値の並びと違う（写しをやめるなら type: enum だけ書く）
  UI8  戻る・ボタンの語尾の言い方が、決めた言い方と違う
  UI10 同じ場面の文言が 3 画面以上にあるのに、共通にするかの採否が無い（scan の候補を decided に書く）
  UI11 実装（src/web）で、社内向けと社外向けが互いに読み込む（エラー）・共有の部品の外で表や確認の窓を作る・共通の文言を書き写す
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import posixpath
import re
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
STANDARD = HERE / "templates/standards/ui-parts.yaml"
CHECKLIST = HERE / "templates/checklists/ui-parts.yaml"
STEM = "ui-parts"
ORIGINAL = "docs/02-design/02-screens/ui-parts.yaml"

KINDS = ("主", "通常", "取り返せない", "戻る")
PART_BAR = "操作の帯"
ZERO_RE = re.compile(r"(?<![0-9,.])0\s*件")
CODE_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
ENUM_RE = re.compile(r"^\s*enum\s*\((.*)\)\s*$")


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    if v in (None, "", []):
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _dicts(v) -> list[dict]:
    return [x for x in _list(v) if isinstance(x, dict)]


def _values(v) -> list[str]:
    m = ENUM_RE.match(_s(v))
    return [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []


class UI:
    """ui-parts.yaml を引ける形にしたもの。原本が無ければ exists が False。"""

    def __init__(self, doc) -> None:
        doc = doc if isinstance(doc, dict) else {}
        self.doc = doc
        self.exists = bool(doc.get("patterns") or doc.get("parts") or doc.get("messages"))
        self.patterns = {_s(p.get("id")): p for p in _dicts(doc.get("patterns"))}
        self.parts = {_s(p.get("id")): p for p in _dicts(doc.get("parts"))}
        self.messages = {_s(m.get("id")): m for m in _dicts(doc.get("messages"))}
        self.by_code = {_s(m.get("code")): m for m in self.messages.values() if _s(m.get("code"))}
        self.common_codes = [_s(c) for c in _list(doc.get("common_codes")) if _s(c)]
        self.placeholder = _s(doc.get("placeholder")) or "{項目名}"
        self.wording = doc.get("wording") if isinstance(doc.get("wording"), dict) else {}
        self.decided = {_s(d.get("key")): d for d in _dicts(doc.get("decided"))}

    def pattern_parts(self, pid: str) -> list[dict]:
        return [self.parts[i] for i in map(_s, _list((self.patterns.get(pid) or {}).get("parts"))) if i in self.parts]

    def defaults(self, pid: str) -> dict:
        out: dict = {}
        for p in self.pattern_parts(pid) + [self.patterns.get(pid) or {}]:
            if isinstance(p.get("defaults"), dict):
                out.update(p["defaults"])
        return out

    def handles(self, pid: str) -> set[str]:
        return {_s(c) for p in self.pattern_parts(pid) for c in _list(p.get("handles"))}

    def has_bar(self, pid: str) -> bool:
        return any(_s(p.get("name")).startswith(PART_BAR) for p in self.pattern_parts(pid))


def fill(text: str, vars_: dict) -> str:
    for k, v in (vars_ or {}).items():
        text = text.replace("{" + _s(k) + "}", _s(v)).replace("＜" + _s(k) + "＞", _s(v))
    return text


def resolve_messages(det: dict, ui: UI) -> list[dict]:
    """画面のメッセージ。ref は共通メッセージの文言を引く（common: True）。順は原本のまま。"""
    out = []
    for m in _dicts(det.get("messages")):
        ref = _s(m.get("ref"))
        if ref:
            c = ui.messages.get(ref) or {}
            out.append({"id": ref, "kind": _s(c.get("kind")), "text": fill(_s(c.get("text")), m.get("vars")),
                        "when": _s(m.get("when") or c.get("when")), "code": _s(c.get("code")), "common": True})
        else:
            out.append({"id": _s(m.get("id")), "kind": _s(m.get("kind")), "text": _s(m.get("text")), "when": _s(m.get("when")),
                        "code": "", "common": False, "own": _s(m.get("own"))})
    return out


def message_ids(det: dict) -> set[str]:
    return {_s(m.get("ref") or m.get("id")) for m in _dicts(det.get("messages"))} - {""}


def effective_list(det: dict, ui: UI) -> dict:
    """一覧の仕様に、型の既定の件数と上限を重ねる（画面の値が勝つ）。一覧が無ければ空。"""
    lst = det.get("list") if isinstance(det.get("list"), dict) else {}
    if not lst:
        return {}
    d = ui.defaults(_s(det.get("pattern")))
    base = {k: d[k] for k in ("size", "max", "over") if k in d}
    page = lst.get("page")
    if isinstance(page, dict):
        base.update(page)
    elif page not in (None, ""):
        return lst
    return {**lst, "page": base} if base else lst


def zero_scene(m: dict) -> bool:
    return bool(ZERO_RE.search(_s(m.get("when"))))


def scene_of(m: dict, ui: UI) -> str:
    """画面の固有のメッセージが当たる共通メッセージの ID（コード・場面の言葉・同じ文言）。無ければ空。"""
    blob = f"{_s(m.get('when'))} {_s(m.get('text'))}"
    codes = set(CODE_RE.findall(blob))
    for cid, c in ui.messages.items():
        if _s(c.get("code")) and _s(c.get("code")) in codes:
            return "" if c.get("each") else cid   # each: 欄ごと・場面ごとの文言を持ってよいコード（入力の誤り）
    when = _s(m.get("when"))
    for cid, c in ui.messages.items():
        for w in _list(c.get("words")):
            w = _s(w)
            if w and (ZERO_RE.search(when) if re.fullmatch(r"0\s*件", w) else w in when):
                return cid
    text = _s(m.get("text")).rstrip("。")
    for cid, c in ui.messages.items():
        if text and text == _s(c.get("text")).rstrip("。"):
            return cid
    return ""


# ---------------------------------------------------------------- API
def _deref(openapi: dict, obj):
    seen = 0
    while isinstance(obj, dict) and "$ref" in obj and seen < 10:
        cur = openapi
        for k in _s(obj["$ref"]).lstrip("#/").split("/"):
            cur = cur.get(k) if isinstance(cur, dict) else None
        obj, seen = cur, seen + 1
    return obj if isinstance(obj, dict) else {}


def api_index(openapi: dict) -> dict[str, dict]:
    """API の ID → {method, params: {名前: 引数}, codes: {エラーのコード}}。"""
    out = {}
    for _path, item in ((openapi or {}).get("paths") or {}).items():
        item = item if isinstance(item, dict) else {}
        shared = _list(item.get("parameters"))
        for method, op in item.items():
            if not isinstance(op, dict) or not op.get("x-id"):
                continue
            params = {}
            for p in shared + _list(op.get("parameters")):
                p = _deref(openapi, p)
                if p.get("name"):
                    params[_s(p["name"])] = p
            codes = {_s(c) for c in _list(op.get("x-error-codes"))}
            for r in (op.get("responses") or {}).values() if isinstance(op.get("responses"), dict) else []:
                codes |= {_s(c) for c in _list(_deref(openapi, r).get("x-error-codes"))}
            out[_s(op["x-id"])] = {"method": method.lower(), "params": params, "codes": codes - {""}}
    return out


def apis_of(det: dict) -> list[str]:
    out = [_s(x) for x in _list(det.get("calls"))]
    for e in _dicts(det.get("events")):
        out += [_s(x) for x in _list(e.get("api"))]
    return [x for x in dict.fromkeys(out) if x]


def sort_values(param: dict) -> set[str]:
    """sort の引数の並べ替えてよい列。enum の値（先頭の - と末尾の asc・desc は落とす）と、x-enum-maps-to の属性の名前。"""
    sch = param.get("schema") if isinstance(param.get("schema"), dict) else {}
    vals = _list(sch.get("enum")) or _list((sch.get("items") or {}).get("enum") if isinstance(sch.get("items"), dict) else None)
    maps = param.get("x-enum-maps-to") or sch.get("x-enum-maps-to")
    maps = maps if isinstance(maps, dict) else {}
    out = set()
    for v in vals:
        v = re.sub(r"(?i)(\s+|[,:_])?(asc|desc)$", "", _s(v).lstrip("+-"))
        out.add(v)
        if _s(maps.get(v)):
            out.add(_s(maps[v]).split(".")[-1])
    return out


# ---------------------------------------------------------------- 検査
def areas_of(det: dict) -> list[dict]:
    lay = det.get("layout") if isinstance(det.get("layout"), dict) else {}
    return _dicts(lay.get("areas"))


def slot_areas(det: dict) -> set[str]:
    slots = det.get("slots") if isinstance(det.get("slots"), dict) else {}
    return {_s(a) for v in slots.values() for a in _list(v)}


def checklist() -> dict[str, list[str]]:
    """型の名前 → 要る部品の名前（templates/checklists/ui-parts.yaml）。"""
    try:
        d = yaml.safe_load(CHECKLIST.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {_s(r.get("pattern")): [_s(x) for x in _list(r.get("parts"))] for r in _dicts(d.get("items"))}


def check(screens: dict[str, dict], ui_doc, openapi: dict, entities: list[dict]) -> list[tuple[str, str, str, str]]:
    """返す: [(level error|warn, code, 原本のパス, 文)]。screens は {SC の ID: 画面の詳細（_file か _rel がファイルのパス）}。"""
    out: list[tuple[str, str, str, str]] = []
    if not screens:
        return out
    ui = UI(ui_doc)
    if not ui.exists:
        out.append(("warn", "UI1", ORIGINAL, "画面の型と共通部品の原本が無い。templates/standards/ui-parts.yaml を写して、"
                                             "画面の詳細を書く前に型・部品・共通メッセージを 1 人が決める"))
        return out
    apis = api_index(openapi)
    ents = {_s(e.get("name")): e for e in entities}
    need = checklist()
    for pid, p in ui.patterns.items():
        have = {_s(x.get("name")) for x in ui.pattern_parts(pid)}
        for x in _list(p.get("parts")):
            if _s(x) not in ui.parts:
                out.append(("error", "UI1", ORIGINAL, f"型 {pid} が指す部品 {_s(x)} が無い"))
        omit = p.get("omit") if isinstance(p.get("omit"), dict) else {}
        lack = [n for n in need.get(_s(p.get("name")), []) if n not in have and not _s(omit.get(n))]
        if lack:
            out.append(("warn", "UI1", ORIGINAL, f"型 {pid}（{_s(p.get('name'))}）に要る部品が無い: {'・'.join(lack)}（使わないなら omit に理由）"))
    back = [_s(x) for x in _list(ui.wording.get("back"))]
    suru = _s(ui.wording.get("suru"))
    brace = not ui.placeholder.startswith(("＜", "<"))
    bad_ph = re.compile(r"[＜<][^＞>=\n]{1,20}[＞>]") if brace else re.compile(r"\{[^{}\n]{1,20}\}")
    for cid, c in ui.messages.items():
        if bad_ph.search(_s(c.get("text"))):
            out.append(("warn", "UI6", ORIGINAL, f"共通メッセージ {cid} の差し込みの書き方が {ui.placeholder} と違う"))
    for sid, det in screens.items():
        where = _s(det.get("_file") or det.get("_rel"))
        pid = _s(det.get("pattern"))
        pat = ui.patterns.get(pid)
        if not pid:
            out.append(("warn", "UI1", where, f"{sid} に型（pattern）が無い（{ORIGINAL} の型のどれで組むか）"))
        elif pat is None:
            out.append(("warn", "UI1", where, f"{sid} の型 {pid} が {ORIGINAL} に無い"))
        else:
            allowed = {_s(a) for a in _list(pat.get("areas"))} | slot_areas(det)
            extra = [_s(a.get("name")) for a in areas_of(det) if _s(a.get("name")) not in allowed]
            if extra:
                out.append(("warn", "UI1", where, f"{sid} の区画 {'・'.join(extra)} が型 {pid}（{_s(pat.get('name'))}）にも slots にも無い"))
            known = [_s(x) for x in _list(pat.get("slots"))]
            for k in (det.get("slots") or {}) if isinstance(det.get("slots"), dict) else {}:
                if _s(k) not in known:
                    out.append(("warn", "UI1", where, f"{sid} の差し込む口 {k} が型 {pid} に無い（{'・'.join(known) or 'なし'}）"))
        _messages(ui, sid, det, where, out, bad_ph)
        _lists(ui, sid, det, where, apis, out)
        _errors(ui, sid, det, where, apis, out)
        _actions(ui, sid, det, where, back, suru, out)
        _enums(sid, det, where, ents, out)
    _undecided(screens, ui, out)
    return out


def _messages(ui, sid, det, where, out, bad_ph):
    for m in _dicts(det.get("messages")):
        ref = _s(m.get("ref"))
        if ref:
            c = ui.messages.get(ref)
            if c is None:
                out.append(("error", "UI2", where, f"{sid} のメッセージ {ref} が共通メッセージ一覧に無い"))
                continue
            vars_ = m.get("vars") if isinstance(m.get("vars"), dict) else {}
            unknown = [k for k in vars_ if "{" + _s(k) + "}" not in _s(c.get("text")) and "＜" + _s(k) + "＞" not in _s(c.get("text"))]
            if unknown:
                out.append(("warn", "UI2", where, f"{sid} の {ref} の差し込み {'・'.join(map(_s, unknown))} が共通メッセージの文言に無い"))
            continue
        if bad_ph.search(_s(m.get("text"))):
            out.append(("warn", "UI6", where, f"{sid} の {_s(m.get('id'))} の差し込みの書き方が {ui.placeholder} と違う"))
        if _s(m.get("own")):
            continue
        cid = scene_of(m, ui)
        if cid:
            out.append(("warn", "UI2", where, f"{sid} の {_s(m.get('id'))} は共通メッセージ {cid} の場面に文言を書いている。"
                                              f"ref: {cid} にする（画面だけの文言にするなら own に理由）"))


def _lists(ui, sid, det, where, apis, out):
    if not isinstance(det.get("list"), dict) or not det["list"]:
        return
    lst = effective_list(det, ui)
    page = lst.get("page")
    if not (isinstance(page, dict) and _s(page.get("max"))):
        out.append(("warn", "UI3", where, f"{sid} の一覧に上限（page.max）が無い（型の既定にも無い）"))
    gets = [a for a in apis_of(det) if (apis.get(a) or {}).get("method") == "get"]
    if gets and not any({"page", "size", "sort"} <= set(apis[a]["params"]) for a in gets):
        out.append(("warn", "UI3", where, f"{sid} の一覧が呼ぶ API（{'・'.join(gets)}）に page・size・sort の引数がそろった API が無い"))
    sortable = [_s(c) for c in _list(lst.get("sortable"))]
    if not sortable:
        return
    cols = {_s(c) for c in _list(lst.get("columns"))}
    stray = [c for c in sortable if c not in cols]
    if stray:
        out.append(("warn", "UI3", where, f"{sid} の sortable の列 {'・'.join(stray)} が一覧の列に無い"))
    allowed: set[str] = set()
    for a in gets:
        if "sort" in apis[a]["params"]:
            allowed |= sort_values(apis[a]["params"]["sort"])
    lack = [c for c in sortable if c not in allowed]
    if lack:
        out.append(("warn", "UI3", where, f"{sid} の sortable の列 {'・'.join(lack)} が API の sort の並べ替えてよい列（enum・x-enum-maps-to）に無い"))


def handled_codes(ui: UI, det: dict) -> set[str]:
    """画面で扱いがある共通のエラーのコード: 型の部品の handles（文言のある分）・画面の ref・画面のメッセージと動きの文。"""
    out = ui.handles(_s(det.get("pattern"))) & set(ui.by_code)
    for m in resolve_messages(det, ui):
        out |= {m["code"]} if m["code"] else set(CODE_RE.findall(f"{m['when']} {m['text']}"))
    for e in _dicts(det.get("events")):
        out |= set(CODE_RE.findall(f"{_s(e.get('trigger'))} {_s(e.get('action'))}"))
    return out


def _errors(ui, sid, det, where, apis, out):
    common = set(ui.common_codes) | set(ui.by_code)
    have = {c for a in apis_of(det) for c in (apis.get(a) or {}).get("codes", set())} & common
    lack = sorted(have - handled_codes(ui, det))
    if lack:
        out.append(("warn", "UI4", where, f"{sid} が呼ぶ API が返す共通のエラー {'・'.join(lack)} の扱いが、型の既定にも画面にも無い"))


def _actions(ui, sid, det, where, back, suru, out):
    acts = _dicts(det.get("actions"))
    if not acts and ui.has_bar(_s(det.get("pattern"))):
        out.append(("warn", "UI5", where, f"{sid} に操作の帯の操作（actions: label・kind）が無い"))
    ids = message_ids(det) | set(ui.messages)
    if sum(1 for a in acts if _s(a.get("kind")) == "主") > 1:
        out.append(("warn", "UI5", where, f"{sid} の主の操作が 2 つ以上ある（主は 1 つ）"))
    for a in acts:
        label, kind = _s(a.get("label")), _s(a.get("kind"))
        if kind not in KINDS:
            out.append(("warn", "UI5", where, f"{sid} の操作「{label}」の kind が {'・'.join(KINDS)} のどれでもない"))
        confirm = _s(a.get("confirm"))
        if kind == "取り返せない" and not confirm:
            out.append(("warn", "UI5", where, f"{sid} の取り返せない操作「{label}」に確認のメッセージ（confirm）が無い"))
        if confirm and confirm not in ids:
            out.append(("warn", "UI5", where, f"{sid} の操作「{label}」の確認 {confirm} が、画面のメッセージにも共通メッセージにも無い"))
        if back and "戻る" in label and label not in back:
            out.append(("warn", "UI8", where, f"{sid} の「{label}」は戻るの決めた言い方（{'・'.join(back)}）に無い"))
        if suru == "付けない" and label.endswith("する"):
            out.append(("warn", "UI8", where, f"{sid} の操作「{label}」の語尾の「する」は付けない（{label[:-2]}）"))
        if suru == "付ける" and label.endswith(("登録", "確定", "承認", "保存", "更新", "削除", "出力")):
            out.append(("warn", "UI8", where, f"{sid} の操作「{label}」は語尾に「する」を付ける（{label}する）"))


def enum_copies(det: dict):
    """画面の中の区分の値の写し: (名前, maps_to, 値の並び, subset の理由)。"""
    for row in _dicts(det.get("fields")) + _dicts(det.get("search") if isinstance(det.get("search"), list) else None):
        vals = _values(row.get("type"))
        if vals and "." in _s(row.get("maps_to")):
            yield _s(row.get("name")), _s(row.get("maps_to")), vals, _s(row.get("subset"))


def attr_values(ents: dict, ref: str) -> list[str]:
    en, _, at = ref.partition(".")
    for a in _dicts((ents.get(en) or {}).get("attributes")):
        if _s(a.get("name")) == at:
            return _values(a.get("type"))
    return []


def _enums(sid, det, where, ents, out):
    seen: set[tuple] = set()
    for name, ref, vals, subset in enum_copies(det):
        real = attr_values(ents, ref)
        if not real or (ref, tuple(vals)) in seen:
            continue
        seen.add((ref, tuple(vals)))
        unknown = [v for v in vals if v not in real]
        order = [v for v in real if v in vals] != [v for v in vals if v in real]
        lack = [v for v in real if v not in vals] if not subset else []
        if unknown or order or lack:
            why = "。".join(x for x in (f"エンティティに無い値 {'・'.join(unknown)}" if unknown else "",
                                       f"画面に無い値 {'・'.join(lack)}（絞るなら subset に理由）" if lack else "",
                                       "並びが違う" if order else "") if x)
            out.append(("warn", "UI7", where, f"{sid} の「{name}」の値の写しが {ref} の値の並びと違う（{why}）。"
                                              "写しをやめるなら type: enum だけ書く（文書は maps_to から引く）"))


# ---------------------------------------------------------------- 数える
def candidates(screens: dict[str, dict], ui: UI) -> list[dict]:
    """繰り返しの候補。key は採否（decided）の行と突き合わせる。"""
    msgs: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    areas: dict[tuple, list[str]] = collections.defaultdict(list)
    backs: dict[str, list[str]] = collections.defaultdict(list)
    conds: dict[str, list[str]] = collections.defaultdict(list)
    copies: dict[str, list[str]] = collections.defaultdict(list)
    fmt: dict[str, list[str]] = collections.defaultdict(list)
    for sid, det in screens.items():
        for m in _dicts(det.get("messages")):
            if _s(m.get("ref")) or _s(m.get("own")):
                continue
            codes = [c for c in CODE_RE.findall(_s(m.get("when"))) if c != "ID"]
            if codes:
                key = f"message:{codes[0]}"
            elif zero_scene(m):
                key = "message:0件"
            else:
                key = f"text:{_s(m.get('text'))}"
            msgs[key].append((sid, _s(m.get("text"))))
        names = tuple(_s(a.get("name")) for a in areas_of(det))
        if names:
            areas[names].append(sid)
        labels = [_s(i) for a in areas_of(det) for i in _list(a.get("items")) if isinstance(i, str)]
        labels += [_s(a.get("label")) for a in _dicts(det.get("actions"))]
        for lab in dict.fromkeys(labels):
            if "戻る" in lab and len(lab) <= 20:
                backs[lab].append(sid)
        search = det.get("search")
        for c in _dicts(search.get("conditions") if isinstance(search, dict) else search):
            conds[f"{_s(c.get('name'))}（{_s(c.get('kind'))}）"].append(sid)
        for _name, ref, _vals, _sub in enum_copies(det):
            if sid not in copies[ref]:
                copies[ref].append(sid)
        for f in _dicts(det.get("fields")):
            t = _s(f.get("type")).lower()
            if _s(f.get("io")) == "表示" and t.startswith(("decimal", "date", "timestamp")):
                fmt["書式あり" if _s(f.get("format")) else "書式なし"].append(sid)
    out = []

    def add(key, kind, screens_, variants, note):
        ids = sorted(dict.fromkeys(screens_))
        d = ui.decided.get(key)
        out.append({"key": key, "kind": kind, "screens": ids, "count": len(ids), "variants": variants, "note": note,
                    "decided": _s(d.get("result")) if d else ""})

    for key, rows in msgs.items():
        texts = list(dict.fromkeys(t for _, t in rows))
        ids = list(dict.fromkeys(i for i, _ in rows))
        if len(ids) < 3:
            continue
        code = key.split(":", 1)[1]
        cm = ui.by_code.get(code) if key.startswith("message:") else None
        if cm and cm.get("each"):
            continue
        note = f"共通メッセージ {_s(cm.get('id'))} を指す" if cm else "共通メッセージに足して各画面は ref で指す"
        add(key, "メッセージ", ids, texts, note)
    for names, ids in areas.items():
        if len(ids) >= 3:
            add("areas:" + "/".join(names), "区画の並び", ids, ["→".join(names)], "型にする（pattern）")
    if len(backs) > 1:
        add("back", "戻るの言い方", [i for v in backs.values() for i in v], [f"{k} {len(v)}" for k, v in backs.items()],
            "wording.back に決める")
    for name, ids in conds.items():
        if len(set(ids)) >= 3:
            add(f"search:{name}", "検索条件", ids, [name], "部品にする（入れ方と引き方を 1 つに）")
    for ref, ids in copies.items():
        if len(ids) >= 2:
            add(f"enum:{ref}", "区分の値の写し", ids, [ref], "写しをやめて type: enum と maps_to だけにする")
    if fmt.get("書式なし"):
        add("format", "書式の無い表示の金額と日付", fmt["書式なし"],
            [f"書式なし {len(fmt['書式なし'])} 項目・書式あり {len(fmt.get('書式あり', []))} 項目"], "型ごとの既定を formats に決める")
    return sorted(out, key=lambda c: (c["kind"], -c["count"], c["key"]))


def _undecided(screens, ui, out):
    rows = [c for c in candidates(screens, ui) if c["kind"] == "メッセージ" and not c["decided"]
            and not (c["key"].startswith("message:") and ui.by_code.get(c["key"].split(":", 1)[1]))
            and not (c["key"] == "message:0件" and any(re.fullmatch(r"0\s*件", _s(w)) for m in ui.messages.values() for w in _list(m.get("words"))))]
    if rows:
        keys = "・".join(f"{c['key']}（{c['count']} 画面）" for c in rows[:5])
        out.append(("warn", "UI10", ORIGINAL, f"繰り返しの候補 {len(rows)} 件の採否が無い: {keys}{' ほか' if len(rows) > 5 else ''}。"
                                              "`uv run python tools/ui_parts.py scan` で見て、共通にするなら messages、しないなら decided に理由を書く"))


# ---------------------------------------------------------------- 使う所（影響）
def uses(screens: dict[str, dict], ui_doc, openapi: dict, ids: list[str] | None = None) -> list[dict]:
    """型・部品・共通メッセージごとの、使う画面と呼ぶ API。部品は型を通じて、メッセージは ref と型の既定（API が返すコード）で当てる。"""
    ui = UI(ui_doc)
    apis = api_index(openapi)
    by_pat: dict[str, list[str]] = collections.defaultdict(list)
    by_msg: dict[str, list[str]] = collections.defaultdict(list)
    for sid, det in screens.items():
        pid = _s(det.get("pattern"))
        by_pat[pid].append(sid)
        refs = {_s(m.get("ref")) for m in _dicts(det.get("messages"))}
        codes = {c for a in apis_of(det) for c in (apis.get(a) or {}).get("codes", set())}
        for cid, m in ui.messages.items():
            code = _s(m.get("code"))
            if cid in refs or (code and code in codes and code in ui.handles(pid)):
                by_msg[cid].append(sid)
    rows = [(pid, "型", _s(p.get("name")), by_pat.get(pid, [])) for pid, p in ui.patterns.items()]
    for pid, p in ui.parts.items():
        hit = [s for q in ui.patterns if pid in map(_s, _list(ui.patterns[q].get("parts"))) for s in by_pat.get(q, [])]
        rows.append((pid, "部品", _s(p.get("name")), sorted(dict.fromkeys(hit))))
    rows += [(cid, "共通メッセージ", fill(_s(m.get("text")), {}), by_msg.get(cid, [])) for cid, m in ui.messages.items()]
    return [{"id": i, "kind": k, "name": n, "screens": sorted(s),
             "apis": sorted({a for sid in s for a in apis_of(screens.get(sid) or {})})}
            for i, k, n, s in rows if not ids or i in ids]


# ---------------------------------------------------------------- 実装（src/web）
SRC_EXT = (".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte")
IMPORT_RE = re.compile(r"""(?:\bfrom\s+|\bimport\s*\(\s*|\brequire\s*\(\s*|^\s*import\s+)['"]([^'"]+)['"]""", re.M)
RAW_RE = re.compile(r"<table\b|<dialog\b|\b(?:window\.)?(?:confirm|alert)\s*\(")
SIDES = ("internal", "portal")


def _target(src_rel: str, spec: str) -> str:
    """import の指定を src/web からの相対パスにする（相対と別名 @internal/… @portal/… の形）。分からなければ空。"""
    if spec.startswith("."):
        return posixpath.normpath(posixpath.join(posixpath.dirname(src_rel), spec))
    m = re.match(r"^(?:@|~/?|src/web/|@/)(?:web/)?(internal|portal|shared)(/.*)?$", spec)
    return (m.group(1) + (m.group(2) or "")) if m else ""


def code_check(root: pathlib.Path, ui_doc) -> list[tuple[str, str, str, str]]:
    web = root / "src/web"
    if not any((web / s).is_dir() for s in SIDES):
        return []
    ui = UI(ui_doc)
    out: list[tuple[str, str, str, str]] = []
    if not (web / "shared").is_dir():
        return [("warn", "UI11", "src/web/shared", "画面の共通の置き場所（src/web/shared）が無い。共通部品を先に作る")]
    if not any(re.search(r"catalog|見本", p.name, re.I) for p in (web / "shared").rglob("*")):
        out.append(("warn", "UI11", "src/web/shared", "部品の見本の画面（名前に catalog を含むファイル）が無い。visual-check はここを撮る"))
    texts = [(cid, _s(m.get("text")).split("{")[0].rstrip("。")) for cid, m in ui.messages.items()]
    texts = [(c, t) for c, t in texts if len(t) >= 8]
    for side in ("shared", *SIDES):
        for p in sorted((web / side).rglob("*")):
            if p.suffix not in SRC_EXT or not p.is_file() or "node_modules" in p.parts:
                continue
            rel = p.relative_to(web).as_posix()
            where = f"src/web/{rel}"
            src = p.read_text(encoding="utf-8", errors="ignore")
            for spec in IMPORT_RE.findall(src):
                t = _target(rel, spec).split("/")[0]
                if (side == "shared" and t in SIDES) or (side in SIDES and t in SIDES and t != side):
                    out.append(("error", "UI11", where, f"{side} が {t} を読み込んでいる（{spec}）。共有は src/web/shared に置く"))
            if side == "shared" or ".test." in p.name or ".spec." in p.name:
                continue
            if RAW_RE.search(src):
                out.append(("warn", "UI11", where, "表・確認の窓を画面の中で作っている。src/web/shared の部品を使う（足りなければ共通部品に足す）"))
            for cid, t in texts:
                if t in src:
                    out.append(("warn", "UI11", where, f"共通メッセージ {cid} の文言を書き写している。共有の表から引く"))
                    break
    return out


# ---------------------------------------------------------------- コマンド
def load(root: pathlib.Path) -> tuple[dict[str, dict], dict, dict, list[dict]]:
    """(画面の詳細, ui-parts, openapi, エンティティ)。業務は project.yaml の project.business（無ければ main）。"""
    def read(p):
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            return {}
        return d if isinstance(d, dict) else {}
    proj = read(root / "project.yaml").get("project") or {}
    sd = root / "specs/design" / str(proj.get("business") or "main")
    screens = {}
    for p in sorted((sd / "screens").glob("*.yaml")):
        d = read(p)
        if d.get("id"):
            screens[str(d["id"])] = {**d, "_file": p.relative_to(root).as_posix()}
    ents = [read(p) for p in sorted((sd / "entities").glob("*.yaml"))]
    return screens, read(root / ORIGINAL), read(sd / "openapi.yaml"), ents


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["scan", "uses"])
    ap.add_argument("ids", nargs="*", help="uses で絞る ID（PT-NN・PA-NN・MSG-CNN）")
    ap.add_argument("--root", default=str(HERE))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    screens, ui_doc, openapi, _ = load(pathlib.Path(a.root))
    if not screens:
        print("画面の詳細（specs/design/{業務}/screens/）が無い", file=sys.stderr)
        return 1
    if a.command == "scan":
        rows = candidates(screens, UI(ui_doc))
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1))
            return 0
        print(f"画面 {len(screens)}・繰り返しの候補 {len(rows)}（採否は {ORIGINAL} の decided に key と result・reason を書く）\n")
        print("| key | 種類 | 画面の数 | 揺れ | 提案 | 採否 |\n|---|---|---|---|---|---|")
        for c in rows:
            v = c["variants"]
            vt = (f"{len(v)} 通り: " if len(v) > 1 else "") + " / ".join(v[:3]) + (" ほか" if len(v) > 3 else "")
            print(f"| {c['key'].replace('|', '／')} | {c['kind']} | {c['count']} | {vt} | {c['note']} | {c['decided'] or '—'} |")
        return 0
    rows = uses(screens, ui_doc, openapi, a.ids or None)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    print("| ID | 種類 | 名前・文言 | 使う画面 | 呼ぶ API |\n|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['id']} | {r['kind']} | {r['name']} | {'・'.join(r['screens']) or '—'} | {'・'.join(r['apis']) or '—'} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
