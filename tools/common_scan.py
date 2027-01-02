#!/usr/bin/env python3
"""common_scan — 原本の繰り返しを数えて共通にする候補を出し、画面の型と共通部品を検査する。

  uv run python tools/common_scan.py scan            # 数えて docs/02-design/common-candidates.yaml を作り直す（採否の欄は消さない）
  uv run python tools/common_scan.py scan --no-write # 数えて出すだけ
  uv run python tools/common_scan.py uses            # 型・部品・共通メッセージを使う画面と呼ぶ API
  uv run python tools/common_scan.py uses PT-01      # ID を絞る

出どころは 2 つ。業務によらない点検表（templates/standards/common-parts.yaml）と、この案件の原本の数え。
数える層は 画面・API・バッチ・帳票・テスト・文書。今の版が数えるのは画面と API で、ほかの層は点検表の項目だけを出す。
閾値（同じ形が 3 か所以上）は仮の値。試しの案件で誤検知を数えてから決める。

部品の原本は docs/02-design/02-screens/ui-parts.yaml（雛形 templates/standards/ui-parts.yaml）。検査の番号（spec_check から呼ぶ）:
  UI1  原本が無い・画面に型（pattern）が無い・知らない型・型に無い区画が slots に無い・型が要る部品が欠けている
  UI2  共通メッセージの場面なのに ref でなく文言を書いている（画面だけの文言にする理由は own）・無い共通メッセージを指す（エラー）
  UI3  一覧の上限（page.max）が無い・呼ぶ API に page・size・sort が無い・sortable の列が API の並べ替えの列挙に無い
  UI4  呼ぶ API が返す共通のエラーの扱いが、型の既定にも画面にも無い
  UI5  型に操作の帯があるのに actions が無い・取り返せない操作に確認が無い・主の操作が 2 つ以上
  UI6  差し込みの書き方が placeholder と違う
  UI7  画面の区分の値の写しが、エンティティの値の並びと違う（写しをやめるなら type: enum だけ書く）
  UI8  戻る・ボタンの語尾の言い方が、決めた言い方と違う
  UI10 共通の候補に採否（decision）が無い・理由や行き先が無い
  UI11 実装（src/web）: 業務の画面が部品の元の道具（部品の wraps）を直接読み込む・表や確認の窓を作る・共通の文言を写す・
       社内向けと社外向けの読み込み（エラー）。コメントと文字列は除いて読み、別名は tsconfig の paths から引く。言い換えの写しは見ない（目視）。
       共通の置き場（src/web/shared）と部品の見本の画面が無いことは、実装の検査（spec_check --build）だけで言う
  UI12 部品に使いやすさの決まり（a11y: WCAG 2.2 の基準の番号と決め事）が無い
  UI13 色と寸法のトークンが無い・意味の名前に値を直に書いている・参照が切れている・文字と地の対比が足りない（WCAG 1.4.3・1.4.11）
  UI14 廃止にした型・部品・共通メッセージ（status: 廃止。置き換え先は replaced_by）を使っている
  UI15 部品の決め事の確認の方法（checked_by: 検査の番号か 目視）の知らない値と、目視の件数（情報）
UI9 は欠番（カンマで切れた値は spec_check の Y5 が受け持つ）。
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import posixpath
import re
import sys

import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
STANDARD = HERE / "templates/standards/ui-parts.yaml"
CHECKLIST = HERE / "templates/checklists/ui-parts.yaml"
STEM = "ui-parts"
ORIGINAL = "docs/02-design/02-screens/ui-parts.yaml"
CHECKPOINTS = HERE / "templates/standards/common-parts.yaml"
CANDIDATES = "docs/02-design/common-candidates.yaml"

THRESHOLD = 3   # 同じ形が何か所で候補にするか（仮。試しの案件で誤検知を数えてから決める）
LAYERS = ("画面", "API", "バッチ", "帳票", "テスト", "文書")
DECISIONS = ("採る", "採らない", "保留")
OWNERS = {"画面": "ux-designer", "API": "interface-designer", "バッチ": "function-designer", "帳票": "ux-designer",
          "テスト": "test-designer", "文書": "system-architect"}
# WCAG 2.2 の適合の水準 A と AA の達成基準（55）。UI12 は部品の a11y の番号がここにあるかを見る
WCAG_AA = frozenset("""1.1.1 1.2.1 1.2.2 1.2.3 1.2.4 1.2.5 1.3.1 1.3.2 1.3.3 1.3.4 1.3.5 1.4.1 1.4.2 1.4.3 1.4.4 1.4.5 1.4.10
1.4.11 1.4.12 1.4.13 2.1.1 2.1.2 2.1.4 2.2.1 2.2.2 2.3.1 2.4.1 2.4.2 2.4.3 2.4.4 2.4.5 2.4.6 2.4.7 2.4.11 2.5.1 2.5.2 2.5.3 2.5.4 2.5.7
2.5.8 3.1.1 3.1.2 3.2.1 3.2.2 3.2.3 3.2.4 3.2.6 3.3.1 3.3.2 3.3.3 3.3.4 3.3.7 3.3.8 4.1.2 4.1.3""".split())
# 対比の組の種類ごとの下限（WCAG 2.2 の 1.4.3 と 1.4.11）
CONTRAST_MIN = {"文字": 4.5, "大きい文字": 3.0, "部品": 3.0}
ALIAS_RE = re.compile(r"^\{([^{}]+)\}$")
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

KINDS = ("主", "通常", "取り返せない", "戻る")
PART_BAR = "操作の帯"
ZERO_RE = re.compile(r"(?<![0-9,.])0\s*件")
WORD_RE = re.compile(r"\b[A-Z][A-Z0-9_]{2,}\b")   # エラーのコードの形。下線の無いもの（FORBIDDEN）は知っているコードだけを拾う
RETIRED = ("廃止", "削除")
CHECK_MARKS = frozenset({f"UI{i}" for i in range(1, 16)} | {"D17", "目視"})
ENUM_RE = re.compile(r"^\s*enum\s*\((.*)\)\s*$")


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    if v in (None, "", []):
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _dicts(v) -> list[dict]:
    return [x for x in _list(v) if isinstance(x, dict)]


def codes_in(text: str, known=()) -> list[str]:
    """文の中のエラーのコード。下線のある語と、知っているコード（原本・API の定義）。"""
    return list(dict.fromkeys(w for w in WORD_RE.findall(text) if "_" in w or w in known))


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
        self.retired = {i: _s(x.get("replaced_by")) for rows in (self.patterns, self.parts, self.messages)
                        for i, x in rows.items() if _s(x.get("status")) in RETIRED}   # 廃止の ID → 置き換え先
        self.live = {i: m for i, m in self.messages.items() if i not in self.retired}
        self.by_code = {_s(m.get("code")): m for m in self.live.values() if _s(m.get("code"))}
        self.common_codes = [_s(c) for c in _list(doc.get("common_codes")) if _s(c)]
        self.codes = set(self.by_code) | set(self.common_codes)
        self.placeholder = _s(doc.get("placeholder")) or "{項目名}"
        self.wording = doc.get("wording") if isinstance(doc.get("wording"), dict) else {}
        self.tokens = tokens_of(doc.get("tokens"))
        self.contrast = _dicts(doc.get("contrast"))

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


# ---------------------------------------------------------------- トークン（色と寸法）
def tokens_of(node, path: tuple = (), type_: str = "") -> dict[str, dict]:
    """tokens の木を {名前の道（color.base.墨）: {value, type, description}} にする。
    形は W3C Design Tokens Community Group の下書きの $value・$type（親から引き継ぐ）・{道} の参照に合わせる。"""
    out: dict[str, dict] = {}
    if not isinstance(node, dict):
        return out
    type_ = _s(node.get("$type")) or type_
    if "$value" in node:
        out[".".join(path)] = {"value": node["$value"], "type": type_, "description": _s(node.get("$description"))}
        return out
    for k, v in node.items():
        if not _s(k).startswith("$"):
            out.update(tokens_of(v, path + (_s(k),), type_))
    return out


def token_value(tokens: dict, name: str):
    """参照をたどった値。切れた参照と回る参照は None。"""
    seen = set()
    while name in tokens and name not in seen:
        seen.add(name)
        v = tokens[name]["value"]
        m = ALIAS_RE.match(_s(v)) if isinstance(v, str) else None
        if not m:
            return v
        name = m.group(1)
    return None


def hex_of(v) -> str:
    h = _s(v.get("hex") if isinstance(v, dict) else v)
    return h.upper() if HEX_RE.match(h) else ""


def contrast_ratio(a: str, b: str) -> float:
    """WCAG の相対輝度の比（#RRGGBB の 2 色）。"""
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def contrast_rows(ui: "UI") -> list[dict]:
    """対比の組ごとの {fg, bg, kind, use, min, ratio}。色が引けない組は ratio が None。"""
    out = []
    for c in ui.contrast:
        fg, bg, kind = _s(c.get("fg")), _s(c.get("bg")), _s(c.get("kind")) or "文字"
        a, b = hex_of(token_value(ui.tokens, fg)), hex_of(token_value(ui.tokens, bg))
        out.append({"fg": fg, "bg": bg, "kind": kind, "use": _s(c.get("use")), "min": CONTRAST_MIN.get(kind, 4.5),
                    "ratio": contrast_ratio(a, b) if a and b else None})
    return out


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
    codes = set(codes_in(blob, ui.codes))
    for cid, c in ui.live.items():
        if _s(c.get("code")) and _s(c.get("code")) in codes:
            return "" if c.get("each") else cid   # each: 欄ごと・場面ごとの文言を持ってよいコード（入力の誤り）
    when = _s(m.get("when"))
    for cid, c in ui.live.items():
        for w in _list(c.get("words")):
            w = _s(w)
            if w and (ZERO_RE.search(when) if re.fullmatch(r"0\s*件", w) else w in when):
                return cid
    text = _s(m.get("text")).rstrip("。")
    for cid, c in ui.live.items():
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


