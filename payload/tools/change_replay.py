#!/usr/bin/env python3
"""change_replay — 追加開発の変更を、承認が main に入った順に当て直し、今の原本が承認した中身のとおりかを見る。

反映したかどうかを、今の文の形から推し量らない。使う事実は次の 5 つだけで、どれも番号か決まった値で残っている。
  1. 承認した中身（前の文と後の文）と、承認が main に入った順（台帳の履歴。番号の順ではない。tools/change_record.py の approvals）
  2. やめる番号（withdraws）。効く件がやめた件は効かない。「やめる件」をやめれば、元の件がまた効く
  3. 確かめの記録（docs/00-project/impact-reviews.yaml の changes。番号と、承認した中身の指紋）。反映した件とは、この記録がある件である。
     記録は tools/change_log.py reviewed だけが書き、書く時に、承認の後の履歴でその件の文が本当に変わったことを確かめる（entered）
  4. 3 つの時点の原本: 出発点（前の凍結の版）・main（この枝が分かれた所）・今の作業ツリー
  5. 新しい機能の番号（台帳の new_ids）。承認の道具が、使われたことの無い番号を割り当てる。名前からは引かない
     （同じ名前の機能を、消して作り直すことも、名前を変えた後に別に作ることもあるため）
台帳の「反映した版」は人が書く欄なので、終わった件かどうかの判断には使わない。

考え方: 変更が触る文 1 つを Item とし、元の文の上に、承認した順に後の文を重ねる（Layer）。期待する文は、効いている件のうち、いちばん上の層の文である。
消す変更の層は None。続けて直した件・足して直した件・元へ戻した件・やめた件が、どれも同じ 1 つの形になる。
変更が触らない文は見ない（台帳に起こさない小さな直しを止めない）。前の凍結までに反映を終えた Item も、その後の直しを止めない。

履歴から決められない所（浅い写し・同じ commit で 2 件の承認が入った）は「分からない」と出して止める。
"""
from __future__ import annotations

import collections
import dataclasses
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import change_log as CL  # noqa: E402
import change_record as REC  # noqa: E402
import id_shapes  # noqa: E402
import impact  # noqa: E402

NEW = "新規"            # 番号がまだ無い機能の at
FR_NAME = "functional-requirements.yaml"
s = CL._s
KEPT = 1000             # 残す項目の行の番号の始まり（変更の行の番号と重ねない）
LOST = -1               # 承認した文が、どの層の文としても原本に無い


def _flat(v) -> str:
    """折り返しと空白の違いを除いた文。"""
    return re.sub(r"\s+", " ", s(v))


