"""追加開発の反映の見方の総当たり。正解は、道具の関数を使わずに決まりから作る（change_world.py の Story）。

操作を長さ 3 まで全部並べ、操作ごとに「すぐ反映する・後で反映する・後の版の件を除いて反映する」を分ける。どの段でも、次の 2 つが 0 件であることを見る。
  （ア）違うのに通る    （イ）正しいのに止まる
見る所は、起票の依頼・承認の後の関係の無い依頼・反映の依頼・反映した版を書く依頼・確かめの記録・設計の凍結・フェーズの締め。
ふつうは、長さ 2 までの全部の並びで正しい道を、一部で間違った依頼も回し、長さ 3 は一部だけを回す（1 分の内）。
環境変数 CHANGE_REPLAY=all なら、長さ 3 も間違った依頼も省かずに回す。CHANGE_REPLAY=2/20 なら、長さ 3 を 20 に分けた 2 つめを省かずに回す。
"""
import collections
import os

import change_file as CF
import pytest
from change_world import SECOND, WRONG, Story, World, errors, reviewed, warned

NUMBERS = (5, 2, 7, 1, 6, 3, 9, 4, 8)      # 番号の順と、承認の順を違える
MODE = os.environ.get("CHANGE_REPLAY", "")
PART, PARTS = map(int, MODE.split("/")) if "/" in MODE else (1, 1)
EVERY = 1 if MODE else 797                  # 長さ 3 は、何本に 1 本を回すか
WRONG_EVERY = 1 if MODE else 6              # 間違った依頼は、何本に 1 本で試すか


# ---------------------------------------------------------------- 操作（起こす件の並びを返す。できない所では None）
def last(s, cell=None):
    """升に触る、いちばん後の効く件（台帳に起こした物）。"""
    return next((k for k in reversed(s.asked()) if cell is None or cell in k["lines"] or s.name_of(cell) in k["lines"]), None)


def usable(s, cell=None):
    """升の機能が、今も、承認した件を全部入れた後もあるか。"""
    cell = cell or s.focus
    return s.there(cell) and s.there(cell, s.target())


def change(s, cell, to, drop=()):
    """今の文を to にする行。やめる件がまだ反映されていなければ、前の文は、やめた後の文にする。"""
    return {cell: (s.want(cell) if s.src[cell] == s.want(cell) or not drop else s.want(cell, drop), to)}


def fix(s, fate="承認", **more):
    return usable(s) and s.want(s.focus) and [dict(lines=change(s, s.focus, s.text()), fate=fate, **more)]


def remove(s, fate="承認"):
    return usable(s) and s.want(s.focus) and [dict(lines=change(s, s.focus, None), fate=fate)]


def add(s, fate="承認", text=None):
    if not usable(s) or s.cells[s.focus][1] == "principles":
        return None
    cell = s.cell(s.cells[s.focus])
    if fate == "承認":
        s.focus = cell
    return [dict(lines={cell: (None, text or s.text())}, fate=fate)]


def restore(s):
    """元の文へ戻す。前の件の番号を全部書く。まだ反映していなければ、やめると書くだけ。"""
    mine = [k for k in s.asked() if s.focus in k["lines"]]
    now, to = s.want(s.focus), s.base[s.focus]
    if not usable(s) or not mine or now == to or any(k["new"] for k in mine):
        return None
    return [dict(lines={s.focus: (now, to)} if s.src[s.focus] == now else {}, withdraws=[k["id"] for k in mine])]


def restore_bare(s):
    """元の文へ戻す。やめる番号を書き忘れる。"""
    now, to = s.want(s.focus), s.base[s.focus]
    if not usable(s) or to is None or now == to:
        return None
    return add(s, text=to) if now is None else [dict(lines={s.focus: (now, to)})]


def redo(s):
    k = last(s, s.focus)
    if not usable(s) or k is None or k["new"] or s.focus not in k["lines"]:
        return None
    lines = change(s, s.focus, s.text(), [k["id"]])
    return lines[s.focus][0] and [dict(lines=lines, withdraws=[k["id"]])]


def drop(s):
    k = last(s)
    return k and [dict(lines={}, withdraws=[k["id"]])]


def drop_drop(s):
    k = next((k for k in reversed(s.effective()) if k["withdraws"]), None)
    return k and [dict(lines={}, withdraws=[k["id"]])]


def remove_function(s):
    n = s.name_of(s.focus)
    return n and usable(s) and [dict(lines={n: (s.want(n), None)})]