def check(screens: dict[str, dict], ui_doc, openapi: dict, entities: list[dict],
          recorded=None) -> list[tuple[str, str, str, str]]:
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
    _decisions(screens, ui, openapi, recorded, out)
    _token_checks(ui, out)
    _a11y(ui, out)
    _retired(screens, ui, out)
    _marks(ui, out)
    return out


def _retired(screens, ui, out):
    def to(i):
        r = ui.retired.get(i)
        return f"置き換え先は {r}" if r else "指す先を直すか、外す"
    for i, r in ui.retired.items():
        if r and r not in ui.patterns and r not in ui.parts and r not in ui.messages:
            out.append(("warn", "UI14", ORIGINAL, f"廃止の {i} の置き換え先 {r} が原本に無い"))
    for pid, p in ui.patterns.items():
        if pid in ui.retired:
            continue
        for x in map(_s, _list(p.get("parts"))):
            if x in ui.retired:
                out.append(("warn", "UI14", ORIGINAL, f"型 {pid} が廃止の部品 {x} を使っている（{to(x)}）"))
    for sid, det in screens.items():
        used = [_s(det.get("pattern"))]
        used += [_s(m.get("ref")) for m in _dicts(det.get("messages"))]
        used += [_s(e.get("message")) for e in _dicts(det.get("events"))]
        used += [_s(a.get("confirm")) for a in _dicts(det.get("actions"))]
        for i in dict.fromkeys(used):
            if i in ui.retired:
                out.append(("warn", "UI14", _s(det.get("_file") or det.get("_rel")), f"{sid} が廃止の {i} を使っている（{to(i)}）"))


