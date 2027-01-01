#!/usr/bin/env python3
"""phase_report — フェーズ完了の報告。フェーズを終えてよいかを発注元が決めるための 1 枚（フェーズ完了台帳 DOC-P16 の本に、フェーズごとに足す）。

  python tools/phase_close.py report PH-2 [--pr 12]     # 数を数えて、台帳の reports に書く（もう一度打つと数だけを新しくする）

原本はフェーズ完了台帳（docs/00-project/phases.yaml）の reports。reports の無いフェーズのシートは作らない。

- 道具が書く: 完了の条件（9 つ。数えられない物は「未確認」。満たすとは書かない）・予定と実績・成果物・次へ持ち越す物
- 人が書く: asks（決めてほしいこと）・lessons（次に生かすこと）・schedule の note（遅れの理由）・carried の text と otherwise（短い言い方・間に合わないと困ること）。
  道具が書き直しても残る
- 承認は phase_close.py approve で記録する。承認済のフェーズの報告は書き直さない（承認した時点の数のまま残す）
- まとめの文は、シートを作るときに条件の結果と asks から組む

客先に出す 1 枚なので、社内の値（単金・利益率・工数など）と作り方の語がどこかにあれば、シートを作らずに知らせる。
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import change_log as CL  # noqa: E402
import customer_words as CW  # noqa: E402
import doc_style as ST  # noqa: E402
import id_shapes  # noqa: E402
import phase_close as PC  # noqa: E402
import plan_review as PV  # noqa: E402
from intake import append_rows, set_fields  # noqa: E402

LEAD = "{name}を終えてよいかを決めるための報告である。"
TEXTS = {   # 条件の check → 客先に見せる文
    "ゲートの記録": "フェーズの終わりの確かめを行った",
    PC.PULLED: "成果物の変更が、すべて取り込まれている",
    "問合せ": "未回答の問合せが無い",
    "課題": "残る課題に、担当と期限がある",
    "WBS": "作業がすべて終わっている",
    "取り決め": "始める前の取り決めが、すべて合意されている",
    "成果物": "成果物のレビューが終わっている",
    "予定と実績": "予定からの遅れが、見直しの線を越えていない",
    "計画の見直し": "次のフェーズの前に、計画を見直した",
}
SHORT = {   # まとめの文で、満たさない条件を言う形（{left} は残りの数）
    "ゲートの記録": "フェーズの終わりの確かめ", PC.PULLED: "成果物の変更の取り込み", "問合せ": "未回答の問合せ {left}", "課題": "担当か期限の無い課題 {left}",
    "WBS": "終わっていない作業 {left}", "取り決め": "合意されていない取り決め {left}", "成果物": "レビューの終わっていない成果物 {left}",
    "予定と実績": "見直しの線を越えた遅れ", "計画の見直し": "計画の見直し",
}
MET, UNMET, UNKNOWN, OUT = PC.RESULTS
NOT_YET = "（まだ書いていない）"
TOP = 5   # 1 頁目に出す、持ち越す物の件数の上限（入らなければ、入る数まで減らす）
CARRIED = ["番号", "中身", "担当", "期限", "間に合わないと"]
ALLOW = "業務の言葉なら、docs/00-project/tailoring.yaml の words の allow に前後の語と一緒に足す（例: 商品の単価）"
_s = PC._s


def forbidden(text: str, root: pathlib.Path | None = None) -> list[str]:
    """客先に出せない語（社内の値と、作り方の語）。"""
    return CW.decision_words(text, root)


# ---------------------------------------------------------------- 数える
def _approved_version(root: pathlib.Path, d: dict, recs: list[dict] | None) -> tuple[str, str]:
    """成果物の (版, 承認した日)。承認の印（タグ）のある版だけを承認済みとし、記録だけの版は案とする。"""
    import revisions as RV
    if recs is None:
        return UNKNOWN, ""
    prefix = "spec" if d.get("stage") == "設計" else "req"
    nums = [n for r in recs if (n := RV._num(_s(r.get("version")))) and _s(r["version"]).split("/")[0] == prefix and RV._entries([r], prefix, n, _s(d["id"]))]
    if not nums:
        return UNKNOWN, ""
    n = max(nums)
    done = RV._tag(root, f"{prefix}/v{n}")
    return RV.label(n, draft=not done), RV._date(RV._entries(recs, prefix, n, _s(d["id"])), "") if done else ""


def _documents(root: pathlib.Path, phase: dict, today: dt.date) -> tuple[list[dict], tuple[str, str, str]]:
    """成果物の行と、条件「成果物」の (結果, 残り, 根拠)。レビューの記録の無い成果物は 1 行にまとめる。
    行の番号は doc に書く（id と name を持つ行は、ほかの文書に出す名前の元になるため、写しには使わない）。"""
    import revisions as RV
    docs, data = PC._reviews(root, phase, today)
    try:
        recs = RV.load(root)
    except RV.Broken:
        recs = None
    count, verdict = {x["did"]: x for x in data["docs"]}, {q["did"]: q["verdict"] for q in data["quality"]}
    rows = []
    for d in docs:
        if (did := _s(d["id"])) in verdict:
            ver, on = _approved_version(root, d, recs)
            rows.append({"doc": did, "name": _s(d.get("name")), "version": ver, "total": count[did]["total"], "open": count[did]["open"], "approved_on": on})
    rest, total = len(docs) - len(rows), sum(r["total"] for r in rows)
    bad = [r for r in rows if verdict[r["doc"]] != MET]
    if rest:
        rows.append({"doc": "", "name": f"ほかの成果物 {rest} 種" if len(rows) else f"このフェーズの成果物 {rest} 種", "version": UNKNOWN, "total": "", "open": "", "approved_on": ""})
    if bad:
        return rows, (UNMET, f"{len(bad)} 件", f"{'・'.join(r['name'] for r in bad[:3])}のレビューが終わっていない")
    if not docs:
        return rows, (OUT, "—", "発注元がレビューする成果物は無い")
    if rest:
        return rows, (UNKNOWN, "—", f"レビューの記録が無い成果物が {rest} 種ある" if len(rows) > 1 else "レビューの記録が無い")
    return rows, (MET, "0 件", f"下の「成果物」の指摘 {total} 件が完了")


HELD = "仮置き"
REST, UNCLEAR = "作業", "作業の記録"   # 終わっていない作業と、終わったかを確かめられない作業を、それぞれまとめた 1 行の印
IMPACTS = {"高": 0, "中": 1, "低": 2}


def _carried(root: pathlib.Path, plan: dict, phase: dict, works: dict) -> tuple[list[dict], int, int]:
    """次へ持ち越す物（終わっていない作業・未回答の問合せ・仮置きの問合せ・残る課題）と、中身を出さない問合せ（開発側の中で答える物）の数、仮置きの数。
    仮置きは数が多いので 1 行にまとめ、中身は問合せ一覧で見る。終わっていない作業も 1 行にまとめ、数は作業の条件と同じ物（works）を読む。いつも先頭に置く。
    並びは影響の大きい順: 原本の影響（impact。書いていなければ中）、その答えを待つ機能・画面など（blocks）の数、期限の早さ。"""
    import inquiries as INQ
    names, ids = CL._names_of(root), set(PC.open_inquiries(root, plan, phase))
    rows = [r for r in PC.spec_check.items_of(PC._load(root, PC.INQUIRIES)) if isinstance(r, dict) and _s(r.get("id")) in ids]
    inner = [r for r in rows if INQ.is_internal(r)]
    first = lambda v: re.split(r"(?<=[？?。])", _s(v))[0].strip()   # noqa: E731  始めの文だけ。短い言い方には人が直す
    when = lambda v: "未定" if _s(v) in ("", "TBD") else _s(v)   # noqa: E731
    stops = lambda *rs: len({_s(x) for r in rs for x in (r.get("blocks") if isinstance(r.get("blocks"), list) else [])})   # noqa: E731
    weigh = lambda r, n: (IMPACTS.get(_s(r.get("impact")), 1), -n)   # noqa: E731
    out = [(weigh(r, stops(r)), {"ref": _s(r["id"]), "text": first(r.get("question")), "owner": "発注元", "due": when(r.get("due")), "otherwise": ""})
           for r in rows if r not in inner]
    if n := works.get("open", 0) + works.get("away", 0):
        at = [f"このフェーズ {works['open']} 件"] if works["open"] else []
        text = f"終わっていない作業 {n} 件を終える（今ある所: {'・'.join([*at, *(f'{q} {k} 件' for q, k in works['to'].items())])}）"
        out.append(((-1, 0), {"ref": REST, "text": text, "owner": "作業の一覧の担当", "due": works["due"] or "未定", "otherwise": ""}))
    if n := works.get("unclear", 0):
        out.append(((-1, 1), {"ref": UNCLEAR, "text": f"終わったかを確かめられない作業 {n} 件を確かめる", "owner": "作業の一覧の担当", "due": "未定", "otherwise": ""}))
    if held := PC.held_inquiries(root, plan, phase):
        dues = sorted({_s(r.get("due")) for r in held if PV._date(r.get("due"))})
        out.append((weigh({}, stops(*held)), {"ref": HELD, "text": f"開発側が仮に置いた値 {len(held)} 件を確かめる（中身は問合せ一覧にある）", "owner": "発注元",
                    "due": f"{dues[0]} から {dues[-1]} まで" if len(dues) > 1 else dues[0] if dues else "未定", "otherwise": ""}))
    out += [(weigh(r, stops(r)), {"ref": _s(r.get("id")), "text": first(r.get("text")), "owner": names.get(_s(r.get("owner")), when(r.get("owner"))), "due": when(r.get("due")), "otherwise": ""})
            for r in PC.open_issues(root)]
    return [r for _, r in sorted(out, key=lambda x: (*x[0], x[1]["due"]))], len(inner), len(held)   # 期限が未定の物は、日付のある物の後になる


def _conditions(root: pathlib.Path, plan: dict, phase: dict, a: dict, docs: tuple, carried: list[dict], inner: int, held: int, today: dt.date) -> dict[str, tuple[str, str, str]]:
    """check → (結果, 残り, 客先に見せる根拠)。結果は phase_close.assess と同じ物を使い、言い方だけを客先向けにする。"""
    res = {k: a["results"].get(k, (OUT if k in ("ゲートの記録", "取り決め") else UNKNOWN, ""))[0] for k in TEXTS}
    out: dict[str, tuple[str, str, str]] = {}
    gate = next((g for g in PC._load(root, PC.GATE_LOG).get("gates") or [] if isinstance(g, dict) and _s(g.get("version")) == _s(phase.get("gate"))), {})
    out["ゲートの記録"] = {MET: (MET, "0 件", f"{_s(gate.get('date'))} に行った" if _s(gate.get("date")) else "行った記録がある"),
                      UNMET: (UNMET, "1 件", "行った記録が無い")}.get(res["ゲートの記録"], (OUT, "—", "このフェーズでは行わない"))
    out[PC.PULLED] = {MET: (MET, "0 件", "取り込んだ"), UNMET: (UNMET, "1 件", "まだ取り込まれていない")}.get(res[PC.PULLED], (UNKNOWN, "—", "取り込みを確かめていない"))
    asked, open_issues = a["open_inquiries"] - inner, {REST, UNCLEAR, *(_s(r.get("id")) for r in PC.open_issues(root))}
    at = [str(i) for i, r in enumerate(carried, 1) if r["ref"] not in open_issues]
    where = f"下の「持ち越し {'・'.join(at)}」" if 0 < len(at) <= TOP else "下の「次へ持ち越す物」にある" if at else ""
    own = (f"ほかの {inner} 件は、" if asked else f"{inner} 件とも、" if inner > 1 else "") + "開発側の中で答える" if inner else ""
    parts = f"未回答 {a['open_inquiries']} 件・仮置き {held} 件（仮置きは、開発側が仮に置いた値で、発注元の回答を待つ）" if held else ""
    out["問合せ"] = (res["問合せ"], f"{a['open_inquiries'] + held} 件", "。".join(x for x in (parts, where, own) if x) or "すべて回答がある")
    issues = PC.open_issues(root)
    lack = [r for r in issues if not _s(r.get("owner")) or _s(r.get("due")) in ("", "TBD")]
    out["課題"] = (res["課題"], f"{len(lack)} 件", f"残る課題 {len(issues)} 件のうち {len(lack)} 件に無い" if lack
                 else f"残る課題 {len(issues)} 件のすべてにある" if issues else "残る課題は無い")
    leaves = PC.wbs_leaves(plan, PC._numbers(phase))
    left = [r for r in leaves if r["status"] != "完了"]
    name = _s(phase.get("name"))
    now = f"{name}の作業 {len(leaves)} 件のうち {len(left)} 件が残る" if left else f"{name}の作業 {len(leaves)} 件が完了"
    works = a["works"]
    if works and (works["open"] or works["said"]) and not works.get("blind"):
        n = works["open"] + works["away"] + works["unclear"]
        now = f"{name}の作業 {len(leaves)} 件のうち {works['open']} 件が残る" if works["open"] and leaves else now if leaves else "作業の一覧に、このフェーズの作業が無い"
        out["WBS"] = (res["WBS"], f"{n} 件" if n else "—", "。".join([now, *works["said"]]))
    else:
        out["WBS"] = (res["WBS"], f"{len(left)} 件", "。".join(x for x in (now, works.get("blind")) if x)) if leaves else (UNKNOWN, "—", "作業の一覧に、このフェーズの作業が無い")
    out["取り決め"] = _agreements(root, res["取り決め"], phase, plan)
    out["成果物"] = docs
    out["予定と実績"], out["計画の見直し"] = _plan(root, phase, a["results"], today, a["weigh"])
    return out


def _agreements(root: pathlib.Path, result: str, phase: dict, plan: dict) -> tuple[str, str, str]:
    import kickoff
    if result == OUT:
        return OUT, "—", "この PJ では、取り決めの表を使っていない" if PC.phase_level(plan, phase) == 1 else "要件定義の終わりに確かめる"
    found, open_ = PC.agreements(root)
    if result != MET:
        why = f"合意していない取り決めが {len(open_)} 件ある" if open_ else f"取り決めの表に、直す所が {len(found)} 件ある"
        return result, f"{len(open_) or len(found)} 件", why
    days = [_s(x.get("agreed_on")) for x in (kickoff.load(root).get("agreements") or {}).values() if isinstance(x, dict) and _s(x.get("agreed_on"))]
    return MET, "0 件", f"{max(days)} に合意した" if days else "すべて合意した"


def _plan(root: pathlib.Path, phase: dict, results: dict, today: dt.date, w: dict | None = None) -> tuple[tuple[str, str, str], tuple[str, str, str]]:
    if not (root / PV.FILE).exists():
        return (UNKNOWN, "—", "承認した計画の写しが無く、数えていない"), (UNKNOWN, "—", "計画を見直した記録を取っていない")
    r, line = results["予定と実績"][0], PV.lines(root)
    days, name = line["delay_business_days"], _s(phase.get("name"))
    if not PV.baseline(root):
        late = (r, "—", "承認した計画の写しが無い" if PV._bases(root) else "始めの計画を承認した記録が無い")
    else:
        w = w or PV.weigh(root, today, name)
        said = [f"承認した計画から {w['days']} 営業日遅れ、{days} 営業日の線を越えた"] if w["over"] else []
        said += [f"終わるはずの作業のうち終わった割合が {w['ratio']} で、計画を見直す線の {line['progress_ratio']:.2f} を下回った"] if w["slow"] else []
        said += w["unknown"] if r != MET else [f"{days} 営業日から計画を見直す決まりである"]
        left = f"{w['days']} 営業日" if r == MET or w["over"] else f"比 {PV._ratio(w['pace']) or 0:.2f}" if r == UNMET else "—"
        late = (r, left, "。".join([*said, *(x for x in (PV.since_first(root, today, name), *w["notes"]) if x)]))
    r, why = results["計画の見直し"]
    review = (r, "1 件", "見直した記録が無い") if "記録が無い" in why else (r, "0 件" if r == MET else "1 件", why if why.startswith("計画") else f"計画の見直し {why}")
    return late, review


def _kept(old: list, new: list[dict], key: str, fields: tuple[str, ...]) -> list[dict]:
    """人が書いた欄（fields）を、同じ物の行（key）から引き継ぐ。"""
    was = {_s(r.get(key)): r for r in old if isinstance(r, dict)}
    return [{**r, **{f: v for f in fields if (v := was.get(_s(r[key]), {}).get(f))}} for r in new]


def measure(root: pathlib.Path, row: dict, conds: list[dict], pr: int | None, today: dt.date) -> dict:
    """道具が数える欄。"""
    plan = PC._load(root, PC.PLAN)
    phase = {**row, **PC._phase_of(plan, row)}
    pr = pr or (int(row["pr"]) if _s(row.get("pr")).isdigit() else None)
    a = PC.assess(root, plan, phase, pr, today, report=True)
    documents, docs = _documents(root, phase, today)
    carried, inner, held = _carried(root, plan, phase, a["works"])
    got = _conditions(root, plan, phase, a, docs, carried, inner, held, today)
    by_hand = [c for c in conds if _s(c.get("check")) not in TEXTS]   # check を書かない条件は、人が確かめて台帳に書いた結果を写す
    return {"conditions": [{"check": k, "text": TEXTS[k], "result": r, "left": left, "evidence": why, **({"held": held} if held and k == "問合せ" else {})} for k, (r, left, why) in got.items()]
            + [{"check": "", "text": _s(c.get("text")), "result": _s(c.get("result")) or UNKNOWN, "left": "—", "evidence": _s(c.get("evidence"))} for c in by_hand],
            "schedule": PC.schedule(root, plan, phase), "documents": documents, "carried": carried}


def refresh(root: pathlib.Path, pid: str, pr: int | None = None, today: dt.date | None = None) -> dict:
    """台帳の reports の行を、今の数で作るか新しくする。人が書いた欄は残す。"""
    today = today or dt.date.today()
    row, conds = PC._rows(root, pid)
    text, doc = (root / PC.FILE).read_text(encoding="utf-8"), PC._load(root, PC.FILE)
    old = next((r for r in doc.get("reports") or [] if isinstance(r, dict) and _s(r.get("id")) == pid), None)
    new = {"written_on": today.isoformat(), **measure(root, row, conds, pr, today)}
    if old is None:
        new = {"id": pid, "written_on": new.pop("written_on"), "asks": [], **new, "lessons": [], "vendor_by": "", "vendor_on": ""}
        text = append_rows(text, "reports", [new]) if doc.get("reports") else text.rstrip("\n") + "\n" + PC._dump({"reports": [new]})
    else:
        new["schedule"] = _kept(old.get("schedule") or [], new["schedule"], "item", ("note",))
        count = {r["ref"]: r["text"] for r in new["carried"] if r["ref"] in (HELD, REST, UNCLEAR)}   # 仮置きと終わっていない作業の行の文は件数を含むので、毎回作り直す
        new["carried"] = [{**r, "text": count.get(r["ref"], r["text"])} for r in _kept(old.get("carried") or [], new["carried"], "ref", ("text", "otherwise"))]
        text = set_fields(text, "reports", pid, new)
        new = {**old, **new}
    PC.yaml.safe_load(text)
    (root / PC.FILE).write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    return new


def write(root: pathlib.Path, pid: str, pr: int | None = None, today: dt.date | None = None) -> int:
    row, _ = PC._rows(root, pid)
    if row.get("status") == PC.STATES[-1]:
        print(f"report: {pid} は承認済。承認した時点の報告を残すため、書き直さない")
        return 1
    r = refresh(root, pid, pr, today)
    state = PC.sync(root, pid, pr, today)   # 同じ冊の台帳のシートと食い違わないように、条件の結果も書く
    print(f"report: {pid} の報告を {PC.FILE} の reports に、完了の条件の結果を台帳に書いた（状態: {state}）。" + summary(row, r))
    empty = [n for k, n in (("asks", "決めてほしいこと（asks）"), ("lessons", "次に生かすこと（lessons）")) if not r.get(k)]
    if empty:
        print(f"report: まだ空の欄: {'・'.join(empty)}。人が書く")
    if refs := [_s(x.get("ref")) for x in r["carried"] if id_shapes.TEXT_RE.search(_s(x.get("text")))]:
        print(f"report: 持ち越す物の文に番号が残る行がある（{'・'.join(refs)}）。carried の text を、番号の無い短い言い方に直す")
    if bad := forbidden(_text(_groups(row, r) + _rest(r)), root):
        print(f"report: 客先に出せない語がある（{'・'.join(bad)}）。言い換えるまで、シートは作らない。{ALLOW}")
    return 0


# ---------------------------------------------------------------- シート
def summary(phase: dict, r: dict) -> str:
    """まとめの文。条件の結果の数と、決めてほしいことの期限から組む。"""
    rows = [c for c in r.get("conditions") or [] if isinstance(c, dict)]
    by = {k: [c for c in rows if c.get("result") == k] for k in (MET, UNMET, OUT)}
    unmet, met, out = by[UNMET], len(by[MET]), len(by[OUT])
    n, unknown = len(rows) - out, len(rows) - out - met - len(unmet)
    head = f"{_s(phase.get('name'))}は、完了の条件 {n} つ"
    word = lambda c: "回答を待つ問合せ {left}" if c.get("held") else SHORT.get(_s(c.get("check")), _s(c.get("text")))   # noqa: E731
    short = "・".join(word(c).format(left=_s(c.get("left"))) for c in unmet)
    if not unmet and not unknown:
        text = head + "をすべて満たした" + (f"（ほかの {out} つは対象外）。" if out else "。")
    else:
        text = f"{head}のうち {met} つを満たした。残る {len(unmet) + unknown} つ" + (
            f"は、{short}である。" if not unknown else "は、まだ確かめていない。" if not unmet
            else f"のうち、満たさない物は {len(unmet)} つ（{short}）、まだ確かめていない物は {unknown} つである。")
    asks = [x for x in r.get("asks") or [] if isinstance(x, dict) and _s(x.get("ask"))]
    dues = sorted(_s(x.get("due")) for x in asks if _s(x.get("due")))
    if len(asks) == 1:
        text += f"{_s(asks[0]['ask']).rstrip('。')}を、{dues[0]} までに決めてほしい。" if dues else f"{_s(asks[0]['ask']).rstrip('。')}を決めてほしい（期限は、まだ書いていない）。"
    elif asks:
        text += f"下の {len(asks)} つを決めてほしい。" + (f"いちばん早い期限は {dues[0]} である。" if dues else "期限は、まだ書いていない。")
    elif unmet or unknown:
        text += "決めてほしいことは、まだ書いていない。"
    return text


def _carried_rows(r: dict, top: int) -> tuple[list[list[str]], list[list[str]]]:
    """持ち越す物の行（番号・中身・担当・期限・間に合わないと）を、1 頁目に出す分と、次の頁からの一覧に出す分に分ける。"""
    rows = [[f"持ち越し {i}", *(_s(x.get(f)) or NOT_YET for f in ("text", "owner", "due", "otherwise"))]
            for i, x in enumerate((x for x in r.get("carried") or [] if isinstance(x, dict)), 1)]
    return rows[:top], rows[top:]


def _rest(r: dict, top: int = TOP) -> list[tuple[str, list]]:
    """次の頁からの、持ち越す物の一覧。無ければ空。"""
    rows = _carried_rows(r, top)[1]
    return [PV._table("次へ持ち越す物", "", CARRIED, [x[1:] for x in rows], [x[0] for x in rows])] if rows else []


def _groups(phase: dict, r: dict, top: int = TOP) -> list[tuple[str, list]]:
    rows = lambda key: [x for x in r.get(key) or [] if isinstance(x, dict)]   # noqa: E731
    hand = lambda key, fields: [[_s(x.get(f)) or NOT_YET for f in fields] for x in rows(key)]   # noqa: E731

    def table(label, no, heads, body, empty=("無い", "—", "—", "—")):
        return PV._table(label, no, ["番号", *heads], body or [list(empty)], None if body else [f"{no} —"])

    def gap(x) -> str:
        n = x.get("late")
        said = "実績の記録が無い" if n in (None, "") else "予定どおり" if n == 0 else f"{n} 営業日の遅れ" if n > 0 else f"{-n} 営業日早い"
        return "。".join(v for v in (said, _s(x.get("note"))) if v)

    def found(x) -> str:
        if x.get("total") in (None, ""):
            return "記録が無い"
        return f"{x['total']} 件" + (f"（残り {x['open']} 件）" if x.get("open") else "（すべて完了）" if x["total"] else "")

    not_yet = (NOT_YET, "—", "—", "—")
    now, more = _carried_rows(r, top)
    now += [["—", f"ほか {len(more)} 件は次の頁", "", "", ""]] if more else []
    carried = PV._table("次へ持ち越す物", "持ち越し", CARRIED, [x[1:] for x in now] or [["無い", "—", "—", "—"]], [x[0] for x in now] or ["持ち越し —"])
    meet = _s(phase.get("approver"))
    return [
        ("まとめ", [("", [(2, 6, [summary(phase, r)])])]),
        table("決めてほしいこと", "確認", ["決めること", "開発側の案", "選ばないと", "期限"], hand("asks", ("ask", "proposal", "otherwise", "due")), not_yet),
        table("完了の条件", "条件", ["確かめること", "結果", "残り", "根拠"], [[_s(x.get(k)) or "—" for k in ("text", "result", "left", "evidence")] for x in rows("conditions")]),
        table("予定と実績", "日程", ["区切り", "予定", "実績", "差と理由"], [[_s(x.get("item")), _s(x.get("plan")), _s(x.get("actual")), gap(x)] for x in rows("schedule")]),
        table("成果物", "成果物", ["成果物", "版", "レビューの指摘", "承認"],
              [[_s(x.get("name")), _s(x.get("version")), found(x), f"{_s(x['approved_on'])} に承認" if _s(x.get("approved_on")) else UNKNOWN if x.get("version") == UNKNOWN else "承認前"]
               for x in rows("documents")], ("発注元がレビューする物は無い", "—", "—", "—")),
        carried,
        table("次に生かすこと", "学び", ["起きたこと", "原因", "直すこと", "いつから"], hand("lessons", ("what", "cause", "fix", "start")), not_yet),
        table("承認", "承認", ["承認する側", "承認した人", "承認した日", "条件"],
              [["受託側", _s(r.get("vendor_by")), _s(r.get("vendor_on")), ""],
               ["発注元" + (f"（{meet}）" if meet else ""), _s(phase.get("approved_by")), _s(phase.get("approved_on")), _s(phase.get("approve_reason"))]]),
    ]


def _text(groups: list) -> str:
    return "\n".join(t for _, rows in groups for _, cells in rows for *_, texts in cells for t in texts)


def add(bk, phase: dict, r: dict, root: pathlib.Path | None = None) -> list[str]:
    """台帳の本に、フェーズの報告を 1 枚足す。返すのは知らせること。"""
    import anchor_sheet
    from openpyxl.styles import Font, PatternFill
    groups, name = _groups(phase, r), _s(phase.get("name"))
    if bad := forbidden(_text(groups + _rest(r)), root):
        return [f"フェーズ完了の報告: {_s(phase.get('id'))} に客先に出せない語がある（{'・'.join(bad)}）。シートを作らなかった。reports の文を言い換える。{ALLOW}"]
    most = max(1, min(TOP, len(_carried_rows(r, 0)[1])))
    ws, fit = anchor_sheet.add_front(bk, f"{name}の完了の報告", LEAD.format(name=name), f"フェーズ完了の報告 {name}", [(_groups(phase, r, n), _rest(r, n)) for n in range(most, 0, -1)],
                                     "review", f"フェーズ完了の報告 {name}（次へ持ち越す物の続き）")
    fill = PatternFill("solid", fgColor="FF" + ST.mix(ST.color("warn"), ST.color("white"), 0.8).lstrip("#").upper())
    for i in range(5, ws.max_row + 1):   # 満たさない条件の結果と残りだけに、変更管理台帳・レビュー指摘表と同じ、対応が要る色を付ける
        if _s(ws.cell(row=i, column=2).value).startswith("条件 ") and ws.cell(row=i, column=4).value == UNMET:
            for j in (4, 5):
                c = ws.cell(row=i, column=j)
                c.fill, c.font = fill, Font(name=c.font.name, sz=c.font.sz, bold=True, color="FF" + ST.color("ng").lstrip("#").upper())
    if fit:   # 1 頁目は、発注元が決めるための 1 枚。続きの一覧は長くてよい
        return []
    label, body = max(groups, key=lambda g: sum(len(t) for _, cells in g[1] for *_, texts in cells for t in texts))
    return [f"フェーズ完了の報告: {name}の報告が 1 頁目に収まらない。いちばん長い節は、{label}（{len(body) - 1} 件）。文を短くするか、終えた物を片づける"]