def rename(s):
    n = s.name_of(s.focus)
    return n and usable(s) and [dict(lines=change(s, n, f"{s.want(n)} {len(s.crs)}"))]


def new_function(s, name=None):
    """新しい機能を作る。番号は、承認の時に決まる。"""
    return s.focus != "P" and [dict(lines={"新": (None, s.text())}, new=name or f"定期の注文 {len(s.crs)}")]


def same_name(s):
    """消す件を承認した機能か、名前を変えた機能の、前の名前で作る。"""
    want = s.target()
    old = {a for k in s.asked() for c, (a, _) in k["lines"].items() if c in s.names.values() and a} | {k["new"] for k in s.asked() if k["new"]}
    free = sorted(old - {want[n] for n in s.names.values()})
    return new_function(s, free[0]) if free else None


def two_lines(s):
    return usable(s) and s.want(s.focus) and s.want("B") and [dict(lines=change(s, s.focus, s.text()) | change(s, "B", f"{s.want('B')}。{len(s.crs)} 回目"))]


def two_changes(s):
    """先に起票した件を、後から承認する。"""
    return usable(s) and s.want(s.focus) and [dict(lines=change(s, s.focus, s.text())), dict(lines=change(s, "B", f"{s.want('B')}。{len(s.crs)} 回目"), first=True)]


def later(s, op=None):
    """次の次の凍結に入れる件。op は、起こす件の操作（無ければ、文を直す件）。"""
    made = (op or fix)(s)
    return made and [{**m, "target": s.version + 2} for m in made]


KEPT = ("EN-003", "attributes")


def keep(s, n=1):
    """残す項目を足す件。n は項目の数。"""
    return [dict(lines={s.cell(KEPT): (None, f"確定時の商品名 {len(s.crs)}-{i}") for i in range(n)})]


def keep_known(s):
    """前からある項目の名前で、残す項目を起こす案。"""
    return [dict(lines={s.cell(KEPT): (None, s.src["D"])}, fate="起票")]


def keep_one(s):
    """残す 2 つの項目を、1 つの名前で済ませる案。"""
    name = f"確定時の商品名 {len(s.crs)}"
    return [dict(lines={s.cell(KEPT): (None, name), s.cell(KEPT): (None, name)}, fate="起票")]


def kept(s):
    """残す項目を足す、いちばん後の効く件。"""
    return next((k for k in reversed(s.asked()) if any(s.cells[c] == KEPT for c in k["lines"])), None)


def keep_taken(s):
    """ほかの効いている件が残す項目の名前で、別の残す項目を起こす案。"""
    k = kept(s)
    return k and [dict(lines={s.cell(KEPT): next(iter(k["lines"].values()))}, fate="起票")]


def keep_again(s):
    """残す項目の件をやめ、同じ物を残す件を起こし直す。"""
    k = kept(s)
    return k and [dict(lines=dict(k["lines"]), withdraws=[k["id"]])]


def one_text(s, apart):
    """2 つの文を、同じ後の文に変える案（1 件の 2 行か、2 件）。"""
    if s.focus != "A" or not usable(s) or not s.want("A") or not s.want("K") or s.src["A"] != s.want("A"):
        return None
    to = s.text()
    a, b = change(s, "A", to), change(s, "K", to)
    return [dict(lines=a, fate="起票"), dict(lines=b, fate="起票")] if apart else [dict(lines=a | b, fate="起票")]


def small(s):
    """台帳に起こさない、字句の小さな直し。守る原則の文は、小さな直しでも人の承認が要るので、ここでは直さない。"""
    if usable(s) and s.focus != "P" and s.src[s.focus] and not s.touched(s.focus):
        s.edit(s.focus, s.src[s.focus] + "。")
        return []
    return None


def small_other(s):
    if usable(s, "K") and not s.touched("K"):
        s.edit("K", s.src["K"] + "。")
        return []
    return None


def freeze(s):
    return [] if s.clear() and s.order and {k["id"] for k in s.order} - s.frozen else None


