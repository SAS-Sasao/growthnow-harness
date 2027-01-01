#!/usr/bin/env python3
"""impact — 2 つの版の原本の YAML を ID ごとに比べ、変わった ID と、それを参照している下流を出す（改訂の入口が使う）。

  python tools/impact.py                          # 前回の設計チームが読んだ要件の版（実行の記録の read_versions.req）と作業ツリーを比べる。
                                                  # 記録が無ければ最新のフェーズゲートのタグ（req/* か spec/*）
  python tools/impact.py --from 1a2b3c4           # コミットの SHA（前回の read_versions.req）でもタグでも比べられる
  python tools/impact.py --from req/v1 --to req/v2
  python tools/impact.py --json
  python tools/impact.py --from req/v1 --to req/v2 --ids FN-012,BR-003   # 指定した ID だけ下流をたどる

確かめる段を選ぶ出し方（backlog 132。人が確かめる単位を「起点の ID × 下流の文書」の組にする）:
  python tools/impact.py --stage 設計             # 起点は設計より前の段（決定・要件）のファイルの中で変わった ID。下流は設計とその後の段の文書
  python tools/impact.py --stage 設計 --record    # 出した組を docs/00-project/impact-reviews.yaml に要確認として足す
  python tools/impact.py confirm <組の ID> --by <呼び名> --result 直した|直さなくてよい --note "…"
  python tools/impact.py --rows                   # 行の単位の出し方（--stage を付けないときと同じ。互換のため）
  - 注記の欄（status・inquiry・source など）だけの変更と、名前の対応表（docs/00-project/renames.yaml）の言い換えだけの変更は要確認にしない
  - 原本の書き方に後から増えた欄（ADDED_KEYS）を初めて書いただけの変更は「欄を足しただけ」として件数だけ出し、要確認にしない。
    次からの変更は今までどおり中身の変更にする。初めてかどうかは、比べる版に加えて最新の凍結の版（spec/vN）で決める:
    凍結の版に欄があれば中身が今と同じとき、無ければその版で機能の業務が範囲（anchor_businesses）に入っていないときだけ「初めて」とみなす。
    初めての凍結の前は、--record が記録（impact-reviews.yaml の added）に残した欄の指紋と比べ、違えば中身の変更にする
  - 根拠の参照（basis・inquiry・blocks・source・decided_by・affects・supersedes・question）はたどらない。後の段へだけたどる
  - 確認済の組は、起点の中身の指紋がまた変わるまで出さない

- 比べるもの: docs/00-project/decisions.yaml・docs/01-requirements/・docs/02-design/・specs/design/・specs/unit/ の YAML
- 下流: 外部キー（spec_check の REF_KEYS）・同じ ID を引き継いで広げる設計のファイル・Gherkin のタグ・単体テスト仕様の from
- 段: 決定 → 要件 → 設計 → 受け入れ（Gherkin）→ 単体テスト仕様。下流は段をまたいでたどる（推移的）
- 要件のタグは任意（2026-12-21 オーナー決定）。設計チームはタグを待たずに要件の原本を読み、読んだコミットの SHA を
  実行の記録（docs/00-project/runs/*-design.yaml）の read_versions.req に残す。改訂の差はその SHA から取る
終了コード: 比べる版が無いとき・--stage で影響の記録の file が決まった置き場所の外の行があるとき 2。それ以外は 0（変わったものがあっても 0）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import hashlib
import json
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import source_yaml as yaml  # noqa: E402
from spec_check import ID_RE, REF_KEYS, items_of  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
PREFIXES = ("docs/00-project/decisions.yaml", "docs/01-requirements/", "docs/02-design/", "specs/design/", "specs/unit/")
# 確かめの段の名前と順はここだけに書く（ほかは STAGE_NAMES・ORDER から引く）。段は原本の置き場所の層（決定・要件・設計・
# シナリオ・単体テスト仕様）で、フェーズの原本（目録の legend.phases。基本設計・詳細設計・実装と単体テスト…）とは別の区分。
# 1 つの層を複数のフェーズが書く（設計の層は基本設計と詳細設計）ため、フェーズの原本からは読まない
STAGE_NAMES = ("決定", "要件", "設計", "受け入れ", "単体テスト仕様")
DECISION, REQUIREMENT, DESIGN, ACCEPTANCE, UNIT = STAGE_NAMES
STAGES = [("docs/00-project/", DECISION), ("docs/01-requirements/", REQUIREMENT), ("docs/02-design/", DESIGN),
          ("specs/design/", DESIGN), ("specs/features/", ACCEPTANCE), ("specs/unit/", UNIT)]
TAG_RE = re.compile(rf"@({id_shapes.TAG_ID})\b")
ORDER = {n: i for i, n in enumerate(STAGE_NAMES)}
STALE, DEFERRED, DONE = "要確認", "後の段で確かめる", "確認済"   # 記録の状態。DEFERRED は間接の組（後の段で出すまで関門を止める）
REVIEWS = "docs/00-project/impact-reviews.yaml"   # 組ごとの確かめの記録（要確認 → 確認済）
RENAMES = "docs/00-project/renames.yaml"           # 名前の対応表（旧 → 新）。案件にあれば言い換えの区別に使う
# 注記の欄: ここだけが変わっても下流の作りは変わらない（問合せの状態・出典・反映先・札）
NOTE_KEYS = {"status", "inquiry", "source", "decided_by", "open", "blocks", "answer", "answered_on", "note", "notes", "label", "reflected_to"}
# 原本の書き方に後から増えた欄: 前の版の行に無く、今の行に初めて書いただけなら、下流の作りは変わらない（今ある決めを、読む人のために並べ直す欄）
ADDED_KEYS = {("docs/01-requirements/", "functional-requirements.yaml"): {"when", "main_br", "principles", "principles_retired"},
              ("docs/02-design/", "functions.yaml"): {"principle_checks"}}
ADDED = "欄を足しただけ"
NUMBERED = {"principles": "number", "principles_retired": "number", "principle_checks": "principle"}   # 番号で指す行の並び。並べ替えても中身は同じ
# 根拠の参照: 後の段が前の段を根拠に挙げるだけの参照。たどると要件の中・前の段へ広がる（試しの案件で 612 件）
BASIS_KEYS = {"basis", "inquiry", "blocks", "source", "decided_by", "affects", "supersedes", "question", "decision", "decisions"}
RESULTS = ("直した", "直さなくてよい")
DECISION_TOP = 3   # 決定の案内に出す affects の先の数（試しの案件で 100 件近くが 1 行に並んだ）
_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)   # libyaml があれば 10 倍ほど速い（結果は同じ）。時間の 9 割は YAML を読む所だった


def stage_of(path: str) -> str:
    for pf, name in STAGES:
        if path.startswith(pf):
            return name
    return "その他"


# ---------------------------------------------------------------- 版を読む
def git(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def latest_gate_tag(root: pathlib.Path) -> str | None:
    r = git(root, "tag", "-l", "req/*", "spec/*", "--sort=-creatordate")
    tags = r.stdout.split() if r.returncode == 0 else []
    return tags[0] if tags else None


def last_read(root: pathlib.Path) -> tuple[str, str] | None:
    """(前回の設計チームが読んだ要件の版, 実行の記録のファイル名)。新しい記録から見て、read_versions.req のある最初のもの。"""
    runs = root / "docs/00-project/runs"
    for p in sorted(runs.glob("*-design.yaml"), reverse=True) if runs.exists() else []:
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        rv = (doc.get("read_versions") or {}) if isinstance(doc, dict) else {}
        ref = str(rv.get("req") or "").strip() if isinstance(rv, dict) else ""
        if ref:
            return ref, p.name
    return None


def _wanted(rel: str) -> bool:
    return rel.endswith(".yaml") and rel.startswith(PREFIXES) or rel.startswith("specs/features/") and rel.endswith(".feature")


def snapshot(root: pathlib.Path, ref: str | None) -> dict[str, str]:
    """{相対パス: 中身}。ref が None なら作業ツリー。版は git を 2 回（一覧と、中身をまとめて）だけ呼んで読む。"""
    out: dict[str, str] = {}
    if ref is None:
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and _wanted(rel):
                out[rel] = p.read_text(encoding="utf-8")
        return out
    r = git(root, "ls-tree", "-r", "-z", ref, "--", "docs", "specs")
    if r.returncode != 0:
        raise SystemExit(f"impact: 版 {ref} を読めない: {r.stderr.strip()}")
    blobs = []
    for entry in r.stdout.split("\0"):
        if not entry:
            continue
        meta, rel = entry.split("\t", 1)
        kind, sha = meta.split()[1:3]
        if kind == "blob" and _wanted(rel):
            blobs.append((rel, sha))
    if not blobs:
        return out
    data = subprocess.run(["git", "-C", str(root), "cat-file", "--batch"], input="\n".join(sha for _, sha in blobs).encode() + b"\n",
                          capture_output=True, check=True).stdout
    pos = 0
    for rel, _ in blobs:
        head_end = data.index(b"\n", pos)
        size = int(data[pos:head_end].split()[2])
        out[rel] = data[head_end + 1:head_end + 1 + size].decode("utf-8")
        pos = head_end + 1 + size + 1
    return out


_PARSED: dict[str, object] = {}


def _load(text: str):
    """YAML を読む。同じ中身（2 つの版で変わっていないファイル）は 1 回だけ読む。"""
    key = hashlib.sha1(text.encode()).hexdigest()
    if key not in _PARSED:
        try:
            _PARSED[key] = yaml.load(text, Loader=_LOADER) or {}
        except yaml.YAMLError:
            _PARSED[key] = None
    return _PARSED[key]


def _by_number(rel: str, row: dict) -> dict:
    """後から増えた欄のうち、番号で指す行の並びを番号の順にそろえる（番号の無い行は後ろ）。"""
    keys = [k for k in added_keys(rel) if k in NUMBERED and isinstance(row.get(k), list)]
    at = lambda k: lambda x: n if isinstance(x, dict) and isinstance(n := x.get(NUMBERED[k]), int) else float("inf")  # noqa: E731
    return row | {k: sorted(row[k], key=at(k)) for k in keys} if keys else row


def records(snap: dict[str, str]) -> dict[str, dict[str, object]]:
    """{ID: {ファイル: 中身}}。items の行・processes・1 ファイル 1 件（エンティティ・決定表・画面）・API。"""
    out: dict[str, dict[str, object]] = {}
    for rel, text in snap.items():
        if not rel.endswith(".yaml"):
            continue
        doc = _load(text)
        if not isinstance(doc, dict):
            continue
        rows = items_of(doc) + [i for i in doc.get("processes") or [] if isinstance(i, dict)]
        if doc.get("id") and not rows:
            rows = [doc]
        for path, ops in (doc.get("paths") or {}).items() if isinstance(doc.get("paths"), dict) else []:
            for method, op in (ops or {}).items():
                if isinstance(op, dict) and op.get("x-id"):
                    rows.append(op | {"id": op["x-id"], "_op": f"{method.upper()} {path}"})
        for row in rows:
            if row.get("id"):
                out.setdefault(str(row["id"]), {})[rel] = _by_number(rel, row)
    return out


def refs_of(obj, key=None):
    """(キー, 参照している ID)。spec_check の walk と同じたどり方で、REF_KEYS と単体テスト仕様の from を見る。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from refs_of(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from refs_of(v, key)
    elif isinstance(obj, str) and (key in REF_KEYS or key == "from"):
        for i in ID_RE.findall(obj):
            yield key, i


# ---------------------------------------------------------------- 比べる
def diff(old: dict, new: dict) -> list[dict]:
    out = []
    canon = lambda v: json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)  # noqa: E731
    for i in sorted(set(old) | set(new)):
        if i not in old:
            out.append({"id": i, "change": "足した", "files": sorted(new[i])})
        elif i not in new:
            out.append({"id": i, "change": "消した", "files": sorted(old[i])})
        elif {f: canon(v) for f, v in old[i].items()} != {f: canon(v) for f, v in new[i].items()}:
            out.append({"id": i, "change": "変えた", "files": sorted(set(old[i]) | set(new[i]))})
    return out