def _dicts(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _list(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def texts(row: dict, field: str) -> list[str]:
    """行の欄に入っている文の並び。文の並び・1 つの文・{number, text} の行のどれでもよい。"""
    return [s(x.get("text") or x.get("name")) if isinstance(x, dict) else s(x) for x in _list(row.get(field)) if x not in (None, "")]


class Source:
    """1 つの版の原本。番号と欄から文を引く。rels を渡せば、そのファイルだけを読む。"""

    def __init__(self, root: pathlib.Path, ref: str | None = None, rels=None):
        self.snap = impact.snapshot(root, ref) if rels is None else {r: t for r in rels if (t := REC.text_at(root, ref, r)) is not None}
        self.recs = impact.records(self.snap)
        self.fields: dict[str, set[str]] = {}
        self._flat: dict[str, str] | None = None
        for files in self.recs.values():
            for rel, row in files.items():
                self.fields.setdefault(rel, set()).update(row)

    def flat(self) -> dict[str, str]:
        """機能要件のほかの、シナリオ・設計・試験の原本の全文 {ファイル: 折り返しと空白の違いを除いた文}（要件の記録・決定・問合せは含まない）。"""
        if self._flat is None:
            self._flat = {rel: _flat(t) for rel, t in self.snap.items() if rel.startswith(("docs/02-design/", "docs/03-", "docs/04-", "specs/"))}
        return self._flat

    def by_name(self, item: dict) -> str:
        """at の番号。「新規」は名前で探す（まだ無ければ空）。人に見せる文と一覧にだけ使い、判定には使わない（番号は number_of で引く）。"""
        if s(item.get("at")) != NEW:
            return s(item.get("at"))
        name = s(item.get("name"))
        return next((i for i, files in self.recs.items() for rel, row in files.items()
                     if name and pathlib.PurePosixPath(rel).name == FR_NAME and s(row.get("name")) == name), "")

    def file_of(self, rid: str, field: str) -> str | None:
        """番号の行を持ち、その欄を使うファイル（いちばん前の段のもの）。"""
        hit = [rel for rel in self.recs.get(rid, {}) if field in self.fields[rel]]
        return min(hit, key=lambda rel: (impact.ORDER.get(impact.stage_of(rel), 99), rel), default=None)

    def at(self, rid: str, field: str) -> list[str]:
        rel = self.file_of(rid, field)
        return texts(self.recs[rid][rel], field) if rel else []

    def now(self, change: dict) -> list[str]:
        """変更の行が指す欄の文。新しい機能は、まだ無い物とみる。"""
        return self.at(s(change.get("at")), s(change.get("field")))

    def name(self, rid: str) -> str:
        return next((s(row.get("name") or row.get("title")) for _, row in sorted(self.recs.get(rid, {}).items())
                     if s(row.get("name") or row.get("title"))), rid)

    def entity(self, name: str) -> dict | None:
        return next((row for i, files in self.recs.items() if i.startswith("EN-") for row in files.values()
                     if s(row.get("name")) == name and isinstance(row.get("attributes"), list)), None)


# ---------------------------------------------------------------- 承認した順に重ねる
@dataclasses.dataclass
class Layer:
    text: str | None        # None は、文が無い
    cid: str = ""           # 空は、元の文
    line: int = 0           # 変更の番号（1 から）


@dataclasses.dataclass(eq=False)
class Item:
    key: tuple[str, str]    # (番号, 欄)
    layers: list[Layer]

    def top(self, live: set[str]) -> int:
        """期待する文の層: 効いている件の、いちばん上の層。"""
        return max(i for i, x in enumerate(self.layers) if not x.cid or x.cid in live)

    def texts(self) -> set[str]:
        return {x.text for x in self.layers if x.text}


def keeps_of(doc) -> list[tuple[str, str, list[str], str]]:
    """残すと決めた値 [(残す先の番号, 値, マスタの名前, 残す先の項目の名前)]。項目の名前（into）が、値（keep）と同じ数だけ無ければ、名前は空。"""
    out = []
    for m in _dicts(doc.get("master_values")) if isinstance(doc, dict) else []:
        values, into = [s(x) for x in _list(m.get("keep"))], [_flat(x) for x in _list(m.get("into"))]
        out += [(s(m.get("at")), v, [x for x in s(m.get("fk")).split("・") if x], n) for v, n in zip(values, into if len(into) == len(values) else [""] * len(values))]
    return out


def rows_of(doc) -> dict[int, dict]:
    """変更の行 {変更の番号: 行}。残す項目は、残す先のデータに項目を足す行とみて、KEPT からの番号で入れる（名前の無い物は除く）。新しい機能は、名前を足す行も 1 つ持つとみて、その機能の初めの行の番号に負の符号を付けて入れる。"""
    rows = dict(enumerate(_dicts(doc.get("changes")) if isinstance(doc, dict) else [], 1))
    first: dict[str, int] = {}
    for i, c in rows.items():
        if s(c.get("at")) == NEW and s(c.get("name")):
            first.setdefault(s(c.get("name")), i)
    return {-i: {"at": NEW, "name": n, "field": "name", "after": n} for n, i in first.items()} | rows | {
        KEPT + n: {"at": at, "field": "attributes", "after": name, "value": v} for n, (at, v, _, name) in enumerate(keeps_of(doc), 1) if name}


def lines_of(doc) -> list[tuple[int, dict, str, str | None]]:
    """[(変更の番号, 行, 前の文, 後の文か None)]。後の文が空の書きかけと、前と後が同じ文の行は除く。"""
    out = []
    for i, c in rows_of(doc).items():
        a, b = _flat(c.get("before")), _flat(c.get("after"))
        if i > 0 and s(c.get("at")) == NEW and s(c.get("field")) == "name":
            continue                 # 名前を足す行は、rows_of が入れた
        if (b or "after" not in c and a) and a != b:
            out.append((i, c, a, b or None))
    return out


class Replay:
    """双方の承認が main にある件を、承認した順に重ねた物。"""

    def __init__(self, root: pathlib.Path, book: dict[str, REC.Case]):
        self.book = book
        self.docs = {c: k.doc for c, k in book.items() if k.settled and isinstance(k.doc, dict)}
        self.live = {c for c in self.docs if not book[c].dropped}
        self.rank = REC.approvals(root) if self.docs else {}
        self.order = sorted(self.docs, key=lambda c: (self.rank[c].at if c in self.rank else 0, c))
        self.ids = {c: numbers(k.row, k.doc) for c, k in book.items()}
        self.slots: dict[tuple[str, str], list[Item]] = {}
        self.where: dict[tuple[str, int], Item] = {}
        done: list[str] = []
        for cid in self.order:
            self._put(cid, done)
            done.append(cid)

    def id_of(self, cid: str, c: dict) -> str:
        """変更の行が指す番号。"""
        return number_of(c, self.ids.get(cid))

    def key(self, cid: str, c: dict) -> tuple[str, str]:
        return self.id_of(cid, c), s(c.get("field"))

    def _live(self, cids: list[str], stop: set[str] = frozenset()) -> set[str]:
        """その時点までに承認した件のうち、効いている件（後の件から見て、効く件がやめた件を除く）。stop は、初めからやめる件。"""
        live: set[str] = set()
        gone: set[str] = set(stop)
        for c in reversed(cids):
            if c not in gone:
                live.add(c)
                gone |= set(map(s, _list(self.docs[c].get("withdraws"))))
        return live

    def _put(self, cid: str, done: list[str]) -> None:
        stop = set(map(s, _list(self.docs[cid].get("withdraws"))))
        was, now = self._live(done), self._live([*done, cid])
        for i, c, a, b in lines_of(self.docs[cid]):
            key = self.key(cid, c)
            items = self.slots.setdefault(key, [])
            mine = lambda text: lambda it: any(x.cid in stop for x in it.layers) and text in it.texts()   # noqa: E731
            if a:       # 前の文が見えている Item（やめる件を除く前・除いた後・やめる件の文の順）
                tests = (lambda it: it.layers[it.top(was)].text == a, lambda it: it.layers[it.top(now)].text == a, mine(a))   # noqa: B023
            else:       # 足す変更。やめる件が直した文を元へ戻すときだけ、同じ Item に重ねる
                tests = (mine(b),)
            it = next((it for t in tests for it in items if t(it)), None)
            if it is None:
                it = Item(key, [Layer(a or None)])
                items.append(it)
            it.layers.append(Layer(b, cid, i))
            self.where[cid, i] = it

    def unsure(self, done=frozenset()) -> dict[str, str]:
        """承認の順が履歴から決まらず、同じ文の期待が決まらない件 {番号: 理由}。"""
        out = {}
        for it in (it for items in self.slots.values() for it in items):
            cids = list(dict.fromkeys(x.cid for x in it.layers if x.cid in self.live))
            for a, b in zip(cids, cids[1:]):
                x, y = self.rank.get(a), self.rank.get(b)
                if {a, b} <= done or x and y and x.sure and y.sure and x.at != y.at:
                    continue
                same = x and y and x.sure and y.sure
                out[b] = f"{a} と {b} のどちらの承認が先に main に入ったかが、履歴から分からない。" + (
                    f"承認が同じ commit で入っている。{a} か {b} をやめる変更を新しい番号で起こして、承認を 1 件ずつ main に入れる" if same else "git の履歴を全部取ってから回す")
        return out

    def granted(self, rid: str, field: str) -> set[str]:
        """効いている件が、その欄に入れた文（前の件の分も含む）。"""
        return {x.text for it in self.slots.get((rid, field), ()) for x in it.layers if x.text and x.cid in self.live}

    def wanted(self, key: tuple[str, str], stop=()) -> set[str]:
        """その欄の Item の、期待する文。stop は、これからやめる件の番号（その件をやめた後の文も入れる）。"""
        lives = [self.live, self._live(self.order, set(stop))] if stop else [self.live]
        return {t for it in self.slots.get(key, ()) for live in lives if (t := it.layers[it.top(live)].text)}

    def removes(self, rid: str) -> bool:
        """機能ごと無いのが正しいか（効いている件が機能ごと消すか、機能を作る件を全部やめた）。"""
        tops = [it.layers[it.top(self.live)] for it in self.slots.get((rid, "name"), ())]
        return any(x.text is None and x.cid for x in tops) or bool(tops) and all(x.text is None for x in tops)


def new_names(doc) -> list[str]:
    """変更が足す新しい機能の名前（書いた順）。"""
    return list(dict.fromkeys(s(c.get("name")) for c in _dicts(doc.get("changes")) if s(c.get("at")) == NEW)) if isinstance(doc, dict) else []


def numbers(row, doc) -> dict[str, str]:
    """承認の時に割り当てた、新しい機能の番号 {名前: 番号}。台帳の new_ids が、機能の番号の形で、名前と同じ数だけ無ければ、空（番号が無い）。"""
    names, ids = new_names(doc), [s(x) for x in _list((row or {}).get("new_ids"))]
    fit = len(ids) == len(names) == len(set(ids)) and all(re.fullmatch(id_shapes.of("FN"), x) for x in ids)
    return dict(zip(names, ids)) if fit else {}


def number_of(c: dict, ids: dict[str, str] | None) -> str:
    """変更の行（か原則の行）が指す番号。新しい機能は、割り当てた番号。まだ無ければ「新規:名前」（原本のどの番号とも合わない）。"""
    at, name = s(c.get("at")), s(c.get("name"))
    return at if at != NEW else (ids or {}).get(name) or f"{NEW}:{name}"


# ---------------------------------------------------------------- 原本のどの文が、どの層か
def place(items: list[Item], have: list[str], live: set[str], seen: set[str], hope: bool = False, only: set[str] | None = None, share: set[Item] = frozenset()) -> dict[Item, int]:
    """欄の文 have に、Item を 1 つずつ割り当てる {Item: 層の位置か LOST}。1 つの文は 1 つの Item にだけ使う。
    全部の割り当てから、行方の分からない文が無い物・確かめの記録（seen）と合う物・記録の無い件をまだとみる物の順に選ぶ。
    hope なら、記録の無い件を、入っているとみる（記録を書く前の確かめ。本当に入ったかは、この後に履歴で見る）。only は、その時点までに入った件の番号（ほかの件の層には割り当てない）。
    share は、後の版に入れる件が上にある Item。期待する文が、ほかの Item の文と同じでよい（原本に同じ文は 1 つしか残らないので、待つ間は両方がその 1 つを指す）。"""
    out: dict[Item, int] = {}
    for group in _groups(items):
        pool = collections.Counter(x for x in have if any(x in it.texts() for it in group))
        best: list = [None, {}]

        def go(n: int, cost: int, got: dict, pool: collections.Counter, group=group, best=best) -> None:
            if best[0] is not None and cost >= best[0]:
                return
            if n == len(group):
                cost += sum(20 for it, i in got.items() if (i == LOST or it.layers[i].text is None) and any(pool[t] > 0 for t in it.texts()))
                cost += 20 * sum(pool.values())          # どの Item の物でもない文が残る割り当てより、全部の文の持ち主が決まる割り当てを選ぶ
                if best[0] is None or cost < best[0]:
                    best[:] = [cost, dict(got)]
                return
            it = group[n]
            least = max((i for i, x in enumerate(it.layers) if x.cid in seen and x.cid in live), default=0)
            fee = lambda i: (10 if i < least else 0) + (i != it.top(live) if hope else sum(1 for x in it.layers[1:i + 1] if x.cid in live and x.cid not in seen))   # noqa: E731
            for i, x in enumerate(it.layers):
                if only is not None and x.cid and x.cid not in only:
                    continue
                if x.text is None:
                    go(n + 1, cost + fee(i), {**got, it: i}, pool)
                elif pool[x.text] > 0:
                    go(n + 1, cost + fee(i), {**got, it: i}, pool - collections.Counter([x.text]))
                if x.text in have and it in share and i == it.top(live):
                    go(n + 1, cost + fee(i), {**got, it: i}, pool)
            go(n + 1, cost + 100, {**got, it: LOST}, pool)

        go(0, 0, {}, pool)
        out |= best[1]
    return out


def _groups(items: list[Item]) -> list[list[Item]]:
    """同じ文を取り合う Item の組。"""
    out: list[list[Item]] = []
    for it in items:
        near = [g for g in out if any(it.texts() & o.texts() for o in g)]
        out = [g for g in out if g not in near] + [[*(x for g in near for x in g), it]]
    return out


# ---------------------------------------------------------------- 3 つの時点の原本と、食い違い
@dataclasses.dataclass
class Gap:
    """食い違い 1 つ。new は、この枝が起こした物か（main に前からある物なら False）。"""
    kind: str            # 行方不明・戻った・やめた文・やめたまま・両方ある・数が違う
    cid: str
    line: int
    new: bool


@dataclasses.dataclass
class State:
    """Item の、今の原本での形。"""
    now: int             # 今の層か LOST
    main: int            # main（枝が分かれた所）での層か LOST
    want: int            # 期待する層
    settled: bool        # 前の凍結までに終わっているか


class View:
    """今の作業ツリーを、承認した順の当て直しと比べる。check・reviewed・approve が同じ物を使う。"""

    def __init__(self, root: pathlib.Path, book: dict[str, REC.Case], tree: str | None = None, hope: bool = False):
        """tree を渡せば、作業ツリーの代わりに、その版（凍結の版）の原本を見る。hope は place を見る。"""
        self.root, self.book, self.hope = root, book, hope
        sha = lambda ref: impact.git(root, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}").stdout.strip()   # noqa: E731
        self.ref = REC.main_ref(root)
        self.fork = (impact.git(root, "merge-base", "HEAD", self.ref).stdout.strip() if self.ref else "") or sha("HEAD")
        self.shallow = impact.git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"
        self.now = Source(root, tree)
        kept: dict[str, Source] = {}
        read = lambda ref: kept.setdefault(ref, Source(root, ref)) if ref else None   # noqa: E731
        self.main = self.now if tree else read(self.fork) or self.now
        self.freeze, self.start = self._start(sha)          # 出発点の版の名前（凍結の前なら空）と commit
        self.base = self.main if tree else read(self.start) or self.main
        self.replay = Replay(root, book)
        row = {s(x.get("id")): s(x.get("file")) for x in _dicts(impact._ledger(root).get("changes"))}
        self.seen = {c for c in self.replay.docs if row.get(c) and row[c] == s((book[c].row or {}).get("approved_file"))}
        self.sealed: set[str] = set()        # 前の凍結までに原本に入った、記録のある件
        self.done = set() if tree else self._done()
        self.waits: set[str] = set()         # 後の版に入れるので、今は反映を待つ件（defer）
        self._place()

    def _place(self) -> None:
        self.states = {it: st for key, items in self.replay.slots.items() for it, st in self._slot(key, items).items()}

    def defer(self, late: set[str]) -> None:
        """後の版に入れる件 late のうち、反映を待ってよい件を除いて、期待する文と今の形を見直す（上に重なって、下の層の食い違いを隠さないように）。
        待ってよいのは、今の原本にも main にも、見えている行が無い件。見えている行とは、待つ件を除いて当て直した文と違う、その件の後の文である。
        消す行は、消す文がその欄に 1 つも無いときに見えている（同じ文を別の件が足していれば、原本では区別できない）。
        1 行でも見えていれば待たない（承認した中身の一部だけを凍結しない）。待たない件が見つかれば、その件は入れた形で、残りをもう一度見る。"""
        def seen(cid: str, line: int, late: set[str]) -> bool:
            it = self.replay.where.get((cid, line))
            if it is None or it.key[1] != "name" and self._gone(it.key[0]):
                return False
            text, plain = it.layers[self.replay_layer(it, cid, line)].text, it.layers[it.top(self.replay.live - late)].text
            return text != plain and any(i != LOST and it.layers[i].text == text and (text or plain not in map(_flat, src.at(*it.key)))
                                         for src, i in ((self.now, self.states[it].now), (self.main, self.states[it].main)))
        while hit := {c for c in late if any(seen(c, i, late) for i, *_ in lines_of(self.replay.docs.get(c)))}:
            late = late - hit
        self.waits = late
        if late:
            self._place()

    def _start(self, sha) -> tuple[str, str]:
        """前の凍結の版（この枝の履歴にある、いちばん新しい spec/vN）。無ければ、変更のファイルを初めて置く前の main。"""
        tags = [t for t in impact.git(self.root, "tag", "--merged", "HEAD", "-l", "spec/v*").stdout.split() if t[6:].isdigit()]
        if tags:
            tag = max(tags, key=lambda t: int(t[6:]))
            return tag, sha(f"refs/tags/{tag}")
        first = impact.git(self.root, "log", "--first-parent", "--diff-merges=first-parent", "--format=%H", self.fork or "HEAD", "--", f"./{REC.FOLDER}").stdout.split()
        return "", (sha(f"{first[-1]}~1") or ("" if self.shallow else first[-1])) if first else self.fork

    def _done(self) -> set[str]:
        """前の凍結までに終わった件: 効いていて、凍結の版に確かめの記録がある件と、その時にやめていた件。反映した版の欄は見ない。"""
        out: set[str] = set()
        if not self.freeze:
            return out
        then = REC.effective(*REC.at(self.root, self.start))
        try:
            ledger = impact._load(REC.text_at(self.root, self.start, impact.REVIEWS) or "")
        except ValueError:
            ledger = None
        row = {s(x.get("id")): s(x.get("file")) for x in _dicts((ledger or {}).get("changes"))}
        self.sealed = {c for c, k in then.items() if row.get(c) == s(k.row.get("approved_file"))}
        for c, k in then.items():
            now = self.book.get(c)
            if now is None or not now.settled or bool(now.dropped) != bool(k.dropped):
                continue                 # 凍結の後に、やめたか、また効いた件は、終わっていない
            if k.dropped or c in self.sealed or not lines_of(k.doc) and not _dicts((k.doc or {}).get("master_values")):
                out.add(c)
        return out

    # ---- Item の今の形
    def _gone(self, rid: str) -> bool:
        """効いている件が機能ごと消し、もう原本に無いか。"""
        return self.replay.removes(rid) and not self.now.at(rid, "name")

    def _slot(self, key: tuple[str, str], items: list[Item]) -> dict[Item, State]:
        live = self.replay.live - self.waits
        now, main = ([_flat(x) for x in src.at(*key)] for src in (self.now, self.main))
        share = {it for it in items if it.layers[it.top(self.replay.live)].cid in self.waits}
        pos, was = place(items, now, live, self.seen, self.hope, share=share), place(items, main, live, self.seen, share=share)
        if key[1] == "name":
            pos, was = ({it: self._named(it, got[it], have) for it in items} for got, have in ((pos, now), (was, main)))
        gone = self._gone(key[0])
        return {it: State(it.top(live) if gone else pos[it], was[it], it.top(live), {x.cid for x in it.layers[it.top(self.replay.live):] if x.cid} <= self.done) for it in items}

    def _named(self, it: Item, i: int, have: list[str]) -> int:
        """機能の名前の層。名前があれば、消えたとはみない。作った件の確かめの記録の後に、小さく直した名前は、作った時の名前とみる。"""
        top = it.top(self.replay.live)
        if not have or have[0] in it.texts():
            return i
        if it.layers[top].line < 0 and it.layers[top].cid in self.seen:
            return top
        if it.layers[top].text is not None or not it.layers[0].text and not any(x.cid in self.seen for x in it.layers):
            return i                         # 作る前にやめた件の番号を使う、別の機能は、この件の物ではない
        return max(n for n, x in enumerate(it.layers) if x.text)

    def fits(self, it: Item) -> bool:
        """今の原本が、期待する文のとおりか。"""
        st = self.states[it]
        return st.now != LOST and it.layers[st.now].text == it.layers[st.want].text

    def in_place(self, cid: str, line: int) -> bool:
        """変更 1 行が、原本に入っているか（後の件がさらに直した文も含む）。"""
        it = self.replay.where.get((cid, line))
        if it is not None and self.states[it].settled and (self.states[it].now == LOST or not it.layers[self.states[it].now].text):
            return True                      # 凍結までに入り、その後に小さく直した文
        return it is None or cid not in self.waits and self.fits(it) or self.states[it].now >= self.replay_layer(it, cid, line)

    @staticmethod
    def replay_layer(it: Item, cid: str, line: int) -> int:
        return next(i for i, x in enumerate(it.layers) if (x.cid, x.line) == (cid, line))

    def missing(self, cid: str) -> list[int]:
        """まだ原本に入っていない変更の番号。"""
        return [i for i, *_ in lines_of(self.replay.docs.get(cid)) if not self.in_place(cid, i)]

    def _restored(self, it: Item) -> bool:
        """やめた「消す変更」の文が、原本に戻っているか（戻した後に小さく直した文も含む）。欄の文の数で見る。"""
        others = [o for o in self.replay.slots[it.key] if o is not it]
        now, base = len(self.now.at(*it.key)), [_flat(x) for x in self.base.at(*it.key)]
        return now - self._shown(others) > len(base) - self._held(self.replay.slots[it.key], base, self.sealed)

    def _shown(self, items: list[Item]) -> int:
        """今の欄の文のうち、Item の分の数。"""
        return sum(1 for it in items if (i := self.states[it].now) != LOST and it.layers[i].text)

    def gaps(self) -> list[Gap]:
        """効いている件・やめた件の食い違い。まだ反映していないだけの件は入れない（missing が言う）。"""
        out: list[Gap] = []
        for key, items in self.replay.slots.items():
            if self._gone(key[0]):
                continue
            mine = [g for it in items if (g := self._gap(key, it))]
            out += mine
            if not any(g.new for g in mine) and (g := self._uneven(key, items)):
                out.append(g)
        return out

    def _gap(self, key: tuple[str, str], it: Item) -> Gap | None:
        st = self.states[it]
        live = self.replay.live - (self.waits if st.now != LOST else set())      # 待つ件の前の文も、承認なしに変えない
        text = lambda i: None if i == LOST else it.layers[i].text   # noqa: E731
        alive = [i for i, x in enumerate(it.layers) if x.cid in live]
        have = [_flat(x) for x in self.now.at(*key)]
        main = [_flat(x) for x in self.main.at(*key)]
        same = (st.now == LOST) == (st.main == LOST) and text(st.now) == text(st.main)
        gap = lambda kind, i, new=not same: Gap(kind, it.layers[i].cid, it.layers[i].line, new)   # noqa: E731
        if self.fits(it):
            for x in it.layers:        # 前の文と後の文が両方ある
                if alive and not st.settled and x.text and x.text != text(st.want) and x.text in have and x.text not in self._claimed(key, it):
                    return gap("両方ある", alive[-1], not (x.text in main and text(st.want) in main))
            return None
        if st.settled:
            # 凍結までに終わった文は、後の小さな直しを止めない。承認した件のちょうど逆（前の文へ戻す）だけを言う
            return gap("戻った", st.want) if st.now != LOST and text(st.now) and alive and st.now < st.want else None
        if st.now == LOST:
            if not alive:              # やめた件だけの文。main で期待する文だった所からは、小さな直しである
                return None if st.main != LOST and text(st.main) == text(st.want) or same else gap("やめたまま", len(it.layers) - 1)
            todo = [i for i in alive if it.layers[i].cid not in self.seen]
            return gap("行方不明", todo[0] if todo and st.main != LOST and st.main < todo[0] else alive[-1])
        at = it.layers[st.now]
        if at.cid and at.cid not in live:          # やめた件の文か、やめた「消す変更」のとおりに無くなった形
            if text(st.now) and not same:
                return gap("やめた文", st.now)
            if text(st.now) or alive or not self._restored(it):
                return gap("やめたまま", st.now) if st.now > st.want else None if same else gap("行方不明", st.want)
            return None if same or not alive else gap("行方不明", alive[-1])
        if not same and st.main != LOST and st.now < st.main:
            if text(st.now) is None and not text(st.main):
                return None
            return gap("戻った", st.main if it.layers[st.main].cid in live else st.want)
        return None

    def _claimed(self, key: tuple[str, str], it: Item) -> set[str]:
        """ほかの Item が使っている文。"""
        return {o.layers[self.states[o].now].text for o in self.replay.slots[key] if o is not it and self.states[o].now != LOST}

    def _held(self, items: list[Item], have: list[str], only: set[str] | None = None) -> int:
        """前の時点の欄の文 have のうち、Item の分の数。文が見つからない Item は、元の文が小さな直しの前の形で入っていたとみて数える。"""
        was = place(items, have, self.replay.live, self.seen, only=only)
        return sum(1 for it in items if (it.layers[0].text if was[it] == LOST else it.layers[was[it]].text))

    def _uneven(self, key: tuple[str, str], items: list[Item]) -> Gap | None:
        """反映を待つ件がある欄で、承認した変更に無い文を、足すか消している。字句の小さな直しは、消えた文と増えた文が同じ数になる。"""
        text = lambda it, i: None if i == LOST else it.layers[i].text   # noqa: E731
        want = {it: it.top(self.replay.live) for it in items}      # 後の版に入れる件も、反映するなら承認したとおりに
        done = [it for it in items if self.states[it].settled]
        items = [it for it in items if it not in done]
        wait = [it for it in items if text(it, (st := self.states[it]).main) != text(it, want[it])
                and (st.main != LOST or any(x.cid in self.replay.live for x in it.layers))]
        if not wait or key[1] == "attributes":          # データの項目は、設計でほかの項目も一緒に足す
            return None
        then = next((src for src in (self.main, self.base) if key[0] in src.recs), None)      # 機能ごと戻す依頼は、消す前の出発点と比べる
        made = any(key[0] in ids.values() for ids in self.replay.ids.values())      # 新しい機能は、何も無い所から作る
        if then is None and not made or key[0] not in self.now.recs:
            return None
        then = then or self.base
        delta = len(set(map(_flat, self.now.at(*key)))) - len({text(it, self.states[it].now) for it in items} - {None})
        # 終わった文は、小さな直しで別の文に替わるか消えてよい。その数までは、減ってもよい
        spare = sum(1 for it in done if text(it, self.states[it].main) and text(it, self.states[it].main) != text(it, self.states[it].now))
        delta -= len(set(map(_flat, then.at(*key)))) - (len({text(it, self.states[it].main) for it in items} - {None}) if then is self.main else self._held(items, [_flat(x) for x in then.at(*key)], self.sealed))
        top = wait[0].layers[want[wait[0]]]
        last = top if top.cid else next(x for x in reversed(wait[0].layers) if x.cid)
        return Gap("数が違う", last.cid, last.line, True) if not -spare <= delta <= 0 else None

    # ---- 効かない件の文が、先に入っていないか
    def unasked(self, cid: str, doc) -> list[tuple[int, str, bool]]:
        """効かない件（承認の前・却下・やめた）の変更が、原本に入っている所 [(変更の番号, 種類, この枝が入れたか)]。
        種類は「入った」・「同じ直し」（効いている件が、同じ文を入れた）・「前からある」（起票の前からある文を足そうとしている）。"""
        out, live = [], self.replay.live
        for i, c, a, b in lines_of(doc):
            key = self.replay.key(cid, c)
            now, main, base = ([_flat(x) for x in src.at(*key)] for src in (self.now, self.main, self.base))
            then = lambda: [_flat(x) for x in self.before(cid, sorted(self.main.recs.get(key[0], {}) | self.base.recs.get(key[0], {}))).at(*key)]   # noqa: B023,E731
            ours = [it for it in self.replay.slots.get(key, ()) if any(x.cid in live for x in it.layers)]
            # これから直す文か消す文。やめた件だけの Item も、期待する文が無ければ、消すのが正しい
            waits = [it for it in self.replay.slots.get(key, ()) if not self.states[it].settled and (it in ours or not it.layers[self.states[it].want].text)]
            if b:
                if b not in now:
                    continue
                if b in self.replay.wanted(key) and any(b in it.texts() for it in ours):
                    out.append((i, "同じ直し", b not in main))
                elif any(b in it.texts() for it in ours if not self.states[it].settled):
                    continue                 # 効いている件が、これから直すか消す文
                elif b not in main:
                    out.append((i, "入った", True))
                elif cid not in self.replay.docs:          # やめた件の文が残っている所は、gaps が言う
                    out.append((i, "前からある" if b in then() else "入った", False))
            elif a not in now and not self._gone(key[0]) and a in main + base and not any(a in it.texts() for it in waits):
                new = self._fewer(key, main, now)
                if new or cid not in self.replay.docs and a in base and self._fewer(key, base, now, self.sealed) and a in then():
                    out.append((i, "入った", new))
        return out

    def _fewer(self, key: tuple[str, str], then: list[str], now: list[str], only: set[str] | None = None) -> bool:
        """効いている件の分を除いて、欄の文の数が減ったか（字句の直しでは減らない）。"""
        live = self.replay.live
        items = [it for it in self.replay.slots.get(key, ()) if not self.states[it].settled and (
            any(x.cid in live for x in it.layers) or not it.layers[self.states[it].want].text)]
        return len(now) - self._shown(items) < len(then) - self._held(items, then, only)

    # ---- 起票の後に、本当に入ったか
    def _log(self, span: str, *paths: str) -> list[str]:
        return impact.git(self.root, "log", "--first-parent", "--diff-merges=first-parent", "--format=%H", span, "--", *(f"./{x}" for x in paths)).stdout.split()

    def _raised(self, cid: str) -> str | None:
        """起票する前の main の commit。起票がまだ main に無ければ空、履歴が足りなければ None。"""
        raised = self._log(self.fork, REC.path_of(cid)) if self.fork else []
        if not raised:
            return ""
        first = impact.git(self.root, "rev-parse", "-q", "--verify", f"{raised[-1]}~1^{{commit}}").stdout.strip()
        return first or (None if self.shallow else raised[-1])

    def before(self, cid: str, rels) -> Source:
        """起票する前の原本。起票がまだ main に無ければ main、履歴から決まらなければ出発点の原本。"""
        ref = self._raised(cid)
        return Source(self.root, ref, rels) if ref else self.main if ref == "" else self.base

    def faded(self) -> list[tuple[str, int, str, list[str]]]:
        """前の凍結の版にあった、承認した文が、今の原本に無い所 [(番号, 変更の番号, その文, 欄に新しく入った文)]。字句の直しかどうかは、見る側が決める。"""
        out = []
        for key, items in self.replay.slots.items():
            now, base = ([_flat(x) for x in src.at(*key)] for src in (self.now, self.base))
            for it in items if not self._gone(key[0]) else ():
                st, top = self.states[it], it.layers[self.states[it].want]
                if st.settled and (st.now == LOST or not it.layers[st.now].text) and top.text not in now and top.cid in self.replay.live and top.line > 0 and top.text in base:
                    out.append((top.cid, top.line, top.text, [x for x in now if x not in base]))
        return out

    def entered(self, cid: str) -> list[int] | None:
        """起票の後の履歴（main の最初の親と、この枝の変更）で、その文が変わったことを確かめられない変更の番号。履歴が足りなければ None。
        承認は記録が別に見るので、ここは起票から数える。承認の記録と原本の直しが 1 つの依頼で入ると、どちらが先かは履歴に残らないためである。"""
        lines = [(i, c) for i, c, *_ in lines_of(self.replay.docs[cid])]
        rels = sorted({rel for _, c in lines for src in (self.now, self.main, self.base) for rid in [self.replay.id_of(cid, c)]
                       for rel in [src.file_of(rid, s(c.get("field"))), *src.recs.get(rid, {})] if rel}
                      | {rel for src in (self.now, self.main) for rel in src.snap if pathlib.PurePosixPath(rel).name == FR_NAME})
        trees = [self.main]
        first = self._raised(cid)
        if first is None:
            return None
        if first:
            trees = [Source(self.root, x, rels) for x in [first, *reversed(self._log(f"{first}..{self.fork}", *rels))]]
        trees.append(self.now)
        since = {cid: 0}                     # 件の起票の後に当たる、履歴の並びの始まり
        for i, _ in lines:
            for x in self.replay.where[cid, i].layers:
                if x.cid and x.cid not in since:
                    at = self._raised(x.cid)
                    since[x.cid] = max(0, len(trees) - 2 - (len(self._log(f"{at}..{self.fork}", *rels)) if at else 0))
        return [i for i, c in lines if not self._moved(cid, i, self.replay.key(cid, c), trees, since) and not self._taken_over(cid, i)]

    def _taken_over(self, cid: str, line: int) -> bool:
        """この件がやめた件と同じ文を足し、その文が、やめた件の起票の後に入っていたか（やめて起こし直す件。入れ直さなくてよい）。"""
        it = self.replay.where[cid, line]
        at, stop = self.replay_layer(it, cid, line), set(map(s, _list(self.replay.docs[cid].get("withdraws"))))
        return any(x.cid in stop and x.text and x.text == it.layers[at].text and x.line not in (self.entered(x.cid) or [])
                   and self.entered(x.cid) is not None for x in it.layers[1:at])

    def _moved(self, cid: str, line: int, key: tuple[str, str], trees: list[Source], since: dict[str, int]) -> bool:
        """変更 1 行の後の文か、その上に重ねた件の後の文（2 件を 1 つの依頼で入れた形）に、それぞれの件の起票の後に変わったか。"""
        it = self.replay.where[cid, line]
        later = it.layers[self.replay_layer(it, cid, line):]
        olds = {x.text for x in it.layers if x.text}
        for n, (a, b) in enumerate(zip(trees, trees[1:])):
            if a.at(key[0], "name") and not b.at(key[0], "name") and self.replay.removes(key[0]):
                return True                       # 承認のとおりに、機能ごと消した
            was, now = ({_flat(x) for x in t.at(*key)} for t in (a, b))
            if any(x.text in now - was if x.text else (was - now) & olds for x in later if n >= since[x.cid]):
                return True
        return False
