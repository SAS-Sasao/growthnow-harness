#!/usr/bin/env python3
"""design_conflicts — 同じ機能を受け持つ設計の原本どうしの食い違い（D22。試しの案件の設計の独立レビュー 2026-12-21 の H2）。

設計チームの初回で、同じ機能（fn）について、機能の設計（functions.yaml）・バッチ（batches.yaml）・結合テスト（integration-tests.yaml）
が別々の担当に書かれ、同じエラーに違う扱い・違うトランザクションの単位が残った（レビューの R2-03・R2-04・R2-06・R1-04）。
ここでは機能ごとに、同じエラーコードの扱いと、トランザクションの単位と、排他の決め（方式の data_protection の DP）を並べ、
食い違いがはっきりしたものだけを警告にする。並べた表（--conflicts）は人が読んで、機械では決められない食い違いを探すためのもの。

検査（spec_check が呼ぶ。設計の原本 functions.yaml がある案件だけ。警告）:
  D22 a 同じ機能・同じエラーコードで、機能の errors の action と結合テストのパターン（error が同じコード）の expected が、
        同じ状態の列（エンティティの states）の違う値を書いている（例: 機能は「受付のまま次の回」、テストは「取込エラー」）
      b 機能のトランザクションの単位（backend.transaction の「注文 1 件ずつ」「ファイル 1 本」）と、その機能を受け持つバッチの
        トランザクションの単位（process・rerun の文）が違う
      c 段の文の排他のやり方（FOR UPDATE・アドバイザリロック・版）が、その段の protection で引く DP の決め（method と decision）に無い。
        段が「待つ」と書いているのに、その段が行を取らない（FOR UPDATE も、行を取る DP も引いていない）
      d 機能のエラーのコードが方式の DP の決めで出すコード（例 LOCK_TIMEOUT は DP-04）なのに、その機能の段も機能もその DP を引いていない
  機械で決められないもの（エラーコードの無いバッチの扱いと機能の扱いの違い・「待たせる」相手の機能が行を取るか）は、表に並べるだけ。
  「待たせる」と書いたときの相手の段は、点検表 templates/checklists/data-protection.yaml の人の項目で見る。

使い方:
  uv run python tools/design_trace.py --conflicts         # 機能ごとに並べた表（Markdown）
  uv run python tools/design_trace.py --conflicts --gaps  # 要件の表の足りない行と、食い違いのある機能だけの表
  uv run python tools/design_trace.py --conflicts --impl  # 実装できるかの点検の表と、並べた表
"""
from __future__ import annotations

import re
import id_shapes

CODE_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")
DP_RE = re.compile(rf"\b{id_shapes.of('DP')}\b")
# 排他のやり方（段の文・DP の決めの文から読む）
MECH = {
    "行を取る（FOR UPDATE）": re.compile(r"FOR\s+UPDATE|悲観ロック", re.I),
    "アドバイザリロック": re.compile(r"アドバイザリ|advisory", re.I),
    "版で比べる（楽観ロック）": re.compile(r"楽観ロック|版で守|版と比べ|読んだ版|版が同じ|版が違"),
}
ROW = "行を取る（FOR UPDATE）"
WAIT_RE = re.compile(r"待つ(?![たせ])|待って|待ち合わせ")   # この段が待つ（「待たせる」は相手を待たせる側なので除く）
# トランザクションの単位: 「注文 1 件ずつ」「ファイル 1 本の…を 1 つのトランザクション」「請求先 1 件ごと」
UNIT_RE = [re.compile(r"([一-龠ァ-ヶーA-Za-z]+)\s*1\s*[件本つ回](?:（[^）]*）)?\s*(?:ずつ|ごと)"),
           re.compile(r"([一-龠ァ-ヶーA-Za-z]+)\s*1\s*[件本つ回]の[^。]*?1\s*つのトランザクション")]
