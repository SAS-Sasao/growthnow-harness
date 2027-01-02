#!/usr/bin/env python3
"""ops_docs — 運用保守の成果物: 運用手順書（DOC-O02）と引継ぎ一覧（DOC-O11）の Excel、運用保守の原本の検査。

原本（docs/03-operations/。形は design-docs の schemas.md）:
  operations.yaml       運用・保守設計書（DOC-O01）。作業の一覧（tasks）・監視と通知の後の対応（alerts）
  ops-procedures.yaml   運用手順書（DOC-O02）。1 件が 1 つの作業の手順
  user-manual.yaml      操作マニュアル（DOC-O03）。したいことごとの操作と、よくある質問
  handover.yaml         引継ぎ一覧（DOC-O11）。引継ぎの計画・文書でない引き渡す物・受け取りの記録
引継ぎ一覧の文書と残る課題の行は、目録と課題管理簿から出す（原本に写さない。抜けが起きない）。

  uv run python tools/ops_docs.py check [--root .]   # 検査。エラーがあれば 1 で終わる

検査:
  OM1 参照の誤り（作業の無い手順・失敗のときに指す手順が無い・運用か保守かが無い）
  OM2 手順書の要否が決まっていない・要るのに無い（警告）
  OM3 手順に事前条件・完了条件・操作・期待値・失敗のときの対応が無い
  OM4 監視にしきい値・知らせる先・最初に見る人・対応が無い（警告）
  OM5 引継ぎの計画の欠け・一覧に無い物を指す受け取りの記録・鍵やパスワードの値らしい文字（値は出さない）
  OM6 引継ぎを終えたのに、受け取りの記録と理解度の確認がそろっていない
  OM7 操作マニュアルの項目に、したいこと・行う人・操作・画面の動きが無い
  OM8 操作マニュアルのどこにも出てこない画面がある（警告。載せない画面は not_covered に理由を書く）
  OM9〜OM12・OM14 操作マニュアルの手順と、テストで撮った画面の写しのつなぎ・印と手順の文の照らし・写しに写った試験用の字（tools/manual_shots.py）
  OM13 操作マニュアルの利用者が読む文が です・ます でない（警告）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402
import deliverable_paths as DP  # noqa: E402
import id_shapes  # noqa: E402
import legacy  # noqa: E402
import tailor  # noqa: E402

OPERATIONS = "docs/03-operations/operations.yaml"
PROCEDURES = "docs/03-operations/ops-procedures.yaml"
HANDOVER = "docs/03-operations/handover.yaml"
MANUAL = "docs/03-operations/user-manual.yaml"
SCREENS = "docs/02-design/02-screens/screens.yaml"
RISKS = "docs/01-requirements/04-plan/risks.yaml"
CATALOG = "docs/documents.yaml"
HANDOVER_DOC = "DOC-O11"
AREAS = ["運用", "保守"]
KINDS = ["定常", "非定常"]
NEEDS = ["要", "不要"]
RECEIVED = ["受け取った", "差し戻した"]
LISTS = {"ops_area": {"label": "運用と保守の別", "values": AREAS}, "ops_kind": {"label": "作業の区分", "values": KINDS},
         "ops_procedure": {"label": "手順書の要否", "values": NEEDS}, "handover_result": {"label": "受け取りの結果", "values": RECEIVED}}
CLOSED = ("完了", "取り下げ")
ALERT_KEYS = {"threshold": "しきい値", "notify": "知らせる先", "first": "最初に見る人", "action": "対応"}
PLAN_KEYS = {"from": "渡す側", "to": "受け取る側", "period": "期間", "how": "方法", "done": "完了の条件"}
RECEIVE_KEYS = {"received_on": "受け取った日", "by": "受け取った人", "understood": "理解度の確認"}
URL = re.compile(r"https?://[^\s「」、。]+")
# 名前を添えずに書かれた鍵（発行元の決まった頭・長い英大小文字と数字の並び）。小文字の 16 進だけの版の番号は当てない
TOKENS = (re.compile(r"\b(?:gh[pousr]_|github_pat_|xox[abprs]-|sk-|AIza)[A-Za-z0-9_-]{16,}"), re.compile(r"\beyJ[\w-]+\.eyJ[\w-]+\.[\w-]+"),
          re.compile(r"(?<![\w+/=-])(?=[\w+/=-]*[A-Z])(?=[\w+/=-]*[a-z])(?=[\w+/=-]*\d)[A-Za-z0-9+/=_-]{32,}"))


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    return v if isinstance(v, list) else ([] if v in (None, "") else [v])


def _rows(v) -> list[dict]:
    return [r for r in _list(v) if isinstance(r, dict)]


def _load(root: pathlib.Path, rel: str) -> dict:
    p = root / rel
    d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return d if isinstance(d, dict) else {}


def _where(e: yaml.YAMLError) -> str:
    """YAML の誤りの場所。誤りの文は原本の行をそのまま含むので使わない。"""
    m = getattr(e, "problem_mark", None)
    return f"{m.line + 1} 行目の近く" if m else "場所は不明"


# ---------------------------------------------------------------- 作業と手順
def check_operations(ops: dict, proc: dict, gone: set[str] = frozenset()) -> list[tuple[str, str, str, str]]:
    out = []
    tasks = {_s(t.get("id")): t for t in _rows(ops.get("tasks"))}
    items = _rows(proc.get("items"))
    ids = {_s(i.get("id")) for i in items}
    for tid, t in tasks.items():
        w = f"{OPERATIONS} {tid}"
        if _s(t.get("area")) not in AREAS:
            out.append(("error", "OM1", w, f"運用と保守のどちらの作業か（area）が無い（{'・'.join(AREAS)}）"))
        need = _s(t.get("procedure"))
        if need not in NEEDS:
            out.append(("warn", "OM2", w, "手順書の要否（procedure）が決まっていない。客先と約束した作業か、誤ると業務に影響する作業なら「要」"))
        elif need == NEEDS[0] and "DOC-O02" not in gone and not any(_s(i.get("task")) == tid for i in items):
            out.append(("warn", "OM2", w, f"「{_s(t.get('name'))}」の手順が、運用手順書に無い"))
    for a in _rows(ops.get("alerts")):
        miss = [label for k, label in ALERT_KEYS.items() if not a.get(k)]
        if miss:
            out.append(("warn", "OM4", f"{OPERATIONS} {_s(a.get('id'))}", f"監視「{_s(a.get('what'))}」に、{'・'.join(miss)}が無い"))
    for i in items:
        pid, w = _s(i.get("id")), f"{PROCEDURES} {_s(i.get('id'))}"
        if _s(i.get("task")) not in tasks:
            out.append(("error", "OM1", w, f"{pid} が指す作業 {_s(i.get('task')) or '（空）'} が、運用・保守設計書の作業の一覧に無い"))
        steps = _rows(i.get("steps"))
        miss = [label for k, label in (("before", "事前条件"), ("done", "完了条件"), ("steps", "操作")) if not i.get(k)]
        miss += [f"手順 {n} の{label}" for n, s in enumerate(steps, 1)
                 for k, label in (("do", "操作"), ("expect", "期待値"), ("on_fail", "失敗のときの対応")) if not _s(s.get(k))]
        if miss:
            out.append(("error", "OM3", w, f"{pid} に、{'・'.join(miss)}が無い"))
        for n, s in enumerate(steps, 1):
            to = _s(s.get("on_fail"))
            if re.fullmatch(id_shapes.of("OP"), to) and to not in ids:
                out.append(("error", "OM1", w, f"{pid} の手順 {n} が失敗のときに指す {to} が、運用手順書に無い"))
    return out


# ---------------------------------------------------------------- 操作マニュアル
POLITE = ("ます", "ません", "ください", "です", "でした", "でしょう", "ましょう", "ました")


def _impolite(text: str) -> bool:
    """です・ます で終わらない文があるか。末尾のかっこの補いは除いて見る。"""
    sentences = (re.sub(r"（[^（）]*）$|\([^()]*\)$", "", x.strip()) for x in text.split("。"))
    return any(x and not x.endswith(POLITE) for x in sentences)


def check_manual_style(man: dict) -> list[tuple[str, str, str, str]]:
    """利用者が読む文（手順の操作・画面の動き・注意と、質問の答え）は です・ます で書く。道具は文を言い換えず、そのまま載せる。"""
    out = []
    for i in _rows(man.get("items")):
        bad = [f"手順 {n} の{label}" for n, s in enumerate(_rows(i.get("steps")), 1) for k, label in (("do", "操作"), ("expect", "画面の動き"), ("note", "注意"))
               if _s(s.get(k)) not in ("—", "-", "なし", "特になし") and _impolite(_s(s.get(k)))]
        if bad:
            out.append(("warn", "OM13", f"{MANUAL} {_s(i.get('id'))}", f"{_s(i.get('id'))} の{'・'.join(bad[:6])}{' ほか' if len(bad) > 6 else ''} が です・ます の文でない（利用者が読む文は です・ます で書く）"))
    if late := [_s(r.get("question")) for r in _rows(man.get("faq")) if _impolite(_s(r.get("answer")))]:
        out.append(("warn", "OM13", f"{MANUAL} faq", f"質問の答えが です・ます の文でないものが {len(late)} 件ある（{'・'.join(late[:4])}{' ほか' if len(late) > 4 else ''}）"))
    return out


def check_manual(man: dict, screens: dict) -> list[tuple[str, str, str, str]]:
    items = _rows(man.get("items"))
    if not items:
        return []
    out = []
    for i in items:
        miss = [label for k, label in (("name", "したいこと"), ("who", "行う人"), ("steps", "操作")) if not i.get(k)]
        miss += [f"手順 {n} の{label}" for n, s in enumerate(_rows(i.get("steps")), 1) for k, label in (("do", "操作"), ("expect", "画面の動き")) if not _s(s.get(k))]
        if miss:
            out.append(("error", "OM7", f"{MANUAL} {_s(i.get('id'))}", f"{_s(i.get('id'))} に、{'・'.join(miss)}が無い"))
    used = {_s(x) for r in items + _rows(man.get("faq")) for x in _list(r.get("screens"))}
    used |= {_s(s.get("screen")) for i in items for s in _rows(i.get("steps"))}
    used |= {_s(r.get("screen")) for r in _rows(man.get("not_covered")) if _s(r.get("why"))}
    left = [f"{_s(r.get('name'))}（{_s(r.get('id'))}）" for r in _rows(screens.get("items")) if _s(r.get("status")) != "削除" and _s(r.get("id")) not in used]
    if left:
        out.append(("warn", "OM8", MANUAL, f"操作マニュアルのどこにも出てこない画面が {len(left)} 件ある（{'・'.join(left[:8])}{' ほか' if len(left) > 8 else ''}）。"
                                           "載せないなら not_covered に画面と理由を書く"))
    return out


# ---------------------------------------------------------------- 引継ぎ
def secret_lines(text: str) -> list[tuple[int, str]]:
    """鍵やパスワードの値らしい文字のある (行, 呼び名)。値は返さない。URL の中の長い番号は置き場所なので見ない。"""
    out = dict(legacy.secrets(text))
    for n, line in enumerate(text.splitlines(), 1):
        bare = URL.sub(" ", line)
        if n not in out and any(p.search(bare) for p in TOKENS):
            out[n] = "鍵"
    return sorted(out.items())


def place_of(d: dict) -> str:
    """文書の置き場所（納める成果物のフォルダ）。置き場所は tools/deliverable_paths.py の定数と関数から引く。"""
    if d.get("builtin") == "review":
        return f"各成果物のフォルダの {DP.REVIEW}/"
    if d.get("per_level"):   # 段ごとに 1 ファイル。段のフォルダは中身の段で決まる
        return f"{DP.join(DP.OUT, DP.STAGES['T'])}/（テストの段のフォルダ）/{DP.dir_name(d)}/"
    return f"{DP.join(DP.OUT, DP.doc_dir(d))}/"


def handover_rows(hand: dict, catalog: dict, risks: dict) -> list[dict]:
    """引き渡す物の全件: 作る成果物（目録）・文書でない物（原本）・残っている課題（課題管理簿）。"""
    out = [{"id": _s(d.get("id")), "kind": "文書", "name": _s(d.get("name")), "place": place_of(d)}
           for d in _rows(catalog.get("documents"))
           if not (tailor.excluded(d) or tailor.internal(d) or d.get("supplement") or d.get("status") == "廃止" or d.get("id") == HANDOVER_DOC)]
    out += [{"id": _s(r.get("id")), "kind": _s(r.get("kind")), "name": _s(r.get("name")), "place": _s(r.get("place"))} for r in _rows(hand.get("items"))]
    out += [{"id": _s(r.get("id")), "kind": "残っている課題", "name": _s(r.get("text")), "place": "課題管理簿"}
            for r in _rows(risks.get("items")) if r.get("kind") == "課題" and _s(r.get("status")) not in CLOSED]
    return out


def check_handover(hand: dict, catalog: dict, risks: dict) -> list[tuple[str, str, str, str]]:
    if not any(v for k, v in hand.items() if k != "meta"):
        return []
    out = []
    plan = hand.get("plan") if isinstance(hand.get("plan"), dict) else {}
    miss = [label for k, label in PLAN_KEYS.items() if not plan.get(k)]
    if miss:
        out.append(("error", "OM5", f"{HANDOVER} plan", f"引継ぎの計画に、{'・'.join(miss)}が無い"))
    ids = [r["id"] for r in handover_rows(hand, catalog, risks)]
    got = {_s(r.get("ref")): r for r in _rows(hand.get("received"))}
    lost = [r for r in got if r not in ids]
    if lost:
        out.append(("error", "OM5", f"{HANDOVER} received", f"受け取りの記録が、引き渡す物に無い物を指す（{'・'.join(lost)}）"))
    if _s(hand.get("finished_on")):
        left = [i for i in ids if _s((got.get(i) or {}).get("result")) != RECEIVED[0] or any(not _s(got[i].get(k)) for k in RECEIVE_KEYS)]
        if left:
            out.append(("error", "OM6", f"{HANDOVER} finished_on",
                        f"引継ぎを終えたとしているのに、{len(left)} 件に受け取りの記録か{'・'.join(RECEIVE_KEYS.values())}が無い（{'・'.join(left[:8])}"
                        f"{' ほか' if len(left) > 8 else ''}）"))
    return out


def _secret_findings(root: pathlib.Path) -> list[tuple[str, str, str, str]]:
    p = root / HANDOVER
    return [("error", "OM5", f"{HANDOVER}:{n}", f"{n} 行目に、{name}の値らしい文字がある。値は書かず、置き場所だけを書く")
            for n, name in (secret_lines(p.read_text(encoding="utf-8")) if p.exists() else [])]


def check(root: pathlib.Path, catalog: dict | None = None) -> list[tuple[str, str, str, str]]:
    out = _secret_findings(root)
    try:
        hand = _load(root, HANDOVER)
    except yaml.YAMLError as e:
        out.append(("error", "OM5", HANDOVER, f"YAML を読めない（{_where(e)}）"))
        hand = {}
    catalog = catalog if catalog is not None else _load(root, CATALOG)
    out += check_handover(hand, catalog, _load(root, RISKS))
    if (root / OPERATIONS).exists() or (root / PROCEDURES).exists():
        out += check_operations(_load(root, OPERATIONS), _load(root, PROCEDURES), tailor.uncreated(catalog or {}))
    man = _load(root, MANUAL)
    out += check_manual(man, _load(root, SCREENS)) + check_manual_style(man)
    if _rows(man.get("items")):
        import manual_shots   # 撮った記録の読み方はエビデンスの道具と同じ（読み込みが重いので、使うときだけ）
        out += manual_shots.check(root)
    return out


# ---------------------------------------------------------------- Excel
def _start(d: dict, today: str, ver: str, project_name: str):
    import design_books as DB
    return DB, DB.Book(d["name"], [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("版", ver), ("更新日", today)],
                       DB.about_pairs(d), "")


def build_procedures(root: pathlib.Path, d: dict, path: pathlib.Path, today: str = "", ver: str = "", project_name: str = "",
                     names=_s) -> list[str]:
    """運用手順書の Excel（作業の一覧と、1 作業 1 シート）。実測値・結果・記録は、作業をする人が書く空の欄にする。"""
    tasks = {_s(t.get("id")): t for t in _rows(_load(root, OPERATIONS).get("tasks"))}
    items = _rows(_load(root, PROCEDURES).get("items"))
    if not items:
        return ["運用手順書: 原本に手順が無い（作らなかった）"]
    who = lambda v: "、".join(names(x) for x in _list(v))   # noqa: E731
    title = {_s(i.get("id")): _s(i.get("name")) for i in items}
    named = lambda t: re.sub(id_shapes.of("OP") + " ?", lambda m: f"{title[m[0].strip()]}（{m[0].strip()}）" if title.get(m[0].strip()) else m[0], t)   # noqa: E731
    _, bk = _start(d, today, ver, project_name)
    bk.table("作業の一覧", "手順のある作業の一覧。行うときと行う人は、運用・保守設計書の作業の一覧と同じである。",
             [("手順 ID", 9, "id"), ("手順", 36, "text"), ("運用・保守", 10, "short"), ("区分", 9, "short"), ("行うとき", 26, "text"), ("行う人", 20, "text"),
              ("目安の時間（分）", 12, "num"), ("通しで確かめた日", 14, "short"), ("確かめた人", 18, "text")],
             [[_s(i.get("id")), _s(i.get("name")), _s(t.get("area")), _s(t.get("kind")), _s(t.get("when")), who(t.get("who")), _s(i.get("minutes")),
               _s(i.get("rehearsed_on")), who(i.get("rehearsed_by"))] for i in items for t in [tasks.get(_s(i.get("task"))) or {}]])
    cols = [("区分", 10, "short"), ("番号", 6, "short"), ("操作・条件", 46, "text"), ("期待値", 34, "text"), ("実測値", 24, "text"), ("結果", 8, "short"),
            ("記録", 20, "text"), ("失敗のときの対応", 34, "text")]
    fill = ["", "", ""]
    for i in items:
        rows = [["事前条件", str(n), _s(x), "", *fill, ""] for n, x in enumerate(_list(i.get("before")), 1)]
        rows += [["手順", str(n), ("【注意】" if s.get("danger") else "") + _s(s.get("do")), _s(s.get("expect")), *fill, named(_s(s.get("on_fail")))]
                 for n, s in enumerate(_rows(i.get("steps")), 1)]
        rows += [["完了条件", str(n), _s(x), "", *fill, ""] for n, x in enumerate(_list(i.get("done")), 1)]
        lead = "上から順に行い、期待値と見比べた値を実測値に書く。期待値と違えば先へ進まず、失敗のときの対応を行う。"
        bk.table(_s(i.get("name")), lead + (f"注意: {_s(i.get('caution'))}" if _s(i.get("caution")) else ""), cols, rows)
    bk.finish(path, today, "本書は運用・保守設計書の作業の一覧と、作業ごとの手順の原本から作った。実測値・結果・記録は、作業のたびに写しに書く。")
    return []


def build_handover(root: pathlib.Path, d: dict, path: pathlib.Path, today: str = "", ver: str = "", project_name: str = "",
                   names=_s, catalog: dict | None = None) -> list[str]:
    """引継ぎ一覧の Excel（引継ぎの計画・引き渡す物）。鍵の値らしい文字があれば作らない。"""
    bad = _secret_findings(root)
    if bad:
        return [f"引継ぎ一覧: {m}（作らなかった）" for _, _, _, m in bad]
    hand = _load(root, HANDOVER)
    rows = handover_rows(hand, catalog if catalog is not None else _load(root, CATALOG), _load(root, RISKS))
    plan = hand.get("plan") if isinstance(hand.get("plan"), dict) else {}
    if not plan:
        return ["引継ぎ一覧: 原本に引継ぎの計画が無い（作らなかった）"]
    who = lambda v: "、".join(names(x) for x in _list(v))   # noqa: E731
    got = {_s(r.get("ref")): r for r in _rows(hand.get("received"))}
    done = sum(_s((got.get(r["id"]) or {}).get("result")) == RECEIVED[0] for r in rows)
    _, bk = _start(d, today, ver, project_name)
    bk.table("引継ぎの計画", "誰から誰へ、いつ、どの方法で引き継ぎ、何をもって終わりとするか。", [("項目", 20, "text"), ("内容", 100, "text")],
             [[label, who(plan.get(k)) if k in ("from", "to") else "。".join(_s(x) for x in _list(plan.get(k)))] for k, label in PLAN_KEYS.items()]
             + [["受け取りの状況", f"{len(rows)} 件のうち {done} 件を受け取った"], ["終えた日", _s(hand.get("finished_on"))]])
    bk.table("引き渡す物", "作る成果物・文書でない物・残っている課題の全件。鍵とアカウントは値を書かず、置き場所だけを示す。",
             [("ID", 14, "id"), ("区分", 16, "short"), ("名前", 48, "text"), ("置き場所", 76, "text"), ("結果", 12, "short"), ("受け取った日", 13, "short"),
              ("受け取った人", 18, "text"), ("理解度の確認", 34, "text"), ("注", 30, "text")],
             [[r["id"], r["kind"], r["name"], r["place"], _s(g.get("result")), _s(g.get("received_on")), who(g.get("by")), _s(g.get("understood")), _s(g.get("note"))]
              for r in rows for g in [got.get(r["id"]) or {}]])
    bk.finish(path, today, "本書は成果物の目録・課題管理簿・引継ぎの原本から作った。")
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check"])
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parent.parent)
    a = ap.parse_args(argv)
    got = check(a.root, tailor.annotate(a.root, _load(a.root, CATALOG)))
    for lv, code, where, msg in got:
        print(f"{'エラー' if lv == 'error' else '警告'} {code} {where}: {msg}")
    print(f"ops_docs: 指摘 {len(got)} 件")
    return 1 if any(g[0] == "error" for g in got) else 0


if __name__ == "__main__":
    sys.exit(main())
