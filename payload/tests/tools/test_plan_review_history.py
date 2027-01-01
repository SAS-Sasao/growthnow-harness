"""版を重ねる計画の歴史をくじで作り、行の uid と見直しの記録だけで、道具の答えが正解と合うことを総当たりで確かめる（tools/plan_review.py・phase_close.py・phase_report.py）。

正解は、試験の側が持つ歴史（World）から、次の決まりだけで出す。道具の関数は使わない。
- 行が通ったフェーズ = 各版でその行があったフェーズと、元をたどった先の行が通ったフェーズの全部
- フェーズの「作業」は、そのフェーズを通った行が全部終わっているときだけ「満たす」。後のフェーズへ移した行も、終わるまで「満たさない」
- 無くなったフェーズ（分けた・束ねた）は、記録に書いた行き先で見る。段と一緒に行き先へ入った行は入った先だけ、ほかのフェーズへ移した行と番号で書いた元は行き先の全部
- 手順は、行の中の名前だけで見分ける。名前を直した手順は同じ手順、承認した変更で無くした手順は数えない
- 元・外した記録・引き継いだ記録・行き先・手順の替えの記録がそろった計画は、止めない。1 つ欠ければ止め、終わっていない物が通ったフェーズを「満たす」と出さない

くじの種は固定する。名前は、同じ名前が多い組と、全部違う組の両方を回す。
"""
import collections
import copy
import datetime as dt
import random

import pytest

import plan_review as PV
import replan_case as C
from test_plan_review_matrix import MET, OUT, START, UNKNOWN, UNMET, ask, counted, review  # noqa: F401

D = dt.date.fromisoformat
NEW = "新しい作業"
SPAN = [(START + dt.timedelta(days=i * 42), START + dt.timedelta(days=i * 42 + 39)) for i in range(6)]
FEW = [("画面", "棚卸の画面"), ("見直し", "棚卸の画面"), ("画面", "棚卸の画面（残り）")]
STEPS = ("作成", "レビュー")