def downstream(changed: list[dict], snap: dict[str, str], recs: dict[str, dict[str, object]]) -> list[dict]:
    """変わった ID を参照している下流を、推移的にたどる。"""
    graph: dict[str, list[tuple[str, str, str]]] = {}   # 参照される ID → [(参照する ID, ファイル, キー)]
    for i, files in recs.items():
        for rel, row in files.items():
            for key, ref in refs_of(row):
                if ref != i:
                    graph.setdefault(ref, []).append((i, rel, key))
    for rel, text in snap.items():                       # Gherkin のタグ
        if rel.endswith(".feature"):
            for ref in set(TAG_RE.findall(text)):
                graph.setdefault(ref, []).append((pathlib.PurePosixPath(rel).name, rel, "タグ"))
    seen: set[tuple[str, str]] = set()
    out = []
    start = {c["id"]: c for c in changed}
    queue = [(c["id"], c["id"]) for c in changed]
    # 同じ ID を広げる別のファイル（要件の FN を設計の functions.yaml が引き継ぐ等）
    for c in changed:
        for rel in sorted(recs.get(c["id"], {})):
            if rel not in c["files"] and (c["id"], rel) not in seen:
                seen.add((c["id"], rel))
                out.append({"id": c["id"], "file": rel, "stage": stage_of(rel), "via": f"{c['id']} を引き継ぐ"})
    while queue:
        cur, origin = queue.pop(0)
        for who, rel, key in graph.get(cur, []):
            if (who, rel) in seen or who in start:
                continue
            seen.add((who, rel))
            out.append({"id": who, "file": rel, "stage": stage_of(rel), "via": f"{cur} を {key} で参照（起点 {origin}）"})
            if ID_RE.fullmatch(who):
                queue.append((who, origin))
                for rel2 in sorted(recs.get(who, {})):
                    if (who, rel2) not in seen:
                        seen.add((who, rel2))
                        out.append({"id": who, "file": rel2, "stage": stage_of(rel2), "via": f"{who} を引き継ぐ（起点 {origin}）"})
    order = {name: k for k, (_, name) in enumerate(STAGES)}
    return sorted(out, key=lambda x: (order.get(x["stage"], 99), x["file"], x["id"]))


