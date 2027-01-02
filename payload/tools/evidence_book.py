"""evidence_book — テストのエビデンスの Excel（結合テスト成績書 DOC-T06・単体テスト成績書 DOC-T07。backlog 350）。

決め: エビデンスは Excel にし、テスト仕様書と同じ粒度で画面の画像を残す。シナリオ No. と手順の番号を明示し、人が見て対応が分かる形にする。

テストの実行の記録と画面の画像から、テスト仕様書の 1 件ごとに「何を・どの版で・いつ・誰が（何が）・どう確かめ・結果はどうだったか」を
画面の画像つきで追える Excel を作る。手で貼らない（貼っただけで何の確認か分からない・版が分からない・画像が表にかぶる、をなくす）。

結び方（撮り方の約束。.claude/skills/build-loop/references/evidence.md）:
- テストの段ごとの仕様書の元（内部結合 DOC-T03 は integration-tests.yaml・外部結合 DOC-T08 は external-tests.yaml）のキーで 1 対 1 に結ぶ。
  シナリオ = items[].id（IT-01・XT-01。仕様書のシナリオ No.1）、パターン = patterns[].id（P1）、手順 = steps の順番（1 始まり）、期待値 = expected の順番
- 実行の記録は out/evidence/<回>/ に置く（out/ は Git に入れない）。run.json（回の頭: spec_tag・commit・executor・env・started・finished）と
  results.jsonl（1 行 1 件。kind が step（操作の後）か expect（期待値の確かめ: actual・result=OK|NG））と画像
- 操作・期待値の文は仕様の YAML から引く（記録に書かない。書くなら仕様と同じ文）
- 判定: 期待値が全部 OK なら OK、1 つでも NG なら NG、pending（問合せの回答待ち）のパターンは保留、記録が無いか期待値の確かめが足りなければ未実施
- 同じパターンを何回か実施したら、新しい回（run.json の started）の判定を使い、回の数と前の回の判定を残す

ログと DB（決め: 要る所のログと DB の記録も、手でなく道具が取る）: E2E は tools/evidence_capture.py の
Recorder で手順を包み、画面・api のログ（要求の ID で絞る）・DB の前後（SELECT。個人の情報らしい列は伏せる）を道具が取って記録の行に結ぶ。
どの手順で何を取るかは原本のパターンの evidence の欄（無ければ機能の CRUD で作る・直す表）。成績書には変わった行だけを前後の表で出す。

単体テスト（画面が無い）: pytest の --junitxml（out/evidence/unit/junit.xml）と specs/unit/ の UT を、テストの名前の UT 番号（test_ut_001_…）で結ぶ。

使い方:
  uv run python tools/evidence_book.py check [--feature specs/features/sales/order.feature] [--strict]   # 誤りがあれば終了コード 1
  uv run python tools/evidence_book.py it   [--out out/evidence/成績書]    # 結合テスト成績書（シナリオ 1 件 1 ファイル + 一覧）
  uv run python tools/evidence_book.py unit [--out out/evidence/成績書]    # 単体テスト成績書（1 ファイル。機能ごとに 1 シート）
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import functools
import io
import json
import pathlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

import source_yaml as yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import design_books as DB  # noqa: E402
import id_shapes  # noqa: E402
import evidence_capture as EC  # noqa: E402
import revisions as REV  # noqa: E402
import doc_layout as DL  # noqa: E402
import doc_style as ST  # noqa: E402
import deliverable_paths as DP  # noqa: E402
import level_cover as LC  # noqa: E402

TESTS = "docs/02-design/06-tests"
SPEC = f"{TESTS}/{LC.SOURCE[LC.DEFAULT_LEVEL]}"   # 内部結合テストの原本
IT_LEVELS = tuple(lv for lv in LC.LEVELS if lv.endswith("結合"))   # 結合テスト成績書が持つ段（段と原本のファイルは level_cover が持つ。総合の成績書はまだ無い）
FUNCS = "docs/02-design/01-functions/functions.yaml"
EVIDENCE = "out/evidence"
UNIT_DIR = "unit"   # 単体テストの回の置き場所（EVIDENCE の下）
OUT = DP.EVIDENCE_BOOKS   # 成績書の出し先の根。この下をテストの段のフォルダで分ける（#106。直下には出さない）
VERDICTS = ("OK", "NG", "保留", "未実施")
RUN_KEYS = EC.RUN_KEYS
RUN_ALL_KEYS = RUN_KEYS + ("feature", "env", "finished", "reviewer", "reviewed_on", "review_no", "with")   # これ以外は書き間違いとして注意に出す
REC_KEYS = ("kind", "it", "pattern", "no", "at", "image", "log", "db", "error", "capture_error", "aborted", "skipped", "scenario",
            "sha256", "spec_sha", "run_sha", "action", "expected", "actual", "result", "defect", "_line", "screen", "screen_sha", "guide", "test_words")
_SID = id_shapes.of(*(LC.PREFIX[lv] for lv in IT_LEVELS))   # シナリオの番号（IT-NN・XT-NN）
IMG_RE = re.compile(rf"^({_SID})_P(\d+)_(S|E)(\d+)(?:_.*)?\.(png|jpe?g)$", re.I)
LOG_RE = re.compile(rf"^({_SID})_P(\d+)_(S|E)(\d+)(?:_.*)?\.log$", re.I)
DBJ_RE = re.compile(rf"^({_SID})_P(\d+)_(S|E)(\d+)(?:_.*)?\.db\.json$", re.I)
CRUD = "docs/02-design/04-data/crud.yaml"
LOG_SHOW = 30     # 成績書に載せるログの行の上限（全文はファイル）
DB_SHOW = 30      # 成績書に載せる、DB の変わった行の上限（全部はファイル。200 行 × 40 列で 1 冊が約 8,900 行になった）
UT_RE = re.compile(id_shapes.TEST_NAME_UT, re.I)   # spec_check の U3 と同じ形（単語の頭の UT だけ。桁は切らない。レビューの指摘 13）
WRAP = 1.3   # 折り返しの幅（字の数）= 列の幅 × これ。列の幅 1 は実際に約 10 px、半角の字は約 6.7 px（下の COL_PX の実測）
IMG_KEEP_W = 1600   # 画像の画素はこの幅まで落とさずに持つ（Excel で拡大して読める）。超えるときだけ縮める
ROW_PT = 15.0     # 画像を置く行の高さ（pt）。行の高さを固定して、画像の下端を行で数える
ROW_SLACK = 1.1   # 本物の Excel の PDF で図が行より約 8% 大きく刷られる分の余り（backlog 347 の doc_layout.PIC_ROW_SLACK と同じ）
IMG_MIN = 0.9   # 画像 2 枚を 1 頁に並べるために縮めてよい限り
# 列の幅 1 の実際の画素。本文の字体（BIZ UDPゴシック 10pt）では 1 字が約 10 px で、doc_layout の UNIT_PT（7 px）より広い。
# 実測 2026-12-24: 本物の Excel 16.0 と LibreOffice の PDF で、列の幅 131 の表が 1 頁の幅に収まったとき、7 px で決めた画像は表の 0.69 倍に刷られた
COL_PX, COL_PAD_PX = 10.0, 1.6   # PAT_COLS の表の幅は 618 px（463pt。2026-12-26 に本物の Excel 16.0 と LibreOffice の PDF の線の端で測った）
PRINT_SCALE = 0.996   # 幅 61 の縦のシートの縮み（本物の Excel 16.0 で 10pt が 9.96pt）。画像が表の右端をはみ出すと 0.912 になる
DOCS = {
    "DOC-T06": {"name": "結合テスト成績書",
                "purpose": "結合テスト仕様書のシナリオとパターンごとに、どの版を、いつ、どの手順で確かめ、期待値に対して実際がどうだったかを、"
                           "画面の画像つきで残すための記録である。",
                "summary": "結合テストのシナリオごとの実施の結果。パターンごとの判定（OK・NG・保留・未実施）、仕様書と同じ手順と期待値、実際の結果、操作の後の画面",
                "readers": [{"who": "発注元の情報システムの担当", "why": "結合テストのシナリオが仕様書のとおりに確かめられたかを、画面で確かめる"},
                            {"who": "開発側の PM とテストの担当", "why": "NG と未実施のパターンを洗い出し、直しと再テストを決める"}]},
    "DOC-T07": {"name": "単体テスト成績書",
                "purpose": "単体テスト仕様書のケースごとに、どの版で実行し、合否がどうだったか、不合格の内容は何かを残すための記録である。",
                "summary": "単体テストのケースごとの実行の結果。機能ごとの件数（OK・NG・未実施）、ケースの技法・観点・期待値、不合格の内容の抜き",
                "readers": [{"who": "開発側の PM と開発の担当", "why": "不合格と未実施のケースを洗い出し、直しと再実行を決める"},
                            {"who": "設計のレビューをする人", "why": "仕様書のケースが全部実行されたかを確かめる"}]},
}


# ---------------------------------------------------------------- 読み込み
def source_of(level: str) -> str:
    """その段の原本のパス（段と原本のファイルの対は level_cover が持つ）。"""
    return f"{TESTS}/{LC.SOURCE[level]}"


def _yaml(p: pathlib.Path):
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


def _sources(root: pathlib.Path) -> dict[str, object]:
    """結合テストの段の原本（内部結合・外部結合）の中身。{段: 読んだ中身（ファイルが無ければ None）}。"""
    return {lv: _yaml(root / source_of(lv)) for lv in IT_LEVELS}


def level_items(root: pathlib.Path, level: str | None = None) -> list[tuple[str, int, object]]:
    """シナリオ（原本の items のまま）を [(原本の段, 原本の中の順, シナリオ)] で。段を渡さなければ全部の段（検査と撮る物の計画）。
    段を決めるのは level_cover.scenario_levels だけ。id の無い・dict でないシナリオは段を決められないので、書いてある原本の段に残す。"""
    docs = _sources(root)
    rows = []
    for lv, doc in docs.items():
        raw = doc.get("items") if isinstance(doc, dict) else None
        rows += [(lv, n, it) for n, it in enumerate(raw if isinstance(raw, list) else [], 1)]
    if level is None:
        return rows
    mine = {id(x) for x in level_split(root, docs).get(level) or []}
    return [(lv, n, it) for lv, n, it in rows if (id(it) in mine if isinstance(it, dict) else lv == level)]


def level_split(root: pathlib.Path, docs: dict | None = None) -> dict:
    """level_cover.scenario_levels の返り値（段ごとのシナリオ・外部結合に数えた前の版のシナリオ moved・誤り errors）。ここだけが呼ぶ。"""
    docs = docs if docs is not None else _sources(root)
    return LC.scenario_levels(*(docs[lv] for lv in IT_LEVELS))


def load_spec(root: pathlib.Path, level: str | None = None) -> list[dict]:
    """結合テストのシナリオ（level の段のもの。渡さなければ全部の段）。無ければ空。形の誤ったシナリオとパターンも捨てない（入口より前で消すと、
    検査にも成績書にも出なくなる。H2）。id の無いもの・dict でないものは「番号の無いシナリオ N」「番号の無いパターン M」の仮の番号で残し、
    元の形の誤りを _ で始まるキーに残す（spec_problems が誤りにし、成績書は未実施で出す）。_src は書いてある原本の段。"""
    out = []
    for src, n, it in level_items(root, level):
        it = dict(it) if isinstance(it, dict) else {"_not_dict": type(it).__name__}
        it["_pos"], it["_src"] = n, src
        if not str(it.get("id") or "").strip():
            it["_no_id"] = True
            it["id"] = f"番号の無いシナリオ {n}"
        pats = it.get("patterns")
        if pats is not None and not isinstance(pats, list):
            it["_bad_patterns"] = type(pats).__name__
            pats = []
        fixed = []
        for m, pt in enumerate(pats or [], 1):
            pt = dict(pt) if isinstance(pt, dict) else {"_not_dict": type(pt).__name__}
            pt["_pos"] = m
            if not str(pt.get("id") or "").strip():
                pt["_no_id"] = True
                pt["id"] = f"番号の無いパターン {m}"
            fixed.append(pt)
        if not fixed:   # パターンの無い・読めないシナリオも 1 行で残す（判定の数から黙って消さない）
            it["_no_patterns"] = not (it.get("_not_dict") or it.get("_bad_patterns"))
            fixed = [{"id": "—", "name": "（形の誤りで読めないシナリオ）", "_placeholder": True}]
        _mark_dups(fixed)
        it["patterns"] = fixed
        out.append(it)
    _mark_dups(out)
    return out


def _mark_dups(rows: list[dict]) -> None:
    """id の重なり（J1）。重なった全部に _dup（元の id と本数）を付け、2 つ目からは id を「P1（2 つ目）」にして、どれも判定の行に残す。"""
    seen: dict[str, int] = {}
    for r in rows:
        if not r.get("_placeholder"):
            seen[str(r["id"])] = seen.get(str(r["id"]), 0) + 1
    k: dict[str, int] = {}
    for r in rows:
        i = str(r["id"])
        if seen.get(i, 0) > 1:
            k[i] = k.get(i, 0) + 1
            r["_dup"] = (i, seen[i])
            if k[i] > 1:
                r["id"] = f"{i}（{k[i]} つ目）"


def fn_names(root: pathlib.Path) -> dict[str, str]:
    y = _yaml(root / FUNCS) or {}
    return {str(f["id"]): str(f.get("name") or "") for f in y.get("items") or [] if isinstance(f, dict) and f.get("id")}


NO_RECORD = "記録が無い"
REASONS = "docs/00-project/test-results.yaml"   # 未実施の理由（not_run: [{id: IT-18 P3, reason: …}]）。人が書く
REASON_KEYS = ("id", "reason")


def not_run(root: pathlib.Path, known: set[str]) -> tuple[dict[str, str], list[str]]:
    """未実施の理由 {「IT-18 P3」: 理由} と、欄の誤り。判定には使わない（備考に出すだけ）。欄が無ければ、どちらも空。"""
    try:
        y = _yaml(root / REASONS)
    except (OSError, ValueError, yaml.YAMLError) as e:
        return {}, [f"読めないので、未実施の理由を出せない（{type(e).__name__}）"]
    rows = y.get("not_run") if isinstance(y, dict) else None
    out: dict[str, str] = {}
    bad = [] if rows is None or isinstance(rows, list) else ["not_run が一覧でない"]
    for n, r in enumerate(rows if isinstance(rows, list) else [], 1):
        odd = sorted(map(str, set(r) - set(REASON_KEYS))) if isinstance(r, dict) else []
        if odd or not isinstance(r, dict):
            bad.append(f"not_run の {n} 行目は {{id, reason}} で書く" + (f"（知らないキー {'・'.join(odd)}）" if odd else ""))
            continue
        k, why = str(r.get("id") or ""), str(r.get("reason") or "").strip()
        if k not in known:
            bad.append(f"not_run の {n} 行目の {k or '（id が無い）'} は結合テスト仕様に無いパターン")
        elif not why:
            bad.append(f"not_run の {k} は理由が空")
        elif k in out:
            bad.append(f"not_run に {k} の行が 2 つある")
        else:
            out[k] = why
    return out, bad


def _undone(r: dict) -> bool:
    """未実施か、記録が足りない保留か（理由を書ける物）。"""
    return r["verdict"] == "未実施" or r["verdict"] == "保留" and ("記録が無い" in r["note"])


def load_runs(evdir: pathlib.Path) -> list[dict]:
    """out/evidence/ の下の回（run.json か results.jsonl のあるフォルダ。単体テストの回と成績書は除く）。始めの時刻の順。
    時刻の読めない回は最後（いちばん新しい側）に置き、前の回の合格で隠れないようにする。
    problems は回の頭と記録の誤り（備考に出す理由, 文）、clouded は「記録の全部は読めない」理由（始めてすぐ落ちた・行が壊れた。どのパターンの記録が欠けたか分からない）。"""
    runs = []
    if not evdir.is_dir():
        return runs
    for d in sorted(p for p in evdir.iterdir() if p.is_dir()):
        rj, rs = d / "run.json", d / "results.jsonl"
        if not (rj.exists() or rs.exists()) or (not rs.exists() and (d.name == UNIT_DIR or (d / "junit.xml").exists())):
            continue
        meta, problems, recs, clouded = {}, [], [], ""
        try:
            meta = json.loads(rj.read_text(encoding="utf-8", errors="replace")) if rj.exists() else {}
            if not isinstance(meta, dict):
                meta = {}
                problems.append(("回の頭を読めない", "run.json の中身が {…} の形でない"))
        except json.JSONDecodeError as e:
            problems.append(("回の頭を読めない", f"run.json を読めない（{e}）"))
        for i, line in enumerate(rs.read_text(encoding="utf-8", errors="replace").splitlines() if rs.exists() else [], 1):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                if not isinstance(r, dict):
                    raise ValueError("{…} の形でない")
            except ValueError as e:   # JSONDecodeError も ValueError
                problems.append(("読めない記録がある", f"results.jsonl の {i} 行目を読めない（{e}）"))
                clouded = "読めない記録がある"
                continue
            clean = EC.scrub(r)
            clean |= {k: EC.no_paths(clean[k]) for k in ("error", "capture_error", "aborted", "skipped") if isinstance(clean.get(k), str)}
            recs.append({**clean, "_line": i, "_leak": EC.leaks(r)})   # 読んだ所で伏せる（判定・check・成績書は、伏せた値しか持たない）
        if EC.leaks(meta):
            problems.append(("伏せていない値がある", "run.json に伏せていない値がある（メール・電話・認証の情報らしい形。evidence_capture で取り直す）"))
            meta = EC.scrub(meta)
        if not recs and not clouded:
            clouded = "記録が 1 件も無い"
            problems.append((NO_RECORD, "記録が 1 件も無い（始めてすぐ落ちた回。取り直す）"))
        runs.append({"dir": d, "name": d.name, "meta": meta, "at": EC.started_at(meta), "records": recs, "problems": problems, "clouded": clouded})
    runs.sort(key=lambda r: (r["at"] is None, r["at"].timestamp() if r["at"] else 0.0, r["name"]))
    return runs


def feature_scenarios(path: pathlib.Path) -> set[str]:
    """feature のシナリオの名前（シナリオ・シナリオアウトライン・Scenario）。"""
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(?:シナリオアウトライン|シナリオテンプレート|シナリオ|Scenario Outline|Scenario Template|Scenario|Example)\s*[:：]\s*(.+?)\s*$", line)
        if m:
            names.add(m.group(1))
    return names


# ---------------------------------------------------------------- 判定
def _pat_index(spec: list[dict]) -> dict[tuple[str, str], tuple[dict, dict]]:
    return {(str(it["id"]), str(p["id"])): (it, p) for it in spec for p in it.get("patterns") or [] if isinstance(p, dict) and p.get("id")}


def _as_list(v) -> list:
    return v if isinstance(v, list) else ([] if v in (None, "") else [v])


def results(root: pathlib.Path, spec: list[dict], runs: list[dict], found: list[dict] | None = None) -> dict[tuple[str, str], dict]:
    """パターンごとの判定。{(IT, P): {verdict, note, run, steps, expects, runs, previous}}。check も成績書もここを通る。
    OK は、今の仕様の文・同じ版・同じ回の、検査（inspect）を通った記録がそろったときだけ。1 つでも欠けたら未実施とし、理由を備考に出す。"""
    idx = _pat_index(spec)
    probs = spec_problems(spec, EC.entities(root))   # 成績書も check と同じ入口を通る（check を回さなくても誤りの原本で OK にしない）
    bad: dict[tuple[int, tuple[str, str]], list[str]] = {}
    per = _by_pattern(idx, runs)
    for f in inspect(root, spec, runs) if found is None else found:
        if f["level"] == "error" and f["why"]:
            for k in per if f["key"] is None else [f["key"]]:   # 回の頭の誤りは、その回に記録のあるパターンの全部に効く
                if f["why"] not in bad.setdefault((f["run"], k), []):
                    bad[(f["run"], k)].append(f["why"])
    out = {}
    outer, ran, tz = EC.external_ids(root), ran_states(root), zone(root)[0]
    for k, (it, p) in idx.items():
        hist = used_runs(per.get(k, []), runs, k[0] in outer)
        pr = [m for m, _ in probs.get(k, [])]
        if not hist:
            out[k] = {"verdict": "未実施", "note": "実施の記録が無い" + (f"。仕様の書き方が誤り（{'。'.join(pr)}）" if pr else ""), "run": None, "dir": None, "steps": {}, "expects": {},
                      "runs": 0, "previous": "", "defects": []}
            continue
        judged = [_verdict(p, recs, runs[n]["dir"], pr, bad.get((n, k))) for n, recs in hist]
        at = _newest([(runs[n], recs) for n, recs in hist])
        n, recs = hist[at]
        v, note = _doubt(judged, at, hist, runs)
        if k[0] in outer:
            v, note = _outer_verdict(v, note, str(runs[n]["meta"].get("with") or ""), ran.get(" ".join(k), "未実施"))
        out[k] = {"verdict": v, "note": note, "run": runs[n]["meta"], "dir": runs[n]["dir"],
                  "steps": _by_no(recs, "step"), "expects": _by_no(recs, "expect"),
                  "runs": len(per[k]), "previous": judged[at - 1][0] if at > 0 else "", "tz": tz,
                  "defects": sorted({str(r["defect"]) for r in recs if r.get("defect")})}   # 記録の任意のキー defect（不具合の管理の番号）
    for k, why in not_run(root, {" ".join(k) for k in idx})[0].items():
        r = out[tuple(k.split(" ", 1))]
        if _undone(r):
            r["note"] = "。".join(x for x in (r["note"], f"理由: {why}") if x)
    return out


class _Docs:
    """level_cover の数え方に渡す、テストの原本の読み口（spec_check.Repo の d と同じ呼び方）。"""
    def __init__(self, root: pathlib.Path):
        self.root = root

    def d(self, name: str) -> dict:
        y = _yaml(self.root / TESTS / name)
        return y if isinstance(y, dict) else {}


def ran_states(root: pathlib.Path) -> dict[str, str]:
    """外部結合のパターン（「XT-01 P1」）→ 原本の回した記録 ran の状態（済み・不合格・記録の不足・未実施）。数え方は level_cover.run_states だけが持つ。"""
    return {k: st for st, keys in LC.run_states(_Docs(root)).items() for k in keys}


def used_runs(hist: list, runs: list[dict], outer: bool) -> list:
    """判定に使ってよい回。外部結合で本物の相手と回した回があれば、相手の模擬で回した回は見ない（後から模擬で回しても、本物の結果は変わらない）。"""
    real = [h for h in hist if runs[h[0]]["meta"].get("with") != EC.MOCK] if outer else hist
    return real or hist


def _outer_verdict(v: str, note: str, who: str, ran: str) -> tuple[str, str]:
    """外部結合の判定。本物の相手で回し、原本の回した記録も済みの物だけを OK にする（仕様書の未実施の数と、成績書の数をそろえる）。"""
    if who == EC.MOCK and v in ("OK", "NG"):
        return "未実施", "。".join(x for x in (f"相手の模擬で回した記録だけがある（模擬では {v}）。本物の相手とは未実施", note) if x)
    if v == "OK" and ran != "済み":
        return "未実施", f"外部結合テスト仕様書に書いた、本物の相手と回した記録が「{ran}」（相手と回した日と結果、相手の環境を仕様書に書く）"
    return v, note


def _by_pattern(idx: dict, runs: list[dict]) -> dict[tuple[str, str], list[tuple[int, list[dict]]]]:
    """仕様のパターン → [(回の順番, その回の記録)]。"""
    per: dict[tuple[str, str], list[tuple[int, list[dict]]]] = {}
    for n, run in enumerate(runs):
        by: dict[tuple[str, str], list[dict]] = {}
        for r in run["records"]:
            k = (str(r.get("it")), str(r.get("pattern")))
            if k in idx:
                by.setdefault(k, []).append(r)
        for k, recs in by.items():
            per.setdefault(k, []).append((n, recs))
    return per


def _by_no(recs: list[dict], kind: str) -> dict[int, dict]:
    """番号 → 成績書に出す記録。同じ番号が 2 つ以上あれば、悪い方（NG・止まった手順）を残す。同じなら後の方。"""
    worse = lambda r: str(r.get("result")) == "NG" or bool(r.get("error"))   # noqa: E731
    out: dict[int, dict] = {}
    for r in recs:
        if r.get("kind") == kind and _int(r.get("no")) and not (r["no"] in out and worse(out[r["no"]]) and not worse(r)):
            out[r["no"]] = r
    return out


def _doubt(judged: list[tuple[str, str]], at: int, hist: list, runs: list[dict]) -> tuple[str, str]:
    """選んだ回の OK を、ほかの回が疑わせないか。後の回が途中で落ちている・開始時刻が同じ回で判定が違うなら、OK にしない。"""
    v, note = judged[at]
    if v != "OK":
        return v, note
    run = runs[hist[at][0]]
    tied = {judged[i][0] for i, (n, _) in enumerate(hist) if i != at and runs[n]["at"] == run["at"]} - {"OK"}
    if tied:
        return ("NG" if "NG" in tied else "未実施"), "開始時刻が同じ回で判定が違う（後先が決まらないので悪い方を採る）"
    for c in runs:
        later = c["at"] is None or run["at"] is None or c["at"] >= run["at"]
        if c["clouded"] and _same_feature(c, run) and later:
            return "未実施", f"新しい回 {c['name']} に{c['clouded']}（途中で落ちた回の後は、取り直すまで前の回の結果を使わない）"
        if c is not run and _cut_off(c["records"]) and _same_feature(c, run) and later:
            return "未実施", f"新しい回 {c['name']} が途中で切れた（途中で落ちた回の後は、取り直すまで前の回の結果を使わない）"
    return v, note


def _cut_off(recs: list[dict]) -> bool:
    """途中で切れた回か: 手順を始めた行があるのに、その後に終わりの行が無い（プロセスごと落ちた。中断・飛ばし・NG は終わりの行に印が残る）。"""
    open_: set[tuple] = set()
    for r in recs:
        k = (str(r.get("it")), str(r.get("pattern")), str(r.get("no")))
        open_.add(k) if r.get("kind") == "begin" else open_.discard(k) if r.get("kind") == "step" else None
    return bool(open_)


def _same_feature(a: dict, b: dict) -> bool:
    """同じ機能の回か（回の頭の feature。どちらかに書いて無ければ、同じと見る）。"""
    x, y = a["meta"].get("feature"), b["meta"].get("feature")
    return not (x and y) or x == y


def _newest(hist: list) -> int:
    """判定に使う回の位置: 中断（aborted）の無い回のうち、いちばん新しい回。全部が中断なら、いちばん新しい回（未実施になる）。
    中断した回を最新の回として成績書の結果に使わない（最後の見直し F1。Ctrl-C で止めた回が前の合格を消さない）。
    中断の前に NG が出ていた回は使う（NG を前の回の OK で隠さない）。"""
    skip = lambda recs: any(r.get("aborted") for r in recs) and not any(r.get("error") or str(r.get("result")) == "NG" for r in recs)   # noqa: E731
    done = [i for i, (_, recs) in enumerate(hist) if not skip(recs)]   # 飛ばした回（skipped）は判定に使う（G1）
    return done[-1] if done else len(hist) - 1


def _order(k: tuple[str, str]) -> tuple:
    """IT-01 P2 が IT-01 P10 より前に来る並び。"""
    return tuple(int(x) if x.isdigit() else x for part in k for x in re.split(r"(\d+)", part))


JST = dt.timezone(dt.timedelta(hours=9))
LATE_OK = dt.timedelta(minutes=5)   # PC ごとの時計のずれ。これより先の時刻は「未来」


def _clock() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def zone(root: pathlib.Path) -> tuple[dt.tzinfo, str]:
    """成績書に出す時刻の時間帯（project.yaml の project.timezone。無ければ日本時間）と、読めないときの誤りの文。"""
    y = _yaml(root / "project.yaml") if (root / "project.yaml").is_file() else {}
    name = (y.get("project") or {}).get("timezone") if isinstance(y, dict) and isinstance(y.get("project"), dict) else None
    if name in (None, "", "Asia/Tokyo"):
        return JST, ""
    import zoneinfo
    try:
        return zoneinfo.ZoneInfo(str(name)), ""
    except (ValueError, OSError, zoneinfo.ZoneInfoNotFoundError):
        return JST, f"project.timezone（{name}）が時間帯の名前でない（Asia/Tokyo のように書く。成績書の時刻は日本時間で出す）"


def _time_problem(v, run: dict, now: dt.datetime) -> str:
    """記録の時刻の誤り（時差が無い・読めない・回の始まりから終わりの外・未来）。無ければ空。"""
    t = EC.started_at({"started": v})
    if t is None:
        return "時差の付いた ISO 8601 でない（例 2028-02-15T10:00:00+09:00）"
    if t > now + LATE_OK:
        return "未来の時刻"
    if run["at"] and t < run["at"]:
        return f"回の始まり（{run['meta'].get('started')}）より前"
    end = EC.started_at({"started": run["meta"].get("finished")})
    return f"回の終わり（{run['meta']['finished']}）より後" if end and t >= end + dt.timedelta(seconds=1) else ""   # 終わりは秒で書くので、その秒の中は入れる


def when(v, tz: dt.tzinfo = JST) -> str:
    """ISO 8601 の時刻を、案件の時間帯で人が読む形に（2028-02-15T01:05:00+00:00 → 2028-02-15 10:05:00）。"""
    t = EC.started_at({"started": v})
    if t is not None:
        return f"{t.astimezone(tz):%Y-%m-%d %H:%M:%S}"
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)", str(v or ""))
    return f"{m.group(1)} {m.group(2)}" if m else str(v or "")


ISO_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$")


def db_time(v, tz: dt.tzinfo = JST):
    """DB の値が ISO 8601 の日時なら「日付 時刻」（秒の下は元の桁のまま）。時差が付いていれば案件の時間帯に直す。ほかの値はそのまま。"""
    m = ISO_RE.match(v) if isinstance(v, str) else None
    if m and m.group(4) and (t := EC.started_at({"started": v})):
        return f"{t.astimezone(tz):%Y-%m-%d %H:%M:%S}{m.group(3) or ''}"
    return f"{m.group(1)} {m.group(2)}{m.group(3) or ''}" if m and not m.group(4) else v


def first_at(r: dict) -> str:
    """パターンの記録のうち、いちばん早い時刻（実施日時）。"""
    ats = sorted(when(x.get("at"), r.get("tz") or JST) for x in list(r["steps"].values()) + list(r["expects"].values()) if x.get("at"))
    return ats[0] if ats else ""


def capture_plan(root: pathlib.Path, spec: list[dict] | None = None) -> dict[tuple[str, str], dict[int, dict]]:
    """パターンの手順ごとに取る物 {(IT, P): {手順の番号: {db: [{table, where}], log}}}。
    原本のパターンに evidence の欄（[{step, db: [{table, where}], log}]）があれば、書いた手順だけを取る（表ごとに条件 where が要る）。
    無ければ、シナリオの機能（fn）が CRUD で作る・直す・消す（C・U・D）表を、全部の手順の前後で取り、ログも取る。
    このときは条件が無いので、表全体でなく主キーの新しい順に NEWEST 行だけを取る（レビューの指摘 3）。"""
    spec = load_spec(root) if spec is None else spec
    ent = EC.entities(root)
    by_name = {v["name"]: t for t, v in ent.items()}
    crud = (_yaml(root / CRUD) or {}).get("items") if (root / CRUD).exists() else []
    out: dict[tuple[str, str], dict[int, dict]] = {}
    for it in spec:
        fns = [str(f) for f in _as_list(it.get("fn"))]
        tables: list[str] = []
        for f in fns:
            for c in crud or []:
                if isinstance(c, dict) and str(c.get("fn")) == f and set(str(c.get("ops") or "")) & set("CUD"):
                    t = by_name.get(str(c.get("entity")))
                    if t and t not in tables:
                        tables.append(t)
        for p in it.get("patterns") or []:
            if not isinstance(p, dict) or not p.get("id"):
                continue
            n = len(_as_list(p.get("steps")))
            ev = p.get("evidence")
            if isinstance(ev, list):
                plan = {i: {"db": [], "log": False} for i in range(1, n + 1)}
                for e in ev:
                    if isinstance(e, dict) and _int(e.get("step")):
                        plan[int(e["step"])] = {"db": [{"table": str(d.get("table") or ""), "where": str(d.get("where") or "")}
                                                       for d in _as_list(e.get("db")) if isinstance(d, dict)],
                                                "log": bool(e.get("log"))}
            else:
                # 条件が分からないので表全体は取らない。主キーの新しい順に NEWEST 行だけ（作った行は見える。古い行の変化は見えないと check が知らせる）
                plan = {i: {"db": [{"table": t, "where": "", "newest": EC.NEWEST} for t in tables], "log": True} for i in range(1, n + 1)}
            out[(str(it["id"]), str(p["id"]))] = plan
    return out


# 結合テストの原本の段ごとに、知っているキーの一覧（schemas.md の integration-tests.yaml の形と、試しの案件の原本で使うキーから作った）。
# これに無いキーは、段を問わず全部誤りにする（書き間違いが黙って「求めない」側に倒れないように。最後の確かめ G2）
# links はテストの段の作業（内部結合で通すつなぎ SC-01→SC-02・FN-001→FN-003。level_cover がシナリオとパターンで読む）
ITEM_KEYS = ("id", "name", "kind", "business", "fn", "screens", "apis", "batches", "interfaces", "migration", "scenarios",
             "precondition", "inquiry", "pending", "links", "level", "patterns")   # level は結合テストの段（内部結合・外部結合。#106）
PATTERN_KEYS = ("id", "name", "aspect", "error", "precondition", "steps", "input", "expected", "pending", "decided_by", "links",
                "fn", "screens", "apis", "batches", "interfaces", "evidence", "ran")   # ran は外部結合の回した記録（level_cover が読む）。fn〜interfaces は test_trace がパターンでも読む
# 証跡の判定に使う欄（J2 の決め）。この欄に近い名前の知らないキーは誤り（判定を未実施にする）。ほかの知らないキーは注意にとどめる
JUDGE_ITEM_KEYS = ("id", "patterns", "pending")
JUDGE_PATTERN_KEYS = ("id", "steps", "expected", "pending", "evidence")
EVIDENCE_KEYS = ("step", "db", "log", "screen")
DB_KEYS = ("table", "where")
EVIDENCE_EXAMPLE = ("正しい書き方: evidence: [{step: 2, db: [{table: order_header, where: \"order_no = 'J0000001'\"}], log: true}, "
                    "{step: 3, screen: false}]")


def _unknown(d: dict, known: tuple[str, ...], label: str, judge: tuple[str, ...] | None = None) -> list[str]:
    """段の知らないキーのうち、誤りにするもの。近い名前（大文字小文字の違い・1〜2 字の違い）があれば書き間違いかと出す。
    judge を渡した段では、判定に使う欄（judge）に近い名前だけを誤りにし、ほかは _unknown_warns の注意にする。"""
    return [m for m, err in _unknown_all(d, known, label, judge) if err]


def _unknown_warns(d: dict, known: tuple[str, ...], label: str, judge: tuple[str, ...]) -> list[str]:
    return [m for m, err in _unknown_all(d, known, label, judge) if not err]


def _unknown_all(d: dict, known: tuple[str, ...], label: str, judge: tuple[str, ...] | None) -> list[tuple[str, bool]]:
    out = []
    for k in d:
        if k in known or str(k).startswith("_"):   # _ で始まるのは load_spec が付けた印
            continue
        k = str(k)
        near = [x for x in known if x.lower() == k.lower()] or difflib.get_close_matches(k, known, n=1, cutoff=0.6)
        hint = f"{near[0]} の書き間違いか。" if near else ""
        err = judge is None or bool(near and near[0] in judge)
        tail = "" if err else "。判定には使わない欄なので、判定は変えない"
        out.append((f"{label}の {k} は知らないキー（{hint}書けるのは {'・'.join(known)}）{tail}", err))
    return out


def _evidence_problems(p: dict, n: int, ent: dict | None) -> list[str]:
    """evidence の欄の誤り（形・知らないキー・型・手順の番号・表）。"""
    if "evidence" not in p or p["evidence"] is None:
        return []
    ev = p["evidence"]
    if not isinstance(ev, list):
        return [f"evidence は手順ごとの list で書く（今は {type(ev).__name__}）"]
    out = []
    for e in ev:
        if not isinstance(e, dict):
            out.append(f"evidence の {e} は {{step, db, log, screen}} の形でない")
            continue
        st = e.get("step")
        out += _unknown(e, EVIDENCE_KEYS, f"evidence の手順 {st} ")
        if not _int(st):
            out.append(f"evidence の手順の番号 {st!r} は 1 から始まる整数で書く（引用符で囲まない。手順は {n} 個）")
        elif not 1 <= int(st) <= n:
            out.append(f"evidence の手順 {st} は仕様に無い（手順は {n} 個）")
        for k in ("log", "screen"):
            if k in e and not isinstance(e[k], bool):
                out.append(f"evidence の手順 {st} の {k} は true か false" + ("（false は画面の無い手順の印）" if k == "screen" else ""))
        if "db" in e and not isinstance(e["db"], list):
            out.append(f"evidence の手順 {st} の db は表の list で書く")
        for d in e.get("db") if isinstance(e.get("db"), list) else []:
            if not isinstance(d, dict):
                out.append(f"evidence の手順 {st} の db の {d} は {{table, where}} の形でない")
                continue
            t = str(d.get("table") or "")
            out += _unknown(d, DB_KEYS, f"evidence の手順 {st} の表 {t} ")
            if not EC.IDENT_RE.match(t) or (ent and t not in ent):
                out.append(f"evidence の手順 {st} の表 {t} はエンティティ定義（specs/design/*/entities）に無い")
            elif d.get("where") and EC.BAD_WHERE_RE.search(str(d["where"])):
                out.append(f"evidence の手順 {st} の表 {t} の条件に SELECT 以外の字がある")
            elif not str(d.get("where") or "").strip():
                out.append(f"evidence の手順 {st} の表 {t} に条件（where）が無い（表全体を取ると上限で切れ、変わった行が見えない）")
    return out


def _texts_problem(p: dict, key: str, label: str) -> list[str]:
    v = p.get(key)
    if key in p and v is not None and not (isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)):
        return [f"{label}（{key}）は文の list で書く（1 つずつ文字で。入れ子・{{…}} にしない）"]
    return []


def spec_problems(spec: list[dict], ent: dict | None = None, warns: dict | None = None) -> dict[tuple[str, str], list[tuple[str, str]]]:
    """結合テストの原本を読む入口（check も成績書もここを通る）。{(IT, P): [(誤りの文, 正しい書き方の案内)]}。
    シナリオ・パターン・手順・期待値・evidence・db の表の各段で、知っているキーの一覧に無いキーと、形・型・番号の誤りを拾う。
    シナリオの段の誤りは、そのシナリオの全部のパターンに付ける（パターンが無ければ P は空）。"""
    out: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for i, it in enumerate(spec, 1):
        iid = str(it.get("id"))
        pos = it.get("_pos", i)
        head = f"{pos} 番目のシナリオ（{iid}）" if it.get("_no_id") or it.get("_not_dict") else f"シナリオ {iid} "
        top = []
        if it.get("_not_dict"):
            top.append((f"{pos} 番目のシナリオが {{id, name, patterns, …}} の形でない（今は {it['_not_dict']}）", ""))
        elif it.get("_no_id"):
            top.append((f"{pos} 番目のシナリオに id が無い（{LC.PREFIX.get(it.get('_src'), 'IT')}-NN で書く）", ""))
        if it.get("_bad_patterns"):
            top.append((f"{head}の patterns はパターンの list で書く（今は {it['_bad_patterns']}）", ""))
        if it.get("_no_patterns"):
            top.append((f"{head}にパターンが無い（patterns に 1 つ以上書く）", ""))
        if it.get("_dup"):
            top.append((f"シナリオの id {it['_dup'][0]} が重なる（{it['_dup'][1]} 本。1 本ずつ別の id にする）", ""))
        top += [(m, "") for m in _unknown(it, ITEM_KEYS, head, JUDGE_ITEM_KEYS)]
        if warns is not None:
            for m in _unknown_warns(it, ITEM_KEYS, head, JUDGE_ITEM_KEYS):
                warns.setdefault((iid, ""), []).append(m)
        pats = [p for p in it.get("patterns") or [] if isinstance(p, dict)]
        if top and not pats:
            out[(iid, "")] = top
        for j, p in enumerate(pats, 1):
            n = len(_as_list(p.get("steps")))
            got = list(top)
            if p.get("_placeholder"):
                out[(iid, str(p.get("id")))] = got
                continue
            pp = f"{iid} の {p.get('_pos', j)} 番目のパターン"
            if p.get("_not_dict"):
                got.append((f"{pp}が {{id, name, steps, expected, …}} の形でない（今は {p['_not_dict']}）", ""))
            elif p.get("_no_id"):
                got.append((f"{pp}に id が無い（P1 のように書く）", ""))
            if p.get("_dup"):
                got.append((f"{iid} のパターンの id {p['_dup'][0]} が重なる（{p['_dup'][1]} つ。1 つずつ別の id にする）", ""))
            plabel = f"{pp}（{p.get('id')}）" if not (p.get("_no_id") or p.get("_not_dict")) else pp
            got += [(m, "") for m in _unknown(p, PATTERN_KEYS, f"{plabel} ", JUDGE_PATTERN_KEYS)]
            if warns is not None:
                for m in _unknown_warns(p, PATTERN_KEYS, f"{plabel} ", JUDGE_PATTERN_KEYS):
                    warns.setdefault((iid, str(p.get("id"))), []).append(m)
            got += [(m, "") for m in _texts_problem(p, "steps", "手順") + _texts_problem(p, "expected", "期待値")]
            got += [(m, EVIDENCE_EXAMPLE) for m in _evidence_problems(p, n, ent)]
            if got:
                out[(iid, str(p.get("id")))] = got
    return out


def _plan_errors(root: pathlib.Path, spec: list[dict]) -> list[tuple[str, str, str]]:
    """原本の誤り（入口 spec_problems の全部）と、求める記録が 1 つも無いパターンの注意。"""
    out = []
    warns: dict = {}
    src = {str(it["id"]): source_of(it.get("_src") or LC.DEFAULT_LEVEL) for it in spec}
    for (iid, pid), probs in spec_problems(spec, EC.entities(root), warns).items():
        for m, hint in probs:
            out.append(("error", f"{src[iid]} {iid} {pid}".rstrip(), m + (f"。{hint}" if hint else "")))
    for (iid, pid), ms in warns.items():
        out += [("warn", f"{src[iid]} {iid} {pid}".rstrip(), m) for m in ms]
    for it in spec:
        for p in it.get("patterns") or []:
            if isinstance(p, dict) and _as_list(p.get("steps")) and not any(step_needs(p).values()):
                out.append(("warn", f"{src[str(it['id'])]} {it['id']} {p.get('id')} evidence",
                            f"{it['id']} {p.get('id')} は全部の手順が screen: false で、求める記録が 1 つも無い"
                            "（期待値だけで OK になる。画面の要る手順の印を外すか、log・db を書く）"))
    return out


FILE_RX = {"image": (IMG_RE, "画像"), "log": (LOG_RE, "ログ"), "db": (DBJ_RE, "DB の記録")}


@functools.lru_cache(maxsize=4096)
def _image_opens(path: str, mtime: int, size: int) -> bool:
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.load()
        return True
    except MemoryError:   # 画像が壊れているのではない。「開けない」と記録せずに止める
        raise
    except Exception:   # 0 バイト・途中で切れた・画像でない（PIL は形ごとに違う例外を出す）
        return False


def evidence_file(d: pathlib.Path | None, r: dict, key: str) -> pathlib.Path | None:
    """記録の行が指すファイルのうち、使ってよい物（回のフォルダの中にあり、画像は開ける）。使えなければ None。成績書もここから読む。"""
    f = str(r.get(key) or "")
    if d is None or not f or pathlib.PurePath(f).name != f or not (d / f).is_file():
        return None
    st = (d / f).stat()
    return d / f if key != "image" or _image_opens(str(d / f), st.st_mtime_ns, st.st_size) else None


def _file_errors(run_dir: pathlib.Path, r: dict, it: str, pat: str, kind: str, no: int, ent: dict) -> list[tuple[str, str, str]]:
    """記録の行が指すファイル（画像・ログ・DB）の (重さ, 誤りの文, 備考に出す理由)。有無・名前・中身・伏せ方・控えとの一致。"""
    out = []
    want = (it, int(pat[1:]) if pat[1:].isdigit() else -1, "S" if kind == "step" else "E", no)
    sums = r.get("sha256") if isinstance(r.get("sha256"), dict) else {}
    guide = r.get("guide") if isinstance(r.get("guide"), dict) else {}   # 操作の前の写し（操作マニュアルの印）
    files = [(key, str(r.get(key) or "")) for key in FILE_RX] + [("image", str(guide.get("image") or ""))]
    for key, f in files:
        rx, label = FILE_RX[key]
        if not f:
            continue
        m = rx.match(f)
        if pathlib.PurePath(f).name != f or not m or (m.group(1), int(m.group(2)), m.group(3).upper(), int(m.group(4))) != want:
            out.append(("error", f"{label}の名前 {f} が {it}_P{want[1]:02d}_{want[2]}{no:02d}… の形でない（どの手順の記録か分からない）", f"{label}の名前が手順と合わない"))
        if pathlib.PurePath(f).name != f:   # 回のフォルダの外は読まない
            continue
        path = run_dir / f
        if not path.is_file():
            out.append(("error", f"{label} {f} が無い", f"{label}が無い"))
            continue
        if not sums.get(f):
            out.append(("error", f"{f} の sha256 が記録に無い（撮った後に差し替えていないかを照らせない。evidence_capture で取り直す）", "ファイルの控えが無い"))
        elif EC.sha256(path) != str(sums[f]):
            out.append(("error", f"{f} の sha256 が記録と合わない（撮った後に差し替えたか壊れた。取り直す）", f"{label}が差し替えられたか壊れた"))
        if key == "image" and evidence_file(run_dir, {key: f}, key) is None:
            out.append(("error", f"画像 {f} を開けない（0 バイトか途中で切れた。取り直す）", "画像を開けない"))
        if key == "log":
            text = path.read_text(encoding="utf-8", errors="replace")
            if EC.leaks(text):
                hits = [i for i, ln in enumerate(text.splitlines(), 1) if EC.leaks(ln)]
                out.append(("error", f"ログ {f} の {'・'.join(map(str, hits[:5])) or '全体（行をまたぐ値）'} 行目に、メール・電話・認証の情報らしい値がある（伏せていない。evidence_capture で取り直す）",
                            "ログに伏せていない値がある"))
        if key == "db":
            out += _db_errors(path, ent)
    return out


def _personal(ent: dict, t: dict) -> list[str]:
    """表の、エンティティ定義で personal: true の列。"""
    return (ent.get(str(t.get("table"))) or {}).get("personal") or []


def _db_shape(data) -> str:
    """DB の記録の形の誤り（無ければ空）。"""
    if not isinstance(data, dict) or not isinstance(data.get("tables"), list):
        return "tables の一覧が無い"
    for t in data["tables"]:
        if not isinstance(t, dict) or not all(isinstance(t.get(k), list) and all(isinstance(x, dict) for x in t[k]) for k in ("before", "after")):
            return "表の前（before）と後（after）のどちらかが無いか、行の一覧でない"
    return ""


def _db_errors(path: pathlib.Path, ent: dict) -> list[tuple[str, str, str]]:
    f, out = path.name, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        shape = _db_shape(data)
    except ValueError as e:
        shape = str(e)
    if shape:
        return [("error", f"DB の記録 {f} を読めない（{shape}）", "DB の記録を読めない")]
    for t in data["tables"]:
        if t.get("newest"):
            out.append(("warn", f"DB の記録 {f} の表 {t.get('table')} は条件が無いので新しい {t['newest']} 行だけを比べた"
                                f"（全体 {t.get('total_after')} 行。古い行の変化は見えない。原本の evidence の欄に条件を書く）", ""))
        elif t.get("truncated"):
            out.append(("error", f"DB の記録 {f} の表 {t.get('table')} は上限 {EC.ROW_LIMIT} 行で切り捨てた（前 {t.get('total_before')} 行・"
                                 f"後 {t.get('total_after')} 行）。変わった行が見えないおそれがあるので、条件を絞って取り直す", "DB の行を上限で切り捨てた"))
        if not t["before"] and not t["after"]:
            out.append(("warn", f"DB の記録 {f} の表 {t.get('table')} は、前も後も 0 行（条件 {t.get('where') or 'なし'}）。条件が当たっていないか、書き込みが届いていないおそれがある", ""))
        personal = _personal(ent, t)
        bad = sorted({str(c) for row in (t.get("before") or []) + (t.get("after") or []) for c, v in row.items() if EC.leaks({c: v}, personal)})
        rest = EC.leaks({k: v for k, v in t.items() if k in ("where",)})
        if rest:
            out.append(("error", f"DB の記録 {f} の表 {t.get('table')} の条件に、伏せていない値がある（evidence_capture で取り直す）", "DB の記録に伏せていない値がある"))
        if bad:
            out.append(("error", f"DB の記録 {f} の表 {t.get('table')} の列 {'・'.join(bad)} を伏せていない（個人の情報か認証の情報らしい値。"
                                 "evidence_capture で取り直す）", "DB の記録に伏せていない値がある"))
    return out


def _taken(d: pathlib.Path, rec: dict, tz: dt.tzinfo = JST) -> str:
    """画面の見出しに添える、回の名前と撮った時刻（どの回のどの時点の画面かを、画像の名前だけに頼らない。レビューの指摘 8）。"""
    t = when(rec.get("at"), tz)
    return f"回 {d.name}" + (f"・{t}" if t else "")


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


KIND_WORD = {"screen": "画面", "log": "ログ", "db": "DB"}


def step_needs(p: dict) -> dict[int, set[str]]:
    """仕様の手順ごとに求める証跡。画面はどの手順にも要る（evidence の欄に screen: false と書いた手順だけ要らない）。
    ログと DB は、evidence の欄に書いた手順だけに要る（直しの見直し R3。0 行のログだけで手順を通したことにしない）。"""
    need = {i: {"screen"} for i in range(1, len(_as_list(p.get("steps"))) + 1)}
    ev = p.get("evidence")
    for e in ev if isinstance(ev, list) else []:
        if not (isinstance(e, dict) and _int(e.get("step"))) or int(e["step"]) not in need:
            continue
        n = need[int(e["step"])]
        if e.get("screen") is False:
            n.discard("screen")
        if e.get("log"):
            n.add("log")
        if e.get("db"):
            n.add("db")
    return need


def _cond(v) -> str:
    """表の条件を比べる形（空白の数をそろえ、記録と同じように伏せる）。"""
    return " ".join(str(EC.scrub(str(v or ""))).split())


def step_tables(p: dict) -> dict[int, list[tuple[str, str]]]:
    """仕様の evidence の欄で、手順ごとに書いた（表の名前, 条件）。記録の DB に、同じ条件で取った表が全部あるかを見る。"""
    out: dict[int, list[tuple[str, str]]] = {}
    ev = p.get("evidence")
    for e in ev if isinstance(ev, list) else []:
        if isinstance(e, dict) and _int(e.get("step")) and isinstance(e.get("db"), list):
            for x in e["db"]:
                t = (str(x.get("table") or ""), _cond(x.get("where"))) if isinstance(x, dict) else (str(x), "")
                if t[0] and t not in out.setdefault(int(e["step"]), []):
                    out[int(e["step"])].append(t)
    return out


def _has_kind(r: dict, kind: str, d: pathlib.Path | None) -> bool:
    """記録が、その種類の証跡を持つか。ログは 1 行以上、DB は表が 1 つ以上（中身の無いファイルを証跡に数えない）。"""
    key = {"screen": "image"}.get(kind, kind)
    if not r.get(key):
        return False
    if d is None or kind == "screen":   # 画像のファイルの有無と中身は inspect が見る
        return True
    f = evidence_file(d, r, key)
    return bool(f and (_read_log(f) if kind == "log" else _read_db(f)))


def interrupted(recs: list[dict]) -> tuple[int, str, str] | None:
    """中断（aborted: Ctrl-C・SystemExit）か飛ばし（skipped: pytest.skip・xfail）のいちばん早い手順の番号・印の語・文。
    どちらも NG にしない。判定は未実施（最後の見直し F1）。"""
    marks = sorted((int(r["no"]), word, str(r[key])) for r in recs if r.get("kind") == "step" and _int(r.get("no"))
                   for key, word in (("aborted", "中断"), ("skipped", "飛ばした")) if r.get(key))
    return marks[0] if marks else None


def stopped(recs: list[dict]) -> tuple[int, str] | None:
    """手順で止まった（記録に error がある）いちばん早い手順の番号と、例外の文の先頭。"""
    errs = sorted((int(r["no"]), str(r["error"])) for r in recs if r.get("kind") == "step" and _int(r.get("no")) and r.get("error"))
    return errs[0] if errs else None


def step_lacks(p: dict, recs: list[dict], d: pathlib.Path | None = None) -> dict[int, list[str]]:
    """仕様の手順のうち、求める証跡（step_needs）が足りない番号と、足りない種類。止まった手順より後は、通せないので数えない。"""
    by = {int(r["no"]): r for r in recs if r.get("kind") == "step" and _int(r.get("no"))}
    stop = stopped(recs)
    cut = interrupted(recs)
    need = step_needs(p)
    tables = step_tables(p)
    last = min([len(need)] + ([stop[0]] if stop else []) + ([cut[0] - 1] if cut else []))   # 中断・飛ばしの手順は取っていないので数えない
    out = {}
    for i in range(1, last + 1):
        r = by.get(i)
        lack = sorted(need[i], key=list(KIND_WORD).index) if r is None else [k for k in KIND_WORD if k in need[i] and not _has_kind(r, k, d)]
        if r is not None and "db" in need[i] and "db" not in lack and d is not None:
            got = {(str(t.get("table")), _cond(t.get("where"))) for t in _read_db(evidence_file(d, r, "db"))}
            names = {t for t, _ in got}
            lack += [f"表 {t}" if t not in names else f"仕様の条件で取った表 {t}" for t, w in tables.get(i, []) if t not in names or w and (t, w) not in got]
        seq = [x["kind"] for x in recs if x.get("kind") in ("begin", "step") and x.get("no") == i]
        half = bool(seq) and seq[-1] == "begin"   # 始めの行だけで終わりの行が無い（手順の途中で落ちた）
        if half or (r is None and not lack):
            lack = lack + ["終わりの記録" if half else "記録"]
        if r is not None and r.get("capture_error") and not r.get("error"):
            lack = lack + ["取り込みの失敗"]
        if lack:
            out[i] = lack
    return out


def _screen_hint(gap: dict[int, list[str]]) -> str:
    """画面が足りないときの案内（画面の無い手順なら、仕様に screen: false と書く）。"""
    ns = [i for i, ks in gap.items() if "screen" in ks]
    if not ns:
        return ""
    return f"。画面の無い手順（API・バッチだけ）なら、仕様の evidence の欄に {{step: {ns[0]}, screen: false}} と書く"


def lack_text(lacks: dict[int, list[str]]) -> str:
    """足りない手順を、足りない種類ごとにまとめた文（1・2・3（画面）、4（ログ・DB））。"""
    groups: dict[tuple[str, ...], list[int]] = {}
    for i, ks in lacks.items():
        groups.setdefault(tuple(ks), []).append(i)
    return "、".join(f"{'・'.join(map(str, ns))}（{'・'.join(KIND_WORD.get(k, k) for k in ks)}）" for ks, ns in groups.items())


def _verdict(p: dict, recs: list[dict], d: pathlib.Path | None = None, problems: list[str] | None = None,
             bad: list[str] | None = None) -> tuple[str, str]:
    """1 つの回の判定。bad は、その回のこのパターンの記録にある検査の誤り（inspect）の理由。
    OK は、期待値が全部 OK で、かつ全部の手順に記録があるときだけ（レビューの指摘 1。期待値だけの OK を合格にしない）。"""
    n_exp = len(_as_list(p.get("expected")))
    got = {int(r["no"]): str(r.get("result")) for r in recs   # OK・NG 以外（ok・合格・空）は確かめていないものとして扱う
           if r.get("kind") == "expect" and _int(r.get("no")) and str(r.get("result")) in ("OK", "NG")}
    missing = [i for i in range(1, n_exp + 1) if i not in got]
    said = {i: {str(r.get("result")) for r in recs if r.get("kind") == "expect" and r.get("no") == i} for i in range(1, n_exp + 1)}
    ng = [i for i in said if "NG" in said[i]]   # 同じ回で後から OK と書いても、NG を消さない
    both = [i for i in ng if "OK" in said[i]]
    no_step = step_lacks(p, recs, d)
    stop = stopped(recs)
    cut = interrupted(recs)
    shape = problems if problems is not None else [m for m, _ in spec_problems([{"id": "", "patterns": [p]}]).get(("", str(p.get("id"))), [])]
    n_step = len(_as_list(p.get("steps")))
    notes = []
    if cut:
        notes.append(f"手順 {cut[0]} で{cut[1]}（{cut[2]}）。判定は未実施")
    if shape:
        notes.append("仕様の書き方が誤り（" + "。".join(shape) + "）")
    if not n_step:
        notes.append("手順が仕様に無い（手順を通した証跡の無い判定にしない）")
    if stop:   # 手順で止まった: 期待値まで行けなかったので NG（未実施にしない。レビューの指摘 2）
        notes.append(f"手順 {stop[0]} で止まった（{stop[1]}）")
    if p.get("pending"):
        notes.append(f"期待値は {'・'.join(map(str, _as_list(p['pending'])))} の回答待ち（合否から外す）")
    if ng:
        notes.append("NG の期待値: " + "・".join(map(str, ng)))
    if both:
        notes.append(f"期待値 {'・'.join(map(str, both))} は同じ回に NG と OK の記録がある（NG を採る）")
    if missing:
        notes.append("確かめの記録が無い期待値 " + "・".join(map(str, missing)))
    if no_step:
        notes.append("求める記録が無い手順 " + lack_text(no_step))
    if bad:
        notes.append("記録に誤りがある（" + "・".join(bad) + "）")
    if ng or stop:
        return "NG", "。".join(notes)
    if p.get("pending"):
        return "保留", "。".join(notes)
    if missing or no_step or not n_exp or cut or shape or bad or not n_step:
        return "未実施", "。".join(notes) or "期待値が仕様に無い"
    return "OK", "。".join(notes)


def counts(res: dict) -> dict[str, int]:
    c = {v: 0 for v in VERDICTS}
    for r in res.values():
        c[r["verdict"]] += 1
    return c


def count_text(c: dict) -> str:
    return "・".join(f"{v} {c.get(v, 0)} 件" for v in VERDICTS)


# ---------------------------------------------------------------- 検査
def _where(root: pathlib.Path, d: pathlib.Path) -> str:
    return str(d.relative_to(root)) if d.is_relative_to(root) else str(d)


def inspect(root: pathlib.Path, spec: list[dict], runs: list[dict]) -> list[dict]:
    """記録の検査。[{level, where, msg, run（回の順番）, key（パターン。None は回の全部）, why}]。
    why は成績書の備考に出す短い理由で、error で why のある記録のパターンは OK にならない（results）。check はこの全部を出す。"""
    idx = _pat_index(spec)
    ids = {i for i, _ in idx}
    ent = EC.entities(root)
    outer, now, seen = EC.external_ids(root), _clock(), _in_git(root, runs)
    out: list[dict] = []

    def add(level, where, msg, n, key=None, why=""):
        out.append({"level": level, "where": where, "msg": msg, "run": n, "key": key, "why": why})

    for n, run in enumerate(runs):
        where, meta = _where(root, run["dir"]), run["meta"]
        for why, m in run["problems"]:
            again = why == NO_RECORD and any(x["records"] and not x["clouded"] and _same_feature(x, run) for x in runs[n + 1:])
            add("warn" if again else "error", where, m + ("。後の回で取り直してあるので判定には使わない" if again else ""), n, why=why)
        for k in RUN_KEYS:
            if not meta.get(k):
                add("error", f"{where}/run.json", f"回の頭に {k} が無い（版・コミット・実施者・時刻が分からないエビデンスにしない）", n, why="回の頭が足りない")
        for m in EC.head_shape(meta):
            add("error", f"{where}/run.json", f"回の頭の {m}（どの版で確かめたか分からない）", n, why="回の頭の版が決まった形でない")
        if meta.get("started") and run["at"] is None:
            add("error", f"{where}/run.json", f"回の頭の started（{meta['started']}）が時差の付いた ISO 8601 でない（回の後先を決められない。例 2028-02-15T10:00:00+09:00）",
                n, why="回の頭の時刻を読めない")
        if meta.get("started") and run["at"] is not None and run["at"] > now + LATE_OK:
            add("error", f"{where}/run.json", f"回の頭の started（{meta['started']}）が未来の時刻（時計の狂った PC で取った。取り直す）", n, why="回の頭の時刻が未来")
        if meta.get("finished") and ((end := EC.started_at({"started": meta["finished"]})) is None or run["at"] and end < run["at"]):
            add("error", f"{where}/run.json", f"回の頭の finished（{meta['finished']}）が、時差の付いた ISO 8601 でないか、started より前", n, why="回の終わりの時刻が合わない")
        for lost in seen.get((str(meta.get("spec_tag")), str(meta.get("commit"))), []):
            add("error", f"{where}/run.json", f"回の頭の{lost}が、この Git に無い（書き間違いか、取り込んでいない版。git fetch --tags で取り込んでも無ければ、正しい版で取り直す）", n, why=f"{lost.strip()}が Git に無い")
        odd = sorted(set(meta) - set(RUN_ALL_KEYS))
        if odd:
            add("warn", f"{where}/run.json", f"回の頭の {'・'.join(map(str, odd))} は知らないキー（書き間違いなら表紙に出ない。"
                                             f"書けるのは {'・'.join(RUN_ALL_KEYS)}）", n)
        for r in run["records"]:
            w = f"{where}/results.jsonl:{r['_line']}"
            odd = sorted(set(r) - set(REC_KEYS) - {"_leak"})
            if odd:
                add("warn", w, f"記録の {'・'.join(map(str, odd))} は知らないキー（書き間違いなら成績書に出ない。不具合の番号は defect）", n)
            it, pat, kind, no = str(r.get("it")), str(r.get("pattern")), r.get("kind"), r.get("no")
            key = (it, pat)
            if it not in ids:
                add("error", w, f"{it} は結合テスト仕様に無いシナリオ", n, ("", ""))
                continue
            if key not in idx:
                add("error", w, f"{it} {pat} は結合テスト仕様に無いパターン", n, ("", ""))
                continue
            if it in outer and meta.get("with") not in (EC.REAL, EC.MOCK):
                add("error", w, f"{it} {pat} は外部結合なのに、回の頭に相手（with: {EC.REAL} か {EC.MOCK}）が無いか、決まった値でない（{meta.get('with')}）", n, key, "相手が本物か模擬かの記録が無い")
            if r["_leak"]:
                add("error", w, f"{it} {pat} の記録に伏せていない値がある（メール・電話・認証の情報らしい形。成績書には伏せて出すが、ファイルに残っている。evidence_capture で取り直す）",
                    n, key, "伏せていない値がある")
            if kind not in ("begin", "step", "expect"):
                add("error", w, f"kind が step か expect でない（{kind}）", n, key, "記録の種類が分からない")
                continue
            item, p = idx[key]
            items = _as_list(p.get("expected" if kind == "expect" else "steps"))
            label = "期待値" if kind == "expect" else "手順"
            if not r.get("run_sha"):
                add("error", w, f"{it} {pat} の記録に回の頭の控え（run_sha）が無い（どの版の記録か確かめられない。evidence_capture で取り直す）", n, key, "回の頭の控えが無い")
            elif r["run_sha"] != EC.run_sha(meta):
                add("error", w, f"{it} {pat} の記録は、今の回の頭（run.json）と違う版か時刻で取った物（フォルダを使い回したか、回の頭を差し替えた）", n, key, "回の頭と記録の版が合わない")
            if not r.get("spec_sha"):
                add("error", w, f"{it} {pat} の記録に仕様の文の控え（spec_sha）が無い（今の仕様で確かめたか分からない。evidence_capture で取り直す）", n, key, "仕様の文の控えが無い")
            elif r["spec_sha"] != EC.spec_sha(item, p):
                add("error", w, f"{it} {pat} は実施の後に仕様が変わった（前提・入力・手順・期待値のどれか。今の仕様で取り直す）", n, key, "実施の後に仕様が変わった")
            if not _int(no) or no > len(items):
                add("error", w, f"{it} {pat} の{label} {no} は仕様に無い（{label}は {len(items)} 個）", n, key, f"仕様に無い{label}の記録がある")
                continue
            if kind == "begin":
                continue
            text = r.get("action" if kind == "step" else "expected")
            if text and str(text).strip() != str(items[no - 1]).strip():
                add("error", w, f"{it} {pat} の{label} {no} の文が仕様と違う（文は書かずに道具に引かせる）", n, key, f"{label}の文が仕様と違う")
            if kind == "expect" and str(r.get("result")) not in ("OK", "NG"):
                add("error", w, f"{it} {pat} の期待値 {no} の result が OK か NG でない（{r.get('result')}）", n, key, "判定の値が OK か NG でない")
            if kind == "expect" and EC.no_actual(r.get("actual")):
                add("error", w, f"{it} {pat} の期待値 {no} に、実際の値（actual）が無い（何を見て {r.get('result')} としたか分からない。見た値を入れて取り直す）", n, key, "実際の値が無い")
            if not r.get("at"):
                add("error", w, f"{it} {pat} の{label} {no} に時刻（at）が無い", n, key, "時刻の無い記録がある")
            elif late := _time_problem(r["at"], run, now):
                add("error", w, f"{it} {pat} の{label} {no} の時刻（{r['at']}）が{late}", n, key, "時刻が回の始まりから終わりに合わない")
            for level, m, why in _file_errors(run["dir"], r, it, pat, kind, no, ent):
                add(level, w, m, n, key, why)
        pics: dict[str, list[str]] = {}
        for r in run["records"]:
            if r.get("kind") == "step" and r.get("image") and isinstance(r.get("sha256"), dict) and (h := r["sha256"].get(str(r["image"]))):
                pics.setdefault(str(h), []).append(str(r["image"]))
        if same := [v for v in pics.values() if len(set(v)) > 1]:   # 同じ画面のままの手順もあるので止めない
            add("warn", where, f"違う手順に、中身の同じ画像が {len(same)} 組ある（{'、'.join('・'.join(v[:3]) for v in same[:5])}）。操作の前に撮っていないか、別の手順の写しでないかを見る", n)
    return out


def _in_git(root: pathlib.Path, runs: list[dict]) -> dict:
    """回の版（仕様のタグ・プログラムの commit）が Git に在るか。{(タグ, commit): [無い物の文]}。見られないとき（Git でない・浅い clone・タグを取り込んでいない）は {None: 理由}。"""
    vers = {(str(r["meta"].get("spec_tag")), str(r["meta"].get("commit"))) for r in runs if r["meta"].get("spec_tag") and r["meta"].get("commit") and not EC.head_shape(r["meta"])}
    if not vers:
        return {}
    shallow = _git(root, "rev-parse", "--is-shallow-repository")
    why = "Git のリポジトリでない" if shallow is None else "履歴を途中までしか持たない浅い clone" if shallow == "true" else "仕様のタグを取り込んでいない" if not _git(root, "tag", "-l", "spec/*") else ""
    if why:
        return {None: why}
    has = functools.lru_cache(maxsize=None)(lambda ref: _git(root, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}") is not None)
    return {(tag, sha): [*([] if has(f"refs/tags/{tag}") else [f"仕様のタグ {tag}"]), *([] if has(sha) else [f" commit {sha}"])] for tag, sha in vers}


def _git(root: pathlib.Path, *args: str) -> str | None:
    """git の答え。失敗（無い・Git でない・git が無い）は None。"""
    try:
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def check(root: pathlib.Path, strict: bool = False, feature: pathlib.Path | None = None,
          evdir: pathlib.Path | None = None) -> list[tuple[str, str, str]]:
    """[(level, where, msg)]。level は error（形の誤り。strict では未実施も）か warn（未実施）。"""
    spec = load_spec(root)
    out: list[tuple[str, str, str]] = _unit_errors(root, evdir)
    if not spec:
        return out + [("error", SPEC, "結合テストのシナリオが無い（結ぶ先が無い）")]
    idx = _pat_index(spec)
    out += _plan_errors(root, spec)
    runs = load_runs(evdir or root / EVIDENCE)
    found = inspect(root, spec, runs)
    if why := _in_git(root, runs).get(None):
        out.append(("warn", EVIDENCE, f"回の頭の版（仕様のタグと commit）が Git に在るかは、確かめていない（{why}）。全部の履歴のある所で check を回す"))
    if bad_zone := zone(root)[1]:
        out.append(("error", "project.yaml", bad_zone))
    out += [(f["level"], f["where"], f["msg"]) for f in found]
    targets = set(idx)
    if feature is not None:
        names = feature_scenarios(feature) if feature.is_file() else set()
        its = {str(it["id"]) for it in spec if names & set(map(str, _as_list(it.get("scenarios"))))}
        targets = {k for k in idx if k[0] in its}
        if not targets:   # 名前の書き違いで、何も見ずに合格にしない
            out.append(("error", str(feature), f"{feature.name} に結ぶシナリオが 0 件"
                                               + ("（結合テストの原本の scenarios に、feature のシナリオの名前を 1 字も違えずに書く）" if feature.is_file() else "（ファイルが無い）")))
    res = results(root, spec, runs, found)
    outer = EC.external_ids(root)
    for k, hist in _by_pattern(idx, runs).items():
        mine = used_runs(hist, runs, k[0] in outer)
        used = mine[_newest([(runs[n], recs) for n, recs in mine])][0]   # 判定に使う回（中断した回は使わない）
        for n, recs in hist:
            w = f"{_where(root, runs[n]['dir'])}/results.jsonl"
            cut = interrupted(recs)
            if cut:
                out.append(("warn", w, f"{k[0]} {k[1]} は手順 {cut[0]} で{cut[1]}（{cut[2]}）。"
                                       + ("この回は判定に使わない" if cut[1] == "中断" and n != used else "判定は未実施")))
            gap = step_lacks(idx[k][1], recs, runs[n]["dir"])
            if gap:   # 判定に使うのは新しい回だけ。前の回の欠けは、再テストでそろえば注意にとどめる（前の回は消さない決め）
                out.append(("error" if used == n else "warn", w,
                            f"{k[0]} {k[1]} の手順 {lack_text(gap)} に求める記録が無い（手順を通した証跡の無い判定にしない）"
                            + ("" if used == n else "。後の回で取り直してあるので判定には使わない") + _screen_hint(gap)))
    why, bad = not_run(root, {" ".join(k) for k in idx})
    out += [("error", REASONS, m) for m in bad]
    out += [("warn", REASONS, f"not_run の {k} は、もう未実施でない（{res[tuple(k.split(' ', 1))]['verdict']}）。行を消す") for k in why
            if not _undone(res[tuple(k.split(" ", 1))])]
    for p in stale_books(root, root / OUT):
        out.append(("error" if strict else "warn", _where(root, p.parent), f"前の名前の成績書 {p.name} が残っている（今の原本に無い名前。古い判定の冊が混ざるので片付ける）"))
    for it in spec:   # 直した後の取り直しで版が分かれるのは普通なので、止めずに知らせる
        vers = sorted({f"{r['run'].get('spec_tag')}・{r['run'].get('commit')}" for (a, _), r in res.items() if a == str(it["id"]) and r["run"] and r["verdict"] in ("OK", "NG")})
        if len(vers) > 1:
            out.append(("warn", EVIDENCE, f"{it['id']} の成績書に、違う版の結果が混ざる（{'、'.join(vers)}）。直した後に、前の版で済んだパターンも取り直すかを決める"))
    miss = [f"{a} {b}" for (a, b), r in sorted(res.items(), key=lambda kv: _order(kv[0])) if (a, b) in targets and r["verdict"] == "未実施"]
    if miss:
        out.append(("error" if strict else "warn", EVIDENCE,
                    f"未実施のパターン {len(miss)} 件（対象 {len(targets)} 件）: " + "、".join(miss)))
    return out


# ---------------------------------------------------------------- Excel の共通
REVIEW_KEYS = (("確認者", "reviewer"), ("確認日", "reviewed_on"), ("承認（レビュー記録表の番号）", "review_no"))


def _has_record(r: dict) -> bool:
    """実施の記録があるパターンか（判定が未実施でも、途中まで流した記録があれば真）。"""
    return r["runs"] > 0


def _spec_place(sdid: str) -> str:
    """成果物のフォルダの中の、仕様書の置き場所（目録で決まる）。"""
    d = next((x for x in _catalog_docs() if x.get("id") == sdid), None)
    return DP.doc_dir(d) if d else ""


def _short_toc(bk: "Book", n_sheet: int, n_none: int, form: bool = False) -> None:
    """表紙の目次で、パターンのシートの行を 1 行にまとめる（個々のシートへは結果の一覧から移る）。空の雛形（form）は記録が無いので件数を書かない。"""
    first = next((sheet for label, sheet, _ in bk.toc if label.startswith("2-1.")), None)
    rows = [t for t in bk.toc if not t[0].startswith("2-")]
    if first:
        words = [w for k, w in (("img", "画面"), ("log", "ログ"), ("db", "DB の前後")) if form or k in bk.shown]   # 無い物を「示す」と言わない
        shows = f"と、{'・'.join(words)}を示す" if words else "を示す"
        span = f"2-1〜2-{n_sheet}" if n_sheet > 1 else "2-1"
        rest = f"。記録の無い {n_none} 件は結果の一覧だけに載せる" if n_none else ""
        rows.append((f"{span}. パターンごとの証跡", first, f"{'記録のあるパターン' if form else f'記録のある {n_sheet} 件'}の手順・期待値・結果{shows}{rest}。"))
    bk.toc = rows


def _val(v):
    """成績書のセルに入れる値。文字は必ず伏せる（EC.scrub）。通らずに書く所が無いことを試験で数える。"""
    if isinstance(v, DB.Link):
        return DB.Link(_val(v.text), v.target)
    if type(v) in (list, tuple):   # CellRichText（list の子）は _rich で伏せてある
        return [_val(x) for x in v]
    return EC.scrub(v) if type(v) is str else v


def _clip(v, width: float, where: str = "記録のファイル") -> str:
    """1 つのセルに見せられる長さで切り、残りの字数と全文の在りかを書く。Excel は行の高さが 409pt で頭打ちで、超えた分は黙って見えなくなる。"""
    text = _val(DB.cell_text(v))
    most = int((DL.MAX_ROW_PT - DL.PAD_PT) / (ST.pt("body", "excel") * DL.LINE)) - 1
    if len(text) < most and "\n" not in text or DL.lines_needed(text, width) <= most:
        return text
    tail = lambda n: f"\n…ほか {n:,} 字（全文は{where}）"   # noqa: E731
    room = most - DL.lines_needed(tail(len(text)).strip(), width) - 2   # 断りの行と、折り返しの測り方の差の分を残す
    lo, hi = 0, min(len(text), 20000)
    while lo < hi:   # 見せられる一番長い所を二分で探す
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if DL.lines_needed(text[:mid], width) <= room else (lo, mid - 1)
    return text[:lo] + tail(len(text) - lo)


def _as_text(c) -> None:
    """「=」で始まる値を式に、「#N/A」を誤りの値にしない（証跡の値は文字のまま見せる）。"""
    if c.data_type == "e":
        c.data_type = "s"
    if c.data_type == "f":
        c.data_type = "s"
        c.quotePrefix = True   # 本物の Excel でセルを開いて確定しても、文字のまま