class World:
    """くじで動かす計画。フェーズと行は、作った順の番号で持つ（道具には uid と記録だけが見える）。"""

    def __init__(self, seed: int, same: bool):
        self.rnd, self.same, self.n = random.Random(seed), same, 0
        self.phases = [{"k": f"P{i}", "name": n, "at": i, "id": f"PH-{i + 1}"} for i, n in enumerate(("要件定義", "設計", "実装", "結合テスト", "総合テスト"))]
        self.rows, self.every, self.dropped, self.log, self.to, self.swaps = [], {}, [], [], [], []
        for i in range(5):
            self.add(f"P{i}", ("取りまとめ", f"{self.phases[i]['name']}の記録"))
        for i in (1, 1, 2, 2, 3):
            self.add(f"P{i}", self.name())
        self.copies, self.reviews = [], []

    # ---- 部品
    def name(self):
        self.n += 1
        return self.rnd.choice(FEW) if self.same else (f"作業 {self.n}", f"成果物 {self.n}")

    def phase(self, k):
        return next(p for p in self.phases if p["k"] == k)

    def spot(self, k):
        return next(i for i, p in enumerate(self.phases) if p["k"] == k)

    def add(self, k, name, src=None, at=None, end=""):
        r = {"u": f"w-{len(self.every):08x}", "phase": k, "task": name[0], "made": name[1], "src": src, "was": set(), "named": set(), "before": set(), "done": {}, "off": False, "names": {s: s for s in STEPS},
             "end": end or SPAN[self.phase(k)["at"]][1].isoformat(), "steps": self.rnd.random() < .5}
        self.every[r["u"]] = r
        if isinstance(src, str):
            r["named"] = {src}                                                # 番号で書いた元
        for s in src or [] if not isinstance(src, str) else []:
            self.pass_on(self.every[s])
        self.rows.insert(len(self.rows) if at is None else at, r)
        return r

    def finish(self, r, on):
        r["done"] = dict.fromkeys(r["names"], min(r["end"], on))

    def ended(self, r):
        return set(r["done"]) >= set(r["names"])

    def leave(self, r):
        """行を一覧から無くす。通ったフェーズは、引き継いだ行が持つ。"""
        self.rows.remove(r)
        self.pass_on(r)

    def pass_on(self, r):
        for x in self.every.values() if r not in self.rows else []:
            if isinstance(x["src"], list) and r["u"] in x["src"]:
                x["was"], x["named"] = x["was"] | r["was"], x["named"] | r["named"]
                self.pass_on(x)

    # ---- 版と版の間に起きること
    def turn(self, now: int):
        """now 番目のフェーズの終わりに、計画を 1 回組み直す。"""
        rnd, today = self.rnd, SPAN[now][1].isoformat()
        for r in self.rows:                                                   # 予定どおり終わった物と、途中で残った物
            if r["end"] <= today and not self.ended(r):
                if rnd.random() < .6:
                    self.finish(r, today)
                elif r["steps"]:
                    r["done"] = {next(iter(r["names"])): r["end"]}                # 始めの手順だけ終わった
        left = [r for r in self.rows if not self.ended(r) and self.phase(r["phase"])["at"] <= now]
        rnd.shuffle(left)
        for r in left[:3]:
            if r not in self.rows or self.ended(r):                           # 先に束ねた
                continue
            later = [p["k"] for p in self.phases if p["at"] > max(now, self.phase(r["phase"])["at"]) or p["at"] == 4]
            if later:                                                         # 終わりの段まで合わさっていれば、送る先が無い
                self.move(r, rnd.choice(later), today)
        if rnd.random() < .5:
            self.add(rnd.choice(self.phases)["k"], self.name(), at=rnd.choice((None, 0)))
            self.log.append("新しい行")
        for r in [r for r in self.rows if r["steps"] and r["u"] in self.old()]:
            if rnd.random() < .25:
                self.swap(r, today)
        for r in rnd.sample(self.rows, 2):
            how = rnd.choice(("名前を直す", "成果物を替える", "日を直す", "そのまま", "そのまま"))
            self.log.append(f"{how} {r['u'][-2:]}")
            if how == "名前を直す":
                r["task"] += "（改）"
            elif how == "成果物を替える":
                r["made"] = self.name()[1]
            elif how == "日を直す" and not r["done"]:
                r["end"] = SPAN[max(now + 1, self.phase(r["phase"])["at"]) % 5][1].isoformat() if now < 4 else r["end"]
        self.recut(now)
        if rnd.random() < .4:
            rnd.shuffle(self.rows)
            self.log.append("並べ替える")

    def move(self, r, to, today):
        """終わらなかった行を、後のフェーズへ送る 7 通り。"""
        how = self.rnd.choice(("残りを足す", "残りを足す", "フェーズで書く", "移す", "移す", "分ける", "束ねる", "消す"))
        self.log.append(f"{how} {r['u'][-2:]}（{r['phase']} → {to}）")
        name = (r["task"], r["made"]) if self.rnd.random() < .6 else self.name()
        at = self.rnd.choice((None, 0, 3))
        if how == "残りを足す":
            self.finish(r, today)
            self.add(to, name, [r["u"]], at)
        elif how == "フェーズで書く" and self.spot(r["phase"]) >= self.spot(to):   # 同じ段の中なら、番号では書けない
            self.finish(r, today)
            self.add(to, name, [r["u"]], at)
        elif how == "フェーズで書く":
            self.finish(r, today)
            self.add(to, name, r["phase"], at)
        elif how == "移す":
            r.update(phase=to, end=SPAN[self.phase(to)["at"]][1].isoformat())
        elif how == "分ける":                                                  # 元の行は無くなり、前半は終わり、後半が残る
            half = self.add(r["phase"], name, [r["u"]], at, r["end"])
            self.finish(half, today)
            self.add(to, self.name(), [r["u"]])
            self.leave(r)
        elif how == "束ねる":
            other = next((x for x in self.rows if x is not r and x["u"] in self.old() and not self.ended(x)), None)
            if other:
                self.add(to, name, [r["u"], other["u"]], at)
                self.leave(r)
                self.leave(other)
        elif how == "消す":
            r["off"] = True
            self.leave(r)
            self.dropped.append({"version": len(self.copies), "works": [r["u"]], "by": "会議", "on": today, "change": "CR-001"})

    def old(self):
        return {u for c in self.copies for u in c["works"]}

    def swap(self, r, today):
        """手順の名前を直す・日の同じ別の手順に替える・無くす。"""
        k = self.rnd.choice(list(r["names"]))
        was, new = r["names"][k], f"{k}（{len(self.swaps) + 1}）"
        how = self.rnd.choice(("名前を直す", "名前を直す", "別の手順に替える", "無くす" if len(r["names"]) > 1 else "名前を直す"))
        if r["u"] in {x["works"][0] for x in self.swaps if x["version"] == len(self.copies)}:
            return
        if how == "名前を直す":
            r["names"][k] = new
        else:
            r["names"] = {a: b for a, b in r["names"].items() if a != k}
            r["done"].pop(k, None)
            if how == "別の手順に替える":                                          # 同じ日の、終わった手順
                r["names"][new], r["done"][new] = f"印刷と配布 {new}", min(r["end"], today)
        self.swaps.append({"version": len(self.copies), "step": was, "works": [r["u"]], "to": new if how == "名前を直す" else "無くした", "change": "" if how == "名前を直す" else "CR-001"})
        self.log.append(f"手順: {how} {r['u'][-2:]} {was}")

    def gone(self, q, into):
        """フェーズ q が無くなり、into（1 つか 2 つ）へ行った。段と一緒に入った行は、入った先だけで見る。"""
        for r in self.every.values():
            if q in r["was"]:
                r["was"] = r["was"] - {q} | (set() if r in self.rows and r["phase"] in into else set(into))
            for k in ("named", "before"):
                r[k] = r[k] - {q} | set(into) if q in r[k] else r[k]
        self.to.append({"version": len(self.copies), "uid": f"p-{q}", "name": self.label[q], "to": [f"p-{x}" for x in into], "why": ""})

    def recut(self, now):
        """大日程の段を直す 6 通り。"""
        rnd = self.rnd
        how = rnd.choice(("足す", "分ける", "両方を新しくして分ける", "合わせる", "改名", "番号を振り直す", "そのまま", "そのまま"))
        p = rnd.choice(self.phases)
        self.label = {x["k"]: x["name"] for x in self.phases}
        k, nth = f"Q{len(self.copies)}", len(self.copies)                     # 段の名前は重ねない（作業の一覧の本は、段ごとのシートを名前で分ける）
        if how == "足す":
            self.phases.insert(self.spot(p["k"]), {"k": k, "name": f"方式の確かめ {nth}", "at": p["at"], "id": f"PH-{20 + len(self.copies)}"})
        elif how in ("分ける", "両方を新しくして分ける"):
            i = self.spot(p["k"])
            self.phases.insert(i + 1, {"k": k, "name": f"{p['name']}の後半 {nth}", "at": p["at"], "id": f"PH-{20 + len(self.copies)}"})
            first = p["k"]
            if how != "分ける":
                first = f"{k}a"
                self.phases[i] = {**p, "k": first, "name": f"{p['name']}の前半 {nth}"}
            for r in self.rows:
                if r["phase"] == p["k"]:
                    r["phase"] = rnd.choice((first, k))
            if how != "分ける":
                self.gone(p["k"], [first, k])
        elif how == "合わせる" and len(self.phases) > 4 and self.spot(p["k"]) > 0:
            into = self.phases[self.spot(p["k"]) - 1]
            self.phases.remove(p)
            for r in self.rows:
                if r["phase"] == p["k"]:
                    r["phase"] = into["k"]
            self.gone(p["k"], [into["k"]])
        elif how == "改名":
            p["name"] += "の工程"
        if how in ("番号を振り直す", "足す") and rnd.random() < .7:
            for i, x in enumerate(self.phases):
                x["id"] = f"PH-{i + 1}"
        self.log.append(f"段: {how} {p['k']}")

    # ---- 道具に見せる形
    def plan(self):
        no = {p["k"]: str(i + 1) for i, p in enumerate(self.phases)}
        items = []
        for r in self.rows:
            step = lambda s, r=r: {"status": "完了", "actual_start": r["done"][s], "actual_end": r["done"][s]} if s in r["done"] else {"status": "未着手"}   # noqa: E731
            head = {"phase": no[r["phase"]], "area": "アプリ", "scope": "棚卸", "task": r["task"], "deliverable": r["made"], "by": "PM", "uid": r["u"],
                    "start": SPAN[0][0].isoformat(), "end": r["end"]}
            items.append({**head, "steps": [{"step": n, "start": head["start"], "end": r["end"], **step(s)} for s, n in r["names"].items()]} if r["steps"] else {**head, "steps": [], **step(STEPS[-1])})
        at = lambda p: SPAN[p["at"]]   # noqa: E731
        return {"milestones": [], "wbs": {"holidays": [], "items": items},
                "master_schedule": {"phases": [{"uid": f"p-{p['k']}", "id": p["id"], "name": p["name"], "start": at(p)[0].isoformat()[:7], "end": at(p)[1].isoformat()[:7], "wbs": [no[p["k"]]]} for p in self.phases]},
                "schedule": [{"wbs": no[p["k"]], "task": p["name"], "start": at(p)[0].isoformat(), "end": at(p)[1].isoformat()} for p in self.phases]}

    def version(self, approved=True):
        """今の計画で版を 1 つ上げ、足した行の元を正直に書く。"""
        n, p, old = len(self.copies) + 1, self.plan(), self.old()
        ids = {x["k"]: x["id"] for x in self.phases}
        added = []
        for r in self.rows:
            if r["u"] not in old and n > 1:
                src = r["src"]
                value = NEW if src is None or src == r["phase"] else [ids.get(src, f"p-{src}")] if isinstance(src, str) else src       # 無くなったフェーズは、印で書く
                added.append({"uid": r["u"], "name": r["made"], "phase": "", "from": value})
                r["before"] = {x["k"] for x in self.phases[:self.spot(r["phase"])]}      # 元が分からなければ「未確認」にするフェーズ
        self.copies.append({"version": n, "phases": [{k: v for k, v in x.items() if k != "wbs"} for x in p["master_schedule"]["phases"]],
                            "holidays": [], "milestones": [], "works": PV._works(p), "ended": PV.ended_in(p)})
        self.reviews.append(review(n, added, approved, self.moves(n - 1)))
        self.see()

    def see(self):
        for r in self.rows:
            r["was"].add(r["phase"])

    def moves(self, v):
        """v 番目の版の後に無くなったフェーズの行き先と、替えた手順。"""
        return [x for x in [*self.to, *self.swaps] if x["version"] == v]

    def more(self, to=None, swaps=None):
        return {"moved_phases": self.to if to is None else to, "renamed_steps": self.swaps if swaps is None else swaps}

    # ---- 正解
    def passed(self, r, own=True):
        """元をたどった先の全部。無くなった行が通ったフェーズは、引き継いだ行がもう持っている（pass_on）。"""
        out = r["was"] | r["named"] if own else set()
        for s in r["src"] if isinstance(r["src"], list) else []:
            out = out | self.passed(self.every[s], self.every[s] in self.rows)
        return out

    def want(self, k):
        """フェーズの「作業」の条件の正解。終わっていない物が無ければ、作業の行が 1 つも無いフェーズだけは、答えを出さない。"""
        return (UNMET,) if sum(self.open_in(k)) else (MET,) if any(r["phase"] == k for r in self.rows) else (OUT, UNKNOWN)

    def open_in(self, k):
        """フェーズを通った、終わっていない行: (このフェーズにある件数, ほかのフェーズにある件数)。件数は手順で数える。"""
        mine = [r for r in self.rows if not self.ended(r) and k in self.passed(r)]
        size = lambda rows: sum(len(set(r["names"]) - set(r["done"])) if r["steps"] else 1 for r in rows)   # noqa: E731
        return size(r for r in mine if r["phase"] == k), size(r for r in mine if r["phase"] != k)