def rule_rows(part: dict) -> list[dict]:
    """部品の決め事と使いやすさの決まりを {rule, checked_by} の並びにする（文字だけの行は印なし）。"""
    return [x if isinstance(x, dict) else {"rule": _s(x)} for x in _list(part.get("rules")) + _list(part.get("a11y"))]


def _marks(ui, out):
    rows = [(pid, r) for pid, p in ui.parts.items() if pid not in ui.retired for r in rule_rows(p)]
    if not rows:
        return
    unknown = [f"{pid} の {_s(r.get('checked_by'))}" for pid, r in rows if _s(r.get("checked_by")) not in CHECK_MARKS | {""}]
    if unknown:
        out.append(("warn", "UI15", ORIGINAL, f"決め事の checked_by が検査の番号でも目視でもない: {'・'.join(unknown)}"))
    eyes = sum(1 for _, r in rows if _s(r.get("checked_by")) in ("", "目視"))
    out.append(("warn", "UI15", ORIGINAL, f"部品の決め事と使いやすさの決まり {len(rows)} 件のうち、機械で確認しないもの（目視）が {eyes} 件。"
                                          "設計とコードのレビューで見る"))


def _token_checks(ui, out):
    if not ui.tokens:
        out.append(("warn", "UI13", ORIGINAL, "色・文字の大きさ・余白のトークン（tokens）が無い。画面の担当が値を直に書き、画面ごとに色と余白がずれる"))
        return
    for name, t in ui.tokens.items():
        v = t["value"]
        alias = ALIAS_RE.match(_s(v)) if isinstance(v, str) else None
        if alias and token_value(ui.tokens, name) is None:
            out.append(("error", "UI13", ORIGINAL, f"トークン {name} の参照 {alias.group(1)} が引けない"))
        elif ".role." in f".{name}." and not alias:
            out.append(("warn", "UI13", ORIGINAL, f"意味のトークン {name} に値を直に書いている。素の値（base）に置いて {{道}} で指す"))
    if not ui.contrast:
        out.append(("warn", "UI13", ORIGINAL, "文字と地の対比を確認する組（contrast）が無い"))
    for r in contrast_rows(ui):
        pair = f"{r['fg']} と {r['bg']}"
        if r["kind"] not in CONTRAST_MIN:
            out.append(("warn", "UI13", ORIGINAL, f"対比の組 {pair} の種類 {r['kind']} が {'・'.join(CONTRAST_MIN)} のどれでもない"))
        if r["ratio"] is None:
            out.append(("error", "UI13", ORIGINAL, f"対比の組 {pair} の色が引けない（色のトークンを指す）"))
        elif r["ratio"] < r["min"]:
            out.append(("warn", "UI13", ORIGINAL, f"対比の組 {pair}（{r['use'] or r['kind']}）の比が {r['ratio']:.2f} で、下限の {r['min']} に足りない"))


def _a11y(ui, out):
    for pid, p in ui.parts.items():
        rows = _dicts(p.get("a11y"))
        if not rows:
            out.append(("warn", "UI12", ORIGINAL, f"部品 {pid}（{_s(p.get('name'))}）に使いやすさの決まり（a11y: sc と rule）が無い"))
            continue
        bad = [_s(r.get("sc")) for r in rows if _s(r.get("sc")) not in WCAG_AA or not _s(r.get("rule"))]
        if bad:
            out.append(("warn", "UI12", ORIGINAL, f"部品 {pid} の a11y の {'・'.join(bad)} が WCAG 2.2 の A・AA の基準の番号でないか、決め事が無い"))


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
        out |= {m["code"]} if m["code"] else set(codes_in(f"{m['when']} {m['text']}", ui.codes))
    for e in _dicts(det.get("events")):
        out |= set(codes_in(f"{_s(e.get('trigger'))} {_s(e.get('action'))}", ui.codes))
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


# ---------------------------------------------------------------- 数える（見つける）
def _raw(key, kind, ids, variants, found, note):
    return {"key": key, "kind": kind, "where": sorted(dict.fromkeys(ids)), "variants": variants, "found": found, "note": note}


def each_codes(ui: UI) -> set[str]:
    """欄ごと・場面ごとの文言を持ってよいコード。原本を写す前は雛形の決めを使う。"""
    msgs = ui.messages.values() if ui.exists else _dicts(standard().get("messages"))
    return {_s(m.get("code")) for m in msgs if m.get("each")}