def _cell(ws, row: int, column: int, value):
    """セルに書く唯一の口（伏せる・制御文字を取る・式にしない）。"""
    c = ws.cell(row=row, column=column, value=_val(value))
    _as_text(c)
    return c


def _guard(wb) -> None:
    """保存の直前に全部のセルを見る（共通の道具が書いた表紙・目次・見出しも含む）。"""
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, (str, list)) and EC.leaks(str(c.value)):
                    c.value = EC.scrub(str(c.value))
                _as_text(c)


class Book(DB.Book):
    """成績書の冊。表紙と出典のシートも、パターンのシート（PAT_COLS の幅 61）と同じく A4 縦で本文が 9pt 以上になる幅にする。
    本物の Excel 16.0 で測った値（2026-12-25）: 幅 61 の縦のシートは 10pt の字が 9.12pt に刷れる。設計書の既定の表紙（幅 110）は 5.76pt。"""
    COVER_COLS = (14, 20, 27)
    SOURCE_WIDTH = 61
    COVER_SCALE = PRINT_SCALE

    def table(self, name, lead, cols, rows, *args, **kw) -> None:
        def cut(v, w):
            return DB.Link(_clip(v.text, w, "元の文書"), v.target) if isinstance(v, DB.Link) else _clip(v, w, "元の文書と記録のファイル") if isinstance(v, (str, list)) else v
        super().table(name, _val(lead), cols, [[cut(v, c[1]) for v, c in zip(r, cols)] for r in rows], *args, **kw)
        self.lists.append(self.toc[-1][1])

    def __init__(self, *args, **kw) -> None:
        super().__init__(*args, **kw)
        self.lists: list[str] = []      # 表のシート（一覧）の名前
        self.shown: set[str] = set()    # パターンのシートに実際に載せた証跡の種類（img・log・db）

    def _before_save(self) -> None:
        for name in self.lists:
            ws = self.wb[name]
            DL.keep_table_tail(ws, 4, ws.max_row, DL.page_room_pt(ws))

    def _cover(self, extra: list[str]) -> None:   # 保存の前に必ず通る（finish が表紙を最後に書く）
        self.cover = [(k, _val(v)) for k, v in self.cover]
        super()._cover(extra)
        _guard(self.wb)


