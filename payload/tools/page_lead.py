"""page_lead — スライドの上部の文（冒頭の文）を、その枚に載っている表・図の値から作る。

節の 1 枚目は対応表の lead（この節で何を決め、どう読むか）のまま。2 枚目からは、対応表の lead_pages に書いた文の型へ、その枚の行の値を差し込む。
文の型は節に 1 組だけ書く。枚ごとの文は手で書かない（原本が変われば、文も一緒に変わる）。
差し込む値が枚に無い文は出さないので、枚に無い件数・名前・記号の説明は出ない。

lead_pages の 1 行:
  text:  文の型。並びで書くと、前から順に試して、値がそろった最初の型を使う
  where: {欄: 正規表現}  この行だけを数える・並べる
  needs: [欄]           この欄に値のある行が枚にあるときだけ出す（値は差し込まない）
  omit:  1, 2, …       上の枠に入りきらないとき、小さい番号の文から外す。無ければ外さない
差し込み（欄 = その枚の表の見出し。図の枚は、描く側が渡す欄）:
  {n}・{n:欄=正規表現}            行の数（0 なら文を出さない）
  {names:欄}                      値の並び。入らなければ前から入る分だけ出して「など」を付ける
  {first:欄}・{last:欄}           最初の行・最後の行の値
  {span:欄}                       「A から B まで」。1 行なら「A」
  {min:欄}・{max:欄}              日付・月の一番早い値・一番遅い値（分からない行が 1 つでもあれば文を出さない）
  {of:数える語|欄=正規表現}        「このうち 2 項目は」「3 項目とも」「この 1 項目は」
  {same:欄}                       どの行も同じ値のときの、その値
"""
from __future__ import annotations

import re

NAME_MAX = 20   # これより長い升は、括弧書きと「。」「、」から後ろを外して名前にする（字の数）
PLAIN_MAX = 10  # 並べる名前がどれもこの字数までなら「・」でつなぎ、長い名前が混ざればかぎ括弧で区切る（名前の切れ目が分かるように）
KEYS = {"text", "where", "needs", "omit"}
SLOT = re.compile(r"\{(\w+)(?::([^{}]*))?\}")
SLOTS = {"n", "names", "first", "last", "span", "min", "max", "of", "same"}
EMPTY = ("", "—", "-", "TBD")
# 中身の無い言い回し（どの枚にも書ける文。読み手はその枚の中身をつかめない）
HOLLOW = re.compile(r"(?:前|上)の(?:頁|ページ|枚|スライド)の続き|の続きである|続きを.*示す|(?:以下|次)の(?:とおり|通り)|この(?:頁|ページ|枚|スライド)の(?:表|図)を示す")


def _clean(v) -> str:
    return re.sub(r"[\v\n]", "", "" if v is None else str(v)).strip()


def short(v: str) -> str:
    """升の文から名前を取り出す。短い升はそのまま。"""
    v = _clean(v).rstrip("。")
    if len(v) <= NAME_MAX:
        return v
    t, prev = v, None
    while t != prev:   # 入れ子の括弧は内側から外す
        prev, t = t, re.sub(r"（[^（）]*）", "", t)
    return re.split(r"。|と、|、", t)[0].strip() or v


def _rows(table) -> list[dict]:
    """表を {欄: 値} の並びにする。前の枚から分かれた行の残り（1 列目が「（続き）」）は数えない。"""
    cols, rows = table
    cols = [_clean(c) for c in cols]
    return [dict(zip(cols, map(_clean, r))) for r in rows if not _clean(r[0] if r else "").endswith("（続き）")]


def _names(rows, col) -> list[str]:
    vals = [r[col].rstrip("。") for r in rows if r[col] not in EMPTY]
    out = [short(v) for v in vals]
    return list(dict.fromkeys(v if out.count(s) > 1 else s for v, s in zip(vals, out)))


def _quote(names: list[str]) -> list[str]:
    return [f"「{x}」" for x in names] if any(re.search("[・、]", x) or len(x) > PLAIN_MAX for x in names) else names


def _join(names: list[str]) -> str:
    q = _quote(names)
    return ("" if q[0].startswith("「") else "・").join(q)


def _when(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v))


def _match(row, cond: str) -> bool:
    col, _, pat = cond.partition("=")
    return bool(re.search(pat, row.get(col, "")))


class _Missing(Exception):
    """差し込む値が枚に無い。"""


def _slot(kind: str, arg: str, rows: list[dict], limit: int | None) -> str:
    if kind == "n":
        k = sum(_match(r, arg) for r in rows) if arg else len(rows)
        if not k:
            raise _Missing
        return str(k)
    if kind == "of":
        unit, _, cond = arg.partition("|")
        k = sum(_match(r, cond) for r in rows)
        if not k:
            raise _Missing
        return f"この 1 {unit}は" if len(rows) == 1 else f"{k} {unit}とも" if k == len(rows) else f"このうち {k} {unit}は"
    vals = [r[arg] for r in rows]
    known = [v for v in vals if v not in EMPTY]
    if not known or (kind in ("min", "max", "same") and len(known) < len(vals)):
        raise _Missing
    if kind in ("min", "max"):
        return (min if kind == "min" else max)(known, key=_when)
    if kind == "same":
        if len(set(known)) > 1:
            raise _Missing
        return known[0]
    names = _names(rows, arg)
    if kind == "names":
        return _join(names) if limit is None or limit >= len(names) else _join(names[:limit]) + "など"
    if kind == "span":
        q = _quote([names[0], names[-1]])
        return q[0] if len(names) == 1 else f"{q[0]}から{q[1]}まで"
    return names[0 if kind == "first" else -1]