# 状態の値の後ろに来てよい字（「受付のまま」「取込エラー（理由」「取込エラーにして」は状態。「受付の番号」「受付結果」は状態でない）
STATE_TAIL = r"(?=のまま|にし|にす|になる|になり|にな|に戻|へ|として|（|で残|$|[。、\s）])"
# 送り直し・取り直しの後の扱い（「続けて失敗したら送信エラーにする」）。テストは取り直して通る道を見ることがあるので、
# 扱いにこの節があるときは、節より前の状態だけで比べる
ESCALATE_RE = re.compile(r"続けて失敗したら|それでも失敗したら|失敗が続いたら|続けて失敗すると")
NOTE_RE = re.compile(r"（[^（）]*）")


def action_core(action: str) -> str:
    """機能の扱いの文から、比べる部分だけを残す: 括弧の注記（要件の言い方・回答待ち・推す案）と、送り直しの後の節を除く。"""
    t = _s(action)
    while NOTE_RE.search(t):
        t = NOTE_RE.sub("", t)
    return ESCALATE_RE.split(t)[0]


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _items(doc, key: str = "items") -> list[dict]:
    v = doc.get(key) if isinstance(doc, dict) else doc
    return [x for x in v or [] if isinstance(x, dict)] if isinstance(v, list) else []


def _text(*vs) -> str:
    out = []
    for v in vs:
        if isinstance(v, dict):
            out.append(_text(*v.values()))
        elif isinstance(v, list):
            out.append(_text(*v))
        elif v is not None:
            out.append(str(v))
    return " ".join(x for x in out if x)


# ---------------------------------------------------------------- 索引
def state_values(repo) -> dict[str, set[str]]:
    """{エンティティ名.状態の列: {値}}。エンティティの states（field と transitions の from・to）から。"""
    out: dict[str, set[str]] = {}
    for e in repo.entities.values():
        st = e.get("states") if isinstance(e.get("states"), dict) else None
        if not st:
            continue
        key = f"{_s(e.get('name'))}.{_s(st.get('field')) or '状態'}"
        for t in st.get("transitions") or []:
            if isinstance(t, dict):
                for k in ("from", "to"):
                    for v in _list(t.get(k)):
                        if len(_s(v)) >= 2:
                            out.setdefault(key, set()).add(_s(v))
    return out


def states_in(text: str, values: dict[str, set[str]]) -> dict[str, set[str]]:
    """文に出てくる状態の値（状態の列ごと）。長い値を先に当て、短い値が長い値の一部として当たらないようにする。"""
    out: dict[str, set[str]] = {}
    for key, vals in values.items():
        rest = text
        for v in sorted(vals, key=len, reverse=True):
            pat = re.compile(re.escape(v) + STATE_TAIL)
            if pat.search(rest):
                out.setdefault(key, set()).add(v)
                rest = pat.sub("　", rest)
    return out


def mechanisms(text: str) -> set[str]:
    return {k for k, rx in MECH.items() if rx.search(text)}


def unit_of(text: str) -> str:
    for rx in UNIT_RE:
        m = rx.search(text)
        if m:
            return m.group(1)
    return ""


def protections(repo) -> dict[str, dict]:
    """{DP-NN: {mech, codes, label}}。方式の data_protection の行から。"""
    arch = repo.d("architecture.yaml")
    rows = [x for x in (arch.get("data_protection") if isinstance(arch, dict) else None) or [] if isinstance(x, dict) and _s(x.get("id"))]
    out = {}
    for x in rows:
        txt = _text(x.get("method"), x.get("decision"))
        out[_s(x["id"])] = {"mech": mechanisms(txt), "codes": set(CODE_RE.findall(_s(x.get("decision")))),
                            "refs": set(DP_RE.findall(_s(x.get("decision")))) - {_s(x["id"])},
                            "label": "・".join(v for v in (_s(x.get("topic")), _s(x.get("method")), _s(x.get("label"))) if v)}
    return out


def code_owners(dps: dict[str, dict]) -> dict[str, set[str]]:
    """{エラーコード: {そのコードを出す DP}}。決めの文にコードがある DP と、その DP を「DP-04 と同じ」のように引く DP。"""
    own: dict[str, set[str]] = {}
    for did, x in dps.items():
        for c in x["codes"]:
            own.setdefault(c, set()).add(did)
    for c, ds in own.items():
        ds |= {did for did, x in dps.items() if x["refs"] & ds}
    return own