WIDE = 88   # 横向きにする一覧の表の幅の上限（A4 横で 9pt 以上。縦の 61 の 734/487 倍から列の間の余白を引いた値）


def _landscape(bk: "Book") -> None:
    """直前に足した表のシートを A4 横で刷る（列の多い一覧。幅は WIDE 以下にしてある）。"""
    ws = bk.wb[bk.toc[-1][1]]
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4


def _sign_rows(metas: list[dict]) -> list[tuple[str, str]]:
    """確認と承認の欄（レビューの指摘 6）。回の頭（run.json）の reviewer・reviewed_on・review_no の、新しい回の値。
    無ければ未記入と出す（承認はレビュー指摘表 DOC-P15 に記録し、その番号を回の頭に書いて作り直す）。"""
    out = []
    for label, key in REVIEW_KEYS:
        vals = [str(m[key]) for m in metas if m and m.get(key)]
        out.append((label, vals[-1] if vals else "未記入"))
    return out


def _cover(did: str, target: str, run_text: str, period: str, c: dict, today: str, project: str,
           metas: list[dict] | None = None) -> list[tuple[str, str]]:
    return [("案件", project or "—"), ("成果物", f"{DOCS[did]['name']}（{did}）"), ("対象", target), ("版", run_text),
            ("実施日", period or "—"), ("判定", count_text(c))] + _sign_rows(metas or []) + [("更新日", today)]


