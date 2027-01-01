"""終わっていない作業が終わったと出ないことを、機械で作った小さな計画の総当たりで確かめる（tools/plan_review.py・phase_close.py・phase_report.py）。

どの計画も、3 か所（条件「作業がすべて終わっている」・条件「予定と実績」・次へ持ち越す物）の答えを、作る側が先に決めた正解と照らす。

1. 足した作業の元（TRAILS）: 前のフェーズの作業の残りを、後のフェーズへ 1〜3 回送る。正解は、見直しの記録に書いた元だけから決める（told）。名前は正解に使わない
   - 元があれば、つながりを始めまでたどり、通ったフェーズの全部に「終わっていない作業がある」。その作業が終われば「満たす」に戻る
   - 元が無いか誤りなら、足した先より前のフェーズは「未確認」。「新しい作業」なら、前のフェーズに響かない
   - 名前（同じ・違う・「（…の残り）」・別のフェーズの名前を書いた紛らわしい物）を変えても、答えが変わらない
2. 作業を足していない計画（cases）: 元が途中・別のフェーズへ移した・消した・終わった日の記録が無い
   - ア: 本当の元が終わっていないのに、「満たす」か持ち越し「無い」と出さない / イ: 終わっているフェーズを「未確認」と出さない / ウ: 3 か所が食い違わない
   - 見直しを始めていない案件では比べる計画が無く、答えを決められない形がある（LIMITS）。その形は数を照らす
"""
import collections
import datetime as dt
import itertools
import re

import pytest

import change_record
import phase_close as PC
import phase_report as PR
import plan_review as PV
import wbs_sheet

MET, UNMET, UNKNOWN, OUT = PC.RESULTS
START = dt.date(2027, 3, 1)


def row(phase, task, deliverable, start, end, scope="棚卸", uid=""):
    return {"uid": uid or f"w-{phase}{scope}{deliverable}{task}", "phase": str(phase + 1), "area": "アプリ", "scope": scope, "task": task, "deliverable": deliverable, "by": "PM", "steps": [],
            "start": start.isoformat(), "end": end.isoformat(), "status": "未着手"}


def whole(names, spans, items):
    """PJ 計画の原本の形。"""
    return {"milestones": [], "wbs": {"holidays": [], "items": items},
            "master_schedule": {"phases": [{"uid": f"p-{i + 1}", "id": f"PH-{i + 1}", "name": n, "start": a.isoformat()[:7], "end": b.isoformat()[:7], "wbs": [str(i + 1)]} for i, (n, (a, b)) in enumerate(zip(names, spans))]},
            "schedule": [{"wbs": str(i + 1), "task": n, "start": a.isoformat(), "end": b.isoformat()} for i, (n, (a, b)) in enumerate(zip(names, spans))]}


def finish(x, on=""):
    x.update(status="完了", actual_start=on or x["start"], actual_end=on or x["end"])


def copy_of(version, p):
    """計画の版の写し。"""
    phases = [{k: v for k, v in x.items() if k != "wbs"} for x in p["master_schedule"]["phases"]]
    return {"version": version, "phases": phases, "holidays": [], "milestones": [], "works": PV._works(p), "ended": PV.ended_in(p)}


def review(version, added=None, approved=True, moves=()):
    """計画の見直しの 1 行。added は足した作業の元の行（None なら欄ごと無い）。moves は、この版で無くなったフェーズの行き先と、替えた手順の行。"""
    sure = {f"approved_{s}_{k}": v for s in ("vendor", "client") for k, v in (("by", "人"), ("on", START.isoformat()))} if approved else {}
    return {"id": str(version), "version": version, "trigger": PV.TRIGGERS[0], "result": "見直す", "contract_change": "不要",
            **({"based_on": START.isoformat(), "copy_sha": "x", "added_sha": PV.seal(added or [], moves)} if approved else {}), **sure, **({} if added is None else {"added": added})}


