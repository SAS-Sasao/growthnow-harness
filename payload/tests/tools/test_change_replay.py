"""追加開発の反映の見方の総当たり。正解は、道具の関数を使わずに決まりから作る（change_world.py の Story）。

操作を長さ 3 まで全部並べ、操作ごとに「すぐ反映する・後で反映する」を分ける。どの段でも、次の 2 つが 0 件であることを見る。
  （ア）違うのに通る    （イ）正しいのに止まる
見る所は、起票の依頼・承認の後の関係の無い依頼・反映の依頼・確かめの記録・設計の凍結・フェーズの締め。
ふつうは、長さ 2 までの全部の並びで正しい道を、6 本に 1 本で間違った依頼も回し、長さ 3 は一部だけを回す（20 秒の内）。
環境変数 CHANGE_REPLAY=all なら、長さ 3 も間違った依頼も省かずに回す。CHANGE_REPLAY=2/8 なら、長さ 3 を 8 つに分けた 2 つめを省かずに回す。
"""
import collections
import os

import change_file as CF
import pytest
from change_world import SECOND, WRONG, Story, World, errors, reviewed

NUMBERS = (5, 2, 7, 1, 6, 3, 9, 4, 8)      # 番号の順と、承認の順を違える
MODE = os.environ.get("CHANGE_REPLAY", "")
PART, PARTS = map(int, MODE.split("/")) if "/" in MODE else (1, 1)
EVERY = 1 if MODE else 397                  # 長さ 3 は、何本に 1 本を回すか
WRONG_EVERY = 1 if MODE else 6              # 間違った依頼は、何本に 1 本で試すか


# ---------------------------------------------------------------- 操作（起こす件の並びを返す。できない所では None）
def last(s, cell=None):
    """升に触る、いちばん後の効く件（台帳に起こした物）。"""
    return next((k for k in reversed(s.asked()) if cell is None or cell in k["lines"] or "機能" in k["lines"]), None)


def after_dropping(s, drop, cell):
    """drop をやめた後の、升の期待する文。"""
    hit = [k["lines"][cell][1] for k in s.effective(drop) if cell in k["lines"]]
    return hit[-1] if hit else s.base[cell]


def change(s, cell, to, drop=()):
    """今の文を to にする行。やめる件がまだ反映されていなければ、前の文は、やめた後の文にする。"""
    now = s.want(cell) if s.src[cell] == s.want(cell) or not drop else after_dropping(s, drop, cell)
    return {cell: (now, to)}


def fix(s, fate="承認"):
    return s.fn and s.want(s.focus) and [dict(lines=change(s, s.focus, s.text()), fate=fate)]


def remove(s, fate="承認"):
    return s.fn and s.want(s.focus) and [dict(lines=change(s, s.focus, None), fate=fate)]


def add(s, fate="承認", text=None):
    if not s.fn or s.cells[s.focus][1] == "principles":
        return None
    cell = f"足{len(s.cells)}"
    s.cells[cell], s.base[cell], s.origin[cell], s.src[cell] = s.cells[s.focus], None, None, None
    if fate == "承認":
        s.focus = cell
    return [dict(lines={cell: (None, text or s.text())}, fate=fate)]


def restore(s):
    """元の文へ戻す。前の件の番号を全部書く。まだ反映していなければ、やめると書くだけ。"""
    drop = [k["id"] for k in s.asked() if s.focus in k["lines"]]
    now, to = s.want(s.focus), s.base[s.focus]
    if not s.fn or not drop or now == to:
        return None
    return [dict(lines={s.focus: (now, to)} if s.src[s.focus] == now else {}, withdraws=drop)]


def restore_bare(s):
    """元の文へ戻す。やめる番号を書き忘れる。"""
    now, to = s.want(s.focus), s.origin[s.focus]
    if not s.fn or to is None or now == to:
        return None
    return add(s, text=to) if now is None else [dict(lines={s.focus: (now, to)})]


def redo(s):
    k = last(s, s.focus)
    if not s.fn or k is None or "機能" in k["lines"]:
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
    return s.fn and s.target()[1] and [dict(lines={"機能": (s.want("N"), None)})]


def rename(s):
    return s.fn and s.target()[1] and [dict(lines=change(s, "N", f"受注の登録 {len(s.crs)}"))]


def two_lines(s):
    return s.fn and s.want(s.focus) and s.want("B") and [dict(lines=change(s, s.focus, s.text()) | change(s, "B", f"{s.want('B')}。{len(s.crs)} 回目"))]