# ---------------------------------------------------------------- 機能ごとに並べる
def rows(repo) -> list[dict]:
    """機能ごとの行: {id, name, codes: {コード: [(出どころ, 文, {状態})]}, batch_errors: [(BT, when, action)], units: [(出どころ, 単位, 文)],
    findings: [(記号の枝, 文)], where}。"""
    fns = _items(repo.d("functions.yaml"))
    if not fns:
        return []
    values = state_values(repo)
    dps = protections(repo)
    owners = code_owners(dps)
    batches = _items(repo.d("batches.yaml"))
    tests = _items(repo.d("integration-tests.yaml"))
    fwhere, bwhere, twhere = repo.dp("functions.yaml"), repo.dp("batches.yaml"), repo.dp("integration-tests.yaml")
    by_id = {_s(f.get("id")): f for f in fns}
    scen = {_s(t.get("id")): [_s(x) for x in _list(t.get("fn"))] for t in tests}

    def agrees_elsewhere(src: str, code: str, st: dict, fid: str) -> bool:
        """結合テストのパターン（src は「IT-05 P2 の期待」）が、同じシナリオの別の機能の同じコードの扱いと状態で合うか。"""
        for other in scen.get(src.split(" ")[0], []):
            if other == fid or other not in by_id:
                continue
            for e in _list(by_id[other].get("errors")):
                if isinstance(e, dict) and _s(e.get("code")) == code:
                    ost = states_in(action_core(e.get("action")), values)
                    if any(st[k] & ost[k] for k in set(st) & set(ost)):
                        return True
        return False
    out = []
    for f in fns:
        fid, name = _s(f.get("id")), _s(f.get("name"))
        be = f.get("backend") if isinstance(f.get("backend"), dict) else {}
        steps = [x for x in be.get("steps") or [] if isinstance(x, dict)]
        errs = [e for e in _list(f.get("errors")) if isinstance(e, dict) and _s(e.get("code"))]
        codes: dict[str, list] = {}
        for e in errs:
            codes.setdefault(_s(e["code"]), []).append((f"{fid} の扱い", f"{_s(e.get('when'))} → {_s(e.get('action'))}",
                                                         states_in(action_core(e.get("action")), values)))
        for t in tests:
            if fid not in [_s(x) for x in _list(t.get("fn"))]:
                continue
            for p in _items(t, "patterns"):
                c = _s(p.get("error"))
                if c and c in codes:
                    exp = _text(p.get("expected"))
                    codes[c].append((f"{_s(t.get('id'))} {_s(p.get('id'))} の期待", f"{_s(p.get('name'))}: {exp}", states_in(exp, values)))
        mine = [b for b in batches if fid in [_s(x) for x in _list(b.get("fn"))]]
        batch_errors = [(_s(b.get("id")), _s(e.get("when")), _s(e.get("action"))) for b in mine for e in _list(b.get("errors")) if isinstance(e, dict)]
        findings: list[tuple[str, str, str]] = []   # (枝, 場所, 文)
        # a 同じコードで、状態の列の値が食い違う。結合テストのシナリオは複数の機能を持つので、同じシナリオの別の機能の扱いと
        #   合うパターンは、その機能のものとして比べない
        for c, sts in codes.items():
            mine_side = [x for x in sts if x[0].endswith("の扱い") and x[2]]
            for src, txt, st in sts:
                if src.endswith("の扱い") or agrees_elsewhere(src, c, st, fid):
                    continue
                for msrc, mtxt, mst in mine_side:
                    for key in set(st) & set(mst):
                        if not (st[key] & mst[key]):
                            findings.append(("a", twhere, f"{fid}（{name}）のエラー {c}: 機能の扱いは {key} を「{'・'.join(sorted(mst[key]))}」にする"
                                                          f"が、{src}は「{'・'.join(sorted(st[key]))}」。どちらかに揃える（機能: {mtxt} ／ テスト: {txt}）"))
        # b トランザクションの単位
        units = []
        fu = unit_of(_s(be.get("transaction")))
        if fu:
            units.append((f"{fid} の transaction", fu, _s(be.get("transaction"))))
        for b in mine:
            for t in [_s(x) for x in _list(b.get("process")) + [b.get("rerun")] if "トランザクション" in _s(x)]:
                bu = unit_of(t)
                if bu:
                    units.append((f"{_s(b.get('id'))} の処理", bu, t))
                    if fu and bu != fu:
                        findings.append(("b", fwhere, f"{fid}（{name}）のトランザクションの単位は「{fu}」ごとだが、受け持つバッチ {_s(b.get('id'))}（{_s(b.get('name'))}）は"
                                                       f"「{bu}」ごと。どちらかに揃える（機能: {_s(be.get('transaction'))} ／ バッチ: {t}）"))
                    break
        # c 段の文の排他のやり方と、引く DP
        has_row = False
        for i, st_ in enumerate(steps, 1):
            txt = _text(st_.get("what"), st_.get("detail"))
            prot = [_s(p) for p in _list(st_.get("protection")) if _s(p)]
            have = set().union(*(dps[p]["mech"] for p in prot if p in dps)) if prot else set()
            said = mechanisms(txt)
            if ROW in said or ROW in have:
                has_row = True
            for m in sorted(said - have):
                if prot and all(p in dps for p in prot):
                    findings.append(("c", fwhere, f"{fid}（{name}）の段 {i}「{_s(st_.get('what'))}」は「{m}」と書くが、引く {'・'.join(prot)}"
                                                   f"（{'／'.join(dps[p]['label'] for p in prot)}）の決めにそのやり方が無い。段の文か protection を直す"))
            if WAIT_RE.search(txt) and ROW not in said and ROW not in have:
                findings.append(("c", fwhere, f"{fid}（{name}）の段 {i}「{_s(st_.get('what'))}」は「待つ」と書くが、この段は行を取らない"
                                               f"（FOR UPDATE も、行を取る DP も引いていない{('。引くのは ' + '・'.join(prot)) if prot else ''}）。"
                                               "待つなら同じ行を取る段を足すか、更新の条件で弾いてエラーにする"))
        # d エラーのコードを出す DP を引いていない
        used = {_s(p) for x in steps for p in _list(x.get("protection"))} | {_s(p) for p in _list(be.get("protection"))}
        for c in codes:
            own = owners.get(c) or set()
            if own and not (own & used):
                findings.append(("d", fwhere, f"{fid}（{name}）のエラー {c} は方式の {'・'.join(sorted(own))} の決めで出るコードだが、"
                                               f"この機能の段も機能も {'・'.join(sorted(own))} を引いていない（そのエラーが起きる段が無い）。段を足すかエラーを外す"))
        out.append({"id": fid, "name": name, "codes": codes, "batch_errors": batch_errors, "units": units,
                    "findings": findings, "row_lock": has_row, "where": fwhere, "bwhere": bwhere})
    return out