# ---------------------------------------------------------------- 道具に答えさせる
@pytest.fixture
def ask(tmp_path_factory):
    """(見直しの記録, 写し, 今の計画, 日, フェーズ) → (条件「作業」, 条件「予定と実績」, 持ち越しの行)。原本を読む所だけを、作った計画に替える。記録が None なら、見直しを始めていない案件。"""
    roots = {k: tmp_path_factory.mktemp("started" if k else "not") for k in (True, False)}
    (roots[True] / PV.FILE).parent.mkdir(parents=True)
    (roots[True] / PV.FILE).write_text("{}", encoding="utf-8")
    held: dict = {}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(PV, "_load", lambda path: held.get(path.name, {}) if path else {})
        m.setattr(PV, "_source", lambda root, name: held.get(name, {}))
        m.setattr(PV, "_now", lambda root: held["now"])
        m.setattr(PV, "_digest", lambda path: "x")
        m.setattr(PC, "_load", lambda root, rel: held.get(rel.split("/")[-1], {}))
        m.setattr(PC, "docs_result", lambda *_: (OUT, ""))
        m.setattr(PR.CL, "_names_of", lambda root: {})
        m.setattr(PV.CL, "load", lambda root: [{"id": "CR-001", "decision": "承認"}])
        m.setattr(change_record, "main_ref", lambda root: None)                            # git の無い案件として読む（1 組ごとに git を呼ばない）
        m.setattr(wbs_sheet, "default_catalog", lambda: {"documents": []})                  # 文書の目録は、作業の数に関わらない

        def run(reviews, copies, p, today, i, dropped=(), more=None):
            root = roots[reviews is not None]
            now = held["now"] if held.get("plan.yaml") is p else PV.plan_rows(p)
            held.clear()
            held.update({"plan.yaml": p, "now": now, "plan-reviews.yaml": {"reviews": reviews or [], "dropped": list(dropped), **(more or {})}} | {f"v{c['version']}.yaml": c for c in copies})
            phase = p["master_schedule"]["phases"][i]
            a = PC.assess(root, p, phase, today=today, report=True)
            carried, inner, kept = PR._carried(root, p, phase, a["works"])
            got = PR._conditions(root, p, phase, a, (OUT, "—", ""), carried, inner, kept, today)
            return got["WBS"], got["予定と実績"], carried
        run.root = roots[True]
        yield run


def counted(carried):
    return sum(int(x) for r in carried for x in re.findall(r"作業 (\d+) 件", r["text"]))


# ---------------------------------------------------------------- 1. 足した作業の元
STEPS = ("基本設計", "詳細設計", "実装（単体のテストを含む）", "結合テスト")      # 片方がもう片方を含む名前と、かっこ書きのある名前
PATHS = [p for n in (2, 3, 4) for p in itertools.combinations(range(len(STEPS)), n)]      # 元のフェーズから、送った先を順に
ORIGINS = ("番号", "フェーズ", "新しい", "無し", "誤り")
WRONG = ("無い番号", "後のフェーズ", "同じフェーズ", "混ぜた", "文")
STYLES = ("同じ", "違う", "（…の残り）", "紛らわしい")
STATES = ("まだ", "終わった", "日の記録が無い")
LAYOUTS = [(False, False, False), (True, False, False), (True, True, False), (True, False, True), (False, True, False)]   # どのフェーズにも初めから同じ名前の作業がある / 足した作業を一覧の前に置く / 終わりの日もその作業と同じ
CHANGES = ("", "元", "先", "番号")                                                                                      # 今の計画で名前を直したフェーズ（番号は、先頭に段を足して PH-1 から振り直す）
Trail = collections.namedtuple("Trail", "path origins wrong state approved layout change")
TASK, MADE = "棚卸（画面）", "画面詳細設計書（棚卸）"


