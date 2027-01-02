#!/usr/bin/env python3
"""change_file — 追加開発（変更の要求）1 件の中身。原本は docs/00-project/changes/CR-NNN.yaml（1 件 1 ファイル）。

変更管理台帳（changes.yaml。tools/change_log.py）は、件名・理由・費用・日程・承認を持つ。このファイルは、何をどう変えるか
（前と後・残す値・守る原則・受け入れの条件・決めてほしいこと）だけを持つ。影響の一覧は書かず、原本から出す（effects。承認の後は、承認した
時点の原本から出す）。承認の記録の扱い（main が正・指紋・判断の導き方）は tools/change_record.py。
打つ口は change_log.py にまとめる（draft --cr・show・approve・reviewed・check）。

前と後の形（changes の 1 行）
  at      番号（FN-010 など）。新しい機能は「新規」と書き、name に名前を書く（番号は、承認の時に道具が割り当てて台帳の new_ids に書く）
  field   欄（rules・exceptions など、その番号の行の項目）
  before  前の文の写し（足すときは書かない）    after  後の文（消すときは書かない）
決まりには番号を振らず、機能の番号・欄・前の文の全文で指す。前の文が原本で変わっていれば、合わないので必ず気づく。

守る原則を変える・足す・やめるときも、同じ番号の field: principles に前と後の文を書く。

検査（spec_check が呼ぶ。台帳か変更のファイルがある案件だけ）
  CH9   台帳と変更のファイルの片方だけ・名前が違うので読まないファイル
  CH10  指す先（番号・欄・原則・値）が無い・前の文が原本に無い・原則の前と後が無い・読めない
        （CH10.書きかけ は後の文がまだ空、CH10.受け入れ は受け入れの条件が空、CH10.重なり は同じ文を別の件も直すか、同じ後の文に寄せる、CH10.社内の語 は客先に出る欄の語）
  CH11  承認の記録が main に無いのに、後の文か残す項目が原本に入っている（CH11.似た文 は、よく似た文が要件に入っているか、後の文がシナリオや設計に
        先に出ている所の知らせ。コードと、シナリオ・設計での言い換えは見ない）
  CH12  承認したのに、後の文か残す項目が原本に無い・影響の確かめの記録が無い（設計の凍結とフェーズの締めで見る）・反映した版に書いた版の原本に
        無い・反映した後に前の文へ戻っている（CH12.後の版 は台帳の「入れる版」が先の件、CH12.残り は前の文の値が残る所、
        CH12.凍結の後 は、承認した文が凍結の後に消えたか別の文になった所の知らせ）
  CH13  main にある承認の記録・承認した中身を変えた（CH13.記録 は、承認とみなさない手書きの承認などの知らせ）
  CH14  最新の設計の凍結の版から、承認した変更に無い原則が変わっている（中身のファイルを使う案件だけ。通常は知らせ、凍結では止める）
"""
from __future__ import annotations

import collections
import datetime as dt
import difflib
import json
import os
import pathlib
import re
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import change_log as CL  # noqa: E402
import change_record as REC  # noqa: E402
import customer_words  # noqa: E402
import id_shapes  # noqa: E402
import impact  # noqa: E402
import master_values as MV  # noqa: E402
import source_yaml as yaml  # noqa: E402
from change_record import FOLDER, SIDES, files, path_of  # noqa: E402,F401
from change_replay import FR_NAME, KEPT, NEW, Gap, Source, View, _dicts, _flat, _list, keeps_of, lines_of, new_names, number_of, numbers, rows_of, texts  # noqa: E402,F401
from intake import set_fields  # noqa: E402

KEYS = ("id", "base", "changes", "master_values", "principles", "acceptance", "questions", "unchanged", "withdraws")
EFFECTS = ("守る", "変える", "足す", "やめる")
WORDS = {"変える": "前と後の文", "足す": "後の文だけ", "やめる": "前の文だけ"}   # 原則を動かすときに、変更の行に要る物
BEFORE, AFTER, BOTH, NEITHER, MANY = "前", "後", "両方ある", "どちらも無い", "前が 2 つ以上"
KINDS = (("SC", "画面"), ("RP", "帳票"), ("IF", "外部との連携"), ("BT", "決まった時刻の処理"))
DOCS = {kind: id_shapes.KIND_DOCS[k][-1:] for k, kind in KINDS} | {"データ": ("DOC-D17",)}   # 影響する所の種類 → 一覧が載る設計の成果物
NOTES = {
    "changes": "前と後。at = 番号（新しい機能は「新規」と name）、field = 欄、before = 前の文の写し（足すときは書かない）、after = 後の文（消すときは書かない）",
    "master_values": "残す値と、今のマスタから出す値（あるときだけ）。{at: 残す先のデータ, fk: マスタの名前, keep か live: [項目], into: [残す先の項目の名前。keep と同じ順に 1 つずつ。まだ無い名前にする], when: 時点, reason: 理由}",
    "principles": "守る原則との関わり。{at: 機能, number: 原則の番号, effect: 守る・変える・足す・やめる, how: 守り方}",
    "acceptance": "受け入れの条件。{for: [機能], given: 前提, when: すること, then: 確かめる結果}",
    "questions": "決めてほしいこと。{ask: 決めること, propose: 開発側の案, stops: これで決まるもの, answer: 決まったこと（承認の前に全部書く）}",
    "unchanged": "影響の一覧に出るが、変えない所。{at: [画面などの番号], reason: 理由}",
    "withdraws": "承認の後にやめる変更の番号の並び（あるときだけ）。もう原本に入っている物は、前と後を逆にした変更も書く",
}
s, _items = CL._s, CL._items


# ---------------------------------------------------------------- 前と後の当て方（人に見せる「今の原本」と、承認の前の案の確かめに使う）
def state(change: dict, now: list[str]) -> str:
    """変更 1 行が、欄の文の並び now に入っているか。"""
    have = [_flat(x) for x in now]
    old, new = _flat(change.get("before")), _flat(change.get("after"))
    if old and old == new:          # 何も変えない変更。承認は断る（_target_errors）が、もう承認した件は止め続けない
        return AFTER if old in have else NEITHER
    n, m = have.count(old) if old else 0, have.count(new) if new else 0
    if not old:
        return AFTER if m else BEFORE
    if not new:
        return BEFORE if n == 1 else MANY if n else AFTER
    if n and m:
        return BOTH
    return MANY if n > 1 else BEFORE if n else AFTER if m else NEITHER


# ---------------------------------------------------------------- 読む
def load(root: pathlib.Path, cid: str) -> dict:
    doc = files(root).get(cid)
    if not isinstance(doc, dict):
        raise ValueError(f"{path_of(cid)} が" + (f"読めない: {doc}" if doc else "無い（change_log.py draft --cr で雛形を作る）"))
    return doc


def _resolves(root: pathlib.Path, ref: str) -> bool:
    return bool(ref) and impact.git(root, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}").returncode == 0


def source_of(root: pathlib.Path, row: dict, now: Source | None = None) -> Source:
    """発注元に見せる影響を出す原本。承認の後は、承認した時点の版（反映しても、承認した一覧が変わらない）。前は今の原本。"""
    ref = s(row.get("approved_commit"))
    return Source(root, ref) if REC.signed(row) and _resolves(root, ref) else now or Source(root)


VERSION = re.compile(r"spec/v([1-9][0-9]*)|設計の第 ([1-9][0-9]*) 版")
HOW = "spec/v3 の形（凍結の版の名前）だけで書く"


def version_of(text) -> int | None:
    """台帳の「反映した版」「入れる版」が指す、設計の凍結の版の番号。全体が spec/v3 の形（か、客先に出すときの 設計の第 3 版）の字だけを読む。
    ほかの字は、どの判定でも、版が無い物とする（check が書き方を言って止める）。"""
    m = VERSION.fullmatch(s(text))
    return int(m.group(1) or m.group(2)) if m else None


def _ref(root: pathlib.Path, text) -> str | None:
    ref = f"spec/v{version_of(text)}"
    return ref if version_of(text) and _resolves(root, f"refs/tags/{ref}") else None


def last_version(root: pathlib.Path, stage: str = "spec") -> int:
    """最新の設計（stage が req なら要件）の凍結の版の番号（無ければ 0）。"""
    return max((int(x) for t in impact.git(root, "tag", "-l", f"{stage}/v*").stdout.split() if (x := t.partition("/v")[2]).isdigit()), default=0)


def last_tag(root: pathlib.Path) -> str:
    """変更の基準にする版のタグ。設計の凍結の版、無ければ要件の版。どちらも無ければ空。"""
    return next((f"{stage}/v{n}" for stage in ("spec", "req") if (n := last_version(root, stage))), "")


def _later(root: pathlib.Path, row: dict, gate_name: str | None) -> bool:
    """台帳の「入れる版」が、今凍結する版より先か。"""
    v = version_of(row.get("target_version"))
    return v is not None and v > (version_of(gate_name) or last_version(root) + 1)


def _defer(root: pathlib.Path, book: dict[str, REC.Case], view: View, gate_name: str | None = None, but: str = "") -> set[str]:
    """今凍結する版より後の版に入れる件を、当て直しから除き、反映を待つ件を返す。but は、除かずに見る件（確かめの記録を書く件）。"""
    view.defer({c for c in view.replay.live if c != but and _later(root, book[c].row or {}, gate_name)})
    return view.waits


