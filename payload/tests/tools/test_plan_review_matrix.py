"""終わっていない作業が終わったと出ないことを、機械で作った小さな計画の総当たりで確かめる（tools/plan_review.py・phase_close.py・phase_report.py）。

計画を作る側は、足した作業がどのフェーズの残りかを知っている。道具には名前・フェーズ・日付だけを渡し、3 か所（条件「作業がすべて終わっている」・条件「予定と実績」・次へ持ち越す物）の答えを照らす。
- ア: 本当の元が終わっていないのに、「満たす」か持ち越し「無い」と出さない
- イ: 残りが 1 つも無い計画で、「未確認」と出さない。残りがあっても、元でないフェーズは「満たす」のまま
- ウ: 3 か所が食い違わない
- エ: 元を 1 つに決められない形は、候補のどのフェーズも「未確認」

振らない物（名前だけでは分からず、作業に印を付けて結ぶ直しで扱う）: 残りを 2 回送った形と、「持ち越し分」などの言い換え。
答えを決められない形は、LIMITS に理由と件数を書いて数える。件数が変われば落ちる。
"""
import collections
import datetime as dt
import itertools
import re

import pytest

import phase_close as PC
import phase_report as PR
import plan_review as PV
import wbs_sheet

MET, UNMET, UNKNOWN, OUT = PC.RESULTS
NAMES, NEW = ("設計", "実装", "結合テスト", "総合テスト"), ("詳しい設計", "開発", "つなぐ試験", "通しの試験")
DAYS = ("順", "重なる", "同じ日")                     # フェーズの並び方: 前が終わってから次 / 重なる / 足した先より前が全部同じ日に終わる
SHARE = ("成果物", "作業")                            # いくつかのフェーズにある同じ名前: 成果物も作業も同じ / 作業の名前だけ同じ
WORDS = ("（残り）", "（続き）", "残作業", "同じ名前")  # 足す作業の名前。「残作業」は作業の名前で書く。「同じ名前」は残りと言わない
WHEN = {"早い": -7, "同じ": 0, "遅い": 7}              # 足す作業の終わりの日（元の終わりの日からの日数）
SENT = [("残り", w, e) for w in WORDS for e in WHEN] + [("終わった残り", w, "同じ") for w in WORDS]
REST = [(x, "", "") for x in ("何もしない", "別の物", "元が途中", "記録が無い", "消した", "移した")]
RENAMES = ("無し", "足した先", "元")
Case = collections.namedtuple("Case", "count origin to holders share days what word when rename started")
LIMITS = {
    "飛び越した": "同じ名前の作業がある途中のフェーズを飛び越して送った残り。名前では、いちばん近いフェーズの残りと見分けが付かず、近い方に結ぶ",
    "見直し前": "計画の見直しを始めていない案件で、ほかのフェーズへ動かした・消した・終わった日を書いていない作業。比べる承認した計画が無い（条件「予定と実績」は「未確認」のまま）",
}


def cases():
    for count in (3, 4):
        for to in range(1, count):
            for origin in range(to):
                others = [i for i in range(count) if i != origin]
                for holders in itertools.chain.from_iterable(itertools.combinations(others, n) for n in range(count)):
                    for share, days, (what, word, when), rename in itertools.product(SHARE if holders else SHARE[:1], DAYS if to > 1 else DAYS[:2], [*SENT, *REST], RENAMES):
                        yield Case(count, origin, to, {origin, *holders}, share, days, what, word, when, rename, True)
                        if days == "順" and rename == "無し":
                            yield Case(count, origin, to, {origin, *holders}, share, days, what, word, when, rename, False)


def keep(c):
    """毎回確かめる組か。フェーズ 3 つは全部。4 つは、3 つでは作れない並び（足した先の後ろにもフェーズがある・前の候補が 3 つになる）で、名前と日付だけを振る。"""
    return c.count == 3 or c.started and c.rename == "無し" and (c.origin, c.to) in ((0, 2), (1, 2), (1, 3)) and c.what in ("残り", "何もしない") and c.word != "（続き）"


# ---------------------------------------------------------------- 計画を作る
START = dt.date(2027, 3, 1)


def span(c, i):
    """フェーズの始めと終わり。"""
    a, b = {"重なる": (i * 14, 90 + i * 14)}.get(c.days, (i * 42, i * 42 + 39))
    if c.days == "同じ日" and i < c.to:
        b = (c.to - 1) * 42 + 39
    return START + dt.timedelta(days=a), START + dt.timedelta(days=b)


def thing(c, i):
    """同じ名前を持つ作業の (作業の名前, 成果物の名前)。"""
    return ("棚卸の表の作成", "棚卸の表") if c.share == "成果物" else ("棚卸（画面）", f"{NAMES[i]}でできる物")


