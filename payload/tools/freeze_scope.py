"""freeze_scope — 部分の凍結（`spec-release` の features）で、凍結する feature に関わる指摘だけを止める（backlog 153）。

spec_check が --release spec で出した指摘を、後から仕分ける（検査そのものは変えない）。
範囲の単位は機能（FN）。feature ファイルのタグ @FN-NNN が、その feature の機能になる。設計の部品（画面・API・バッチ・
外部 IF・決定表・エンティティ・テストなど）と問合せは、それを使う機能を持つ。

  指摘の相手が分かる … その中の機能が 1 つも凍結する feature に無ければ、対象外にする
  feature のファイル … そのファイルが凍結する feature でなければ、対象外にする
  PJ の管理（W・J・O・K1〜K4）… 仕様の凍結の中身でないので、いつも対象外にする
  相手が分からない … 文書と計画の検査（DOC_CODES）の警告は対象外にする。ほか（原本が読めない・指す先が無い・
                     どの機能にも結びつかない問合せなど）は、仕様の土台の不備として止める
  いつも止める（ALWAYS）… 原本が読めない・キーが書き換わっている（Y7）・参照の指す先が分からず範囲を決められない（ID の形でない値。Y6）・ID の重なり・残す理由とゲートの記録の形・客先向けの成果物への漏れ・
                     改版の記録の欠け（版の全体の物で、機能では分けられない。E4）・
                     共通の画面とアプリとして要る機能の抜け（V3・V4。どの画面もそれに頼る）・技術が置き場所で使えない（TF1。技術は全部の機能の土台）

範囲が決めきれないときは止める側に倒す。共通の画面・表に掛かる問合せは、止める機能が書いてあっても、
その画面・表を使う機能にも掛ける。機能へたどれない先（リスク・見積もりの行、ID でない語など）が 1 つでも
混ざる問合せは、凍結する機能に関わらないと言えないので止める。

対象外の指摘は消さず、エラーは警告に下げて残す（全部の凍結では止まる）。ゲートの記録にも残さない。
"""
from __future__ import annotations

import pathlib
import re

import id_shapes
import spec_check as SC

FEATURES_DIR = "specs/features"
OUT = "【部分の凍結の対象外】"
ALWAYS = {"Y1", "Y2", "Y5", "Y6", "Y7", "C3", "C4", "C5", "Q5", "K5", "V3", "V4", "E4", "TF1"}
MANAGEMENT = re.compile(r"^(W\d+|J\d+|O\d+|K[1-4])$")
DOC_CODES = re.compile(r"^(Z\d+|I\d+|E\d+|F\d+|X\d+|M\d+|L\d+|S\d+|H\d+)$")
TAG_RE = re.compile(rf"@({id_shapes.TAG_ID})\b")
ENTITY_RE = re.compile(r"エンティティ「([^」]+)」")
# 参照として読まない接頭も含める（id_shapes の定義）
ANY_ID = id_shapes.ANY_RE


def _feature_files(root: pathlib.Path, names: list[str]) -> list[str]:
    """--features の指定（specs/features からの名前。拡張子は省ける。フォルダは中の全部）を、ファイルの相対パスにする。"""
    base = root / FEATURES_DIR
    out: list[str] = []
    for n in names:
        found = [p for p in (base / n, base / f"{n}.feature") if p.is_file() and p.suffix == ".feature"]
        if not found and (base / n).is_dir():
            found = sorted((base / n).rglob("*.feature"))
        if not found:
            raise ValueError(f"{FEATURES_DIR} に {n} が無い")
        out += [p.relative_to(root).as_posix() for p in found]
    return out


def _ids(value) -> set[str]:
    return {i for v in SC.as_list(value) for i in SC.ID_RE.findall(str(v))}


