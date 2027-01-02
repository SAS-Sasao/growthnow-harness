"""unit_title — 単体テスト仕様のケースの題（name）の決まり（backlog 639）。

題は単体テスト仕様書の「ケース」の欄に出る。書き方（条件とどうなるかを 1 文で）は Skill test-plan の「ケースの題（name）」。
機械で見るのは次だけで、文として条件と結果が書けているかは人が読んで確かめる。
  止める: 題が無い（仮の題を含む）・文でない（並び・改行）・全角 40 字（半角は 0.5 字）を超える・同じ冊で重なる・番号やエラーの記号や部品の名前だけ
  知らせる: 題の中に番号やエラーの記号・部品の名前が混ざる
止めるのは project.yaml の checks.unit_case_title が error の案件だけ（spec_check の U7）。
"""
from __future__ import annotations

import re
import unicodedata

import id_shapes

KEY = "unit_case_title"          # project.yaml の checks の欄。error = 止める / warn（書かないときも）= 件数を知らせる
LIMIT = 40                       # 全角の字数。半角は 0.5 字
NOT_YET = ("", "TBD", "未定", "ここに名前を書く")   # 仮の題（空の原本の置き字を含む）は、題が無いと数える
MISSING, SHAPE, LONG, CODES, SAME = "無い", "形", "長い", "記号", "重なる"
SAYS = {MISSING: "題が無い", SHAPE: "文でない", LONG: f"{LIMIT} 字を超える", CODES: "記号や部品の名前だけ", SAME: "重なる"}
ID_IN_TITLE = re.compile(rf"(?<![A-Za-z0-9-])(?:{id_shapes.of(*id_shapes.KINDS)})(?![A-Za-z0-9])")
ERROR_CODE = re.compile(r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?![A-Za-z0-9_])")


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def book_key(ut: dict) -> str:
    """単体テスト仕様書の 1 冊の鍵: fn の最初の値。無ければ対象のモジュール。どちらも無ければ「共通」。"""
    fn = ut.get("fn")
    fn = next((_s(x) for x in (fn if isinstance(fn, (list, tuple)) else [fn]) if _s(x)), "")
    target = ut.get("target")
    return fn or (_s(target.get("module")) if isinstance(target, dict) else "") or "共通"


def normalized(title: str) -> str:
    """重なりを比べる形（全角・半角と空白の違いは同じ題と数える）。"""
    return "".join(unicodedata.normalize("NFKC", title).split())


def not_yet(title: str) -> bool:
    """仮の題か。句点・かっこ・大文字と小文字の違いは見ない（「未定。」「（未定）」「tbd」も同じ）。"""
    return normalized(title).strip("()[]【】「」。.、").casefold() in {x.casefold() for x in NOT_YET}


def width(title: str) -> float:
    """題の長さ。全角（East Asian Width の W・F・A）は 1、半角は 0.5 と数える。"""
    return sum(1 if unicodedata.east_asian_width(c) in "WFA" else 0.5 for c in title)


def _parts(ut: dict, module_name: str) -> list[str]:
    """このケースの部品の名前（呼ぶ所の関数とその区切り・モジュールの名前）。長いものから外す。"""
    target = ut.get("target") if isinstance(ut.get("target"), dict) else {}
    function = _s(target.get("function"))
    names = {function, module_name, *(p for p in function.split(".") if len(p) >= 4)}
    return sorted((n for n in names if n), key=len, reverse=True)


def faults(ut: dict, module_name: str = "") -> list[str]:
    """この題を止める理由の種類。重なりは 1 件では分からないので duplicates で見る。"""
    title = ut.get("name")
    if title is None or (isinstance(title, str) and not_yet(title)):
        return [MISSING]
    if not isinstance(title, str) or "\n" in title.strip():
        return [SHAPE]
    title = title.strip()
    out = [LONG] if width(title) > LIMIT else []
    rest = ERROR_CODE.sub(" ", ID_IN_TITLE.sub(" ", title))
    for name in _parts(ut, module_name):
        rest = rest.replace(name, " ")
    if not any(c.isalpha() for c in rest):
        out.append(CODES)
    return out


def mentions(ut: dict, module_name: str = "") -> list[str]:
    """題の中の番号・エラーの記号・部品の名前（混ざるだけなら止めずに知らせる）。"""
    title = ut.get("name")
    if not isinstance(title, str):
        return []
    found = ID_IN_TITLE.findall(title) + ERROR_CODE.findall(title)
    return found + [n for n in _parts(ut, module_name) if n != module_name and n in title]


def duplicates(units: list[tuple[str, dict]]) -> list[list[tuple[str, dict]]]:
    """同じ冊で題が重なるケースの組。units は [(原本のパス, ケース)]。"""
    seen: dict[tuple[str, str], list[tuple[str, dict]]] = {}
    for where, ut in units:
        title = ut.get("name")
        if isinstance(title, str) and not not_yet(title):
            seen.setdefault((book_key(ut), normalized(title)), []).append((where, ut))
    return [rows for rows in seen.values() if len(rows) > 1]