LATER = {"2 行": two_lines, "消す": remove, "足す": add, "残す項目 2 つ": lambda s: keep(s, 2), "やめて直す": redo, "新しい機能": new_function, "機能ごと消す": remove_function}
OPS = {"直す": fix, "消す": remove, "足す": add, "戻す": restore, "戻す（番号の書き忘れ）": restore_bare, "やめて直す": redo, "やめる": drop, "やめる件をやめる": drop_drop,
       **{f"{fate}の{name}": (lambda s, f=f, fate=fate: f(s, fate)) for fate in ("却下", "起票", "片方") for name, f in (("直す", fix), ("消す", remove), ("足す", add))},
       "機能ごと消す": remove_function, "名前を変える": rename, "新しい機能": new_function, "前の名前で作る": same_name, "2 行の件": two_lines, "2 件を逆の順に承認": two_changes,
       "後の版に入れる": later, "残す項目": keep, "残す項目 2 つ": lambda s: keep(s, 2), "残す項目を起こし直す": keep_again,
       "断る: 前からある項目": keep_known, "断る: 2 つを 1 つで済ませる": keep_one, "断る: ほかの件の項目": keep_taken, "先に入れて承認": fix,
       "断る: 同じ文に寄せる 2 行": lambda s: one_text(s, False), "同じ文に寄せる 2 件": lambda s: one_text(s, True),
       **{f"後の版に入れる {name}": (lambda s, f=f: later(s, f)) for name, f in LATER.items()},
       "小さな直し": small, "ほかの文の小さな直し": small_other, "凍結": freeze}
QUIET = ("却下", "起票", "片方", "同じ文", "断る", "先に", "小さな", "ほかの", "凍結")       # 反映する物が無い操作


DUE = "後の版の件を除いて反映"                # 次の凍結に要る物だけを入れる
HOW = {True: "", False: "（後で反映）", DUE: f"（{DUE}）"}