def standard() -> dict:
    try:
        return yaml.safe_load(STANDARD.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def _scene_groups(rows: list[tuple[str, dict]]) -> list[list[tuple[str, dict]]]:
    """コードも 0 件でもないメッセージを場面（種類と、数と括弧を除いた出る場面）でまとめる。
    確認の文言は、結びが 8 字以上同じものも 1 つにする（「…捨てて戻りますか」の言い方の揺れ）。"""
    groups: dict[tuple, list] = collections.defaultdict(list)
    for sid, m in rows:
        when = re.sub(r"（[^（）]*）|\([^()]*\)|[0-9,．.\s]+", "", _s(m.get("when")))
        groups[(_s(m.get("kind")), when or _s(m.get("text")))].append((sid, m))
    out: list[tuple[str, list]] = []
    for (kind, _), g in sorted(groups.items(), key=lambda x: -len(x[1])):
        ends = {_s(m.get("text")).rstrip("。")[-8:] for _, m in g if len(_s(m.get("text")).rstrip("。")) >= 8}
        hit = next((o for o in out if kind == "確認" and o[0] == kind
                    and ends & {_s(m.get("text")).rstrip("。")[-8:] for _, m in o[1]}), None)
        if hit:
            hit[1].extend(g)
        else:
            out.append((kind, list(g)))
    return [g for _, g in out]


def count_screens(screens: dict, ui: UI, openapi: dict, threshold: int) -> list[dict]:
    """画面の繰り返し: 共通メッセージ・区画の並び・戻るの言い方・検索条件・区分の値の写し・書式。"""
    known = ui.codes | {c for a in api_index(openapi).values() for c in a["codes"]}
    msgs: dict[str, list[tuple[str, dict]]] = collections.defaultdict(list)
    rest: list[tuple[str, dict]] = []
    areas: dict[tuple, list[str]] = collections.defaultdict(list)
    backs: dict[str, list[str]] = collections.defaultdict(list)
    conds: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    copies: dict[str, list[str]] = collections.defaultdict(list)
    fmt: dict[str, list[str]] = collections.defaultdict(list)
    formats = {_s(f.get("match")) for f in _dicts(ui.doc.get("formats"))}
    for sid, det in screens.items():
        for m in _dicts(det.get("messages")):
            if _s(m.get("ref")) or _s(m.get("own")):
                continue
            codes = codes_in(_s(m.get("when")), known)
            if codes:
                msgs[f"message:{codes[0]}"].append((sid, m))
            elif zero_scene(m):
                msgs["message:0件"].append((sid, m))
            else:
                rest.append((sid, m))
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
            label = f"{_s(c.get('name'))}（{_s(c.get('kind'))}）"
            conds[_s(c.get("maps_to")) or label].append((sid, label))
        for _name, ref, _vals, _sub in enum_copies(det):
            copies[ref].append(sid)
        for f in _dicts(det.get("fields")):
            t = _s(f.get("type")).lower()
            kind = next((k for k in ("decimal", "date", "timestamp") if t.startswith(k)), "")
            if _s(f.get("io")) == "表示" and kind and kind not in formats:
                fmt["書式あり" if _s(f.get("format")) else "書式なし"].append(sid)
    for g in _scene_groups(rest):
        m = g[0][1]
        when = re.sub(r"（[^（）]*）|\([^()]*\)|[0-9,．.\s]+", "", _s(m.get("when"))) or _s(m.get("text"))
        msgs[f"scene:{_s(m.get('kind'))}:{when}"] += g
    out = []
    each = each_codes(ui)
    for key, rows in msgs.items():
        texts = list(dict.fromkeys(_s(m.get("text")) for _, m in rows))
        ids = list(dict.fromkeys(i for i, _ in rows))
        if len(ids) < threshold or key.split(":", 1)[1] in each:
            continue
        hits = collections.Counter(c for _, m in rows if (c := scene_of(m, ui)))
        cid = hits.most_common(1)[0][0] if hits else ""
        note = f"共通メッセージ {cid} を指す" if cid else "共通メッセージに足して各画面は ref で指す"
        out.append({**_raw(key, "メッセージ", ids, texts, f"{len(ids)} 画面で文言が {len(texts)} 通り", note), "common": cid})
    for names, ids in areas.items():
        if len(ids) >= threshold:
            out.append(_raw("areas:" + "/".join(names), "区画の並び", ids, ["→".join(names)], f"同じ区画の並びが {len(ids)} 画面", "型にする（pattern）"))
    decided = {_s(x) for x in _list(ui.wording.get("back"))}
    odd = {k: v for k, v in backs.items() if k not in decided}
    if odd and (decided or len(backs) > 1):
        out.append(_raw("back", "戻るの言い方", [i for v in odd.values() for i in v], [f"{k} {len(v)}" for k, v in odd.items()],
                        f"決めた言い方に無い戻るが {len(odd)} 通り" if decided else f"戻るの言い方が {len(backs)} 通り", "wording.back に決める"))
    for ref, rows in conds.items():
        ids = [i for i, _ in rows]
        if len(set(ids)) >= threshold:
            labels = collections.Counter(label for _, label in rows)
            found = f"条件「{labels.most_common(1)[0][0]}」が {len(set(ids))} 画面" + (f"（名前と探し方が {len(labels)} 通り）" if len(labels) > 1 else "")
            out.append(_raw(f"search:{ref}", "検索条件", ids, [f"{k} {v}" for k, v in labels.items()], found, "部品にする（入れ方と引き方を 1 つに）"))
    many = {ref: ids for ref, ids in copies.items() if len(set(ids)) >= 2}
    if many:   # 打ち手はどれも同じ（写しをやめる）なので、属性ごとに分けずに 1 件にする
        out.append(_raw("enum", "区分の値の写し", [i for ids in many.values() for i in ids],
                        [f"{ref} {len(set(ids))} 画面" for ref, ids in many.items()], f"区分の値の並びを 2 画面以上が写している属性が {len(many)} 個",
                        "写しをやめて type: enum と maps_to だけにする"))
    if len(fmt.get("書式なし", [])) >= threshold:
        out.append(_raw("format", "書式の無い表示の金額と日付", fmt["書式なし"],
                        [f"書式なし {len(fmt['書式なし'])} 項目・書式あり {len(fmt.get('書式あり', []))} 項目"],
                        f"書式の無い表示の金額と日付が {len(fmt['書式なし'])} 項目", "型ごとの既定を formats に決める"))
    return out


def count_api(screens: dict, ui: UI, openapi: dict, threshold: int) -> list[dict]:
    """API の繰り返し: 共通の引数を直に書いている・一覧の応答の形の揺れ・同じエラーのコードの組・対応の無い問い合わせの引数。"""
    inline: dict[str, list[str]] = collections.defaultdict(list)
    shapes: dict[tuple, list[str]] = collections.defaultdict(list)
    codes: dict[tuple, list[str]] = collections.defaultdict(list)
    nomap: list[str] = []
    for _path, item in ((openapi or {}).get("paths") or {}).items():
        item = item if isinstance(item, dict) else {}
        shared = _list(item.get("parameters"))
        for method, op in item.items():
            if not isinstance(op, dict) or not op.get("x-id"):
                continue
            aid = _s(op["x-id"])
            for raw in shared + _list(op.get("parameters")):
                p = _deref(openapi, raw)
                name = _s(p.get("name"))
                if name in ("page", "size", "sort", "format") and "$ref" not in (raw or {}):
                    inline[name].append(aid)
                elif name and p.get("in") == "query" and name not in ("page", "size", "sort", "format") \
                        and not (p.get("x-maps-to") or (p.get("schema") or {}).get("x-maps-to")):
                    nomap.append(f"{aid} {name}")
            responses = op.get("responses") if isinstance(op.get("responses"), dict) else {}
            own = {_s(c) for c in _list(op.get("x-error-codes"))}
            for status, r in responses.items():
                if "$ref" not in (r or {}):
                    own |= {_s(c) for c in _list((r or {}).get("x-error-codes"))}
                if _s(status) == "200" and method.lower() == "get":
                    content = _deref(openapi, r).get("content") or {}
                    sch = _deref(openapi, (content.get("application/json") or {}).get("schema"))
                    props = sch.get("properties") if isinstance(sch.get("properties"), dict) else {}
                    arrays = {k for k, v in props.items() if _deref(openapi, v).get("type") == "array"}
                    paged = any(_s(_deref(openapi, x).get("name")) == "page" for x in shared + _list(op.get("parameters")))
                    if arrays and (paged or "items" in arrays):   # 明細の配列を持つ詳細の応答は一覧でない
                        shapes[tuple(sorted(props))].append(aid)
            if len(own - {""}) >= 2:
                codes[tuple(sorted(own - {""}))].append(aid)
    out = []
    for name, ids in inline.items():
        if len(ids) >= threshold:
            out.append(_raw(f"api:param:{name}", "一覧の引数", ids, [name], f"{len(ids)} API が {name} を共通の定義を引かずに書いている",
                            "components の引数にして引く"))
    total = sum(len(v) for v in shapes.values())
    if total >= threshold and len(shapes) > 1:
        out.append(_raw("api:shape", "一覧の応答の形", [i for v in shapes.values() for i in v],
                        [f"{'・'.join(k)} {len(v)}" for k, v in shapes.items()], f"一覧の応答の形が {len(shapes)} 通り",
                        "共通の形を 1 つに決める"))
    for k, ids in codes.items():
        if len(ids) >= threshold:
            out.append(_raw("api:codes:" + "+".join(k), "エラーのコードの組", ids, [", ".join(k)], f"同じエラーの組を {len(ids)} API に書いている",
                            "components の応答にして引く"))
    if len(nomap) >= threshold:
        out.append(_raw("api:no-maps-to", "対応の無い問い合わせの引数", [x.split()[0] for x in nomap], nomap[:20],
                        f"x-maps-to の無い問い合わせの引数が {len(nomap)} 個", "エンティティ.属性への対応を書く"))
    return out


# 層ごとの数える関数。ほかの層（バッチ・帳票・テスト・文書）は次の版で足す（今は点検表の項目だけが出る）
COUNTERS = {"画面": count_screens, "API": count_api, "バッチ": None, "帳票": None, "テスト": None, "文書": None}


def checkpoints() -> list[dict]:
    try:
        d = yaml.safe_load(CHECKPOINTS.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    return _dicts(d.get("items"))


def threshold_of(recorded) -> int:
    meta = (recorded or {}).get("meta") if isinstance(recorded, dict) else None
    v = (meta or {}).get("threshold")
    return v if isinstance(v, int) and v >= 2 else THRESHOLD


def candidates(screens: dict[str, dict], ui: UI, openapi: dict | None = None, threshold: int = THRESHOLD) -> list[dict]:
    """数えた候補（点検表の項目を含む）。key は出どころの指紋で、同じ候補は数え直しても同じ。"""
    out = [{**c, "layer": layer} for layer in LAYERS if COUNTERS.get(layer)
           for c in COUNTERS[layer](screens, ui, openapi or {}, threshold)]
    for i in checkpoints():
        out.append({**_raw(f"list:{_s(i.get('key'))}", "点検表", [], [], f"点検表: {_s(i.get('name'))}", _s(i.get("to"))),
                    "layer": _s(i.get("layer")), "owner": _s(i.get("owner"))})
    return sorted(out, key=lambda c: (LAYERS.index(c["layer"]) if c["layer"] in LAYERS else len(LAYERS), c["kind"], -len(c["where"]), c["key"]))


def _auto(c: dict, ui: UI) -> dict:
    """部品の原本にもう共通の文言があるメッセージの候補は、道具が「採る」を入れる（人が同じ判断を繰り返さない）。"""
    if not c.get("common"):
        return {}
    return {"decision": "採る", "to": f"ui-parts.yaml#{c['common']}", "reason": "部品の原本にある", "owner": "common_scan"}


def merge(found: list[dict], ui: UI, recorded) -> list[dict]:
    """数えた候補に、書いてある採否を重ねる。採否の欄（decision・to・reason・owner）は作り直しても消えない。
    数えに出なくなった候補は、採否があれば記録として残し（gone）、無ければ落とす。"""
    old = {_s(x.get("key")): x for x in _dicts((recorded or {}).get("items") if isinstance(recorded, dict) else None)}
    nums = [int(m.group(1)) for x in old.values() if (m := re.fullmatch(r"CC-(\d+)", _s(x.get("id"))))]
    nxt = max(nums, default=0) + 1
    out = []
    for c in found:
        row = old.pop(c["key"], None) or {}
        cid = _s(row.get("id"))
        if not cid:
            cid, nxt = f"CC-{nxt:03d}", nxt + 1
        keep = {k: _s(row.get(k)) for k in ("decision", "to", "reason", "owner")}
        if not keep["decision"]:
            keep.update(_auto(c, ui))
        out.append({"id": cid, "key": c["key"], "layer": c["layer"], "kind": c["kind"], "found": c["found"],
                    "where": c["where"], **keep, "owner": keep["owner"] or c.get("owner") or OWNERS.get(c["layer"], ""),
                    "note": c["note"], "variants": c["variants"], "gone": False})
    for key, row in old.items():
        if _s(row.get("decision")):
            out.append({"id": _s(row.get("id")), "key": key, "layer": _s(row.get("layer")), "kind": _s(row.get("kind")),
                        "found": "今の原本の数えには出ない", "where": [], **{k: _s(row.get(k)) for k in ("decision", "to", "reason", "owner")},
                        "note": "", "variants": [], "gone": True})
    return out


def dump_candidates(rows: list[dict], threshold: int) -> str:
    head = ("# 共通にする候補と採否（社内向け。客先に出さない）。`uv run python tools/common_scan.py scan` が作り直す。\n"
            "# 担当が書くのは decision（採る・採らない・保留）・to（採る行き先）・reason（採らない・保留の理由）・owner だけ。ほかの欄は書いても消える。\n"
            f"# threshold（同じ形が何か所で候補にするか）の {THRESHOLD} は仮の値。試しの案件で誤検知を数えてから決める。\n")
    items = [{k: r[k] for k in ("id", "key", "layer", "kind", "found", "where", "decision", "to", "reason", "owner")} for r in rows]
    return head + yaml.safe_dump({"meta": {"title": "共通にする候補と採否", "threshold": threshold}, "items": items},
                                 allow_unicode=True, sort_keys=False, width=1000, default_flow_style=None)


def _target_missing(to: str, ui: UI) -> bool:
    """採る行き先が引けるか。ui-parts.yaml#ID は部品の原本の ID、ほかはファイル名#章か欄の書き方（ファイル名だけを見る）。"""
    name, _, frag = to.partition("#")
    if name.endswith("ui-parts.yaml"):
        return bool(frag) and not (frag in ui.patterns or frag in ui.parts or frag in ui.messages or frag in ("formats", "tokens", "wording"))
    return not re.search(r"\.(yaml|yml|md|json)$", name)


def _decisions(screens, ui, openapi, recorded, out):
    rows = merge(candidates(screens, ui, openapi, threshold_of(recorded)), ui, recorded)
    open_ = [r for r in rows if not r["gone"] and not r["decision"]]
    if open_:
        keys = "・".join(r["key"] for r in open_[:5])
        by_layer = "・".join(f"{k} {v}" for k, v in collections.Counter(r["layer"] for r in open_).items())
        lack = "" if recorded else f"（{CANDIDATES} が無い）"
        out.append(("warn", "UI10", CANDIDATES, f"共通の候補 {len(open_)} 件の採否が無い{lack}: {keys}{' ほか' if len(open_) > 5 else ''}。"
                                                f"層ごとの数 {by_layer}。`uv run python tools/common_scan.py scan` で作り直して decision を書く"))
    for r in rows:
        d = r["decision"]
        if not d:
            continue
        if d not in DECISIONS:
            out.append(("warn", "UI10", CANDIDATES, f"{r['id']}（{r['key']}）の decision「{d}」が {'・'.join(DECISIONS)} のどれでもない"))
        elif d != "採る" and not r["reason"]:
            out.append(("warn", "UI10", CANDIDATES, f"{r['id']}（{r['key']}）を{d}にする理由（reason）が無い"))
        elif d == "採る" and (not r["to"] or _target_missing(r["to"], ui)):
            out.append(("warn", "UI10", CANDIDATES, f"{r['id']}（{r['key']}）を採る行き先（to）が無いか引けない: {r['to'] or 'なし'}"))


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
TEST_FILE_RE = re.compile(r"\.(test|spec|e2e|stories)\.[a-z]+$")
TEST_DIRS = {"__tests__", "__mocks__", "e2e", "node_modules"}
SIDES = ("internal", "portal")
IMPORT_AT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(\s*|\brequire\s*\(\s*|\bimport\s+)(['"])""")


def strip_js(src: str) -> tuple[str, str]:
    """(コメントを空白にした文, コメントと文字列の中身を空白にした文)。行と位置は変えない。
    テンプレートの ${…} の中は読む。引用の文字列は行をまたがないので、行末で閉じたとみなす（JSX の文の ' で後ろを落とさない）。"""
    nc, co = list(src), list(src)

    def blank(buf, a, b):
        for k in range(a, min(b, len(buf))):
            if buf[k] != "\n":
                buf[k] = " "

    i, n, prev, stack = 0, len(src), "", []
    while i < n:
        c, two = src[i], src[i:i + 2]
        if two in ("//", "/*"):
            j = src.find("\n" if two == "//" else "*/", i + 2)
            j = n if j < 0 else j + (0 if two == "//" else 2)
            blank(nc, i, j)
            blank(co, i, j)
            i = j
            continue
        if c in "'\"":
            j = i + 1
            while j < n and src[j] not in (c, "\n"):
                j += 2 if src[j] == "\\" else 1
            blank(co, i + 1, j)
            i, prev = j + 1, c
            continue
        if c == "`" or (c == "}" and stack and stack[-1] == 0):
            if c == "}":
                stack.pop()
            j = i + 1
            while j < n and src[j] != "`" and src[j:j + 2] != "${":
                j += 2 if src[j] == "\\" else 1
            blank(co, i + 1, j)
            if src[j:j + 2] == "${":
                stack.append(0)
                i, prev = j + 2, "{"
            else:
                i, prev = j + 1, "`"
            continue
        if c == "/" and (not prev or prev in "(,=:[!&|?{;+-*%>~^"):   # 正規表現の字句（JSX の </ と /> は当たらない）
            j, cls = i + 1, False
            while j < n and src[j] != "\n" and (cls or src[j] != "/"):
                if src[j] == "\\":
                    j += 2
                    continue
                cls = True if src[j] == "[" else False if src[j] == "]" else cls
                j += 1
            if j < n and src[j] == "/":
                blank(co, i + 1, j)
                i, prev = j + 1, "/"
                continue
        if stack and c in "{}":
            stack[-1] += 1 if c == "{" else -1
        if not c.isspace():
            prev = c
        i += 1
    return "".join(nc), "".join(co)


def imports_of(src: str, code: str):
    """(指定, 読み込んだ名前の集まり。全部は None, 型だけか)。code はコメントと文字列を除いた文。"""
    for m in IMPORT_AT.finditer(code):
        at = m.start(1)
        end = src.find(m.group(1), at + 1)
        if end < 0:
            continue
        spec = src[at + 1:end]
        if "(" in m.group(0):
            yield spec, None, False
            continue
        head = max(code.rfind("import", 0, at), code.rfind("export", 0, at))
        clause = re.sub(r"^(?:import|export)\s*", "", code[head:m.start()].strip()) if head >= 0 else ""
        type_only = bool(re.match(r"type\b\s*[\w{*]", clause))
        if "*" in clause:
            yield spec, None, type_only
            continue
        names = set()
        braces = re.search(r"\{([^}]*)\}", clause, re.S)
        for part in braces.group(1).split(",") if braces else []:
            words = part.split()
            if words and words[0] != "type":
                names.add(words[0])
        if re.match(r"(?!type\b)[A-Za-z_$]", clause):
            names.add("default")
        yield spec, names, type_only


def _jsonc(path: pathlib.Path) -> dict:
    try:
        text = strip_js(path.read_text(encoding="utf-8"))[0]
        return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    except (OSError, ValueError):
        return {}


def tsconfig_paths(root: pathlib.Path) -> list[tuple[str, str]]:
    """tsconfig の paths を (別名の形, root からの行き先の形) にする。extends はたどる。"""
    out: list[tuple[str, str]] = []
    queue = [root / d / f for d in (".", "src/web") for f in ("tsconfig.json", "tsconfig.app.json")]
    seen = set()
    while queue:
        cfg = queue.pop(0).resolve()
        if cfg in seen or not cfg.is_file():
            continue
        seen.add(cfg)
        d = _jsonc(cfg)
        for e in _list(d.get("extends")):
            if _s(e).startswith("."):
                queue.append(cfg.parent / (_s(e) if _s(e).endswith(".json") else _s(e) + ".json"))
        opt = d.get("compilerOptions") if isinstance(d.get("compilerOptions"), dict) else {}
        base = cfg.parent / _s(opt.get("baseUrl") or ".")
        for k, v in (opt.get("paths") or {}).items():
            if _list(v):
                target = posixpath.normpath((base / _s(_list(v)[0])).as_posix())
                out.append((k, posixpath.relpath(target, root.resolve().as_posix())))
    return sorted(out, key=lambda x: -len(x[0]))


def _side(spec: str, rel: str, aliases) -> str:
    """import の指定が指す src/web の下の置き場所（internal・portal・shared）。分からなければ空。"""
    target = ""
    if spec.startswith("."):
        target = posixpath.normpath(posixpath.join("src/web", posixpath.dirname(rel), spec))
    else:
        for pat, to in aliases:
            pre, star, suf = pat.partition("*")
            if (star and spec.startswith(pre) and spec.endswith(suf)) or spec == pat:
                target = posixpath.normpath(to.replace("*", spec[len(pre):len(spec) - len(suf)]))
                break
        else:   # tsconfig に無い別名（ビルドの道具の側の @internal/… など）
            m = re.match(r"^(?:@|~/?|src/web/|@/)(?:web/)?(internal|portal|shared)(/.*)?$", spec)
            target = f"src/web/{m.group(1)}{m.group(2) or ''}" if m else ""
    return target.split("/")[2] if target.startswith("src/web/") else ""


def wraps_of(ui: UI) -> list[tuple[str, str, str]]:
    """(道具の module, 名前。全部は空, 部品の ID と名前)。部品の wraps は module か module#名前。"""
    parts = ui.parts if ui.exists else UI(standard()).parts
    out = []
    for pid, p in parts.items():
        for w in map(_s, _list(p.get("wraps"))):
            mod, _, name = w.partition("#")
            out.append((mod, name, f"{pid} {_s(p.get('name'))}"))
    return out


def _wrapped(spec: str, names, wraps):
    for mod, name, part in wraps:
        if spec == mod:
            if not name or names is None or name in names:
                yield mod, name, part
        elif spec.startswith(mod + "/"):
            if not name or spec.rsplit("/", 1)[-1].replace("-", "").lower() == name.lower():
                yield mod, name, part


def code_check(root: pathlib.Path, ui_doc, build: bool = False) -> list[tuple[str, str, str, str]]:
    """UI11 実装（src/web）の検査。画面の置き場（SIDES）が無い案件では何も出さない。見るものは段で違う。
      通常・凍結（--release）・実装（--build）のどれでも: 社内向けと社外向けの読み込み（エラー）。
        共通の置き場があれば、部品の元の道具の直接の読み込み・表や確認の窓・共通の文言の写しも見る（警告）
      実装（build=True）だけ: 共通の置き場（src/web/shared）と部品の見本の画面が無いこと。どちらも凍結の後の実装の
        最初の周で作るので、凍結の検査で求めると凍結が打てず、実装に入れない"""
    web = root / "src/web"
    if not any((web / s).is_dir() for s in SIDES):
        return []
    ui = UI(ui_doc)
    out: list[tuple[str, str, str, str]] = []
    shared = (web / "shared").is_dir()
    if build and not shared:
        out.append(("warn", "UI11", "src/web/shared", "画面の共通の置き場所（src/web/shared）が無い。共通部品を先に作る"))
    elif build and not any(re.search(r"catalog|見本", p.name, re.I) for p in (web / "shared").rglob("*")):
        out.append(("warn", "UI11", "src/web/shared", "部品の見本の画面（名前に catalog を含むファイル）が無い。visual-check はここを撮る"))
    texts = [(cid, _s(m.get("text")).split("{")[0].rstrip("。")) for cid, m in ui.live.items()]
    texts = [(c, t) for c, t in texts if len(t) >= 8]
    aliases, wraps = tsconfig_paths(root), wraps_of(ui)
    for side in ("shared", *SIDES):
        for p in sorted((web / side).rglob("*")):
            rel = p.relative_to(web).as_posix()
            if p.suffix not in SRC_EXT or not p.is_file() or TEST_DIRS & set(p.relative_to(web).parts) or TEST_FILE_RE.search(p.name):
                continue
            where = f"src/web/{rel}"
            src = p.read_text(encoding="utf-8", errors="ignore")
            plain, code = strip_js(src)
            hits: dict[str, None] = {}
            for spec, names, type_only in imports_of(src, code):
                t = _side(spec, rel, aliases)
                if (side == "shared" and t in SIDES) or (side in SIDES and t in SIDES and t != side):
                    out.append(("error", "UI11", where, f"{side} が {t} を読み込んでいる（{spec}）。共有は src/web/shared に置く"))
                if side != "shared" and not type_only:
                    for mod, name, part in _wrapped(spec, names, wraps):
                        hits[f"部品の元の道具 {mod}{' の ' + name if name else ''} を直接読み込んでいる（{part}）"] = None
            if side == "shared" or not shared:   # 「共有の部品を使う」は、置き場ができてから言う
                continue
            for tag in dict.fromkeys(re.findall(r"<(table|dialog)\b", code)):
                hits[f"<{tag}> を画面の中で作っている"] = None
            for window, bare in re.findall(r"(?<![\w.$])(?:window\.(confirm|alert)|(confirm|alert))\s*\(", code):
                if window or not re.search(rf"(?:const|let|var|function|import)\s+{bare}\b|[{{,]\s*{bare}\s*[,}}:=]", code):
                    hits["確認の窓をブラウザの機能で出している"] = None
            for h in hits:
                out.append(("warn", "UI11", where, f"{h}。src/web/shared の部品を使う（足りなければ共通部品に足す）"))
            for cid, t in texts:
                if t in plain:
                    out.append(("warn", "UI11", where, f"共通メッセージ {cid} の文言を書き写している。共有の表から引く"))
                    break
    return out


# ---------------------------------------------------------------- コマンド
def load(root: pathlib.Path) -> tuple[dict[str, dict], dict, dict, list[dict], dict]:
    """(画面の詳細, ui-parts, openapi, エンティティ, 候補の採否)。業務は project.yaml の project.business（無ければ main）。"""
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
    return screens, read(root / ORIGINAL), read(sd / "openapi.yaml"), ents, read(root / CANDIDATES)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["scan", "uses"])
    ap.add_argument("ids", nargs="*", help="uses で絞る ID（PT-NN・PA-NN・MSG-CNN）")
    ap.add_argument("--root", default=str(HERE))
    ap.add_argument("--no-write", action="store_true", help="scan の結果を出すだけで common-candidates.yaml を作り直さない")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    screens, ui_doc, openapi, _ents, recorded = load(root)
    if not screens:
        print("画面の詳細（specs/design/{業務}/screens/*.yaml）が無いので、数える物が無い")
        return 0
    if a.command == "uses":
        rows = uses(screens, ui_doc, openapi, a.ids or None)
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            for r in rows:
                print(f"{r['id']} {r['kind']} {r['name']}: {len(r['screens'])} 画面 {' '.join(r['screens']) or '—'}")
        return 0
    ui = UI(ui_doc)
    threshold = threshold_of(recorded)
    rows = merge(candidates(screens, ui, openapi, threshold), ui, recorded)
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        live = [r for r in rows if not r["gone"]]
        print(f"画面 {len(screens)}・候補 {len(live)} 件・採否の無い候補 {sum(1 for r in live if not r['decision'])} 件"
              f"（閾値 {threshold} か所は仮）。数えるのは画面と API で、ほかの層は点検表の項目だけ")
        for r in live:
            print(f"- {r['id']} [{r['layer']}・{r['kind']}] {r['key']}: {r['found']}{'（' + r['decision'] + '）' if r['decision'] else ''}"
                  f"\n    {r['note']}")
            for v in r["variants"][:8]:
                print(f"      {v}")
    if not a.no_write:
        path = root / CANDIDATES
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump_candidates(rows, threshold), encoding="utf-8")
        if not a.json:
            print(f"{CANDIDATES} を作り直した（採否の欄はそのまま）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
