#!/usr/bin/env python3
"""stage_report — テスト結果報告書（DOC-T21。テストの段 1 つで 1 ファイル）の下書き・件数の集計・検査・Excel。

段を終えてよいかを発注元と開発側が判断するための文書である。人が書くのは判定・根拠・受け入れた人・教訓だけで、
終了基準は全体テスト計画から、実施と合格の数は実行の記録から出す（同じ値を二重に持たない）。

原本:
  docs/00-project/test-results.yaml   段ごとの判定（人が書く。形は req-docs の schemas.md）
  docs/00-project/test-counts.yaml    実行の記録から集計した件数（collect が書く。手で直すと検査で落ちる）
  docs/01-requirements/04-plan/test-plan.yaml   段と終了基準・不具合の重要度

  uv run python tools/stage_report.py init       # 計画の段と終了基準から下書きを起こす（ある原本は変えない）
  uv run python tools/stage_report.py collect    # 実行の記録（tools/evidence_book.py と同じ out/evidence/）から件数を書く
  uv run python tools/stage_report.py check      # 検査（TR1〜TR6）。エラーがあれば 1 で終わる

検査:
  TR1 計画に無い段・終了基準の全件に結果と根拠が無い
  TR2 満たさない基準があるのに合格・受け入れた人と日の無い条件付き合格・判定した人と日が無い
  TR1 どのテストの段か決まらない（名前が原本の段の名前でなく、test_level も無い）
  TR3 件数が未集計・手で書き換えた・大小が合わない・実行の記録か今の仕様と 1 件ずつ照らして違う（単体と結合は手で書いた件数を通さない）
      手で数えた段（総合・受入）・違う版の結果が混ざる段は、止めずに 1 行で知らせる（警告）
  TR4 不具合が未集計・外部の台帳で数えた記録の欠け・外部とこちらの台帳の混在・ツールの名前の二重
  TR5 残る不具合に業務への影響・回避策・受け入れた人と日が無い
  TR6 不具合が 0 件なのに、疑って確かめた記録が無い（警告）
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402
import wbs_phases as WPH  # noqa: E402

FILE = "docs/00-project/test-results.yaml"
COUNTS = "docs/00-project/test-counts.yaml"
PLAN = "docs/01-requirements/04-plan/test-plan.yaml"
KICKOFF = "docs/00-project/kickoff.yaml"      # PJ 開始前の取り決め（tools/kickoff.py）。使うツールの名前の正
SOURCES = ["こちらの台帳", "外部の台帳"]
OWN, OUTSIDE = SOURCES
VERDICTS = ["合格", "条件付き合格", "不合格"]
PASSED = VERDICTS[:2]
RESULTS = ["満たす", "満たさない", "未確認"]
MET = RESULTS[0]
LISTS = {"stage_verdict": {"label": "段の判定", "values": VERDICTS}, "exit_result": {"label": "終了基準の結果", "values": RESULTS},
         "defect_source": {"label": "不具合の台帳", "values": SOURCES}}
AUTO, AUTO_DEFECTS, BY_HAND = "実行の記録から集計", "不具合の台帳から集計", "手で記入"
WHERE_KEYS = {"place": "数えた場所", "counted_on": "数えた日", "counted_by": "数えた人"}
DEFECT_KEYS = {"place": "台帳の場所", "counted_on": "数えた日", "counted_by": "数えた人", "counts": "重要度ごとの件数"}
REMAIN_KEYS = {"defect": "不具合の番号", "impact": "業務への影響", "workaround": "回避策", "accepted_by": "受け入れた人", "accepted_on": "受け入れた日"}
UNCOUNTED = "未集計"
MOVING = "移行テスト"   # 目録の test_level にあり、フェーズの原本では「移行」の段
UNIT = "単体テスト"   # 単体テストの記録（out/evidence/unit/junit.xml）で数える段（成績書 DOC-T07 の test_level と同じ）
HEAD = """# テスト結果報告書（DOC-T21）の原本。人が書くのは判定・根拠・受け入れた人・教訓だけ。
# 終了基準の文は全体テスト計画、実施と合格の数は実行の記録（stage_report.py collect）から出すので、ここに写さない。
"""


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _rows(v) -> list[dict]:
    return [r for r in v or [] if isinstance(r, dict)] if isinstance(v, list) else []


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _load(root: pathlib.Path, rel: str) -> dict | None:
    p = root / rel
    if not p.exists():
        return None
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    return d if isinstance(d, dict) else {}


def _dump(d) -> str:
    return yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=1000)


def exit_items(level: dict) -> list[str]:
    """段の終了基準を 1 件ずつに分ける。並びならそのまま、文なら句点と改行で分ける。"""
    v = level.get("exit")
    parts = v if isinstance(v, list) else re.split(r"[。\n]", _s(v))
    return [_s(x) for x in parts if _s(x)]


# ---------------------------------------------------------------- 件数
class Counts(dict):
    """段の件数。rows は 1 件ずつの {id, verdict, sha（仕様の文の控え）}、heads は数えた回の頭の控え、versions は結果の版。"""
    rows: list[dict] = []
    heads: dict[str, str] = {}
    versions: list[str] = []


def test_levels(root: pathlib.Path) -> list[str]:
    """段に書ける決まった値（test_level）: フェーズの原本のテストの段の名前と、移行テスト。"""
    return [p["name"] for p in WPH.load_phases(root) if p.get("test")] + [MOVING]


def level_names(root: pathlib.Path, level: str, value=None) -> tuple[list[str], str]:
    """段の名前 → 原本のテストの段（決まった値）と、決まらないときの誤りの文。似た名前からは推し量らない（K183。「結合試験」を黙って外すと、手で書いた件数が通る）。
    名前が原本の名前・別名か「結合テスト」（内部と外部の 2 つ）ならそのまま決まる。ほかの名前は、原本の段の test_level に決まった値を書く。"""
    phases, known = WPH.load_phases(root), test_levels(root)
    alias = {a: p["name"] for p in phases if p.get("test") for a in [p["name"], *(p.get("aliases") or [])]} | {MOVING: MOVING}
    both = [n for n in known if n.endswith("結合テスト")]
    said = [alias[level]] if level in alias else both if level == "結合テスト" else []
    if value is None:
        value = next((r.get("test_level") for r in _rows((_load(root, FILE) or {}).get("stages")) if _s(r.get("level")) == level), None)
    got = [_s(x) for x in (value if isinstance(value, list) else [value]) if _s(x)]
    how = f"この段に `test_level: 内部結合テスト` のように書く（書ける値: {'・'.join(known)}。2 つにまたがる段は [ ] で並べる）"
    if odd := [x for x in got if x not in known]:
        return [], f"test_level の {'・'.join(odd)} は決まった値でない。{how}"
    if not got:
        return (said, "") if said else ([], f"段の名前「{level}」からは、どのテストの段か決まらない（段によって、件数の数え方が違う）。{how}")
    if said and set(said) != set(got) or any(w in level and not any(w in x for x in got) for w in ("単体", "結合")):
        return [], f"段の名前「{level}」と test_level の {'・'.join(got)} が合わない。{how}"
    if 0 < sum(n in by_record(known) for n in got) < len(got) or UNIT in got and len(got) > 1:
        return [], f"test_level の {'・'.join(got)} は数え方が違うので、1 つの段にまとめられない（段を分ける）"
    return [n for n in known if n in got], ""


def by_record(names: list[str]) -> list[str]:
    """件数を必ず実行の記録から出す段（単体と結合）。総合・受入・移行は人がするテストなので、場所・日・人を添えた手書きを認める。"""
    return [n for n in names if n == UNIT or n.endswith("結合テスト")]


def _parts(root: pathlib.Path, level: str) -> list[str]:
    """実行の記録で数える段（単体テスト・内部結合・外部結合）。手で数える段と、決まらない段は空。"""
    return [UNIT if n == UNIT else n.removesuffix("テスト") for n in by_record(level_names(root, level)[0])]


def record_counts(root: pathlib.Path, level: str) -> dict | None:
    """実行の記録から数えた件数。記録で数えない段・その段の記録がまだ無い案件は None。判定は成績書（tools/evidence_book.py）と同じ関数で出す。
    シナリオは段ごとに読む（段を渡さずに読むと、内部結合と外部結合の両方に全部の件数が入り、二重になる）。"""
    parts = _parts(root, level)
    if not parts:
        return None
    try:
        import evidence_book as EB
    except ImportError:
        return None
    got, used, rows, heads, vers = [], [], [], {}, []
    runs = EB.load_runs(root / EB.EVIDENCE) if parts != [UNIT] else []
    for lv in parts:
        if lv == UNIT:
            path = root / EB.EVIDENCE / EB.UNIT_DIR / "junit.xml"
            st = EB.unit_results(root, path) if path.exists() else {"got": {}, "meta": {}}
            done = {str(ut["id"]): (st["got"].get(str(ut["id"])) or {}).get("result", "未実施") for _, ut in EB.load_units(root)}
            units = EB.load_units(root)
            got += [done[str(ut["id"])] for _, ut in units]
            rows += [{"id": str(ut["id"]), "verdict": done[str(ut["id"])], "at": _s(st["meta"].get("started"))} for _, ut in units]
            if path.exists():
                used.append(EB.UNIT_DIR)
                heads[EB.UNIT_DIR] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
                vers += [_version(st["meta"])]
            continue
        spec = EB.load_spec(root, lv)
        ids = {str(it["id"]) for it in spec}
        mine = [r for r in runs if spec and ("records" not in r or r.get("clouded") or any(str(x.get("it")) in ids for x in r["records"]))]   # 読めない回は、どの段の回か分からないので入れる
        used += [_s(r["name"]) for r in mine]
        heads |= {_s(r["name"]): _head(r) for r in mine}
        res = EB.results(root, spec, runs) if spec else {}
        got += [r["verdict"] for r in res.values()]
        rows += [{"id": " ".join(k), "verdict": r["verdict"], "at": _s((r["run"] or {}).get("started"))} for k, r in res.items()]
        vers += [_version(r["run"]) for r in res.values() if r["run"] and r["verdict"] in ("OK", "NG")]
    if not used or not got:
        return None
    n = {k: got.count(k) for k in ("OK", "NG", "保留")}
    c = Counts(planned=len(got), done=n["OK"] + n["NG"], ok=n["OK"], ng=n["NG"], hold=n["保留"], runs=list(dict.fromkeys(used)))
    c.rows, c.heads, c.versions = rows, heads, sorted(set(filter(None, vers)))
    return c


def _head(run: dict) -> str:
    """回の控え（頭と記録の全部）。同じ名前の別の回・後から足した記録を、集計した回と取り違えない。"""
    if "dir" not in run:
        return ""
    return hashlib.sha256(b"\0".join(p.read_bytes() if (p := run["dir"] / f).is_file() else b"" for f in ("run.json", "results.jsonl"))).hexdigest()[:16]


def _version(meta: dict) -> str:
    return "・".join(x for x in (_s(meta.get("spec_tag")), _s(meta.get("commit"))) if x)


def _judge_sha(item: dict, pattern: dict) -> str:
    """判定を変える欄の控え。仕様の文のほかに、回答待ち（pending）と取る物（evidence）も入れる。文だけだと、集計の後に回答待ちを足しても、
    記録の無い PC では前の合格のままになる。"""
    import evidence_capture as EC
    more = [item.get("pending") or None, pattern.get("pending") or None, pattern.get("evidence") or None]
    return hashlib.sha256(json.dumps([EC.spec_sha(item, pattern), more], ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _later(*stamps: str) -> str:
    """時刻（時差つき）のうち、いちばん後の物。読めない物は数えない。"""
    import evidence_capture as EC
    return max((x for x in stamps if x and EC.started_at({"started": x})), key=lambda x: EC.started_at({"started": x}), default="")


def _with_last(rows: list[dict], before: dict | None) -> list[dict]:
    """1 件ずつの控えに、前に集計した回の方が新しいときだけ、その時刻（last）を付ける。NG の回を除いて集計し直すと、前の回の OK に黙って戻るため。"""
    had = {_s(r.get("id")): _later(_s(r.get("last")), _s(r.get("at")) if r.get("verdict") in ("OK", "NG", "保留") else "") for r in _rows((before or {}).get("items"))}
    return [{**r, **({"last": had[r["id"]]} if had.get(r["id"]) and _later(had[r["id"]], r["at"]) != r["at"] else {})} for r in rows]


def _spec_now(root: pathlib.Path, level: str) -> tuple[dict[str, str], set[str]]:
    """今の仕様の {番号: 文の控え} と、そのうち本物の相手で済んでいない外部結合の番号。"""
    import evidence_book as EB
    import evidence_capture as EC
    now: dict[str, str] = {}
    ran = EB.ran_states(root)
    for lv in _parts(root, level):
        if lv == UNIT:
            now |= EC.unit_shas(root)
        else:
            now |= {f"{it['id']} {p['id']}": _judge_sha(it, p) for it in EB.load_spec(root, lv) for p in it["patterns"]}
    return now, {k for k in now if k in ran and ran[k] != "済み"}


GUIDE = ".claude/skills/build-loop/references/evidence.md"
COLLECT = "`uv run python tools/stage_report.py collect`"
UNDO = f"すぐに直せないときは、{FILE} のこの段の `verdict` を `\"\"` に戻す（未判定になり、検査は通る。ほかの欄は残してよい）"


def _next(*steps: str) -> str:
    """誤りの文の終わりに付ける、次に打つ物（文だけを読んで抜けられるように。最後の手は、いつも未判定に戻すこと）。"""
    return "。次に打つ物: " + " ".join(f"({i}) {s}。" for i, s in enumerate([*steps, UNDO], 1))


def _some(ids) -> str:
    ids = sorted(ids)
    return "・".join(ids[:5]) + (f" ほか {len(ids) - 5} 件" if len(ids) > 5 else "")


def check_records(root: pathlib.Path, doc: dict, counts: dict[str, dict]) -> list[tuple[str, str, str, str]]:
    """合格・条件付き合格にした段の件数を、今の仕様と 1 件ずつ、手元にある実行の記録と全部照らす。手で書いた件数や、集計の後に変わった物を通さない。
    記録（out/evidence/）は Git に入らないので、記録の無い PC でも、仕様の側は必ず照らす。"""
    import evidence_book as EB
    out = []
    for st in _rows(doc.get("stages")):
        name = _s(st.get("level"))
        if _s(st.get("verdict")) not in PASSED:
            continue
        say = lambda msg, *steps, code="TR3": out.append(("error", code, f"{FILE} {name}", msg + _next(*steps)))   # noqa: E731, B023
        names, unclear = level_names(root, name, st.get("test_level") or "")
        if unclear:
            say(unclear, "上の値を書く", f"単体と結合の段は、{COLLECT} で集計する", code="TR1")
            continue
        if not by_record(names):
            out += _by_hand(st, name)
            continue
        if twice := [m for m in EB.level_split(root).get("errors") or [] if "両方" in m]:
            say(f"同じ番号のシナリオが 2 つの段にある（{twice[0]}）。どちらの結果か分からない", "片方に別の番号を付ける", "その番号で取り直す", COLLECT)
            continue
        rec, live, (now, left) = counts.get(name), record_counts(root, name), _spec_now(root, name)
        if rec is None:
            take = [f"テストを回して、記録を out/evidence/ に取る（取り方は {GUIDE}）"] if not live else []
            drop = ["この段の `counts` を消す"] if st.get("counts") else []
            say("実行の記録から集計した件数が無い（単体と結合の段は、手で書いた件数では合格にできない）", *take, COLLECT, *drop)
            continue
        if not now and not _rows(rec.get("items")):   # 仕様の原本を持たない案件。照らす物が無い
            continue
        old = {_s(r.get("id")): r for r in _rows(rec.get("items"))}
        changed = {k for k in now if k in old and (old[k].get("sha") != now[k] or not now[k])}
        if not old:
            say("集計に 1 件ずつの控えが無い（前の版の道具で集計した。今の仕様と照らせない）", f"実行の記録のある PC で {COLLECT}")
        elif len(old) != rec.get("planned") or sum(r.get("verdict") == "OK" for r in old.values()) != rec.get("ok"):
            say("集計した件数と、1 件ずつの控えの数が合わない（手で書き換わっている）", COLLECT)
        elif set(old) != set(now):
            say(f"集計の後に仕様の番号が変わった（仕様に足した: {_some(set(now) - set(old)) or 'なし'}。仕様から消えた: {_some(set(old) - set(now)) or 'なし'}）",
                "変わった番号のテストを今の仕様で取り直す", COLLECT)
        elif changed:
            say(f"集計の後に仕様の文か、回答待ち・取る物（pending・evidence）の欄が変わった（{_some(changed)}。前の結果は、今の仕様を確かめた物でない）", "変わった番号のテストを今の仕様で取り直す", COLLECT)
        elif fake := {k for k in left if old[k].get("verdict") == "OK"}:
            say(f"本物の相手で済んでいないのに、集計では合格になっている（{_some(fake)}）", "本物の相手と回し、相手と日と結果を外部結合テストの原本（ran）に書く", COLLECT)
        elif back := {k for k, r in old.items() if r.get("verdict") == "OK" and r.get("last")}:
            say(f"前に集計した回より古い回の結果で合格になっている（{_some(back)}。後の回の記録が無くなった）",
                "後の回のフォルダを out/evidence/ に戻すか、その番号のテストを今の版で取り直す", COLLECT)
        elif live and (new := {n for n, h in getattr(live, "heads", {}).items() if (rec.get("heads") or {}).get(n) != h}):
            say(f"集計に入っていない実行の記録が手元にある（{_some(new)}。集計は合格 {rec.get('ok')} 件・手元の記録は合格 {live['ok']} 件）", COLLECT)
        elif live and set(map(_s, rec.get("runs") or [])) <= set(live["runs"]) and any(rec.get(k) != v for k, v in live.items()):
            say(f"集計の後に実行の記録の判定が変わった（集計は合格 {rec.get('ok')} 件・今の記録は合格 {live['ok']} 件）", COLLECT)
        elif len(vers := rec.get("versions") or []) > 1:
            out.append(("warn", "TR3", f"{FILE} {name}", f"違う版の結果が {len(vers)} つ混ざる（{'、'.join(map(_s, vers))}）。直した後に、前の版で済んだ物も取り直すかを決める"))
    return out


def source_text(c: dict) -> str:
    """手で数えた件数の出どころ（場所・日・人）。1 つでも欠ける・日が日付でなければ空。"""
    got = {k: "、".join(map(_s, v)) if isinstance(v := c.get(k), list) else _s(v) for k in WHERE_KEYS}
    return "・".join(got.values()) if all(got.values()) and _is_day(got["counted_on"]) else ""


def _is_day(v: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) and dt.date.fromisoformat(v))
    except ValueError:
        return False


def _by_hand(st: dict, name: str) -> list[tuple[str, str, str, str]]:
    """手で数える段（総合・受入・移行）。出どころがそろえば 1 行で知らせる。欠けは check_doc が言い、ここは日の書き方を見る。"""
    c = st.get("counts") if isinstance(st.get("counts"), dict) else {}
    if src := source_text(c):
        return [("warn", "TR3", f"{FILE} {name}", f"件数は手で記入（{src}）。実行の記録から数えた物ではない")]
    if (day := _s(c.get("counted_on"))) and not _is_day(day):
        return [("error", "TR3", f"{FILE} {name}", f"実施と合格の数の、数えた日（{day}）が日付（2028-02-16 の形）でない" + _next("counted_on に日付を書く"))]
    return []


def _digest(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def counted(root: pathlib.Path) -> tuple[dict[str, dict], str]:
    """集計した件数（段 → 件数）と、手で変えた跡の説明（無ければ空）。"""
    d = _load(root, COUNTS)
    if d is None:
        return {}, ""
    rows = _rows(d.get("levels"))
    bad = "" if _digest(rows) == _s(d.get("digest")) else f"{COUNTS} の件数が手で書き換わっている（stage_report.py collect で作り直す）"
    return {_s(r.get("level")): r for r in rows}, bad


def own_defects(root: pathlib.Path) -> dict[str, list[dict]] | None:
    """こちらの不具合の台帳から数えた件数（段 → 重要度ごとの行）。台帳は後でやること 86 で作る。それまでは None（未集計）。"""
    return None


# ---------------------------------------------------------------- 検査
def check_doc(doc: dict, plan: dict, counts: dict[str, dict], kickoff: dict | None = None,
              own: dict[str, list[dict]] | None = None, held: dict[str, str] | None = None) -> list[tuple[str, str, str, str]]:
    """[(level, code, where, msg)]。判定を書いた段だけ、中身の抜けをエラーにする。held は、段ごとの「記録はあるが数えていない理由」。"""
    out: list[tuple[str, str, str, str]] = []
    err = lambda code, w, msg: out.append(("error", code, w, msg))   # noqa: E731
    levels = {_s(x.get("name")): x for x in _rows(plan.get("levels"))}
    severity = [_s(x.get("level")) for x in _rows((plan.get("defects") or {}).get("severity")) if _s(x.get("level"))]
    source = _s(doc.get("defect_source"))
    if source not in SOURCES:
        err("TR4", FILE, f"defect_source（不具合の台帳）が {'・'.join(SOURCES)} のどちらでもない")
    if own and source == OUTSIDE:
        err("TR4", FILE, f"{OUTSIDE}を選んでいるのに{OWN}に不具合の行がある（1 つの案件で台帳を混ぜない）")
    outside_used = False
    warn = lambda code, w, msg: out.append(("warn", code, w, msg))   # noqa: E731
    stages = _rows(doc.get("stages"))
    for name in {_s(x.get("level")) for x in stages if _s(x.get("verdict"))}:
        if (n := sum(_s(x.get("level")) == name for x in stages)) > 1:   # 後の行が前の行を黙って置き換える
            err("TR1", f"{FILE} {name}", f"同じ段の行が {n} つある（1 つの段は 1 行にする）")
    for st in stages:
        name = _s(st.get("level"))
        w = f"{FILE} {name or '段の名前なし'}"
        if name not in levels:
            err("TR1", w, "全体テスト計画に無い段")
            continue
        ext = st.get("external_defects") if isinstance(st.get("external_defects"), dict) else None
        outside_used |= ext is not None
        if ext is not None and source == OWN:
            err("TR4", w, f"{OWN}を選んでいるのに、外部の台帳で数えた記録がある（1 つの案件で台帳を混ぜない）")
        if ext is not None and "tool" in ext:
            err("TR4", w, f"ツールの名前は PJ 開始前の取り決め（{KICKOFF} の tools.pm.name）に書く。ここには書かない")
        if name in counts and st.get("counts"):
            err("TR3", w, "実行の記録から数えた段の件数を、原本に手で書いている（counts を消す）。次に打つ物: (1) この段の `counts` を `null` に戻す")
        verdict = _s(st.get("verdict"))
        if not verdict:
            continue
        if verdict not in VERDICTS:
            err("TR2", w, f"判定「{verdict}」が {'・'.join(VERDICTS)} のどれでもない")
            continue
        for k, label in (("judged_on", "判定した日"), ("judged_by", "判定した人")):
            if not _s(st.get(k)):
                err("TR2", w, f"{label}が無い")
        _check_exit(st, exit_items(levels[name]), verdict, w, err)
        if verdict not in PASSED:
            continue
        _check_counts(st, counts.get(name), verdict, w, err, warn, (held or {}).get(name, ""))
        rows = _check_defects(ext, own, name, source, severity, w, err)
        if rows is not None:
            _check_remaining(st, sum(r["open"] for r in rows), w, err)
            if not sum(r["total"] for r in rows) and not _s(st.get("zero_check")):
                out.append(("warn", "TR6", w, "不具合が 0 件。テストが届いていない疑いをどう確かめたか（zero_check）を書く"))
    if outside_used and kickoff is not None:
        tools = kickoff.get("tools") if isinstance(kickoff.get("tools"), dict) else {}
        if not _s((tools.get("pm") or {}).get("name")):
            out.append(("warn", "TR4", KICKOFF, "外部の台帳で不具合を数えているのに、使うツール（tools.pm.name）が決まっていない"))
    return out


def _check_exit(st: dict, items: list[str], verdict: str, w: str, err) -> None:
    got = {r.get("num"): r for r in _rows(st.get("exit"))}
    nums = [r.get("num") for r in _rows(st.get("exit"))]
    for no in sorted({n for n in nums if nums.count(n) > 1}, key=str):
        err("TR1", w, f"終了基準の番号 {no} が {nums.count(no)} 行ある（1 件は 1 行にする）")
    if not items and verdict in PASSED:
        err("TR1", w, f"全体テスト計画のこの段に終了基準が無いのに{verdict}にしている（終了基準を先に決める。{PLAN} の levels の exit）")
    for no in sorted((n for n in got if n not in range(1, len(items) + 1)), key=str):
        err("TR1", w, f"終了基準 {no} は計画に無い（計画は {len(items)} 件）")
    for no, text in enumerate(items, 1):
        r = got.get(no) or {}
        res = _s(r.get("result"))
        if res not in RESULTS:
            err("TR1", w, f"終了基準 {no}「{text}」の結果が無い（{'・'.join(RESULTS)}）")
            continue
        if not _s(r.get("evidence")):
            err("TR1", w, f"終了基準 {no}「{text}」の根拠が無い")
        if res == MET:
            continue
        if verdict == "合格":
            err("TR2", w, f"終了基準 {no}「{text}」が{res}なのに合格にしている（条件付き合格か不合格にする）")
        elif verdict in PASSED:
            for k, label in (("reason", "残したまま進める理由"), ("accepted_by", "受け入れた人"), ("accepted_on", "受け入れた日")):
                if not _s(r.get(k)):
                    err("TR2", w, f"終了基準 {no}「{text}」が{res}のまま進めるのに、{label}が無い")


def unpassed(c: dict) -> tuple[int, str]:
    """計画のうち合格していない件数と、その内訳の文。"""
    ng = c["ng"] if _int(c.get("ng")) else c["done"] - c["ok"]
    hold = c["hold"] if _int(c.get("hold")) else 0
    return c["planned"] - c["ok"], f"未実施 {c['planned'] - c['done'] - hold}・不合格 {ng}・保留 {hold}"


def _check_counts(st: dict, rec: dict | None, verdict: str, w: str, err, warn, held: str = "") -> None:
    c = rec or (st.get("counts") if isinstance(st.get("counts"), dict) else None)
    if not c:
        err("TR3", w, f"実施と合格の数が{UNCOUNTED}（単体と結合の段は実行の記録から集計する。総合・受入の段は counts に数えた場所・日・人と件数を書く）{_next(COLLECT)}")
        return
    if rec is None:
        for k, label in WHERE_KEYS.items():
            if not _s(c.get(k)):
                err("TR3", w, f"実施と合格の数に、{label}が無い{_next(f'counts の {k} に{label}を書く')}")
    text = [k for k in ("planned", "done", "ok", "ng", "hold") if c.get(k) not in (None, "") and not _int(c[k])]
    if text:
        err("TR3", w, f"実施と合格の数（{'・'.join(text)}）は、引用符を付けずに 0 以上の数で書く{_next('counts の数を直す')}")
    elif not all(_int(c.get(k)) for k in ("planned", "done", "ok")):
        err("TR3", w, f"計画・実施・合格の数（planned・done・ok）がそろっていない{_next('counts に 3 つとも書く')}")
    elif not c["ok"] <= c["done"] <= c["planned"]:
        err("TR3", w, f"数が合わない（計画 {c['planned']}・実施 {c['done']}・合格 {c['ok']}）{_next('数え直して counts を直す')}")
    elif not c["planned"]:
        err("TR3", w, f"計画の件数が 0 件なのに{verdict}にしている（テストを数えてから判定する）{_next('仕様のテストを数える', COLLECT)}")
    elif verdict == "合格" and c["ok"] < c["planned"]:
        left, detail = unpassed(c)
        why = st.get("unpassed") if isinstance(st.get("unpassed"), dict) else {}
        if why.get("count") == left and _s(why.get("reason")):
            warn("TR3", w, f"合格していないテストが {left} 件ある（{detail}）。扱い: {_s(why['reason'])}" + (f"。{held}" if held else ""))
        elif held:   # 回し直せば数えられる。理由を書いて抜ける方は案内しない
            err("TR3", w, f"合格していないテストが {left} 件ある（{detail}）のに合格にしている。{held}{_next(f'コミットしてから unit-head と pytest を回し直し、{COLLECT}')}")
        else:
            err("TR3", w, f"合格していないテストが {left} 件ある（{detail}）のに合格にしている（unpassed に件数 count と扱いの理由 reason を書くか、条件付き合格か不合格にする）{_next(f'残りを回して取り直し、{COLLECT}', 'または unpassed に count と reason を書く')}")


def _check_defects(ext, own, name: str, source: str, severity: list[str], w: str, err) -> list[dict] | None:
    """重要度ごとの件数の行。数えていない・そろっていなければ None。"""
    if source == OUTSIDE:
        if ext is None:
            err("TR4", w, f"不具合の件数が{UNCOUNTED}（外部の台帳で数え、external_defects に書く）")
            return None
        missing = [label for k, label in DEFECT_KEYS.items() if not ext.get(k)]
        if missing:
            err("TR4", w, f"外部の台帳で数えた記録に、{'・'.join(missing)}が無い（全部そろうまで合格にできない）")
            return None
        rows = _rows(ext.get("counts"))
    elif own and name in own:
        rows = own[name]
    else:
        err("TR4", w, f"不具合の件数が{UNCOUNTED}")
        return None
    lost = [x for x in severity if x not in {_s(r.get("severity")) for r in rows}]
    if lost:
        err("TR4", w, f"重要度「{'・'.join(lost)}」の件数が無い（0 件なら 0 と書く）")
        return None
    text = [_s(r.get("severity")) for r in rows if any(r.get(k) not in (None, "") and not _int(r[k]) for k in ("total", "open"))]
    if text:
        err("TR4", w, f"重要度「{'・'.join(text)}」の件数（total・open）は、引用符を付けずに 0 以上の数で書く")
        return None
    bad = [_s(r.get("severity")) for r in rows if not (_int(r.get("total")) and _int(r.get("open")) and r["open"] <= r["total"])]
    if bad:
        err("TR4", w, f"重要度「{'・'.join(bad)}」の件数が合わない（総数 total と残り open。残りは総数まで）")
        return None
    return rows


def _check_remaining(st: dict, left: int, w: str, err) -> None:
    rows = _rows(st.get("remaining"))
    n = sum(r["count"] if _int(r.get("count")) else 1 for r in rows)
    if n != left:
        err("TR5", w, f"残る不具合は {left} 件なのに、扱いを書いた不具合は {n} 件")
    for r in rows:
        if r.get("count") not in (None, "") and not _int(r["count"]):
            err("TR5", w, f"残る不具合 {_s(r.get('defect')) or '（番号なし）'} の件数 count は、引用符を付けずに 0 以上の数で書く")
        miss = [label for k, label in REMAIN_KEYS.items() if not _s(r.get(k))]
        if miss:
            err("TR5", w, f"残る不具合 {_s(r.get('defect')) or '（番号なし）'} に、{'・'.join(miss)}が無い")


def check(root: pathlib.Path) -> list[tuple[str, str, str, str]]:
    doc = _load(root, FILE)
    if doc is None:
        return []
    counts, bad = counted(root)
    why = unit_held(root)
    held = {name: why for name in (_s(x.get("level")) for x in _rows(doc.get("stages"))) if why and UNIT in _parts(root, name)}
    out = check_doc(doc, _load(root, PLAN) or {}, counts, _load(root, KICKOFF), own_defects(root), held)
    return ([("error", "TR3", COUNTS, bad)] if bad else []) + out + check_records(root, doc, counts)


def unit_held(root: pathlib.Path) -> str:
    """手元の単体テストの記録に、コミット前なので数えていない合格があるときの、ファイルの名前と直し方。無ければ空。"""
    import evidence_book as EB
    path = root / EB.EVIDENCE / EB.UNIT_DIR / "junit.xml"
    return EB.unit_results(root, path)["unsaved"] if path.exists() else ""


def uncounted(root: pathlib.Path) -> list[tuple[str, int, bool, bool]]:
    """仕様か実行の記録があるのに、計画のどの段も数えない単体・結合の段 [(段, 仕様の件数, 記録があるか, NG があるか)]。段の名前でなく、数える段の有無で見る。"""
    names = [_s(x.get("name")) for x in _rows((_load(root, PLAN) or {}).get("levels"))]
    have = {x for n in names for x in level_names(root, n)[0]}
    lost = [lv for lv in by_record(test_levels(root)) if lv not in have]
    if not names or not lost:
        return []
    import evidence_book as EB
    runs, out = EB.load_runs(root / EB.EVIDENCE), []
    for lv in lost:
        if lv == UNIT:
            units, path = EB.load_units(root), root / EB.EVIDENCE / EB.UNIT_DIR / "junit.xml"
            got = [x["result"] for x in EB.unit_results(root, path)["got"].values()] if path.exists() else []
            out.append((lv, len(units), path.exists(), "NG" in got))
            continue
        spec = EB.load_spec(root, lv.removesuffix("テスト"))
        ids = {str(it["id"]) for it in spec}
        ran = any(str(x.get("it")) in ids for r in runs for x in r.get("records") or [])
        out.append((lv, sum(len(it["patterns"]) for it in spec), ran, ran and any(r["verdict"] == "NG" for r in EB.results(root, spec, runs).values())))
    return [x for x in out if x[1] or x[2]]


def check_plan(root: pathlib.Path) -> list[tuple[str, str, str, str]]:
    """単体・結合の仕様や記録を数える段が、計画にあるか。無いと、不合格の記録があっても誰も見ない。仕様だけの間は、報告書を起こしてから言う。
    あわせて、大日程のどのフェーズにも当たらないテストの段を知らせる（フェーズの完了まで待つと、その段の終わりを見るフェーズが後ろに回る）。"""
    import phase_close as PC
    begun = (root / FILE).is_file()
    loose = [("warn", "TR3.段", f"{PLAN} {name}", f"このテストの段は、大日程のどのフェーズにも当たらない（このままだと、この段が済んだかを確かめるフェーズが無い）。"
              f"{PC.PLAN} の大日程の、この段が終わるフェーズの行に `test_level: [{', '.join(level_names(root, name)[0] or [name])}]` のように書く")
             for name in PC.unplaced_levels(root)]
    return loose + [("error", "TR3", PLAN, f"{lv}の{'実行の記録' if ran else '仕様'}があるのに、計画に数える段が無い（仕様 {n} 件{'。不合格の記録がある' if ng else ''}）"
             + _next(f"{PLAN} の levels に {lv} の段を足す", f"段の名前が決まった名前でなければ、{FILE} のその段に `test_level: {lv}` を書く", COLLECT))
            for lv, n, ran, ng in uncounted(root) if ran or begun]


# ---------------------------------------------------------------- 書く
def init(root: pathlib.Path) -> str:
    p = root / FILE
    if p.exists():
        return f"{FILE} はすでにある（変えない）"
    levels = _rows((_load(root, PLAN) or {}).get("levels"))
    if not levels:
        return f"{PLAN} にテストの段が無い（作らなかった）"
    doc = {"meta": {"title": "テスト結果報告書", "renders_to": [{"doc": "DOC-T21", "part": str(n)} for n in range(1, 7)]},
           "defect_source": OWN,
           "stages": [{"level": _s(x.get("name")), "test_level": level_names(root, _s(x.get("name")), "")[0], "verdict": "", "judged_on": "", "judged_by": "", "summary": "",
                       "exit": [{"num": i, "result": "", "evidence": ""} for i, _ in enumerate(exit_items(x), 1)],
                       "deviations": [], "blockers": [], "remaining": [], "lessons": []} for x in levels]}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(HEAD + _dump(doc), encoding="utf-8")
    return f"{FILE} を起こした（{len(levels)} 段）"


def collect(root: pathlib.Path) -> str:
    """実行の記録のある段の件数を書く。記録の無い段は、前に集計した行を残す（記録は Git に入らず、別の PC では読めないため）。"""
    have, bad = counted(root)
    rows = {} if bad else have
    names = [_s(x.get("name")) for x in _rows((_load(root, PLAN) or {}).get("levels"))]
    fresh = {n: c for n in names if (c := record_counts(root, n))}
    gone: set[str] = set()
    for n, c in fresh.items():
        before = rows.get(n) or {}
        gone |= set(before.get("heads") or {}) - set(getattr(c, "heads", {}))
        rows[n] = {"level": n, **c}
        if now := _spec_now(root, n)[0] if getattr(c, "rows", None) else {}:   # 1 件ずつの番号・判定・仕様の文の控え。記録の無い PC でも、今の仕様と照らせる
            rows[n] |= {"versions": c.versions, "heads": c.heads, "items": [{**r, "sha": now.get(r["id"], "")} for r in _with_last(c.rows, before)]}
    unclear = [n for n in names if level_names(root, n)[1]]
    tail = f"。段の決まらない物は数えていない（{'・'.join(unclear)}。{FILE} のその段に test_level を書く）" if unclear else ""
    if gone:
        tail += f"。前に集計した回の記録が手元に無い（{_some(gone)}）。今ある回だけで数えた"
    if lost := [lv for lv, _, ran, _ in uncounted(root) if ran]:
        tail += f"。実行の記録があるのに、計画に数える段が無い（{'・'.join(lost)}。{PLAN} の levels に段を足す）"
    if why := unit_held(root):
        tail += f"。{why}"
    if not rows and lost:
        return f"件数は未集計のまま{tail}"
    if not rows:
        return f"実行の記録が無い（件数は未集計のまま）{tail}{_next(f'テストを回して、記録を out/evidence/ に取る（取り方は {GUIDE}）', COLLECT)}"
    out = [rows[n] for n in names if n in rows]
    p = root / COUNTS
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# 実行の記録から集計した件数（tools/stage_report.py collect が書く。手で直さない）\n{yaml.safe_dump({'levels': out, 'digest': _digest(out)}, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=None)}",
                 encoding="utf-8")
    return f"{COUNTS} に {len(fresh)} 段の件数を書いた{tail}"


def build(root: pathlib.Path, d: dict, out: pathlib.Path, today: str = "", ver: str = "", project_name: str = "",
          names=_s, folder=None) -> tuple[list[pathlib.Path], list[str]]:
    """段ごとの Excel。folder（段の名前 → 置くフォルダ）を渡すと段ごとに分けて置く（無ければ全部 out）。中身は（表紙・判定・終了基準・実施と合格の数・不具合・計画との差・教訓）。(作ったファイル, 警告)。"""
    doc, plan = _load(root, FILE) or {}, _load(root, PLAN) or {}
    counts, _ = counted(root)
    levels = {_s(x.get("name")): x for x in _rows(plan.get("levels"))}
    own = own_defects(root) or {}
    tools = (_load(root, KICKOFF) or {}).get("tools")
    tool = _s(((tools or {}).get("pm") or {}).get("name")) if isinstance(tools, dict) else ""
    files, warns = [], []
    for st in _rows(doc.get("stages")):
        name = _s(st.get("level"))
        if name not in levels:
            warns.append(f"テスト結果報告書: 全体テスト計画に無い段「{name}」（作らなかった）")
            continue
        path = (folder(name) if folder else out) / f"{d['id']}_{d['name']}_{name}.xlsx"
        _book(d, st, exit_items(levels[name]), counts.get(name), own.get(name), tool, path, today, ver, project_name, names)
        files.append(path)
    if not files and not warns:
        warns.append("テスト結果報告書: 原本に段が無い（tools/stage_report.py init。作らなかった）")
    return files, warns


def _book(d, st, items, rec, own_rows, tool, path, today, ver, project_name, names) -> None:
    import design_books as DB
    name = _s(st.get("level"))
    who = lambda v: "、".join(names(x) for x in (v if isinstance(v, list) else [v] if v else []))   # noqa: E731
    bk = DB.Book(f"{d['name']}（{name}）",
                 [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("テストの段", name), ("版", ver), ("更新日", today)],
                 DB.about_pairs(d), "")
    got = {r.get("num"): r for r in _rows(st.get("exit"))}
    c = rec or (st.get("counts") if isinstance(st.get("counts"), dict) else {})
    ext = st.get("external_defects") if isinstance(st.get("external_defects"), dict) else {}
    defects = own_rows if own_rows is not None else _rows(ext.get("counts"))
    met = sum(_s((got.get(n) or {}).get("result")) == MET for n in range(1, len(items) + 1))
    how = "" if not c else AUTO if rec else BY_HAND   # 件数の出どころ。集計した件数と手で書いた件数を、読み手が見分けられるようにする
    how_d = "" if not defects else AUTO_DEFECTS if own_rows is not None else BY_HAND
    tag = lambda t: f"（{t}）" if t else ""   # noqa: E731
    total = lambda k: str(sum(r[k] for r in defects)) if defects and all(_int(r.get(k)) for r in defects) else UNCOUNTED   # noqa: E731
    num = lambda k: str(c[k]) if _int(c.get(k)) else UNCOUNTED   # noqa: E731
    rest = []
    if all(_int(c.get(k)) for k in ("planned", "done", "ok")) and c["ok"] < c["planned"]:
        left, detail = unpassed(c)
        why = _s((st.get("unpassed") or {}).get("reason")) if isinstance(st.get("unpassed"), dict) else ""
        rest = [["合格していないテスト", f"{left} 件（{detail}）" + (f"。{why}" if why else "")]]
    bk.table("判定", f"このテストの段（{name}）を終えてよいかの判定。下の数は、後のシートの要約である。", [("項目", 24, "text"), ("内容", 90, "text")],
             [["判定", _s(st.get("verdict")) or "未判定"], ["判定した人", who(st.get("judged_by"))], ["判定した日", _s(st.get("judged_on"))],
              ["結果の要約", _s(st.get("summary"))], ["終了基準", f"{len(items)} 件のうち {met} 件を満たす"],
              ["実施と合格", f"計画 {num('planned')}・実施 {num('done')}・合格 {num('ok')}{tag(how)}"], *rest,
              ["不具合", f"総数 {total('total')}・残り {total('open')}{tag(how_d)}"]])
    bk.table("終了基準", "全体テスト計画で決めた終了基準ごとの結果と根拠。満たさないまま進める基準は、理由と受け入れた人を示す。",
             [("番号", 7, "short"), ("終了基準", 44, "text"), ("結果", 12, "short"), ("根拠", 34, "text"), ("満たさないまま進める理由", 30, "text"),
              ("受け入れた人", 18, "text"), ("受け入れた日", 13, "short")],
             [[str(n), t, _s(r.get("result")) or "未確認", _s(r.get("evidence")), _s(r.get("reason")), who(r.get("accepted_by")), _s(r.get("accepted_on"))]
              for n, t in enumerate(items, 1) for r in [got.get(n) or {}]])
    vers = "、".join(map(_s, c.get("versions") or [])) if rec and len(c.get("versions") or []) > 1 else ""
    src = f"{AUTO}（{'、'.join(map(_s, c.get('runs') or []))}）" + (f"。違う版の結果が混ざる: {vers}" if vers else "") if rec else "、".join(
        x for x in (_s(c.get("place")), _s(c.get("counted_on")), who(c.get("counted_by"))) if x)
    bk.table("実施と合格の数", "計画したテストのうち、実施した数と合格した数。1 件ずつの結果と証跡は、段ごとの成績書にある。",
             [("計画", 12, "num"), ("実施", 12, "num"), ("合格", 12, "num"), ("不合格", 12, "num"), ("保留", 12, "num"), ("数えた元", 60, "text")],
             [[num("planned"), num("done"), num("ok"), num("ng"), num("hold"), (src if rec else f"{BY_HAND}: {src}") if src else UNCOUNTED]])
    base = "、".join(x for x in (tool, _s(ext.get("place")), _s(ext.get("counted_on")), who(ext.get("counted_by"))) if x)
    rows = [["件数", _s(r.get("severity")), str(r.get("total", "")), str(r.get("open", "")), "", "", "", ""] for r in defects] or \
           [["件数", UNCOUNTED, "", "", "", "", "", ""]]
    rows += [["残る不具合", _s(r.get("defect")), "", str(r.get("count") or 1), _s(r.get("impact")), _s(r.get("workaround")),
              who(r.get("accepted_by")), _s(r.get("accepted_on"))] for r in _rows(st.get("remaining"))]
    bk.table("不具合", "重要度ごとの件数と、残る不具合 1 件ごとの扱い。残したまま進める不具合は、業務への影響・回避策・受け入れた人を示す。",
             [("区分", 13, "short"), ("重要度・不具合の番号", 24, "text"), ("総数", 9, "num"), ("残り", 9, "num"), ("業務への影響", 34, "text"),
              ("回避策", 34, "text"), ("受け入れた人", 18, "text"), ("受け入れた日", 13, "short")], rows, note=f"数えた元: {how_d + ': ' if how_d else ''}{base}" if base else f"数えた元: {how_d}" if how_d else "")
    bk.table("計画との差", "計画から変わったことと、テストの妨げになったこと。", [("区分", 12, "short"), ("内容", 44, "text"), ("計画", 26, "text"), ("実績", 26, "text"),
                                                         ("理由・回避策", 44, "text")],
             [["計画との差", _s(r.get("what")), _s(r.get("plan")), _s(r.get("actual")), _s(r.get("why"))] for r in _rows(st.get("deviations"))]
             + [["妨げ", _s(r.get("what")), "", "", _s(r.get("workaround"))] for r in _rows(st.get("blockers"))])
    lessons = st.get("lessons") if isinstance(st.get("lessons"), list) else []
    extra = [["不具合が 0 件だったことの確かめ", _s(st.get("zero_check"))]] if _s(st.get("zero_check")) else []
    bk.table("教訓", "次の段と次の案件に引き継ぐこと。", [("区分", 30, "text"), ("内容", 90, "text")], [["教訓", _s(x)] for x in lessons] + extra)
    bk.finish(path, today, "本書は全体テスト計画の終了基準・テストの実行の記録・不具合の集計と、判定の記録から作った。")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["init", "collect", "check"])
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parent.parent)
    a = ap.parse_args(argv)
    if a.cmd != "check":
        print(f"stage_report: {(init if a.cmd == 'init' else collect)(a.root)}")
        return 0
    got = check(a.root) + check_plan(a.root)
    for lv, code, where, msg in got:
        print(f"{'エラー' if lv == 'error' else '警告'} {code.split('.')[0]} {where}: {msg}")
    print(f"stage_report: 指摘 {len(got)} 件")
    return 1 if any(g[0] == "error" for g in got) else 0


if __name__ == "__main__":
    sys.exit(main())