# ---------------------------------------------------------------- 1 つの操作を、段ごとに確かめる
class Walk:
    def __init__(self, world):
        self.w, self.missed, self.stopped, self.count, self.path = world, collections.defaultdict(list), collections.defaultdict(list), collections.Counter(), ()
        self.turn = 0

    def ask(self, stage, ok, passed, why=""):
        self.count[stage] += 1
        if ok != passed:
            (self.stopped if ok else self.missed)[stage].append(("・".join(self.path), str(why)[:300]))

    def pr(self, s, stage, ok=True, src=None, extra=()):
        """作業ツリーを、この依頼の中身にして検査を回す。"""
        self.w.put(s.files(src, extra))
        got = errors(self.w)
        self.ask(stage, ok, not got, got or src)

    def frozen(self, s, stage, ok, why=""):
        """今の作業ツリーのまま、次の凍結の検査を回す。"""
        got = errors(self.w, "spec", f"spec/v{s.version + 1}")
        self.ask(stage, ok, not got, (why, got))

    def gates(self, s, stage):
        """確かめの記録・凍結・締め。"""
        self.w.put(s.files())
        for k in [k for k in s.asked() if k["id"] not in s.seen]:
            got = reviewed(self.w, k["id"])
            self.ask(f"{stage} 確かめの記録", s.may_review(k), got is not None, k["id"])
            if got and s.may_review(k):
                s.seen[k["id"]] = got
            self.w.put(s.files())
        if s.files() != self.w.commits[-1]:
            s.commit()
        self.frozen(s, f"{stage} 凍結", s.clear())
        n, left = CF.unreflected(self.w.root)
        self.ask(f"{stage} 締め", s.clear(s.version), not left, (n, left))

    def versions(self, s):
        """反映した版の欄に書く依頼。読めない字と、入っていない版は止まり、書いても凍結の答えは変わらない。"""
        if not (mine := s.asked()):
            return
        k = mine[-1]
        for wrote, ok in (("リリース済み", False), ("1.0", False), (f"spec/v{s.version}", k["id"] in s.sealed)):
            t = s.copy()
            t.crs[t.crs.index(k)] = {**k, "row": {**k["row"], "fixed_version": wrote}}
            self.pr(t, f"反映した版を書く依頼（{'読めない字' if '/' not in wrote else '凍結の版'}）", ok)
            self.frozen(t, "反映した版を書いた後の凍結", ok and s.clear(), (wrote, k["id"]))

    def wrong(self, s):
        """決まりに合わない依頼と、合う小さな直しの依頼。"""
        self.turn += 1
        if self.turn % WRONG_EVERY:
            return
        self.versions(s)
        want, due_now = s.target(), s.target(s.waiting(s.version + 1))
        wait = {a for k in s.crs if k["fate"] in ("起票", "片方") for a, _ in k["lines"].values()}
        alive = {k["id"] for k in s.effective()}
        dead = [k for k in s.crs if k["id"] not in alive]
        trials = []
        for cell in dict.fromkeys((s.focus, "B")):
            now = s.shown(cell)
            if now is None or list(s.src.values()).count(now) > 1:
                continue
            bad = s.touched(cell)
            # まだ反映していない効く件の、後の文（None は消す）。その件を先に反映する依頼なので、間違いに数えない
            due = {b for k in s.effective() if k["id"] for c, (_, b) in k["lines"].items() if s.cells.get(c) == s.cells[cell] and not ((k["id"], c) in s.entered and s.stands(k, c))}
            if bad or now not in wait and cell != "P":
                trials.append(("別の文にする", bad, {cell: WRONG}))
            if want[cell] is not None and not (bad and None in due) and (bad or now not in wait and cell != "P"):
                out = bad or any(k["lines"].get(cell, ("", ""))[1] is None and (
                    k["fate"] == "承認" and k["id"] not in s.frozen or k["lines"][cell][0] in (now, s.first.get(now))) for k in dead)
                trials.append(("文を消す", out, {cell: None}))
            top = next((k for k in reversed(s.effective()) if cell in k["lines"]), None)
            if top and top["id"] and now == want[cell] and top["lines"][cell][0] not in (None, now, *want.values(), *due):
                trials.append(("承認なしに前の文へ戻す", True, {cell: top["lines"][cell][0]}))
        for k in dead:
            for cell, (a, b) in k["lines"].items():
                if cell in s.cells and s.cells[cell][1] != "name" and s.there(cell) and s.src[cell] != b and b not in want.values() and (
                        b or s.src[cell] == a and want[cell] is not None):
                    trials.append((f"効かない件を入れる（{k['fate']}）", True, {cell: b}))
        for k in s.effective():          # 承認した番号の機能を、承認していない文で作る
            if k.get("new") and not any((k["id"], c) in s.entered for c in k["lines"]) and all(want[c] == b for c, (_, b) in k["lines"].items()):
                n, c = k["lines"]
                trials.append(("新しい機能を別の文で作る", True, {n: k["new"], c: WRONG}))
                self.w.put(s.files(extra=[{"id": "FN-900", "name": k["new"], "rules": [WRONG]}]))      # 同じ名前の、別の番号
                self.frozen(s, "違う原本の凍結", k["id"] in s.waiting(s.version + 1) and s.clear(), "別の番号の同じ名前")
        for name, bad, moved in trials:
            src = {**s.src, **moved}
            if s.files(src) == s.files():        # 同じ文が別の所から入っていて、原本は何も変わらない
                continue
            if bad and all(b == due_now[c] != s.src[c] for c, b in moved.items()):      # 後の版の件を除いた、正しい反映になっている
                continue
            self.pr(s, f"反映の依頼 {name}", not bad, src)
            self.frozen(s, "違う原本の凍結" if bad else "小さな直しの後の凍結", not bad and s.clear(), moved)
        pair = next((k for k in s.effective() if len(k["lines"]) == 2 and not k["new"] and all(
            s.there(c) and s.src[c] == a != b == want[c] for c, (a, b) in k["lines"].items())), None)
        if pair:
            for cell in pair["lines"]:
                self.pr(s, "反映の依頼 2 行のうち 1 行だけ", True, {**s.src, cell: want[cell]})
                self.frozen(s, "違う原本の凍結", False, pair["id"])
        self.w.put(s.files())

    def reject_stale(self, s, src):
        """原本を変える前に、前の文が無くなる承認の前の件を却下しておく。"""
        for k in s.stale(src):
            s.decide(k, "却下")
        if s.files() != self.w.commits[-1]:
            s.commit()

    def early(self, s, k):
        """承認の前に、後の文を main に入れてしまう。"""
        after = {**s.src, **{c: b for c, (_, b) in k["lines"].items()}}
        if s.files(after) == s.files():
            return False
        self.reject_stale(s, after) if [x for x in s.stale(after) if x["id"] != k["id"]] else None
        if next(x for x in s.crs if x["id"] == k["id"])["fate"] == "却下":
            return False
        self.pr(s, "承認の前に入れる依頼", False, after)
        s.arrive(after, [k])
        s.src = after
        s.commit()
        self.frozen(s, "承認の前に入れた後の凍結", False)
        return True

    def play(self, story, name, now):
        """操作 1 つ。できなければ None、できたら進んだ後の人を返す。"""
        s = story.copy()
        was = dict(s.src)
        made = OPS[name](s)
        if not isinstance(made, list):
            return None
        if name == "凍結":
            s.freeze()
            self.gates(s, "凍結の後")
            self.wrong(s)
            return s
        if not made:                                       # 小さな直し
            after, s.src = s.src, was
            self.reject_stale(s, after)
            self.pr(s, "小さな直しの依頼", True, after)
            s.src = after
            s.commit()
        raised = [(s.raise_(m["lines"], m.get("withdraws", ()), m.get("fate", "承認"), m.get("new", ""), m.get("target", 0)), m.get("first")) for m in made]
        if name.startswith("断る"):
            self.pr(s, "起こせない案の起票の依頼", False)
            s.commit()                                     # 止まったのに main へ入った形。承認は断る
            self.ask("起こせない案の承認", False, not warned(self.w, "CH10"), name)
            return None
        if raised:
            self.pr(s, "起票の依頼")
            s.commit()
        if name.startswith("同じ文"):
            self.ask("同じ文に寄せる知らせ", True, warned(self.w, "CH10.重なり"))
        if name.startswith("先に") and not self.early(s, raised[0][0]):
            return None
        for k, _ in sorted(raised, key=lambda x: not x[1]):
            if k["fate"] != "起票":
                s.decide(k, k["fate"])
                s.commit()
        if now == DUE and not s.waiting(s.version + 1):
            return None                                    # 除く件が無ければ、すぐ反映するのと同じ
        self.reject_stale(s, s.target()) if raised else None
        self.pr(s, "関係の無い依頼")
        self.gates(s, "反映の前")
        self.wrong(s)
        if now and not name.startswith(QUIET):
            want = s.target(s.waiting(s.version + 1) if now == DUE else ())
            self.pr(s, "正しい反映の依頼", True, want)
            s.merge(want)
            self.gates(s, "反映の後")
            self.wrong(s)
        return s

    def run(self, story, depth, pick, trail=(), only=None):
        """並びを深さ優先で全部たどる。長さ 3 は、pick が選んだ物だけ。"""
        mark = (len(self.w.commits), dict(self.w.tags))
        for name in only or OPS:
            for now in (True,) if name.startswith(QUIET) else (True, False, DUE):
                if now == DUE and not name.startswith("後の版") and not any(k["target"] for k in story.crs):
                    continue                               # 除く件が無い
                here = (*trail, name + HOW[now])
                if len(here) == 3 and not pick(here):
                    continue
                self.path = here
                s = self.play(story, name, now)
                if s is not None:
                    self.count["並び"] += 1
                    if depth > 1:
                        self.run(s, depth - 1, pick, here)
                self.w.back(*mark)


    def follow(self, story, line):
        """決まった 1 本の並びをたどる。"""
        for name in line.split("・"):
            self.path = (*self.path, name)
            now = next(k for k, x in reversed(HOW.items()) if name.endswith(x))
            story = self.play(story, name.removesuffix(HOW[now]), now)
            assert story is not None, f"できない操作: {name}"