def _run_text(metas: list[dict]) -> str:
    seen = []
    for m in metas:
        no = re.fullmatch(r"spec/v(.+)", str(m.get("spec_tag") or ""))   # spec/v3 → 承認した時点の版（第 3 版）
        parts = [f"設計書は承認した時点の版{f'（第 {no.group(1)} 版）' if no and no.group(1) != '1' else ''}"] if m.get("spec_tag") else []
        parts += [f"プログラムは版 {m['commit']}"] if m.get("commit") else []
        t = "、".join(parts)
        if not t:
            continue
        if t not in seen:
            seen.append(t)
    return "\n".join(seen) or "—（実施の記録が無い）"


def _period(metas: list[dict], tz: dt.tzinfo = JST) -> str:
    ds = sorted({when(m.get(k), tz)[:10] for m in metas for k in ("started", "finished") if m.get(k)})
    return "" if not ds else ds[0] if len(ds) == 1 else f"{ds[0]}〜{ds[-1]}"


def _about(did: str) -> list[tuple[str, str]]:
    return DB.about_pairs(DOCS[did])


def _project_name(root: pathlib.Path) -> str:
    y = _yaml(root / "project.yaml") or {}
    p = y.get("project") if isinstance(y.get("project"), dict) else y
    return str((p or {}).get("name") or "")


