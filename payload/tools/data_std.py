#!/usr/bin/env python3
"""data_std — データ設計の標準（templates/standards/data.yaml）と、その検査（spec_check の D9〜D15・D25）。

オーナー指摘 2026-12-21（設計チームを回す前）:「設計で作成されるエンティティやカラムが明らかに少ない。受注のステータスは何で管理するの？」
「共通のカラム（作成日時・更新日時・作成者・更新者・作成プログラム・更新プログラム）はどのテーブルでも持つべき」
「トランザクション系・マスタとも履歴が必要なテーブルは絶対ある。いつ誰がどう更新したのか追えない」
「テーブル名なのに『受注の明細』はない、名詞にするべき」「第 3 正規化まで考えるとテーブル数明確に足りなくね？」

ここで決めること（gen_ddl・design_books・spec_check が同じ読み方をする）:
  - 共通カラム: エンティティには書かず、物理の列（physical_attributes）で全テーブルに足す。DDL・テーブル一覧・テーブル定義書が同じ列を出す
  - 履歴: history.way が「履歴テーブル」なら {table}_history を足す（history_table）。「版の行」は適用開始・終了の列を持つ。「持たない」は理由
検査（Dn。警告の重さは templates/standards/check-levels.yaml。形の誤りはいつもエラー）:
  D9  共通カラム: エンティティの属性に共通カラムと同じ列がある（二重になる。警告）・外す列に理由が無い・知らない列を外す（エラー）
  D10 履歴の持ち方: history が無い（警告）・way が 3 つのどれでもない・版の行に適用開始と終了の列が無い・持たないに理由が無い（エラー）
  D11 エンティティの名前: 「の」で繋いだ名前・文の形（エラー。tools/naming.py の案を添える）/ 明細の名前がヘッダの名前 + 「明細」でない・
      属性の名前が「の」で繋いである（警告）/ D11.物理名: テーブルの物理名（table）が命名規則表（標準の naming.table）に
      合わない・ヘッダと明細の物理名が対でない（警告）・2 つの表の物理名が同じ・DB に作る名前が 63 バイトを越える（エラー）
  D12 網羅: 概念データモデルの概念のエンティティに論理のエンティティが無い（除外は crud.yaml の concepts_excluded に理由つき）・
      元の概念のエンティティ（concept）が無い・業務の状態（業務要件の states）を持つエンティティが無いか、状態の列の値が業務の状態の並びを覆わない（警告）
  D13 正規化: 番号だけ違う繰り返しの列（第 1 正規形。明細に分ける）・外部キーで引けるマスタの属性の写し（第 3 正規形。
      写すのが正しいとき〈受注の時点の単価など〉は属性に snapshot: 理由。master_values の into に書いた残す先は、理由をそこに書いたので見ない）（警告）
  D14 ER: 主キーが無い・外部キーの先のエンティティか列が無い（エラー）/ どのエンティティとも外部キーでつながらない（警告。理由は standalone）/
      置き場所の欄（crud.yaml の er_layout）の形・知らない ID・図に出ないエンティティ・根拠の文の無い at_least_one（警告）/ D14.線 ER 図に残った線の交わりの数（低）
  D15 規模の目安: 属性（共通カラムを除く）が目安より少ない・業務が使う概念のエンティティより論理のエンティティが少ない（警告。目安の根拠は標準のファイル）
  D25 時期で変わる値: 税率・単価のような値を持つマスタに適用期間（開始日・終了日）が無い（警告。見る名前は標準の time_varying）

check_refs(repo, rep) は設計の文とデータの突き合わせ（汎用版 0.4.3）: D18 の続き（文に出る表・番号の採り方・CRUD の先送り）・
  D23 状態の遷移（行き止まり・送り直しを人が止められない・決定表との語の食い違い）・D24 操作した人の列の参照先。spec_check が check の後に呼ぶ。

data_rows(repo) は要件 → データの落とし込みの行（概念のエンティティ → 論理のエンティティ、業務の状態 → 状態の列）を返す。
設計チームの「要件が設計の部品のどれに落ちたか」の点検の表（night-design の担当）のデータの側で、D12 も同じ行から出す。

  python tools/data_std.py --root .      # 案件の検査の D9〜D15 だけを出す
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
STANDARD = HERE / "templates/standards/data.yaml"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import naming  # noqa: E402
import source_yaml as yaml  # noqa: E402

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


def kept_items(e: dict) -> set[str]:
    """マスタの値を残すと決めた、残す先の項目の名前（tools/master_values.py の into）。"""
    rows = [d for a in attrs(e) for d in (a["master_values"] if isinstance(a.get("master_values"), list) else [a.get("master_values")]) if isinstance(d, dict)]
    return {_s(x) for d in rows if isinstance(d.get("into"), list) for x in d["into"]}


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


def base_name(name, suffix: str = "ヘッダ") -> str:
    """業務の呼び名（「受注ヘッダ」→「受注」）。概念・業務・文の中の呼び名と突き合わせるときに使う。"""
    n = _s(name)
    return n[: -len(suffix)] if suffix and n.endswith(suffix) and len(n) > len(suffix) else n


def concept_by_name(e: dict, concepts: dict) -> str:
    """concept を書いていないとき、名前が同じ（「の」を除いて）概念のエンティティの ID（案に出す・分類を引くため）。"""
    nm = _norm(base_name(e.get("name")))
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
def _headers(ents: dict, detail_suffix: str, header_suffix: str) -> dict[str, str]:
    """ヘッダの表の ID → その明細の ID。明細は名前が「〜明細」で、親の主キーを主キーに持つか、同じ名前（親 + 明細）の親を指すもの。
    親そのものが明細（明細の内訳）なら数えない。"""
    out: dict[str, str] = {}
    for did, d in ents.items():
        dn = _norm(d.get("name"))
        if not dn.endswith(detail_suffix):
            continue
        p = _detail_parent(d, ents)
        if p is None:
            refs = {_s(a.get("fk")).split(".")[0] for a in attrs(d) if _s(a.get("fk"))}
            p = next((ents[r] for r in sorted(refs) if r in ents and _norm(base_name(ents[r].get("name"), header_suffix)) + detail_suffix == dn), None)
        if p is None or _norm(p.get("name")).endswith(detail_suffix):
            continue
        out.setdefault(next(k for k, v in ents.items() if v is p), did)
    return out


def _has_child(eid: str, ents: dict) -> bool:
    return any((_detail_parent(e, ents) or {}) is ents[eid] for e in ents.values())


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


# ---------------------------------------------------------------- テーブルの物理名（D11.物理名）
def _singular(word: str, rule: dict) -> str:
    """複数形に見える英単語の単数形。単数形ならそのまま返す。"""
    irregular = rule.get("plurals") or {}
    if word in irregular:
        return _s(irregular[word])
    if not word.endswith("s") or word.endswith(("ss", "is", "us", "ics")) or word in (rule.get("singular_words") or []):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "xes", "ches", "shes")):   # addresses・boxes・batches
        return word[:-2]
    return word[:-1]


def _table_name_advice(table: str, want: str, rule: dict, logical: str = "", header: str = "ヘッダ") -> tuple[list[str], str]:
    """物理名の決まりに合わない理由と、直した名前の案（作れなければ空）。
    want はこの表に要る接尾（_header・_detail・無しは空）、logical は論理名。"""
    why: list[str] = []
    h_suf, d_suf = _s(rule.get("header_suffix") or "_header"), _s(rule.get("detail_suffix") or "_detail")
    pattern = _s(rule.get("pattern"))
    if not re.fullmatch(pattern, table):
        why.append("英小文字・数字を _ で区切った形（スネークケース）でない")
    flat = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", table)        # orderHeader → order_Header
    words = [w for w in re.split(r"[^a-z0-9]+", flat.lower()) if w]
    if not words or not flat.isascii():                          # 日本語などは案を作れない
        return why, ""
    abbr = rule.get("abbreviations") or {}
    short = [w for w in words if w in abbr]
    if short:   # 先に綴ってから接尾を見る（order_hdr は order_header）
        why.append("英単語は略さない（" + "・".join(f"{w} → {abbr[w]}" if abbr[w] else f"{w} は付けない" for w in short) + "）")
        words = [x for w in words if (x := _s(abbr.get(w, w)))]
    tail = next((x for x in (h_suf, d_suf) if len(words) > 1 and words[-1] == x.lstrip("_")), "")
    stem = words[:-1] if tail else list(words)
    if want and tail != want:
        why.append(f"{'明細を持つ表' if want == h_suf else '明細の表'}は末尾を {want} にする")
    elif tail and not want:
        if tail == h_suf and logical.endswith(header):
            why.append(f"明細が無いので {tail} を付けない（論理名の直しは D11.ヘッダ）")
        else:
            why.append(f"論理名がヘッダでも明細でもない表に {tail} を付けない")
    if want == d_suf and tail != want and len(stem) > 1 and stem[-1] in (rule.get("detail_synonyms") or []):
        stem = stem[:-1]
    if len(stem) > 1 and stem[0] in (rule.get("type_prefixes") or []):
        why.append(f"表の種類の接頭辞 {stem[0]}_ を付けない")
        stem = stem[1:]
    if stem:
        single = _singular(stem[-1], rule)                       # 単数かは最後の語だけで判定する
        if single != stem[-1]:
            why.append(f"単数形でない（{stem[-1]} → {single}）")
            stem[-1] = single
        base = base_name(logical, header)
        key, word = next(((k, _s(v)) for k, v in (rule.get("name_words") or {}).items() if base.endswith(k)), ("", ""))
        if word and stem[-1] != word:
            why.append(f"「{key}」の表は末尾の語を {word} にする")
            if stem[-1] in (rule.get("replaceable_words") or []):
                stem = stem[:-1]
            stem = stem + [word]
    name = "_".join(stem) + want if stem else ""
    reserved = rule.get("reserved_words") or []
    if table.lower() in reserved or (not tail and name in reserved):
        why.append("DB の予約語なので業務の語を足す")
    if name in reserved or not re.fullmatch(pattern, name) or {h_suf.lstrip("_"), d_suf.lstrip("_")} & set(stem):
        name = ""                                                # 足す語・直し方を決められないので案を出さない
    return why, name if name != table else ""


def _db_names(e: dict, std: dict) -> list[str]:
    """このエンティティの表から DB に作る名前（表・履歴テーブル・制約・索引・シーケンス。gen_ddl の付け方）。"""
    t = _s(e.get("table"))
    out = [t, f"{t}_pk"] + ([f"{t}_tenant"] if e.get("tenant") else [])
    for a in physical_attributes(e, std):
        col = col_of(a)
        if a.get("unique"):
            out.append(f"{t}_{col}_uq")
        if _s(a.get("type")).startswith("enum("):
            out.append(f"{t}_{col}_ck")
        if a.get("fk"):
            out.append(f"{t}_{col}_fk")
        if numbering_of(a).get("way") == "シーケンス":
            out.append(sequence_name(e, a))
    h = history_table(e, std)
    if h:
        ht = h["table"]
        out += [ht, f"{ht}_pk", f"{ht}_key"]
        out += [f"{ht}_{col_of(a)}_ck" for a in h["attributes"] + h["_common"] if _s(a.get("type")).startswith("enum(")]
    return out


def _check_table_names(out, ents: dict, headers: dict, std: dict) -> None:
    """D11.物理名: 論理名と 1 対 1 の物理名か。table の無いエンティティ（基本設計の段）は見ない。"""
    nm_rule = std.get("naming") or {}
    rule = nm_rule.get("table") or {}
    if not rule:
        return
    detail = _s(nm_rule.get("detail_suffix") or "明細")
    header = _s(nm_rule.get("header_suffix") or "ヘッダ")
    h_suf, d_suf = _s(rule.get("header_suffix") or "_header"), _s(rule.get("detail_suffix") or "_detail")
    found: dict[str, tuple[list[str], str]] = {}
    pairs: dict[str, str] = {}   # 明細の ID → ヘッダの ID（論理名が「ヘッダの呼び名 + 明細」のもの）
    for eid, e in ents.items():
        nm = _s(e.get("name"))
        # 明細の接尾は論理名に合わせる（主キーの形だけで明細と決めると、版の行のマスタや受付記録まで _detail を求める。
        # 論理名の直しは D11 が言う）。ヘッダは明細を持つかで決める（論理名を直す前でも _header）
        if nm.endswith(detail):
            want = d_suf
            parent = _detail_parent(e, ents)
            refs = [parent] if parent is not None else [ents.get(_s(a.get("fk")).split(".")[0]) for a in attrs(e) if a.get("fk")]
            for p in refs:
                if p is not None and p is not e and _norm(base_name(p.get("name"), header)) + detail == _norm(nm):
                    pairs[eid] = next(k for k, v in ents.items() if v is p)
                    break
        elif eid in headers or (nm.endswith(header) and _has_child(eid, ents)):
            want = h_suf
        elif _s(e.get("table")).endswith(d_suf) and _detail_parent(e, ents) is not None:
            want = d_suf                                 # 「受注行」の order_detail。直すのは論理名（D11 が言う）
        else:
            want = ""
        if _s(e.get("table")):
            found[eid] = _table_name_advice(_s(e.get("table")), want, rule, nm, header)
    # ヘッダと明細の対: 接尾の前をそろえる
    for did, pid in pairs.items():
        if did not in found or pid not in found:
            continue
        why, want_name = found[did]
        ptable = _s(ents[pid].get("table"))
        pname = found[pid][1] or ptable
        if not pname.endswith(h_suf):
            continue
        pair = pname[: -len(h_suf)] + d_suf
        if _s(ents[did].get("table")) == pair:
            continue
        if ptable.endswith(h_suf) and _s(ents[did].get("table")).endswith(d_suf):
            why = why + [f"ヘッダ（{pid}。{ptable}）と対の名前でない"]
        if why:
            found[did] = (why, pair)
    # 重なり（履歴テーブルの名前も含む。DB は引用符の無い名前の大文字小文字を区別しない）
    used: dict[str, str] = {}
    for eid, e in ents.items():
        h = history_table(e, std)
        if h:
            used.setdefault(h["table"].lower(), f"{eid} の履歴テーブル")
    limit = int(rule.get("max_bytes") or 63)
    for eid, e in ents.items():
        table = _s(e.get("table"))
        if not table:
            continue
        where = e.get("_file") or eid
        head = f"{eid}（{_s(e.get('name'))}）の物理名「{table}」"
        if table.lower() in used:
            out.err("D11.物理名", where, f"{head}は {used[table.lower()]} と同じ（大文字小文字だけの違いも同じ）。"
                                         "論理名 1 つに物理名 1 つにする（DDL が作れない）")
        used.setdefault(table.lower(), eid)
        longest = max(_db_names(e, std), key=lambda n: len(n.encode("utf-8")))
        size = len(longest.encode("utf-8"))
        if size > limit:
            out.err("D11.物理名", where, f"{head}から DB に作る名前「{longest}」が {size} バイトで、{limit} バイトを越える"
                                         "（越えた分は切り捨てられて重なる）。物理名か列の名前を短くする")
        why, cand = found[eid]
        if why:
            out.warn("D11.物理名", where, f"{head}は命名の決まりに合わない: {'。'.join(why)}" + (f"（案: {cand}）" if cand else "")
                                          + "。決まりは templates/standards/data.yaml の naming.table")


def check(repo, rep, release: str | None = None, std: dict | None = None) -> None:
    """spec_check の D9〜D15・D25。repo は spec_check.Repo（entities・r()・rp()・d()・dp()）。"""
    ents = repo.entities
    if not ents:
        return
    std = std or load_standard()
    out = rep   # 重さは check_levels（優先度の表）が決める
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
    headers = _headers(ents, detail_suffix, header_suffix)

    for eid, e in ents.items():
        where = e.get("_file") or eid
        nm = _s(e.get("name"))
        at = attrs(e)
        cols = {col_of(a): a for a in at}
        # D9 共通カラム
        dup = [c for c in cols if c in common]
        if dup:
            out.warn("D9", where, f"{eid}（{nm}）の属性に共通カラムと同じ列 {'・'.join(dup)} がある。共通カラムは生成器が全テーブルに足すので、属性から消す"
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
            out.warn("D10", where, f"{eid}（{nm}）に履歴の持ち方（history: 履歴テーブル・版の行・持たない＋理由）が無い。{need}。"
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
            base = base_name(parent.get("name"), header_suffix)
            want = _norm(base) + detail_suffix
            if _norm(nm) != want:
                out.warn("D11", where, f"{eid}（{nm}）は {parent.get('id')}（{parent.get('name')}）の明細（主キーが親の主キー + 行の番号）。"
                                       f"名前はヘッダの名前 + 「{detail_suffix}」にする（案: {want}）")
        # D11 ヘッダと明細（オーナー指摘 133）: 明細を持つ表は「〜ヘッダ」。明細の無い表には付けない
        if eid in headers and not nm.endswith(header_suffix):
            child = ents[headers[eid]]
            out.warn("D11.ヘッダ", where, f"{eid}（{nm}）は明細（{headers[eid]} {child.get('name')}）を持つ表。名前は「{nm}{header_suffix}」にする"
                                          "（画面や CRUD の行き先の名前も直す。概念・業務の呼び名は変えない）")
        elif nm.endswith(header_suffix) and eid not in headers and not _has_child(eid, ents):
            out.warn("D11.ヘッダ", where, f"{eid}（{nm}）は明細の表が無いのに「{header_suffix}」が付いている。名前は「{base_name(nm, header_suffix)}」にする")
        for a in at:
            an = _s(a.get("name"))
            av = naming.advise(an, terms)
            if av and av[1]:
                out.warn("D11", where, f"{eid}（{nm}）の属性「{an}」は{av[0]}（案: {av[1]}）")
        # D25 時期で変わる値を持つマスタの適用期間
        _check_period(rep, where, e, kind, std)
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
                out.warn("D13", where, f"{eid}（{nm}）に番号だけ違う繰り返しの列 {'・'.join(members)} がある（第 1 正規形でない）。"
                                       f"明細のエンティティ（{_norm(nm)}{detail_suffix} など）に分ける")
        # D13 正規化: マスタの属性の写し（推移的な従属）
        kept = kept_items(e)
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
                    if x is a or x.get("snapshot") or _s(x.get("name")) in kept:
                        continue
                    if _s(x.get("name")) in names or _s(x.get("column")) in colnames:
                        out.warn("D13", where, f"{eid}（{nm}）の属性「{x.get('name')}」は、外部キー「{a.get('name')}」で引ける {tgt.get('id')}（{tn}）の"
                                               f"「{bn}」の写し（第 3 正規形でない。推移的な従属）。写さずに引くか、その時点の値を残すなら属性に snapshot: 理由 を書く")
        # D15 規模の目安
        lim = ((std.get("size") or {}).get("min_attributes") or {}).get(kind) if kind else None
        if isinstance(lim, dict) and len(at) < int(lim.get("value") or 0):
            out.warn("D15", where, f"{eid}（{nm}。{kind}）の属性が {len(at)} 個（共通カラムを除く）で、目安の {lim.get('value')} 個より少ない"
                                   f"（目安の根拠: {_s(lim.get('basis'))}）。要件の機能・業務の状態・帳票の項目から足りない属性を確かめる")
    _check_table_names(out, ents, headers, std)
    # D14 孤立
    if len(ents) > 1:
        for eid, e in ents.items():
            if eid not in pointed and not _s(e.get("standalone")):
                out.warn("D14", e.get("_file") or eid, f"{eid}（{_s(e.get('name'))}）がどのエンティティとも外部キーでつながらない（ER 図で孤立する）。"
                                                       "つながりを足すか、単独で置く理由を standalone に書く")
    _check_er(repo, out, ents, dm)
    _check_coverage(repo, out, ents, by_name, concepts, std)


def _check_er(repo, out, ents: dict, dm: dict) -> None:
    """D14: ER 図の置き場所の欄（crud.yaml の er_layout）・「1 以上」の根拠（at_least_one）の形と、図に残った線の交わりの数（D14.線）。"""
    import design_books as DB
    import er_diagram as ER
    cdoc = repo.d("crud.yaml") if hasattr(repo, "d") else {}
    m = DB.Model()
    m.entities = list(ents.values())
    m.y = {"crud": cdoc if isinstance(cdoc, dict) else {}, "req:data-model": dm}
    m.index()
    where = repo.dp("crud.yaml") if hasattr(repo, "dp") else "crud.yaml"
    for msg in ER.layout_errors(m):
        out.warn("D14", where, msg)
    for aid, name in m.data_areas():
        for p in ER.area_pages(m, aid, physical=True):
            for msg in ER.warnings_of(p, f"物理 ER 図　{name}" + (f"（{p.no}/{p.of}）" if p.of > 1 else "")):
                out.warn("D14.線", where, msg)


def _check_period(rep, where: str, e: dict, kind: str, std: dict) -> None:
    """D25: 税率・単価のような時期で変わる値を持つマスタに、適用期間（開始日・終了日）が無い。"""
    rule = std.get("time_varying") or {}
    if not rule or kind not in (rule.get("kinds") or []):
        return
    types = tuple(_s(t) for t in rule.get("value_types") or [])
    words = [_s(w) for w in rule.get("name_words") or []]
    at = attrs(e)
    values = [_s(a.get("name")) for a in at
              if any(w in _s(a.get("name")) for w in words) and _s(a.get("type")).lower().startswith(types)
              and not (a.get("fk") or a.get("snapshot") or a.get("fixed_reason"))]
    if not values:
        return
    h = history_of(e)
    if _s(h.get("way")) == "版の行" and len(h.get("columns") or []) == 2:
        return
    dates = [_s(a.get("name")) for a in at if _s(a.get("type")).lower().startswith(("date", "timestamp"))]
    if all(any(_s(w) in n for n in dates for w in rule.get(k) or []) for k in ("start_words", "end_words")):
        return
    rep.warn("D25", where, f"{e.get('id')}（{_s(e.get('name'))}。{kind}）は時期で変わる値（{'・'.join(values)}）を持つのに、適用期間（開始日と終了日）が無い。"
                           "版の行（history: {way: 版の行, columns: [適用開始の列, 適用終了の列]}）にするか、適用開始日と適用終了日の属性を足す。"
                           "改定しない値なら属性に fixed_reason を書く")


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


def _check_coverage(repo, out, ents: dict, by_name: dict, concepts: dict, std: dict) -> None:
    """D12・D15: 要件の原本（概念データモデル・業務の状態）から要るはずのエンティティと状態の列（data_rows と同じ行）。"""
    excluded = _excluded(repo)
    cwhere = repo.dp("crud.yaml") if hasattr(repo, "dp") else "crud.yaml"
    for cid, why in excluded.items():
        if not why:
            out.warn("D12", cwhere, f"概念のエンティティ {cid} を論理のエンティティにしない理由（concepts_excluded の reason）が無い")
    covered = _covered(ents)
    for eid, e in ents.items():
        if concepts and not e.get("concept"):
            guess = concept_by_name(e, concepts)
            out.warn("D12", e.get("_file") or eid, f"{eid}（{_s(e.get('name'))}）に元の概念のエンティティ（concept: CE-NNN）が無い"
                                                   "（要件定義のデータモデル（概念）から何が来たかを追えない）" + (f"。名前の同じ概念のエンティティ: {guess}" if guess else ""))
    rows = data_rows(repo, ents)
    for r in rows:
        if not r["ok"]:
            out.warn("D12", r["where"], r["msg"])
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


# ---------------------------------------------------------------- 設計の文とデータの突き合わせ（D18 の続き・D23・D24）
# 汎用版 0.4.3（試しの案件の独立レビュー R1-03・R2-01・R2-02・R4-01・R4-02）。
# - D18 機能のバックエンドの処理・バッチの手順・方式の異常とデータの保護の文に出る「〜の表」「〜の記録」がエンティティに無い /
#   段の entity がエンティティに無い / 文で「シーケンス」「採番」と書いた番号の属性に numbering（番号の採り方）が無い /
#   CRUD の注記で表を先送りしている（「この回では置いていない」など）
# - D23 状態の遷移: 終わりの状態でないのに人が動かす遷移が無い（行き止まり）/ システムが送り直しを続けて人が止められない /
#   決定表の then の状態と理由が遷移と合わない
# - D24 操作した人の列の参照先（標準の actor の規則）
NUMBERING_WAYS = ("シーケンス", "採番の表")
NUMBER_NAME_RE = re.compile(r"(番号|番|ID|Id|No|NO|コード)$")
SYSTEM_ACTORS = {"", "システム", "system", "バッチ", "自動"}
_NAME_CH = r"[一-龥々〆ヵヶァ-ヴーA-Za-z0-9＿_ぁ-ゖ]"
_PARTICLES = set("をはがにとでもへやのかたっだなるて、。・（）()「」 　")
GENERIC_TAIL = {"記録", "結果", "情報", "履歴", "一覧", "状態", "番号"}   # 「受付の記録の表」は「受付の記録」で見る
NOT_NAMES = {"本番", "元", "先", "親", "子", "各", "同じ", "この", "その", "別"}
DEFER_RE = re.compile(r"この回では置いていない|いまは置かない|今は置かない|詳細設計で足す|後で足す|あとで足す")
# 限りの無い送り直し（置けるまで再送・送り直し続ける など）と、送り直しの限り（3 回・上限）
ENDLESS_RE = re.compile(r"まで(再送|送り直|再試行|リトライ)|(再送|送り直し?|再試行|リトライ)(し)?(続け|つづけ)|(何度でも|無制限に?)(再送|送り直|再試行|リトライ)")
BOUND_RE = re.compile(r"\d+\s*回|上限|回まで")
NEG_RE = re.compile(r"受けない|できない|せない|しない|拒否|ず[、。]|ない（")


def _tail_name(text: str, end: int) -> str:
    """text[:end] の末尾の名詞（漢字・カタカナ・英数字と送り仮名。助詞で止める）。"""
    i = end
    while i > 0 and re.fullmatch(_NAME_CH, text[i - 1]) and text[i - 1] not in _PARTICLES:
        i -= 1
    while i < end and "ぁ" <= text[i] <= "ゖ":   # 頭の平仮名（「だけ採番」の「け」）は名前に入れない
        i += 1
    return text[i:end]


def named_tables(text: str) -> list[tuple[str, str, str]]:
    """文の中の「X の表」「X の記録」。返す: [(X の候補〈最も長いもの〉, 短い候補, 'の表'|'の記録')]。
    「受付の記録の表」は X =「受付の記録」の 1 件（中の「受付の記録」は数えない）。"""
    out = []
    for m in re.finditer(r"の(表|記録)", _s(text)):
        if m.group(1) == "記録" and text[m.end():m.end() + 2] == "の表":
            continue
        x1 = _tail_name(text, m.start())
        if not x1 or x1 in NOT_NAMES or len(x1) < 2:
            continue
        x = x1
        j = m.start() - len(x1)
        if x1 in GENERIC_TAIL and j > 0 and text[j - 1] == "の":
            x0 = _tail_name(text, j - 1)
            if x0:
                x = x0 + "の" + x1
        out.append((x, x1, "の" + m.group(1)))
    return out


def _known_names(ents: dict) -> set[str]:
    names = set()
    for e in ents.values():
        for n in [e.get("name"), base_name(e.get("name")), e.get("table"), e.get("id")] + list(e.get("aliases") or []):
            if _s(n):
                names.add(_s(n))
                names.add(_norm(n))
    return names


def _is_known(x: str, names: set[str], kind: str = "の表") -> bool:
    cands = [x, _norm(x)]                     # 「受付の記録の表」は「受付の記録」だけで探す（「記録」で操作記録に当てない）
    if kind == "の記録":                       # 「連携の記録」は「連携記録」でも探す
        cands += [_norm(x) + "記録"]
    for c in cands:
        if c in names:
            return True
        if any(len(n) >= 2 and c.endswith(n) for n in names):   # 「全部の受注明細」
            return True
        if len(c) >= 2 and any(n.endswith(c) for n in names):   # 「了承の記録」→ 短期限品了承
            return True
    return False


def _entity_by_ref(ents: dict, ref: str) -> dict | None:
    ref = _s(ref)
    for eid, e in ents.items():
        if ref in (eid, _s(e.get("name")), base_name(e.get("name")), _s(e.get("table"))) or ref in [_s(a) for a in e.get("aliases") or []]:
            return e
    return None


def numbering_of(a: dict) -> dict:
    """属性の番号の採り方。numbering: シーケンス / {way: シーケンス|採番の表, table: EN-NNN, format: 番号の形, name: シーケンスの名前}。"""
    n = a.get("numbering")
    if isinstance(n, str):
        return {"way": _s(n)} if _s(n) else {}
    return dict(n) if isinstance(n, dict) else {}


def sequence_name(e: dict, a: dict) -> str:
    return _s(numbering_of(a).get("name")) or f"{_s(e.get('table'))}_{col_of(a)}_seq"


def _texts(repo) -> list[tuple[str, str, str]]:
    """設計の文: [(原本のパス, どこ〈FN-001 の段 3 など〉, 文)]。"""
    out = []
    fdoc = repo.d("functions.yaml") if hasattr(repo, "d") else {}
    fpath = repo.dp("functions.yaml") if hasattr(repo, "dp") else "functions.yaml"
    for f in (fdoc.get("items") if isinstance(fdoc, dict) else None) or []:
        if not isinstance(f, dict):
            continue
        for k, st in enumerate((f.get("backend") or {}).get("steps") or [], 1) if isinstance(f.get("backend"), dict) else []:
            if isinstance(st, dict):
                out.append((fpath, f"{_s(f.get('id'))} の段 {k}", " ".join(_s(st.get(x)) for x in ("what", "detail"))))
    bdoc = repo.d("batches.yaml") if hasattr(repo, "d") else {}
    bpath = repo.dp("batches.yaml") if hasattr(repo, "dp") else "batches.yaml"
    for b in (bdoc.get("items") if isinstance(bdoc, dict) else None) or []:
        if isinstance(b, dict):
            for k, line in enumerate(b.get("process") or [], 1):
                out.append((bpath, f"{_s(b.get('id'))} の手順 {k}", _s(line)))
    adoc = repo.d("architecture.yaml") if hasattr(repo, "d") else {}
    apath = repo.dp("architecture.yaml") if hasattr(repo, "dp") else "architecture.yaml"
    for x in (adoc.get("data_protection") if isinstance(adoc, dict) else None) or []:
        if isinstance(x, dict):
            out.append((apath, _s(x.get("id")), " ".join(_s(x.get(k)) for k in ("decision", "when"))))
    return out


def check_refs(repo, rep, release: str | None = None, std: dict | None = None) -> None:
    """D18（設計の文とデータ）・D23（状態の遷移）・D24（操作した人の列）。spec_check から data_std.check の後に呼ぶ。"""
    ents = getattr(repo, "entities", None) or {}
    if not ents:
        return
    std = std or load_standard()
    out = rep   # 重さは check_levels（優先度の表）が決める
    _check_named(repo, out, ents)
    _check_numbering(repo, out, ents, tuple(_s(w) for w in (std.get("numbering") or {}).get("ways") or NUMBERING_WAYS))
    _check_states(repo, out, ents)
    _check_actors(out, ents, std)


def _check_named(repo, out, ents: dict) -> None:
    names = _known_names(ents)
    cdoc = repo.d("crud.yaml") if hasattr(repo, "d") else {}
    cdoc = cdoc if isinstance(cdoc, dict) else {}
    for x in cdoc.get("not_tables") or []:
        if isinstance(x, dict) and _s(x.get("name")):
            names.add(_s(x.get("name")))
            names.add(_norm(x.get("name")))
    seen: dict[tuple[str, str], list[str]] = {}
    paths: dict[tuple[str, str], str] = {}
    for path, where, text in _texts(repo):
        for x, _x1, kind in named_tables(text):
            if not _is_known(x, names, kind):
                seen.setdefault((x, kind), []).append(where)
                paths.setdefault((x, kind), path)
    for (x, kind), wheres in seen.items():
        msg = (f"「{x}{kind}」がエンティティに無い（出てくる所: {'・'.join(dict.fromkeys(wheres))}）。"
               "表ならエンティティにして列・キー・一意の制約を決め、CRUD に足す。表でない（文書・ログ）なら言い換えるか、crud.yaml の not_tables に名前と理由を書く")
        out.warn("D18", paths[(x, kind)], msg)
    # 段の entity
    fdoc = repo.d("functions.yaml") if hasattr(repo, "d") else {}
    fpath = repo.dp("functions.yaml") if hasattr(repo, "dp") else "functions.yaml"
    for f in (fdoc.get("items") if isinstance(fdoc, dict) else None) or []:
        if not isinstance(f, dict) or not isinstance(f.get("backend"), dict):
            continue
        for st in f["backend"].get("steps") or []:
            if isinstance(st, dict) and _s(st.get("entity")) and not _entity_by_ref(ents, st.get("entity")):
                out.warn("D18", fpath, f"{_s(f.get('id'))} のバックエンドの処理の段が使う「{_s(st.get('entity'))}」がエンティティに無い（DDL に表ができない）")
    # CRUD の注記の先送り（コメントも読む）
    cpath = repo.dp("crud.yaml") if hasattr(repo, "dp") else ""
    p = getattr(repo, "root", None)
    if cpath and p is not None and (p / cpath).exists():
        for n, line in enumerate((p / cpath).read_text(encoding="utf-8").splitlines(), 1):
            m = DEFER_RE.search(line)
            if m:
                out.warn("D18", f"{cpath}:{n}", f"CRUD の注記で表を先送りしている（「{line.strip().lstrip('#- ').strip()}」）。"
                                                 "詳細設計の後に表を足す段は無い。エンティティにするか、決めるのに要る問合せを起こして未決にする")


def _check_numbering(repo, out, ents: dict, ways: tuple = NUMBERING_WAYS) -> None:
    attrs_by_name: dict[str, list[tuple[dict, dict]]] = {}
    for e in ents.values():
        for a in attrs(e):
            nb = numbering_of(a)
            where = e.get("_file") or _s(e.get("id"))
            if nb:
                way = _s(nb.get("way"))
                if way not in ways:
                    out.err("D18", where, f"{_s(e.get('id'))}.{col_of(a)} の番号の採り方「{way}」は {'・'.join(ways)} のどれでもない")
                elif way == "採番の表" and not _entity_by_ref(ents, nb.get("table")):
                    out.err("D18", where, f"{_s(e.get('id'))}.{col_of(a)} は採番の表から取るが、採番の表のエンティティ（table）「{_s(nb.get('table'))}」が無い")
                if _s(a.get("type")).startswith("string") and not _s(nb.get("format")):
                    out.warn("D18", where, f"{_s(e.get('id'))}.{col_of(a)}（{_s(a.get('name'))}）は文字の番号なのに形（format: 桁・前ゼロ・年を含むか）が無い")
            if a.get("fk") or not NUMBER_NAME_RE.search(_s(a.get("name"))):
                continue
            attrs_by_name.setdefault(_s(a.get("name")), []).append((e, a))
    hits: dict[str, list[str]] = {}
    paths: dict[str, str] = {}
    gapless: set[str] = set()
    for path, where, whole in _texts(repo):
        for text in re.split(r"[。\n]", whole):
            if "シーケンス" not in text and "採番" not in text:
                continue
            for nm, pairs in attrs_by_name.items():
                if nm in text and not any(numbering_of(a) for _, a in pairs):
                    hits.setdefault(nm, []).append(where)
                    paths.setdefault(nm, path)
                    if "採番" in text:
                        gapless.add(nm)
                elif nm in text and "採番" in text and all(_s(numbering_of(a).get("way")) == "シーケンス" for _, a in pairs if numbering_of(a)):
                    out.warn("D18", path, f"{where} は「{nm}」を採番の表で取ると書くが、エンティティの番号の採り方はシーケンス（欠番が出る）")
    for nm, wheres in hits.items():
        e, _a = attrs_by_name[nm][0]
        way = "採番の表" if nm in gapless else "シーケンス"
        out.warn("D18", paths[nm], f"「{nm}」を文で{way}から取ると書いたが（{'・'.join(dict.fromkeys(wheres))}）、エンティティ {_s(e.get('id'))}（{_s(e.get('name'))}）の属性に"
                                   f"番号の採り方（numbering: {way}）が無い。DDL にシーケンスも採番の表も出ない")


def _person(by) -> bool:
    b = _s(by)
    return b not in SYSTEM_ACTORS and not re.match(id_shapes.of("BT", "IF"), b)


def _transitions(e: dict) -> list[dict]:
    st = e.get("states")
    return [t for t in (st.get("transitions") or []) if isinstance(t, dict)] if isinstance(st, dict) else []


# 状態の値は、文の中で別の語の一部にも出る（「出荷確定」の「確定」）。前後が漢字・片仮名・英数なら数えない。
_WORD_CH = re.compile(r"[一-龥々〆ヵヶァ-ヴーA-Za-z0-9Ａ-Ｚａ-ｚ０-９]")
STATE_HEADS = ("全部", "全件", "再", "仮")                                              # 状態の値のすぐ前にあっても、その状態を指す語
STATE_TAILS = ("状態", "中", "済", "後", "前", "時", "分", "以", "又", "及")   # すぐ後ろにあっても指す語


def state_in(state: str, text: str, states, own: tuple = ()) -> bool:
    """文が状態の値 state を指すか。ほかの長い状態の値（引き当て確定）や複合語（出荷確定・未確定）の一部は数えない。
    own はそのエンティティの呼び名で、前後に付いていても指す（「受注確定」）。"""
    if not state:
        return False
    for longer in sorted((x for x in states if x != state and state in x), key=len, reverse=True):
        text = text.replace(longer, "　")
    for m in re.finditer(re.escape(state), text):
        head, tail = text[:m.start()], text[m.end():]
        before = not _WORD_CH.match(head[-1:]) or head.endswith(STATE_HEADS + own)
        after = not _WORD_CH.match(tail[:1]) or tail.startswith(STATE_TAILS + own)
        if before and after:
            return True
    return False


def _check_states(repo, out, ents: dict) -> None:
    stuck: set[tuple[str, str]] = set()   # 行き止まりと言った状態（送り直しの点検で重ねて言わない）
    for eid, e in ents.items():
        ts = _transitions(e)
        if not ts:
            continue
        where = e.get("_file") or eid
        st = e["states"]
        starts = {_s(t.get("to")) for t in ts if _s(t.get("from")) in STATE_EDGE}
        initial = {_s(st.get("initial"))} if _s(st.get("initial")) else (starts or {_s(ts[0].get("from"))})
        waived = {_s(x.get("state")) for x in st.get("no_manual_end") or [] if isinstance(x, dict) and _s(x.get("reason"))}
        outs: dict[str, list[dict]] = {}
        for t in ts:
            outs.setdefault(_s(t.get("from")), []).append(t)
        for s0, os_ in outs.items():
            # 始まりの状態（作ったその場でシステムが振り分ける）・終わりへ出る状態・理由つきで外した状態は見ない
            if s0 in initial or s0 in waived or s0 in STATE_EDGE or any(_s(t.get("to")) in STATE_EDGE for t in os_):
                continue
            if all(not _person(t.get("by")) for t in os_):
                to = "・".join(dict.fromkeys(_s(t.get("to")) for t in os_))
                stuck.add((eid, s0))
                out.warn("D23", where, f"{eid}（{_s(e.get('name'))}）の状態「{s0}」は終わりの状態でないのに、出る遷移がシステムの {len(os_)} 本（{to}）だけで、"
                                       "人が終わらせる（取り消す・打ち切る）遷移が無い。相手の応答が来ないと、この状態に残り続ける。"
                                       "人の遷移（誰が・いつ・理由）を足すか、足さない理由を states.no_manual_end に書く")
    _check_resend(out, ents, stuck)
    # 決定表の then と遷移
    every = {_s(t.get(k)) for e in ents.values() for t in _transitions(e) for k in ("from", "to")}   # 全エンティティの状態の値
    words: dict[tuple, list[str]] = {}     # (エンティティ, 状態, 移る前, 理由の値) → [決定表 規則]
    wpath: dict[tuple, str] = {}
    for rid, r in (getattr(repo, "rules", None) or {}).items():
        where = r.get("_file") or rid
        for rule in r.get("rules") or []:
            if not isinstance(rule, dict):
                continue
            when, then = _s(rule.get("when")), _s(rule.get("then"))
            for eid, e in ents.items():
                ts = _transitions(e)
                if not ts:
                    continue
                states = list(dict.fromkeys([_s(t.get("from")) for t in ts] + [_s(t.get("to")) for t in ts]))
                own = tuple(n for n in {base_name(e.get("name")), _s(e.get("name"))} if n)
                for key in _reason_gaps(when, then, eid, e, ts, states, every, own):
                    words.setdefault(key, []).append(f"{rid} {_s(rule.get('id'))}")
                    wpath.setdefault(key, where)
                if _s(e.get("name")) and base_name(e.get("name")) in when + then:
                    _rule_pairs(out, where, f"{rid} {_s(rule.get('id'))}", when, then, eid, e, ts, states, every, own)
    for (eid, target, src, v), rules in words.items():
        e = ents[eid]
        nm = next((_s(a.get("name")) for a in attrs(e) if _s(a.get("name")) == target + "理由"), target + "理由")
        out.warn("D23.決定表", wpath[(eid, target, src, v)], f"{'・'.join(dict.fromkeys(rules))} は{_s(e.get('name'))}を「{target}」（{nm} {v}）にするが、{eid} の遷移（{src} → {target}）の"
                                                      f"いつ（when）に「{v}」が無い（決定表と状態の遷移で語が食い違う。単体テストの仕様は遷移から作るので、ここが抜けるとテストも抜ける）")


def _check_resend(out, ents: dict, stuck: set) -> None:
    """D23: システムが送り直しを続ける状態に、人が止める操作が無い（始まりの状態でも言う）。
    送り直しを続ける = システムの遷移が同じ状態へ戻る・システムの遷移だけで元の状態へ戻る・遷移の文が限りの無い送り直し。
    その行き来できる状態のどこからも、人の遷移で外へ出られないものを言う。回数の限り（3 回・上限）が書いてあり、
    あきらめた先の状態に人の遷移があるものは言わない。"""
    for eid, e in ents.items():
        ts = _transitions(e)
        if not ts:
            continue
        st = e["states"]
        waived = {_s(x.get("state")) for x in st.get("no_manual_end") or [] if isinstance(x, dict) and _s(x.get("reason"))}
        auto = [t for t in ts if not _person(t.get("by"))]

        def reach(start: str, a: str, b: str) -> set[str]:
            seen, todo = set(), [start]
            while todo:
                cur = todo.pop()
                for t in auto:
                    n = _s(t.get(b))
                    if _s(t.get(a)) == cur and n not in seen and n not in STATE_EDGE:
                        seen.add(n)
                        todo.append(n)
            return seen

        def text(t: dict) -> str:
            return " ".join(_s(t.get(k)) for k in ("when", "what", "action"))

        said: set[str] = set()
        for t in auto:
            s0 = _s(t.get("from"))
            if s0 in said or s0 in STATE_EDGE or s0 in waived or (eid, s0) in stuck:
                continue
            after = reach(s0, "from", "to")
            if s0 not in after and not ENDLESS_RE.search(text(t)):   # 同じ状態へ戻る道も、限りの無い送り直しの文も無い
                continue
            loop = {s0} | (after & reach(s0, "to", "from"))
            exits = [x for x in ts if _s(x.get("from")) in loop and _s(x.get("to")) not in loop]
            if any(_person(x.get("by")) for x in exits):
                continue
            inside = [x for x in auto if _s(x.get("from")) in loop]
            if any(BOUND_RE.search(text(x)) for x in inside) and any(
                    _person(y.get("by")) and _s(y.get("from")) == _s(x.get("to")) for x in exits for y in ts):
                continue
            said |= loop
            out.warn("D23", e.get("_file") or eid, f"{eid}（{_s(e.get('name'))}）の状態「{s0}」はシステムが送り直しを続けるのに、人が止める操作が無い"
                                                   "（相手が受け取らないと送り続ける）。人の遷移（誰が・いつ・理由。送るのをやめる・取り消す）を足すか、"
                                                   "足さない理由を states.no_manual_end に書く")


def _reason_gaps(when, then, eid, e, ts, states, every, own) -> list[tuple]:
    """「{状態}理由」の属性の値が then に出たら、その状態へ入る遷移の when に同じ語があるか。返す: [(エンティティ, 状態, 移る前, 値)]。"""
    out = []
    for a in attrs(e):
        nm = _s(a.get("name"))
        target = nm[:-2] if nm.endswith("理由") else ""
        if not target or target not in states or not (nm in then or state_in(target, then, every, own)):
            continue
        froms = [s0 for s0 in states if s0 != target and state_in(s0, when, every, own)]
        into = [t for t in ts if _s(t.get("to")) == target and (not froms or _s(t.get("from")) in froms)]
        for v in _enum_values(a):
            if v and v in then and into and not any(v in _s(t.get("when")) for t in into):
                out.append((eid, target, "・".join(dict.fromkeys(_s(t.get("from")) for t in into)), v))
    return out


def _rule_pairs(out, where, label, when, then, eid, e, ts, states, every, own) -> None:
    """今の状態（when）→ 移る先（then）の遷移があるか。決定表がそのエンティティの名前を出すときだけ・否定の then は見ない。"""
    if NEG_RE.search(then):
        return
    pairs = {(_s(t.get("from")), _s(t.get("to"))) for t in ts}
    froms = [s0 for s0 in states if state_in(s0, when, every, own)]
    tos = [s1 for s1 in states if state_in(s1, then, every, own)]
    for s0 in froms:
        for s1 in tos:
            if s0 != s1 and (s0, s1) not in pairs:
                out.warn("D23.決定表", where, f"{label} は「{s0}」の{_s(e.get('name'))}を「{s1}」にすると読めるが、{eid} の状態の遷移に {s0} → {s1} が無い")


def _check_actors(out, ents: dict, std: dict) -> None:
    rule = std.get("actor_columns") or {}
    if not isinstance(rule, dict):
        return
    user = _s(rule.get("entity"))
    sfx = [_s(x) for x in rule.get("suffixes") or [] if _s(x)]
    ue = next((e for e in ents.values() if base_name(e.get("name")) == user), None)
    if not (user and sfx and ue):
        return
    for eid, e in ents.items():
        for a in attrs(e):
            c = col_of(a)
            if not any(c.endswith(x) for x in sfx):
                continue
            fk = _s(a.get("fk"))
            if not fk:
                if _s(a.get("type")).startswith("string"):
                    out.warn("D24", e.get("_file") or eid, f"{eid}.{c}（{_s(a.get('name'))}）は操作した人の列なのに参照先（外部キー）が無い。{user}（{_s(ue.get('id'))}）を指す")
                continue
            ref = fk.split(".")[0]
            if ref != _s(ue.get("id")) and not _s(a.get("actor_reason")):
                re_ = ents.get(ref) or {}
                out.warn("D24", e.get("_file") or eid, f"{eid}.{c}（{_s(a.get('name'))}）は操作した人の列なのに{_s(re_.get('name')) or ref}を指す。標準では{user}で持つ"
                                                       f"（業務上の担当者〈承認者など〉を{_s(re_.get('name')) or ref}で持つなら理由を actor_reason に書く）")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(HERE))
    ap.add_argument("--release", choices=["spec"])
    a = ap.parse_args()
    import check_levels
    import spec_check
    rep = spec_check.Report()
    check(spec_check.Repo(pathlib.Path(a.root), rep), rep, a.release)
    rep.items = check_levels.grade(rep.items, a.release, pathlib.Path(a.root))
    for i in sorted(rep.items, key=lambda x: (x["code"], x["level"] != "error")):
        print(f"| { {'error': 'エラー', 'warn': '警告', 'info': '情報'}[i['level']]} | {i['code']} | {i['where']} | {i['msg']} |")
    print(f"data_std: エラー {len(rep.errors)} 件 / 警告 {len(rep.warnings)} 件")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