def run(root: pathlib.Path, ref_from: str | None, ref_to: str | None, ids: list[str] | None = None) -> dict:
    ref_from, note = run_base(root, ref_from)
    old_snap, new_snap = snapshot(root, ref_from), snapshot(root, ref_to)
    old, new = records(old_snap), records(new_snap)
    since = Since(root, rename_pairs(root))
    changed = _changed(old, new, since)
    for c in changed:
        o, n = old.get(c["id"], {}), new.get(c["id"], {})
        if c["change"] == "変えた" and set(o) == set(n):
            was, m = _plain(o), _without_added(o, n, since, c["id"])
            if all(_canon(was[f]) == _canon(m[f]) for f in o):
                c["change"] = ADDED
    if ids:   # 指定した ID だけ。版の間で変わっていない ID も、起点として下流をたどる
        changed = [c for c in changed if c["id"] in ids] + [
            {"id": i, "change": "指定（版の間では変わっていない）" if i in new or i in old else "指定（どちらの版にも無い）",
             "files": sorted(new.get(i) or old.get(i) or {})}
            for i in ids if i not in {c["id"] for c in changed}]
    return {"from": ref_from, "from_note": note, "to": ref_to or "作業ツリー", "ids": ids or [], "changed": changed,
            "downstream": downstream([c for c in changed if ids or c["change"] != ADDED], new_snap, new)} | since.note([c["change"] for c in changed])


# ---------------------------------------------------------------- 確かめる段を選び、「起点 × 下流の文書」の組で出す（backlog 132）
def _strip(v):
    if isinstance(v, dict):
        return {k: _strip(x) for k, x in v.items() if k not in NOTE_KEYS}
    if isinstance(v, list):
        return [_strip(x) for x in v]
    return v


def _canon(v, strip: bool = False) -> str:
    return json.dumps(_strip(v) if strip else v, ensure_ascii=False, sort_keys=True, default=str)


def rename_pairs(root: pathlib.Path) -> list[tuple[str, str]]:
    """名前の対応表の (旧, 新)。長い旧の名前から置き換える。"""
    p = root / RENAMES
    if not p.exists():
        return []
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return []
    pairs = [(r.get("old"), r.get("new")) for r in doc.get("state_values") or [] if isinstance(r, dict)]
    for r in doc.get("tables") or []:
        if isinstance(r, dict):
            pairs += [(r.get("old_table"), r.get("new_table")), (r.get("old_name"), r.get("new_name"))]
    return sorted({(str(o), str(n)) for o, n in pairs if o and n and o != n}, key=lambda x: -len(x[0]))


def _renamed(text: str, pairs: list[tuple[str, str]]) -> str:
    for o, n in pairs:
        text = text.replace(o, n)
    return text


def _fields(old: dict, new: dict) -> list[str]:
    keys = set()
    for f in set(old) | set(new):
        a, b = old.get(f), new.get(f)
        if isinstance(a, dict) and isinstance(b, dict):
            keys |= {k for k in set(a) | set(b) if _canon(a.get(k)) != _canon(b.get(k))}
    return sorted(keys)


def added_keys(rel: str) -> set[str]:
    """そのファイルに後から増えた欄の名前（ADDED_KEYS）。ファイルの名前まで合うときだけ。"""
    return next((k for (pf, name), k in ADDED_KEYS.items() if rel.startswith(pf) and pathlib.PurePosixPath(rel).name == name), set())


def _empty(v) -> bool:
    return v is None or v in ("", [], {})