def _safe(s: str) -> str:
    """ファイルの名前に使える字だけにし、長さを切る（Linux の上限は 255 バイト。前に付く番号と拡張子の分を残す）。番号が付くので、切っても重ならない。"""
    return re.sub(r'[\\/:*?"<>|\[\]\n\t]', "", _val(s))[:60].strip()


def _nums(bk: DB.Book) -> None:
    """直前に足した表のシートの数の列（見出しの行 4・本体 5 行目から）を、文字でなく数にする（Excel で足し算できる）。"""
    ws = bk.wb[bk.toc[-1][1]]
    for row in ws.iter_rows(min_row=5):
        for c in row:
            if isinstance(c.value, str) and c.value.isdigit():
                c.value = int(c.value)
                c.number_format = "#,##0"


def _center(bk: DB.Book, col: int) -> None:
    """直前に足した表のシートの短い列を中央に置く（共通の体裁は数だけの字を右に寄せるので、隣の列の頭の字と詰まって見える）。"""
    from openpyxl.styles import Alignment
    ws = bk.wb[bk.toc[-1][1]]
    for row in ws.iter_rows(min_row=4, min_col=col, max_col=col):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical=c.alignment.vertical, horizontal="center")


def _mark_ng(bk: DB.Book, col: int) -> None:
    """直前に足した表のシートの判定の列の NG を赤の太字にする（色だけに頼らず、文字でも NG と書いてある）。"""
    from openpyxl.styles import Font
    ws = bk.wb[bk.toc[-1][1]]
    for row in ws.iter_rows(min_row=5, min_col=col, max_col=col):
        for c in row:
            if c.value == "NG":
                c.font = Font(name=ST.font(), sz=ST.pt("body", "excel"), bold=True, color=ST.color("ng"))