def two_changes(s):
    """先に起票した件を、後から承認する。"""
    return s.fn and s.want(s.focus) and [dict(lines=change(s, s.focus, s.text())), dict(lines=change(s, "B", f"{s.want('B')}。{len(s.crs)} 回目"), first=True)]


def small(s):
    """台帳に起こさない、字句の小さな直し。守る原則の文は、小さな直しでも人の承認が要るので、ここでは直さない。"""
    if s.fn and s.focus != "P" and s.src[s.focus] and not s.touched(s.focus):
        s.edit(s.focus, s.src[s.focus] + "。")
        return []
    return None


def small_other(s):
    if s.fn:
        s.edit("K", s.src["K"] + "。")
        return []
    return None


def freeze(s):
    return [] if s.clear() and s.order and {k["id"] for k in s.order} - s.frozen else None


OPS = {"直す": fix, "消す": remove, "足す": add, "戻す": restore, "戻す（番号の書き忘れ）": restore_bare, "やめて直す": redo, "やめる": drop, "やめる件をやめる": drop_drop,
       **{f"{fate}の{name}": (lambda s, f=f, fate=fate: f(s, fate)) for fate in ("却下", "起票", "片方") for name, f in (("直す", fix), ("消す", remove), ("足す", add))},
       "機能ごと消す": remove_function, "名前を変える": rename, "2 行の件": two_lines, "2 件を逆の順に承認": two_changes,
       "小さな直し": small, "ほかの文の小さな直し": small_other, "凍結": freeze}
QUIET = ("却下", "起票", "片方", "小さな", "ほかの", "凍結")       # 反映する物が無い操作