class Since:
    """後から増えた欄を、初めて書いただけか。最新の凍結の版（spec/vN）の中身と範囲（project.yaml の anchor_businesses）で決める。

    比べる版の既定は前回の設計が読んだ要件の版で、凍結の版より古いことがある。そこに欄が無いことだけで決めると、凍結の後の変更まで
    「足しただけ」に見える。範囲を比べる版で見ると、設計の入口の版から比べたときに、設計の中で初めて書いた確かめ方が要確認になる。"""

    def __init__(self, root: pathlib.Path, renames: list[tuple[str, str]]):
        self.root, self.renames = root, renames

    @functools.cached_property
    def _tag(self) -> str | None:
        import function_anchor   # 向こうがこの道具を読むので、使うときに読む
        return function_anchor.frozen_tag(self.root)

    @functools.cached_property
    def _rows(self) -> dict:
        return records(snapshot(self.root, self._tag)) if self._tag else {}

    def note(self, kinds) -> dict[str, str]:
        """「足しただけ」と数えた物があるのに、凍結の版が手元に無いときの一言 {tag_note: 文}。ほかのときは空。"""
        if ADDED not in kinds or self._tag:
            return {}
        return {"tag_note": f"凍結の版（spec/vN）が手元に無いので、「{ADDED}」は凍結の前とみなして数えた。凍結した案件なら `git fetch --tags` で取ってから回し直す"}

    @functools.cached_property
    def seen(self) -> dict[tuple[str, str, str], set[str]]:
        """--record が残した、足しただけの欄の指紋 {(機能, ファイル, 欄): 指紋の組}。前の形の記録には無い。
        2 つの枝の記録を両方残すと、同じ欄に違う指紋が並ぶ。どちらで設計したかが分からないので、全部と合わなければ要確認にする。"""
        out: dict[tuple[str, str, str], set[str]] = {}
        for x in _kept(self.root):
            out.setdefault((str(x.get("origin")), str(x.get("file")), str(x.get("field"))), set()).add(str(x.get("fingerprint")))
        return out

    @functools.cached_property
    def _scoped(self) -> set[str]:
        """最新の凍結の版で、範囲に入っていた機能。"""
        import function_anchor
        if not self._tag:
            return set()
        with function_anchor.Frozen(self.root, self._tag) as a:
            return set(a.functions())

    def first(self, i: str, rel: str, key: str, value) -> bool:
        """比べる版に無い欄 key の今の中身 value（無ければ None）が、初めて書いただけのものか。凍結の版に欄があれば、中身が同じとき。
        欄が無ければ、その版で範囲に入っていない機能（凍結の版が無いときも）で、記録に指紋が無いか、指紋が同じとき。"""
        was = ((self._rows.get(i) or {}).get(rel) or {}).get(key)
        if _empty(was):
            if i in self._scoped:
                return value is None
            return self.seen.get((i, rel, key), set()) <= {_value_print(value), _value_print(value, [(n, o) for o, n in self.renames])}
        return _canon(value, True) in (_canon(was, True), _renamed(_canon(was, True), self.renames))


def _value_print(value, renames=()) -> str:
    """欄 1 つの中身（注記の欄を除く）の指紋。記録には前の文が残らないので、言い換えは今の文を旧い名前に戻して比べる。"""
    return hashlib.sha1(_renamed(_canon(value, True), sorted(renames, key=lambda x: -len(x[0]))).encode()).hexdigest()[:12]


def _changed(old: dict, new: dict, since: Since) -> list[dict]:
    """diff に、記録した後に欄を全部消して比べる版と同じ中身に戻った ID を足す（2 つの版の差には出ない）。"""
    out = diff(old, new)
    have = {c["id"] for c in out}
    back = {i for i, rel, k in since.seen if i in old and i in new and i not in have and rel in new[i]
            and _empty(new[i][rel].get(k)) and not since.first(i, rel, k, None)}
    return sorted(out + [{"id": i, "change": "変えた", "files": sorted(new[i])} for i in back], key=lambda c: c["id"])


def _plain(rows: dict) -> dict:
    """後から増えた欄のうち、空のものを除いた行（空で置いた欄は、欄が無いのと同じ）。"""
    return {rel: {k: v for k, v in row.items() if not (k in added_keys(rel) and _empty(v))} if isinstance(row, dict) else row for rel, row in rows.items()}


def _without_added(old: dict, new: dict, since: Since, i: str) -> dict:
    """new の行から、後から増えた欄のうち、初めて書いただけのものを除く {ファイル: 行}。凍結の後に消した欄は、空（None）で残す。"""
    was, out = _plain(old), _plain(new)
    for rel, row in out.items():
        if isinstance(row, dict) and isinstance(was.get(rel), dict):
            fresh = {k: row.pop(k, None) for k in added_keys(rel) if k not in was[rel]}
            row.update({k: v for k, v in fresh.items() if not since.first(i, rel, k, v)})
    return out


def origins(old_snap: dict, new_snap: dict, stage: str, since: Since) -> list[dict]:
    """確かめる段より前の段のファイルの中で変わった ID と、その変化の種類（中身・注記だけ・言い換えだけ・欄を足しただけ）。"""
    before = lambda rel: ORDER.get(stage_of(rel), 99) < ORDER[stage]   # noqa: E731
    old = records({k: v for k, v in old_snap.items() if before(k)})
    new = records({k: v for k, v in new_snap.items() if before(k)})
    out, renames = [], since.renames
    for c in _changed(old, new, since):
        o, n = old.get(c["id"], {}), new.get(c["id"], {})
        if c["change"] != "変えた" or _canon(o) == _canon(n):   # 同じなのは、記録した後に欄を消した ID（_changed）だけ
            kind = "中身"
        elif {f: _canon(v, True) for f, v in o.items()} == {f: _canon(v, True) for f, v in n.items()}:
            kind = "注記だけ"
        elif {f: _renamed(_canon(v, True), renames) for f, v in o.items()} == {f: _canon(v, True) for f, v in n.items()}:
            kind = "言い換えだけ"
        elif set(o) == set(n) and _soft_rows(_plain(o), _without_added(o, n, since, c["id"]), renames):
            kind = ADDED
        else:
            kind = "中身"
        out.append(c | {"kind": kind, "fields": _fields(o, n), "fingerprint": _fingerprint(n)})
    return out


