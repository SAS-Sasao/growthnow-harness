#!/usr/bin/env python3
"""level_cover — テストの段（内部結合・外部結合・総合）ごとに、要るシナリオを設計の原本から導き、無い行を ID で出す（LV1〜LV4）。

オーナー（2026-12-25）「内部と外部結合の分けは必須だね調査して知見取ってそれぞれに必要なシナリオ起こす必要がある /
内部結合：アプリ内部で完結する結合テスト　外部結合：アプリの外のシステムと連携するテストがメインだね　総合は業務シナリオに近い形で全体通すテスト」。
段の分け方は JSTQB FL シラバス v4.0 2.2.1（コンポーネント統合テスト・システム統合テスト・システムテスト）に合わせ、
テストレベルを「テスト対象・目的・テストベース・欠陥・アプローチと責務」で区別する（方法の台帳 MT-TS-15）。

段と仕様の原本（docs/02-design/06-tests/）:
  内部結合  integration-tests.yaml（IT-NN。DOC-T03 内部結合テスト仕様書）。アプリの中で完結する結合。外の相手は模擬（スタブ）
  外部結合  external-tests.yaml（XT-NN。DOC-T06 外部結合テスト仕様書）。外部 IF 1 本ごとに、相手の検証環境（か本番の相手）とつなぐ
  総合      system-tests.yaml（ST-NN。DOC-T07 総合テスト仕様書）。業務フロー 1 本ごとに、業務の流れを通しで確かめる

導き方（設計の原本の行 → 要るシナリオの行）:
  内部結合  画面の遷移（screens.yaml の next）1 本 → 両方の画面を通す IT が 1 本以上
            業務フローの機能の受け渡し（業務要件の flow で、機能の手順から次の機能の手順へ。判断・人の手順は飛び越える）1 本 → 両方の機能を通す IT
  外部結合  外部 IF（interfaces.yaml）1 本 → その IF を通す XT が 1 本以上。IF の設計から要る観点（下の needs_of）ごとにパターンが 1 つ以上
  総合      業務フロー（processes のうち、機能を使う手順のあるもの）1 本 → その業務を通す ST が 1 本以上
            業務フローの終わり（outcomes）1 つ → そこに行き着く ST のパターンが 1 つ以上
            総合テストの観点（test-plan.yaml の system_test.viewpoints の label）1 つ → それを確かめる ST（viewpoints）が 1 本以上

検査（spec_check が呼ぶ。設計の原本 functions.yaml がある案件だけ。どれも警告で、設計の承認 --release spec ではエラー）:
  LV1 内部結合のシナリオの抜け  LV2 外部結合のシナリオと観点の抜け・相手と環境の未定（知らない観点・知らない IF はいつもエラー）
  LV3 総合のシナリオ・終わり・観点の抜け（知らない業務フロー・手順・終わりはいつもエラー）
  LV4 Gherkin の段のタグ（@内部結合・@外部結合・@総合。無ければ内部結合）: 仕様の段とタグの食い違い・2 つの段のタグはいつもエラー。
      仕様のどの scenarios にも無い @外部結合・@総合 のシナリオ・仕様が指す名前のシナリオが無い は警告
外す: 各原本の `not_needed: [{target, reason}]`（target は行の対象。観点だけを外すときは `IF-01#再送`）。理由の無い行は外さない。
      外した行は情報で出す（黙って消さない）。

使い方:
  uv run python tools/level_cover.py              # 段ごとの表（Markdown）
  uv run python tools/level_cover.py --gaps       # 足りない行だけ（ID つき）
  uv run python tools/level_cover.py --counts     # 段ごとの 要る行・足りない行・外した行 の数
  uv run python tools/level_cover.py --check      # LV1〜LV4 の検査だけ（spec_check と同じ）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

LEVELS = ("内部結合", "外部結合", "総合")
SOURCE = {"内部結合": "integration-tests.yaml", "外部結合": "external-tests.yaml", "総合": "system-tests.yaml"}
PREFIX = {"内部結合": "IT", "外部結合": "XT", "総合": "ST"}
CODE = {"内部結合": "LV1", "外部結合": "LV2", "総合": "LV3"}
TAG = {"内部結合": "@内部結合", "外部結合": "@外部結合", "総合": "@総合"}
TAG_LEVEL = {v: k for k, v in TAG.items()}
DEFAULT_LEVEL = "内部結合"   # 段のタグの無いシナリオ（アプリの中で、外の相手を模擬にして通す）

# 外部結合の観点（パターンの aspect）。上の 7 つは IF の設計から要るかを導く。順序・時刻は導かない（書いてよい）
EXT_ASPECTS = ("正常", "形式", "文字コード", "件数", "相手の異常", "再送", "二重", "順序", "時刻")
EXT_WHY = {"正常": "どの IF にも要る", "形式": "どの IF にも要る（項目・桁・区切り・見出しの行が相手の仕様と合うか）",
           "文字コード": "ファイルで受け渡す・文字コードの決めがある", "件数": "ファイルで受け渡す・件数の見込みがある（0 件と最大の件数）",
           "相手の異常": "IF の errors がある（つながらない・拒まれた・時間切れ）", "再送": "IF の retry がある",
           "二重": "受ける IF（同じものを 2 度受けても 2 度取り込まない）"}
FILE_LIKE = re.compile(r"ファイル|CSV|TSV|固定長|XML|EDI|SFTP|FTP|全銀", re.I)
ENCODING = re.compile(r"文字コード|Shift[_-]?JIS|SJIS|UTF-?8|EBCDIC|JIS ?X|EUC", re.I)
VOLUME = re.compile(r"\d[\d,]*\s*(件|行)")
ENVIRONMENTS = ("相手の検証環境", "本番の相手", "模擬")
RAN_WITH = ("模擬", "本物")       # 外部結合のパターンを回した相手（ran の with）
RAN_RESULT = ("合格", "不合格")
ST_ROW = "観点「{}」"


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _items(doc) -> list[dict]:
    return [i for i in (doc.get("items") or [] if isinstance(doc, dict) else []) if isinstance(i, dict)]


def _text(v) -> str:
    if isinstance(v, dict):
        return " ".join(_text(x) for x in v.values())
    if isinstance(v, list):
        return " ".join(_text(x) for x in v)
    return _s(v)


# ---------------------------------------------------------------- 導き方
def needs_of(itf: dict) -> list[str]:
    """外部 IF の設計から、外部結合で要る観点。"""
    text = " ".join(_text(itf.get(k)) for k in ("method", "format", "frequency", "note"))
    out = ["正常", "形式"]
    file_like = bool(FILE_LIKE.search(_text(itf.get("method")) + " " + _text(itf.get("format"))))
    if file_like or ENCODING.search(text):
        out.append("文字コード")
    if file_like or VOLUME.search(text):
        out.append("件数")
    if _list(itf.get("errors")):
        out.append("相手の異常")
    if itf.get("retry"):
        out.append("再送")
    if "受" in _s(itf.get("direction")):
        out.append("二重")
    return out


def _processes(repo) -> list[dict]:
    br = repo.req.get("business-requirements.yaml") or {}
    return [p for p in (br.get("processes") or [] if isinstance(br, dict) else []) if isinstance(p, dict) and p.get("id")]


def _flow_links(bp: dict) -> list[tuple[str, str]]:
    """業務フローの中で、機能の手順から次の機能の手順への受け渡し（判断・人の手順・帳票は飛び越える）。"""
    steps = [s for s in _list(bp.get("flow")) if isinstance(s, dict) and s.get("id")]
    ids = {_s(s["id"]): s for s in steps}
    pid = _s(bp.get("id"))

    def full(x) -> str | None:
        x = _s(x)
        if x in ids:
            return x
        return f"{pid}-{x}" if f"{pid}-{x}" in ids else None

    def succ(i: int) -> list[str]:
        s = steps[i]
        if s.get("branch"):
            return [y for b in _list(s.get("branch")) if isinstance(b, dict) for y in [full(b.get("to"))] if y]
        if s.get("next"):
            return [y for n in _list(s.get("next")) for y in [full(n)] if y]
        if _s(s.get("kind")) != "end" and i + 1 < len(steps):
            return [_s(steps[i + 1]["id"])]
        return []

    pos = {_s(s["id"]): i for i, s in enumerate(steps)}
    out: list[tuple[str, str]] = []
    for i, s in enumerate(steps):
        fa = [_s(x) for x in _list(s.get("fn")) if _s(x)]
        if not fa:
            continue
        seen, todo = set(), succ(i)
        while todo:
            n = todo.pop(0)
            if n in seen:
                continue
            seen.add(n)
            fb = [_s(x) for x in _list(ids[n].get("fn")) if _s(x)]
            if fb:
                out += [(a, b) for a in fa for b in fb if a != b and (a, b) not in out]
                continue
            todo += succ(pos[n])
    return out


def _viewpoints(repo) -> list[dict]:
    tp = repo.req.get("test-plan.yaml") or {}
    st = (tp.get("system_test") or {}) if isinstance(tp, dict) else {}
    return [v for v in _list(st.get("viewpoints")) if isinstance(v, dict) and _s(v.get("label"))]


def _uses_system(bp: dict) -> bool:
    """業務フローに機能を使う手順があるか（flow が無い業務は分からないので、あるとして数える）。"""
    flow = [s for s in _list(bp.get("flow")) if isinstance(s, dict)]
    return not flow or any(_list(s.get("fn")) or _s(s.get("means")) in ("screen", "auto") for s in flow)


def derive(repo) -> list[dict]:
    """段ごとに要るシナリオの行。{level, kind, target, label, needs, covered_by, got, lack, excluded}。"""
    its, xts, sts = (_items(repo.d(SOURCE[lv])) for lv in LEVELS)
    rows: list[dict] = []
    # 内部結合
    screens = {_s(s.get("id")): s for s in _items(repo.d("screens.yaml"))}
    for sid, sc in screens.items():
        for n in [_s(x) for x in _list(sc.get("next"))]:
            if n and n != sid and n in screens:
                cov = [_s(t.get("id")) for t in its if sid in map(_s, _list(t.get("screens"))) and n in map(_s, _list(t.get("screens")))]
                rows.append({"level": "内部結合", "kind": "画面の遷移", "target": f"{sid}→{n}",
                             "label": f"{_s(sc.get('name')) or sid}→{_s(screens[n].get('name')) or n}", "covered_by": cov})
    fns = {_s(f.get("id")): f for f in _items(repo.d("functions.yaml"))}
    for bp in _processes(repo):
        for a, b in _flow_links(bp):
            cov = [_s(t.get("id")) for t in its if a in map(_s, _list(t.get("fn"))) and b in map(_s, _list(t.get("fn")))]
            rows.append({"level": "内部結合", "kind": "業務フローの機能の受け渡し", "target": f"{_s(bp['id'])}: {a}→{b}",
                         "label": f"{_s((fns.get(a) or {}).get('name')) or a}→{_s((fns.get(b) or {}).get('name')) or b}", "covered_by": cov})
    # 外部結合
    for itf in _items(repo.d("interfaces.yaml")):
        iid = _s(itf.get("id"))
        hit = [t for t in xts if iid in map(_s, _list(t.get("interfaces")))]
        got = {_s(p.get("aspect")) for t in hit for p in _list(t.get("patterns")) if isinstance(p, dict)}
        needs = needs_of(itf)
        rows.append({"level": "外部結合", "kind": "外部 IF", "target": iid, "label": _s(itf.get("name")) or iid, "needs": needs,
                     "covered_by": [_s(t.get("id")) for t in hit], "got": sorted(got), "lack": [a for a in needs if a not in got]})
    # 総合
    for bp in _processes(repo):
        if not _uses_system(bp):
            continue
        pid = _s(bp["id"])
        hit = [t for t in sts if pid in map(_s, _list(t.get("processes")))]
        rows.append({"level": "総合", "kind": "業務フロー", "target": pid, "label": _s(bp.get("name")) or pid,
                     "covered_by": [_s(t.get("id")) for t in hit]})
        for oc in [o for o in _list(bp.get("outcomes")) if isinstance(o, dict) and _s(o.get("id"))]:
            key = f"{pid}#{_s(oc['id'])}"
            cov = [f"{_s(t.get('id'))} {_s(p.get('id'))}".strip() for t in sts for p in _st_patterns(t) if key in map(_s, _list(p.get("outcomes")))]
            rows.append({"level": "総合", "kind": "業務フローの終わり", "target": key,
                         "label": f"{_s(bp.get('name')) or pid}の「{_s(oc.get('result')) or _s(oc['id'])}」", "covered_by": cov})
    for lb in dict.fromkeys(_s(v.get("label")) for v in _viewpoints(repo)):   # 同じ名前の観点（要件ごとに分けた行）は 1 行
        cov = [_s(t.get("id")) for t in sts if lb in map(_s, _list(t.get("viewpoints")))]
        rows.append({"level": "総合", "kind": "総合テストの観点", "target": ST_ROW.format(lb), "label": lb, "covered_by": cov})
    # 外す行
    for lv in LEVELS:
        ex = _exclusions(repo, lv)
        for r in [r for r in rows if r["level"] == lv]:
            r.setdefault("lack", [] if r["covered_by"] else ["シナリオ"])
            reason = ex.get(r["target"])
            r["excluded"] = reason or ""
            for a in list(r["lack"]):
                if ex.get(f"{r['target']}#{a}"):
                    r["lack"].remove(a)
                    r.setdefault("excluded_aspects", {})[a] = ex[f"{r['target']}#{a}"]
            if r["level"] == "外部結合" and not r["covered_by"]:
                r["lack"] = ["シナリオ"]
    return rows


def _st_patterns(t: dict) -> list[dict]:
    pats = [p for p in _list(t.get("patterns")) if isinstance(p, dict)]
    return pats or [t]


def _not_needed(repo, level: str) -> list[dict]:
    doc = repo.d(SOURCE[level])
    return [x for x in _list(doc.get("not_needed") if isinstance(doc, dict) else None) if isinstance(x, dict)]


def _exclusions(repo, level: str) -> dict[str, str]:
    return {_s(x.get("target")): _s(x.get("reason")) for x in _not_needed(repo, level) if _s(x.get("target")) and _s(x.get("reason"))}


# ---------------------------------------------------------------- 検査（spec_check から呼ぶ）
def check(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    """[(level, code, where, msg)]。設計の機能（functions.yaml）がまだ無い案件は見ない。"""
    if not _items(repo.d("functions.yaml")):
        return []
    out: list[tuple[str, str, str, str]] = []
    rows = derive(repo)
    for lv in LEVELS:
        code, where = CODE[lv], repo.dp(SOURCE[lv])
        mine = [r for r in rows if r["level"] == lv]
        for x in _not_needed(repo, lv):
            if _s(x.get("target")) and not _s(x.get("reason")):
                out.append(("warn", code, where, f"not_needed の {_s(x.get('target'))} に外す理由が無い（理由の無い行は外さない）"))
        if not mine:
            continue
        if not repo.design.get(SOURCE[lv]):
            lacks = [r for r in mine if not r["excluded"]]
            if lacks:
                msg = (f"{lv}テストの原本（{SOURCE[lv]}）が無い。設計から{lv}のシナリオが {len(lacks)} 行要る"
                       "（uv run python tools/level_cover.py --gaps で一覧）")
                if not _listed(repo, SOURCE[lv]):   # 一覧に載る前は meta.renders_to を書けない（M2）。載ったら止める
                    out.append(("info", code, where, msg + "。成果物の一覧（documents.yaml の layout）にまだ載っていないので、設計の承認では止めない"))
                else:
                    out.append(("warn", code, where, msg))
            continue
        for r in mine:
            if r["excluded"]:
                out.append(("info", code, where, f"{r['target']} を外した（{r['excluded']}）"))
                continue
            for a, why in (r.get("excluded_aspects") or {}).items():
                out.append(("info", code, where, f"{r['target']}#{a} を外した（{why}）"))
            if "シナリオ" in r["lack"]:
                out.append(("warn", code, where, _lack_msg(r)))
                continue
            for a in r["lack"]:
                out.append(("warn", code, where, (f"外部結合: 外部 IF「{r['label']}」の {r['target']}#{a} を確かめるパターンが無い"
                                                  f"（{EXT_WHY.get(a, '')}。{'・'.join(r['covered_by'])} のパターンの aspect に「{a}」を足す）")))
    out += _check_external(repo)
    out += _check_system(repo)
    out += check_tags(repo)
    return out


def _listed(repo, name: str) -> bool:
    """成果物の一覧の layout に原本が載っているか。一覧が layout を持たない（試しの材料など）ときは載っているとみなす。"""
    if not (getattr(repo, "catalog", None) or {}).get("layout"):
        return True
    return repo.expected_dir("docs/02-design", name) is not None


def _lack_msg(r: dict) -> str:
    lv = r["level"]
    if lv == "内部結合":
        return (f"内部結合: {r['kind']}「{r['label']}」（{r['target']}）を確かめる内部結合テストのシナリオが無い"
                "（integration-tests.yaml に、両方を通るシナリオを足すか、not_needed に理由を書く）")
    if lv == "外部結合":
        return (f"外部結合: 外部 IF「{r['label']}」（{r['target']}）の外部結合のシナリオが無い"
                f"（external-tests.yaml に足す。要る観点: {'・'.join(r.get('needs') or [])}）")
    if r["kind"] == "業務フロー":
        return f"総合: 業務フロー「{r['label']}」（{r['target']}）を通す総合テストのシナリオが無い（system-tests.yaml の processes）"
    if r["kind"] == "業務フローの終わり":
        return f"総合: 業務フロー{r['label']}（{r['target']}）に行き着く総合テストのパターンが無い（パターンの outcomes）"
    return f"総合: 総合テストの観点「{r['label']}」を確かめる総合テストのシナリオが無い（シナリオの viewpoints に観点の名前を書く）"


def _check_external(repo) -> list[tuple[str, str, str, str]]:
    doc = repo.d(SOURCE["外部結合"])
    if not doc:
        return []
    where, out = repo.dp(SOURCE["外部結合"]), []
    ifs = {_s(i.get("id")): i for i in _items(repo.d("interfaces.yaml"))}
    for t in _items(doc):
        tid = _s(t.get("id"))
        for i in [_s(x) for x in _list(t.get("interfaces"))]:
            if i not in ifs:
                out.append(("error", "LV2", where, f"{tid} が通す外部 IF {i} が外部 IF 一覧に無い"))
        pats = [p for p in _list(t.get("patterns")) if isinstance(p, dict)]
        if not pats:
            out.append(("error", "LV2", where, f"{tid} にパターンが無い"))
        for p in pats:
            a = _s(p.get("aspect"))
            if a and a not in EXT_ASPECTS:
                out.append(("error", "LV2", where, f"{tid} のパターン「{_s(p.get('name')) or _s(p.get('id'))}」の観点「{a}」は外部結合の観点に無い"
                                                   f"（{'・'.join(EXT_ASPECTS)}）"))
            pn = _s(p.get("name")) or _s(p.get("id"))
            if not _list(p.get("expected")):
                out.append(("error", "LV2", where, f"{tid} のパターン「{pn}」に期待値が無い"))
            for r in [x for x in _list(p.get("ran")) if isinstance(x, dict)]:
                if _s(r.get("with")) not in RAN_WITH:
                    out.append(("error", "LV2", where, f"{tid} のパターン「{pn}」の回した相手「{_s(r.get('with'))}」は {'・'.join(RAN_WITH)} のどれでもない"))
                if _s(r.get("result")) not in RAN_RESULT:
                    out.append(("error", "LV2", where, f"{tid} のパターン「{pn}」の結果「{_s(r.get('result'))}」は {'・'.join(RAN_RESULT)} のどれでもない"))
            if "mock_only" in p and not _s(p.get("mock_only")):
                out.append(("warn", "LV2", where, f"{tid} のパターン「{pn}」の mock_only（模擬だけで確かめる理由）が空。理由が無ければ本物の相手でまだに数える"))
    rc = run_counts(repo)["外部結合"]
    if rc["本物でまだ"] and (rc["模擬で済んだ"] or rc["本物で済んだ"]):   # 回し始めてから言う（設計の段では数の表だけ）
        out.append(("info", "LV2", where, (f"外部結合: 本物の相手でまだ回していないパターンが {rc['本物でまだ']} 件（うち模擬で済んだ {rc['模擬で済んだ']} 件）。"
                                           "模擬で通っても本物の相手で確かめたことにはならない（tools/level_cover.py --counts）")))
    partners = {_s(x.get("interface")): x for x in _list(doc.get("partners")) if isinstance(x, dict)}
    excluded = _exclusions(repo, "外部結合")
    for iid, itf in ifs.items():
        if iid in excluded:
            continue
        pt = partners.get(iid)
        if not pt or not _s(pt.get("environment")):
            out.append(("warn", "LV2", where, f"外部結合: {iid}（{_s(itf.get('name'))}）の相手と環境（partners の environment・window・schedule）が決まっていない"))
            continue
        env = _s(pt.get("environment"))
        if env not in ENVIRONMENTS:
            out.append(("warn", "LV2", where, f"外部結合: {iid} の環境「{env}」は {'・'.join(ENVIRONMENTS)} のどれでもない"))
        if env == "模擬" and not _s(pt.get("reason")):
            out.append(("warn", "LV2", where, f"外部結合: {iid} を模擬でつなぐ理由（reason）が無い（模擬は相手が環境を出せないときだけ。相手の仕様の写しで作る）"))
    return out


def _check_system(repo) -> list[tuple[str, str, str, str]]:
    doc = repo.d(SOURCE["総合"])
    if not doc:
        return []
    where, out = repo.dp(SOURCE["総合"]), []
    procs = {_s(p["id"]): p for p in _processes(repo)}
    steps = {_s(s.get("id")) for p in procs.values() for s in _list(p.get("flow")) if isinstance(s, dict)}
    outcomes = {f"{pid}#{_s(o.get('id'))}" for pid, p in procs.items() for o in _list(p.get("outcomes")) if isinstance(o, dict)}
    labels = {_s(v.get("label")) for v in _viewpoints(repo)}
    for t in _items(doc):
        tid = _s(t.get("id"))
        for b in [_s(x) for x in _list(t.get("processes"))]:
            if b not in procs:
                out.append(("error", "LV3", where, f"{tid} が通す業務フロー {b} が業務要件に無い"))
        for lb in [_s(x) for x in _list(t.get("viewpoints"))]:
            if labels and lb not in labels:
                out.append(("warn", "LV3", where, f"{tid} の観点「{lb}」が総合テストの観点表（test-plan.yaml の viewpoints の label）に無い"))
        for p in _st_patterns(t):
            pname = _s(p.get("name")) or _s(p.get("id")) or tid
            for o in [_s(x) for x in _list(p.get("outcomes"))]:
                if o not in outcomes:
                    out.append(("error", "LV3", where, f"{tid} の「{pname}」の終わり {o} が業務フローの outcomes に無い"))
            sts = [s for s in _list(p.get("steps")) if isinstance(s, dict)]
            if not sts:
                out.append(("error", "LV3", where, f"{tid} の「{pname}」に手順（steps）が無い"))
            for s in sts:
                f = _s(s.get("flow"))
                if f and f not in steps:
                    out.append(("error", "LV3", where, f"{tid} の「{pname}」の手順が指す業務フローの手順 {f} が無い"))
                if not _list(s.get("expected")):
                    out.append(("warn", "LV3", where, f"{tid} の「{pname}」の手順「{_s(s.get('step'))}」に期待値が無い"))
    return out


def check_tags(repo) -> list[tuple[str, str, str, str]]:
    """LV4 Gherkin の段のタグと、仕様の scenarios の段の食い違い。"""
    if not repo.features:
        return []
    import spec_check
    out: list[tuple[str, str, str, str]] = []
    level_of: dict[str, tuple[str, str]] = {}
    for rel, name, tags, _ in spec_check.parse_features(repo, spec_check.Report()):
        lvs = sorted({TAG_LEVEL[t] for t in tags if t in TAG_LEVEL}, key=LEVELS.index)
        if len(lvs) > 1:
            out.append(("error", "LV4", rel, f"シナリオ「{name}」に段のタグが 2 つある（{'・'.join(TAG[x] for x in lvs)}。1 つにする）"))
        level_of[name] = (lvs[0] if lvs else DEFAULT_LEVEL, rel)
    listed: dict[str, set[str]] = {lv: set() for lv in LEVELS}
    for lv in LEVELS:
        where = repo.dp(SOURCE[lv])
        for t in _items(repo.d(SOURCE[lv])):
            for name in [_s(x) for x in _list(t.get("scenarios"))]:
                listed[lv].add(name)
                if name not in level_of:
                    out.append(("warn", "LV4", where, f"{_s(t.get('id'))} の受け入れのシナリオ「{name}」が specs/features に無い"))
                    continue
                got, rel = level_of[name]
                if got != lv:
                    tag = TAG[got] if got != DEFAULT_LEVEL else "なし（内部結合）"
                    out.append(("error", "LV4", rel, (f"{_s(t.get('id'))}（{lv}）が指すシナリオ「{name}」の段のタグが {tag}"
                                                      f"（{TAG[lv] if lv != DEFAULT_LEVEL else '@外部結合・@総合 を外す'}）")))
    for name, (lv, rel) in level_of.items():
        if lv != DEFAULT_LEVEL and name not in listed[lv]:
            out.append(("warn", "LV4", rel, f"シナリオ「{name}」は {TAG[lv]} なのに、{lv}テストの仕様（{PREFIX[lv]}）のどの scenarios にも無い"))
    return out


def ran_state(p: dict) -> dict:
    """外部結合のパターン 1 つの回した記録。{real, mock, mock_only}。"""
    ran = [x for x in _list(p.get("ran")) if isinstance(x, dict)]
    ok = lambda w: any(_s(x.get("with")) == w and _s(x.get("result")) == "合格" for x in ran)  # noqa: E731
    return {"real": ok("本物"), "mock": ok("模擬"), "mock_only": _s(p.get("mock_only"))}


def run_counts(repo) -> dict:
    """外部結合のパターンを、本物で済んだ・模擬で済んだ（本物でまだ）・模擬だけと決めた・本物でまだ に数える。"""
    pats = [p for t in _items(repo.d(SOURCE["外部結合"])) for p in _list(t.get("patterns")) if isinstance(p, dict)]
    st = [ran_state(p) for p in pats]
    real = sum(1 for x in st if x["real"])
    only = sum(1 for x in st if not x["real"] and x["mock_only"])
    return {"外部結合": {"パターン": len(pats), "本物で済んだ": real, "模擬だけと決めた": only,
                     "模擬で済んだ": sum(1 for x in st if x["mock"] and not x["real"] and not x["mock_only"]),
                     "本物でまだ": len(pats) - real - only}}


# ---------------------------------------------------------------- 人が読む表
def run_table(repo) -> str:
    c = run_counts(repo)["外部結合"]
    return "\n".join(["| 外部結合のパターン | 本物で済んだ | 模擬で済んだ（本物でまだ） | 模擬だけと決めた | 本物でまだ |", "|---|---|---|---|---|",
                      f"| {c['パターン']} | {c['本物で済んだ']} | {c['模擬で済んだ']} | {c['模擬だけと決めた']} | {c['本物でまだ']} |"])


def counts(rows: list[dict]) -> str:
    lines = ["| 段 | 要る行 | 足りない | 外した |", "|---|---|---|---|"]
    for lv in LEVELS:
        mine = [r for r in rows if r["level"] == lv]
        lack = [r for r in mine if r["lack"] and not r["excluded"]]
        lines.append(f"| {lv} | {len(mine)} | {len(lack)} | {sum(1 for r in mine if r['excluded'])} |")
    return "\n".join(lines)


def markdown(rows: list[dict], gaps_only: bool = False) -> str:
    lines = ["| 段 | 区分 | 対象 | ID | 確かめるシナリオ | 足りないもの |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r["excluded"]:
            lack = f"外した（{r['excluded']}）"
        elif "シナリオ" in r["lack"]:
            lack = "シナリオが無い"
        else:
            lack = "・".join(f"観点「{a}」" for a in r["lack"]) or "なし"
        if gaps_only and lack == "なし" or gaps_only and r["excluded"]:
            continue
        lines.append(f"| {r['level']} | {r['kind']} | {r['label']} | {r['target']} | {'・'.join(r['covered_by']) or '—'} | {lack} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import spec_check as SC
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--gaps", action="store_true", help="足りない行だけ出す")
    ap.add_argument("--counts", action="store_true", help="段ごとの数だけ出す")
    ap.add_argument("--check", action="store_true", help="LV1〜LV4 の検査だけ出す")
    ap.add_argument("--release", choices=["spec"])
    a = ap.parse_args(argv)
    repo = SC.Repo(pathlib.Path(a.root), SC.Report())
    if a.check:
        import check_levels
        res = check_levels.grade_results(check(repo, a.release), a.release, repo.root)
        for lv, c, w, m in res:
            print(f"{ {'error': 'エラー', 'warn': '警告', 'info': '情報'}[lv]} {c} {w}: {m}")
        print(f"level_cover: エラー {sum(1 for r in res if r[0] == 'error')} 件 / 警告 {sum(1 for r in res if r[0] == 'warn')} 件")
        return 1 if any(r[0] == "error" for r in res) else 0
    rows = derive(repo)
    print(counts(rows) + "\n\n" + run_table(repo) if a.counts else markdown(rows, a.gaps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