def row(phase, task, deliverable, start, end, scope="棚卸"):
    return {"phase": str(phase + 1), "area": "アプリ", "scope": scope, "task": task, "deliverable": deliverable, "by": "PM", "steps": [],
            "start": start.isoformat(), "end": end.isoformat(), "status": "未着手"}


def plan(c, names=NAMES):
    items = []
    for i in range(c.count):
        a, b = span(c, i)
        items.append(row(i, f"{NAMES[i]}の取りまとめ", f"{NAMES[i]}の記録", a, b, "共通"))
        if i in c.holders:
            items.append(row(i, *thing(c, i), a, b - dt.timedelta(days=7)))
    return {"milestones": [], "wbs": {"holidays": [], "items": items},
            "master_schedule": {"phases": [{"id": f"PH-{i + 1}", "name": names[i], "start": span(c, i)[0].isoformat()[:7], "end": span(c, i)[1].isoformat()[:7], "wbs": [str(i + 1)]}
                                           for i in range(c.count)]},
            "schedule": [{"wbs": str(i + 1), "task": names[i], "start": span(c, i)[0].isoformat(), "end": span(c, i)[1].isoformat()} for i in range(c.count)]}


def finish(x):
    x.update(status="完了", actual_start=x["start"], actual_end=x["end"])


def now(c):
    """今の計画と、確かめる日（足した先より前のフェーズが、全部終わった日）。"""
    turned = {"足した先": c.to, "元": c.origin}.get(c.rename)
    names = [NEW[i] if i == turned else n for i, n in enumerate(NAMES)]
    p, today = plan(c, names), max(span(c, i)[1] for i in range(c.to))
    for x in p["wbs"]["items"]:
        if x["end"] <= today.isoformat():
            finish(x)
    task, made = thing(c, c.origin)
    mine = next(x for x in p["wbs"]["items"] if x["phase"] == str(c.origin + 1) and x["deliverable"] == made)
    last = dt.date.fromisoformat(mine["end"])
    if c.what in ("残り", "終わった残り"):
        name = {"残作業": ("作成", f"{task}の残作業"), "同じ名前": (task, made)}.get(c.word, (task, f"{made}{c.word}"))
        x = row(c.to, *name, span(c, c.to)[0], last + dt.timedelta(days=WHEN[c.when]))
        p["wbs"]["items"].append(x)
        if c.what == "終わった残り":
            finish(x)
    elif c.what == "別の物":
        p["wbs"]["items"].append(row(c.to, "出庫の確かめ", "出庫の記録", *span(c, c.to)))
    elif c.what == "消した":
        p["wbs"]["items"].remove(mine)
    elif c.what != "何もしない":
        mine.update({"元が途中": {"status": "進行中", "actual_end": ""}, "記録が無い": {"actual_end": ""},
                     "移した": {"phase": str(c.to + 1), "status": "未着手", "actual_start": "", "actual_end": "", "end": span(c, c.to)[1].isoformat()}}[c.what])
    return p, today


# ---------------------------------------------------------------- 本当の答え
def truth(c):
    """(終わっていない作業を持つと言うべきフェーズ, 決められない形か, 答えを決められない理由)。"""
    if c.what in ("何もしない", "別の物", "終わった残り"):
        return set(), False, ""
    if c.what != "残り":
        return {c.origin}, False, "" if c.started or c.what == "元が途中" else "見直し前"
    if c.word == "同じ名前" and c.to in c.holders and c.share == "成果物":
        return set(), False, ""                      # 足した先にも初めからある物を、もう 1 件足しただけ（議事録など）。残りではない
    if not c.started:
        return {c.origin}, False, "見直し前"
    alike = {c.origin} if c.share == "作業" and c.word != "残作業" else {i for i in c.holders if i < c.to}      # 名前が同じだけ合う、前のフェーズ
    if len(alike) > 1 and (c.days == "同じ日" or c.word == "同じ名前"):      # まったく同じ名前が増えると、どれが増えたかも分からない
        return alike, True, ""
    return {c.origin}, False, "" if c.origin == max(alike) else "飛び越した"