def world(seed: int, same: bool) -> World:
    w = World(seed, same)
    w.version()
    rounds = w.rnd.choice((1, 2, 3))
    for v in range(rounds):
        w.turn(1 + v)
        w.version(approved=v < rounds - 1 or w.rnd.random() < .6)
    share = w.rnd.choice((1, .75, .75, .5))                                   # 終わりの日まで進めた今の計画。いくつかは残る
    for r in w.rows:
        if w.rnd.random() < share and not w.ended(r):
            w.finish(r, r["end"])
    if w.rnd.random() < .3:
        w.rnd.shuffle(w.rows)
    return w


def told(ask, w: World):   # noqa: F811
    """道具の答え: {フェーズ: (作業の条件, 予定と実績, 持ち越しの件数, 根拠)}。"""
    p, out = w.plan(), {}
    for i, x in enumerate(w.phases):
        works, late, carried = ask(w.reviews, w.copies, p, SPAN[5][1], i, w.dropped, w.more())
        out[x["k"]] = (works[0], late[0], counted(carried), works[2])
    return out


SEEDS = range(360)


@pytest.mark.parametrize("same", [True, False], ids=["同じ名前が多い", "名前が全部違う"])
@pytest.mark.parametrize("part", range(3))
def test_歴史の総当たりで_終わっていない物を満たすと出さず_正しい計画を止めない(ask, same, part):   # noqa: F811
    bad, seen = [], collections.Counter()
    for seed in SEEDS[part::3]:
        w = world(seed, same)
        got = told(ask, w)
        for r in w.reviews:
            seen["版"] += 1
            if why := PV.unsourced(ask.root, r["id"]):
                bad.append(("正しい計画が止まる", seed, r["id"], why, w.log))
        for k, (works, late, left, why) in got.items():
            here, away = w.open_in(k)
            seen["フェーズ"] += 1
            seen["終わっていない"] += bool(here + away)
            want = w.want(k)
            calm = w.reviews[-1].get("based_on") and all(map(w.ended, w.rows)) and any(k == r["phase"] for r in w.rows)
            if calm and late != MET:
                bad.append(("正しい計画の予定と実績が満たさない", seed, k, late, w.log))
            if works not in want or left != here + away or away and late == MET:
                bad.append(("偽の「満たす」" if here + away and MET in (works, late) or left < here + away else "余分", seed, k, (here, away), (works, late, left, why), w.log))
    print(dict(seen), collections.Counter(x[0] for x in bad))
    assert seen["終わっていない"] > 100 and (len(bad), bad[:2]) == (0, [])