def _fingerprint(rows: dict, before: str | None = None) -> str:
    """起点の行（注記の欄を除く）の指紋。確認済の組は、これが変わるまで出さない。

    組の指紋は before に組の下流のファイルの段を渡し、その段より前の段にある起点の行だけから作る（受け入れの組なら
    決定・要件・設計の行、設計の組なら決定・要件の行）。回す段に依らないので、段を替えて回し直しても確認済は戻らない
    （独立レビュー rev83 の指摘 3）。下流より前の段の行が変われば、その組が出るどの段で回しても戻る（見直し 4904f372 の A。
    前の形は起点の ID がいちばん前の段で持つ行だけから作り、設計の行の変更で受け入れ・単体テスト仕様の組が戻らなかった）。"""
    if before is not None:
        rows = {r: v for r, v in rows.items() if ORDER.get(stage_of(r), 99) < ORDER[before]}
    return hashlib.sha1(_canon({f: _strip(v) for f, v in sorted(_plain(rows).items())}).encode()).hexdigest()[:12]


def _soft(old: dict, new: dict, before: str, since: Since, i: str) -> bool:
    """組の下流の段（before）より前の段の行の全部で、変化が注記だけか、名前の対応表の言い換えだけか、欄を足しただけか。"""
    pick = lambda d: {r: v for r, v in d.items() if ORDER.get(stage_of(r), 99) < ORDER[before]}   # noqa: E731
    o, n = pick(old), pick(new)
    return set(o) == set(n) and _soft_rows(_plain(o), _without_added(o, n, since, i), since.renames)


def _soft_rows(o: dict, n: dict, renames: list[tuple[str, str]]) -> bool:
    return all(_canon(n[f], True) in (_canon(o[f], True), _renamed(_canon(o[f], True), renames)) for f in o)


def forward(starts: list[str], snap: dict[str, str], recs: dict[str, dict[str, object]], stage: str) -> list[dict]:
    """起点から後の段へだけたどる（一歩ごとに段が進む参照だけ。根拠の参照は除く）。確かめる段とその後の段の行を返す。
    同じ段の中の派生（要件の BR → FN）は、その段のチームが直し、直した行が次の起点になる。"""
    graph: dict[str, list[tuple[str, str, str]]] = {}
    for i, files in recs.items():
        for rel, row in files.items():
            for key, ref in refs_of(row):
                if ref != i and key not in BASIS_KEYS:
                    graph.setdefault(ref, []).append((i, rel, key))
    for rel, text in snap.items():
        if rel.endswith(".feature"):
            for ref in set(TAG_RE.findall(text)):
                graph.setdefault(ref, []).append((pathlib.PurePosixPath(rel).name, rel, "タグ"))
    level = lambda rel: ORDER.get(stage_of(rel), 99)   # noqa: E731
    out, seen = [], set()
    for origin in starts:
        at = min((level(f) for f in recs.get(origin, {})), default=0)
        queue = [(origin, at)]
        # 同じ ID を後の段のファイルが引き継ぐ（要件の FN を設計の機能一覧が持つ等）
        for rel in sorted(recs.get(origin, {})):
            if level(rel) > at and (origin, origin, rel) not in seen:
                seen.add((origin, origin, rel))
                out.append({"origin": origin, "id": origin, "file": rel, "via": f"{origin} を引き継ぐ", "from_level": at})
        visited = {origin}
        while queue:
            cur, cur_level = queue.pop(0)
            for who, rel, key in graph.get(cur, []):
                if level(rel) <= cur_level or (origin, who, rel) in seen:   # 一歩ごとに後の段へだけ進む（同じ段の横の参照で 1 つの起点が 156 文書に広がった。2026-12-25 実測）
                    continue
                seen.add((origin, who, rel))
                out.append({"origin": origin, "id": who, "file": rel, "via": f"{cur} を {key} で参照", "from_level": cur_level})
                if ID_RE.fullmatch(who) and who not in visited:
                    visited.add(who)
                    queue.append((who, level(rel)))
    return [r for r in out if level(r["file"]) >= ORDER[stage]]


def _ledger(root: pathlib.Path) -> dict:
    p = root / REVIEWS
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return doc if isinstance(doc, dict) else {}


def _kept(root: pathlib.Path) -> list[dict]:
    """記録の added（足しただけの欄の指紋）の行。並びでない・欄の欠けた行があれば、所を言って止める（ValueError）。
    読み飛ばすと、記録した後に変えた文が「足しただけ」に見え、次の --record が変えた後の指紋を書いてしまう。"""
    doc = _ledger(root)
    if "added" not in doc:
        return []
    rows, need = doc["added"], ("origin", "file", "field", "fingerprint")
    if not isinstance(rows, list):
        bad = ["行の並びでない"]
    else:
        lacks = [[k for k in need if not isinstance(x.get(k), (str, int, float)) or x[k] == ""] if isinstance(x, dict) else ["行の全部"] for x in rows]
        bad = [f"{n} 行目の {'・'.join(ks)}" for n, ks in enumerate(lacks, 1) if ks]
    if bad:
        raise ValueError(f"{REVIEWS} の added（足しただけの欄の指紋）が読めない: {'／'.join(bad)}。1 行に {'・'.join(need)} の 4 つが要る。"
                         "消すと、その後の変更が要確認にならないので、Git の前の版の行に戻してから回し直す")
    return rows