# ---------------------------------------------------------------- 1 つの操作を、段ごとに確かめる
class Walk:
    def __init__(self, world):
        self.w, self.missed, self.stopped, self.count, self.path = world, collections.defaultdict(list), collections.defaultdict(list), collections.Counter(), ()
        self.turn = 0

    def ask(self, stage, ok, passed, why=""):
        self.count[stage] += 1
        if ok != passed:
            (self.stopped if ok else self.missed)[stage].append(("・".join(self.path), str(why)[:300]))

    def pr(self, s, stage, ok=True, src=None, fn=None):
        """作業ツリーを、この依頼の中身にして検査を回す。"""
        self.w.put(s.files(src, fn))
        got = errors(self.w)
        self.ask(stage, ok, not got, got or (src, fn))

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
        got = errors(self.w, "spec", f"spec/v{s.version + 1}")
        self.ask(f"{stage} 凍結", s.clear(), not got, got)
        n, left = CF.unreflected(self.w.root)
        self.ask(f"{stage} 締め", s.clear(), not left, (n, left))

    def wrong(self, s):
        """決まりに合わない依頼と、合う小さな直しの依頼。"""
        self.turn += 1
        if not s.fn or self.turn % WRONG_EVERY:
            return
        want, there = s.target()
        waiting = {a for k in s.crs if k["fate"] in ("起票", "片方") for a, _ in k["lines"].values()}
        alive = {k["id"] for k in s.effective()}
        dead = [k for k in s.crs if k["id"] not in alive]
        trials = []
        for cell in (s.focus, "B"):
            now = s.src[cell]
            if now is None or list(s.src.values()).count(now) > 1:
                continue
            bad = s.touched(cell)
            # まだ反映していない効く件の、後の文（None は消す）。その件を先に反映する依頼なので、間違いに数えない
            due = {b for k in s.effective() if k["id"] for c, (_, b) in k["lines"].items() if s.cells.get(c) == s.cells[cell] and (k["id"], c) not in s.entered}
            if bad or now not in waiting and cell != "P":
                trials.append(("別の文にする", bad, {cell: WRONG}))
            if want[cell] is not None and there and not (bad and None in due) and (bad or now not in waiting and cell != "P"):
                out = bad or any(k["lines"].get(cell, ("", ""))[1] is None and (k["fate"] == "承認" and k["id"] not in s.frozen or k["lines"][cell][0] in (now, s.first.get(now))) for k in dead)
                trials.append(("文を消す", out, {cell: None}))
            top = next((k for k in reversed(s.effective()) if cell in k["lines"]), None)
            if top and top["id"] and now == want[cell] and top["lines"][cell][0] not in (None, now, *want.values(), *due):
                trials.append(("承認なしに前の文へ戻す", True, {cell: top["lines"][cell][0]}))
        for k in dead:
            for cell, (a, b) in k["lines"].items():
                if cell in s.cells and s.src[cell] != b and b not in want.values() and (b or s.src[cell] == a and want[cell] is not None):
                    trials.append((f"効かない件を入れる（{k['fate']}）", True, {cell: b}))
        for name, bad, moved in trials:
            src = {**s.src, **moved}
            if s.files(src) == s.files():        # 同じ文が別の所から入っていて、原本は何も変わらない
                continue
            self.pr(s, f"反映の依頼 {name}", not bad, src)
            got = errors(self.w, "spec", f"spec/v{s.version + 1}")
            self.ask("違う原本の凍結" if bad else "小さな直しの後の凍結", not bad and s.clear(), not got, (moved, got))
        pair = next((k for k in s.effective() if len(k["lines"]) == 2 and all(s.src[c] == a != b == want[c] for c, (a, b) in k["lines"].items())), None)
        if pair and there:
            for cell in pair["lines"]:
                self.pr(s, "反映の依頼 2 行のうち 1 行だけ", True, {**s.src, cell: want[cell]})
                self.ask("違う原本の凍結", False, not errors(self.w, "spec", f"spec/v{s.version + 1}"), pair["id"])
        self.w.put(s.files())

    def reject_stale(self, s, src, fn):
        """原本を変える前に、前の文が無くなる承認の前の件を却下しておく。"""
        for k in s.stale(src, fn):
            s.decide(k, "却下")
        if s.files() != self.w.commits[-1]:
            s.commit()

    def play(self, story, name, now):
        """操作 1 つ。できなければ None、できたら進んだ後の人を返す。"""
        s = story.copy()
        was, was_fn = dict(s.src), s.fn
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
            self.reject_stale(s, after, was_fn)
            self.pr(s, "小さな直しの依頼", True, after)
            s.src = after
            s.commit()
        raised = [(s.raise_(m["lines"], m.get("withdraws", ()), m.get("fate", "承認")), m.get("first")) for m in made]
        if raised:
            self.pr(s, "起票の依頼")
            s.commit()
        for k, _ in sorted(raised, key=lambda x: not x[1]):
            if k["fate"] != "起票":
                s.decide(k, k["fate"])
                s.commit()
        self.reject_stale(s, *s.target()) if raised else None
        self.pr(s, "関係の無い依頼")
        self.gates(s, "反映の前")
        self.wrong(s)
        if now and not name.startswith(QUIET):
            want, there = s.target()
            self.pr(s, "正しい反映の依頼", True, want, there)
            s.merge(want, there)
            self.gates(s, "反映の後")
            self.wrong(s)
        return s

    def run(self, story, depth, pick, trail=()):
        """並びを深さ優先で全部たどる。長さ 3 は、pick が選んだ物だけ。"""
        mark = (len(self.w.commits), dict(self.w.tags))
        for name in OPS:
            for now in (True,) if name.startswith(QUIET) else (True, False):
                here = (*trail, name + ("" if now else "（後で反映）"))
                if len(here) == 3 and not pick(here):
                    continue
                self.path = here
                s = self.play(story, name, now)
                if s is not None:
                    self.count["並び"] += 1
                    if depth > 1:
                        self.run(s, depth - 1, pick, here)
                self.w.back(*mark)


def told(found):
    return "\n".join(f"{stage}: {len(rows)} 件\n" + "\n".join(f"    {p} → {why}" for p, why in sorted(rows, key=lambda r: len(r[0]))[:4]) for stage, rows in sorted(found.items()))


def walk(tmp_path, monkeypatch, focus):
    w = World(tmp_path / "p", monkeypatch)
    got, n = Walk(w), [0]

    def pick(_):
        n[0] += 1
        return n[0] % EVERY == 0 and n[0] // EVERY % PARTS == PART % PARTS
    got.run(Story(w, NUMBERS, focus), 3 if focus == "A" else 2, pick)
    return got


@pytest.mark.parametrize("focus", ["A", "P"])
def test_承認した順に当て直した正解と_どの並びでも同じ答えを出す(tmp_path, monkeypatch, focus):
    """A は決まりの文（長さ 3 まで）、P は守る原則の文（長さ 2 まで）。"""
    got = walk(tmp_path, monkeypatch, focus)
    print(dict(got.count))
    assert got.count["並び"] > 200
    assert not got.missed and not got.stopped, f"\n（ア）違うのに通る\n{told(got.missed)}\n（イ）正しいのに止まる\n{told(got.stopped)}"


def test_二つめの文の決まりは_総当たりの世界にもある():
    """正解の土台の確かめ: 何もしていない原本に、決まりの文が 2 つの機能に分かれて入っている。"""
    assert SECOND and WRONG != SECOND
