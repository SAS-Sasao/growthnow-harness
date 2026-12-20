#!/usr/bin/env python3
"""data_std — データ設計の標準（templates/standards/data.yaml）と、その検査（spec_check の D9〜D15）。

オーナー指摘 2026-12-21（設計チームを回す前）:「設計で作成されるエンティティやカラムが明らかに少ない。受注のステータスは何で管理するの？」
「共通のカラム（作成日時・更新日時・作成者・更新者・作成プログラム・更新プログラム）はどのテーブルでも持つべき」
「トランザクション系・マスタとも履歴が必要なテーブルは絶対ある。いつ誰がどう更新したのか追えない」
「テーブル名なのに『受注の明細』はない、名詞にするべき」「第 3 正規化まで考えるとテーブル数明確に足りなくね？」

ここで決めること（gen_ddl・design_books・spec_check が同じ読み方をする）:
  - 共通カラム: エンティティには書かず、物理の列（physical_attributes）で全テーブルに足す。DDL・テーブル一覧・テーブル定義書が同じ列を出す
  - 履歴: history.way が「履歴テーブル」なら {table}_history を足す（history_table）。「版の行」は適用開始・終了の列を持つ。「持たない」は理由
検査（Dn。警告は設計の承認 --release spec ではエラー。形の誤りはいつもエラー）:
  D9  共通カラム: エンティティの属性に共通カラムと同じ列がある（二重になる。警告）・外す列に理由が無い・知らない列を外す（エラー）
  D10 履歴の持ち方: history が無い（警告）・way が 3 つのどれでもない・版の行に適用開始と終了の列が無い・持たないに理由が無い（エラー）
  D11 エンティティの名前: 「の」で繋いだ名前・文の形（エラー。tools/naming.py の案を添える）/ 明細の名前がヘッダの名前 + 「明細」でない・
      属性の名前が「の」で繋いである（警告）
  D12 網羅: 概念データモデルの概念のエンティティに論理のエンティティが無い（除外は crud.yaml の concepts_excluded に理由つき）・
      元の概念のエンティティ（concept）が無い・業務の状態（業務要件の states）を持つエンティティが無いか、状態の列の値が業務の状態の並びを覆わない（警告）
  D13 正規化: 番号だけ違う繰り返しの列（第 1 正規形。明細に分ける）・外部キーで引けるマスタの属性の写し（第 3 正規形。
      写すのが正しいとき〈受注の時点の単価など〉は属性に snapshot: 理由）（警告）
  D14 ER: 主キーが無い・外部キーの先のエンティティか列が無い（エラー）/ どのエンティティとも外部キーでつながらない（警告。理由は standalone）
  D15 規模の目安: 属性（共通カラムを除く）が目安より少ない・業務が使う概念のエンティティより論理のエンティティが少ない（警告。目安の根拠は標準のファイル）

data_rows(repo) は要件 → データの落とし込みの行（概念のエンティティ → 論理のエンティティ、業務の状態 → 状態の列）を返す。
設計チームの「要件が設計の部品のどれに落ちたか」の点検の表（night-design の担当）のデータの側で、D12 も同じ行から出す。

  python tools/data_std.py --root .      # 案件の検査の D9〜D15 だけを出す
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

import yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
STANDARD = HERE / "templates/standards/data.yaml"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import naming  # noqa: E402

FK_SUFFIX_RE = re.compile(r"_(code|cd|id|no|key)$")
NUM_TAIL_RE = re.compile(r"^(.*?)[_\s]?([0-9０-９]+)$")
STATE_EDGE = {"（始まり）", "（終わり）", "(始まり)", "(終わり)", "開始", "終了"}


def _s(v) -> str:
    return str(v).strip() if v is not None else ""


def load_standard(path: pathlib.Path | None = None) -> dict:
    p = path or STANDARD
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def attrs(e: dict) -> list[dict]:
    return [a for a in e.get("attributes") or [] if isinstance(a, dict)]


def col_of(a: dict) -> str:
    return _s(a.get("column")) or _s(a.get("name"))


def common_columns(e: dict, std: dict) -> list[dict]:
    """このエンティティに足す共通カラム（外した列・属性に同じ列があるものは足さない）。"""
    omit = {_s(x) for x in e.get("common_omit") or []}
    own = {col_of(a) for a in attrs(e)}
    return [dict(c, _common=True) for c in std.get("common_columns") or []
            if isinstance(c, dict) and _s(c.get("column")) not in omit and _s(c.get("column")) not in own]


def physical_attributes(e: dict, std: dict) -> list[dict]:
    """物理の列: エンティティの属性 + 共通カラム（DDL・テーブル一覧・テーブル定義書が同じ並びを使う）。"""
    return attrs(e) + common_columns(e, std)


def history_of(e: dict) -> dict:
    h = e.get("history")
    if isinstance(h, str):
        return {"way": _s(h)}
    return h if isinstance(h, dict) else {}


def history_table(e: dict, std: dict) -> dict | None:
    """履歴テーブル（way: 履歴テーブル のときだけ）。元の列はキー・必須をそのまま、外部キー・一意は付けない（元の行が消えても残す）。"""
    h = history_of(e)
    if _s(h.get("way")) != "履歴テーブル" or not _s(e.get("table")):
        return None
    hs = std.get("history") or {}
    table = _s(h.get("table")) or _s(e.get("table")) + _s(hs.get("table_suffix") or "_history")
    head = [dict(c, _history=True) for c in hs.get("columns") or [] if isinstance(c, dict)]
    body = [{k: v for k, v in a.items() if k not in ("pk", "fk", "unique")} | {"_key": bool(a.get("pk"))} for a in attrs(e)]
    return {"id": _s(e.get("id")), "name": f"{_s(e.get('name'))}履歴", "table": table, "of": _s(e.get("id")),
            "tenant": e.get("tenant"), "attributes": head + body, "_common": common_columns(e, std), "_history_of": e}


def concept_by_name(e: dict, concepts: dict) -> str:
    """concept を書いていないとき、名前が同じ（「の」を除いて）概念のエンティティの ID（案に出す・分類を引くため）。"""
    nm = _norm(e.get("name"))
    hit = [cid for cid, c in concepts.items() if _norm(c.get("name")) == nm]
    return hit[0] if len(hit) == 1 else ""


def entity_kind(e: dict, concepts: dict, areas: dict) -> str:
    """マスタ・トランザクション・コード。書いていなければ元の概念のエンティティ（無ければ名前の同じもの）の主題領域の区分。"""
    k = _s(e.get("kind"))
    if k:
        return k
    con = e.get("concept")
    first = _s(con[0] if isinstance(con, list) and con else con) or concept_by_name(e, concepts)
    area = _s((concepts.get(first) or {}).get("area"))
    return _s((areas.get(area) or {}).get("kind"))


# ---------------------------------------------------------------- 検査
class _Out:
    def __init__(self, rep, strict: bool):
        self.rep, self.strict = rep, strict

    def soft(self, code, where, msg):   # 警告（設計の承認ではエラー）
        (self.rep.err if self.strict else self.rep.warn)(code, where, msg)

    def err(self, code, where, msg):
        self.rep.err(code, where, msg)

    def warn(self, code, where, msg):
        self.rep.warn(code, where, msg)


def _norm(name: str) -> str:
    return _s(name).replace("の", "").replace(" ", "")


def _detail_parent(e: dict, by_id: dict) -> dict | None:
    """明細の親: 主キーの外部キーが親の主キーを全部指し、ほかに主キーの列がある（受注明細 = 受注番号 + 行番号）。"""
    pks = [a for a in attrs(e) if a.get("pk")]
    for a in pks:
        ref = _s(a.get("fk")).split(".")[0]
        p = by_id.get(ref)
        if not p or p is e:
            continue
        ppk = {col_of(x) for x in attrs(p) if x.get("pk")}
        mine = {_s(x.get("fk")).split(".")[1] for x in pks if _s(x.get("fk")).split(".")[0] == ref and "." in _s(x.get("fk"))}
        own = [x for x in pks if not _s(x.get("fk"))]   # 行の番号（外部キーでない主キーの列）
        refs = {_s(x.get("fk")).split(".")[0] for x in pks if _s(x.get("fk"))}   # 2 つのマスタを結ぶ表（契約単価）は明細でない
        if ppk and ppk <= mine and own and refs == {ref}:
            return p
    return None


def check(repo, rep, release: str | None = None, std: dict | None = None) -> None:
    """spec_check の D9〜D15。repo は spec_check.Repo（entities・r()・rp()・d()・dp()）。"""
    ents = repo.entities
    if not ents:
        return
    std = std or load_standard()
    out = _Out(rep, release == "spec")
    by_id = {eid: e for eid, e in ents.items()}
    by_name = {_s(e.get("name")): e for e in ents.values()}
    dm = repo.r("data-model.yaml") if hasattr(repo, "r") else {}
    dm = dm if isinstance(dm, dict) else {}
    concepts = {_s(c.get("id")): c for c in dm.get("items") or [] if isinstance(c, dict)}
    areas = {_s(a.get("id")): a for a in dm.get("areas") or [] if isinstance(a, dict)}
    common = {_s(c.get("column")): c for c in std.get("common_columns") or [] if isinstance(c, dict)}
    ways = list((std.get("history") or {}).get("ways") or [])
    kinds = list(std.get("kinds") or [])
    terms = naming.glossary_terms(repo) if hasattr(repo, "r") else set()
    detail_suffix = _s((std.get("naming") or {}).get("detail_suffix") or "明細")
    header_suffix = _s((std.get("naming") or {}).get("header_suffix") or "ヘッダ")
    pointed: set[str] = set()

    for eid, e in ents.items():
        where = e.get("_file") or eid
        nm = _s(e.get("name"))
        at = attrs(e)
        cols = {col_of(a): a for a in at}
        # D9 共通カラム
        dup = [c for c in cols if c in common]
        if dup:
            out.soft("D9", where, f"{eid}（{nm}）の属性に共通カラムと同じ列 {'・'.join(dup)} がある。共通カラムは生成器が全テーブルに足すので、属性から消す"
                                  "（業務の意味が違うなら列の名前を変える。例 受注日時 ordered_at）")
        omit = [_s(x) for x in e.get("common_omit") or []]
        for c in omit:
            if c not in common:
                out.err("D9", where, f"{eid}（{nm}）が外す共通カラム {c} が標準（templates/standards/data.yaml）に無い")
        if omit and not _s(e.get("common_omit_reason")):
            out.err("D9", where, f"{eid}（{nm}）が共通カラム {'・'.join(omit)} を外す理由（common_omit_reason）が無い")
        # D10 履歴
        h = history_of(e)
        kind = entity_kind(e, concepts, areas)
        if kind and kinds and kind not in kinds:
            out.warn("D10", where, f"{eid}（{nm}）の分類「{kind}」が標準の分類（{'・'.join(kinds)}）に無い")
        if not h:
            need = {"トランザクション": "トランザクションは作った後に直すので、ふつうは履歴テーブル",
                    "マスタ": "マスタは、過去の時点の値を引くなら版の行、直した記録だけ要るなら履歴テーブル"}.get(
                kind, "トランザクションはふつう履歴テーブル、マスタは版の行か履歴テーブル")
            out.soft("D10", where, f"{eid}（{nm}）に履歴の持ち方（history: 履歴テーブル・版の行・持たない＋理由）が無い。{need}。"
                                   "無いと、いつ誰がどう直したかを追えない")
        else:
            way = _s(h.get("way"))
            if way not in ways:
                out.err("D10", where, f"{eid}（{nm}）の履歴の持ち方「{way or '空'}」が {'・'.join(ways)} のどれでもない")
            elif way == "持たない" and not _s(h.get("reason")):
                tail = "トランザクションで持たないのは、作った後に誰も直さないときだけ" if kind == "トランザクション" else "直さない・前の値が要らない理由を書く"
                out.err("D10", where, f"{eid}（{nm}）が履歴を持たない理由（history.reason）が無い（{tail}）")
            elif way == "版の行":
                hc = [_s(x) for x in h.get("columns") or []]
                if len(hc) != 2 or any(c not in cols for c in hc):
                    out.err("D10", where, f"{eid}（{nm}）は版の行で持つが、適用開始と適用終了の列（history.columns: [開始の列, 終了の列]）が属性に無い")
                elif not cols[hc[0]].get("pk"):
                    out.err("D10", where, f"{eid}（{nm}）の適用開始の列 {hc[0]} が主キーに入っていない（同じキーの版が並べられない）")
        # D11 名前
        adv = naming.advise(nm, terms)
        if adv or "の" in nm:
            why, cand = adv or ("「の」で繋いでいる", "")
            out.err("D11", where, f"{eid} のエンティティ名「{nm}」は{why}。テーブルの名前は業務の用語の複合名詞にする"
                                  + (f"（案: {cand}）" if cand else "（例: 受注明細・出荷指示・出荷実績・契約単価）"))
        parent = _detail_parent(e, by_id)
        if parent is not None:
            base = _s(parent.get("name"))
            base = base[: -len(header_suffix)] if base.endswith(header_suffix) else base
            want = _norm(base) + detail_suffix
            if _norm(nm) != want:
                out.warn("D11", where, f"{eid}（{nm}）は {parent.get('id')}（{parent.get('name')}）の明細（主キーが親の主キー + 行の番号）。"
                                       f"名前はヘッダの名前 + 「{detail_suffix}」にする（案: {want}）")
        for a in at:
            an = _s(a.get("name"))
            av = naming.advise(an, terms)
            if av and av[1]:
                out.warn("D11", where, f"{eid}（{nm}）の属性「{an}」は{av[0]}（案: {av[1]}）")
        # D14 ER（主キー・外部キー）
        if not any(a.get("pk") for a in at):
            out.err("D14", where, f"{eid}（{nm}）に主キー（pk）が無い（ER 図とテーブルの定義が書けない）")
        for a in at:
            fk = _s(a.get("fk"))
            if not fk:
                continue
            ref, _, rc = fk.partition(".")
            tgt = by_id.get(ref)
            if tgt is None:
                out.err("D14", where, f"{eid}（{nm}）の属性「{a.get('name')}」の外部キーの先 {ref} が無い")
                continue
            if rc and rc not in {col_of(x) for x in attrs(tgt)} | {_s(x.get("name")) for x in attrs(tgt)}:
                out.err("D14", where, f"{eid}（{nm}）の属性「{a.get('name')}」の外部キーの先の列 {fk} が {ref}（{tgt.get('name')}）に無い")
            if ref != eid:
                pointed.add(ref)
                pointed.add(eid)
        # D13 正規化: 繰り返しの列
        groups: dict[str, list[str]] = {}
        for a in at:
            for key in (col_of(a), _s(a.get("name"))):
                m = NUM_TAIL_RE.match(key)
                if m and m.group(1):
                    groups.setdefault(m.group(1), []).append(key)
                    break
        for base, members in groups.items():
            if len(members) >= 2:
                out.soft("D13", where, f"{eid}（{nm}）に番号だけ違う繰り返しの列 {'・'.join(members)} がある（第 1 正規形でない）。"
                                       f"明細のエンティティ（{_norm(nm)}{detail_suffix} など）に分ける")
        # D13 正規化: マスタの属性の写し（推移的な従属）
        for a in at:
            fk = _s(a.get("fk"))
            tgt = by_id.get(fk.partition(".")[0]) if fk else None
            if tgt is None or tgt is e:
                continue
            prefix = FK_SUFFIX_RE.sub("", _s(a.get("column")))
            tn = _s(tgt.get("name"))
            for b in attrs(tgt):
                if b.get("pk"):
                    continue
                bn, bc = _s(b.get("name")), _s(b.get("column"))
                names = {tn + bn, tn + "の" + bn} | ({tn + "名"} if bn in ("名前", "名称") else set())
                colnames = {f"{prefix}_{bc}"} if prefix and bc else set()
                for x in at:
                    if x is a or x.get("snapshot"):
                        continue
                    if _s(x.get("name")) in names or _s(x.get("column")) in colnames:
                        out.soft("D13", where, f"{eid}（{nm}）の属性「{x.get('name')}」は、外部キー「{a.get('name')}」で引ける {tgt.get('id')}（{tn}）の"
                                               f"「{bn}」の写し（第 3 正規形でない。推移的な従属）。写さずに引くか、その時点の値を残すなら属性に snapshot: 理由 を書く")
        # D15 規模の目安
        lim = ((std.get("size") or {}).get("min_attributes") or {}).get(kind) if kind else None
        if isinstance(lim, dict) and len(at) < int(lim.get("value") or 0):
            out.warn("D15", where, f"{eid}（{nm}。{kind}）の属性が {len(at)} 個（共通カラムを除く）で、目安の {lim.get('value')} 個より少ない"
                                   f"（目安の根拠: {_s(lim.get('basis'))}）。要件の機能・業務の状態・帳票の項目から足りない属性を確かめる")
    # D14 孤立
    if len(ents) > 1:
        for eid, e in ents.items():
            if eid not in pointed and not _s(e.get("standalone")):
                out.soft("D14", e.get("_file") or eid, f"{eid}（{_s(e.get('name'))}）がどのエンティティとも外部キーでつながらない（ER 図で孤立する）。"
                                                       "つながりを足すか、単独で置く理由を standalone に書く")
    _check_coverage(repo, out, ents, by_name, concepts, std)


def _state_values(st) -> tuple[str, list[str], str]:
    """業務の states から (対象の名前 of, 状態の並び, 単位)。辞書の order が無ければ遷移から集める。"""
    if isinstance(st, list):
        return "", [_s(x) for x in st if _s(x)], ""
    if not isinstance(st, dict):
        return "", [], ""
    vals = [_s(x) for x in st.get("order") or [] if _s(x)]
    if not vals:
        for t in st.get("transitions") or []:
            if isinstance(t, dict):
                vals += [_s(t.get("from")), _s(t.get("to"))]
    vals = [v for v in dict.fromkeys(vals) if v and v not in STATE_EDGE]
    return _s(st.get("of")), vals, _s(st.get("unit"))


def _enum_values(a: dict) -> list[str]:
    m = re.fullmatch(r"enum\((.*)\)", _s(a.get("type")))
    return [v.strip() for v in m.group(1).split(",")] if m else []


def _covered(ents: dict) -> dict[str, list[str]]:
    covered: dict[str, list[str]] = {}
    for eid, e in ents.items():
        con = e.get("concept")
        for c in [_s(x) for x in (con if isinstance(con, list) else [con]) if _s(x)]:
            covered.setdefault(c, []).append(eid)
    return covered


def _excluded(repo) -> dict[str, str]:
    crud = repo.d("crud.yaml") if hasattr(repo, "d") else {}
    crud = crud if isinstance(crud, dict) else {}
    return {_s(x.get("id")): _s(x.get("reason")) for x in crud.get("concepts_excluded") or [] if isinstance(x, dict)}


def _concepts(repo) -> dict[str, dict]:
    dm = repo.r("data-model.yaml") if hasattr(repo, "r") else {}
    dm = dm if isinstance(dm, dict) else {}
    return {_s(c.get("id")): c for c in dm.get("items") or [] if isinstance(c, dict)}


def _processes(repo) -> dict[str, dict]:
    br = repo.r("business-requirements.yaml") if hasattr(repo, "r") else {}
    br = br if isinstance(br, dict) else {}
    return {_s(p.get("id")): p for p in br.get("processes") or [] if isinstance(p, dict)}


def data_rows(repo, ents: dict | None = None) -> list[dict]:
    """要件 → データの落とし込みの行（night-design の落とし込みの点検の表のデータの側。D12 も同じ行から出す）。
    1 行 = {kind: エンティティ|状態の列, source: CE-NNN か BP-NN, need: 要るもの, to: [EN-NNN か EN-NNN.列], ok: bool, note: 足りないもの,
           where: 検査の場所, msg: 足りないときの検査の文}。
    エンティティ: 概念データモデルの概念のエンティティごと（concept で指す論理のエンティティ。作らないものは crud.yaml の concepts_excluded）。
    状態の列: 業務要件の states（of・order）ごと（対象のエンティティの状態の列。enum の値が業務の状態を覆うか、状態のコードの表への外部キー）。"""
    ents = repo.entities if ents is None else ents
    concepts = _concepts(repo)
    excluded = _excluded(repo)
    covered = _covered(ents)
    dmw = repo.rp("data-model.yaml") if hasattr(repo, "rp") else "data-model.yaml"
    bw = repo.rp("business-requirements.yaml") if hasattr(repo, "rp") else "business-requirements.yaml"
    rows: list[dict] = []
    named = {concept_by_name(e, concepts): eid for eid, e in ents.items() if not e.get("concept")}
    for cid, c in concepts.items():
        if not cid:
            continue
        to = covered.get(cid, [])
        ok = bool(to) or bool(excluded.get(cid))
        alike = f"。名前の同じ {named[cid]}（{_s(ents[named[cid]].get('name'))}）は concept を書いていない" if cid in named else ""
        rows.append({"kind": "エンティティ", "source": cid, "need": _s(c.get("name")), "to": to, "ok": ok,
                     "note": "" if ok else "論理のエンティティが無い" + alike,
                     "excluded": excluded.get(cid, "") if not to else "", "where": dmw,
                     "msg": "" if ok else f"概念のエンティティ {cid}（{_s(c.get('name'))}）に当たる論理のエンティティが無い"
                                          f"（エンティティの concept で指す。作らないなら crud.yaml の concepts_excluded に理由）{alike}"})
    seen: set[tuple[str, tuple]] = set()
    for bid, p in _processes(repo).items():
        of, vals, unit = _state_values(p.get("states"))
        if not vals:
            continue
        target = of or _s(p.get("name"))
        key = (target, tuple(vals))
        if key in seen:
            continue
        seen.add(key)
        need = f"{target}の状態（{'・'.join(vals)}）"
        cands = [e for e in ents.values() if _norm(e.get("name")) in (_norm(target), _norm(target) + "明細", _norm(target) + "ヘッダ")]
        if not cands:
            if of:
                rows.append({"kind": "状態の列", "source": bid, "need": need, "to": [], "ok": False, "note": f"「{of}」に当たるエンティティが無い",
                             "where": bw, "msg": f"業務 {bid} の状態の対象「{of}」に当たるエンティティが無い（状態 {len(vals)} 個: {'・'.join(vals)}）"})
            continue
        best, miss = None, vals
        for e in cands:
            for a in attrs(e):
                ev = _enum_values(a)
                if _s(a.get("name")).endswith("状態") or ev or _s(a.get("name")) == _s((e.get("states") or {}).get("field") if isinstance(e.get("states"), dict) else ""):
                    if _s(a.get("fk")):
                        best, miss = (e, a), []   # コードの表で持つ（値はコードの表のデータ。ここでは見ない）
                        break
                    if ev:
                        m = [v for v in vals if v not in ev]
                        if best is None or len(m) < len(miss):
                            best, miss = (e, a), m
            if best and not miss:
                break
        names = "・".join(_s(e.get("name")) for e in cands)
        if best is None:
            rows.append({"kind": "状態の列", "source": bid, "need": need, "to": [_s(e.get("id")) for e in cands], "ok": False,
                         "note": "状態の列が無い", "where": cands[0].get("_file") or bw,
                         "msg": f"業務 {bid} の状態（{len(vals)} 個: {'・'.join(vals)}）を持つ列が {names} に無い"
                                f"（状態の列〈enum か、状態のコードの表への外部キー〉を足す{('。単位: ' + unit) if unit else ''}）"})
            continue
        e, a = best
        rows.append({"kind": "状態の列", "source": bid, "need": need, "to": [f"{e.get('id')}.{col_of(a)}"], "ok": not miss,
                     "note": ("値に無い状態: " + "・".join(miss)) if miss else "", "where": e.get("_file") or bw,
                     "msg": "" if not miss else f"{e.get('id')}（{e.get('name')}）の状態の列「{a.get('name')}」の値に、業務 {bid} の状態 {len(miss)} 個が無い: "
                                                f"{'・'.join(miss)}（業務要件の状態の並びは {len(vals)} 個）"})
    return rows


def _check_coverage(repo, out: _Out, ents: dict, by_name: dict, concepts: dict, std: dict) -> None:
    """D12・D15: 要件の原本（概念データモデル・業務の状態）から要るはずのエンティティと状態の列（data_rows と同じ行）。"""
    excluded = _excluded(repo)
    cwhere = repo.dp("crud.yaml") if hasattr(repo, "dp") else "crud.yaml"
    for cid, why in excluded.items():
        if not why:
            out.soft("D12", cwhere, f"概念のエンティティ {cid} を論理のエンティティにしない理由（concepts_excluded の reason）が無い")
    covered = _covered(ents)
    for eid, e in ents.items():
        if concepts and not e.get("concept"):
            guess = concept_by_name(e, concepts)
            out.soft("D12", e.get("_file") or eid, f"{eid}（{_s(e.get('name'))}）に元の概念のエンティティ（concept: CE-NNN）が無い"
                                                   "（要件定義のデータモデル（概念）から何が来たかを追えない）" + (f"。名前の同じ概念のエンティティ: {guess}" if guess else ""))
    rows = data_rows(repo, ents)
    for r in rows:
        if not r["ok"]:
            out.soft("D12", r["where"], r["msg"])
    # D15 業務ごと: 業務が使う概念のエンティティ → 論理のエンティティ
    dmw = repo.rp("data-model.yaml") if hasattr(repo, "rp") else "data-model.yaml"
    use: dict[str, set[str]] = {}
    for cid, c in concepts.items():
        for u in c.get("uses") or []:
            if isinstance(u, dict) and _s(u.get("process")):
                use.setdefault(_s(u.get("process")), set()).add(cid)
    bps = _processes(repo)
    basis = _s(((std.get("size") or {}).get("concept_coverage") or {}).get("basis"))
    for bid, cids in sorted(use.items()):
        lack = sorted(c for c in cids if c not in covered and c not in excluded)
        if lack:
            n_en = len({e for c in cids for e in covered.get(c, [])})
            out.warn("D15", dmw, f"業務 {bid}（{_s((bps.get(bid) or {}).get('name'))}）が使う概念のエンティティ {len(cids)} 個に対し、論理のエンティティが {n_en} 個"
                                 f"（無いもの: {'・'.join(_s(concepts[c].get('name')) + '（' + c + '）' for c in lack)}）。目安の根拠: {basis}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(HERE))
    ap.add_argument("--release", choices=["spec"])
    a = ap.parse_args()
    import spec_check
    rep = spec_check.Report()
    check(spec_check.Repo(pathlib.Path(a.root), rep), rep, a.release)
    for i in sorted(rep.items, key=lambda x: (x["code"], x["level"] != "error")):
        print(f"| {'エラー' if i['level'] == 'error' else '警告'} | {i['code']} | {i['where']} | {i['msg']} |")
    print(f"data_std: エラー {len(rep.errors)} 件 / 警告 {len(rep.warnings)} 件")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