# ---------------------------------------------------------------- 検査
def _target_errors(doc: dict, src: Source, view: View | None = None) -> list[str]:
    """CH10 のうち、形と指す先の誤り。承認の前の件だけを見る（承認した中身は動かない）。view を渡せば、反映を待つ件の後の文も、今の文とみなす。"""
    out = [f"決めていない項目 {k} がある（書けるのは {'・'.join(KEYS)}。費用・日程・承認は台帳に書く）" for k in doc if k not in KEYS]
    for k in KEYS[2:-1]:
        v = doc.get(k)
        if v not in (None, "") and (not isinstance(v, list) or len(_dicts(v)) != len(v)):
            out.append(f"{k} の書き方が違い、読めない。1 件ずつ、項目の組の並びで書く")
    there = lambda i: s(i) == NEW or s(i) in src.recs   # noqa: E731
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        rid, field, head = s(c.get("at")), s(c.get("field")), f"変更 {i} "
        if not there(rid):
            out.append(f"{head}が指す {rid or '番号'} が原本に無い")
        elif rid == NEW and not s(c.get("name")):
            out.append(f"{head}の新しい機能に名前（name）が無い")
        elif rid == NEW and s(c.get("before")):
            out.append(f"{head}は新しい機能なのに、前の文（before）がある。もうある機能を直すなら、名前でなく番号で指す（at に FN-010 の形で書く）")
        elif not any(field in keys for rel, keys in src.fields.items()
                     if (pathlib.PurePosixPath(rel).name == FR_NAME if rid == NEW else rel in src.recs[rid])):
            out.append(f"{head}の欄 {field or '（空）'} が {rid} の原本に無い")
        elif "before" not in c and "after" not in c:
            out.append(f"{head}に、前も後も無い")
        twin = next((j for j, o in enumerate(_dicts(doc.get("changes"))[:i - 1], 1) if _clash(o, c)), None)
        if twin:
            out.append(f"変更 {twin} と{head}が、同じ前の文を別の文に変える。1 つにまとめる")
    for i, m in enumerate(_dicts(doc.get("master_values")), 1):
        head, masters = f"値 {i} ", [x for x in s(m.get("fk")).split("・") if x]
        if s(m.get("at")) not in src.recs:
            out.append(f"{head}の残す先 {s(m.get('at')) or '（空）'} が原本に無い")
            continue
        if bool(_list(m.get("keep"))) == bool(_list(m.get("live"))):
            out.append(f"{head}は、keep（残す）か live（今の値を出す）のどちらか 1 つに項目を書く")
        if not masters:
            out.append(f"{head}に、マスタ（fk）の名前が無い")
        have = {}
        for name in masters:
            e = src.entity(name)
            if e is None:
                out.append(f"{head}のマスタ「{name}」が原本に無い")
            else:
                have[name] = {s(a.get("name")) for a in _dicts(e.get("attributes"))}
        for v in map(s, _list(m.get("keep")) + _list(m.get("live"))):
            if have and not any(v in attrs or v.startswith(f"{n}の") and v[len(n) + 1:] in attrs for n, attrs in have.items()):
                out.append(f"{head}の項目「{v}」が「{'・'.join(have)}」に無い")
    out += _nameless(doc, src)
    out += [f"{x}の後の文が、同じ欄の同じ文になる。原本に同じ文は 1 つしか残らず、片方が反映にならない。{'残す先の項目の名前（into）を分ける' if kept else '片方を「消す」変更にするか、文を分ける'}"
            for x, kept in _twins(doc, src)]
    out += _principle_errors(doc, src, view)
    for i, a in enumerate(_dicts(doc.get("acceptance")), 1):
        out += [f"条件 {i} が指す {s(x)} が原本に無い" for x in _list(a.get("for")) if not there(x)]
    for u in _dicts(doc.get("unchanged")):
        out += [f"変えない所が指す {s(x)} が原本に無い" for x in _list(u.get("at")) if not there(x)]
    return out


def _unlinked(doc: dict, src: Source, peers: list[dict]) -> list[str]:
    """残す先のデータが、そのマスタを指していない（外部キーとマスタの番号を、ほかのデータを通してたどっても着かない）残す値。
    指す項目は後から足せるので、起票では知らせるだけにする。この件か別の件（peers）が、そのデータにマスタを指す項目を足すなら見ない。主キーの書かれていないマスタは、指しているかを判定できないので見ない。"""
    adds = [(s(c.get("at")), s(c.get("after"))) for d in (doc, *peers) for c in _dicts(d.get("changes")) if s(c.get("field")) == "attributes"]
    ents = {i: row for i, fs in src.recs.items() if i.startswith("EN-") for row in fs.values() if isinstance(row.get("attributes"), list)}
    ids, out = {s(e.get("name")): i for i, e in ents.items()}, []
    for i, m in enumerate(_dicts(doc.get("master_values")), 1):
        at = s(m.get("at"))
        keys = {n: [a for a in _dicts(ents[ids[n]].get("attributes")) if a.get("pk")] for n in s(m.get("fk")).split("・") if n in ids}
        grows = lambda n: any(i == at and any(w and w in t for w in (n, *(s(a.get(k)) for a in keys[n] for k in ("name", "column")))) for i, t in adds)   # noqa: B023,E731
        if _list(m.get("keep")) and at in ents:
            out += [f"値 {i} の残す先「{src.name(at)}」は、マスタ「{n}」を指していない（外部キーをたどっても着かない）"
                    for n in keys if keys[n] and not grows(n) and not MV.reaches(ents, at, ids[n])]
    return out


def _cut_values(root: pathlib.Path, cid: str) -> list[str]:
    """変更の中身のファイルで、引用符の無い値が読点で切れた所（spec_check の Y5 と同じ見方）。切れた文は、承認の後は直せない。"""
    import spec_check
    p = root / path_of(cid)
    return [f"{c.line} 行: {c.key or '値'}が「{c.head}」で切れている（書いた字は「{c.value}」）。読点のある値は、全体を引用符で囲む"
            for c in (spec_check.flow_cuts(p.read_text(encoding="utf-8-sig", errors="replace")) if p.exists() else [])]


def _nameless(doc: dict, src: Source) -> list[str]:
    """残す先の項目の名前（into）が無い、残す項目。候補の名前も言う。"""
    sizes = [(len(_list(m.get("into"))), len(_list(m.get("keep")))) for m in _dicts(doc.get("master_values")) if _list(m.get("keep"))]
    out = [f"残す先の項目の名前（into）が {n} 個で、残す項目（keep）の {k} 個と合わない。名前に読点があるなら、引用符で囲む" for n, k in sizes if n and n != k]
    for at, v, masters, name in keeps_of(doc):
        if not name:
            short = next((v[len(n) + 1:] for n in masters if v.startswith(f"{n}の")), v)
            have = {_flat(x) for x in src.at(at, "attributes")}
            maybe = [x for x in dict.fromkeys((short, f"{masters[0]}の{short}" if masters else short, f"確定時の{short}")) if x not in have]
            out.append(f"残す項目「{v}」に、残す先（{src.name(at)}）の項目の名前（into）が無い。keep と同じ順に 1 つずつ書く（候補: {'・'.join(maybe)}）")
    return out


def _twins(doc: dict, src: Source) -> list[tuple[str, bool]]:
    """1 件の中で、同じ欄の別々の文を、同じ後の文にする 2 行 [(呼び方, 残す項目か)]。"""
    rows = [(i, c, (s(c.get("at")), s(c.get("name")), s(c.get("field")), b), a) for i, c, a, b in lines_of(doc) if i > 0 and b]
    return [(f"{_what(x[0], x[1], src)}と{_what(y[0], y[1], src)}", x[0] > KEPT) for n, x in enumerate(rows) for y in rows[n + 1:]
            if x[2] == y[2] and (x[3] != y[3] or not x[3])]


def _principle_errors(doc: dict, src: Source, view: View | None) -> list[str]:
    """CH10 のうち、守る原則の誤り。原則を動かす行（変える・足す・やめる）と、field: principles の前と後の行が 1 対 1 で合うか。"""
    out: list[str] = []
    left = [c for c in _dicts(doc.get("changes")) if s(c.get("field")) == "principles"]
    for p in _dicts(doc.get("principles")):
        rid, effect, no = "" if s(p.get("at")) == NEW else s(p.get("at")), s(p.get("effect")), s(p.get("number"))
        label = f"原則 {no} "
        if effect not in EFFECTS:
            out.append(f"{label}の effect が「{effect}」（{'・'.join(EFFECTS)} のどれか）")
            continue
        if rid and rid not in src.recs:
            out.append(f"{label}が指す {rid} が原本に無い")
            continue
        now = {s(x.get("number")): _flat(x.get("text")) for row in src.recs.get(rid, {}).values()
               for x in _dicts(row.get("principles_retired")) + _dicts(row.get("principles"))}
        wait = view.replay.wanted((rid, "principles"), map(s, _list(doc.get("withdraws")))) if view else set()
        hit = next((c for c in left if (s(c.get("at")), s(c.get("name"))) == (s(p.get("at")), s(p.get("name"))) and _moves(c) == effect
                    and (effect == "足す" or no not in now or now[no] in (_flat(c.get("before")), _flat(c.get("after"))) or _flat(c.get("before")) in wait)), None)
        if hit:
            left.remove(hit)
        if rid and effect != "足す" and no not in now:
            out.append(f"{rid} に{label}が無い")
        elif effect != "守る" and not hit:
            out.append(f"{rid or s(p.get('name'))} の{label}を「{effect}」なら、同じ番号の field: principles の変更に、その原則の{WORDS[effect]}を書く"
                       f"（draft --at {rid or '番号'}:principles:{'+' if effect == '足す' else no} で写せる）")
    out += [f"{s(c.get('at'))} の原則の文を変える行があるのに、守る原則との関わり（principles）に、その原則を「{_moves(c)}」と書いた行が無い" for c in left]
    return out


def _moves(c: dict) -> str:
    """原則の変更の行が、どの関わりに当たるか。"""
    return "変える" if s(c.get("before")) and "after" in c else "足す" if "after" in c else "やめる"


def _draft_left(doc: dict) -> list[int]:
    """後の文がまだ空の変更の番号。"""
    return [i for i, c in enumerate(_dicts(doc.get("changes")), 1) if "after" in c and not s(c.get("after"))]


# ---------------------------------------------------------------- 同じ文を直す 2 件
def _clash(a: dict, b: dict) -> bool:
    """2 つの変更の行が、片方を反映するともう片方の前の文が無くなる組か: 同じ文を別の文にする・機能の行ごと消す。新しい機能どうしは、別の機能である。"""
    if s(a.get("at")) != s(b.get("at")) or s(a.get("at")) in ("", NEW):
        return False
    gone = [s(c.get("field")) == "name" and "after" not in c for c in (a, b)]
    if any(gone):
        return not all(gone)
    return bool(_flat(a.get("before"))) and (s(a.get("field")), _flat(a.get("before"))) == (s(b.get("field")), _flat(b.get("before"))) and \
        ("after" in a, _flat(a.get("after"))) != ("after" in b, _flat(b.get("after")))


def _rivals(root: pathlib.Path, cid: str, doc: dict, book: dict[str, REC.Case], view: View) -> dict[str, list[int]]:
    """まだ原本に入っていない、同じ文を直すほかの件 {番号: [この件の変更の番号]}。やめた件・却下した件・互いにやめると書いた件は除く。"""
    def waits(c: str, k: REC.Case, i: int, row: dict) -> bool:
        return not view.in_place(c, i) if k.settled else state(row, view.now.now(row)) != AFTER

    out: dict[str, list[int]] = {}
    mine = book.get(cid) or REC.Case(cid, None, doc)
    for other, k in book.items():
        if other == cid or not isinstance(k.doc, dict) or k.dropped or k.decision == REC.REJECTED:
            continue
        if cid in map(s, _list(k.doc.get("withdraws"))) or other in map(s, _list(doc.get("withdraws"))):
            continue
        hit = [i for i, c in enumerate(_dicts(doc.get("changes")), 1) if waits(cid, mine, i, c)
               and any(_clash(c, o) and waits(other, k, j, o) for j, o in enumerate(_dicts(k.doc.get("changes")), 1))]
        if hit:
            out[other] = hit
    return out


def _merging(cid: str, doc: dict, book: dict[str, REC.Case], view: View) -> tuple[list[str], list[str]]:
    """ほかの件の後の文と、同じ欄の同じ文に寄せる行 (止める物, 知らせる物)。止めるのは、効いているほかの件が残す項目と、残す先の名前が重なる物。
    互いにやめると書いた件と、もう原本に入った件の文（unasked が言う）は除く。"""
    rows = lambda c, d: [(i, x, view.replay.key(c, x), a, b) for i, x, a, b in lines_of(d) if i > 0 and b]   # noqa: E731
    hard, soft, stop = [], [], set(map(s, _list(doc.get("withdraws"))))
    for other, k in book.items():
        if other == cid or not isinstance(k.doc, dict) or k.dropped or k.decision == REC.REJECTED or other in stop or cid in map(s, _list(k.doc.get("withdraws"))):
            continue
        late = set(view.missing(other)) if k.settled else None
        for i, c, key, a, b in rows(cid, doc):
            for j, _, *y in rows(other, k.doc):
                if [key, b] == [y[0], y[2]] and (a != y[1] or not a):
                    kept = i > KEPT and k.settled
                    if kept or late is None or j in late:
                        (hard if kept else soft).append(f"{_what(i, c, view.now)}と {other} の{'残す項目' if j > KEPT else f'変更 {j}'}")
    return hard, soft