def _spaced(m, value: str) -> str:
    """英数で始まる・終わる値と、隣の日本語の間を半角 1 つ空ける（文書の表記の決まり）。"""
    ja = lambda c: bool(re.match(r"[ぁ-んァ-ヶ一-龠々]", c))  # noqa: E731
    before, after = m.string[:m.start()][-1:], m.string[m.end():][:1]
    return (" " if ja(before) and value[0].isascii() else "") + value + (" " if ja(after) and value[-1].isascii() else "")


def _used_cols(sentence: dict, text: str) -> set:
    cols = set(sentence.get("where") or {}) | set(sentence.get("needs") or [])
    for kind, arg in SLOT.findall(text):
        if arg:
            cols.add(arg.partition("|")[2].partition("=")[0] if kind == "of" else arg.partition("=")[0])
    return cols


def _fill(sentence: dict, tables: list, limit: int | None) -> str:
    """文の型 1 つに値を差し込む。使う欄をどれも持つ最初の表を見る。値が無ければ空。"""
    texts = sentence["text"] if isinstance(sentence["text"], list) else [sentence["text"]]
    for text in texts:
        cols = _used_cols(sentence, text)
        for table in tables:
            if not cols <= {_clean(c) for c in table[0]}:
                continue
            rows = [r for r in _rows(table) if all(re.search(str(p), r[c]) for c, p in (sentence.get("where") or {}).items())
                    and all(r[c] not in EMPTY for c in sentence.get("needs") or [])]
            if not rows:
                continue
            try:
                return SLOT.sub(lambda m: _spaced(m, _slot(m[1], m[2] or "", rows, limit)), text)
            except _Missing:
                continue
    return ""


def compose(sentences: list, tables: list, fits) -> str:
    """枚の表（[(見出しの並び, 行の並び)]）から文を作る。fits(文) が偽なら、後回しの文（omit）を外し、次に名前の数を減らす。"""
    def say(use, limit=None):
        return "".join(x for x in (_fill(s, tables, limit) for s in use) if x)

    use = list(sentences)
    text = say(use)
    for no in sorted({s["omit"] for s in sentences if s.get("omit")}):
        if fits(text):
            return text
        use = [s for s in use if s.get("omit") != no]
        text = say(use)
    most = max((len(t[1]) for t in tables), default=0)
    for limit in range(most - 1, 0, -1):
        if fits(text):
            return text
        text = say(use, limit)
    return text if fits(text) else ""


def problems(sentences: list) -> list[str]:
    """対応表の lead_pages の書き方の誤り。"""
    out = []
    for s in sentences:
        if not isinstance(s, dict) or not s.get("text") or set(s) - KEYS:
            out.append(f"書き方が違う（使えるのは {'・'.join(sorted(KEYS))}）: {s}")
            continue
        for t in s["text"] if isinstance(s["text"], list) else [s["text"]]:
            kinds = [k for k, _ in SLOT.findall(t)]
            if set(kinds) - SLOTS or "{" in SLOT.sub("", t):
                out.append(f"無い差し込み: {t}")
            if not kinds and not s.get("needs"):
                out.append(f"差し込みが無い（どの枚でも同じ文になる）: {t}")
            if HOLLOW.search(t):
                out.append(f"中身の無い言い回し: {t}")
            if not t.endswith("。"):
                out.append(f"「。」で終わらない: {t}")
    return out


def repeats(leads: list[tuple]) -> list[dict]:
    """同じ文が 2 枚以上に出た所。leads: [(枚の番号, 節の名前, 文)]。"""
    seen: dict = {}
    for no, sec, text in leads:
        seen.setdefault(text, []).append((no, sec))
    return [{"slide": v[1][0], "kind": "上部の文が前の枚と同じ（対応表の lead_pages を直す）", "shape": "冒頭の文",
             "text": f"{v[0][1]}: {'・'.join(str(n) for n, _ in v)} 枚目「{t[:40]}」"} for t, v in seen.items() if len(v) > 1]


def org_boxes(kickoff, plan: dict, people: dict) -> dict:
    """体制図の担当の組ごとの、箱に出ている物。{箱の番号: [組, 中身]}。org_label（render_slides）の出し分けと同じ見方をする。"""
    out = {}
    for i, t in enumerate(plan.get("team") or []):
        who = t.get("who")
        ps = [people[x] for x in (who if isinstance(who, list) else [who]) if x in people]
        named = [kickoff.has_name(p) for p in ps]
        if ps and all(named):
            inside = "名前と、役割・部署"
        elif ps and not any(named) and all(kickoff.is_group(p) for p in ps):
            inside = "部署・役割と人数"
        else:
            inside = ""
        out[f"team{i}"] = [str(t.get("label") or t["role"]), inside]
    return out