def check(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    return [("warn", "D22", where, msg) for r in rows(repo) for _, where, msg in r["findings"]]


def markdown(rs: list[dict], gaps_only: bool = False) -> str:
    """機能ごとに、エラーコードごとの扱い（機能・テスト）・バッチの扱い・トランザクションの単位・食い違いを並べる。"""
    out = ["| 機能 | 名前 | エラーコード | 出どころ | 扱い・期待 |", "|---|---|---|---|---|"]
    for r in rs:
        if gaps_only and not r["findings"]:
            continue
        for c, sts in r["codes"].items():
            for src, txt, _ in sts:
                out.append(f"| {r['id']} | {r['name']} | {c} | {src} | {txt} |")
        for bt, when, action in r["batch_errors"]:
            out.append(f"| {r['id']} | {r['name']} | （コードなし） | {bt} の扱い | {when} → {action} |")
        for src, u, txt in r["units"]:
            out.append(f"| {r['id']} | {r['name']} | （トランザクションの単位: {u}） | {src} | {txt} |")
    finds = [(r["id"], k, msg) for r in rs for k, _, msg in r["findings"]]
    if finds:
        out += ["", "| 機能 | 枝 | 食い違い |", "|---|---|---|"] + [f"| {i} | {k} | {m} |" for i, k, m in finds]
    return "\n".join(out)