def _undoes(doc: dict, cid: str, view: View) -> list[str]:
    """後の文が、効いている前の件の消した文・直した文と同じなのに、withdraws に番号が無い件。"""
    drop, out = set(map(s, _list(doc.get("withdraws")))), []
    for i, c, _, b in lines_of(doc):
        for other in view.replay.order if b else ():
            if other != cid and other in view.replay.live and other not in drop and any(
                    a == b and view.replay.key(cid, c) == view.replay.key(other, o) for _, o, a, _ in lines_of(view.replay.docs[other])):
                out.append(f"変更 {i} の後の文は、{other} が消したか直した文と同じ")
    return out


# ---------------------------------------------------------------- 似ている文
NEAR = 0.7        # これ以上なら、同じ中身の言い換えとみる（字の並びか、2 字ずつの組の重なり。1 つの機能の中の別々の文は 0.7 に届かない）
MIN_TEXT = 8      # これより短い文（名前や値）は、ほかの欄に同じ物があってもふつうなので比べない


def near(a: str, b: str) -> float:
    """2 つの文の近さ（0〜1）。句読点・空白・全角と半角の違いは見ない。語順の違いは、2 字ずつの組で見る。"""
    a, b = (re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", x)) for x in (a, b))
    pairs = [collections.Counter(x[i:i + 2] for i in range(len(x) - 1)) for x in (a, b)]
    return max(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 2 * sum((pairs[0] & pairs[1]).values()) / max(1, sum(map(len, (a, b))) - 2))


def _alike(text: str, c: dict) -> bool:
    """text が、変更の後の文の言い換えか。前の文のほうに近い物は、前の文の小さな直しとみて数えない。"""
    new, old = _flat(c.get("after")), _flat(c.get("before"))
    return min(len(text), len(new)) >= MIN_TEXT and text != new and near(text, new) >= max(NEAR, near(text, old) if old else 0)


def _fr_texts(src: Source) -> dict[tuple[str, str], list[str]]:
    """要件の機能の行にある文 {(番号, 欄): [文]}。"""
    return {(fid, f): got for fid, fs in src.recs.items() for rel, row in fs.items() if pathlib.PurePosixPath(rel).name == FR_NAME
            for f in row if f != "id" and (got := [_flat(x) for x in texts(row, f)])}


def _fresh(src: Source, olds: list[Source]) -> list[tuple[str, str, str]]:
    """要件の機能の行に新しく入った文 [(番号, 欄, 文)]。前から（olds の全部に）同じ機能にある文は数えない。"""
    was = []
    for old in olds:
        seen: dict[str, set[str]] = {}
        for (fid, _), got in _fr_texts(old).items():
            seen.setdefault(fid, set()).update(got)
        was.append(seen)
    return [(fid, f, x) for (fid, f), got in _fr_texts(src).items() for x in got if len(x) >= MIN_TEXT and was and not all(x in w.get(fid, ()) for w in was)]


def _leaks(doc: dict, src: Source, olds: list[Source], approved: list[dict]) -> list[str]:
    """CH11.似た文: 後の文とよく似た、要件の新しい文と、後の文が先に出ているシナリオ・設計。"""
    granted = {_flat(o.get("after")) for d in approved for o in _dicts(d.get("changes"))}
    fresh, out = [x for x in _fresh(src, olds) if x[2] not in granted], []
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        new = _flat(c.get("after"))
        if len(new) < MIN_TEXT or new in granted:
            continue
        lost = (s(c.get("at")), s(c.get("field"))) if state(c, src.now(c)) == NEITHER else None      # 直す先の欄の言い換えは、CH10 が言う
        out += [f"変更 {i} の後の文に似た文が、{fid}「{src.name(fid)}」の {f} にある（「{x}」）" for fid, f, x in fresh if (fid, f) != lost and _alike(x, c)]
        out += [f"変更 {i} の後の文が、{rel} に出ている" for rel, text in sorted(src.flat().items())
                if new in text and olds and not all(new in old.flat().get(rel, "") for old in olds)]
    return out


def _what(i: int, c: dict, src: Source, rid: str = "") -> str:
    """変更 1 行の呼び方。rid は、その行が指す番号（number_of）。"""
    rid = rid or s(c.get("at"))
    rid, name = (NEW, s(c.get("name"))) if rid.startswith(NEW) else (rid, s(c.get("name")) or src.name(rid))
    if i > KEPT:
        return f"残す項目「{s(c.get('value'))}」（{src.name(rid)}に「{s(c.get('after'))}」の名前で足す）"
    who = f"{rid}{'' if name == rid else f'「{name}」'}"
    return f"変更 {i}（{who}の {s(c.get('field'))}）" if i > 0 else f"新しい機能（{who}）"


def _whats(lines, cid: str, doc: dict, view: View, src: Source | None = None) -> list[str]:
    """まだ原本に入っていない変更の呼び方。機能ごと消す変更では、残っているファイルも言う。"""
    rows, src, out = rows_of(doc), src or view.now, []
    for i in lines:
        rid = view.replay.id_of(cid, rows[i])
        left = sorted(src.recs.get(rid, {})) if s(rows[i].get("field")) == "name" and "after" not in rows[i] else []
        out.append(_what(i, rows[i], src, rid) + (f"（{'・'.join(left)} に残っている）" if left else ""))
    return out


def _elsewhere(cid: str, doc: dict, view: View, olds: list[Source]) -> list[tuple[str, bool]]:
    """後の文が、変更が指す番号とは別の機能の行か、同じ機能の別の欄に、新しく入っている所 [(文, この枝が入れたか)]。前から（olds の全部に）ある文は数えない。"""
    src, out = view.now, []
    new = lambda fid, f, x: x not in map(_flat, view.main.at(fid, f))   # noqa: E731
    fresh = _fresh(src, olds)
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        out += [(f"変更 {i} の後の文が {fid}「{src.name(fid)}」の {f} に入っている", new(fid, f, x)) for fid, f, x in fresh
                if x == _flat(c.get("after")) and f != s(c.get("field")) and x not in view.replay.granted(fid, f)]
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        text, field, rid = _flat(c.get("after")), s(c.get("field")), view.replay.id_of(cid, c)
        for fid, fs in src.recs.items() if text else ():
            for rel in fs:
                has = lambda x: text in map(_flat, texts(x.recs.get(fid, {}).get(rel, {}), field))   # noqa: B023,E731
                if fid != rid and pathlib.PurePosixPath(rel).name == FR_NAME and has(src) and not all(map(has, olds)) and \
                        text not in view.replay.granted(fid, field):
                    out.append((f"変更 {i} の後の文が {fid}「{src.name(fid)}」に入っている", new(fid, field, text)))
    return out


class _Olds:
    """承認の前の原本（main と、変更のファイルを書いた版）。要るときだけ読む。"""

    def __init__(self, root: pathlib.Path):
        self.root, self.ref, self.got = root, REC.main_ref(root), {}

    def _at(self, ref) -> list[Source]:
        if not ref or not _resolves(self.root, ref):
            return []
        if ref not in self.got:
            self.got[ref] = Source(self.root, ref)
        return [self.got[ref]]

    def both(self, doc: dict) -> list[Source]:
        return self._at(self.ref) + self._at(s(doc.get("base")))


def _unasked(cid: str, doc: dict, view: View, olds: _Olds) -> tuple[dict[str, bool], dict[str, str]]:
    """効かない件（承認の前・却下・やめた）の変更のうち、原本に入っている物 {文: この枝が入れたか} と、後の文がもう原本にある物 {文: 種類}。"""
    src, out, old = view.now, {}, {}
    rows = rows_of(doc)
    for i, kind, new in view.unasked(cid, doc):
        what = _what(i, rows[i], src, view.replay.id_of(cid, rows[i]))
        if kind == "入った":
            out[what] = new
        elif kind != "同じ直し" or i < KEPT:        # 残す先の名前の重なりは、_merging が言う
            old[what] = kind
    if any(s(c.get("after")) for c in _dicts(doc.get("changes"))):
        out |= dict(_elsewhere(cid, doc, view, olds.both(doc)))
    return out, old


def _gone(c: dict, cid: str, k: REC.Case, src: Source, rid: str, seen: bool = False) -> str:
    """前の文が原本に無いときの、次の一手。承認の記録がある件は、中身を書き換えられない（CH13）。seen は、確かめの記録があるか。"""
    got = next((x for x in src.at(rid, s(c.get("field"))) if _alike(_flat(x), c)), "")
    if k.settled and got:
        return f"前の文が原本に無く、承認した後の文とは少し違う文が入っている（「{_flat(got)}」）。承認した後の文のとおりに、一字も変えずに直す"
    if k.settled and seen:
        return "承認した後の文が、確かめの記録の後に無くなっている。原本を、承認した後の文に戻す。文を変えるなら、新しい番号で起こして承認を受けてから直す"
    if k.settled:
        return ("前の文が原本に無い。双方の承認の後なので、この件の中身は直せない。原本をいったん元に戻し、この件をやめる変更を新しい番号で起こして"
                f"（中身の withdraws に {cid} を書く）承認を main に入れてから、ほかの変更を反映する")
    if REC.signed(k.row):
        return f"前の文が原本に無い。片方の側の承認の後なので、この件の中身は直せない。「{REC.FLOW}」で却下を記録し、新しい番号で、今の文から起こす"
    if got:
        return f"前の文が原本に無く、承認の前なのに、後の文に似た文が入っている（「{_flat(got)}」）。原本を元に戻す"
    return "前の文が原本に無い。ほかの変更が先に入っていないかを見て、今の文に写し直す"


# ---------------------------------------------------------------- 客先に出る欄の、社内の語
def _shown(doc: dict | None, row: dict) -> str:
    """客先に渡す台帳に出る文のうち、この件で書いた物（1 行ずつ）。前の文は原本の写しなので除く（社内の語を消す変更を断らない）。工数は出ない。"""
    im = {k: v for k, v in CL._impact(row).items() if k not in (*REC.INTERNAL, "requirements", "documents")}
    doc = doc or {}
    drop = {"changes": ("at", "field", "before"), "master_values": ("at", "fk", "into"), "principles": ("at", "number"), "acceptance": ("for",), "unchanged": ("at",), "questions": ()}
    mine = [v for key, skip in drop.items() for x in _dicts(doc.get(key)) for k, v in x.items() if k not in skip]
    return customer_words.values_of([[row.get(k) for k in ("title", "content", "reason", "requested_by", "baseline", "meeting", "source")], im, mine])


def _inside_words(root: pathlib.Path, doc: dict | None, row: dict) -> str:
    """客先に出る欄に社内の語があれば、その文。"""
    hit = customer_words.find(_shown(doc, row), root, changes=True)
    return f"客先に渡す台帳に出る欄に、社内の語がある（{'・'.join(hit)}）。書き直す。業務の言葉なら、docs/00-project/tailoring.yaml の words の allow に足す" if hit else ""


# ---------------------------------------------------------------- 変更の記録なしで変わった原則
def _principle_moves(book: dict[str, REC.Case], view: View) -> list[tuple[str, str]]:
    """最新の設計の凍結の版から、どの変更にも書いていない原則の変化 [(ファイル, 文)]。文で比べる（番号の付け替えと欠番は FA1 が見る）。
    凍結の版に原則がまだ無い機能は、初めて決める所なので見ない。効かない件の中身が入った物と、前の文へ戻した物は、CH11 と CH12 が知らせるので重ねない。"""
    if not view.freeze:
        return []
    src, out = view.now, []
    idle = [(view.replay.key(c, x), a, b) for c, k in book.items() if c not in view.replay.live for _, x, a, b in lines_of(k.doc)]
    for rid, files_ in view.base.recs.items():
        for rel, old in files_.items():
            row = src.recs.get(rid, {}).get(rel)
            if pathlib.PurePosixPath(rel).name != FR_NAME or row is None or not texts(old, "principles"):
                continue
            was, now, key = {_flat(x) for x in texts(old, "principles")}, {_flat(x) for x in texts(row, "principles")}, (rid, "principles")
            items = view.replay.slots.get(key, ())
            live = {x for it in items if any(y.cid in view.replay.live for y in it.layers) for x in it.texts()}
            gone = live | {a for k, a, b in idle if k == key and (b is None or b in now)}
            came = live | {x for it in items for x in it.texts()} | {b for k, _, b in idle if k == key and b}
            bad = [f"「{x}」が無くなっている" for x in sorted(was - now - gone)] + [f"「{x}」が増えている" for x in sorted(now - was - came)]
            if bad:
                out.append((rel, f"{rid}: {view.freeze} の後に、承認した変更に無い原則の変化がある: {'、'.join(bad)}。原則を変えるのは人の承認が要るので、元に戻すか、変更管理台帳に起こして"
                                 f"（`tools/change_log.py draft --cr <番号> --at {rid}:principles:<原則の番号>`）承認を受ける"))
    return out


def _seen(root: pathlib.Path, cid: str, mark: str, ref: str | None = None) -> bool:
    """影響の確かめの記録が、承認した中身の指紋で残っているか。ref を渡せば、その版の記録を見る。"""
    try:
        doc = impact._load(REC.text_at(root, ref, impact.REVIEWS) or "") if ref else impact._ledger(root)
    except ValueError:
        doc = None
    return any(s(x.get("id")) == cid and s(x.get("file")) == mark for x in _dicts((doc or {}).get("changes")))


GAPS = {     # 食い違いの種類 → (記号, 文)
    "両方ある": ("CH10", "の前の文と後の文が、両方とも原本にある。前の文を消す"),
    "数が違う": ("CH10", "と同じ欄で、承認した変更に無い文を足すか消している。この件の反映では、承認した文だけを変える"),
    "戻った": ("CH12", "が、今の原本で前の文か、前の形に戻っている。原本を直すか、戻す変更を新しい番号で起こす"),
}


def _gap_text(g: Gap, k: REC.Case, view: View) -> tuple[str, str]:
    """食い違いの (記号, 文)。"""
    c = rows_of(k.doc)[g.line]
    rid = view.replay.id_of(g.cid, c)
    what = _what(g.line, c, view.now, rid)
    if g.kind == "行方不明":
        return "CH10", f"{what}の{_gone(c, g.cid, k, view.now, rid, g.cid in view.seen)}"
    if g.kind == "やめた文":
        return "CH11", f"{k.dropped} でやめた変更の後の文か残す項目が、原本に入っている: {what}。原本を戻す"
    if g.kind == "やめたまま" and g.line > KEPT:
        return "CH12", f"{k.dropped} でやめた変更が、原本に残っている: {what}。項目を消す"
    if g.kind == "やめたまま":
        return "CH12", f"{k.dropped} でやめた変更が、原本に残っている: {what}。前の文に戻す"
    return GAPS[g.kind][0], what + GAPS[g.kind][1]


def check(root, release: str | None = None, gate_name: str | None = None) -> list[tuple[str, str, str, str]]:
    """[(level, 記号, 場所, 文)]。台帳も変更のファイルも無ければ空。main で記録のある件は、main の中身で見る（tools/change_record.py の book）。
    依頼では、この枝が起こした食い違いだけを止める。main に前からある食い違いは知らせるだけにし、凍結で止める。
    凍結（release）では、警告は知らせるだけに下げる（書きかけの変更が、関係の無い凍結を止めない）。"""
    root = pathlib.Path(root)
    book = REC.book(root)
    out: list[tuple[str, str, str, str]] = []

    def add(level: str, code: str, at: str, cid: str, msg: str) -> None:
        out.append(("info" if release and level == "warn" else level, code, at, f"{cid}: {msg}"))

    docs = {c: k.doc for c, k in book.items() if isinstance(k.doc, dict)}
    view, olds = View(root, book) if docs else None, _Olds(root)
    src = view.now if view else None
    mrows, mdocs = REC.at(root, view.ref) if view and view.ref else ({}, {})
    waits = _defer(root, book, view, gate_name) if view else set()
    gaps = {(g.cid, g.line): g for g in view.gaps()} if view else {}
    given = collections.Counter(i for c, k in book.items() if k.decision != REC.REJECTED and not k.dropped and isinstance(k.doc, dict) for i in numbers(k.row, k.doc).values())
    approved = {c: docs[c] for c, k in book.items() if k.settled and not k.dropped and c in docs}
    hard = lambda new: "error" if new or release else "warn"   # noqa: E731
    for cid, k in book.items():
        row, doc, at = k.row or {}, k.doc, path_of(cid) if k.doc is not None else CL.FILE
        version, ok, off = s(row.get("fixed_version")), k.settled and not k.dropped, k.decision == REC.REJECTED or bool(k.dropped)
        for level, msg in k.problems:
            add(level, "CH13" if level == "error" else "CH13.記録", at, cid, msg)
        if s(row.get("approved_file")) and s(row.get("approved_file")) != REC.fingerprint(doc, row):
            add("error", "CH13", at, cid, "承認の後に、変更の中身か、台帳の費用・日程・契約の扱いが変わっている。元に戻すか、新しい番号で起こして承認を受ける")
            continue
        wrote = lambda key: s((mrows.get(cid) or {}).get(key)) != s(row.get(key))   # noqa: B023,E731  この枝で書いたか
        if s(row.get("target_version")) and version_of(row.get("target_version")) is None:
            add(("error" if wrote("target_version") or release and ok else "warn") if isinstance(doc, dict) else "warn", "CH12.後の版", CL.FILE, cid,
                f"入れる版「{s(row.get('target_version'))}」を読めないので、次の凍結で反映を求める。{HOW}")
        if doc is None:
            if not k.old and not k.settled and not off and not version and _list(CL._impact(row).get("requirements")):
                add("warn", "CH9", at, cid, f"要件が変わる件なのに、変更の中身のファイル（{path_of(cid)}）が無い。"
                                            f"`tools/change_log.py draft --cr {cid} --at <番号>:<欄>` で雛形を作る")
            continue
        if not isinstance(doc, dict):
            add("error", "CH10", at, cid, f"変更の中身を読めない（{doc}）")
            continue
        legit = [d for c, d in approved.items() if c != cid]
        signed, known = bool(REC.signed(row)), mdocs.get(cid) == doc      # known: この枝で書き換えていない中身
        if k.here:
            if s(doc.get("id")) != cid:
                add("warn", "CH9", at, cid, f"ファイルの名前と、中の番号（{s(doc.get('id')) or '空'}）が違う")
            if not row:
                big = any(s(p.get("effect")) in EFFECTS[1:] for p in _dicts(doc.get("principles")))
                add("warn", "CH9", at, cid, "変更管理台帳に行が無い。" + ("守る原則を変えるので、大きさに関わらず台帳に起こして人の承認を受ける" if big else
                                                               "範囲・日程・費用が変わるなら台帳に起こす。変わらないなら、問合せと決定の記録で直してこのファイルを消す"))
        if k.here and not k.settled and not off:
            errors = _target_errors(doc, src, view)
            fixed = [f"やめる変更 {s(x) or '（空）'} が台帳に無い" for x in _list(doc.get("withdraws")) if s(x) not in book or s(x) == cid]
            fixed += _cut_values(root, cid)
            fixed += [f"変更 {i} は、前と後が同じ文である。変わる所を書くか、この行を消す" for i, c in enumerate(_dicts(doc.get("changes")), 1)
                      if _flat(c.get("before")) and _flat(c.get("before")) == _flat(c.get("after"))]
            was = {*_target_errors(doc, view.main, view), *fixed} if errors + fixed and known else set()      # main に前からある誤りは、関係の無い依頼を止めない
            for msg in errors + fixed:
                add("warn" if msg in was else "error", "CH10", at, cid, msg)
            peers = [d for c, d in docs.items() if c != cid and book[c].decision != REC.REJECTED and not book[c].dropped]
            for msg in _unlinked(doc, src, peers):      # 誤りや知らせの後も、下の検査を続ける（承認の無い文が入った CH11 を見落とさない）
                add("warn", "CH10.残す先", at, cid, f"{msg}。残す先（at）を直すか、指す項目を足す変更（field: attributes）を書く")
        if not ok:
            early, old = {}, {}
            for d in (doc, k.draft):
                if d:
                    e, o = _unasked(cid, d, view, olds)
                    early |= {x: new or early.get(x, False) for x, new in e.items()}
                    old |= o
            if early:
                add(hard(any(early.values())), "CH11", at, cid, f"承認の記録が main に無いのに、後の文か残す項目が原本に入っている: {'、'.join(early)}。原本を戻すか、先に承認の記録を main に入れる"
                    if not k.dropped else f"{k.dropped} でやめた変更の後の文か残す項目が、原本に入っている: {'、'.join(early)}。原本を戻す")
            for x, kind in old.items() if not off else ():
                if kind == "同じ直し":
                    add("warn", "CH10.重なり", at, cid, f"{x}と同じ直しを、承認した別の件が入れた。この件の変更から外すか、却下を記録する")
                else:
                    add("warn" if known else "error", "CH10", at, cid, f"{x}の後の文が、起こす前からあり、反映したかを確かめられない。足す所か文（残す項目なら、残す先の項目の名前 into）を見直す")
            if leak := _leaks(doc, src, olds.both(doc)[:1] if off else olds.both(doc), legit):     # やめた件・却下した件は、main に無い文だけを見る
                add("warn", "CH11.似た文", at, cid, f"{'承認の記録が main に無い' if not off else 'やめたか却下した'}変更の文が、少し違う形で先に入っている所がある: "
                                                f"{'、'.join(leak)}。同じ中身なら元に戻し、承認の後に、後の文のとおりに入れる")
        if off or not k.here and not ok:
            continue
        for other, nos in _rivals(root, cid, doc, book, view).items():
            both = ok and book[other].settled
            if both or not signed:
                add("warn", "CH10.重なり", at, cid, f"変更 {'・'.join(map(str, nos))} と同じ文を、{other} も別の文に変える。" + (
                    f"どちらも承認の後なので、片方を反映する前に、もう片方をやめる変更を新しい番号で起こして（中身の withdraws に書く）承認を main に入れる" if both else
                    f"先に承認を受けた件を反映するまで、もう片方は承認を受けられない。1 件にまとめるか、{other} の反映の後に、今の文へ写し直す"))
        taken, both = ([], []) if signed else _merging(cid, doc, book, view)
        if taken:
            add("warn" if known else "error", "CH10", at, cid, f"残す先の項目の名前が重なる: {'、'.join(taken)}。1 つの項目では片方しか残らないので、名前（into）を分ける")
        if both:
            add("warn", "CH10.重なり", at, cid, f"{'、'.join(both)}の後の文が、同じ欄の同じ文になる。原本に同じ文は 1 つしか残らず、片方が反映にならない。"
                                                "片方を「消す」変更にするか、文を分ける")
        if not ok and (undo := _undoes(doc, cid, view)):
            add("warn", "CH10.戻す", at, cid, f"{'、'.join(undo)}。前の件をやめて戻すなら、中身の withdraws にその番号を書く。別の変更として足すなら、このままでよい")
        left = _draft_left(doc)
        lost = [x for x in view.missing(cid) if x not in left] if ok else []
        rows, real = rows_of(doc), _dicts(doc.get("changes")) or _dicts(doc.get("master_values"))
        if ok and version and version_of(version) is None:
            add(hard(wrote("fixed_version")), "CH12", at, cid, f"反映した版「{version}」を読めない。{HOW}。反映したかは、この欄でなく、原本と確かめの記録で見る")
        elif ok and version and ((ref := _ref(root, version)) or not release):      # 凍結していない版を先に書いただけの件は、下の凍結の検査で見る
            then = View(root, book, ref) if ref else view
            if gone := [x for x in _whats(then.missing(cid), cid, doc, view, then.now)]:
                add(hard(wrote("fixed_version")), "CH12", at, cid, f"反映した版（{version}）の原本に、後の文か残す項目が無い: {'、'.join(gone)}。反映した版を書き直すか、次の版で反映する")
            elif ref and real and not _seen(root, cid, s(row.get("approved_file")), ref):
                add(hard(wrote("fixed_version")), "CH12", at, cid, f"反映した版（{version}）に、この件の影響の確かめの記録が無い。確かめの記録を残してから凍結した版を書く")
        if twice := [i for i in numbers(row, doc).values() if given[i] > 1]:
            add(hard(False), "CH12", at, cid, f"新しい機能の番号 {'・'.join(twice)} を、別の件にも割り当てている。後から承認した件をやめ、新しい番号で起こして承認を受け直す")
        if ok and (names := new_names(doc)) and not numbers(row, doc):
            add(hard(False), "CH12", at, cid, f"新しい機能（{'・'.join(names)}）の番号（台帳の new_ids）が無いか読めないので、反映を確かめられない。"
                                              f"この件をやめる変更を新しい番号で起こし、「{REC.FLOW}」で承認を受け直す")
        for name, fid in numbers(row, doc).items() if cid not in view.seen else ():
            have, was = ([_flat(x) for x in x.at(fid, "name")] for x in (src, view.main))
            fit = {_flat(name)} | {x for it in view.replay.slots.get((fid, "name"), ()) for x in it.texts()}
            if have and have[0] not in fit:
                add("error" if have != was or release and ok else "warn", "CH10", at, cid, f"{fid} は、この件の新しい機能「{name}」に割り当てた番号なのに、「{have[0]}」が使っている。"
                                                                                       "別の機能なら、そちらの番号を、使っていない番号に付け替える。この件の機能なら、承認した名前にする")
        if ok and (bare := _nameless(doc, src)):
            add(hard(False), "CH12", at, cid, f"反映を確かめられない: {'、'.join(bare)}。この件をやめる変更を新しい番号で起こし、名前を書いて承認を受け直す")
        if left:
            add("warn", "CH10.書きかけ", at, cid, f"変更 {'・'.join(map(str, left))} の後の文（after）がまだ空")
        elif _dicts(doc.get("changes")) and not _dicts(doc.get("acceptance")) and not signed:
            add("warn", "CH10.受け入れ", at, cid, "受け入れの条件（acceptance）が空。何を確かめたらできたと言えるかを、承認の前に書く")
        if not ok:
            for i, c in ((i, c) for i, c in rows.items() if 0 < i < KEPT):
                st = state(c, src.now(c)) if i not in left else ""
                if st == AFTER and "after" not in c and _what(i, c, src, view.replay.id_of(cid, c)) not in early:
                    st = NEITHER             # もう無い文を消そうとしている
                if st == MANY or st == NEITHER and _flat(c.get("before")) not in view.replay.wanted(view.replay.key(cid, c), map(s, _list(doc.get("withdraws")))):
                    main = state(c, view.main.now(c))
                    was = known and (NEITHER if main == AFTER and "after" not in c else main) == st      # main の側も、もう無い文を同じに読む
                    add("warn" if was else "error", "CH10", at, cid, f"{_what(i, c, src)}の" + (
                        _gone(c, cid, k, src, s(c.get("at"))) if st == NEITHER else "前の文が、同じ欄に 2 つ以上ある。1 つに決まるように直す"))
            continue
        lost = _whats([i for i in lost if (cid, i) not in gaps], cid, doc, view)
        if release == "spec" and cid in waits:
            if lost:
                add("info", "CH12.後の版", at, cid, f"{s(row.get('target_version'))} に入れる変更。今の凍結では、反映を求めない: {'、'.join(lost)}")
            continue            # 原本にもう入っていれば、入れる版に関わらず、下で影響の確かめの記録を求める
        if release == "spec" and lost:
            add("error", "CH12", at, cid, f"承認したのに、原本に反映していない: {'、'.join(lost)}。" + (
                "同じ件のほかの変更は、もう原本に入っている。入れる版が後でも、1 件の一部だけでは凍結できないので、残りも入れる" if _later(root, row, gate_name) else
                f"後の版に入れるなら、台帳の target_version にその版を書く（{HOW}）"))
        elif release == "spec" and real and not _seen(root, cid, s(row.get("approved_file"))) and not any(c == cid for c, _ in gaps):
            add("error", "CH12", at, cid, f"反映した後の影響の確かめの記録が無い。設計・仕様・試験の直しを確かめてから `tools/change_log.py reviewed {cid} --by <担当>` で残す")
        if real and not lost and (rest := leftovers(doc, src)):
            add("info", "CH12.残り", at, cid, "前の文の値か語が、ほかの所に残っている。直し忘れでないかを確かめる: " + " ／ ".join(
                f"「{word}」{len(places)} か所（{'・'.join(x for _, x, _ in places[:12])}{' ほか' if len(places) > 12 else ''}）" for word, places in rest.items()))
    for g in gaps.values():
        code, msg = _gap_text(g, book[g.cid], view)
        add(hard(g.new), code, path_of(g.cid), g.cid, msg)
    for cid, i, text, came in view.faded() if view else ():
        if not any(near(x, text) >= NEAR for x in came):       # 字句の直しは、知らせない
            c = rows_of(docs[cid])[i]
            add("warn", "CH12.凍結の後", path_of(cid), cid, f"{_what(i, c, src, view.replay.id_of(cid, c))}の承認した文が、{view.freeze} の後に、消えたか別の文に替わっている（「{text}」）。"
                                                         "決まりを変えたのなら、新しい番号で起こして承認を受ける")
    for cid, msg in _unclear(root, view).items() if view and release != "req" else ():
        add("error", "CH12", CL.FILE, cid, msg)
    for cid in REC.behind(root, book) if release == "spec" else ():
        add("error", "CH12", CL.FILE, cid, "main で承認された件が、この枝にまだ無い。main を取り込んでから凍結する")
    for name in REC.unread(root):
        add("warn", "CH9", f"{FOLDER}/{name}", name.split(".")[0], f"{name} は読まない。名前を CR-001.yaml の形（小文字の .yaml）にする")
    for cid, k in book.items():
        if k.here and k.row and not k.old and not k.dropped and not REC.signed(k.row) and k.decision != REC.REJECTED and not REC.by_hand(k.row):
            doc = k.doc if isinstance(k.doc, dict) else None
            if msg := _inside_words(root, doc, k.row):
                add("warn", "CH10.社内の語", path_of(cid) if doc else CL.FILE, cid, msg)
    for rel, msg in _principle_moves(book, view) if view else ():
        out.append(("error" if release else "warn", "CH14", rel, msg))
    return out


def _unclear(root: pathlib.Path, view: View) -> dict[str, str]:
    """履歴から決まらない所 {番号: 理由}。通さずに止める。"""
    out = view.replay.unsure(view.done)
    if view.shallow and not view.start:
        out |= {c: "出発点の版が、履歴の足りない写しにあって分からない。git の履歴を全部取ってから回す" for c in view.replay.order[:1] if c not in out}
    return out


def ledger_levels(root, items: list[tuple[str, str, str]], release: str | None = None) -> list[tuple[str, str, str]]:
    """台帳の検査（change_log.check_items）の重さを、件の状態で直す。中身のファイルも承認の指紋も無い前からの件は、書き誤りでも止めない。
    凍結では、承認の前の件と起票の漏れ（CH7）を、知らせるだけにする。"""
    book = REC.book(pathlib.Path(root))
    out = []
    for level, code, msg in items:
        k = book.get(msg.split(":")[0])
        loose = k is not None and k.doc is None and not s((k.row or {}).get("approved_file"))
        if level == "error" and loose:
            level = "warn"
        if level == "warn" and release and (code == "CH7" or k is not None and (loose or not k.settled)):
            level = "info"
        out.append((level, code, msg))
    return out


def unreflected(root) -> tuple[int, list[str]]:
    """(効いている変更の数, 原本が承認したとおりになっていない変更の番号)。変更のファイルが無い案件は (0, [])。入れる版が、凍結した最新の版より先の件は数えない。"""
    root = pathlib.Path(root)
    n = sum(1 for k in REC.book(root).values() if k.settled and not k.dropped and isinstance(k.doc, dict))
    gate = f"spec/v{last_version(root)}" if last_version(root) else None
    return n, sorted({m.split(":")[0] for lv, c, _, m in check(root, "spec", gate) if lv == "error" and c in ("CH10", "CH11", "CH12")})


# ---------------------------------------------------------------- 前の文の値が残る所
UNIT = r"[一-龥々ヶァ-ヴーA-Za-z%％]"
NUM_RE = re.compile(rf"(?<![\d.,A-Za-z-])(\d[\d,]*(?:\.\d+)?)\s*({UNIT}*)")
WORD_RE = re.compile(r"[一-龥々ヶ]{2,}|[ァ-ヴー]{3,}")
PLACES = {"FN": "機能", **dict(KINDS), "EN": "データ", "IT": "結合テスト", "UT": "単体テスト仕様"}
API = "システムどうしの受け渡し（API）"


def old_values(c: dict, words: bool = True) -> dict[str, re.Pattern]:
    """前の文にあって後の文に無い、数（単位つき）と語 {見せる形: 探す形}。消すだけの変更では、語を見ない（どこにもある語が並ぶため）。"""
    old, new = _flat(c.get("before")), _flat(c.get("after"))
    have = set(NUM_RE.findall(new))
    out = {}
    for n, u in NUM_RE.findall(old):
        if (n, u) in have:
            continue
        bare = n.replace(",", "")
        limit = rf"\b(?:max|min|limit)\w*\W{{1,4}}{re.escape(bare)}(?![\d.])" if len(bare) > 1 else ""
        unit = rf"(?<![\d.,]){re.escape(n)}\s*{re.escape(u)}" if u else ""
        if u or limit:
            out[f"{n} {u}".strip()] = re.compile("|".join(x for x in (unit, limit) if x))
    if words and new:
        out |= {w: re.compile(re.escape(w)) for w in WORD_RE.findall(old) if w not in new}
    return out


def leftovers(doc: dict, src: Source, words: bool = True) -> dict[str, list[tuple[str, str, str]]]:
    """前の文の値が残る所 {値: [(種類, 番号かファイル, 名前)]}。要件・設計・仕様・試験の原本から探す（台帳・決定・問合せの記録は見ない）。"""
    out: dict[str, list[tuple[str, str, str]]] = {}
    seen = {rel for fs in src.recs.values() for rel in fs}
    rows = [(PLACES.get(i.split("-")[0], "ほかの文書"), i, src.name(i), json.dumps(row, ensure_ascii=False, default=str))
            for i, fs in sorted(src.recs.items()) for rel, row in fs.items() if not rel.startswith("docs/00-project/")]
    rows += [("受け入れのシナリオ" if rel.endswith(".feature") else API if "openapi" in rel else "ほかの文書", rel, rel, text)
             for rel, text in sorted(src.snap.items()) if rel not in seen and not rel.startswith("docs/00-project/")]
    for c in _dicts(doc.get("changes")):
        for word, pattern in old_values(c, words).items():
            hit = [(kind, i, name) for kind, i, name, text in rows if pattern.search(text)]
            if hit:
                out[word] = list(dict.fromkeys(hit))
    return out


# ---------------------------------------------------------------- 雛形
def _entries(src: Source, spec: str) -> list[dict]:
    """「FN-001:rules」「FN-001:rules:2」（2 つ目の文だけ）「FN-001:rules:+」（文を足す）「新規:名前[:欄]」を、変更の行にする。"""
    at, _, rest = spec.partition(":")
    if at == NEW:
        name, _, field = rest.partition(":")
        if not name:
            raise ValueError("新しい機能は「新規:名前」と書く")
        return [{"at": NEW, "name": name, "field": field or "rules", "after": ""}]
    field, _, no = rest.partition(":")
    if at not in src.recs:
        raise ValueError(f"{at} が原本に無い")
    if src.file_of(at, field) is None:
        raise ValueError(f"{at} に欄 {field or '（空）'} が無い（「番号:欄」と書く。例 FN-001:rules）")
    now = src.now({"at": at, "field": field})
    if no == "+" or not now and not no:
        return [{"at": at, "field": field, "after": ""}]
    if no and not (no.isdigit() and 1 <= int(no) <= len(now)):
        raise ValueError(f"{at} の {field} に {no} 番目の文は無い（{len(now)} 件）")
    return [{"at": at, "field": field, "before": t, "after": ""} for t in (now if not no else [now[int(no) - 1]])]


def _touched(changes: list[dict], src: Source) -> list[dict]:
    """原則の文を変える行に合わせた、守る原則との関わりの行（守り方は空で書き出す）。"""
    out, added = [], {}
    for c in (c for c in changes if c["field"] == "principles"):
        rows = [x for row in src.recs.get(c["at"], {}).values() for x in _dicts(row.get("principles")) + _dicts(row.get("principles_retired"))]
        if "before" in c:
            no = next((x.get("number") for x in rows if _flat(x.get("text")) == _flat(c["before"])), "")
        else:
            no = added[c["at"]] = added.get(c["at"], max((int(s(x.get("number"))) for x in rows if s(x.get("number")).isdigit()), default=0)) + 1
        out.append({"at": c["at"], **({"name": c["name"]} if "name" in c else {}), "number": no, "effect": _moves(c), "how": ""})
    return out


def draft(root, cid: str, specs: list[str]) -> pathlib.Path:
    """変更のファイルの雛形を作る。前の文は今の原本から写し、後の文は空にする。番号の指定が無ければ、台帳の「影響する要件」の決まりと例外を写す。"""
    root = pathlib.Path(root)
    row = next((r for r in CL.load(root) if s(r.get("id")) == cid), None)
    if row is None:
        raise ValueError(f"変更管理台帳に {cid} が無い。先に台帳に起こす（`tools/change_log.py add --title 件名 --by 依頼元 --content 中身 --reason 理由 --kind {'か'.join(CL.KINDS)}`）")
    p = root / path_of(cid)
    if p.exists():
        raise ValueError(f"{path_of(cid)} はもうある（上書きしない）")
    src = Source(root)
    specs = specs or [f"{i}:{f}" for i in _list(CL._impact(row).get("requirements")) for f in ("rules", "exceptions")
                      if src.now({"at": s(i), "field": f})]
    if not specs:
        raise ValueError("どこを変えるかを --at で書く（例 --at FN-001:rules --at 新規:定期の注文）")
    doc = {"id": cid, "base": last_tag(root) or impact.git(root, "rev-parse", "--short", "HEAD").stdout.strip(),
           "changes": [e for spec in specs for e in _entries(src, spec)], **{k: [] for k in KEYS[3:]}}
    doc["principles"] = _touched(doc["changes"], src)
    lines = [f"# {cid} の変更の中身。件名・理由・基準の版・費用・日程・承認は台帳（{CL.FILE}）にだけ書く。影響の一覧は道具が毎回出すので書かない"]
    for k in KEYS:
        if k in NOTES:
            lines.append(f"# {NOTES[k]}")
        lines.append(CL._dump({k: doc[k]}).rstrip("\n") + ("   # 基準にした版（凍結の版のタグ）" if k == "base" else ""))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


# ---------------------------------------------------------------- 承認の記録（GitHub の画面で人が起動する workflow から）
def _starter() -> str:
    """workflow「変更の承認」を起動した人の GitHub の名前。その場所でなければ断る。"""
    env = os.environ.get
    if (env("GITHUB_ACTIONS"), env("GITHUB_EVENT_NAME"), env("GITHUB_WORKFLOW")) != ("true", "workflow_dispatch", REC.FLOW):
        raise ValueError(f"承認は、人が GitHub の画面（Actions の「{REC.FLOW}」）で起動して記録する。手元やほかの workflow では記録しない")
    login = s(env("GITHUB_TRIGGERING_ACTOR")) or s(env("GITHUB_ACTOR"))
    if not login or login.endswith("[bot]"):
        raise ValueError(f"「{REC.FLOW}」は人が起動する（起動した人: {login or '分からない'}）")
    return login


def _lacks(row: dict, doc: dict | None) -> list[str]:
    """承認を受ける前に、そろっていなければならない物。"""
    im = CL._impact(row)
    need = [("基準にした版", row.get("baseline")), ("日程の影響の有無", im.get("schedule_effect")), ("費用の影響の有無", im.get("cost_effect")),
            ("契約の扱い", row.get("contract")), ("契約の変更の要否", row.get("contract_change"))]
    need += [("日程の影響の中身", im.get("schedule"))] if s(im.get("schedule_effect")) == "有" else []
    need += [("費用の額", im.get("cost_amount"))] if s(im.get("cost_effect")) == "有" else []
    out = [f"台帳の{k}が空" for k, v in need if not s(v)]
    if doc is None:
        return out + (["要件が変わる件なのに、変更の中身のファイルが無い"] if _list(im.get("requirements")) else [])
    if not any(doc.get(k) for k in ("changes", "master_values", "withdraws")):
        out.append("変更の中身のファイルに、何を変えるかが書かれていない")
    return out + [f"決めてほしいことに、決まったこと（answer）が無い: {s(q.get('ask'))}" for q in _dicts(doc.get("questions")) if not s(q.get("answer"))]


def approve(root, cid: str, side: str, by: str, on: str, verdict: str = REC.APPROVED, today: dt.date | None = None) -> dict:
    """受託側か発注元の承認か却下を、台帳に記録する。判断・費用・日程・契約の欄は書かない（判断は記録から導く）。"""
    root = pathlib.Path(root)
    login, book = _starter(), REC.book(root)
    k = book.get(cid)
    row = next((r for r in CL.load(root) if s(r.get("id")) == cid), None)
    if row is None or k is None:
        raise ValueError(f"変更管理台帳に {cid} が無い")
    if side not in SIDES:
        raise ValueError(f"承認する側は {'・'.join(SIDES)} のどちらか（受けた値: {side}）")
    if verdict not in (REC.APPROVED, REC.REJECTED):
        raise ValueError(f"記録するのは {REC.APPROVED} か {REC.REJECTED}（受けた値: {verdict}）")
    if not s(by):
        raise ValueError("承認した人が空")
    day, raised = CL._date(on), CL._date(row.get("raised_on"))
    if day is None:
        raise ValueError(f"承認した日が日付でない（{on}。2027-01-08 の形で書く）")
    if raised and day < raised:
        raise ValueError(f"承認した日（{on}）が、起票の日（{raised}）より前")
    if day > (today or dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()):
        raise ValueError(f"承認した日（{on}）が、今日より先の日")
    if REC.rejected(row):
        raise ValueError(f"{cid} は却下の記録がある。もう一度進めるなら、新しい番号で起こす")
    if k.dropped:
        raise ValueError(f"{cid} は {k.dropped} でやめた変更。承認も却下も記録しない。もう一度進めるなら、新しい番号で起こす")
    if k.problems:
        raise ValueError("承認する前に直す: " + " ／ ".join(m for _, m in k.problems))
    key, doc = SIDES[side], files(root).get(cid)
    if verdict == REC.REJECTED:
        if len(REC.signed(row)) == len(SIDES):
            raise ValueError(f"{cid} は双方の承認がある。やめるなら、新しい番号で起こし、中身の withdraws に {cid} を書いて承認を受ける")
        return _record(root, cid, {"rejected_side": side, "rejected_by": s(by), "rejected_on": day.isoformat(), "rejected_login": login})
    if s(row.get("decision")) == REC.HELD:
        raise ValueError(f"{cid} の判断は「{REC.HELD}」。台帳の判断を空に戻してから承認する")
    if CL._approved(row, key):
        raise ValueError(f"{side}の承認の記録がもうある（{s(row.get(f'approved_{key}_by'))}）")
    mark = REC.fingerprint(doc, row)
    if s(row.get("approved_file")) and s(row.get("approved_file")) != mark:
        raise ValueError(f"{cid}: もう一方の承認の後に、変更の中身か、台帳の費用・日程・契約の扱いが変わっている")
    same = lambda x: re.sub(r"\s", "", unicodedata.normalize("NFKC", s(x)))   # noqa: E731
    if any(same(row.get(f"approved_{x}_by")) == same(by) for x in SIDES.values() if x != key):
        raise ValueError(f"もう一方の側の承認と同じ名前（{s(by)}）。受託側と発注元は、別の人が承認する")
    bad = [m for _, c, _, m in check(root) if m.startswith(f"{cid}:") and c in ("CH9", "CH10", "CH10.書きかけ", "CH13", "CH13.記録")]
    bad += [m for lv, c, m in CL.check_items(root) if lv == "error" and m.startswith(f"{cid}:") and c != "CH6"] + _lacks(row, doc)
    bad += [x for x in [_inside_words(root, doc, row)] if x]
    if bad:
        raise ValueError("承認する前に直す: " + " ／ ".join(dict.fromkeys(bad)))
    first = {c: nos for c, nos in _rivals(root, cid, doc, book, View(root, book)).items() if REC.signed(book[c].row)} if doc else {}
    if first:
        raise ValueError(f"{cid} は、先に承認を受けた件と同じ文を直す: " + " ／ ".join(
            f"変更 {'・'.join(map(str, nos))} と同じ文を、{c} が別の文に変える。{c} の反映を待って、今の文に写し直してから承認する。待たないなら、先に {c} をやめる（" + (
                f"やめる変更を新しい番号で起こし、中身の withdraws に {c} を書いて承認を受ける" if book[c].settled else f"「{REC.FLOW}」で {c} の却下を記録する") + "）"
            for c, nos in first.items()))
    names, ids = new_names(doc), {}
    if names and not REC.signed(row):
        ids = {"new_ids": _assign(root, names)}
    elif names and not numbers(row, doc):
        raise ValueError(f"{cid} は、もう一方の側の承認に、新しい機能の番号（台帳の new_ids）が無い。「{REC.FLOW}」で却下を記録し、新しい番号で起こす")
    return _record(root, cid, {
        f"approved_{key}_by": s(by), f"approved_{key}_on": day.isoformat(), f"approved_{key}_login": login, "approved_file": mark,
        "approved_commit": s(row.get("approved_commit")) or impact.git(root, "rev-parse", "--short", "HEAD").stdout.strip(), **ids})


def _assign(root: pathlib.Path, names: list[str]) -> list[str]:
    """新しい機能の番号。今の原本と、要件・変更の記録の履歴に出た事のある番号のどれよりも後の物を使う（消した番号は使い回さない）。"""
    if impact.git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        raise ValueError("git の履歴が足りず、使った機能の番号が分からない。履歴を全部取ってから回す")
    past = impact.git(root, "log", "-p", "--all", "--format=", "--", "./docs/01-requirements", f"./{CL.FILE}", f"./{FOLDER}").stdout
    now = impact.snapshot(root, None)
    used = {int(n) for text in (past, *now.values(), (root / CL.FILE).read_text(encoding="utf-8")) for n in re.findall(rf"(?<![A-Za-z0-9-]){id_shapes.of('FN', capture=True)}", text)}
    return [f"FN-{max(used, default=0) + n:03d}" for n, _ in enumerate(names, 1)]


def _record(root: pathlib.Path, cid: str, fields: dict) -> dict:
    p = root / CL.FILE
    with CL.locked(root):
        text = set_fields(p.read_text(encoding="utf-8"), "items", cid, fields)
        yaml.safe_load(text)
        CL.save(root, text)
    return fields


def reviewed(root, cid: str, by: str, note: str = "", today: str | None = None) -> dict:
    """反映した変更の影響（設計・仕様・試験）を確かめ終えた記録を、承認した中身の指紋と一緒に残す。凍結の検査（CH12）が見る。"""
    root = pathlib.Path(root)
    book = REC.book(root)
    k = book.get(cid)
    if not s(by):
        raise ValueError("--by に確かめた担当を書く")
    if k is None or not k.settled or not isinstance(k.doc, dict):
        raise ValueError(f"{cid} は、双方の承認が main に入っていないか、変更の中身のファイルが無い")
    if k.dropped:
        raise ValueError(f"{cid} は {k.dropped} でやめた変更。確かめの記録は残さない")
    view = View(root, book, hope=True)
    src, rows = view.now, rows_of(k.doc)
    if why := _unclear(root, view):
        raise ValueError("確かめの記録を残せない: " + " ／ ".join(f"{c}: {m}" for c, m in why.items()))
    waits = _defer(root, book, view, but=cid)
    gaps = {g.cid: _gap_text(g, book[g.cid], view)[1] for g in view.gaps()}
    if new_names(k.doc) and not numbers(k.row, k.doc):
        raise ValueError(f"{cid} は、新しい機能の番号（台帳の new_ids）が無いか読めないので、反映を確かめられない")
    if bare := _nameless(k.doc, src):
        raise ValueError(f"{cid} は、反映を確かめられない: {'、'.join(bare)}")
    lost = _whats(view.missing(cid), cid, k.doc, view)
    if lost:
        raise ValueError(f"{cid} を、まだ原本に反映していない: {'、'.join(lost)}")
    wait = {c: "まだ原本に反映していない" for c, o in book.items() if o.settled and not o.dropped and isinstance(o.doc, dict) and c != cid
            and c not in waits and c not in view.done and (view.missing(c) or _nameless(o.doc, src))}
    if wait | gaps:
        raise ValueError("原本が、承認した中身のとおりになっていない。全部を反映してから残す: " + " ／ ".join(f"{c}: {m}" for c, m in (wait | gaps).items()))
    still = view.entered(cid) if cid not in view.seen else []
    if still is None:
        raise ValueError(f"{cid} の起票の後の履歴が足りず、反映したかが分からない。git の履歴を全部取ってから回す")
    if still:
        raise ValueError(f"{cid} の{'、'.join(_what(i, rows[i], src, view.replay.id_of(cid, rows[i])) for i in still)}が、起票の後に原本へ入ったことを、履歴から確かめられない。起票の前からあった文なら、"
                         "いったん戻す依頼を main に入れてから、入れ直す。打ち消し合う 2 件なら、1 件ずつ別の依頼で入れるか、両方をやめる変更を起こす")
    ids = {view.replay.id_of(cid, c) for c in _dicts(k.doc.get("changes"))} | {s(m.get("at")) for m in _dicts(k.doc.get("master_values"))}
    doc, items = impact._ledger(root), impact._items(root)
    wait = [s(x.get("id")) for x in items if s(x.get("status")) == impact.STALE and s(x.get("origin")) in ids]
    if wait:
        raise ValueError(f"影響の記録に、要確認の組が {len(wait)} 件残っている: {'・'.join(wait[:5])}。`tools/impact.py confirm` で確かめてから残す")
    row = {"id": cid, "file": s(k.row.get("approved_file")), "by": s(by), "on": today or dt.date.today().isoformat(), "note": s(note) or None}
    rows = [x for x in _dicts(doc.get("changes")) if s(x.get("id")) != cid] + [row]
    impact._write_ledger(root, items, impact._kept(root), rows)
    return row


# ---------------------------------------------------------------- 影響する所（書かずに、毎回原本から出す）
def _maps(o):
    """画面・帳票・連携の項目（maps_to か to を持つもの）を全部たどる。画面の入力の欄と探す条件は除く。"""
    if isinstance(o, dict):
        if "name" in o and ("maps_to" in o or "to" in o) and s(o.get("io") or "表示") == "表示" and not o.get("kind"):
            yield o
        for v in o.values():
            yield from _maps(v)
    elif isinstance(o, list):
        for v in o:
            yield from _maps(v)


def _keeps(doc: dict) -> dict[str, list[str]]:
    """残すと決めた値 {マスタの名前: [項目]}。"""
    out: dict[str, list[str]] = {}
    for m in _dicts(doc.get("master_values")):
        masters = [x for x in s(m.get("fk")).split("・") if x]
        for v in map(s, _list(m.get("keep"))):
            for n in masters:
                name = v[len(n) + 1:] if v.startswith(f"{n}の") else v if len(masters) == 1 else ""
                if name and name not in out.setdefault(n, []):
                    out[n].append(name)
    return out


def _holders(doc: dict) -> list[tuple[str, str, str]]:
    """残す値ごとの (残す先の番号, マスタの名前, 項目)。"""
    return [(s(m.get("at")), n, v) for m in _dicts(doc.get("master_values")) for n, vs in _keeps({"master_values": [m]}).items() for v in vs]


def _near(at: set[str], src: Source) -> set[str]:
    """そのデータか、それを外部キーで直に指すデータの名前。"""
    return {s(row.get("name")) for i, fs in src.recs.items() if i.startswith("EN-") for row in fs.values()
            if i in at or any(s(a.get("fk")).split(".")[0] in at for a in _dicts(row.get("attributes")))}


def _api_doc(src: Source) -> dict:
    """API の定義の全体（応答の共通の形 $ref をたどるため）。"""
    doc = next((impact._load(t) for rel, t in sorted(src.snap.items()) if rel.startswith("specs/design/") and rel.endswith("/openapi.yaml")), None)
    return doc if isinstance(doc, dict) else {}


def _label(master: str, name: str) -> str:
    return name if name.startswith(master) else f"{master}の{name}"


def _live_from_master(doc: dict, src: Source) -> dict[str, list[str]]:
    """残すと決めた値を、今のマスタから出している画面・帳票・連携 {番号: [値の名前]}。残す先のデータか、それにつながるデータの項目も出す物だけ。"""
    keep = _keeps(doc)
    if not keep:
        return {}
    at = {s(m.get("at")) for m in _dicts(doc.get("master_values")) if _list(m.get("keep"))}
    masters = set(keep)
    holds = {(n, v): _near({a for a, n2, v2 in _holders(doc) if (n2, v2) == (n, v)}, src) for n, vs in keep.items() for v in vs}   # 書式の文は、その値を残すデータとつながる項目だけで読む
    names = {i: s(row.get("name")) for i, fs in src.recs.items() if i.startswith("EN-") for row in fs.values()}
    points = {(names[i], s(a.get("name"))): names.get(s(a.get("fk")).partition(".")[0]) for i, fs in src.recs.items() if i in names
              for row in fs.values() for a in _dicts(row.get("attributes"))}      # 項目が直に指すマスタ
    api = _api_doc(src)
    near = _near(at, src) - masters
    out: dict[str, list[str]] = {}
    for i, fs in src.recs.items():
        if not i.startswith(("SC-", "RP-", "IF-", "API-")):
            continue
        fields = [{"maps_to": r.to} for row in fs.values() for r in MV.answers(row, api)] if i.startswith("API-") else [x for row in fs.values() for x in _maps(row)]
        to = lambda x: s(x.get("maps_to") or x.get("to")).partition(".")   # noqa: E731
        if not any(to(x)[0] in near for x in fields):
            continue
        for x in fields:
            t, _, c = to(x)
            for n, names in keep.items():
                for name in names:
                    if t == n and c == name or (t in holds[n, name] or n == points.get((t, c))) and re.search(rf"コードと{re.escape(name)}|^{re.escape(name)}", s(x.get("format"))):
                        if (label := _label(n, name)) not in out.setdefault(i, []):
                            out[i].append(label)
    return {i: v for i, v in out.items() if v}


def _linked(ids: dict[str, list[int]], src: Source) -> dict[str, list[int]]:
    """変える番号と直につながる画面・帳票・連携・決まった時刻の処理 {番号: [変更の番号]}。機能の側の欄と、向こうの fn・functions の両方から。"""
    out: dict[str, set[int]] = {}
    for i, fs in src.recs.items():
        for row in fs.values():
            if i in ids:
                for k in ("screens", "reports", "interfaces", "batches"):
                    for x in map(s, _list(row.get(k))):
                        out.setdefault(x, set()).update(ids[i])
            elif i.startswith(tuple(f"{k}-" for k, _ in KINDS)):
                for x in map(s, _list(row.get("fn")) + _list(row.get("functions"))):
                    if x in ids:
                        out.setdefault(i, set()).update(ids[x])
    return {i: sorted(v) for i, v in out.items() if i in src.recs}


def _tests(ids, src: Source) -> tuple[int, int]:
    """変える番号のタグが付いた受け入れのシナリオと、単体テスト仕様の数。"""
    scenarios = units = 0
    for rel, text in src.snap.items():
        if rel.endswith(".feature"):
            above, tags = set(), set()
            for line in map(str.strip, text.splitlines()):
                if line.startswith("@"):
                    tags |= set(impact.TAG_RE.findall(line))
                elif line.startswith("機能"):
                    above, tags = tags, set()
                elif line.startswith("シナリオ"):
                    scenarios += bool((tags | above) & set(ids))
                    tags = set()
    for i, fs in src.recs.items():
        if i.startswith("UT-"):
            units += any(set(map(s, _list(row.get("fn")) + _list(row.get("from")))) & set(ids) for row in fs.values())
    return scenarios, units


def effects(root, doc: dict, src: Source | None = None, each: bool = False) -> list[tuple[str, list[str], str]]:
    """影響する所 [(種類, [対象の名前], 変わること)]。機能の番号でつながる所と、残す値を今のマスタから出している所の両方。
    シートと台帳では種類ごとに 1 行にまとめ、each なら変わることが同じ物ごとに分ける。"""
    root = pathlib.Path(root)
    src = src or Source(root)
    ids: dict[str, list[int]] = {}
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        if rid := src.by_name(c):
            ids.setdefault(rid, []).append(i)
    same = {s(x): s(u.get("reason")) for u in _dicts(doc.get("unchanged")) for x in _list(u.get("at"))}
    shown, linked = _live_from_master(doc, src), _linked(ids, src)
    order = [_label(n, name) for n, names in _keeps(doc).items() for name in names]
    title = lambda i: next((s(row.get("summary")) for row in src.recs[i].values() if i.startswith("API-") and s(row.get("summary"))), "") or src.name(i)   # noqa: E731
    outs = (*KINDS, ("API", API))      # API は、残す値を返す操作だけを出す（機能の番号だけでつながる操作は多すぎるので、最後の行でまとめて言う）
    ways = {"IF": "送る", "API": "返す"}
    out: list[tuple[str, list[str], str]] = []

    def put(kind: str, by: dict[str, list[str]]) -> None:
        for what, names in by.items():
            out.append((kind, names, what))

    for prefix, kind in outs:
        by: dict[str, list[str]] = {}
        mine = [i for i in sorted(set(shown) | set(linked)) if i.startswith(f"{prefix}-") and i not in same]
        values, links = [i for i in mine if i in shown], [i for i in mine if i not in shown]
        for group in ([[i] for i in values] if each else [values] if values else []):
            seen = {x for i in group for x in shown[i]}
            by.setdefault("・".join(x for x in order if x in seen) + f"を、残した値から{ways.get(prefix, '出す')}", []).extend(map(title, group))
        for group in ([[i] for i in links] if each else [links] if links else []):
            nos = sorted({n for i in group for n in linked[i]})
            by.setdefault(f"変更 {'・'.join(map(str, nos))} に合わせて変わる可能性がある。設計で確かめ、変わる物を知らせる", []).extend(map(src.name, group))
        put(kind, by)
    known, rest = {x for _, names, _ in out for x in names} | {title(i) for i in [*ids, *same] if i in src.recs}, {}
    for word, places in leftovers(doc, src, words=False).items():
        for kind, _, name in places:
            if name not in known and kind in (*dict(KINDS).values(), "データ", "結合テスト", API):
                rest.setdefault(kind, {}).setdefault("決まった項目" if kind == API else name, []).append(word)
    for kind, by_name in rest.items():
        put(kind, {f"前の値（{'・'.join(dict.fromkeys(w for ws in by_name.values() for w in ws))}）が書いてある。設計で確かめ、変わる物を知らせる": list(by_name)})
    kept: dict[str, int] = {}
    for m in _dicts(doc.get("master_values")):
        if _list(m.get("keep")):
            kept[s(m.get("at"))] = kept.get(s(m.get("at")), 0) + len(_list(m.get("keep")))
    if kept:
        out.append(("データ", [f"{src.name(i)}に {n} 項目" for i, n in kept.items()], "項目を足す"))
    n, u = _tests(ids, src)
    if n or u:
        names = [x for x in (f"受け入れのシナリオ {n} 本" if n else "", f"単体テスト仕様 {u} 件" if u else "") if x]
        out.append(("テスト", names, f"変える {len(ids)} つの機能に付いている数。開発側が、直す試験とやり直す試験を選ぶ"))
    moved = "\n".join(t for rel, t in src.snap.items() if rel.startswith("docs/02-design/08-migration/"))
    names = [src.name(i) for i in kept if re.search(rf"entity: {i}\b", moved)]
    if names:
        out.append(("移行", names, "足した項目に入れる値を、移行の対応表に書く"))
    for prefix, kind in outs:
        by = {}
        for i in sorted(same):
            if i.startswith(f"{prefix}-"):
                by.setdefault(same[i], []).append(title(i) if i in src.recs else i)
        put(f"{kind}（変わらない）", by)
    if stop := [s(x) for x in _list(doc.get("withdraws"))]:
        titles = {s(r.get("id")): s(r.get("title")) for r in CL.load(root)}
        out.append(("変更の要求", [f"{x} {titles.get(x, '')}".strip() for x in stop], "やめる（原本に入れない）"))
    if ids or kept:
        out.append(("ほかに確かめる所", [f"{API}の細かい項目・結合テスト"], "この一覧では出し切れない。設計で確かめ、変わる物を知らせる"))
    return out


def targets(doc: dict, src: Source) -> list[str]:
    """変える要件の名前（台帳の「影響する要件と成果物」に入れる）。"""
    out = [src.name(rid) if (rid := src.by_name(c)) else f"{s(c.get('name'))}（新しい機能）" for c in _dicts(doc.get("changes"))]
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- 原則の「いつから・由来」
def since(root) -> dict[tuple[str, str], str]:
    """反映した変更が変えた・足した原則 {(機能, 原則の番号): 「第 3 版から（CR-001 で変更）」}。変わっていない原則と、後の文が原本に無い原則は入らない。"""
    root = pathlib.Path(root)
    docs = files(root)
    out: dict[tuple[str, str], str] = {}
    src = None
    for r in CL.load(root):
        doc, version = docs.get(s(r.get("id"))), s(r.get("fixed_version"))
        if not isinstance(doc, dict) or not version or not REC.is_approved(r, doc):
            continue
        v, ids = version_of(version), numbers(r, doc)
        for p in _dicts(doc.get("principles")):
            effect = s(p.get("effect"))
            if effect not in ("変える", "足す"):
                continue
            src = src or Source(root)
            rid, no = number_of(p, ids), s(p.get("number"))
            now = {_flat(x.get("text")) for row in src.recs.get(rid, {}).values() for x in _dicts(row.get("principles")) if s(x.get("number")) == no}
            if now & {_flat(c.get("after")) for c in _dicts(doc.get("changes")) if s(c.get("field")) == "principles" and number_of(c, ids) == rid and _moves(c) == effect}:
                out[rid, no] = (f"第 {v} 版から" if v else f"{CL.version_text(version)} から") + f"（{s(r.get('id'))} で{'変更' if effect == '変える' else '追加'}）"
    return out


# ---------------------------------------------------------------- 番号 1 つから全部をたどる
def show(root, cid: str) -> str:
    root = pathlib.Path(root)
    row = next((r for r in CL.settled(root, CL.load(root)) if s(r.get("id")) == cid), None) or {}
    doc, src = load(root, cid), Source(root)
    line = lambda k, v: f"- {k}: {s(v).replace(chr(10), ' ') or '（まだ無い）'}"   # noqa: E731
    out = [f"## {cid} {s(row.get('title'))}", "", line("理由", row.get("reason")), line("基準にした版", row.get("baseline")), "", "### 前と後", ""]
    ids = numbers(row, doc)
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        rid = number_of(c, ids)
        st, what = state(c, src.at(rid, s(c.get("field")))), _what(i, c, src, rid)
        out += [f"- {what}〔今の原本: {st}の文〕" if st in (BEFORE, AFTER) else f"- {what}〔今の原本: {st}〕",
                f"  - 前: {s(c.get('before')) or '（無い。新しく足す）'}", f"  - 後: {s(c.get('after')) or '（消す）'}"]
    for title, key, form in (
            ("残す値と今の値", "master_values", lambda m: f"{s(m.get('fk'))}の {'・'.join(map(s, _list(m.get('keep') or m.get('live'))))}: "
             + (f"残す（{src.name(s(m.get('at')))}。{s(m.get('when'))}）" if m.get("keep") else "今のマスタの値を出す") + f"。{s(m.get('reason'))}"),
            ("守る原則", "principles", lambda p: f"{src.by_name(p) or s(p.get('name'))} 原則 {s(p.get('number'))}: {s(p.get('effect'))}。{s(p.get('how'))}"),
            ("受け入れの条件", "acceptance", lambda a: f"前提 {s(a.get('given'))} ／ すること {s(a.get('when'))} ／ 結果 {s(a.get('then'))}"),
            ("決めてほしいこと", "questions", lambda q: f"{s(q.get('ask'))} → 案: {s(q.get('propose'))} → 決まったこと: {s(q.get('answer')) or '（まだ無い）'}")):
        if _dicts(doc.get(key)):
            out += ["", f"### {title}", ""] + [f"- {form(x)}" for x in _dicts(doc[key])]
    out += ["", "### 影響する所", ""] + [f"- {k}: {'・'.join(names)} — {what}" for k, names, what in effects(root, doc, source_of(root, row, src), each=True)]
    k = REC.book(root).get(cid)
    out += ["", "### 承認と反映", "", line("判断", row.get("decision"))] + ([f"- やめた: {k.dropped} でやめた"] if k and k.dropped else [])
    out += [line(f"{label}の承認", " ".join(x for x in (s(row.get(f"approved_{side}_{k}")) for k in ("by", "on", "login")) if x)) for side, label in CL.APPROVALS]
    out += [line("承認した版", row.get("approved_commit")), line("入れる版", row.get("target_version")), line("反映した版", row.get("fixed_version"))]
    return "\n".join(out)
