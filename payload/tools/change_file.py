#!/usr/bin/env python3
"""change_file — 追加開発（変更の要求）1 件の中身。原本は docs/00-project/changes/CR-NNN.yaml（1 件 1 ファイル）。

変更管理台帳（changes.yaml。tools/change_log.py）は、件名・理由・費用・日程・承認を持つ。このファイルは、何をどう変えるか
（前と後・残す値・守る原則・受け入れの条件・決めてほしいこと）だけを持つ。影響の一覧は書かず、原本から出す（effects。承認の後は、承認した
時点の原本から出す）。承認の記録の扱い（main が正・指紋・判断の導き方）は tools/change_record.py。
打つ口は change_log.py にまとめる（draft --cr・show・approve・reviewed・check）。

前と後の形（changes の 1 行）
  at      番号（FN-010 など）。新しい機能は「新規」と書き、name に名前を書く（番号は承認の後に振る）
  field   欄（rules・exceptions など、その番号の行の項目）
  before  前の文の写し（足すときは書かない）    after  後の文（消すときは書かない）
決まりには番号を振らず、機能の番号・欄・前の文の全文で指す。前の文が原本で変わっていれば、合わないので必ず気づく。

守る原則を変える・足す・やめるときも、同じ番号の field: principles に前と後の文を書く。

検査（spec_check が呼ぶ。台帳か変更のファイルがある案件だけ）
  CH9   台帳と変更のファイルの片方だけ
  CH10  指す先（番号・欄・原則・値）が無い・前の文が原本に無い・原則の前と後が無い・読めない
        （CH10.書きかけ は後の文がまだ空、CH10.受け入れ は受け入れの条件が空）
  CH11  承認の記録が main に無いのに、後の文か残す項目が原本に入っている
  CH12  承認したのに、後の文か残す項目が原本に無い・影響の確かめの記録が無い（反映した版を書くまでは設計の凍結とフェーズの締めで、書いた後は
        その版の原本で見る）・反映した後に前の文へ戻っている（CH12.後の版 は台帳の「入れる版」が先の件、CH12.残り は前の文の値が残る所の知らせ）
  CH13  main にある承認の記録・承認した中身を変えた（CH13.記録 は、承認とみなさない手書きの承認などの知らせ）
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import change_log as CL  # noqa: E402
import change_record as REC  # noqa: E402
import id_shapes  # noqa: E402
import impact  # noqa: E402
import source_yaml as yaml  # noqa: E402
from change_record import FOLDER, SIDES, files, path_of  # noqa: E402,F401
from intake import set_fields  # noqa: E402

NEW = "新規"            # 番号がまだ無い機能の at
KEYS = ("id", "base", "changes", "master_values", "principles", "acceptance", "questions", "unchanged", "withdraws")
EFFECTS = ("守る", "変える", "足す", "やめる")
WORDS = {"変える": "前と後の文", "足す": "後の文だけ", "やめる": "前の文だけ"}   # 原則を動かすときに、変更の行に要る物
BEFORE, AFTER, BOTH, NEITHER, MANY = "前", "後", "両方ある", "どちらも無い", "前が 2 つ以上"
FR_NAME = "functional-requirements.yaml"
KINDS = (("SC", "画面"), ("RP", "帳票"), ("IF", "外部との連携"), ("BT", "決まった時刻の処理"))
DOCS = {kind: id_shapes.KIND_DOCS[k][-1:] for k, kind in KINDS} | {"データ": ("DOC-D17",)}   # 影響する所の種類 → 一覧が載る設計の成果物
NOTES = {
    "changes": "前と後。at = 番号（新しい機能は「新規」と name）、field = 欄、before = 前の文の写し（足すときは書かない）、after = 後の文（消すときは書かない）",
    "master_values": "残す値と、今のマスタから出す値（あるときだけ）。{at: 残す先のデータ, fk: マスタの名前, keep か live: [項目], when: 時点, reason: 理由}",
    "principles": "守る原則との関わり。{at: 機能, number: 原則の番号, effect: 守る・変える・足す・やめる, how: 守り方}",
    "acceptance": "受け入れの条件。{for: [機能], given: 前提, when: すること, then: 確かめる結果}",
    "questions": "決めてほしいこと。{ask: 決めること, propose: 開発側の案, stops: これで決まるもの, answer: 決まったこと（承認の前に全部書く）}",
    "unchanged": "影響の一覧に出るが、変えない所。{at: [画面などの番号], reason: 理由}",
    "withdraws": "承認の後にやめる変更の番号の並び（あるときだけ）。もう原本に入っている物は、前と後を逆にした変更も書く",
}
s, _items = CL._s, CL._items


def _flat(v) -> str:
    """折り返しと空白の違いを除いた文。"""
    return re.sub(r"\s+", " ", s(v))


def _dicts(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _list(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


# ---------------------------------------------------------------- 前と後の当て方（2 つの版の差を導くときも同じ形を使う）
def texts(row: dict, field: str) -> list[str]:
    """行の欄に入っている文の並び。文の並び・1 つの文・{number, text} の行のどれでもよい。"""
    return [s(x.get("text") or x.get("name")) if isinstance(x, dict) else s(x) for x in _list(row.get(field)) if x not in (None, "")]


def state(change: dict, now: list[str]) -> str:
    """変更 1 行が、欄の文の並び now に入っているか。"""
    have = [_flat(x) for x in now]
    old, new = _flat(change.get("before")), _flat(change.get("after"))
    n, m = have.count(old) if old else 0, have.count(new) if new else 0
    if not old:
        return AFTER if m else BEFORE
    if not new:
        return BEFORE if n == 1 else MANY if n else AFTER
    if n and m:
        return BOTH
    return MANY if n > 1 else BEFORE if n else AFTER if m else NEITHER


class Source:
    """1 つの版の原本。番号と欄から文を引く。"""

    def __init__(self, root: pathlib.Path, ref: str | None = None):
        self.snap = impact.snapshot(root, ref)
        self.recs = impact.records(self.snap)
        self.fields: dict[str, set[str]] = {}
        for files in self.recs.values():
            for rel, row in files.items():
                self.fields.setdefault(rel, set()).update(row)

    def id_of(self, item: dict) -> str:
        """at の番号。「新規」は名前で探す（まだ無ければ空）。"""
        if s(item.get("at")) != NEW:
            return s(item.get("at"))
        name = s(item.get("name"))
        return next((i for i, files in self.recs.items() for rel, row in files.items()
                     if name and pathlib.PurePosixPath(rel).name == FR_NAME and s(row.get("name")) == name), "")

    def file_of(self, rid: str, field: str) -> str | None:
        """番号の行を持ち、その欄を使うファイル（いちばん前の段のもの）。"""
        hit = [rel for rel in self.recs.get(rid, {}) if field in self.fields[rel]]
        return min(hit, key=lambda rel: (impact.ORDER.get(impact.stage_of(rel), 99), rel), default=None)

    def now(self, change: dict) -> list[str]:
        rid = self.id_of(change)
        rel = self.file_of(rid, s(change.get("field")))
        return texts(self.recs[rid][rel], s(change.get("field"))) if rel else []

    def name(self, rid: str) -> str:
        return next((s(row.get("name") or row.get("title")) for _, row in sorted(self.recs.get(rid, {}).items())
                     if s(row.get("name") or row.get("title"))), rid)

    def entity(self, name: str) -> dict | None:
        return next((row for i, files in self.recs.items() if i.startswith("EN-") for row in files.values()
                     if s(row.get("name")) == name and isinstance(row.get("attributes"), list)), None)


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


def version_of(text) -> tuple[str, int] | None:
    """「反映した版」の文が指す凍結の版: (種類, 番号)。spec/v3・設計の第 3 版 のどちらでもよい。"""
    m = re.search(r"(spec|req)/v(\d+)", s(text))
    if m:
        return m.group(1), int(m.group(2))
    m = re.search(r"(設計|要件)の第\s*(\d+)\s*版", s(text))
    return ({"設計": "spec", "要件": "req"}[m.group(1)], int(m.group(2))) if m else None


def _ref(root: pathlib.Path, text) -> str | None:
    v = version_of(text)
    ref = f"{v[0]}/v{v[1]}" if v else ""
    return ref if ref and _resolves(root, f"refs/tags/{ref}") else None


def last_version(root: pathlib.Path) -> int:
    """最新の設計の凍結の版の番号（無ければ 0）。"""
    return max((int(x[6:]) for x in impact.git(root, "tag", "-l", "spec/v*").stdout.split() if x[6:].isdigit()), default=0)


def _later(root: pathlib.Path, row: dict, gate_name: str | None) -> bool:
    """台帳の「入れる版」が、今凍結する版より先か。"""
    v, gate = version_of(row.get("target_version")), version_of(gate_name)
    return bool(v) and v[0] == "spec" and v[1] > (gate[1] if gate else last_version(root) + 1)


# ---------------------------------------------------------------- 検査
def _target_errors(doc: dict, src: Source, gone: set[str]) -> list[str]:
    """CH10 のうち、形と指す先の誤り。gone は、承認した変更が行ごと消した番号。"""
    out = [f"決めていない項目 {k} がある（書けるのは {'・'.join(KEYS)}。費用・日程・承認は台帳に書く）" for k in doc if k not in KEYS]
    for k in KEYS[2:-1]:
        v = doc.get(k)
        if v not in (None, "") and (not isinstance(v, list) or len(_dicts(v)) != len(v)):
            out.append(f"{k} の書き方が違い、読めない。1 件ずつ、項目の組の並びで書く")
    there = lambda i: s(i) == NEW or s(i) in src.recs or s(i) in gone   # noqa: E731
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        rid, field, head = s(c.get("at")), s(c.get("field")), f"変更 {i} "
        if rid in gone:
            continue
        if not there(rid):
            out.append(f"{head}が指す {rid or '番号'} が原本に無い")
        elif rid == NEW and not s(c.get("name")):
            out.append(f"{head}の新しい機能に名前（name）が無い")
        elif not any(field in keys for rel, keys in src.fields.items()
                     if (pathlib.PurePosixPath(rel).name == FR_NAME if rid == NEW else rel in src.recs[rid])):
            out.append(f"{head}の欄 {field or '（空）'} が {rid} の原本に無い")
        elif "before" not in c and "after" not in c:
            out.append(f"{head}に、前も後も無い")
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
    out += _principle_errors(doc, src, gone)
    for i, a in enumerate(_dicts(doc.get("acceptance")), 1):
        out += [f"条件 {i} が指す {s(x)} が原本に無い" for x in _list(a.get("for")) if not there(x)]
    for u in _dicts(doc.get("unchanged")):
        out += [f"変えない所が指す {s(x)} が原本に無い" for x in _list(u.get("at")) if not there(x)]
    return out


def _principle_errors(doc: dict, src: Source, gone: set[str]) -> list[str]:
    """CH10 のうち、守る原則の誤り。原則を動かす行（変える・足す・やめる）と、field: principles の前と後の行が 1 対 1 で合うか。"""
    out: list[str] = []
    left = [c for c in _dicts(doc.get("changes")) if s(c.get("field")) == "principles"]
    for p in _dicts(doc.get("principles")):
        rid, effect, no = src.id_of(p), s(p.get("effect")), s(p.get("number"))
        label = f"原則 {no} "
        if effect not in EFFECTS:
            out.append(f"{label}の effect が「{effect}」（{'・'.join(EFFECTS)} のどれか）")
            continue
        if rid and rid not in src.recs and rid not in gone:
            out.append(f"{label}が指す {rid} が原本に無い")
            continue
        now = {s(x.get("number")): _flat(x.get("text")) for row in src.recs.get(rid, {}).values()
               for x in _dicts(row.get("principles_retired")) + _dicts(row.get("principles"))}
        hit = next((c for c in left if (s(c.get("at")), s(c.get("name"))) == (s(p.get("at")), s(p.get("name"))) and _moves(c) == effect
                    and (effect == "足す" or no not in now or now[no] in (_flat(c.get("before")), _flat(c.get("after"))))), None)
        if hit:
            left.remove(hit)
        if rid and rid not in gone and effect != "足す" and no not in now and not (effect == "やめる" and hit):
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


def _states(doc: dict, src: Source, others: list[dict]) -> list[tuple[int, dict, str]]:
    """変更ごとの状態。後の文を、別の変更がさらに直していれば「後」とみなす。"""
    out = []
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        st = state(c, src.now(c))
        if (st == NEITHER or st == BEFORE and not s(c.get("before"))) and s(c.get("after")) and _moved(c, others, src):
            st = AFTER
        out.append((i, c, st))
    return out


def _moved(change: dict, others: list[dict], src: Source) -> bool:
    """この変更の後の文を前の文にした別の変更が、もう原本に入っているか。"""
    key = (s(change.get("at")), s(change.get("field")), _flat(change.get("after")))
    return any((s(c.get("at")), s(c.get("field")), _flat(c.get("before"))) == key and state(c, src.now(c)) == AFTER
               for d in others for c in _dicts(d.get("changes")))


def _what(i: int, c: dict, src: Source) -> str:
    rid = src.id_of(c) or s(c.get("at"))
    name = s(c.get("name")) or src.name(rid)
    return f"変更 {i}（{rid}{'' if name == rid else f'「{name}」'}の {s(c.get('field'))}）"


def _owned(c: dict, src: Source, approved: list[dict]) -> bool:
    """原本にある文が、承認済みの別の変更の物か（同じ所を同じ文にする・その文をさらに直す）。"""
    key, text = (src.id_of(c), s(c.get("field"))), _flat(c.get("after"))
    for o in (o for d in approved for o in _dicts(d.get("changes")) if (src.id_of(o), s(o.get("field"))) == key):
        if text in (_flat(o.get("after")), _flat(o.get("before"))) if text else _flat(o.get("before")) == _flat(c.get("before")):
            return True
    return False


def _elsewhere(doc: dict, src: Source, olds: list[Source], approved: list[dict]) -> list[str]:
    """後の文が、変更が指す番号とは別の機能の行に、新しく入っている所。前から（olds の全部に）ある文は数えない。"""
    out = []
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        text, field, rid = _flat(c.get("after")), s(c.get("field")), src.id_of(c)
        for fid, fs in src.recs.items() if text else ():
            for rel, row in fs.items():
                has = lambda x: text in map(_flat, texts(x.recs.get(fid, {}).get(rel, {}), field))   # noqa: B023,E731
                if fid != rid and pathlib.PurePosixPath(rel).name == FR_NAME and has(src) and not all(map(has, olds)) and \
                        not _owned({**c, "at": fid}, src, approved):
                    out.append(f"変更 {i} の後の文が {fid}「{src.name(fid)}」に入っている")
    return out


def _kept(doc: dict, src: Source) -> dict[tuple[str, str], bool]:
    """残すと決めた項目が、残す先のデータの項目にあるか {(データの番号, 項目): あるか}。"""
    out = {}
    for m in _dicts(doc.get("master_values")):
        have = [s(a.get("name")) for row in src.recs.get(s(m.get("at")), {}).values() for a in _dicts(row.get("attributes"))]
        masters = [x for x in s(m.get("fk")).split("・") if x]
        for v in map(s, _list(m.get("keep"))):
            short = next((v[len(n) + 1:] for n in masters if v.startswith(f"{n}の")), v)
            out[s(m.get("at")), v] = any(a == v or a.endswith(short) for a in have)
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


def _early(doc: dict, src: Source, olds: _Olds, others: list[dict], approved: list[dict]) -> list[str]:
    """CH11 承認の前なのに、原本に入っている物。"""
    left = _draft_left(doc)
    out = [_what(i, c, src) for i, c, st in _states(doc, src, others) if i not in left and st in (AFTER, BOTH) and not _owned(c, src, approved)]
    if any(s(c.get("after")) for c in _dicts(doc.get("changes"))):
        out += _elsewhere(doc, src, olds.both(doc), approved)
    now = [k for k, there in _kept(doc, src).items() if there]
    if now:
        was = [_kept(doc, x) for x in olds.both(doc)[:1]]
        granted = {k for d in approved for k in _kept(d, src)}
        out += [f"残す項目「{v}」（{src.name(i)}）" for i, v in now if was and not was[0].get((i, v)) and (i, v) not in granted]
    return out


def _missing(doc: dict, src: Source) -> str:
    """残すと決めたのに、残す先のデータに無い項目の文。"""
    return "、".join(f"残す項目「{v}」（{src.name(i)}）" for (i, v), there in _kept(doc, src).items() if not there)


def _seen(root: pathlib.Path, cid: str, mark: str) -> bool:
    """影響の確かめの記録が、承認した中身の指紋で残っているか。"""
    return any(s(x.get("id")) == cid and s(x.get("file")) == mark for x in _dicts(impact._ledger(root).get("changes")))


def check(root, release: str | None = None, gate_name: str | None = None) -> list[tuple[str, str, str, str]]:
    """[(level, 記号, 場所, 文)]。台帳も変更のファイルも無ければ空。main で記録のある件は、main の中身で見る（tools/change_record.py の book）。
    凍結（release）では、警告は知らせるだけに下げる（書きかけの変更が、関係の無い凍結を止めない）。"""
    root = pathlib.Path(root)
    book = REC.book(root)
    out: list[tuple[str, str, str, str]] = []

    def add(level: str, code: str, at: str, cid: str, msg: str) -> None:
        out.append(("info" if release and level == "warn" else level, code, at, f"{cid}: {msg}"))

    docs = {c: k.doc for c, k in book.items() if isinstance(k.doc, dict)}
    src, olds = Source(root) if docs else None, _Olds(root)
    approved = {c: docs[c] for c, k in book.items() if k.settled and not k.dropped and c in docs}
    for cid, k in book.items():
        row, doc, at = k.row or {}, k.doc, path_of(cid) if k.doc is not None else CL.FILE
        version, ok, off = s(row.get("fixed_version")), k.settled, k.decision == REC.REJECTED or bool(k.dropped)
        for level, msg in k.problems:
            add(level, "CH13" if level == "error" else "CH13.記録", at, cid, msg)
        if s(row.get("approved_file")) and s(row.get("approved_file")) != REC.fingerprint(doc, row):
            add("error", "CH13", at, cid, "承認の後に、変更の中身か、台帳の費用・日程・契約の扱いが変わっている。元に戻すか、新しい番号で起こして承認を受ける")
            continue
        if s(row.get("target_version")) and (version_of(row.get("target_version")) or ("",))[0] != "spec":
            add("warn", "CH12.後の版", CL.FILE, cid, f"入れる版「{s(row.get('target_version'))}」を読めない。spec/v3 か、設計の第 3 版 の形で書く")
        if doc is None:
            if not k.old and not ok and not off and not version and _list(CL._impact(row).get("requirements")):
                add("warn", "CH9", at, cid, f"要件が変わる件なのに、変更の中身のファイル（{path_of(cid)}）が無い。"
                                            f"`tools/change_log.py draft --cr {cid} --at <番号>:<欄>` で雛形を作る")
            continue
        if not isinstance(doc, dict):
            add("error", "CH10", at, cid, f"変更の中身を読めない（{doc}）")
            continue
        others, legit = [d for c, d in docs.items() if c != cid], [d for c, d in approved.items() if c != cid]
        gone = {s(c.get("at")) for c in _dicts(doc.get("changes")) if ok and "after" not in c and src.file_of(s(c.get("at")), s(c.get("field"))) is None}
        errors = []
        if k.here:
            if s(doc.get("id")) != cid:
                add("warn", "CH9", at, cid, f"ファイルの名前と、中の番号（{s(doc.get('id')) or '空'}）が違う")
            if not row:
                big = any(s(p.get("effect")) in EFFECTS[1:] for p in _dicts(doc.get("principles")))
                add("warn", "CH9", at, cid, "変更管理台帳に行が無い。" + ("守る原則を変えるので、大きさに関わらず台帳に起こして人の承認を受ける" if big else
                                                               "範囲・日程・費用が変わるなら台帳に起こす。変わらないなら、問合せと決定の記録で直してこのファイルを消す"))
            errors = [] if off or version else _target_errors(doc, src, gone) + [
                f"やめる変更 {s(x) or '（空）'} が台帳に無い" for x in _list(doc.get("withdraws")) if s(x) not in book or s(x) == cid]
        for msg in errors:
            add("error", "CH10", at, cid, msg)
        if errors:
            continue
        if not ok or k.dropped:
            early = list(dict.fromkeys(x for d in (doc, k.draft) if d for x in _early(d, src, olds, others, legit)))
            if early:
                add("error", "CH11", at, cid, f"承認の記録が main に無いのに、後の文か残す項目が原本に入っている: {'、'.join(early)}。原本を戻すか、先に承認の記録を main に入れる"
                    if not k.dropped else f"{k.dropped} でやめた変更の後の文か残す項目が、原本に入っている: {'、'.join(early)}。原本を戻す")
        if off or not k.here and not ok:
            continue
        left = _draft_left(doc)
        found = [x for x in _states(doc, src, others) if x[0] not in left]
        ref = _ref(root, version)
        if version and (ref or release != "spec"):      # 凍結していない版を先に書いただけの件は、下の凍結の検査で見る
            then = Source(root, ref) if ref else None
            lost = [_what(i, c, src) for i, c, st in _states(doc, then, others) if i not in left and st != AFTER] if then else []
            lost += [x for x in [_missing(doc, then)] if x] if then else []
            back = [_what(i, c, src) for i, c, st in found if st == BEFORE and s(c.get("before"))]
            if lost and ok:
                add("error", "CH12", at, cid, f"反映した版（{version}）の原本に、後の文か残す項目が無い: {'、'.join(lost)}。反映した版を書き直すか、次の版で反映する")
            elif back and ok:
                add("error", "CH12", at, cid, f"反映した版（{version}）を書いたのに、今の原本が前の文になっている: {'、'.join(back)}。原本を直すか、戻す変更を新しい番号で起こす")
            continue
        if left:
            add("warn", "CH10.書きかけ", at, cid, f"変更 {'・'.join(map(str, left))} の後の文（after）がまだ空")
        elif _dicts(doc.get("changes")) and not _dicts(doc.get("acceptance")) and not REC.signed(row):
            add("warn", "CH10.受け入れ", at, cid, "受け入れの条件（acceptance）が空。何を確かめたらできたと言えるかを、承認の前に書く")
        for i, c, st in found:
            if st in (NEITHER, MANY) or st == BOTH and ok:
                add("error", "CH10", at, cid, f"{_what(i, c, src)}の" + {
                    NEITHER: "前の文が原本に無い。ほかの変更が先に入っていないかを見て、今の文に写し直す",
                    BOTH: "前の文と後の文が、両方とも原本にある。前の文を消す",
                    MANY: "前の文が、同じ欄に 2 つ以上ある。1 つに決まるように直す"}[st])
        if not ok:
            continue
        lost = [x for x in (*(_what(i, c, src) for i, c, st in found if st == BEFORE), _missing(doc, src)) if x]
        real = _dicts(doc.get("changes")) or _dicts(doc.get("master_values"))
        if release == "spec" and _later(root, row, gate_name):
            if lost:
                add("info", "CH12.後の版", at, cid, f"{s(row.get('target_version'))} に入れる変更。今の凍結では、反映を求めない: {'、'.join(lost)}")
            continue
        if release == "spec" and lost:
            add("error", "CH12", at, cid, f"承認したのに、原本に反映していない: {'、'.join(lost)}")
        elif release == "spec" and real and not _seen(root, cid, s(row.get("approved_file"))):
            add("error", "CH12", at, cid, f"反映した後の影響の確かめの記録が無い。設計・仕様・試験の直しを確かめてから `tools/change_log.py reviewed {cid} --by <担当>` で残す")
        if real and not lost and (rest := leftovers(doc, src)):
            add("info", "CH12.残り", at, cid, "前の文の値か語が、ほかの所に残っている。直し忘れでないかを確かめる: " + " ／ ".join(
                f"「{word}」{len(places)} か所（{'・'.join(x for _, x, _ in places[:12])}{' ほか' if len(places) > 12 else ''}）" for word, places in rest.items()))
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
    """(承認した変更の数, まだ反映していない変更の番号)。変更のファイルが無い案件は (0, [])。入れる版が、凍結した最新の版より先の件は数えない。"""
    root = pathlib.Path(root)
    n = sum(1 for k in REC.book(root).values() if k.settled and not k.dropped and isinstance(k.doc, dict))
    gate = f"spec/v{last_version(root)}" if last_version(root) else None
    return n, sorted({m.split(":")[0] for _, c, _, m in check(root, "spec", gate) if c == "CH12"}) if n else []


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
        raise ValueError(f"変更管理台帳に {cid} が無い。先に台帳に起こす")
    p = root / path_of(cid)
    if p.exists():
        raise ValueError(f"{path_of(cid)} はもうある（上書きしない）")
    src = Source(root)
    specs = specs or [f"{i}:{f}" for i in _list(CL._impact(row).get("requirements")) for f in ("rules", "exceptions")
                      if src.now({"at": s(i), "field": f})]
    if not specs:
        raise ValueError("どこを変えるかを --at で書く（例 --at FN-001:rules --at 新規:定期の注文）")
    doc = {"id": cid, "base": impact.git(root, "rev-parse", "--short", "HEAD").stdout.strip(),
           "changes": [e for spec in specs for e in _entries(src, spec)], **{k: [] for k in KEYS[3:]}}
    doc["principles"] = _touched(doc["changes"], src)
    lines = [f"# {cid} の変更の中身。件名・理由・基準の版・費用・日程・承認は台帳（{CL.FILE}）にだけ書く。影響の一覧は道具が毎回出すので書かない"]
    for k in KEYS:
        if k in NOTES:
            lines.append(f"# {NOTES[k]}")
        lines.append(CL._dump({k: doc[k]}).rstrip("\n") + ("   # 前の文を読んだ版" if k == "base" else ""))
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
    login = _starter()
    k = REC.book(root).get(cid)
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
    if k.problems:
        raise ValueError("承認する前に直す: " + " ／ ".join(m for _, m in k.problems))
    key, doc = SIDES[side], files(root).get(cid)
    if verdict == REC.REJECTED:
        if len(REC.signed(row)) == len(SIDES):
            raise ValueError(f"{cid} は双方の承認がある。やめるなら、新しい番号で起こし、中身の withdraws に {cid} を書いて承認を受ける")
        return _record(root, cid, {"rejected_side": side, "rejected_by": s(by), "rejected_on": s(on), "rejected_login": login})
    if s(row.get("decision")) == REC.HELD:
        raise ValueError(f"{cid} の判断は「{REC.HELD}」。台帳の判断を空に戻してから承認する")
    if CL._approved(row, key):
        raise ValueError(f"{side}の承認の記録がもうある（{s(row.get(f'approved_{key}_by'))}）")
    mark = REC.fingerprint(doc, row)
    if s(row.get("approved_file")) and s(row.get("approved_file")) != mark:
        raise ValueError(f"{cid}: もう一方の承認の後に、変更の中身か、台帳の費用・日程・契約の扱いが変わっている")
    if any(s(row.get(f"approved_{x}_by")) == s(by) for x in SIDES.values() if x != key):
        raise ValueError(f"もう一方の側の承認と同じ名前（{s(by)}）。受託側と発注元は、別の人が承認する")
    bad = [m for _, c, _, m in check(root) if m.startswith(f"{cid}:") and c in ("CH9", "CH10", "CH10.書きかけ", "CH13", "CH13.記録")]
    bad += [m for lv, c, m in CL.check_items(root) if lv == "error" and m.startswith(f"{cid}:") and c != "CH6"] + _lacks(row, doc)
    if bad:
        raise ValueError("承認する前に直す: " + " ／ ".join(dict.fromkeys(bad)))
    return _record(root, cid, {
        f"approved_{key}_by": s(by), f"approved_{key}_on": s(on), f"approved_{key}_login": login, "approved_file": mark,
        "approved_commit": s(row.get("approved_commit")) or impact.git(root, "rev-parse", "--short", "HEAD").stdout.strip()})


def _record(root: pathlib.Path, cid: str, fields: dict) -> dict:
    p = root / CL.FILE
    text = set_fields(p.read_text(encoding="utf-8"), "items", cid, fields)
    yaml.safe_load(text)
    p.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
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
    src, others = Source(root), [x.doc for c, x in book.items() if c != cid and isinstance(x.doc, dict)]
    lost = [x for x in (*(_what(i, c, src) for i, c, st in _states(k.doc, src, others) if st != AFTER), _missing(k.doc, src)) if x]
    if lost:
        raise ValueError(f"{cid} を、まだ原本に反映していない: {'、'.join(lost)}")
    ids = {src.id_of(c) for c in _dicts(k.doc.get("changes"))} | {s(m.get("at")) for m in _dicts(k.doc.get("master_values"))}
    doc = impact._ledger(root)
    wait = [s(x.get("id")) for x in _dicts(doc.get("items")) if s(x.get("status")) == impact.STALE and s(x.get("origin")) in ids]
    if wait:
        raise ValueError(f"影響の記録に、要確認の組が {len(wait)} 件残っている: {'・'.join(wait[:5])}。`tools/impact.py confirm` で確かめてから残す")
    row = {"id": cid, "file": s(k.row.get("approved_file")), "by": s(by), "on": today or dt.date.today().isoformat(), "note": s(note) or None}
    rows = [x for x in _dicts(doc.get("changes")) if s(x.get("id")) != cid] + [row]
    impact._write_ledger(root, list(doc.get("items") or []), impact._kept(root), rows)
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


def _label(master: str, name: str) -> str:
    return name if name.startswith(master) else f"{master}の{name}"


def _live_from_master(doc: dict, src: Source) -> dict[str, list[str]]:
    """残すと決めた値を、今のマスタから出している画面・帳票・連携 {番号: [値の名前]}。残す先のデータか、それにつながるデータの項目も出す物だけ。"""
    keep = _keeps(doc)
    if not keep:
        return {}
    at = {s(m.get("at")) for m in _dicts(doc.get("master_values")) if _list(m.get("keep"))}
    near, masters = set(), set(keep)
    for i, fs in src.recs.items():
        for row in fs.values():
            if i.startswith("EN-") and s(row.get("name")) not in masters and \
                    (i in at or any(s(a.get("fk")).split(".")[0] in at for a in _dicts(row.get("attributes")))):
                near.add(s(row.get("name")))
    out: dict[str, list[str]] = {}
    for i, fs in src.recs.items():
        if not i.startswith(("SC-", "RP-", "IF-")):
            continue
        fields = [x for row in fs.values() for x in _maps(row)]
        to = lambda x: s(x.get("maps_to") or x.get("to")).partition(".")   # noqa: E731
        if not any(to(x)[0] in near for x in fields):
            continue
        for x in fields:
            t, _, c = to(x)
            for n, names in keep.items():
                for name in names:
                    if t == n and c == name or re.search(rf"コードと{re.escape(name)}|^{re.escape(name)}", s(x.get("format"))):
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
        if rid := src.id_of(c):
            ids.setdefault(rid, []).append(i)
    same = {s(x): s(u.get("reason")) for u in _dicts(doc.get("unchanged")) for x in _list(u.get("at"))}
    shown, linked = _live_from_master(doc, src), _linked(ids, src)
    order = [_label(n, name) for n, names in _keeps(doc).items() for name in names]
    out: list[tuple[str, list[str], str]] = []

    def put(kind: str, by: dict[str, list[str]]) -> None:
        for what, names in by.items():
            out.append((kind, names, what))

    for prefix, kind in KINDS:
        by: dict[str, list[str]] = {}
        mine = [i for i in sorted(set(shown) | set(linked)) if i.startswith(f"{prefix}-") and i not in same]
        values, links = [i for i in mine if i in shown], [i for i in mine if i not in shown]
        for group in ([[i] for i in values] if each else [values] if values else []):
            seen = {x for i in group for x in shown[i]}
            by.setdefault("・".join(x for x in order if x in seen) + ("を、残した値から送る" if prefix == "IF" else "を、残した値から出す"), []).extend(map(src.name, group))
        for group in ([[i] for i in links] if each else [links] if links else []):
            nos = sorted({n for i in group for n in linked[i]})
            by.setdefault(f"変更 {'・'.join(map(str, nos))} に合わせて変わる可能性がある。設計で確かめ、変わる物を知らせる", []).extend(map(src.name, group))
        put(kind, by)
    known, rest = {x for _, names, _ in out for x in names} | {src.name(i) for i in [*ids, *same]}, {}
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
    for prefix, kind in KINDS:
        by = {}
        for i in sorted(same):
            if i.startswith(f"{prefix}-"):
                by.setdefault(same[i], []).append(src.name(i))
        put(f"{kind}（変わらない）", by)
    if stop := [s(x) for x in _list(doc.get("withdraws"))]:
        titles = {s(r.get("id")): s(r.get("title")) for r in CL.load(root)}
        out.append(("変更の要求", [f"{x} {titles.get(x, '')}".strip() for x in stop], "やめる（原本に入れない）"))
    if ids or kept:
        out.append(("ほかに確かめる所", [f"{API}の細かい項目・結合テスト"], "この一覧では出し切れない。設計で確かめ、変わる物を知らせる"))
    return out


def targets(doc: dict, src: Source) -> list[str]:
    """変える要件の名前（台帳の「影響する要件と成果物」に入れる）。"""
    out = [src.name(rid) if (rid := src.id_of(c)) else f"{s(c.get('name'))}（新しい機能）" for c in _dicts(doc.get("changes"))]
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
        v = version_of(version)
        for p in _dicts(doc.get("principles")):
            effect = s(p.get("effect"))
            if effect not in ("変える", "足す"):
                continue
            src = src or Source(root)
            rid, no = src.id_of(p), s(p.get("number"))
            now = {_flat(x.get("text")) for row in src.recs.get(rid, {}).values() for x in _dicts(row.get("principles")) if s(x.get("number")) == no}
            if now & {_flat(c.get("after")) for c in _dicts(doc.get("changes")) if s(c.get("field")) == "principles" and src.id_of(c) == rid and _moves(c) == effect}:
                out[rid, no] = (f"第 {v[1]} 版から" if v else f"{version} から") + f"（{s(r.get('id'))} で{'変更' if effect == '変える' else '追加'}）"
    return out


# ---------------------------------------------------------------- 番号 1 つから全部をたどる
def show(root, cid: str) -> str:
    root = pathlib.Path(root)
    row = next((r for r in CL.settled(root, CL.load(root)) if s(r.get("id")) == cid), None) or {}
    doc, src = load(root, cid), Source(root)
    line = lambda k, v: f"- {k}: {s(v).replace(chr(10), ' ') or '（まだ無い）'}"   # noqa: E731
    out = [f"## {cid} {s(row.get('title'))}", "", line("理由", row.get("reason")), line("基準にした版", row.get("baseline")), "", "### 前と後", ""]
    for i, c, st in _states(doc, src, []):
        out += [f"- {_what(i, c, src)}〔今の原本: {st}の文〕" if st in (BEFORE, AFTER) else f"- {_what(i, c, src)}〔今の原本: {st}〕",
                f"  - 前: {s(c.get('before')) or '（無い。新しく足す）'}", f"  - 後: {s(c.get('after')) or '（消す）'}"]
    for title, key, form in (
            ("残す値と今の値", "master_values", lambda m: f"{s(m.get('fk'))}の {'・'.join(map(s, _list(m.get('keep') or m.get('live'))))}: "
             + (f"残す（{src.name(s(m.get('at')))}。{s(m.get('when'))}）" if m.get("keep") else "今のマスタの値を出す") + f"。{s(m.get('reason'))}"),
            ("守る原則", "principles", lambda p: f"{src.id_of(p) or s(p.get('name'))} 原則 {s(p.get('number'))}: {s(p.get('effect'))}。{s(p.get('how'))}"),
            ("受け入れの条件", "acceptance", lambda a: f"前提 {s(a.get('given'))} ／ すること {s(a.get('when'))} ／ 結果 {s(a.get('then'))}"),
            ("決めてほしいこと", "questions", lambda q: f"{s(q.get('ask'))} → 案: {s(q.get('propose'))} → 決まったこと: {s(q.get('answer')) or '（まだ無い）'}")):
        if _dicts(doc.get(key)):
            out += ["", f"### {title}", ""] + [f"- {form(x)}" for x in _dicts(doc[key])]
    out += ["", "### 影響する所", ""] + [f"- {k}: {'・'.join(names)} — {what}" for k, names, what in effects(root, doc, source_of(root, row, src), each=True)]
    out += ["", "### 承認と反映", "", line("判断", row.get("decision"))]
    out += [line(f"{label}の承認", " ".join(x for x in (s(row.get(f"approved_{side}_{k}")) for k in ("by", "on", "login")) if x)) for side, label in CL.APPROVALS]
    out += [line("承認した版", row.get("approved_commit")), line("入れる版", row.get("target_version")), line("反映した版", row.get("fixed_version"))]
    return "\n".join(out)