def lessen(w: World):
    """記録を 1 つずつ欠いた歴史: (何を欠いたか, 見直しの番号, 響く行か無くなったフェーズ, 見直し, 外した記録, 行き先と手順の替え)。"""
    sealed = lambda v, added, more: review(v, added, bool(w.reviews[v - 1].get("based_on")), [x for k in more.values() for x in k if x["version"] == v - 1])   # noqa: E731
    for i, r in enumerate(w.reviews):
        for j, x in enumerate(r.get("added") or []):
            reviews = copy.deepcopy(w.reviews)
            reviews[i] = sealed(r["version"], [{**y, "from": ""} if j == n else y for n, y in enumerate(r["added"])], w.more())
            yield "元", r["id"], x["uid"], reviews, w.dropped, w.more()
    for j, x in enumerate(w.dropped):
        yield "外した記録", str(x["version"] + 1), x["works"][0], w.reviews, w.dropped[:j] + w.dropped[j + 1:], w.more()
    for what, key, rows in (("行き先", "uid", w.to), ("手順の替え", "works", w.swaps)):
        for j, x in enumerate(rows):
            if what == "手順の替え" and w.every[x["works"][0]] not in w.rows:            # その後に行ごと無くなった。行の記録が言う
                continue
            for less in (rows[:j] + rows[j + 1:], [{**y, "to": ""} if y is x else y for y in rows]):   # 行が無い・空のまま
                more, reviews = w.more(**{"to" if what == "行き先" else "swaps": less}), copy.deepcopy(w.reviews)
                v = x["version"] + 1
                reviews[v - 1] = sealed(v, reviews[v - 1]["added"], more)
                yield what, str(v), x[key][0] if what == "手順の替え" else x[key], reviews, w.dropped, more