def _pair_scale(ws, head_row: int, w: float, h: float) -> float:
    """1 頁に見出しつきの画像を 2 枚並べるための縮み（1 以下）。IMG_MIN より細くはしない（入らなければ 1 枚で 1 頁）。"""
    room = (DL.page_room_pt(ws, PRINT_SCALE) - 2 * (ws.row_dimensions[head_row].height or ROW_PT) - 2 * ROW_PT) / 2
    fit = int(room // ROW_PT) * ROW_PT / ROW_SLACK / (h * 0.75)
    return fit if IMG_MIN <= fit < 1 else 1.0


def _put_image(ws, path: pathlib.Path, row: int, width_px: int) -> int:
    """row の行に画像を置き、画像の下端の次の行を返す。画像の範囲の行は高さを固定し、文字を置かない（表にかぶらない）。
    見せる幅は表の幅（width_px）に合わせ、画素は IMG_KEEP_W まで落とさない。"""
    from openpyxl.drawing.image import Image as XLImage
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        w, h = im.size
        if w > IMG_KEEP_W:
            im = im.resize((IMG_KEEP_W, int(h * IMG_KEEP_W / w)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
    img = XLImage(io.BytesIO(buf.getvalue()))
    k = width_px / w   # 表示の大きさだけを変える（画素は IMG_KEEP_W まで持つ）
    room = DL.page_room_pt(ws, PRINT_SCALE) - (ws.row_dimensions[row - 1].height or ROW_PT) - ROW_PT
    k *= min(1.0, room / ROW_SLACK / (h * k * 0.75))   # 縦に長い画面は、見出しと一緒に 1 頁に収まる高さまで縮める
    k *= _pair_scale(ws, row - 1, w * k, h * k)
    img.width, img.height = int(w * k), int(h * k)
    ws.add_image(img, f"A{row}")
    return _hold_rows(ws, row, img.height)


def _hold_rows(ws, first: int, height_px: float) -> int:
    """画像がかかる行の高さを指定し、画像の下の 1 行を空けた次の行を返す。backlog 347 の doc_layout.hold_rows と同じ決め方。
    347 が入った版では、そちらを使う（画像とグラフを置く所の決め方を 1 つにする）。"""
    held = getattr(DL, "hold_rows", None)
    if held is not None:
        return held(ws, first, height_px)
    r, total = first, 0.0
    while total < height_px * 0.75 * ROW_SLACK:
        if ws.row_dimensions[r].height is None:
            ws.row_dimensions[r].height = ROW_PT
        total += ws.row_dimensions[r].height
        r += 1
    return r + 1


def _kv(ws, r: int, pairs: list[tuple[str, str]], ncol: int) -> int:
    from openpyxl.styles import Alignment
    top = r
    width = sum(ws.column_dimensions[chr(65 + j)].width or 9 for j in range(1, ncol))
    for k, v in pairs:
        _cell(ws, r, 1, k)
        c = _cell(ws, r, 2, DL.hard_wrap(_clip(str(v), width, "元の文書"), width * WRAP) if v else "—")
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=r, end_row=r, start_column=2, end_column=ncol)
        ws.row_dimensions[r].height = DL.row_height_pt(str(c.value).count("\n") + 1, ST.pt("body", "excel"))
        r += 1
    ST.excel_table(ws, top, 1, r - 1, ncol, label_col=True)   # 1 行目（シナリオ No.）は見本どおり、値まで網と太字
    return r


def _grid(ws, r: int, title: str, cols: list[str], rows: list[list], ncol: int, join: tuple[int, int] | None = None) -> int:
    """見出しの付いた表（最後の列を右端まで結合）。join=(a, b) は a〜b 列を見出しと全部の行で 1 つの欄に結ぶ。次の空き行を返す。"""
    from openpyxl.styles import Alignment, Font
    c = _cell(ws, r, 1, title)
    c.font = Font(name=ST.font(), sz=ST.pt("body", "excel"), bold=True, color=ST.color("indigo"))
    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=ncol)
    ws.row_dimensions[r].height = DL.row_height_pt(1, ST.pt("body", "excel")) + 6   # 題の下の空きは、証跡の見出し（_head）と同じ
    head = r + 1
    body = rows or [["—"] + [""] * (len(cols) - 1)]
    ws_w = [ws.column_dimensions[chr(65 + j)].width or 9 for j in range(ncol)]
    span = {j: sum(ws_w[j - 1:]) if j == len(cols) else sum(ws_w[join[0] - 1:join[1]]) if join and j == join[0] else ws_w[j - 1] for j in range(1, len(cols) + 1)}
    for i, row in enumerate([cols] + body):
        for j, v in enumerate(row, 1):
            cell = _cell(ws, head + i, j, _clip(v, span[j], "仕様書" if j == 2 else "記録のファイル") or None)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(v, DB.Link) and v.target:
                DB._hyperlink(cell, v.target, "")
                cell.font = Font(name=ST.font(), sz=ST.pt("body", "excel"), color=ST.color("indigo"), underline="single")
    last = head + len(body)
    ST.excel_table(ws, head, 1, last, ncol, id_col=1)
    if len(cols) < ncol:
        for y in range(head, last + 1):
            ws.merge_cells(start_row=y, end_row=y, start_column=len(cols), end_column=ncol)
    if join:
        for y in range(head, last + 1):
            ws.merge_cells(start_row=y, end_row=y, start_column=join[0], end_column=join[1])
    for i, row in enumerate(body, head + 1):   # 判定の NG は赤の太字（色だけに頼らず文字でも NG と書く）
        for j, v in enumerate(row, 1):
            if v == "NG" or (isinstance(v, str) and v.startswith("NG（")):
                ws.cell(row=i, column=j).font = Font(name=ST.font(), sz=ST.pt("body", "excel"), bold=True, color=ST.color("ng"))
    for y in range(head + 1, last + 1):   # 番号の列。共通の体裁は数を右に寄せるので、隣の文の頭とくっついて読める
        ws.cell(row=y, column=1).alignment = Alignment(horizontal="center", vertical="top")
    DL.fit_rows(ws, head, last)
    return last + 2


# ---------------------------------------------------------------- 結合テスト成績書
# 列の幅の合計は 61（実際の画素で 618 px）。A4 縦の印刷でほとんど縮まず、本文の 10pt が刷って 9pt 以上になる
# （2026-12-24 の見本は幅 131 で 0.48 倍・約 5pt、幅 67 では 0.84 倍・8.4pt で読みにくかった。幅 61 で 9.2pt を PDF で測った）
PAT_COLS = [("No.", 8), ("操作・期待値", 20), ("実際", 15), ("判定", 6), ("時刻・記録", 12)]   # 時刻の列は、日付（10pt で幅 11）が折れない幅
# 手順の表の見出し。合否は期待値ごとに 1 つ付け、手順には付けない（実務の成績書の形。手順は実施したか・どこで止まったかだけ）。
# 「実施の結果」は PAT_COLS の 3・4 列目を結んだ 1 つの欄
STEP_HEAD = ["No.", "操作", "実施の結果", "", "時刻・記録"]
STEP_LEAD = "手順（合否の判定は、下の「期待値と結果」で期待値ごとに行う）"
MONO = "BIZ UDゴシック"   # 物理名・ファイル名・ログの字体（等幅。「_」が見える。本文の BIZ UDPゴシック は「_」がほとんど見えない）
IDENT_IN_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*_[A-Za-z0-9_.\-]*")


def _rich(text: str, name: str, sz: float, bold: bool = False, color: str | None = None, mono_all: bool = False):
    """「_」を含む英数字の語（物理名・ファイル名）だけを等幅の字体にした文字列（openpyxl の CellRichText）。無ければそのままの文字列。
    空白だけの文字の塊は作らない（前の塊に寄せる。先頭なら次の塊に寄せる）。本物の Excel 16.0 は、空白だけの塊のある
    ファイルを開けない（HR=800A03EC。識別子の間の改行・空白で起きた。2026-12-25 の直しの見直し R1）。"""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    kw = {"sz": sz, "b": bold or None, **({"color": color} if color else {})}
    text = _val(text)
    if not text.strip():
        return text
    if mono_all:
        return CellRichText([TextBlock(InlineFont(rFont=MONO, **kw), text)])
    segs, at = [], 0   # [字体, 文字]
    for m in IDENT_IN_TEXT.finditer(text):
        if m.start() > at:
            segs.append([name, text[at:m.start()]])
        segs.append([MONO, m.group(0)])
        at = m.end()
    if not segs:
        return text
    if at < len(text):
        segs.append([name, text[at:]])
    merged: list[list[str]] = []
    pending = ""   # 先頭の空白だけの塊（次の塊の頭に付ける）
    for font, t in segs:
        if not t.strip():
            if merged:
                merged[-1][1] += t
            else:
                pending += t
            continue
        merged.append([font, pending + t])
        pending = ""
    return CellRichText([TextBlock(InlineFont(rFont=font, **kw), t) for font, t in merged])


def _read_log(path: pathlib.Path | None) -> list[str]:
    if not path:
        return []
    st = path.stat()
    return list(_log_lines(str(path), st.st_mtime_ns, st.st_size))


@functools.lru_cache(maxsize=1024)
def _log_lines(path: str, mtime: int, size: int) -> tuple[str, ...]:
    return tuple(ln for ln in EC.scrub(pathlib.Path(path).read_text(encoding="utf-8", errors="replace")).splitlines() if ln.strip())


def _read_db(path: pathlib.Path | None, ent: dict | None = None) -> list[dict]:
    """DB の記録の表。ent（エンティティ定義）を渡すと personal: true の列も伏せる（成績書に出すときは必ず渡す）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return []
    return [EC.scrub_table(t, _personal(ent or {}, t)) for t in data["tables"]] if data and not _db_shape(data) else []


def _kinds(rec: dict, d: pathlib.Path | None) -> str:
    """手順の行の「記録」の欄: 画面・ログ n 行・DB n 表。"""
    k = []
    if evidence_file(d, rec, "image"):
        k.append("画面")
    if evidence_file(d, rec, "log"):
        k.append(f"ログ {len(_read_log(evidence_file(d, rec, 'log')))} 行")
    if evidence_file(d, rec, "db"):
        k.append(f"DB {len(_read_db(evidence_file(d, rec, 'db')))} 表")
    return "・".join(k) + "（下）" if k else ""


HEAD_LINES = 6   # 証跡の見出しに出す手順・期待値の文の行の上限


def _head(ws, row: int, text: str, ncol: int, sub: str = "") -> int:
    """証跡の見出し。sub（ファイル名・回・時刻）は次の行に、太字にせず灰で書く（刷った字が 9pt を切らないように、大きさは変えない）。"""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    from openpyxl.styles import Alignment, Font
    width = sum(ws.column_dimensions[chr(65 + j)].width or 9 for j in range(ncol))
    sz = ST.pt("body", "excel")
    text, sub = _val(text), _val(sub)   # 折り返しを入れる前に伏せる（折った後では形が切れて見つからない）
    limit = width * WRAP - 2   # 閉じ括弧は行の終わりに付けて残すので、1 字の余裕を見る
    lines = DL.hard_wrap(text, limit).split("\n")
    text = "\n".join(lines if len(lines) <= HEAD_LINES else [*lines[:HEAD_LINES - 1], "…（全文は上の表）"])   # 長い手順の文で、見出しが行の高さの上限を超えない・写しを頁から押し出さない
    value = _rich(text, ST.font(), sz, True, ST.color("indigo"))
    if sub:
        if DL.dwidth(sub) > limit:   # 日時を途中で折らない。長い回の名前は、ファイル名・回・日時の区切りで行を分ける
            sub = sub.replace("、回 ", "、\n回 ", 1)
            if DL.dwidth(sub.split("\n")[-1]) > limit:
                sub = "・\n".join(sub.rsplit("・", 1))
        tail = "\n" + DL.hard_wrap(sub, limit)
        head = value if isinstance(value, CellRichText) else [TextBlock(InlineFont(rFont=ST.font(), sz=sz, b=True, color=ST.color("indigo")), text)]
        value = CellRichText([*head, *_rich(tail, ST.font(), sz, color=ST.color("gray"))])
        text += tail
    c = _cell(ws, row, 1, value)
    c.font = Font(name=ST.font(), sz=ST.pt("body", "excel"), bold=True, color=ST.color("indigo"))
    c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=ncol)
    ws.row_dimensions[row].height = DL.row_height_pt(text.count("\n") + 1, ST.pt("body", "excel")) + 6
    return row + 1


def _one_line(v) -> str:
    """仕様の文を見出しに入れる 1 行の形（改行は空白に）。"""
    return " ".join(str(v).split("\n")).strip()


def _log_block(ws, row: int, label: str, lines: list[str], fname: str, ncol: int) -> int:
    """ログの抜き（先頭 LOG_SHOW 行。全文はファイル）。"""
    from openpyxl.styles import Alignment
    row = _head(ws, row, label, ncol)
    width = sum(ws.column_dimensions[chr(65 + j)].width or 9 for j in range(ncol))
    show = lines[:LOG_SHOW] or ["（この手順の間のログは 0 行）"]
    if len(lines) > LOG_SHOW:
        show.append(f"…ほか {len(lines) - LOG_SHOW} 行（全文は {fname}）")
    for ln in show:
        t = DL.hard_wrap(_clip(ln, width), width * WRAP)
        c = _cell(ws, row, 1, _rich(t, ST.font(), ST.pt("body", "excel"), mono_all=ln in lines))   # ログの行は等幅
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=ncol)
        ws.row_dimensions[row].height = DL.row_height_pt(t.count("\n") + 1, ST.pt("body", "excel"))
        row += 1
    return row + 1


def _db_rows(t: dict) -> tuple[list[tuple[str, str, dict, dict]], int]:
    """変わった行だけ [(行の名前, 区分, 前, 後)] と、変わらない行の数。前後の行は、取ったときに伏せる前の値で付けた番号（ids）で結ぶ。
    番号の無い記録は主キー（key）で結び、同じ値の行（主キーを伏せた行）は出てきた順で結ぶ。伏せた列の変化は「変わった」とだけ出す。"""
    key = [str(k) for k in t.get("key") or []]
    ids = t.get("ids") if isinstance(t.get("ids"), dict) else {}
    marks = t.get("changed") if isinstance(t.get("changed"), dict) else {}

    def by_id(side: str) -> dict:
        rows, nums, seen, out = t.get(side) or [], ids.get(side), {}, {}
        for i, r in enumerate(rows):
            if isinstance(nums, list) and len(nums) == len(rows) and len(set(map(str, nums))) == len(rows):
                out[str(nums[i])] = r
                continue
            k = json.dumps([r.get(x) for x in key] if key else r, ensure_ascii=False, sort_keys=True)
            seen[k] = seen.get(k, 0) + 1
            out[f"{k}#{seen[k]}"] = r
        return out

    lab = t.get("labels") or {}

    def name(r: dict, n: int) -> str:
        return "・".join(f"{lab.get(c) or c}={r.get(c)}" + (f"（{n}行目）" if EC.MASK in str(r.get(c)) else "") for c in key)

    before, after = by_id("before"), by_id("after")
    out, same = [], 0
    for n, (k, a) in enumerate(after.items(), 1):
        if k not in before:
            out.append((name(a, n), "新しい行", {}, a))
            continue
        b = before[k]
        hid = {c: a[c] for c in marks.get(k) or [] if c in a and a[c] == b.get(c)}   # 伏せる前は違ったのに、伏せた後は同じに見える列
        a = {**a, **{c: f"{v}（変わった）" if v == EC.MASK else f"{v}（伏せた所が変わった）" for c, v in hid.items()}}
        if a != b:
            out.append((name(b, n), "変わった行", b, a))
        else:
            same += 1
    out += [(name(b, n), "消えた行", b, {}) for n, (k, b) in enumerate(before.items(), 1) if k not in after]
    return out, same


def _db_block(ws, row: int, label: str, t: dict, ncol: int, fname: str = "") -> int:
    """DB の前後（行ごとに 列・前・後・差 の表。変わったセルに色）。"""
    from openpyxl.styles import Alignment, Font, PatternFill
    row = _head(ws, row, label, ncol)
    changed, same = _db_rows(t)
    if not changed:
        _cell(ws, row, 1, f"前後で変わった行は無い（条件に当たる行 {same} 行）")
        ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=ncol)
        return row + 2
    fill = PatternFill(fill_type="solid", fgColor=ST.color("indigo_light"))
    show = lambda v: "（空）" if v in (None, "") else ({True: "はい", False: "いいえ"}[v] if isinstance(v, bool) else str(v))   # noqa: E731
    ws_w = [ws.column_dimensions[chr(65 + j)].width or 9 for j in range(ncol)]
    for nm, kind, b, a in changed[:DB_SHOW]:
        row = _head(ws, row, f"行 {nm}（{kind}）" if nm else kind, ncol)
        head = row
        for j, h in enumerate(("差", "列", "前", "後"), 1):   # 列の名前（論理名）は広い 2 列目、後の値は右の 2 列を結ぶ
            _cell(ws, row, j, h)
        ws.merge_cells(start_row=row, end_row=row, start_column=4, end_column=ncol)
        cols = list(dict.fromkeys(list(b) + list(a)))
        lab = t.get("labels") or {}
        for c in cols:
            row += 1
            vb, va = b.get(c), a.get(c)
            diff = "" if kind == "変わった行" and vb == va else {"新しい行": "追加", "消えた行": "削除"}.get(kind, "変更")
            cname = f"{lab[c]}（{c}）" if lab.get(c) else c   # 発注元も読むので論理名を主に、物理名を括弧で添える
            for j, v in enumerate((diff, cname, show(vb) if b else "—", show(va) if a else "—"), 1):
                cell = _cell(ws, row, j, _rich(v, ST.font(), ST.pt("body", "excel")) if j == 2 else _clip(v, sum(ws_w[3:]) if j == 4 else ws_w[j - 1]))
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            ws.merge_cells(start_row=row, end_row=row, start_column=4, end_column=ncol)
        ST.excel_table(ws, head, 1, row, ncol, id_col=1)
        for y in range(head + 1, row + 1):   # 列の名前。共通の体裁は字下げを文字列にだけ付け、字体を混ぜた名前には付けないので、ここでそろえる
            ws.cell(row=y, column=2).alignment = Alignment(wrap_text=True, vertical="top", horizontal="left", indent=ST.excel_pad())
        for y in range(head + 1, row + 1):   # 変わったセル（後の値。消えた行は前の値）に色。色だけに頼らず「差」の列にも書く
            if ws.cell(row=y, column=1).value:   # 値の字は前と後で同じ字体・太さにする（太字の英数字だけ大きく見えた。見た目の 5）
                for x in (4,) if kind != "消えた行" else (3,):
                    ws.cell(row=y, column=x).fill = fill
        DL.fit_rows(ws, head, row)
        row += 2
    if len(changed) > DB_SHOW:
        _cell(ws, row, 1, f"…変わった行は ほか {len(changed) - DB_SHOW} 行（全部は {fname or 'DB の記録のファイル'}）")
        ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=ncol)
        row += 2
    if same:
        _cell(ws, row, 1, f"変わらない行 {same} 行は省いた（全部は DB の記録のファイル）")
        ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=ncol)
        row += 2
    return row


def _paged_grid(ws, r: int, title: str, cols: list[str], rows: list[list], ncol: int, join: tuple[int, int] | None = None) -> int:
    """_grid の表を頁に割り付ける。1 頁に入る表は割らない（またぐなら次の頁から始める）。入らない表は行の間で切り、
    続きの頁の頭に「（続き）」の題と見出しの行を置く（1 枚のシートに表が 2 つあり、刷るときの見出しの繰り返しの設定は使えない）。"""
    from openpyxl import Workbook
    wb = Workbook()   # 行の高さを、同じ作り方・同じ列の幅の別の紙で先に測る
    ST.excel_workbook(wb)
    tmp = wb.active
    for k, d in ws.column_dimensions.items():
        tmp.column_dimensions[k].width = d.width
    _grid(tmp, 1, title, cols, rows, ncol, join)
    DL.settle_rows(tmp)
    lead = DL.rows_pt(tmp, 1, 2)
    hs = [DL.rows_pt(tmp, y, y) for y in range(3, 3 + max(1, len(rows)))]
    DL.settle_rows(ws)
    room = DL.page_room_pt(ws, PRINT_SCALE)
    free = room - DL.rows_pt(ws, DL.page_starts(ws, r - 1, room)[-1], r - 1)
    want = lead + sum(hs) if lead + sum(hs) <= room else lead + sum(hs[:2])   # 入らない表も、見出しと 2 行は続けて置く
    if want > free:
        _break_before(ws, r, r - 1, room)
        free = room
    left, name = list(rows), title
    while True:
        n, used = 0, lead
        while n < len(hs) and (n == 0 or used + hs[n] <= free):
            used += hs[n]
            n += 1
        r = _grid(ws, r, name, cols, left[:n], ncol, join)
        left, hs = left[n:], hs[n:]
        if not left:
            return r
        r -= 1   # 続きは空きの行を置かずに次の頁から始める
        _break_before(ws, r, r, room)
        free, name = room, f"{title.split('（')[0]}（続き）"


def _pattern_sheet(bk: DB.Book, it: dict, no: int, p: dict, r: dict, fns: dict[str, str], sub: int,
                   ent: dict | None = None, sname: str = "") -> str:
    from openpyxl.utils import get_column_letter
    pid = str(p["id"])
    sname = sname or spec_doc(LC.DEFAULT_LEVEL)[0]
    ws, _ = bk._new(f"{pid} {p.get('name', '')}", f"パターン {pid} の前提・手順・期待値（{sname}と同じ文）と、実施の結果と操作の後の画面を示す。",
                    sub=sub)
    ncol = len(PAT_COLS)
    for j, (_, w) in enumerate(PAT_COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=ncol)
    bk._lead(ws, bk.toc[-1][2], ncol)
    m = r["run"] or {}
    prev = f"{r['runs']} 回目（前の回の判定: {r['previous']}）" if r["runs"] > 1 else (f"{r['runs']} 回目" if r["runs"] else "—")
    gherkin = sorted({str(x.get("scenario")) for x in list(r["steps"].values()) + list(r["expects"].values()) if x.get("scenario")})
    pairs = [("シナリオ No.", f"{it['id']}（{sname}のシナリオ No.{no}）"), ("シナリオ", it.get("name", "")),
             ("パターン", f"{pid} {p.get('name', '')}"), ("観点", p.get("aspect", "")),
             ("対応する機能", "、".join(f"{fns.get(f, '')}（{f}）" if fns.get(f) else f for f in map(str, _as_list(it.get("fn")))))]
    if gherkin:   # 実施の記録が指した受け入れのシナリオだけ（シナリオ全体の一覧は結合テスト仕様書の 3 章）
        pairs.append(("受け入れのシナリオ", "\n".join(gherkin)))
    pairs += [("前提", p.get("precondition") or it.get("precondition") or ""), ("入力", "\n".join(map(str, _as_list(p.get("input"))))),
             ("判定", r["verdict"]), ("備考", r["note"]), ("不具合 No.", "、".join(r.get("defects") or []) or "—"), ("実施日時", first_at(r) or "—"),
             ("実施者", m.get("executor", "")), ("版", _run_text([m]) if m else ""), ("実施の環境", m.get("env", "")), ("実施の回", prev)]
    row = _kv(ws, 4, pairs, ncol) + 1
    ent = ent or {}   # 表の名前 → 論理名（エンティティ定義）
    shots: list[tuple] = []   # 下に並べる記録 ("img", 見出し, path, ファイル名と回と時刻) / ("log", 見出し, 行, ファイル) / ("db", 見出し, 表, ファイル)
    steps = []
    d, tz = r["dir"], r.get("tz") or JST
    for i, s in enumerate(_as_list(p.get("steps")), 1):
        rec = r["steps"].get(i) or {}
        img = rec.get("image")
        if evidence_file(d, rec, "image"):
            shots.append(("img", f"【画面】手順 {i}: {_one_line(s)}（操作の後）", d / img, f"（{img}、{_taken(d, rec, tz)}）", ("S", i)))
        if evidence_file(d, rec, "log"):
            lines = _read_log(evidence_file(d, rec, "log"))
            shots.append(("log", f"【ログ】手順 {i} の間（{rec['log']}、{len(lines)} 行）", lines, str(rec["log"]), ("S", i)))
        if evidence_file(d, rec, "db"):
            for t in _read_db(evidence_file(d, rec, "db"), ent):
                e = ent.get(str(t.get("table")), {})
                t = {**t, "name": t.get("name") or e.get("name", ""), "labels": t.get("labels") or e.get("labels") or {}}
                t |= {side: [{k: db_time(v, tz) for k, v in x.items()} for x in t[side]] for side in ("before", "after")}
                cond = f"、条件 {t['where']}" if t.get("where") else ""
                if t.get("newest"):
                    cond += f"、新しい {t['newest']} 行だけ（全体 {t.get('total_after')} 行）"
                elif t.get("truncated"):
                    cond += f"、上限で切った（全体 {t.get('total_after')} 行）"
                tname = f"{t['name']}（{t.get('table')}）" if t.get("name") else str(t.get("table"))
                shots.append(("db", f"【DB】手順 {i} の前後 表 {tname}{cond}（{rec['db']}）", t, rec["db"], ("S", i)))
        done = f"NG（ここで止まった。{rec['error']}）" if rec.get("error") else ("実施した" if rec else "記録が無い")
        steps.append([i, s, done, None, "\n".join(x for x in (when(rec.get("at"), tz), _kinds(rec, d)) if x) or "—"])
    DL.print_setup(ws, None, {"orientation": "portrait", "fit_width": True}, freeze="A4")
    from openpyxl.styles import Alignment
    title = ws.cell(row=1, column=1)
    if DL.dwidth(str(title.value)) * 1.4 > sum(w for _, w in PAT_COLS):   # 見出しの字は本文より大きいので、幅の 1.4 倍で折り返す
        title.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[1].height = DL.row_height_pt(2, ST.pt("h3", "word"))
    row = _paged_grid(ws, row, STEP_LEAD, STEP_HEAD, steps, ncol, join=(3, 4))
    exps = []
    for i, e in enumerate(_as_list(p.get("expected")), 1):
        rec = r["expects"].get(i) or {}
        img = rec.get("image")
        if evidence_file(d, rec, "image"):
            shots.append(("img", f"【画面】期待値 {i}: {_one_line(e)}（確かめ）", d / img, f"（{img}、{_taken(d, rec, tz)}）", ("E", i)))
        exps.append([i, e, rec.get("actual", ""), rec.get("result", "未実施"),
                     "\n".join(x for x in (when(rec.get("at"), tz), _kinds(rec, d)) if x) or "—"])
    row = _paged_grid(ws, row, "期待値と結果", [h for h, _ in PAT_COLS], exps, ncol)
    width_px = int(sum(w * COL_PX + COL_PAD_PX for _, w in PAT_COLS) * 0.98)   # 表の幅いっぱい。右端は越えない（越えると隣の空の列まで刷る範囲に入り、シート全体が縮む）
    groups: list[tuple[tuple, list[tuple[str, int, int, int]]]] = []   # 手順（期待値）ごとの塊: (鍵, [(種類, 最初の行, 中身の最後の行, 空きを含む最後の行)])
    bk.shown.update(b[0] for b in shots)
    for b in shots:
        start = row
        if b[0] == "log":
            row = _log_block(ws, row, b[1], b[2], b[3], ncol)
        elif b[0] == "db":
            row = _db_block(ws, row, b[1], b[2], ncol, b[3])
        else:   # 見出しは折り返す（期待値の確かめの見出しは長く、1 行では日時が切れた。見た目の 4）
            row = _put_image(ws, b[2], _head(ws, row, b[1], ncol, b[3]), width_px) + 1
        if not groups or groups[-1][0] != b[-1]:
            groups.append((b[-1], []))
        # 下の空きの行: 画像は 2 行（_hold_rows の 1 行と区切りの 1 行）、ログと DB は 1 行
        groups[-1][1].append((b[0], start, row - (3 if b[0] == "img" else 2), row - 1))
    DL.settle_rows(ws)
    last = max(ws.max_row, groups[-1][1][-1][2] if groups else 0)
    for y in range(1, last + 1):   # 高さの無い行は、表示する側が字体から高さを決め、頁の切れ目が見込みとずれる
        if ws.row_dimensions[y].height is None:
            ws.row_dimensions[y].height = DL.DEFAULT_ROW_PT
    _fix_breaks(ws, last + _page_groups(ws, groups))
    return ws.title


FLAT = 0.75   # つぶした空きの行の高さ（pt）


def _is_lead(ws, r: int) -> bool:
    """証跡の題（藍の太字）か、表の見出しの行か。"""
    c = ws.cell(row=r, column=1)
    if c.value is None:
        return False
    if ST.in_own_table(c):   # 左の項目名の列も見出しの色なので、隣のセルも見出しのときだけ
        return ST.is_excel_header(c) and ST.is_excel_header(ws.cell(row=r, column=2))
    return bool(c.font.b) and ST._rgb(c.font.color) == ST.color("indigo").upper()


def _lead_pt(ws, first: int, last: int) -> float:
    """first からの題・見出しと、その下の中身の 1 行目までの高さ。これが頁の残りに入らなければ、題や見出しだけが残る。"""
    r = first
    while r < last and (_is_lead(ws, r) or ws.cell(row=r, column=1).value is None):
        r += 1
    return DL.rows_pt(ws, first, r)


def _fix_breaks(ws, last: int) -> None:
    """高さで決まる頁の切れ目を、全部、手で入れた改頁にする。本物の Excel は見込みより少し多く入るので、
    自動に任せると切れ目が下にずれ、次の頁に置いたつもりの画面の写しが 2 つに切れた。"""
    from openpyxl.worksheet.pagebreak import Break
    room = DL.page_room_pt(ws, PRINT_SCALE)
    have = {int(b.id) for b in ws.row_breaks.brk}
    for s in DL.page_starts(ws, last, room):
        end = min((b for b in have if b >= s), default=last)
        if all((ws.row_dimensions[r].height or DL.DEFAULT_ROW_PT) <= FLAT for r in range(s, end + 1)):
            continue   # つぶした空きの行だけの頁（白紙）になる所では切らない
        if s > 1 and s - 1 not in have:
            ws.row_breaks.append(Break(id=s - 1))


def _break_before(ws, row: int, gap: int, room: float) -> None:
    """row の前で頁を改める。gap〜row-1 は空きの行で、次の頁にこぼれると白紙の頁になるので、そのときは高さをつぶす。"""
    from openpyxl.worksheet.pagebreak import Break
    if gap < row and DL.page_starts(ws, row - 1, room)[-1] >= gap:
        for y in range(gap, row):
            ws.row_dimensions[y].height = FLAT
    ws.row_breaks.append(Break(id=row - 1))


def _units(ws, kind: str, first: int, core: int, last: int) -> list[tuple[int, int, int]]:
    """頁の途中で切らない単位 (最初の行, 中身の最後の行, 空きを含む最後の行)。画像は 1 つ、ログと DB は空きの行で分かれる塊ごと。
    最後の 1 行だけの塊（変わらない行の数）は、前の塊に付ける。"""
    if kind == "img":
        return [(first, core, last)]
    tops = [first] + [r for r in range(first + 1, core + 1)
                      if all(ws.cell(row=r - 1, column=j).value is None for j in (1, 2)) and ws.cell(row=r, column=1).value is not None]
    if len(tops) > 1 and tops[-1] == core:
        tops.pop()
    ends = [t - 1 for t in tops[1:]] + [last]
    return [(a, min(b, core) if b == last else b - 1, b) for a, b in zip(tops, ends)]


def _open_rows(ws, at: int, n: int) -> None:
    """at 行目の前に n 行を空け、下のセル・結合・行の高さ・画像をずらす（openpyxl の insert_rows は、セルしか動かさない）。
    at より下の改頁はまだ無い（頁は上から割り付ける）。"""
    end = ws.max_row
    joined = [m for m in ws.merged_cells.ranges if m.min_row >= at]
    for m in joined:   # 置き場所で照らす集合なので、外してからずらす
        ws.merged_cells.ranges.remove(m)
    ws.move_range(f"A{at}:{chr(64 + ws.max_column)}{end}", rows=n)
    for m in joined:
        m.shift(row_shift=n)
        ws.merged_cells.ranges.add(m)
    last = max(end, *ws.row_dimensions)   # 画像のかかる行は、セルが無くても高さを持つ
    hs = {r: ws.row_dimensions[r].height for r in range(at, last + 1)}
    for r, h in hs.items():
        ws.row_dimensions[r + n].height = h
    for i in ws._images:
        col, row = re.fullmatch(r"([A-Z]+)(\d+)", i.anchor).groups()   # 保存するまでは「A12」の形
        if int(row) >= at:
            i.anchor = f"{col}{int(row) + n}"


def _more_head(ws, at: int, title: int, head: int | None) -> int:
    """続きの頁の頭に、題（title 行の文に「（続き）」）と、表なら見出しの行（head 行の写し）を足す。返すのは足した行の数。"""
    n, ncol = 2 if head else 1, len(PAT_COLS)
    _open_rows(ws, at, n)
    text = "".join(str(ws.cell(row=title, column=1).value).split("\n"))
    _head(ws, at, f"{text}（続き）", ncol)
    if not str(ws.cell(row=at, column=1).value).endswith("（続き）"):   # 題が行の上限で切れた
        _head(ws, at, f"{text[:60]}…（続き）", ncol)
    if head:
        for c in range(1, ncol + 1):
            a, b = ws.cell(row=head, column=c), ws.cell(row=at + 1, column=c)
            if c <= 4:
                _cell(ws, at + 1, c, a.value)
            ST.excel_same(a, b)
            if ST.in_own_table(up := ws.cell(row=at - 1, column=c)):   # 前の頁の最後の行の下にも、表の終わりの線を引く
                ST.excel_close(up, a)
        ws.merge_cells(start_row=at + 1, end_row=at + 1, start_column=4, end_column=ncol)
        ws.row_dimensions[at + 1].height = ws.row_dimensions[head].height
    return n


def _split_unit(ws, first: int, core: int, room: float) -> int:
    """1 頁に入らない単位（DB の 1 行の表・長いログ）を行の間で切り、続きの頁に題と見出しを置く。返すのは足した行の数。"""
    body = first
    while body < core and (_is_lead(ws, body) or ws.cell(row=body, column=1).value is None and not ST.in_own_table(ws.cell(row=body, column=1))):
        body += 1
    head = body - 1 if ST.in_own_table(ws.cell(row=body - 1, column=1)) else None
    title = body - 2 if head else body - 1
    used = DL.rows_pt(ws, DL.page_starts(ws, body, room)[-1], body)
    added, r = 0, body + 1
    while r <= core + added:
        h = ws.row_dimensions[r].height or DL.DEFAULT_ROW_PT
        if used + h <= room:
            used += h
            r += 1
            continue
        gap = r
        while not ST.in_own_table(ws.cell(row=r, column=1)) and ws.cell(row=r, column=1).value is None and r < core + added:
            r += 1   # 空きの行から次の頁にしない
        n = _more_head(ws, r, title, head if ST.in_own_table(ws.cell(row=r, column=1)) else None)
        _break_before(ws, r, gap, room)
        added += n
        used = DL.rows_pt(ws, r, r + n)   # 題・見出しと、続きの 1 行目
        r += n + 1
    return added


def _page_groups(ws, groups: list[tuple[tuple, list[tuple[str, int, int, int]]]]) -> int:
    """証跡の頁の切れ目。1 つの手順（期待値）の画面・ログ・DB は、入るなら同じ頁に置く（入らなければその手順の前で頁を改める）。
    最初の手順は、期待値の表の下の空きに入るなら続けて置く。1 頁に入らない手順は、画像・ログ・DB の行ごとの表を単位に
    次の頁へ送り、単位の途中では切らない（1 頁を超える単位だけは頁をまたぎ、続きの頁に題と見出しを置く）。見た目の 3
    返すのは、続きの頁の題と見出しで増えた行の数。"""
    if not groups:
        return 0
    more = 0   # ここまでに足した行の数。下の塊の行の番号は、この数だけずれる
    room = DL.page_room_pt(ws, PRINT_SCALE)
    top = groups[0][1][0][1]
    gap = top - 1   # 前の塊の下の空きの行の始まり
    if DL.page_starts(ws, top - 1, room)[-1] >= max(gap, 2):   # 表のすぐ下の空きの行で頁が終わる（空きの行から次の頁にしない）
        _break_before(ws, top, gap, room)
        used = 0.0
    else:
        used = DL.rows_pt(ws, DL.page_starts(ws, top - 1, room)[-1], top - 1)   # 表の終わった頁で、もう使った高さ
    for _, spans in groups:
        first, core, last = spans[0][1] + more, spans[-1][2] + more, spans[-1][3] + more
        need = DL.rows_pt(ws, first, core)   # 頁の下の端に来る空きの行は数えない
        if used > 0 and used + need > room:
            _break_before(ws, first, gap, room)
            used = 0.0
        gap = core + 1
        if need <= room:
            used += DL.rows_pt(ws, first, last)
            continue
        at, was = first, more
        for kind, *rows in spans:
            base = more
            for unit in _units(ws, kind, *(y + base for y in rows)):
                a, c, b = (y + more - base for y in unit)
                h = DL.rows_pt(ws, a, c)
                if used > 0 and (h <= room < used + h or h > room and used + _lead_pt(ws, a, c) > room):   # 1 頁に入らない表も、題と見出しと 1 行目は続けて置く
                    _break_before(ws, a, at, room)
                if kind != "img" and h > room:
                    n = _split_unit(ws, a, c, room)
                    more, c, b = more + n, c + n, b + n
                at = c + 1
                used = DL.rows_pt(ws, DL.page_starts(ws, b, room)[-1], b)
        gap = core + more - was + 1
    return more


def level_folder(level: str) -> str:
    """テストの段の名前（目録の test_level の値。結合テストのシナリオの段「内部結合」のような短い名前も可）→ 段のフォルダの名前。
    段の名前とフォルダは目録の legend.subfolders だけに持つ（道具に並べない。tests/tools/test_no_phase_lists.py）。"""
    folders = DP.LEVELS.get("T", ("", {}))[1]
    name = level if level in folders else next((k for k in folders if k.startswith(level)), "")
    return folders.get(name, "")


@functools.lru_cache(maxsize=1)
def _catalog_docs() -> tuple[dict, ...]:
    """目録（docs/documents.yaml）の文書。"""
    try:
        cat = yaml.safe_load((DP.ROOT / "docs/documents.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return ()
    return tuple(x for x in cat.get("documents") or [] if isinstance(x, dict))


def doc_level(did: str) -> str:
    """目録のその成績書の test_level。"""
    return str(next((x for x in _catalog_docs() if x.get("id") == did), {}).get("test_level") or "")


def spec_doc(level: str) -> tuple[str, str]:
    """その段の仕様書の (名前, 番号)。目録で、その段の原本から作る文書（外部結合 → 外部結合テスト仕様書・DOC-T08）。"""
    src = source_of(level)
    for d in _catalog_docs():
        if str(d.get("test_level") or "").startswith(level) and any(src in (p.get("expects") or []) for p in d.get("parts") or [] if isinstance(p, dict)):
            return str(d.get("name") or ""), str(d["id"])
    return f"{level}テスト仕様書", ""


def book_name(it: dict) -> str:
    return f"DOC-T06_結合テスト成績書_{it['id']}_{_safe(str(it.get('name', '')))}.xlsx"


def stale_books(root: pathlib.Path, base: pathlib.Path) -> list[pathlib.Path]:
    """段のフォルダに残った、今の原本に無い名前の結合テスト成績書（シナリオの名前を変えた・消した後の、前の冊）。道具は消さずに知らせる。"""
    out = []
    for lv in IT_LEVELS:
        d = base / (level_folder(lv) or lv)
        now = {book_name(it) for it in load_spec(root, lv)}
        out += [p for p in sorted(d.glob("DOC-T06_*.xlsx")) if p.name not in now and not p.name.endswith("_00_一覧.xlsx")]
    return out


def build_it_levels(root: pathlib.Path, base: pathlib.Path, today: str = "", evdir: pathlib.Path | None = None) -> list[pathlib.Path]:
    """結合テスト成績書を、段（内部結合・外部結合）ごとに、その段の原本から base の下の段のフォルダへ出す（混ぜない）。
    原本の無い・シナリオの無い段は出さない。"""
    made = []
    for lv in [x for x in IT_LEVELS if load_spec(root, x)]:
        made += build_it(root, base / (level_folder(lv) or lv), today, evdir, level=lv)
    return made


def build_it(root: pathlib.Path, out: pathlib.Path, today: str = "", evdir: pathlib.Path | None = None,
             level: str | None = None, form: bool = False) -> list[pathlib.Path]:
    """結合テスト成績書: シナリオ 1 件 1 ファイル（表紙・結果の一覧・記録のあるパターン 1 件 1 シート）と、全シナリオの一覧のファイル。
    記録の無いパターンはシートを作らず、結果の一覧と件数にだけ「未実施」で残す（仕様書の写しの頁が証跡を埋もれさせるため）。
    level（内部結合・外部結合）を渡すと、その段の原本から作る（渡さなければ内部結合）。form は空の雛形用で、記録が無くてもシートの形を見せる。"""
    level = level or LC.DEFAULT_LEVEL
    sname, sdid = spec_doc(level)
    sref = f"{sname}（{sdid}）" if sdid else sname
    spec = load_spec(root, level)
    runs = load_runs(evdir or root / EVIDENCE)
    res = results(root, spec, runs)
    fns = fn_names(root)
    ent = EC.entities(root)
    project, tz = _project_name(root), zone(root)[0]
    made, index_rows = [], []
    nos = {id(it): n for n, it in enumerate(spec, 1)}   # シナリオ No. はその段の仕様書の通しの番号
    for it in spec:
        no = nos[id(it)]
        iid = str(it["id"])
        pats = [p for p in it.get("patterns") or [] if isinstance(p, dict) and p.get("id")]
        rs = {str(p["id"]): res[(iid, str(p["id"]))] for p in pats}
        c = counts(rs)
        metas = [r["run"] for r in rs.values() if r["run"]]
        name = book_name(it)
        bk = Book(f"結合テスト成績書　{it.get('name', '')}",
                     _cover("DOC-T06", f"{iid}（シナリオ No.{no}）{it.get('name', '')}", _run_text(metas), _period(metas, tz), c, today, project, metas),
                     _about("DOC-T06"), f"この文書は、{sref}のシナリオごとに、テストの実施の結果を残す記録である。"
                                         f"パターンと手順・期待値の番号は{sname}と同じである。")
        bk.chapter = 1   # 1 章は結果の一覧（後で先頭に並べる）。パターンは 2-1・2-2… の枝番
        sheets = {}
        shown = [p for p in pats if form or _has_record(rs[str(p["id"])])]
        for k, p in enumerate(shown, 1):
            sheets[str(p["id"])] = _pattern_sheet(bk, it, no, p, rs[str(p["id"])], fns, k, ent, sname)
        bk.chapter = 0
        lst_rows = []
        for p in pats:
            r = rs[str(p["id"])]
            m = r["run"] or {}
            lst_rows.append([str(p["id"]), DB.Link(str(p.get("name", "")), DB.sheet_ref(sheets[str(p["id"])])) if str(p["id"]) in sheets else str(p.get("name", "")), p.get("aspect", ""), r["verdict"],
                             first_at(r) or "—", m.get("executor", "") or "—", r["runs"] or "—", "、".join(r.get("defects") or []) or "—",
                             r["note"] or "—"])
        n_none = len(pats) - len(shown)
        lead = f"パターンごとの判定を示す。{count_text(c)}。" + (
            "パターンの名前から各シートへ移る。" if not n_none else f"記録のあるパターンは名前から各シートへ移る。記録の無い {n_none} 件はシートを作らない。")
        place = _spec_place(sdid)
        bk.table("結果の一覧", f"{lead}\n手順と期待値の全部は {sref}を見る" + (f"（置き場所 {place}）。" if place else "。"),
                 [("No.", 5, "id"), ("パターン", 17, "link"), ("観点", 7, "short"), ("判定", 6, "short"), ("実施日時", 12, "text"),
                  ("実施者", 12, "text"), ("実施の回", 7, "short"), ("不具合 No.", 8, "text"), ("備考", 14, "text")], lst_rows)
        _landscape(bk)
        _nums(bk)
        _center(bk, 7)   # 実施の回
        _mark_ng(bk, 4)
        # 結果の一覧を先頭の章にする（シートと目次の順を 1 → 2-1… に並べ直す）
        wb = bk.wb
        lst = bk.toc.pop()
        bk.toc.insert(0, lst)
        wb.move_sheet(lst[1], offset=1 - wb.sheetnames.index(lst[1]))
        _short_toc(bk, len(shown), n_none, form)
        path = out / name
        bk.finish(path, today, f"本書は{sname}の元（シナリオ・パターン・手順・期待値）と、テストの実行の記録（回の頭・結果・画面の画像）から作った。")
        made.append(path)
        index_rows.append([iid, DB.Link(str(it.get("name", "")), name.replace("%", "%25").replace("#", "%23")), len(pats), c["OK"], c["NG"], c["保留"], c["未実施"],
                           _run_text(metas), _period(metas, tz) or "—"])
    total = {v: sum(r[3 + i] for r in index_rows) for i, v in enumerate(VERDICTS)}
    metas = [r["run"] for r in res.values() if r["run"]]
    bk = Book("結合テスト成績書　一覧", _cover("DOC-T06", f"{level}テストの全シナリオ（{len(spec)} 件）", _run_text(metas), _period(metas, tz),
                                               total, today, project, metas),
                 _about("DOC-T06"), f"この文書は、{sref}の全シナリオの実施の結果の一覧である。シナリオごとのファイルにリンクする。")
    bk.table("シナリオごとの結果", f"シナリオごとのパターンの判定の件数を示す。全体で {count_text(total)}。シナリオの名前からファイルを開く。",
             [("No.", 6, "id"), ("シナリオ", 24, "link"), ("パターン", 6, "num"), ("OK", 5, "num"), ("NG", 5, "num"), ("保留", 5, "num"),
              ("未実施", 6, "num"), ("版", 19, "text"), ("実施日", 12, "text")], index_rows)
    _landscape(bk)
    _nums(bk)
    for col in range(3, 8):   # パターン・OK・NG・保留・未実施の件数。右に寄せると、未実施の数が「版」の文とくっつく
        _center(bk, col)
    path = out / "DOC-T06_結合テスト成績書_00_一覧.xlsx"
    bk.finish(path, today, f"本書は{sname}の元と、テストの実行の記録から作った。")
    made.append(path)
    return made


# ---------------------------------------------------------------- 単体テスト成績書
def load_units(root: pathlib.Path) -> list[tuple[str, dict]]:
    out = []
    for p in sorted((root / "specs/unit").rglob("*.yaml")) if (root / "specs/unit").is_dir() else []:
        y = _yaml(p) or {}
        for ut in y.get("items") or []:
            if isinstance(ut, dict) and ut.get("id"):
                out.append((p.stem, ut))
    return out


def _junit_cases(path: pathlib.Path) -> list[dict]:
    """junit.xml のテスト 1 件ごとの {uts, result, test, time, message}。"""
    out = []
    for tc in ET.parse(path).getroot().iter("testcase"):
        bad = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
        skip = tc.find("skipped")
        msg = ""
        if bad is not None:
            lines = [x for x in ((bad.get("message") or "") + "\n" + (bad.text or "")).splitlines() if x.strip()]
            msg = "\n".join(EC.no_paths(EC.clean("\n".join(lines))).splitlines()[:8])
        elif skip is not None:
            msg = "飛ばした: " + (skip.get("message") or "")
        name = tc.get("name", "")
        out.append({"uts": [f"UT-{n}" for n in UT_RE.findall(name)], "result": "NG" if bad is not None else ("未実施" if skip is not None else "OK"),
                    "test": EC.scrub(f"{tc.get('classname', '')}::{name}"), "time": tc.get("time", ""), "message": EC.scrub(msg), "leak": EC.leaks(msg) or EC.leaks(name)})
    return out


def junit_results(path: pathlib.Path) -> dict[str, dict]:
    """UT → {result, test, time, message}。1 つの UT に複数のテストがあれば、いちばん悪い結果（NG・飛ばし・OK の順）。"""
    rank = ("NG", "未実施", "OK")
    out: dict[str, dict] = {}
    for tc in _junit_cases(path) if path.exists() else []:
        for uid in tc["uts"]:
            if uid not in out or rank.index(tc["result"]) < rank.index(out[uid]["result"]):
                out[uid] = {k: tc[k] for k in ("result", "test", "time", "message")}
    return out


def _other_commit(jpath: pathlib.Path, head: str) -> str:
    """結果を作った時の commit（tests/conftest.py が junit.xml の property に書く）が、回の頭と違うか分からないときの誤りの文。合えば空。"""
    made = [str(x.get("value") or "") for x in ET.parse(jpath).getroot().iter("property") if x.get("name") == "commit"]
    again = "unit-head から回し直す"
    if not made or not all(made):
        return f"junit.xml に、結果を作った時の commit が無い（回の頭と同じ版で回したか分からない。tests/conftest.py を同期で新しくし、Git の中で {again}）"
    other = sorted({m[:12] for m in made if not (m.startswith(head) or head.startswith(m))})
    return f"回の頭の commit（{head[:12]}）と、結果を作った時の commit（{'・'.join(other)}）が違う（回の頭を使い回している。{again}）" if other else ""


UNSAVED = "未確認（コミットしていない直しがある）"
RERUN = "コミットしてから unit-head と pytest を回し直す"
UNSAVED_SHOWN = 5   # 直しのあるファイルの名前を出す数


def _named(names: list[str]) -> str:
    """ファイルの名前の並び（先頭の数件と残りの件数）。無ければ空。"""
    names = [EC.scrub(x) for x in dict.fromkeys(filter(None, names))]
    more = f" ほか {len(names) - UNSAVED_SHOWN} 件" if len(names) > UNSAVED_SHOWN else ""
    return f"（{'・'.join(names[:UNSAVED_SHOWN])}{more}）" if names else ""


def unit_results(root: pathlib.Path, jpath: pathlib.Path) -> dict:
    """単体テストの判定 {got: {UT: …}, meta, errors: [文], loose: 仕様のケースに結べないテスト, unsaved: コミット前で数えなかった理由}。check も成績書もここを通る。
    OK は、今の仕様のケースの控えを持つ回の頭と、その後に回った JUnit の記録がそろったときだけ。"""
    rj, errors, why, got, loose, meta = jpath.parent / "run.json", [], "", {}, [], {}
    if not rj.exists() and not jpath.exists():   # まだ実施していない（全部が未実施。誤りではない）
        return {"got": {}, "meta": {}, "errors": [], "warns": [], "loose": [], "unsaved": ""}
    known = EC.unit_shas(root)

    def fail(msg: str, short: str) -> None:
        nonlocal why
        errors.append(msg)
        why = why or short

    try:
        meta = json.loads(rj.read_text(encoding="utf-8", errors="replace")) if rj.exists() else {}
    except ValueError as e:
        fail(f"run.json を読めない（{e}）", "回の頭を読めない")
    meta = meta if isinstance(meta, dict) else {}
    lack = [k for k in RUN_KEYS if not meta.get(k)]
    if lack:
        fail(f"回の頭 run.json に {'・'.join(lack)} が無い（pytest の前に evidence_book.py unit-head で書く）", "回の頭が無いか足りない")
    if odd := EC.head_shape(meta):
        fail(f"回の頭 run.json の {'・'.join(odd)}", "回の頭の版が決まった形でない")
    try:
        got = junit_results(jpath)
        loose = [c for c in _junit_cases(jpath) if not set(c["uts"]) & set(known)] if jpath.exists() else []
        stamps = [EC.started_at({"started": x.get("timestamp")}) for x in ET.parse(jpath).getroot().iter("testsuite")] if jpath.exists() else []
        at = EC.started_at(meta)
        if not jpath.exists():
            fail("junit.xml が無い（始めたが、テストが最後まで回っていない）", "テストの記録が無い")
        elif at is None or not stamps or any(t is None or t < at for t in stamps):
            fail("junit.xml が回の頭より前に回した物か、時刻を読めない（前の版の結果が残っている。回し直す）", "回の頭と記録の時刻が合わない")
        elif max(at, *stamps) > _clock() + LATE_OK:
            fail("回の頭か junit.xml の時刻が未来（時計の狂った PC で取った。回し直す）", "記録の時刻が未来")
        elif meta.get("commit") and (bad := _other_commit(jpath, str(meta["commit"]))):
            fail(bad, "回の頭と記録の版が合わない")
    except ET.ParseError as e:
        got = {}
        fail(f"junit.xml を読めない（{e}。途中で切れた。回し直す）", "テストの記録を読めない")
    units = meta.get("units") if isinstance(meta.get("units"), dict) else {}
    dup = [u for u, h in known.items() if not h]
    changed = [u for u, h in known.items() if h and units.get(u) != h]
    if dup:
        errors.append(f"ケースの番号が重なっている（{'・'.join(dup[:10])}。どちらの結果か分からない）")
    if changed and not why:
        errors.append(f"実施の後に仕様が変わったか、控えの無いケース {len(changed)} 件（{'・'.join(changed[:10])}。unit-head から回し直す）")
    unsaved = bool(meta.pop("dirty", False))
    head = {k: meta.pop(k, []) for k in ("dirty_files", "aside_files")}
    names, aside = ([str(x) for x in v] if isinstance(v, list) else [] for v in head.values())
    try:
        props = [x for x in ET.parse(jpath).getroot().iter("property")] if jpath.exists() else []
        unsaved |= any(x.get("name") == "dirty" for x in props)
        names += [str(x.get("value") or "") for x in props if x.get("name") == "dirty_file"]
        aside += [str(x.get("value") or "") for x in props if x.get("name") == "aside_file"]
    except ET.ParseError:
        pass
    which, which_aside = _named(names), _named(aside)
    for u, g in got.items():
        w = why or (UNSAVED if unsaved else "") or ("ケースの番号が重なっている" if u in dup else "実施の後に仕様が変わった" if u in changed else "")
        if w and g["result"] == "OK":
            got[u] = {**g, "result": "未実施", "message": w}
    lost = [c["test"] for c in loose if c["result"] == "NG"]
    if lost:
        errors.append(f"仕様のケースに結べないテストが {len(lost)} 件不合格（{'・'.join(lost[:10])}。成績書の判定に数えていない）")
    try:
        n_leak = sum(c["leak"] for c in _junit_cases(jpath)) if jpath.exists() else 0
    except ET.ParseError:
        n_leak = 0
    warns = [f"junit.xml の {n_leak} 件のテストに、伏せていない値（メール・電話・認証の情報らしい形）がある。成績書には伏せて出した。junit.xml は渡さない"] if n_leak else []
    held = sum(g.get("message") == UNSAVED for g in got.values())
    why_held = f"合格した {held} 件は、どの版の結果か決まらないので合格に数えない{which}。{RERUN}"
    if unsaved:
        warns.append(f"単体テストは{UNSAVED}。{why_held}")
    if which_aside:   # 止めも、合格から外しもしない。読むテストがあるかを人が見る
        warns.append(f"単体テストの回に、コミットしていない直しに数えなかった未追加のファイルがある{which_aside}。テストやコードが読むなら、{RERUN}")
    return {"got": got, "meta": EC.scrub(meta), "errors": errors, "warns": warns, "loose": loose, "unsaved": f"単体テストは{UNSAVED}。{why_held}" if held else ""}


def _unit_errors(root: pathlib.Path, evdir: pathlib.Path | None = None) -> list[tuple[str, str, str]]:
    """単体テストの記録があるときの誤り（check に足す）。"""
    d = (evdir or root / EVIDENCE) / UNIT_DIR
    if not ((d / "junit.xml").exists() or (d / "run.json").exists()):
        return []
    st = unit_results(root, d / "junit.xml")
    return [(lv, _where(root, d), f"単体テストの記録: {m}") for lv, k in (("error", "errors"), ("warn", "warns")) for m in st[k]]


def build_unit(root: pathlib.Path, out: pathlib.Path, today: str = "", junit: pathlib.Path | None = None) -> list[pathlib.Path]:
    units = load_units(root)
    if not units:
        return []
    jpath = junit or root / EVIDENCE / "unit/junit.xml"
    state = unit_results(root, jpath)
    got, meta, loose = state["got"], state["meta"], state["loose"]
    fns = fn_names(root)
    groups: dict[str, list[dict]] = {}
    for stem, ut in units:
        groups.setdefault(stem, []).append(ut)
    c_all = {v: 0 for v in VERDICTS}
    for _, ut in units:
        c_all[(got.get(str(ut["id"])) or {}).get("result", "未実施")] += 1
    bk = Book("単体テスト成績書", _cover("DOC-T07", f"単体テスト仕様の全ケース（{len(units)} 件・{len(groups)} 機能）",
                                         _run_text([meta]) if meta else "—（回の頭が無い）", _period([meta], zone(root)[0]) if meta else "", c_all, today,
                                         _project_name(root), [meta] if meta else []),
                 _about("DOC-T07"), "この文書は、単体テスト仕様書（DOC-T04）のケースごとに、自動テストの実行の結果を残す記録である。ケースの番号は単体テスト仕様書と同じである。")
    bk.chapter = 1
    sums, sheets = [], {}
    for i, (stem, uts) in enumerate(groups.items(), 1):
        rows, c = [], {v: 0 for v in VERDICTS}
        for ut in uts:
            g = got.get(str(ut["id"])) or {}
            v = g.get("result", "未実施")
            c[v] += 1
            tg = ut.get("target") if isinstance(ut.get("target"), dict) else {}
            rows.append([str(ut["id"]), f"{tg.get('module', '')} {tg.get('function', '')}".strip(), ut.get("technique", ""), ut.get("aspect", ""),
                         str(ut.get("expected", "")), v, g.get("test", "") or "—（テストが無い）", g.get("message", "") or "—"])
        title = f"{stem} {fns.get(stem, '')}".strip()
        bk.table(title, f"{title} の単体テストのケースごとの結果を示す。{count_text(c)}。", [
            ("ケース", 7, "id"), ("対象", 13, "text"), ("技法", 6, "short"), ("観点", 6, "short"), ("期待値", 16, "text"), ("判定", 5, "short"),
            ("テスト", 14, "text"), ("不合格の内容", 21, "text")], rows, sub=i)
        _landscape(bk)
        sheets[stem] = bk.toc[-1][1]
        sums.append([stem, DB.Link(fns.get(stem, stem), DB.sheet_ref(sheets[stem])), len(uts), c["OK"], c["NG"], c["未実施"]])
    bk.chapter = 0
    bk.table("機能ごとの結果", f"機能ごとのケースの判定の件数を示す。全体で {count_text(c_all)}。機能の名前から各シートへ移る。"
             + (f"仕様のケースに結べないテスト {len(loose)} 件（うち不合格 {sum(c['result'] == 'NG' for c in loose)} 件）は件数に入れていない。" if loose else ""),
             [("機能", 8, "id"), ("名前", 24, "link"), ("ケース", 6, "num"), ("OK", 5, "num"), ("NG", 5, "num"), ("未実施", 6, "num")], sums)
    _nums(bk)
    lst = bk.toc.pop()
    bk.toc.insert(0, lst)
    bk.wb.move_sheet(lst[1], offset=1 - bk.wb.sheetnames.index(lst[1]))
    path = out / "DOC-T07_単体テスト成績書.xlsx"
    bk.finish(path, today, "本書は単体テスト仕様の元（ケース・技法・期待値）と、自動テストの実行の結果（JUnit の形の記録）から作った。")
    return [path]


# ---------------------------------------------------------------- コマンド
# ---------------------------------------------------------------- GitHub に置く前の確かめ（レビューの指摘 11）
def attach_check(run=None, root: pathlib.Path | None = None) -> tuple[bool, str]:
    """証跡（画面・ログ・DB の記録・成績書）を、このリポジトリの Release や Actions の成果物に置いてよいか。
    公開のリポジトリでは、Release の添付は誰でも、Actions の成果物はサインインした誰でも取れる（GitHub Docs「Downloading workflow
    artifacts」: read access のある人）。非公開（private・internal）と確かめられたときだけ置く。
    公開の範囲は REST（gh_rest.api の repos/{repo} の visibility）で取る（GraphQL はクラウドのセッションで動かない）。
    取れなかったとき（権限なし・通信の失敗・空）は公開とみなして置かない。"""
    import gh_rest
    try:
        got = gh_rest.api(root or pathlib.Path("."), run or gh_rest.sh, "repos/{repo}")
        vis = str((got or {}).get("visibility") or "").strip().upper() if isinstance(got, dict) else ""
    except MemoryError:
        raise
    except Exception as e:   # gh が無い・認証が無い・通信の失敗・リポジトリが分からない
        return False, f"リポジトリの公開の範囲を確かめられない（{e}）。公開とみなし、証跡は GitHub に添えない"
    if vis in ("PRIVATE", "INTERNAL"):
        return True, f"リポジトリは {vis}。証跡を Release と Actions の成果物に置いてよい"
    return False, (f"リポジトリの公開の範囲が {vis or '不明（公開とみなす）'}。証跡は Release にも Actions の成果物にも添えない"
                   "（PJ 計画書の文書の置き場所 management.documents.place の、権限のある共有の場に置く）")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["check", "it", "unit", "unit-head", "attach-check"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--evidence", default=None, help="実行の記録の置き場所（既定 out/evidence）")
    ap.add_argument("--out", default=None, help="Excel の置き場所の根（既定 out/evidence/成績書）。この下をテストの段のフォルダに分ける")
    ap.add_argument("--feature", default=None, help="check: この feature のシナリオに結ぶシナリオだけを数える")
    ap.add_argument("--strict", action="store_true", help="check: 未実施のパターンも誤りにする")
    ap.add_argument("--junit", default=None)
    ap.add_argument("--date", default="")
    for k in EC.RUN_KEYS + ("env",):
        ap.add_argument("--" + k.replace("_", "-"), default="", help="unit-head: 回の頭の欄" + ("（既定は今の時刻）" if k == "started" else ""))
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    ev = pathlib.Path(a.evidence).resolve() if a.evidence else None
    out = pathlib.Path(a.out).resolve() if a.out else root / OUT
    today = a.date or __import__("datetime").date.today().isoformat()
    if a.cmd == "unit-head":
        try:
            print(EC.unit_head(root, {k: v for k in EC.RUN_KEYS + ("env",) if (v := getattr(a, k) or (EC._now() if k == "started" else ""))}))
        except ValueError as e:
            print(e)
            return 1
        return 0
    if a.cmd == "attach-check":
        ok, msg = attach_check(root=root)
        print(msg)
        return 0 if ok else 1
    if a.cmd == "check":
        probs = check(root, a.strict, pathlib.Path(a.feature) if a.feature else None, ev)
        for lv, where, msg in probs:
            print(f"[{'誤り' if lv == 'error' else '注意'}] {where}: {msg}")
        errs = sum(1 for lv, _, _ in probs if lv == "error")
        res = results(root, load_spec(root), load_runs(ev or root / EVIDENCE))
        print(f"エビデンスの検査: 誤り {errs} 件。パターンの判定 {count_text(counts(res))}")
        return 1 if errs else 0
    old = sorted(p.name for p in out.glob("DOC-T0*.xlsx")) if out.is_dir() else []
    if a.cmd == "it":
        made = build_it_levels(root, out, today, ev)
        split = level_split(root)
        for tid, ifs in split.get("moved") or []:   # 前の版の形。止めない
            print(f"注意: {SPEC} の {tid} は外部 IF（{'・'.join(ifs)}）を通るので、外部結合の成績書に入れた"
                  f"（{TESTS}/{LC.SOURCE['外部結合']} に移すとよい）")
        rspec = load_spec(root)
        errs = [(f["level"], f["where"], f["msg"]) for f in inspect(root, rspec, load_runs(ev or root / EVIDENCE)) if f["level"] == "error" and f["why"]]
        errs = [("error", TESTS, m) for m in split.get("errors") or []] + errs   # 同じ番号が 2 つの段にあると、片方の段の冊から消える
    else:
        jpath = pathlib.Path(a.junit) if a.junit else root / EVIDENCE / UNIT_DIR / "junit.xml"
        errs = [("error", str(jpath.parent), m) for m in unit_results(root, jpath)["errors"]] if load_units(root) else []
        made = build_unit(root, out / (level_folder(doc_level("DOC-T07")) or "単体"), today, pathlib.Path(a.junit) if a.junit else None)
    for p in made:
        print(p)
    if not made:
        print(f"{'結合テストのシナリオ' if a.cmd == 'it' else '単体テストのケース'}が 0 件。成績書は作らなかった（原本の場所を確かめる）")
        return 1
    for p in stale_books(root, out) if a.cmd == "it" else []:
        print(f"注意: 前の名前の成績書が残っている（{p}）。今の原本に無い名前なので、要らなければ片付ける")
    if old:   # 段のフォルダに分ける前（0.9 より前）の置き場所。Git に入れない所なので #106 の移し替えは見ない
        print(f"注意: 前の置き場所（{out} の直下）に成績書が {len(old)} 冊残っている。作り直した物は段のフォルダにある。"
              f"前の物は要らなければ消す（{'、'.join(old[:5])}{' ほか' if len(old) > 5 else ''}）")
    for _, where, m in errs[:20]:
        print(f"[誤り] {where}: {m}")
    if errs:
        print(f"記録の誤り {len(errs)} 件。誤りのある記録は OK にしていない（全部は check で見る）")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