def functions_by_id(repo) -> dict[str, set[str]]:
    """ID → その部品を使う機能（FN）。どの機能にも結びつかない ID は入らない。"""
    fns: dict[str, set[str]] = {}

    def give(i, funcs) -> None:
        if i and funcs and not str(i).startswith("FN-"):
            fns.setdefault(str(i), set()).update(funcs)

    docs = [d for d in list(repo.req.items()) + list(repo.design.items()) if isinstance(d[1], dict)]
    rows = [(n, r) for n, d in docs for r in SC.items_of(d) + [x for x in d.get("data_protection") or [] if isinstance(x, dict)]
            + [x for x in d.get("crosscutting") or [] if isinstance(x, dict)]]
    for name, row in rows:
        rid = str(row.get("id") or "")
        if rid.startswith("FN-"):
            fns.setdefault(rid, set()).add(rid)
            for key, val in SC.walk(row):   # 機能の行が指す部品（画面・API・バッチ・決定表・部品・業務要件）
                if key in SC.REF_KEYS and key not in ("inquiry", "question", "decided_by", "affects", "basis", "depends_on"):
                    for i in ANY_ID.findall(val):
                        if not i.startswith(("INQ-", "Q-", "DC-", "FN-")):
                            give(i, {rid})
        elif name not in ("inquiries.yaml", "scope.yaml"):   # 機能を指す行（画面・バッチ・IF・結合テスト・帳票など）
            give(rid, {i for i in _ids(row.get("fn")) if i.startswith("FN-")})
    for api, op in repo.api_ops():
        give(api, {i for i in _ids(op.get("x-fn")) if i.startswith("FN-")})
    for rid, rule in repo.rules.items():
        give(rid, {i for i in _ids(rule.get("fn")) if i.startswith("FN-")})
    # エンティティ: CRUD の表と、画面・IF の項目の行き先
    entity = {str(e.get("name")): eid for eid, e in repo.entities.items()}
    for c in SC.items_of(repo.d("crud.yaml")):
        give(entity.get(str(c.get("entity"))), {i for i in _ids(c.get("fn")) if i.startswith("FN-")})
    for owner, fields, key in [(sid, s.get("fields"), "maps_to") for sid, s in repo.screens.items()] + [
            (str(x.get("id")), x.get("fields"), k) for x in SC.items_of(repo.d("interfaces.yaml")) for k in ("to", "from")]:
        for f in fields or []:
            if isinstance(f, dict) and "." in str(f.get(key) or ""):
                give(entity.get(str(f[key]).split(".", 1)[0]), fns.get(owner))
    for rid, rule in repo.rules.items():
        for i in {i for _, v in SC.walk(rule) for i in SC.ID_RE.findall(v)}:
            if i.startswith(("EN-", "API-")):
                give(i, fns.get(rid))
    for _where, ut in repo.units:
        base = str(ut.get("from") or "").split("#")[0]
        give(ut.get("id"), {base} if base.startswith("FN-") else fns.get(base))
    # 業務要件 → 非機能・方式・業務の流れ
    for name, row in rows:
        rid = str(row.get("id") or "")
        if rid.startswith(("NF-", "AR-", "TS-")):
            give(rid, set().union(*[fns.get(b, set()) for b in _ids(row.get("br"))] or [set()]))
        elif rid.startswith("BR-"):
            give_to = _ids(row.get("process")) | _ids(row.get("requests"))
            for i in give_to:
                give(i, fns.get(rid))
    return fns


def _written_blocks(repo) -> dict[str, set[str]]:
    """問合せ・未決の ID → blocks に書いてある ID と、ID でない語（inquiry_links は 2 桁の画面の ID を落とすので、原本から読み直す）。"""
    out: dict[str, set[str]] = {}
    for name, doc in list(repo.req.items()) + list(repo.design.items()):
        if name in ("inquiries.yaml", "scope.yaml"):
            for it in SC.items_of(doc):
                out.setdefault(str(it.get("id")), set()).update(
                    i for v in SC.as_list(it.get("blocks")) for i in ANY_ID.findall(str(v)) or [str(v)])   # ID でない語はそのまま
    return out