@pytest.mark.parametrize("same", [True, False], ids=["同じ名前が多い", "名前が全部違う"])
def test_記録を_1_つ欠けば止まり_終わっていない物が通ったフェーズを満たすと出さない(ask, same):   # noqa: F811
    seen, bad = collections.Counter(), []
    for seed in SEEDS[::6]:
        w = world(seed, same)
        for what, rid, uid, reviews, dropped, more in lessen(w):
            p = w.plan()
            want = {k["k"]: w.open_in(k["k"]) for k in w.phases}
            every, row = {k["k"] for k in w.phases}, w.every.get(uid)
            lost = w.passed(row) if what in ("外した記録", "手順の替え") else set()    # 記録の無いまま消えた行と手順が通ったフェーズ
            known = every if what != "元" else row["before"] | row["was"]
            seen[what] += 1
            for i, x in enumerate(w.phases):
                works, late, _ = ask(reviews, w.copies, p, SPAN[5][1], i, dropped, more)
                if x["k"] in known and (sum(want[x["k"]]) or x["k"] in lost) and works[0] == MET:
                    bad.append((what, seed, x["k"], works[2], w.log))
            if not PV.unsourced(ask.root, rid):
                bad.append((what, seed, rid, "止まらない", w.log))
    print(dict(seen))
    assert min(seen[k] for k in ("元", "外した記録", "行き先", "手順の替え")) > 10 and (len(bad), bad[:2]) == (0, [])


