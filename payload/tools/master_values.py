#!/usr/bin/env python3
"""master_values — 伝票に残す時点の値と、今のマスタから引く値の決め。その検査（spec_check の D33・D34）と、一覧。

マスタの名前・住所・入数は後から変わる。伝票がマスタの番号だけを持つと、済んだ取引の画面と帳票まで、今の値に変わる。
どちらにするかを、伝票（トランザクション）の、マスタを指す項目に 1 回だけ書く（specs/design/<業務>/entities/*.yaml）。

  - {name: 商品, column: product_code, fk: EN-018.product_code, master_values: {keep: [商品名, 規格], into: [商品名, 規格], when: 受注が確定した時, reason: …}}
  - {name: ロット, column: lot_id, fk: EN-021.lot_id, master_values: {live: true, reason: …}}

  keep    残すマスタの項目の並び        into    残す先の、この伝票の項目（keep と同じ順に 1 つずつ）
  when    残す時点                      reason  理由（いつも要る）
  live    今のマスタの値を出す。全部なら true、一部なら項目の並び（keep とは分け、2 つあるなら決めを並びで書く）
  master  マスタの名前。項目が指すマスタなら書かない。ほかの伝票やマスタを通して引くとき（出荷指示 → 受注 → 納品先）に書く

見る所: 外部キーでマスタかコードを指す項目・外部キーは無いがマスタの主キーと同じ列を持つ項目・操作した人の項目。
操作した人は、利用者のエンティティそのものに master_values: {live: true, reason: …} を 1 回書けば、全部の決めになる。

  D33  決めが無い（知らせるだけ。前からある案件を止めない）/ 決めの書き方の誤り・残す先がそのマスタを指していない（エラー）
  D34  残すと決めた値を、画面・帳票・送る連携・API の応答が今のマスタから出している（設計の凍結で止まる）。決めの無い所には効かない
       今の値でよい項目には master_live: 理由（API は x-master-live: 理由）を書く。書いた理由は D34.外した と一覧に出る
       D34.登録中 はその伝票を登録している画面と API、D34.文 は書式の文にだけ名前がある項目の知らせ（どちらも止めない）

  python tools/master_values.py --root .      # 伝票がマスタを指す所の全部と決め、今の値でよいとした項目と理由
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
import unicodedata
from typing import NamedTuple

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_levels  # noqa: E402
import data_std as DS  # noqa: E402

KEYS = ("master", "keep", "into", "live", "when", "reason")
REASON, API_REASON = "master_live", "x-master-live"
SLIP, MASTERS = "トランザクション", ("マスタ", "コード")
_s = DS._s


BLANK = {"なし", "無し", "特になし", "不明", "未定", "未定です", "未記入", "未確認", "要確認", "確認中", "後で", "あとで", "理由", "reason", "na"}


def reason_of(v) -> str:
    """理由の文。文でない物（true など）・記号だけ・TODO や「未定」のように中身の無い物は、理由とみなさない。"""
    word = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", v)).lower() if isinstance(v, str) else ""
    return "" if not word or word in BLANK or word.startswith(("todo", "tbd", "fixme")) else v.strip()


def _list(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def _dicts(v) -> list[dict]:
    return [x for x in _list(v) if isinstance(x, dict)]


class Place(NamedTuple):
    """伝票がマスタを指す所。"""
    eid: str
    entity: str
    item: str
    mid: str
    master: str
    how: str          # 外部キー / 番号だけ / 操作した人


class Decision(NamedTuple):
    eid: str
    item: str
    mid: str
    keep: dict        # マスタの項目 → この伝票の項目
    live: object      # True か、項目の並び
    when: str
    reason: str


class Row(NamedTuple):
    """画面・帳票・連携・API が出す 1 つの項目。"""
    label: str
    to: str
    format: str
    reason: str       # 今の値でよい理由（文で書いた物だけ）


class Output(NamedTuple):
    where: str
    title: str
    rows: list
    typed: set        # 入力の項目の行き先（探す条件は除く）
    call: str = ""    # API の操作（PUT /orders/{order_no}）


# ---------------------------------------------------------------- 指す先
def key_columns(ents: dict) -> dict[str, str]:
    """主キーが 1 列のマスタの {列: 番号}。版の行の適用期間の列は数えない。同じ列の主キーを持つマスタが 2 つあれば、どれか決まらないので入れない。"""
    out: dict[str, list[str]] = {}
    for eid, e in ents.items():
        if _s(e.get("kind")) == SLIP:
            continue
        period = {_s(c) for c in _list(DS.history_of(e).get("columns"))}
        pks = [a for a in DS.attrs(e) if a.get("pk") and DS.col_of(a) not in period]
        if len(pks) == 1 and not _s(pks[0].get("fk")):
            out.setdefault(DS.col_of(pks[0]), []).append(eid)
    return {c: v[0] for c, v in out.items() if len(v) == 1}


def target(a: dict, ents: dict, keys: dict, eid: str = "") -> str:
    """項目が指すエンティティの番号。外部キーか、マスタの主キーと同じ列。"""
    ref = _s(a.get("fk")).partition(".")[0]
    hit = ref if ref else keys.get(DS.col_of(a), "")
    return hit if hit in ents and hit != eid else ""


def holds(ents: dict, eid: str, mid: str) -> bool:
    """番号は持たず、そのマスタの値だけを持つか（保管用のデータに移した納品先名）。そのマスタにしか無い列の名前で見る。"""
    cols = lambda i: {DS.col_of(a) for a in DS.attrs(ents.get(i, {})) if not a.get("pk")}   # noqa: E731
    others = set().union(*[cols(i) for i, e in ents.items() if i not in (eid, mid) and _s(e.get("kind")) in MASTERS])
    return bool(cols(eid) & cols(mid) - others)


def reaches(ents: dict, start: str, mid: str, keys: dict | None = None) -> bool:
    """start のエンティティから、指す先をたどって mid に着くか（伝票やほかのマスタを通してもよい）。番号が無くても、そのマスタの値を持てば着くとみる。"""
    keys = key_columns(ents) if keys is None else keys
    if holds(ents, start, mid):
        return True
    seen, todo = set(), [start]
    while todo:
        i = todo.pop()
        if i == mid:
            return True
        if i not in seen and i in ents:
            seen.add(i)
            todo += [t for a in DS.attrs(ents[i]) if (t := target(a, ents, keys, i))]
    return False


def says(text: str, name: str, names) -> bool:
    """書式の文が、その項目の名前を出すと言うか（「コードと商品名」「最小単位をつけて出す」）。より長い名前（商品名カナ）の一部は数えない。"""
    longer = [n for n in names if n != name and n.startswith(name)]
    return any(not any(text.startswith(n, m.end() - len(name)) for n in longer) for m in re.finditer(rf"(?:^|コードと){re.escape(name)}", text))


# ---------------------------------------------------------------- 決め
class Book:
    """案件の、伝票がマスタを指す所と、書いてある決め。"""

    def __init__(self, repo):
        self.repo = repo
        dm = repo.r("data-model.yaml")
        dm = dm if isinstance(dm, dict) else {}
        concepts, areas = ({_s(x.get("id")): x for x in _dicts(dm.get(k))} for k in ("items", "areas"))
        self.ents = {i: {**e, "kind": DS.entity_kind(e, concepts, areas)} for i, e in repo.entities.items()}
        self.ids = {_s(e.get("name")): i for i, e in self.ents.items()}
        self.keys = key_columns(self.ents)
        rule = DS.load_standard().get("actor_columns") or {}
        self.user = next((i for i, e in self.ents.items() if DS.base_name(e.get("name")) == _s(rule.get("entity"))), "")
        self.suffixes = tuple(x for x in map(_s, _list(rule.get("suffixes"))) if x)
        self.errors: list[tuple[str, str]] = []      # (ファイル, 誤り)
        self.all_live: Decision | None = None         # 利用者の側に書いた、操作した人の決め
        self.decisions: list[Decision] = []
        self.numbers = {i: {_s(a.get("name")) for a in DS.attrs(e) if a.get("pk")} for i, e in self.ents.items()}
        self._read()
        self.places = [p for i, e in self.ents.items() if self.kind(i) == SLIP for a in DS.attrs(e) if (p := self._place(i, a))]
        self.direct = {(p.eid, p.mid) for p in self.places}
        self.parents = {i: [t for a in DS.attrs(e) if (t := target(a, self.ents, self.keys, i)) and self.kind(t) == SLIP] for i, e in self.ents.items()}
        self.heads = {i: p["id"] for i, e in self.ents.items() if self.kind(i) == SLIP and (p := DS._detail_parent(e, self.ents))}   # 明細 → ヘッダ
        self.kept = {(d.mid, v) for d in self.decisions for v in d.keep}

    def kind(self, i: str) -> str:
        return _s(self.ents.get(i, {}).get("kind"))

    def name(self, i: str) -> str:
        return _s(self.ents.get(i, {}).get("name"))

    def items(self, i: str) -> set[str]:
        return {_s(a.get("name")) for a in DS.attrs(self.ents.get(i, {}))}

    def _place(self, i: str, a: dict) -> Place | None:
        t = target(a, self.ents, self.keys, i)
        if self.kind(t) not in MASTERS:
            return None
        how = "操作した人" if t == self.user or self.suffixes and DS.col_of(a).endswith(self.suffixes) else "外部キー" if _s(a.get("fk")) else "番号だけ"
        return Place(i, self.name(i), _s(a.get("name")), t, self.name(t), how)

    def _read(self) -> None:
        for i, e in self.ents.items():
            where = e.get("_file") or i
            if "master_values" in e:
                why, d = self._one(i, "", e["master_values"], i) if i == self.user else ("", None)
                if d is not None and d.live is True:
                    self.all_live = d
                else:
                    self.errors.append((where, f"{i}（{self.name(i)}）のエンティティの側に書ける決めは、利用者の live: true と reason だけ（操作した人の全部に効く）。"
                                               f"ほかは、伝票の、マスタを指す項目に書く{f'（{why}）' if why else ''}"))
            for a in DS.attrs(e):
                if "master_values" not in a:
                    continue
                head = f"{i}（{self.name(i)}）の「{_s(a.get('name'))}」の master_values "
                if self.kind(i) in MASTERS:
                    self.errors.append((where, f"{head}は効かない。伝票（トランザクション）の項目に書く"))
                    continue
                for raw in a["master_values"] if isinstance(a["master_values"], list) else [a["master_values"]]:
                    why, d = self._one(i, _s(a.get("name")), raw, target(a, self.ents, self.keys, i))
                    if d is None:
                        self.errors.append((where, head + why))
                    else:
                        self.decisions.append(d)

    def _one(self, i: str, item: str, raw, to: str) -> tuple[str, Decision | None]:
        """1 つの決めを読む。(誤り, None) か ("", 決め)。"""
        no = lambda why: (why, None)   # noqa: E731
        if not isinstance(raw, dict):
            return no("の書き方が違う。{keep: [残す項目], into: [残す先の項目], when: 時点, reason: 理由} か {live: true, reason: 理由} と書く")
        if unknown := [str(k) for k in raw if k not in KEYS]:
            return no(f"に決めていない欄 {'・'.join(unknown)} がある（書けるのは {'・'.join(KEYS)}）")
        if not to:
            return no("があるが、この項目はどこも指していない（外部キーか、マスタの主キーと同じ列の項目に書く）")
        keep, live = [_s(x) for x in _list(raw.get("keep"))], raw.get("live")
        live = True if live is True else [_s(x) for x in _list(live)] if live is not False else []
        if bool(keep) == bool(live):
            return no("には、keep（残す）か live（今の値を出す）のどちらか 1 つを書く。両方あるなら、決めを 2 つに分けて並べる")
        if not _s(raw.get("master")) and self.kind(to) not in MASTERS and to != self.user:
            return no(f"に、どのマスタの値かが無い。この項目は {self.name(to)} を指すので、master にマスタの名前を書く")
        mid = self.ids.get(_s(raw.get("master")), "") if _s(raw.get("master")) else to
        if not mid or self.kind(mid) == SLIP:
            return no(f"のマスタ「{_s(raw.get('master'))}」が原本に無い")
        if not reaches(self.ents, to, mid, self.keys) and not holds(self.ents, i, mid):
            return no(f"のマスタ「{self.name(mid)}」を、この項目は指していない（外部キーをたどっても着かない）。残す先の伝票か、マスタの名前を直す")
        if lost := [v for v in keep + (live if isinstance(live, list) else []) if v not in self.items(mid)]:
            return no(f"の項目 {'・'.join(lost)} が、マスタ「{self.name(mid)}」に無い")
        into = [_s(x) for x in _list(raw.get("into"))]
        if keep and len(into) != len(keep):
            return no(f"の into（残す先の項目）が {len(into)} 個で、keep（{len(keep)} 個）と合わない。同じ順に 1 つずつ書く")
        if lost := [v for v in into if v not in self.items(i)]:
            return no(f"の残す先の項目 {'・'.join(lost)} が、{self.name(i)} に無い。項目を足すか、into を直す")
        if keep and not reason_of(raw.get("when")):
            return no("に、残す時点（when）が無い")
        if not reason_of(raw.get("reason")):
            return no("に、理由（reason）が無い（「未定」や TODO は理由とみなさない）")
        used = [*into, *(v for d in self.decisions if d.eid == i for v in d.keep.values())]
        if lost := sorted({v for v in into if used.count(v) > 1}):
            return no(f"の残す先（into）が、ほかの残す値と同じ項目 {'・'.join(lost)} を指している。1 つの項目には 1 つの値しか残らないので、項目を分ける")
        return "", Decision(i, item, mid, dict(zip(keep, into)), live, _s(raw.get("when")), _s(raw.get("reason")))

    def of(self, p: Place) -> list[Decision]:
        return [d for d in self.decisions if (d.eid, d.item) == (p.eid, p.item)] or ([self.all_live] if self.all_live and p.mid == self.user else [])

    def undecided(self) -> list[Place]:
        return [p for p in self.places if not self.of(p)]

    def keeper(self, eid: str, mid: str, value: str) -> tuple[str, str] | None:
        """その伝票から見て、マスタの値を残している (伝票の番号, 項目)。自分でそのマスタを指す伝票は、自分の決めだけを見る。"""
        seen, todo = set(), [eid]
        while todo:
            i = todo.pop(0)
            if i in seen:
                continue
            seen.add(i)
            own = [d for d in self.decisions if (d.eid, d.mid) == (i, mid)]
            if hit := next((d.keep[value] for d in own if value in d.keep), None):
                return i, hit
            if not own and (i, mid) not in self.direct:
                todo += self.parents.get(i, [])
        return None


# ---------------------------------------------------------------- 出す所
def _walk(o):
    """項目の組（name と、maps_to か to を持つ物）を全部たどる。探す条件（kind を持つ物）は除く。"""
    if isinstance(o, dict):
        if "name" in o and ("maps_to" in o or "to" in o) and not o.get("kind"):
            yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _row(x: dict) -> Row:
    return Row(_s(x.get("name")), _s(x.get("maps_to") or x.get("to")), _s(x.get("format")), reason_of(x.get(REASON)))


def schema_rows(o, doc: dict, seen: tuple = ()) -> list[Row]:
    """API の要求と応答の中の、行き先（x-maps-to）のある項目。$ref は、API の定義の中をたどる。"""
    if isinstance(o, list):
        return [r for v in o for r in schema_rows(v, doc, seen)]
    if not isinstance(o, dict):
        return []
    ref, out = o.get("$ref"), []
    if isinstance(ref, str) and ref.startswith("#/") and ref not in seen:
        to = doc
        for k in ref[2:].split("/"):
            to = to.get(k.replace("~1", "/").replace("~0", "~")) if isinstance(to, dict) else None
        out += schema_rows(to, doc, (*seen, ref))
    if isinstance(o.get("x-maps-to"), str):
        out.append(Row(_s(o.get("title")) or _s(o["x-maps-to"]).partition(".")[2], _s(o["x-maps-to"]), _s(o.get("format")), reason_of(o.get(API_REASON))))
    return out + [r for v in o.values() for r in schema_rows(v, doc, seen)]


def answers(op: dict, doc: dict) -> list[Row]:
    """API の操作の、できたときの応答の項目。"""
    res = op.get("responses")
    return [r for code, body in (res.items() if isinstance(res, dict) else ()) if str(code).startswith("2") for r in schema_rows(body, doc)]


def _slip(to: str) -> str:
    return to.partition(".")[0]


def outputs(repo) -> list[Output]:
    out = []
    names = {_s(x.get("id")): _s(x.get("name")) for x in _dicts((repo.d("screens.yaml") or {}).get("items"))}
    for sid, sc in repo.screens.items():
        sought = {_s(x.get("maps_to")) for x in _dicts(sc.get("search"))}
        top = [x for x in _dicts(sc.get("fields"))]
        # 画面の項目は、io を省くと入力（schemas.md）。一覧などの中の項目は、省くと表示
        typed = [x for x in top if _s(x.get("io") or "入力") == "入力" and _s(x.get("maps_to")) not in sought and "検索" not in _s(x.get("area"))]
        shown = [x for x in top if _s(x.get("io")) == "表示" and not x.get("kind")]
        shown += [x for x in _walk({k: v for k, v in sc.items() if k != "fields"}) if _s(x.get("io") or "表示") == "表示"]
        out.append(Output(sc.get("_file") or sid, f"{sid}（{names.get(sid) or _s(sc.get('name'))}）", [_row(x) for x in shown], {_s(x.get("maps_to")) for x in typed}))
    for file in ("reports.yaml", "interfaces.yaml"):
        for x in _dicts((repo.d(file) or {}).get("items")):
            if _s(x.get("direction")) != "受ける":
                out.append(Output(repo.dp(file), f"{_s(x.get('id'))}（{_s(x.get('name'))}）", [_row(f) for f in _walk(x.get("fields"))], set()))
    for i, op in repo.api_ops():
        typed = {r.to for r in schema_rows(op.get("requestBody"), repo.openapi)}
        out.append(Output(repo.ids.get(i, "openapi.yaml"), f"{i}（{_s(op.get('summary'))}）", answers(op, repo.openapi), typed, _s(op.get("_path"))))
    return out


def entering(book: Book, o: Output) -> set[str]:
    """その画面か API が、新しく登録している伝票の番号。

    主キーのほかの項目を入れる伝票。主キーも入れるなら、済んだ伝票を呼び出しているので数えない。
    ヘッダと明細の片方だけを入れ、どちらの主キーも出てこない所は、両方を登録しているとみる。
    直す API（PUT・PATCH）と、道に伝票の主キーがある API は、済んだ伝票を出すので数えない。"""
    if o.call.startswith(("PUT ", "PATCH ")):
        return set()
    flat = lambda x: x.replace("_", "").lower()   # noqa: E731
    asked = {flat(x) for x in re.findall(r"{(\w+)}", o.call)}
    opened = {i for i, e in book.ents.items() if asked and any(a.get("pk") and flat(DS.col_of(a)) in asked for a in DS.attrs(e))}
    key = lambda to: (i := book.ids.get(_slip(to), "")) and book.kind(i) == SLIP and to.partition(".")[2] in book.numbers[i] and i   # noqa: E731
    slips = {i for to in o.typed if book.kind(i := book.ids.get(_slip(to), "")) == SLIP}
    out = slips - {key(to) for to in o.typed} - opened
    shown = {key(to) for to in o.typed | {r.to for r in o.rows}} | opened
    for child, head in book.heads.items():
        if {child, head} & out and not {child, head} & shown:
            out |= {child, head}
    return out


def findings(book: Book) -> list[tuple[str, str, str]]:
    """D34 の [(番号, ファイル, 文)]。決めが 1 つも無ければ、何も見ない。"""
    if not book.kept:
        return []
    out = []
    for o in outputs(book.repo):
        slips = list(dict.fromkeys(i for r in o.rows if book.kind(i := book.ids.get(_slip(r.to), "")) == SLIP))
        new = entering(book, o)
        for r in dict.fromkeys(o.rows):
            head = f"{o.title}の「{r.label}」は、"
            mid, value = book.ids.get(_slip(r.to), ""), r.to.partition(".")[2]
            if (mid, value) in book.kept:
                hit = next((k for t in slips if (k := book.keeper(t, mid, value))), None)
                if hit is None:
                    continue
                at = f"{book.name(hit[0])}.{hit[1]}"
                if r.reason:
                    out.append(("D34.外した", o.where, f"{head}{at} に残した値でなく、今の{r.to} を出す。理由: {r.reason}"))
                elif hit[0] in new:
                    out.append(("D34.登録中", o.where, f"{head}今の{r.to} を出す。{book.name(hit[0])}を登録している所なので止めない。"
                                                        f"値を残した後の伝票も開くなら、そのときは {at} を出す"))
                else:
                    out.append(("D34", o.where, f"{head}残すと決めた値なのに、今の{r.to} から出している。{at} を出す。"
                                                f"今の値でよければ、項目に理由の文を書く（画面・帳票・連携は {REASON}、API は {API_REASON}）"))
            elif r.format and book.kind(mid) == SLIP:
                for m, v in sorted(book.kept):
                    hit = book.keeper(mid, m, v) if says(r.format, v, book.items(m)) else None
                    if hit and f"{book.name(hit[0])}.{hit[1]}" not in {x.to for x in o.rows}:
                        out.append(("D34.文", o.where, f"{head}書式の文に「{v}」があるが、残した値か今の値かが分からない。"
                                                       f"{book.name(hit[0])}.{hit[1]} を出す項目を分けて書く"))
    return out


NOTICES = (("D34.外した", "理由を書いて外した項目"), ("D34.文", "書式の文にだけ名前がある項目"), ("D34.登録中", "伝票を登録する所の項目"))


def notice(items: list[dict], most: int | None = 20) -> str:
    """most は、種類ごとに名前を出す件数。spec_check の結果の一番上に出す、残すと決めた値を今のマスタから出していて（か、見分けられず）、止めていない項目。無ければ空。"""
    out = []
    for rule, label in NOTICES:
        by: dict[str, list[str]] = {}
        found = [(m.group(1), m.group(2), i["msg"]) for i in items if i.get("rule") == rule and (m := re.match(r"(.+?)の「(.+?)」は、", i["msg"]))]
        for title, item, msg in found[:most]:
            by.setdefault(title, []).append(f"「{item}」" + (f"（理由: {msg.partition('理由: ')[2]}）" if rule == "D34.外した" else ""))
        if found:
            out += [f"- {label}: {len(found)}", *(f"  - {title}{'・'.join(names)}" for title, names in by.items())]
        if most and len(found) > most:
            out.append(f"  - ほか {len(found) - most} 件。全部は `uv run python tools/master_values.py`")
    return "\n".join(["### 人が見る: 残すと決めた値のうち、検査が止めていない項目（D34）", "",
                      "済んだ取引の表示が、マスタの変更で変わってよいかを、仕様を承認する人が確かめる。", "", *out, ""]) if out else ""


def check(repo, rep) -> None:
    """spec_check の D33・D34。"""
    if not repo.entities:
        return
    book = Book(repo)
    table = check_levels.load_table(repo.root)["levels"]
    # 知らせるだけの番号は、案件の重さの表に行が無くても（表が古くても）止めない。行があれば、その重さに従う
    tell = lambda code, where, msg: rep.warn(code, where, msg) if code in table or code == "D34" else rep.add("info", code, where, msg)   # noqa: E731
    for where, msg in book.errors:
        rep.err("D33", where, msg)
    left: dict[str, list[Place]] = {}
    for p in book.undecided():
        left.setdefault(p.eid, []).append(p)
    for i, ps in left.items():
        people = any(p.how == "操作した人" and p.mid == book.user for p in ps)
        tell("D33", book.ents[i].get("_file") or i,
             f"{i}（{book.name(i)}）がマスタを指す {len(ps)} か所に、その時点の値を残すか、今の値を出すかの決め（master_values）が無い: "
             + "・".join(f"{p.item}（{p.master}）" for p in ps)
             + ("。操作した人は、利用者のエンティティに 1 回書けば足りる" if people else ""))
    for code, where, msg in findings(book):
        tell(code, where, msg)


# ---------------------------------------------------------------- 一覧
def table(book: Book) -> str:
    cell = lambda v: _s(v).replace("|", "／").replace("\n", " ") or "—"   # noqa: E731
    line = lambda *xs: "| " + " | ".join(map(cell, xs)) + " |"            # noqa: E731
    out = ["## 伝票がマスタを指す所", "", line("伝票", "項目", "マスタ", "指し方", "扱い", "残す値と残す先", "時点", "理由"), "|---" * 8 + "|"]

    def put(entity, item, how, d: Decision) -> None:
        values = "・".join(v if v == to else f"{v} → {to}" for v, to in d.keep.items()) or ("" if d.live is True else "・".join(d.live))
        out.append(line(entity, item, book.name(d.mid), how, "残す" if d.keep else "今の値", values, d.when, d.reason))

    for p in book.places:
        for d in book.of(p):
            put(p.entity, p.item, p.how, d)
        if not book.of(p):
            out.append(line(p.entity, p.item, p.master, p.how, "まだ決めていない", "", "", ""))
    at = {(p.eid, p.item) for p in book.places}
    for d in book.decisions:
        if (d.eid, d.item) not in at:
            put(book.name(d.eid), d.item, "伝票を通して引く", d)
    left = len(book.undecided())
    out += ["", f"{len(book.places)} か所のうち、決めた所 {len(book.places) - left}・まだ決めていない所 {left}。"]
    found = findings(book)
    if why := [(w, m) for c, w, m in found if c == "D34.外した"]:
        out += ["", "## 今の値でよいとした項目", "", *[f"- {m}（{w}）" for w, m in why]]
    if text := notice([{"rule": c, "msg": m} for c, _, m in found if c != "D34.外した"], None):
        out += ["", text.rstrip("\n")]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(HERE))
    a = ap.parse_args()
    import spec_check
    book = Book(spec_check.Repo(pathlib.Path(a.root), spec_check.Report()))
    print(table(book))
    for where, msg in book.errors:
        print(f"エラー D33 {where}: {msg}", file=sys.stderr)
    return 1 if book.errors else 0


if __name__ == "__main__":
    sys.exit(main())