def told(found):
    return "\n".join(f"{stage}: {len(rows)} 件\n" + "\n".join(f"    {p} → {why}" for p, why in sorted(rows, key=lambda r: len(r[0]))[:4]) for stage, rows in sorted(found.items()))


def walk(tmp_path, monkeypatch, focus, only=None):
    w = World(tmp_path / "p", monkeypatch)
    got, n = Walk(w), [0]

    def pick(_):
        n[0] += 1
        return n[0] % EVERY == 0 and n[0] // EVERY % PARTS == PART % PARTS
    got.run(Story(w, NUMBERS, focus), 3 if focus == "A" else 2, pick, only=only)
    return got


@pytest.mark.parametrize("focus, part", [*(("A", n) for n in range(4)), ("P", 0)])
def test_承認した順に当て直した正解と_どの並びでも同じ答えを出す(tmp_path, monkeypatch, focus, part):
    """A は決まりの文（長さ 3 まで）、P は守る原則の文（長さ 2 まで）。A は、初めの操作で 4 つに分ける（同時に回すため）。"""
    got = walk(tmp_path, monkeypatch, focus, list(OPS)[part::4] if focus == "A" else None)
    print(dict(got.count))
    assert got.count["並び"] > 200
    assert not got.missed and not got.stopped, f"\n（ア）違うのに通る\n{told(got.missed)}\n（イ）正しいのに止まる\n{told(got.stopped)}"