def rings(w: World, told_):
    """行き先のフェーズが後で無くなり、前に無くなったフェーズを指し返す。"""
    for a in w.to:
        for b in w.to:
            if b["uid"] in a["to"]:
                yield "輪", *told_("to", w.to, b, to=[a["uid"]])


def mislead(w: World):
    """記録を 1 つずつ誤って書いた歴史: (何を誤ったか, 見直しの番号, 見直し, 行き先と手順の替え)。前からある名前・別の行の印・別の版・自分自身・輪。"""
    def told_(key, rows, x, **wrong):
        more, reviews, v = w.more(**{key: [{**y, **wrong} if y is x else y for y in rows]}), copy.deepcopy(w.reviews), x["version"] + 1
        reviews[v - 1] = review(v, reviews[v - 1]["added"], bool(reviews[v - 1].get("based_on")), [r for k in more.values() for r in k if r["version"] == v - 1])
        return str(v), reviews, more
    for x in w.swaps:
        m, n = x["works"][0], x["version"]
        if w.every[m] not in w.rows:                                          # その後に行ごと無くなった。行の記録が言う
            continue
        was = [s[0] for s in w.copies[n - 1]["works"][m][3] if s[0] != x["step"]]
        other = next(u for u in w.copies[n]["works"] if u != m)
        for what, wrong in (("前からある手順の名前", {"to": was[0]} if was else None), ("別の行の印", {"works": [other]}), ("別の版", {"version": n + 1}), ("前の版", {"version": n - 1}), ("自分自身", {"to": x["step"]})):
            if wrong:
                yield what, *told_("swaps", w.swaps, x, **wrong)
    for x in w.to:
        other = next(iter(w.copies[x["version"]]["works"]))
        for what, wrong in (("別の行の印", {"to": [other]}), ("別の版", {"version": x["version"] + 1}), ("前の版", {"version": x["version"] - 1}), ("自分自身", {"to": [x["uid"]]})):
            yield what, *told_("to", w.to, x, **wrong)
    yield from rings(w, told_)


def test_行き先に_もう無くなったフェーズを書けば止まる(ask):   # noqa: F811
    seen, bad = 0, []
    for w in (world(seed, same) for same in (True, False) for seed in SEEDS):
        if any(b["uid"] in a["to"] for a in w.to for b in w.to):
            for what, rid, reviews, more in mislead(w):
                if what == "輪":
                    seen += 1
                    ask(reviews, w.copies, w.plan(), SPAN[5][1], 0, w.dropped, more)
                    bad += [] if PV.unsourced(ask.root, rid) else [w.log]
    assert seen > 5 and (len(bad), bad[:1]) == (0, [])


