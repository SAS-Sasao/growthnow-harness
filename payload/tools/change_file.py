#!/usr/bin/env python3
"""change_file — 追加開発（変更の要求）1 件の中身。原本は docs/00-project/changes/CR-NNN.yaml（1 件 1 ファイル）。

変更管理台帳（changes.yaml。tools/change_log.py）は、件名・理由・費用・日程・承認を持つ。このファイルは、何をどう変えるか
（前と後・残す値・守る原則・受け入れの条件・決めてほしいこと）だけを持つ。影響の一覧は書かず、毎回原本から出す（effects）。
打つ口は change_log.py にまとめる（draft --cr・show・approve・check）。

前と後の形（changes の 1 行）
  at      番号（FN-010 など）。新しい機能は「新規」と書き、name に名前を書く（番号は承認の後に振る）
  field   欄（rules・exceptions など、その番号の行の項目）
  before  前の文の写し（足すときは書かない）    after  後の文（消すときは書かない）
決まりには番号を振らず、機能の番号・欄・前の文の全文で指す。前の文が原本で変わっていれば、合わないので必ず気づく。

検査（spec_check が呼ぶ。台帳か変更のファイルがある案件だけ）
  CH9   台帳と変更のファイルの片方だけ
  CH10  指す先（番号・欄・原則・値）が無い・前の文が原本に無い・読めない（CH10.書きかけ は後の文がまだ空）
  CH11  承認の記録が main に無いのに、後の文が原本に入っている
  CH12  承認したのに、後の文が原本に無い（反映した版を書くまでは設計の凍結とフェーズの締めで、書いた後はその版の原本で見る）
  CH13  承認の後に、変更のファイルの中身が変わった（CH13.記録 は承認に指紋が無い）
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import change_log as CL  # noqa: E402
import id_shapes  # noqa: E402
import impact  # noqa: E402
import source_yaml as yaml  # noqa: E402
from intake import set_fields  # noqa: E402

FOLDER = "docs/00-project/changes"
MAIN = "origin/main"
NEW = "新規"            # 番号がまだ無い機能の at
KEYS = ("id", "base", "changes", "master_values", "principles", "acceptance", "questions", "unchanged")
EFFECTS = ("守る", "変える", "足す", "やめる")
SIDES = {label: side for side, label in CL.APPROVALS}   # 受託側 → vendor・発注元 → client
BEFORE, AFTER, BOTH, NEITHER, MANY = "前", "後", "両方ある", "どちらも無い", "前が 2 つ以上"
FR_NAME = "functional-requirements.yaml"
KINDS = (("SC", "画面"), ("RP", "帳票"), ("IF", "外部との連携"), ("BT", "決まった時刻の処理"))
DOCS = {kind: id_shapes.KIND_DOCS[k][-1:] for k, kind in KINDS} | {"データ": ("DOC-D17",)}   # 影響する所の種類 → 一覧が載る設計の成果物
NOTES = {
    "changes": "前と後。at = 番号（新しい機能は「新規」と name）、field = 欄、before = 前の文の写し（足すときは書かない）、after = 後の文（消すときは書かない）",
    "master_values": "残す値と、今のマスタから出す値（あるときだけ）。{at: 残す先のデータ, fk: マスタの名前, keep か live: [項目], when: 時点, reason: 理由}",
    "principles": "守る原則との関わり。{at: 機能, number: 原則の番号, effect: 守る・変える・足す・やめる, how: 守り方}",
    "acceptance": "受け入れの条件。{for: [機能], given: 前提, when: すること, then: 確かめる結果}",
    "questions": "決めてほしいこと。{ask: 決めること, propose: 開発側の案, stops: これで決まるもの}",
    "unchanged": "影響の一覧に出るが、変えない所。{at: [画面などの番号], reason: 理由}",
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
def path_of(cid: str) -> str:
    return f"{FOLDER}/{cid}.yaml"


def files(root: pathlib.Path) -> dict[str, dict | str]:
    """{番号（ファイルの名前）: 中身}。読めないときは、中身の代わりに理由の文。"""
    out: dict[str, dict | str] = {}
    for p in sorted((root / FOLDER).glob("*.yaml")):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            out[p.stem] = doc if isinstance(doc, dict) else "中身が項目の組でない"
        except yaml.YAMLError as e:
            out[p.stem] = "YAML として読めない" + (f"（{e.problem_mark.line + 1} 行目）" if getattr(e, "problem_mark", None) else "")
    return out


def load(root: pathlib.Path, cid: str) -> dict:
    doc = files(root).get(cid)
    if not isinstance(doc, dict):
        raise ValueError(f"{path_of(cid)} が" + (f"読めない: {doc}" if doc else "無い（change_log.py draft --cr で雛形を作る）"))
    return doc


def fingerprint(doc: dict) -> str:
    """中身の指紋。並び・注記・折り返しの書き方だけの違いでは変わらない。"""
    return hashlib.sha1(json.dumps(doc, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]


def is_approved(row: dict) -> bool:
    return s(row.get("decision")) == CL.DECISIONS[0] and all(CL._approved(row, side) for side, _ in CL.APPROVALS)


def _main_rows(root: pathlib.Path) -> dict[str, dict] | None:
    """main にある台帳 {番号: 行}。main が分からなければ None。"""
    if impact.git(root, "rev-parse", "-q", "--verify", f"{MAIN}^{{commit}}").returncode:
        return None
    r = impact.git(root, "show", f"{MAIN}:./{CL.FILE}")
    return {s(x.get("id")): x for x in _items(yaml.safe_load(r.stdout) if r.returncode == 0 else None)}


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
    return ref if ref and impact.git(root, "rev-parse", "-q", "--verify", f"refs/tags/{ref}^{{commit}}").returncode == 0 else None


# ---------------------------------------------------------------- 検査
def _target_errors(doc: dict, src: Source) -> list[str]:
    """CH10 のうち、形と指す先の誤り。"""
    out = [f"決めていない項目 {k} がある（書けるのは {'・'.join(KEYS)}。費用・日程・承認は台帳に書く）" for k in doc if k not in KEYS]
    for k in KEYS[2:]:
        v = doc.get(k)
        if v not in (None, "") and (not isinstance(v, list) or len(_dicts(v)) != len(v)):
            out.append(f"{k} の書き方が違い、読めない。1 件ずつ、項目の組の並びで書く")
    there = lambda i: s(i) == NEW or s(i) in src.recs   # noqa: E731
    for i, c in enumerate(_dicts(doc.get("changes")), 1):
        rid, field, head = s(c.get("at")), s(c.get("field")), f"変更 {i}"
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
        head, masters = f"値 {i}", [x for x in s(m.get("fk")).split("・") if x]
        if s(m.get("at")) not in src.recs:
            out.append(f"{head}の残す先 {s(m.get('at')) or '（空）'} が原本に無い")
            continue
        if bool(_list(m.get("keep"))) == bool(_list(m.get("live"))):
            out.append(f"{head}は、keep（残す）か live（今の値を出す）のどちらか 1 つに項目を書く")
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
    for p in _dicts(doc.get("principles")):
        rid, effect = src.id_of(p), s(p.get("effect"))
        label = f"原則 {s(p.get('number'))}"
        if effect not in EFFECTS:
            out.append(f"{label}の effect が「{effect}」（{'・'.join(EFFECTS)} のどれか）")
        elif rid and rid not in src.recs:
            out.append(f"{label}が指す {rid} が原本に無い")
        elif rid and effect != "足す" and s(p.get("number")) not in {
                s(x.get("number")) for row in src.recs[rid].values() for x in _dicts(row.get("principles")) + _dicts(row.get("principles_retired"))}:
            out.append(f"{rid} に{label}が無い")
    for i, a in enumerate(_dicts(doc.get("acceptance")), 1):
        out += [f"条件 {i}が指す {s(x)} が原本に無い" for x in _list(a.get("for")) if not there(x)]
    for u in _dicts(doc.get("unchanged")):
        out += [f"変えない所が指す {s(x)} が原本に無い" for x in _list(u.get("at")) if not there(x)]
    return out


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


def check(root, release: str | None = None) -> list[tuple[str, str, str, str]]:
    """[(level, 記号, 場所, 文)]。台帳も変更のファイルも無ければ空。"""
    root = pathlib.Path(root)
    rows, docs = {s(r.get("id")): r for r in CL.load(root)}, files(root)
    if not rows and not docs:
        return []
    out: list[tuple[str, str, str, str]] = []
    for cid, r in rows.items():
        if cid not in docs and s(r.get("decision")) != "却下" and not s(r.get("fixed_version")) and \
                (_list(CL._impact(r).get("requirements")) or s(r.get("decision")) == "承認"):
            out.append(("warn", "CH9", CL.FILE, f"{cid}: 要件が変わる件なのに、変更の中身のファイル（{path_of(cid)}）が無い。"
                                                f"`tools/change_log.py draft --cr {cid} --at <番号>:<欄>` で雛形を作る"))
    if not docs:
        return out
    src, main = Source(root), _main_rows(root)
    in_main = rows if main is None else main
    good = {k: d for k, d in docs.items() if isinstance(d, dict)}
    for cid, doc in docs.items():
        at, row = path_of(cid), rows.get(cid) or {}
        add = lambda level, code, msg: out.append((level, code, at, f"{cid}: {msg}"))   # noqa: B023,E731
        if not isinstance(doc, dict):
            add("error", "CH10", f"変更の中身を読めない（{doc}）")
            continue
        if s(doc.get("id")) != cid:
            add("warn", "CH9", f"ファイルの名前と、中の番号（{s(doc.get('id')) or '空'}）が違う")
        if not row:
            big = any(s(p.get("effect")) in EFFECTS[1:] for p in _dicts(doc.get("principles")))
            add("warn", "CH9", "変更管理台帳に行が無い。" + ("守る原則を変えるので、大きさに関わらず台帳に起こして人の承認を受ける" if big else
                                                "範囲・日程・費用が変わるなら台帳に起こす。変わらないなら、問合せと決定の記録で直してこのファイルを消す"))
        dropped, version, ok = s(row.get("decision")) == "却下", s(row.get("fixed_version")), is_approved(row)
        if s(row.get("approved_file")) and s(row.get("approved_file")) != fingerprint(doc):
            add("error", "CH13", "承認の後に、変更の中身が変わっている。元に戻すか、台帳の承認の欄を空にして承認を受け直す")
            continue
        if ok and not s(row.get("approved_file")):
            add("warn", "CH13.記録", "承認に、変更の中身の指紋（approved_file）が無い。何を承認したかが後から確かめられない。GitHub の画面の「変更の承認」で記録する")
        errors = [] if dropped or version else _target_errors(doc, src)
        for msg in errors:
            add("error", "CH10", msg)
        if errors:
            continue
        left = _draft_left(doc)
        if left and not dropped and not version:
            add("warn", "CH10.書きかけ", f"変更 {'・'.join(map(str, left))} の後の文（after）がまだ空")
        others = [d for k, d in good.items() if k != cid]
        found = [x for x in _states(doc, src, others) if x[0] not in left]
        if not is_approved(in_main.get(cid) or {}):
            early = [_what(i, c, src) for i, c, st in found if st in (AFTER, BOTH)]
            if early:
                add("error", "CH11", f"承認の記録が main に無いのに、後の文が原本に入っている: {'、'.join(early)}。原本を戻すか、先に承認の記録を main に入れる")
        if version:
            ref = _ref(root, version)
            then = _states(doc, Source(root, ref), others) if ref else [x for x in found if s(x[1].get("before"))]
            lost = [_what(i, c, src) for i, c, st in then if i not in left and (st != AFTER if ref else st == BEFORE)]
            if lost and ok:
                add("error", "CH12", f"反映した版（{version}）の原本に、後の文が無い: {'、'.join(lost)}。反映した版を書き直すか、次の版で反映する")
            continue
        for i, c, st in found:
            if st in (NEITHER, BOTH, MANY) and not dropped and not (st == BOTH and not ok):
                add("error", "CH10", f"{_what(i, c, src)}の" + {
                    NEITHER: "前の文が原本に無い。ほかの変更が先に入っていないかを見て、今の文に写し直す",
                    BOTH: "前の文と後の文が、両方とも原本にある。前の文を消す",
                    MANY: "前の文が、同じ欄に 2 つ以上ある。1 つに決まるように直す"}[st])
        if release == "spec" and ok:
            lost = [_what(i, c, src) for i, c, st in found if st == BEFORE]
            if lost:
                add("error", "CH12", f"承認したのに、原本に反映していない: {'、'.join(lost)}")
    return out


def unreflected(root) -> tuple[int, list[str]]:
    """(承認した変更の数, まだ反映していない変更の番号)。変更のファイルが無い案件は (0, [])。"""
    root = pathlib.Path(root)
    docs = files(root)
    n = sum(1 for r in CL.load(root) if s(r.get("id")) in docs and is_approved(r))
    return n, sorted({m.split(":")[0] for _, c, _, m in check(root, "spec") if c == "CH12"}) if n else []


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
    lines = [f"# {cid} の変更の中身。件名・理由・基準の版・費用・日程・承認は台帳（{CL.FILE}）にだけ書く。影響の一覧は道具が毎回出すので書かない"]
    for k in KEYS:
        if k in NOTES:
            lines.append(f"# {NOTES[k]}")
        lines.append(CL._dump({k: doc[k]}).rstrip("\n") + ("   # 前の文を読んだ版" if k == "base" else ""))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


# ---------------------------------------------------------------- 承認の記録（GitHub の画面で人が起動する workflow から）
def approve(root, cid: str, side: str, by: str, on: str) -> dict:
    """受託側か発注元の承認を、台帳に記録する。双方がそろったら判断を「承認」にする。費用・日程・契約の欄は書かない。"""
    root = pathlib.Path(root)
    row = next((r for r in CL.load(root) if s(r.get("id")) == cid), None)
    if row is None:
        raise ValueError(f"変更管理台帳に {cid} が無い")
    if side not in SIDES:
        raise ValueError(f"承認する側は {'・'.join(SIDES)} のどちらか（受けた値: {side}）")
    if not s(by):
        raise ValueError("承認した人が空")
    if CL._date(on) is None:
        raise ValueError(f"承認した日が日付でない（{on}。2027-01-08 の形で書く）")
    if s(row.get("decision")) in ("却下", "保留"):
        raise ValueError(f"{cid} の判断は「{s(row.get('decision'))}」。台帳の判断を空に戻してから承認する")
    key = SIDES[side]
    if CL._approved(row, key):
        raise ValueError(f"{side}の承認の記録がもうある（{s(row.get(f'approved_{key}_by'))}）")
    doc = load(root, cid)
    bad = [m for _, c, w, m in check(root) if w == path_of(cid) and c in ("CH9", "CH10", "CH10.書きかけ", "CH13")]
    if bad:
        raise ValueError("承認する前に直す: " + " ／ ".join(bad))
    if s(row.get("approved_file")) and s(row.get("approved_file")) != fingerprint(doc):
        raise ValueError(f"{cid}: もう一方の承認の後に、変更の中身が変わっている")
    fields = {f"approved_{key}_by": s(by), f"approved_{key}_on": s(on), "approved_file": fingerprint(doc),
              "approved_commit": impact.git(root, "rev-parse", "--short", "HEAD").stdout.strip()}
    if all(k == key or CL._approved(row, k) for k in SIDES.values()):
        fields |= {"decision": CL.DECISIONS[0], "decided_by": fields.get("approved_client_by") or s(row.get("approved_client_by")),
                   "decided_on": max(s(on), s(row.get("approved_client_on")), s(row.get("approved_vendor_on")))}
    p = root / CL.FILE
    text = set_fields(p.read_text(encoding="utf-8"), "items", cid, fields)
    yaml.safe_load(text)
    p.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    return fields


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
            by.setdefault(f"変更 {'・'.join(map(str, nos))} の決まりに合わせるかを見る", []).extend(map(src.name, group))
        put(kind, by)
    kept: dict[str, int] = {}
    for m in _dicts(doc.get("master_values")):
        if _list(m.get("keep")):
            kept[s(m.get("at"))] = kept.get(s(m.get("at")), 0) + len(_list(m.get("keep")))
    if kept:
        out.append(("データ", [f"{src.name(i)}に {n} 項目" for i, n in kept.items()], "項目を足す"))
    n, u = _tests(ids, src)
    if n or u:
        names = [x for x in (f"受け入れのシナリオ {n} 本" if n else "", f"単体テスト仕様 {u} 件" if u else "") if x]
        out.append(("テスト", names, f"変える {len(ids)} つの機能に付いている数。この中から、直す物とやり直す物を選ぶ"))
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
    return out


def targets(doc: dict, src: Source) -> list[str]:
    """変える要件の名前（台帳の「影響する要件と成果物」に入れる）。"""
    out = [src.name(rid) if (rid := src.id_of(c)) else f"{s(c.get('name'))}（新しい機能）" for c in _dicts(doc.get("changes"))]
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- 原則の「いつから・由来」
def since(root) -> dict[tuple[str, str], str]:
    """反映した変更が変えた・足した原則 {(機能, 原則の番号): 「第 3 版から（CR-001 で変更）」}。変わっていない原則は入らない。"""
    root = pathlib.Path(root)
    docs = files(root)
    out: dict[tuple[str, str], str] = {}
    src = None
    for r in CL.load(root):
        doc, version = docs.get(s(r.get("id"))), s(r.get("fixed_version"))
        if not isinstance(doc, dict) or not version or not is_approved(r):
            continue
        v = version_of(version)
        for p in _dicts(doc.get("principles")):
            word = {"変える": "変更", "足す": "追加"}.get(s(p.get("effect")))
            if word:
                src = src or Source(root)
                out[src.id_of(p), s(p.get("number"))] = (f"第 {v[1]} 版から" if v else f"{version} から") + f"（{s(r.get('id'))} で{word}）"
    return out


# ---------------------------------------------------------------- 番号 1 つから全部をたどる
def show(root, cid: str) -> str:
    root = pathlib.Path(root)
    row = next((r for r in CL.load(root) if s(r.get("id")) == cid), None) or {}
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
            ("決めてほしいこと", "questions", lambda q: f"{s(q.get('ask'))} → 案: {s(q.get('propose'))}")):
        if _dicts(doc.get(key)):
            out += ["", f"### {title}", ""] + [f"- {form(x)}" for x in _dicts(doc[key])]
    out += ["", "### 影響する所", ""] + [f"- {k}: {'・'.join(names)} — {what}" for k, names, what in effects(root, doc, src, each=True)]
    out += ["", "### 承認と反映", "", line("判断", row.get("decision"))]
    out += [line(f"{label}の承認", " ".join(x for x in (s(row.get(f"approved_{side}_by")), s(row.get(f"approved_{side}_on"))) if x)) for side, label in CL.APPROVALS]
    out += [line("承認した版", row.get("approved_commit")), line("反映した版", row.get("fixed_version"))]
    return "\n".join(out)