# 長さ 3 を全部回して見つけた並び。ふつうの CI は長さ 3 の一部しか回さないので、ここで毎回回す
FOUND = [
    # やめた件の文（か、消した形）が原本に残ったまま、後の版に入れる件が続く。次の凍結は止まる
    *(f"{name}・やめる（後で反映）・後の版に入れる（後で反映）" for name in ("直す", "消す", "先に入れて承認", "2 件を逆の順に承認", "後の版に入れる")),
    "残す項目・やめる（後で反映）・後の版に入れる（後で反映）",
    "直す・後の版に入れる やめて直す（後で反映）",
    "直す・やめる（後で反映）・後の版に入れる 機能ごと消す（後で反映）",
    "直す・やめる（後で反映）・後の版に入れる（後の版の件を除いて反映）",
    # 後の版に入れる件を、やめて取り除いた後に、また効かせる。取り除いた後は今の原本に無いので、次の凍結は待たない
    *(f"後の版に入れる・やめる・やめる件をやめる{how}" for how in ("", "（後で反映）")),
    # 後の版に入れる件が重なっても、原本に見えている件からは待たない。見えていない件は、その上の件の反映を妨げない
    "後の版に入れる 新しい機能・後の版に入れる 消す",
    "後の版に入れる 足す・後の版に入れる 消す",
    "消す（後で反映）・後の版に入れる 新しい機能・後の版に入れる 消す",
    *(f"後の版に入れる 2 行（後で反映）・2 行の件{how}" for how in ("", "（後の版の件を除いて反映）")),
    "後の版に入れる 2 行・やめて直す・やめる件をやめる（後の版の件を除いて反映）",
    "残す項目・後の版に入れる 足す（後の版の件を除いて反映）・後の版に入れる 消す（後の版の件を除いて反映）",
    # 元へ戻す件の上に、後の版に入れる件が重なっても、戻す件の確かめの記録は書ける
    *(f"{name}・戻す（後で反映）・後の版に入れる（後の版の件を除いて反映）" for name in ("直す", "先に入れて承認", "2 行の件")),
    "直す（後で反映）・後の版に入れる 消す（後で反映）・戻す（番号の書き忘れ）（後の版の件を除いて反映）",
    # 後の版に入れる件を待つ間も、凍結した文の小さな直しは止めない。下に重なって文を決めない件は、待つ件に数えない
    *(f"後の版に入れる{name}（後で反映）・足す（後の版の件を除いて反映）・凍結" for name in ("", " 足す", " 消す", " 2 行")),
    *(f"後の版に入れる 足す{how}・2 行の件・凍結" for how in ("", "（後で反映）")),
    # 上の件の起票より前に変わった文は、上の件の反映ではない。下の件も入ったことにならない
    *(f"直す・後の版に入れる やめて直す（後の版の件を除いて反映）・戻す（番号の書き忘れ）{how}" for how in ("", "（後で反映）")),
    "足す・後の版に入れる やめて直す（後の版の件を除いて反映）・消す",
    "足す・後の版に入れる やめて直す（後で反映）・後の版に入れる 消す",
    # 同じ文は、原本に 1 つしか残らない
    "後の版に入れる 消す（後で反映）・戻す（番号の書き忘れ）・やめる",
    "後の版に入れる 消す・戻す・後の版に入れる やめて直す",
    *(f"後の版に入れる 消す・戻す（番号の書き忘れ）・{last}" for last in ("やめる", "直す（後の版の件を除いて反映）", "後の版に入れる 2 行（後の版の件を除いて反映）", "後の版に入れる やめて直す（後の版の件を除いて反映）")),
    # やめられている間に入った文も、起票の後に入った文である。また効いたら、確かめの記録を書ける
    *(f"{name}（後で反映）・残す項目を起こし直す・{last}" for name in ("残す項目", "残す項目 2 つ") for last in ("やめる", "やめる件をやめる", "残す項目を起こし直す")),
    # 差し引き 0 で残っていた文が、承認の前に入れた変更で無くなる。そのとき、消す件が入る
    "消す（後で反映）・戻す（番号の書き忘れ）・先に入れて承認",
]


@pytest.mark.parametrize("line", FOUND)
def test_長さ_3_で見つけた並びは_毎回回す(tmp_path, monkeypatch, line):
    monkeypatch.setitem(globals(), "WRONG_EVERY", 1)
    w = World(tmp_path / "p", monkeypatch)
    got = Walk(w)
    got.follow(Story(w, NUMBERS), line)
    assert not got.missed and not got.stopped, f"\n（ア）違うのに通る\n{told(got.missed)}\n（イ）正しいのに止まる\n{told(got.stopped)}"


def test_二つめの文の決まりは_総当たりの世界にもある():
    """正解の土台の確かめ: 何もしていない原本に、決まりの文が 2 つの機能に分かれて入っている。"""
    assert SECOND and WRONG != SECOND