def _items(root: pathlib.Path) -> list[dict]:
    """記録の items。並びでない・行に id が無いときは、所を言って止める（ValueError）。同じ組の行は 1 つにまとめる。
    2 つの枝の記録を両方残すと同じ組が 2 行並び、confirm と run_stage が別の行を見て、確かめても要確認のまま止まり続けるため。
    まとめるときは確認済でない行を残す（片方の枝だけ確かめた組は、確かめ直す）。どちらも確認済なら後の行を残す。"""
    rows = _ledger(root).get("items") or []
    if not isinstance(rows, list):
        bad = ["行の並びでない"]
    else:
        bad = [f"{n} 行目{'の id が無い' if isinstance(x, dict) else 'が行の形でない'}" for n, x in enumerate(rows, 1)
               if not (isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"])]
    if bad:
        raise ValueError(f"{REVIEWS} の items が読めない: {'／'.join(bad)}。書き足した行は直し、手で崩した所は Git の前の版の行に戻してから回し直す")
    return one_per_pair(rows)


def one_per_pair(rows: list[dict]) -> list[dict]:
    """同じ組の行を 1 つにまとめる（確認済でない行を残し、どちらも確認済なら後の行）。id の無い行はそのまま残す。
    案件概要の数え（tools/onboarding.py）も同じまとめ方を使う。"""
    out: dict = {}
    for n, x in enumerate(rows):
        key = x["id"] if isinstance(x.get("id"), str) and x["id"] else n
        if key not in out or out[key].get("status") == DONE:
            out[key] = x
    return list(out.values())


def _write_ledger(root: pathlib.Path, items: list[dict], added: list[dict], changes: list[dict] | None = None) -> None:
    """記録を書き直す。changes（追加開発の変更ごとの確かめ。tools/change_file.py の reviewed）は、渡さなければ今ある物を残す。"""
    changes = _ledger(root).get("changes") if changes is None else changes
    p = root / REVIEWS
    p.parent.mkdir(parents=True, exist_ok=True)
    head = "# 影響の確かめの記録（tools/impact.py が足し、confirm で確認済にする）。組の ID は「起点の ID>下流のファイル」\n"
    p.write_text(head + yaml.safe_dump({"items": items} | ({"added": added} if added else {}) | ({"changes": changes} if changes else {}), allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")


def _added_rows(root: pathlib.Path, old: dict, new: dict, stage: str, since: Since) -> list[dict]:
    """記録に残す、足しただけの欄の指紋（確かめる段より前の段のファイルだけ）。前からある行は書き換えない。"""
    out = _kept(root)
    for i in sorted(set(old) & set(new)):
        was = _plain(old[i])
        for rel, row in sorted(_plain(new[i]).items()):
            if ORDER.get(stage_of(rel), 99) < ORDER[stage] and rel in was:
                out += [{"origin": i, "file": rel, "field": k, "fingerprint": _value_print(row[k])} for k in sorted(added_keys(rel))
                        if k in row and k not in was[rel] and (i, rel, k) not in since.seen and since.first(i, rel, k, row[k])]
    return out


def run_stage(root: pathlib.Path, stage: str, ref_from: str | None, ref_to: str | None, record: bool = False,
              split: bool = True) -> dict:
    """確かめる段（決定と要件の後の段）を選び、要確認の組を出す。record なら記録に足す。

    split（既定）: 組の行のどれかが、確かめる段より前の段の ID から直に届くときだけ出す。確かめる段かその後の段の行を
    経てだけ届く組（例: 要件の機能 → 設計の決定表 → 単体テスト仕様）は、間の行を直した後で確かめる「後の段で確かめる組」
    （deferred。due は下流のファイルの段）に分ける。捨てずに記録に残し、その段で出して確かめるまで関門（OB5）を止める。
    出す組と後の段の組の和は、split=False の組と同じ（試験で確かめる）。"""
    if stage not in ORDER or ORDER[stage] == 0:
        raise ValueError(f"確かめる段は {'・'.join(k for k, v in ORDER.items() if v)} のどれか（受けた値: {stage}）")
    base = run_base(root, ref_from)
    ref_from, note = base
    old_snap, new_snap = snapshot(root, ref_from), snapshot(root, ref_to)
    since = Since(root, rename_pairs(root))
    orig = origins(old_snap, new_snap, stage, since)
    content = [o for o in orig if o["kind"] == "中身"]
    recs = records(new_snap)
    items = _items(root)
    by_id = {i["id"]: i for i in items}
    # 手で書いた行の file が決まった置き場所の外だと、段が決まらず確かめられない。黙って飛ばさず、行を言って止める（記録は書かない）
    outside = [i for i in items if i.get("file") and stage_of(str(i["file"])) not in ORDER]
    if outside:
        raise ValueError(f"{REVIEWS} の {len(outside)} 行の file が決まった置き場所（{'・'.join(p for p, _ in STAGES)}）の外にある。file を直すか行を消す: "
                         + "／".join(f"id: {i.get('id')}（file: {i['file']}）" for i in outside))
    old_recs = records(old_snap)
    # 確かめた後に、後から増えた欄を初めて書いただけの組は戻さない。記録の指紋は今の原本の指紋に進める（進めないと、比べる版が
    # 進んだときに全部戻る。record のときだけファイルに残る）。次からの変更は戻る
    for i in items:
        if i.get("status") == DONE and i.get("origin") and i.get("file"):
            o, at = str(i["origin"]), stage_of(str(i["file"]))
            now, full = recs.get(o, {}), _fingerprint(recs.get(o, {}), at)
            if i.get("fingerprint") != full and i.get("fingerprint") == _fingerprint(_without_added(old_recs.get(o, {}), now, since, o), at):
                i["fingerprint"] = full
    # 記録の確認済の行は、起点に出たかに依らず、段を回すたびに今の原本から作り直した指紋と比べる（変更を取り下げて元に
    # 戻すと比べる元と今が同じになり起点が 0 件になる。行を消す・ID を付け替えるも同じ。見直し 7eb0726f の F）
    # 確認済でない行（要確認・後の段で確かめる）も毎回拾う。起点に出ない・起点からたどれない組が、どの出力にも出ずに
    # 関門だけを止め続けないように（見直し 205a8842 の H）
    moved = {i["id"]: i for i in by_id.values()
             if i.get("origin") and i.get("file") and (i.get("status") != DONE
             or _fingerprint(recs.get(str(i["origin"]), {}), stage_of(str(i["file"]))) != i.get("fingerprint"))}
    # 起点の変化が言い換えだけ・注記だけで、確認済の指紋が比べる元の行の指紋と同じなら戻さない（見直し 205a8842 の I）。
    # 記録の指紋は今の原本の指紋に進める（比べる元が言い換えの後へ進んだときに、改めて戻らないように）
    # 言い換えだけ・注記だけかは起点ごとでなく組ごとに、組の下流の段より前の段の行の全部で決める（起点ごとに決めると、
    # 要件の行が言い換えだけで設計の行が中身を変えたとき、受け入れ・単体テスト仕様の組が黙って通った。見直し 753a96ef）
    for pid, i in list(moved.items()):
        o, f = str(i["origin"]), str(i["file"])
        if (i.get("status") == DONE and _soft(old_recs.get(o, {}), recs.get(o, {}), stage_of(f), since, o)
                and _fingerprint(old_recs.get(o, {}), stage_of(f)) == i.get("fingerprint")):
            del moved[pid]
            if record:
                i["fingerprint"] = _fingerprint(recs.get(o, {}), stage_of(f))
    starts = [o["id"] for o in content]
    extra = sorted({str(i["origin"]) for i in moved.values()} - set(starts))
    rows = forward(starts, new_snap, recs, stage)
    # 比べ直しだけで足した起点からは、記録の組だけを拾う（設計チームが自分で直した設計の行から新しい組を作らない）
    rows += [r for r in forward(extra, new_snap, recs, stage) if f"{r['origin']}>{r['file']}" in moved]
    grouped: dict[str, dict] = {}
    for r in rows:
        pid = f"{r['origin']}>{r['file']}"
        g = grouped.setdefault(pid, {"id": pid, "origin": r["origin"], "file": r["file"], "stage": stage_of(r["file"]),
                                     "fingerprint": _fingerprint(recs.get(r["origin"], {}), stage_of(r["file"])),
                                     "rows": [], "direct": False})
        g["rows"].append({"id": r["id"], "via": r["via"]})
        g["direct"] = g["direct"] or r["from_level"] < ORDER[stage]
    for pid, i in moved.items():   # 今の原本からたどれない記録の組（起点の行を消した等）。回す段までは要確認、後の段は後の段で
        if pid not in grouped:
            grouped[pid] = {"id": pid, "origin": str(i["origin"]), "file": str(i["file"]), "stage": stage_of(str(i["file"])),
                            "fingerprint": _fingerprint(recs.get(str(i["origin"]), {}), stage_of(str(i["file"]))),
                            "rows": [], "direct": ORDER.get(stage_of(str(i["file"])), 99) <= ORDER[stage]}
    pairs, confirmed, deferred = [], [], []
    for g in sorted(grouped.values(), key=lambda g: (g["origin"], ORDER.get(g["stage"], 99), g["file"])):
        direct = g.pop("direct") or not split
        done = by_id.get(g["id"])
        if done and done.get("status") == DONE and done.get("fingerprint") == g["fingerprint"]:
            confirmed.append(g | {"status": DONE, "result": done.get("result")})
            continue
        if not direct and not (done and done.get("status") == STALE and done.get("fingerprint") == g["fingerprint"]):
            deferred.append(g | {"status": DEFERRED, "due": g["stage"]})   # 前に出して要確認のままの組は、要確認に留める
            status = DEFERRED
        else:
            pairs.append(g | {"status": STALE})
            status = STALE
        if record:
            row = {"id": g["id"], "origin": g["origin"], "file": g["file"], "stage": g["stage"], "status": status,
                   "fingerprint": g["fingerprint"], "from": ref_from, "result": None, "by": None, "on": None, "note": None}
            if status == DEFERRED:
                row["due"] = g["stage"]
            elif g["id"] in by_id:
                by_id[g["id"]].pop("due", None)
            if g["id"] in by_id:
                by_id[g["id"]].update(row)
            else:
                items.append(row)
                by_id[g["id"]] = row
    if record:
        _write_ledger(root, items, _added_rows(root, old_recs, recs, stage, since))
    # 決定の行の変更は下流の組に出ない（下流は決定を根拠の欄でしか指さず、根拠はたどらない）。affects の先を案内する
    decided = {}
    for o in content:
        for rel, row in recs.get(o["id"], {}).items():
            if stage_of(rel) == DECISION and isinstance(row, dict):
                decided[o["id"]] = sorted(set(ID_RE.findall(json.dumps(row.get("affects") or [], ensure_ascii=False))))
    return {"from": ref_from, "from_note": note, "to": ref_to or "作業ツリー", "stage": stage, "origins": orig,
            "pairs": pairs, "confirmed": confirmed, "deferred": deferred, "decision_affects": decided} | since.note([o["kind"] for o in orig])


def run_base(root: pathlib.Path, ref_from: str | None) -> tuple[str, str]:
    note = ""
    if not ref_from:
        lr = last_read(root)
        if lr:
            ref_from, note = lr[0], f"前回の設計チームが読んだ要件の版（{lr[1]}）"
        else:
            ref_from = latest_gate_tag(root)
    if not ref_from:
        raise LookupError("比べる版が無い（設計チームの実行の記録の read_versions.req も、フェーズゲートのタグ req/* か spec/* も無い。--from でコミットかタグを指定する）")
    return ref_from, note


def confirm(root: pathlib.Path, pair_id: str, by: str, result: str, note: str = "", today: str | None = None) -> dict:
    """組を確認済にする。result は「直した」か「直さなくてよい」。"""
    if result not in RESULTS:
        raise ValueError(f"--result は {'・'.join(RESULTS)} のどちらか（受けた値: {result}）")
    if not by.strip():
        raise ValueError("--by に確かめた人の呼び名を書く")
    items = _items(root)
    row = next((i for i in items if i["id"] == pair_id), None)
    if row is None:
        raise LookupError(f"記録に組 {pair_id} が無い（先に --stage … --record で足す）")
    row.update({"status": DONE, "result": result, "by": by, "on": today or dt.date.today().isoformat(), "note": note or None})
    row.pop("due", None)
    _write_ledger(root, items, _kept(root))
    return row


def stage_markdown(res: dict) -> str:
    frm = res["from"] + (f"。{res['from_note']}" if res.get("from_note") else "")
    kinds = {k: sum(1 for o in res["origins"] if o["kind"] == k) for k in ("中身", "注記だけ", "言い換えだけ", ADDED)}
    lines = [f"## 影響の確かめ（{res['stage']}。{frm} → {res['to']}）", "",
             f"要確認の組: {len(res['pairs'])} 件（確認済 {len(res['confirmed'])} 件）・下流の文書: {len({p['file'] for p in res['pairs']})} 件",
             f"後の段で確かめる組: {len(res.get('deferred') or [])} 件（確かめる段の行を経てだけ届く組。その段を --stage で確かめるまで関門を止める）",
             f"起点（{res['stage']}より前の段で変わった ID）: 中身 {kinds['中身']} 件・注記だけ {kinds['注記だけ']} 件・言い換えだけ {kinds['言い換えだけ']} 件・{ADDED} {kinds[ADDED]} 件（中身の変更だけを要確認にする）",]
    for dc, ids in (res.get("decision_affects") or {}).items():   # 決定ごとに 1 行。affects の先は件数と先頭 3 件（全部は --json）
        top = ids[:DECISION_TOP]
        more = f" ほか {len(ids) - len(top)} 件" if len(ids) > len(top) else ""
        lines.append(f"決定 {dc} の変更は下流の組に出ない。affects の先 {len(ids)} 件（{'・'.join(top) or 'affects が空'}{more}）を手で起点に足す"
                     f"（下流は `python tools/impact.py --ids {','.join(top) or '<ID>'}` で出す。全部は --json の decision_affects）")
    lines += [res["tag_note"]] if "tag_note" in res else []
    lines.append("")
    if res["pairs"]:
        lines += ["### 要確認の組", "", "| 組の ID | 起点 | 下流の文書 | 段 | 内訳（行） |", "|---|---|---|---|---|"]
        for p in res["pairs"]:
            inner = "<br>".join(f"{r['id']}（{r['via']}）" for r in p["rows"][:5]) + (f"<br>ほか {len(p['rows']) - 5} 行" if len(p["rows"]) > 5 else "")
            lines.append(f"| {p['id']} | {p['origin']} | {p['file']} | {p['stage']} | {inner} |")
        lines += ["", "確かめたら: `python tools/impact.py confirm <組の ID> --by <呼び名> --result 直した|直さなくてよい --note \"…\"`"]
    if res.get("deferred"):
        lines += ["", "### 後の段で確かめる組", "", "| 組の ID | 起点 | 下流の文書 | 確かめる段 |", "|---|---|---|---|"]
        lines += [f"| {p['id']} | {p['origin']} | {p['file']} | {p['due']} |" for p in res["deferred"]]
    if res["origins"]:
        lines += ["", "### 起点", "", "| 起点 | 変化 | 種類 | 変わった欄 |", "|---|---|---|---|"]
        lines += [f"| {o['id']} | {o['change']} | {o['kind']} | {'・'.join(o['fields']) or '—'} |" for o in res["origins"]]
    return "\n".join(lines)


def to_markdown(res: dict) -> str:
    frm = res["from"] + (f"。{res['from_note']}" if res.get("from_note") else "")
    lines = [f"## 影響範囲（{frm} → {res['to']}）", "", f"変わった ID: {len(res['changed'])} 件・影響する下流: {len(res['downstream'])} 件",
             *([res["tag_note"]] if "tag_note" in res else []), ""]
    if res["changed"]:
        lines += ["### 変わった ID", "", "| 段 | 変化 | ID | ファイル |", "|---|---|---|---|"]
        lines += [f"| {stage_of(c['files'][0]) if c['files'] else '—'} | {c['change']} | {c['id']} | {'<br>'.join(c['files'])} |" for c in res["changed"]]
        lines.append("")
    if res["downstream"]:
        lines += ["### 直すかを見る下流", "", "| 段 | ID | ファイル | 経路 |", "|---|---|---|---|"]
        lines += [f"| {d['stage']} | {d['id']} | {d['file']} | {d['via']} |" for d in res["downstream"]]
    return "\n".join(lines)


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "confirm":
        cp = argparse.ArgumentParser(prog="impact.py confirm", description="組を確認済にする")
        cp.add_argument("pair")
        cp.add_argument("--root", default=str(ROOT))
        cp.add_argument("--by", required=True)
        cp.add_argument("--result", required=True, choices=RESULTS)
        cp.add_argument("--note", default="")
        c = cp.parse_args(sys.argv[2:])
        try:
            row = confirm(pathlib.Path(c.root), c.pair, c.by, c.result, c.note)
        except (LookupError, ValueError) as e:
            print(f"impact: {e}", file=sys.stderr)
            return 2
        print(f"impact: {row['id']} を確認済（{row['result']}）にした")
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--from", dest="ref_from")
    ap.add_argument("--to", dest="ref_to")
    ap.add_argument("--ids", help="この ID だけ下流をたどる（カンマ区切り。行の単位の出し方）")
    ap.add_argument("--stage", help="確かめる段（設計・受け入れ・単体テスト仕様）。要確認の組を文書ごとに出す")
    ap.add_argument("--record", action="store_true", help="--stage で出した組を docs/00-project/impact-reviews.yaml に要確認として足す")
    ap.add_argument("--rows", action="store_true", help="行の単位で出す（--stage を付けないときと同じ）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    ids = [i.strip() for i in (a.ids or "").split(",") if i.strip()] or None
    try:
        if a.stage and not a.rows:
            res = run_stage(pathlib.Path(a.root), a.stage, a.ref_from, a.ref_to, record=a.record)
            print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else stage_markdown(res))
            return 0
        res = run(pathlib.Path(a.root), a.ref_from, a.ref_to, ids)
    except (LookupError, ValueError) as e:
        print(f"impact: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