def trails(full=False):
    """確かめる組。full でなければ、並べ方と名前の直しは 1 組に 1 つずつ順に当てる。"""
    base = [(p, (*first, last), s, a) for p in PATHS for first in itertools.product(ORIGINS[:4], repeat=len(p) - 2) for last in ORIGINS for s in STATES for a in (True, False)]
    for n, (path, origins, state, approved) in enumerate(base):
        if full:
            yield from (Trail(path, origins, w, state, approved, x, c) for w in (WRONG if origins[-1] == "誤り" else WRONG[:1]) for x in LAYOUTS for c in CHANGES)
        else:
            yield Trail(path, origins, WRONG[n // 7 % 5], state, approved, LAYOUTS[n % 5], CHANGES[n % 4])


def told(t):
    """記録に書いた元から決めた正解: (終わっていない作業があるフェーズ, 元が分からず「未確認」のフェーズ)。"""
    passed, hidden = set(), set()
    for j in range(len(t.path) - 1, 0, -1):
        how = t.origins[j - 1]
        if how in ("番号", "フェーズ"):
            passed.add(t.path[j - 1])
        elif how in ("無し", "誤り"):
            hidden = set(range(t.path[j]))
        if how != "番号":
            break
    return passed, hidden - passed


def style_of(style, j, to):
    """j 回目に足す作業の (作業の名前, 成果物の名前)。"""
    return {"同じ": (TASK, MADE), "違う": ("見直し", f"受入の前の見直し {j}"), "（…の残り）": (TASK, f"{MADE}（{STEPS[0]}の残り）"), "紛らわしい": ("作成", f"棚卸の表（{STEPS[to]}の残り）")}[style]


def journey(t, style):
    """(見直しの記録, 写し, 今の計画, 確かめる日)。"""
    twins, front, same = t.layout
    spans = [(START + dt.timedelta(days=i * 42), START + dt.timedelta(days=i * 42 + 39)) for i in range(len(STEPS))]
    items = [row(i, f"{STEPS[i]}の取りまとめ", f"{STEPS[i]}の記録", a, b, "共通") for i, (a, b) in enumerate(spans)]
    items += [row(i, TASK, MADE, a, b - dt.timedelta(days=7)) for i, (a, b) in enumerate(spans) if twins or i == t.path[0]]
    sent = [next(x for x in items if x["phase"] == str(t.path[0] + 1) and x["deliverable"] == MADE)]
    copies, reviews = [copy_of(1, whole(STEPS, spans, items))], [review(1)]
    for j, to in enumerate(t.path[1:], 1):
        before = sent[-1]["uid"]
        x = row(to, *style_of(style, j, to), spans[to][0], spans[to][1] - dt.timedelta(days=7 if same else 10), uid=f"w-sent{j}")
        items.insert(0 if front else len(items), x)
        how, approved = t.origins[j - 1], t.approved or j < len(t.path) - 1
        value = {"番号": [before], "フェーズ": [f"PH-{t.path[j - 1] + 1}"], "新しい": "新しい作業", "無し": "",
                 "誤り": {"無い番号": ["w-ffffffff"], "後のフェーズ": [f"PH-{to + 2}"], "同じフェーズ": [f"PH-{to + 1}"], "混ぜた": [before, "新しい作業"], "文": "棚卸の残り"}[t.wrong]}[how]
        added = None if how == "無し" and approved else [{"uid": x["uid"], "name": x["deliverable"], "phase": STEPS[to], "from": value}]
        copies.append(copy_of(j + 1, whole(STEPS, spans, items)))
        reviews.append(review(j + 1, added, approved))
        sent.append(x)
    turned, today = {"元": t.path[0], "先": t.path[-1]}.get(t.change), spans[t.path[-1] - 1][1]
    last = sent[-1]
    for x in items:
        if x is not last and x["end"] <= today.isoformat():
            finish(x)
    if t.state == "終わった":
        finish(last, today.isoformat())
    elif t.state == "日の記録が無い":
        last.update(status="完了")
    p = whole([f"改めた工程 {i + 1}" if i == turned else n for i, n in enumerate(STEPS)], spans, items)
    if t.change == "番号":
        phases = p["master_schedule"]["phases"]
        phases.append({**phases[0], "uid": "p-new", "name": "方式の確かめ", "wbs": ["9"]})
        for i, x in enumerate([phases[-1], *phases[:-1]], 1):
            x["id"] = f"PH-{i}"
    return reviews, copies, p, today


def expected(t, i):
    """(条件「作業」の結果, 残り, 条件「予定と実績」の結果, 持ち越しの件数)。"""
    passed, hidden = told(t)
    if t.state == "終わった" or i not in passed | hidden:
        return MET, "0 件", MET, 0
    return UNMET if i in passed and t.state == "まだ" else UNKNOWN, "1 件", UNKNOWN, 1


def answers(ask, t, style):
    reviews, copies, p, today = journey(t, style)
    out = {}
    for i in range(t.path[-1]):
        works, late, carried = ask(reviews, copies, p, today, i)
        out[i] = (works[0], works[1], late[0], counted(carried))
    return out, bool(PV.unsourced(ask.root, reviews[-1]["id"]))


def walk(ask, chosen):
    """(確かめた組の数, 正解と違った [(組, 名前, フェーズ, 正解, 答え)])。"""
    asked, bad = 0, []
    for t in chosen:
        for style in STYLES:
            got, stopped = answers(ask, t, style)
            asked += len(got) + 1
            bad += [(t, style, STEPS[i], expected(t, i), x) for i, x in got.items() if x != expected(t, i)]
            if stopped != (t.origins[-1] in ("無し", "誤り")):
                bad.append((t, style, "見直しの検査", not stopped, stopped))
    return asked, bad


@pytest.mark.parametrize("sends", (1, 2, 3))
def test_足した作業の元の総当たりで_名前によらず_記録に書いた元のとおりの答えになる(ask, sends):
    asked, bad = walk(ask, (t for t in trails() if len(t.path) == sends + 1))
    print(f"確かめた組 {asked}・違い {len(bad)}")
    assert (len(bad), bad[:3]) == (0, [])


# ---------------------------------------------------------------- 2. 作業を足していない計画
NAMES, NEW = ("設計", "実装", "結合テスト", "総合テスト"), ("詳しい設計", "開発", "つなぐ試験", "通しの試験")
DAYS = ("順", "重なる", "同じ日")                     # フェーズの並び方: 前が終わってから次 / 重なる / 足した先より前が全部同じ日に終わる
SHARE = ("成果物", "作業")                            # いくつかのフェーズにある同じ名前: 成果物も作業も同じ / 作業の名前だけ同じ
WHAT = ("何もしない", "元が途中", "記録が無い", "消した", "移した")
RENAMES = ("無し", "足した先", "元")
Case = collections.namedtuple("Case", "count origin to holders share days what rename started")
LIMITS = ("消した", "移した", "記録が無い")           # 見直しを始めていない案件で、比べる承認した計画が無く、答えを決められない形


def cases():
    for count in (3, 4):
        for to in range(1, count):
            for origin in range(to):
                others = [i for i in range(count) if i != origin]
                for holders in itertools.chain.from_iterable(itertools.combinations(others, n) for n in range(count)):
                    for share, days, what, rename in itertools.product(SHARE if holders else SHARE[:1], DAYS if to > 1 else DAYS[:2], WHAT, RENAMES):
                        yield Case(count, origin, to, {origin, *holders}, share, days, what, rename, True)
                        if days == "順" and rename == "無し":
                            yield Case(count, origin, to, {origin, *holders}, share, days, what, rename, False)


def span(c, i):
    """フェーズの始めと終わり。"""
    a, b = {"重なる": (i * 14, 90 + i * 14)}.get(c.days, (i * 42, i * 42 + 39))
    if c.days == "同じ日" and i < c.to:
        b = (c.to - 1) * 42 + 39
    return START + dt.timedelta(days=a), START + dt.timedelta(days=b)


def thing(c, i):
    """同じ名前を持つ作業の (作業の名前, 成果物の名前)。"""
    return ("棚卸の表の作成", "棚卸の表") if c.share == "成果物" else ("棚卸（画面）", f"{NAMES[i]}でできる物")


def plan(c, names=NAMES):
    items = []
    for i in range(c.count):
        a, b = span(c, i)
        items.append(row(i, f"{NAMES[i]}の取りまとめ", f"{NAMES[i]}の記録", a, b, "共通"))
        if i in c.holders:
            items.append(row(i, *thing(c, i), a, b - dt.timedelta(days=7)))
    return whole(names[:c.count], [span(c, i) for i in range(c.count)], items)


def now(c):
    """今の計画と、確かめる日（移した先より前のフェーズが、全部終わった日）。"""
    turned = {"足した先": c.to, "元": c.origin}.get(c.rename)
    p, today = plan(c, [NEW[i] if i == turned else n for i, n in enumerate(NAMES)]), max(span(c, i)[1] for i in range(c.to))
    for x in p["wbs"]["items"]:
        if x["end"] <= today.isoformat():
            finish(x)
    mine = next(x for x in p["wbs"]["items"] if x["phase"] == str(c.origin + 1) and x["deliverable"] == thing(c, c.origin)[1])
    if c.what == "消した":
        p["wbs"]["items"].remove(mine)
    elif c.what != "何もしない":
        mine.update({"元が途中": {"status": "進行中", "actual_end": ""}, "記録が無い": {"actual_end": ""},
                     "移した": {"phase": str(c.to + 1), "status": "未着手", "actual_start": "", "actual_end": "", "end": span(c, c.to)[1].isoformat()}}[c.what])
    return p, today


def wrong(c, i, got):
    """守る事に外れた記号。"""
    works, late, carried = got
    bad, open_ = set(), c.what != "何もしない" and i == c.origin
    if open_ and (works[0] == MET or c.started and late[0] == MET and works[0] == UNKNOWN or not carried):
        bad.add("ア")
    if not open_ and (works[0] != MET or carried or c.started and c.what == "何もしない" and late[0] != MET):      # ほかは、前のフェーズの確かめられない物が、後のフェーズの「予定と実績」にも出る（前の残りを隠さないため）
        bad.add("イ")
    if (works[0] == MET) != (not carried) or f"{counted(carried)} 件" != works[1] or c.started and works[0] == UNKNOWN and late[0] == MET:
        bad.add("ウ")
    return bad


@pytest.mark.parametrize("count, days", [(n, d) for n in (3, 4) for d in DAYS], ids=str)
def test_作業を足していない計画で_終わっていない作業を終わったと言わず_3_か所がそろう(ask, count, days):
    bad, blind, asked = collections.defaultdict(list), [0, 0], 0
    for c in cases():
        if (c.count, c.days) != (count, days) or count == 4 and (not c.started or c.rename != "無し"):
            continue
        p, today = now(c)
        for i in range(c.to):
            asked += 1
            found = wrong(c, i, ask([review(1)] if c.started else None, [copy_of(1, plan(c))], p, today, i))
            if not c.started and c.what in LIMITS and i == c.origin:      # 答えを決められない形は、食い違い（ウ）だけを見て、外れた数を別に数える
                blind = [blind[0] + 1, blind[1] + ("ア" in found)]
                found -= {"ア"}
            for k in found:
                bad[k].append((c, NAMES[i]))
    print(f"確かめた組 {asked}・" + "・".join(f"{k} {len(bad[k])}" for k in "アイウ") + f"・決められない形 {blind[0]}（満たすと出た {blind[1]}）")
    assert {k: (len(v), v[:3]) for k, v in bad.items() if v} == {}
    assert blind[0] == blind[1]                                        # 決められない形は、どれも見ていないことを根拠に書く側（条件「WBS」の 1 文）で受ける