@pytest.mark.parametrize("same", [True, False], ids=["同じ名前が多い", "名前が全部違う"])
def test_記録を_1_つ誤って書けば止まり_終わっていない物を満たすと出さない(ask, same):   # noqa: F811
    seen, bad = collections.Counter(), []
    for seed in SEEDS[1::18]:
        w = world(seed, same)
        for what, rid, reviews, more in mislead(w):
            seen[what] += 1
            p = w.plan()
            for i, x in enumerate(w.phases):
                works, late, _ = ask(reviews, w.copies, p, SPAN[5][1], i, w.dropped, more)
                if sum(w.open_in(x["k"])) and MET in (works[0], late[0]):
                    bad.append((what, seed, x["k"], works[2], w.log))
            if not PV.unsourced(ask.root, rid):
                bad.append((what, seed, rid, "止まらない", w.log))
    print(dict(seen), collections.Counter(x[0] for x in bad))
    assert min(seen[k] for k in ("前からある手順の名前", "別の行の印", "別の版", "前の版", "自分自身")) > 10 and (len(bad), bad[:2]) == (0, [])


# ---------------------------------------------------------------- 本物の原本と命令で、同じ歴史を通す
@pytest.mark.parametrize("seed", range(4))
def test_本物の命令で版を重ねても_同じ答えになる(tmp_path, seed):
    import phase_close as PC
    w = World(seed, True)
    root = C.make(tmp_path, approved=False)
    est = C.read(root, C.EST)

    def save():
        p = w.plan()
        C.write(root, C.PLAN, {**C.read(root, C.PLAN), **p})
        C.write(root, C.EST, {**est, "items": []})
    save()
    C.approve_first(root)
    C.write(root, C.CHANGES, {"items": [{"id": "CR-001", "title": "減らす", "decision": "承認"}]})
    w.version()
    for v in (1, 2):
        w.turn(v)
        save()
        on, rid = SPAN[v][1].isoformat(), str(v + 1)
        gone = [x["works"][0] for x in w.dropped if x["version"] == v]
        assert not gone or PV.drop(root, gone, "会議", on, change="CR-001") == 0
        assert PV.propose(root, trigger="変更", reason="組み直した", today=D(on)) == 0
        w.version()
        C.origins(root, rid, lambda r: next(x["from"] for x in w.reviews[-1]["added"] if x["uid"] == r["uid"]))
        d = C.read(root, PV.FILE)                                             # 道具が置いた空の行と、正直な記録が、同じ物を指す
        put = {k: [x for x in d.get(k) or [] if x["version"] == v] for k in w.more()}
        assert sorted(x["uid"] for x in put["moved_phases"]) == sorted(x["uid"] for x in w.to if x["version"] == v)
        left = [x for x in w.swaps if x["version"] == v and w.every[x["works"][0]] in w.rows]
        assert sorted((x["step"], u) for x in put["renamed_steps"] for u in x["works"]) == sorted((x["step"], x["works"][0]) for x in left)
        C.write(root, PV.FILE, {**d, "moved_phases": w.to, "renamed_steps": [x for x in w.swaps if x["version"] < v] + left})
        assert PV.unsourced(root, rid) == []
        have = C.read(root, PV.FILE)["reviews"][-1]["notes"]
        have += [{"part": "日程", "item": x} for x in PV._stirred(PV.move_rows(root, rid)) if x not in {n["item"] for n in have}]
        C.human(root, rid, contract_change="不要", alternatives=C.ALTERNATIVES, notes=[{**n, "why": "要る"} for n in have])
        assert [PV.approve(root, rid, s, "人", on) for s in ("受託側", "発注元")] == [0, 0]
        assert [m for lv, c, m in PV.check(root, D(on)) if lv == "error"] == []
    save()
    p = C.read(root, C.PLAN)
    for i, x in enumerate(w.phases):
        got = PC.assess(root, p, p["master_schedule"]["phases"][i], today=SPAN[5][1])
        here, away = w.open_in(x["k"])
        assert got["results"]["WBS"][0] in w.want(x["k"]) and got["works"]["open"] + got["works"]["away"] == here + away, (x, got["results"]["WBS"], w.log)