# ---------------------------------------------------------------- 道具に答えさせる
@pytest.fixture(scope="module")
def ask(tmp_path_factory):
    """(計画, 日, フェーズ) → (条件「作業」, 条件「予定と実績」, 持ち越しの終わっていない作業の行)。原本を読む所だけを、作った計画に替える。"""
    roots = {k: tmp_path_factory.mktemp("started" if k else "not") for k in (True, False)}
    (roots[True] / PV.FILE).parent.mkdir(parents=True)
    (roots[True] / PV.FILE).write_text("{}", encoding="utf-8")
    held: dict = {}
    sure = {f"approved_{s}_{k}": v for s in ("vendor", "client") for k, v in (("by", "人"), ("on", START.isoformat()))}
    review = {"id": "1", "version": 1, "trigger": PV.TRIGGERS[0], "result": "見直す", "contract_change": "不要", "based_on": START.isoformat(), "copy_sha": "x", **sure}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(PV, "_load", lambda path: held.get(path.name, {}) if path else {})
        m.setattr(PV, "_source", lambda root, name: held.get(name, {}))
        m.setattr(PV, "_now", lambda root: held["now"])
        m.setattr(PV, "_digest", lambda path: "x")
        m.setattr(PC, "_load", lambda root, rel: held.get(rel.split("/")[-1], {}))
        m.setattr(PC, "docs_result", lambda *_: (OUT, ""))
        m.setattr(PR.CL, "_names_of", lambda root: {})
        m.setattr(wbs_sheet, "default_catalog", lambda: {"documents": []})                  # 文書の目録は、作業の数に関わらない

        def run(c, base, p, today, i):
            root = roots[c.started]
            held.update({"plan.yaml": p, "now": held["now"] if held.get("plan.yaml") is p else PV._keyed(p), "plan-reviews.yaml": {"reviews": [review]} if c.started else {}, "v1.yaml": base})
            phase = p["master_schedule"]["phases"][i]
            a = PC.assess(root, p, phase, today=today, report=True)
            carried, inner, kept = PR._carried(root, p, phase, a["works"])
            got = PR._conditions(root, p, phase, a, (OUT, "—", ""), carried, inner, kept, today)
            return got["WBS"], got["予定と実績"], carried
        yield run


def wrong(c, i, open_, tied, got):
    """守る事に外れた記号。"""
    works, late, carried = got
    bad = set()
    calm = c.what in ("何もしない", "別の物", "終わった残り") or c.what == "残り" and c.word != "同じ名前"      # ほかは、前のフェーズの確かめられない物が、後のフェーズの「予定と実績」にも出る（前の残りを隠さないため）
    if i in open_ and (works[0] == MET or c.started and late[0] == MET and works[0] == UNKNOWN or not carried):
        bad.add("ア")
    if i not in open_ and (works[0] != MET or carried or c.started and (calm or not open_) and late[0] != MET):
        bad.add("イ")
    n = sum(int(x) for r in carried for x in re.findall(r"作業 (\d+) 件", r["text"]))
    if (works[0] == MET) != (not carried) or f"{n} 件" != works[1] or c.started and works[0] == UNKNOWN and late[0] == MET:
        bad.add("ウ")
    if tied and i in open_ and {works[0], late[0]} != {UNKNOWN}:
        bad.add("エ")
    return bad


def survey(ask, chosen):
    """(確かめた組の数, {外れた記号: [(計画, フェーズ)]}, {決められない理由: アに外れた数})。"""
    bad, limits, asked, bases = collections.defaultdict(list), collections.Counter(), 0, {}
    for c in chosen:
        key = (c.count, c.to if c.days == "同じ日" else 0, frozenset(c.holders), c.share, c.days)
        if key not in bases:
            first = plan(c)
            bases[key] = {"version": 1, "phases": first["master_schedule"]["phases"], "holidays": [], "milestones": [], "works": PV._works(first)}
        p, today = now(c)
        open_, tied, limit = truth(c)
        for i in range(c.to):
            asked += 1
            got = ask(c, bases[key], p, today, i)
            found = wrong(c, i, open_, tied, got)
            if limit == "飛び越した" and "足した 1 件" not in got[1][2]:      # 元を見分けられなくても、足した件数は必ず根拠に出る
                found.add("ウ")
            if limit and found & {"ア", "イ"}:       # 答えを決められない形は、食い違い（ウ）だけを見て、外れた数を別に数える
                limits[limit] += "ア" in found
                found -= {"ア", "イ"}
            for k in found:
                bad[k].append((c, NAMES[i]))
    return asked, bad, dict(limits)


# {(フェーズの数, 並び方): {決められない理由: 本当の元が「満たす」と出る数}}。0 でない所は、名前だけでは直せない
COUNTS = {(3, "順"): {"見直し前": 297, "飛び越した": 72}, (3, "重なる"): {"飛び越した": 72}, (3, "同じ日"): {},
          (4, "順"): {"飛び越した": 72}, (4, "重なる"): {"飛び越した": 72}, (4, "同じ日"): {}}


@pytest.mark.parametrize("count, days", COUNTS, ids=lambda x: str(x))
def test_総当たりの計画で_終わっていない作業を終わったと言わず_3_か所がそろう(ask, count, days):
    asked, bad, limits = survey(ask, (c for c in cases() if keep(c) and (c.count, c.days) == (count, days)))
    print(f"確かめた組 {asked}・" + "・".join(f"{k} {len(bad[k])}" for k in "アイウエ") + f"・決められない形で外れた {limits}")
    assert {k: (len(v), v[:3]) for k, v in bad.items() if v} == {}
    assert limits == COUNTS[count, days] and set(limits) <= set(LIMITS)