def _tag_blocks(path: pathlib.Path) -> list[set[str]]:
    """feature のファイルのタグを、続いた @ の行ごと（1 つのシナリオ・ルール・機能に付けた組）にする。"""
    out: list[set[str]] = []
    block: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines() + [""]:
        s = line.strip()
        if s.startswith("@"):
            block |= set(TAG_RE.findall(s))
        elif block and not s.startswith("#"):
            out.append(block)
            block = set()
    return out


class Scope:
    def __init__(self, repo, names: list[str]):
        self.selected = set(_feature_files(repo.root, names))
        blocks = {f.relative_to(repo.root).as_posix(): _tag_blocks(f) for f in repo.features}
        self.fns = functions_by_id(repo)
        for tags in (b for bs in blocks.values() for b in bs):   # 同じシナリオのタグに書いた決定表などは、その機能のもの
            funcs = {t for t in tags if t.startswith("FN-")}
            for t in tags - funcs:
                if funcs:
                    self.fns.setdefault(t, set()).update(funcs)
        self.ids = set().union(*[b for f in self.selected for b in blocks.get(f, [])] or [set()])
        self.functions = {i for i in self.ids if i.startswith("FN-")}
        # 問合せ・未決: 止める先（blocks）と指してくる行の、全部の機能を合わせる（共通の画面・表は、使う機能へ広げる）
        rows, targets = SC.inquiry_links(repo)
        written = _written_blocks(repo)
        self.unbounded: set[str] = set()   # 影響の範囲を言い切れない問合せ・未決
        for tid in targets:
            refs = written.get(tid, set()) | {r for r, (_p, t) in rows.items() if tid in t}
            funcs = set().union(*[self.of(r) for r in refs] or [set()])
            if not all(self.of(r) for r in refs):
                self.unbounded.add(tid)
            elif funcs:
                self.fns[tid] = funcs
        self.entity = {str(e.get("name")): eid for eid, e in repo.entities.items()}

    def of(self, i: str) -> set[str]:
        return {i} if i.startswith("FN-") else self.fns.get(i, set())

    def outside(self, item: dict) -> bool:
        code, where = item["code"], str(item["where"]).split(":")[0]
        if code in ALWAYS:
            return False
        if where.startswith(FEATURES_DIR + "/") and where.endswith(".feature"):
            return where not in self.selected
        if MANAGEMENT.match(code):
            return True
        text = item.get("raw") or item["msg"]
        stem = pathlib.PurePosixPath(where).stem
        ids = set(SC.ID_RE.findall(text)) | {i for i in ANY_ID.findall(text) if i in self.fns}
        ids |= {stem} if SC.ID_RE.fullmatch(stem) or stem in self.fns else set()
        ids |= {self.entity[n] for n in ENTITY_RE.findall(text) if n in self.entity}
        if ids & self.unbounded:
            return False
        known = [i for i in ids if self.of(i)]
        if known:
            return not (ids & self.ids) and not set().union(*[self.of(i) for i in known]) & self.functions
        # 相手が分からない: 文書と計画の検査の警告だけ対象外。いつも誤り（priority が無い）は止める
        return bool(DOC_CODES.match(code)) and bool(item.get("priority"))


def apply(repo, items: list[dict], names: list[str]) -> list[dict]:
    """grade した指摘を仕分けて返す。範囲が決められないとき（凍結する feature に @FN が無い）は、全部の凍結と同じに見る。"""
    scope = Scope(repo, names)

    def info(msg: str) -> dict:
        return {"level": "info", "code": "G6", "where": FEATURES_DIR, "msg": msg, "raw": msg, "priority": ""}

    if not scope.functions:
        return items + [info("凍結する feature に @FN のタグが無く、範囲を決められないので、全部を止める対象にする")]
    out, low = [], 0
    for it in items:
        if it["level"] in ("error", "warn") and scope.outside(it):
            low += it["level"] == "error"
            it = {**it, "level": "warn", "msg": OUT + it["msg"], "out_of_scope": True}
        out.append(it)
    return out + [info(f"部分の凍結（{'・'.join(names)}。機能 {len(scope.functions)} 件）: 関わらないエラー {low} 件を警告に下げた"
                       "（全部の凍結では止まる）")]
