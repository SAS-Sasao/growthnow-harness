#!/usr/bin/env python3
"""wbs_phases — 大日程の第 1 階層を、フェーズの原本の単位で切り直す（オーナー 2026-12-25「フェーズの単位の切り出しができていない個所ありそうだ」）。

フェーズ（工程）の順・名前・別名・WBS で束ねる相手は、フェーズの原本の 1 か所で決める（load_phases が読む）。
WBS（plan.yaml の schedule の一番上の段）の 1 行が原本の複数のフェーズを束ねていると（「設計」= 基本設計と詳細設計、
「テスト」= 内部結合・外部結合・総合・受入、「結合テスト」= 内部結合と外部結合）、WBS のシート・大日程・全体テスト計画の段が
フェーズの単位でそろわない。束ねた行を原本のフェーズごとの行に分け、原本の順に番号を振り直し、番号を指す所を一緒に直す。

  uv run python tools/wbs_plan.py phases                     # 切り直しの案と、番号の対応を見せる（書かない）
  uv run python tools/wbs_plan.py phases --write             # plan.yaml・test-plan.yaml・estimate.yaml に書く
  uv run python tools/wbs_plan.py phases --assign 3.1=詳細設計   # 束ねた行の下の行の入り先を人が決める（何度でも付けられる）

名前の引き方（match）: 原本の名前と別名が文に入っていればそのフェーズ（長い名前が先）。入っていなければ、原本の 2 つ以上の
フェーズの名前の終わりに共通する言葉（設計・結合テスト・テスト）で束ねた名前とみなし、その言葉で終わるフェーズを全部引く
（WBS で別のフェーズに束ねるもの、例 単体テスト → 実装、は除く）。束ねた行の下の行は、候補のフェーズの中で、名前から共通の言葉を
除いた違いの言葉（内部・外部・基本・詳細・総合・受入）でも引く。

切り直し（split）:
- 束ねた行の下の行は、引いたフェーズの下に移す。フェーズの名前そのものの行（「総合テスト」）は第 1 階層に上がり、その下の行は 1 段上がる
- 引けない行は始まりの日を含むフェーズ（重なればいちばん後に始まったもの。無ければ候補の最初）、フェーズゲートの行（gate）は候補の最後に置き、人が確かめるように知らせる（--assign で決め直す）
- 分けた行の期間は、下の大日程の行（ほかに行があれば里程標とゲートは数えない）と、そのフェーズに入る WBS の行（wbs.items）の日付を覆う。
  どちらも無いフェーズは、束ねた行の期間を前から等分する。上がった行の期間も、下の行と WBS の行を覆うように広げる
- wbs.phase_kinds（第 1 階層の番号 → 工程）は、新しい番号と原本の工程の名前で書き直す（分けた行の番号は外す）
- フェーズ完了台帳（docs/00-project/phases.yaml）は、分けたフェーズの名前・予定の期間・ゲートに合わせ、増えたフェーズの行を足す。
  ゲートが移った行の「ゲートの記録」は対象外にする。承認待ち・承認済のフェーズを分けることになるときは書かずに止める（終了コード 1）
- 見積の作業の種類（work_days.types）で束ねた工程（設計・テスト）を持つ行は、前の版の既定のままなら既定の分けた作業（split_from）に置き換える
  （日数の和は同じ）。人が変えた作業は分けずに知らせる
- 番号を指す所: schedule の after・depends_on・not_after、wbs.items の phase と after（key の工程で入り先を決める。key の無い行は名前）、
  master_schedule の phases（束ねたフェーズは分け、ゲートは最後に付ける）、全体テスト計画の levels（束ねた段は分け、V 字の相手は原本）、
  見積の items の wbs と contracts の phases。束ねた行を指す先行は、分けた先の全部を指す
- 分けたフェーズの段の目的と範囲は、元の段の写しなので人が書き分ける（知らせる）
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import datetime as dt
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import source_yaml as yaml  # noqa: E402
import wbs_uid  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
PH_RE = re.compile(rf"^{id_shapes.of('PH', capture=True)}$")   # 大日程のフェーズの ID
PLAN = "docs/01-requirements/04-plan/plan.yaml"
TEST_PLAN = "docs/01-requirements/04-plan/test-plan.yaml"
ESTIMATE = "docs/01-requirements/04-plan/estimate.yaml"
TOOL_FROM = ("設計", "要件の想定", "目録")   # wbs_plan・wbs_catalog が作った行
CMD = "uv run python tools/wbs_plan.py phases"


def s(v) -> str:
    return "" if v is None else str(v).strip()


def as_list(v) -> list:
    if v is None or v == "":
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


# ---------------------------------------------------------------- 原本
CATALOG = "docs/documents.yaml"
_CACHE: dict[str, list[dict]] = {}


def load_phases(root: pathlib.Path | None = None) -> list[dict]:
    """フェーズの原本（目録の legend.phases）の並び。parts を持つフェーズ（テスト）は parts を並べる（WBS・テストの段の単位）。
    案件に原本が無ければ汎用版の原本。[{name, aliases, wbs_group, pairs_with, actor, prefix, column}]"""
    for base in ([pathlib.Path(root)] if root else []) + [ROOT]:
        p = base / CATALOG
        key = str(p)
        if key in _CACHE:
            return [dict(x) for x in _CACHE[key]]
        try:
            cat = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
        except yaml.YAMLError:
            cat = None
        ph = ((cat or {}).get("legend") or {}).get("phases") if isinstance(cat, dict) else None
        if not isinstance(ph, list) or not ph:
            continue
        out = []
        for x in ph:
            x = x if isinstance(x, dict) else {"name": s(x)}
            parts = [y for y in x.get("parts") or [] if isinstance(y, dict) and s(y.get("name"))]
            for y in parts or [x]:
                q = {k: v for k, v in y.items() if k != "parts"}
                q["name"] = s(q["name"])
                q["column"] = s(x.get("name"))
                q["test"] = bool(parts)
                out.append(q)
        _CACHE[key] = out
        return [dict(x) for x in out]
    raise FileNotFoundError(f"フェーズの原本（{CATALOG} の legend.phases）が無い")


def targets(phases: list[dict]) -> list[str]:
    """WBS の第 1 階層になるフェーズの名前（原本の順。WBS で別のフェーズに束ねるものを除く）。"""
    return [p["name"] for p in phases if s(p.get("wbs_group")) in ("", p["name"])]


def _to(p: dict) -> str:
    return s(p.get("wbs_group")) or p["name"]


def _order(names, phases) -> list[str]:
    tg = targets(phases)
    got = list(dict.fromkeys(names))
    return sorted(got, key=lambda n: tg.index(n) if n in tg else len(tg))


def _kana(c: str) -> bool:
    return "\u30a0" <= c <= "\u30ff"


def _generic(phases: list[dict]) -> dict[str, list[str]]:
    """束ねた名前の言葉 → その言葉で終わるフェーズ（WBS の第 1 階層の名前。束ねる相手のあるものは除く）。
    2 つ以上の名前の終わりに共通し、どの名前でも前に 2 字以上が残り、カタカナの語の途中で切れない言葉（設計・結合テスト・テスト）。"""
    names = [p["name"] for p in phases if s(p.get("wbs_group")) in ("", p["name"])]
    out: dict[str, list[str]] = {}
    for n in names:
        for k in range(2, len(n) - 1):
            w = n[k:]
            if w in out or w in names or (_kana(w[0]) and _kana(n[k - 1])):
                continue
            ends = [m for m in names if m.endswith(w)]
            if len(ends) >= 2 and all(len(m) - len(w) >= 2 for m in ends):
                out[w] = ends
    return out


def _weak(cands: list[str], phases: list[dict]) -> dict[str, str]:
    """候補のフェーズの違いの言葉（名前から束ねの言葉を除いた頭。内部・外部・基本・詳細・総合・受入）→ フェーズ。"""
    out = {}
    gen = sorted(_generic(phases), key=len, reverse=True)
    for c in cands:
        w = next((w for w in gen if c.endswith(w) and len(c) > len(w)), None)
        if w:
            out.setdefault(c[: -len(w)], c)
    return out


def _words(phases: list[dict]) -> list[tuple[str, str]]:
    return sorted(((s(n), _to(p)) for p in phases for n in [p["name"], *as_list(p.get("aliases"))] if s(n)),
                  key=lambda x: len(x[0]), reverse=True)


# 束ねの言葉の前に来てよい字（語の頭。「運用テスト」の「テスト」は束ねでない）。名前が別に当たった文では、並べる区切りの後だけ
# （「設計・開発」は束ね、「実装（単体のテストを含む）」の「テスト」は実装の説明なので数えない）
LIST_SEP = set(" \t・、,，/／と及")
BOUND = LIST_SEP | set("\u3000（(「『【の")


def _bundles(rest: str, gen: list[tuple[str, list[str]]], within: list[str] | None, bound=BOUND) -> list[str]:
    """rest の中の束ねの言葉（語の頭にあるもの）が指すフェーズ。長い言葉から引き、引いた所は消す（「結合テスト」の中の「テスト」を数えない）。"""
    out: list[str] = []
    for w, ends in gen:
        i = rest.find(w)
        while i >= 0:
            if i == 0 or rest[i - 1] in bound:
                out += [e for e in ends if within is None or e in within]
                rest = rest[:i] + "\u3000" * len(w) + rest[i + len(w):]
            i = rest.find(w, i + 1)
    return out


def match(name, phases: list[dict], within: list[str] | None = None) -> list[str]:
    """名前 → 当たる WBS の第 1 階層のフェーズ（原本の順）。
    原本の名前・別名が入っていればそのフェーズ。束ねの言葉（設計・結合テスト・テスト）が語の頭にあれば、その言葉で終わるフェーズを全部
    （「設計・開発」= 基本設計・詳細設計・実装。「運用テスト」「性能テスト」は前に別の語が付くので束ねでない）。
    「移行の設計」のように「フェーズの名前 + の + 束ねの言葉」なら後ろの言葉が主（設計）。
    within を渡すと、その候補の中だけで引き、候補の違いの言葉（外部・内部・受入 など）でも引く。"""
    text = s(name)
    if not text:
        return []
    gen = sorted(_generic(phases).items(), key=lambda x: len(x[0]), reverse=True)
    hits, rest = [], text
    for w, to in _words(phases):
        if w in rest:
            hits.append(to)
            rest = rest.replace(w, "\u3000")
    if hits:
        for w, ends in gen:   # 「移行の設計」: 名前の後の「の + 束ねの言葉」が主
            if rest.endswith("\u3000の" + w) or re.search("\u3000の" + re.escape(w) + r"(?![^\s（(])", rest):
                hits = list(ends)
                rest = ""
                break
    if within is not None:
        hits = [h for h in hits if h in within]
        if not hits:
            hits = [to for w, to in sorted(_weak(within, phases).items(), key=lambda x: len(x[0]), reverse=True) if w in rest]
    if within is None or not hits:
        hits += _bundles(rest, gen, within, LIST_SEP if hits else BOUND)
    return _order(hits, phases)


# ---------------------------------------------------------------- 木
@dataclasses.dataclass
class Node:
    row: dict
    kids: list["Node"] = dataclasses.field(default_factory=list)

    @property
    def no(self) -> str:
        return s(self.row.get("wbs"))

    @property
    def name(self) -> str:
        return s(self.row.get("label") or self.row.get("task"))

    def walk(self):
        yield self
        for k in self.kids:
            yield from k.walk()


def tree(schedule: list) -> list[Node]:
    tops: list[Node] = []
    by: dict[str, Node] = {}
    for r in schedule or []:
        if not isinstance(r, dict) or not s(r.get("wbs")):
            continue
        n = Node(dict(r))
        no = n.no
        parent = by.get(no.rsplit(".", 1)[0]) if "." in no else None
        (parent.kids if parent else tops).append(n)
        by[no] = n
    return tops


def _date(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(s(v)[:10])
    except ValueError:
        return None


def _iso(d: dt.date | None, like) -> object:
    if d is None:
        return None
    return d.isoformat() if isinstance(like, str) or like is None else d


def _is_mark(r: dict) -> bool:
    """里程標・ゲート（期間を持たない行）。"""
    a, b = _date(r.get("start")), _date(r.get("end"))
    return bool(s(r.get("gate"))) or (a is not None and a == b) or "里程標" in s(r.get("task"))


# ---------------------------------------------------------------- 切り直し
@dataclasses.dataclass
class Result:
    schedule: list[dict]
    items: list[dict]
    master_schedule: dict | None
    test_plan: dict | None
    estimate: dict | None
    renumber: dict[str, str]          # 前の番号 → 新しい番号（変わったものだけ）
    expand: dict[str, list[str]]      # 束ねた行の前の番号 → 分けた先の番号の全部
    keys: dict[str, str]              # 前の key → 新しい key（工程が変わった作った行）
    notes: list[str]
    changed: bool
    split_of: dict[str, list[str]]    # 束ねた第 1 階層の名前 → 分けた先のフェーズ
    level_src: list[int] = dataclasses.field(default_factory=list)   # 新しい段ごとの、元の段の位置
    phase_kinds: dict | None = None   # 直した wbs.phase_kinds（番号は新しい番号、工程は原本の名前。元に無ければ None）
    levels_changed: bool = False      # 全体テスト計画の段を分けた
    plan_changed: bool = False        # plan.yaml を書き直す所がある
    deliverables: list | None = None  # 付け替えた plan.yaml の deliverables（成果物 → フェーズの番号）
    split_level_names: dict = dataclasses.field(default_factory=dict)   # 分けた全体テスト計画の段の前の名前 → 分けた先
    record: list = dataclasses.field(default_factory=list)              # 束ねた行に人が書いていた値と、その行き先
    parted: list = dataclasses.field(default_factory=list)              # 分けた大日程のフェーズ [(前の行, [分けた先の行])]

    def as_plan(self, plan: dict) -> dict:
        out = dict(plan)
        out["schedule"] = self.schedule
        if isinstance(plan.get("wbs"), dict):
            out["wbs"] = {**plan["wbs"], "items": self.items}
            if self.phase_kinds is not None:
                out["wbs"]["phase_kinds"] = self.phase_kinds
        if self.master_schedule is not None:
            out["master_schedule"] = self.master_schedule
        return out


def _kind_of_key(key: str) -> str | None:
    import wbs_plan as WP
    rev = {v: k for k, v in WP.PREFIX.items()}
    return rev.get(key.split(":")[0]) if ":" in key else None


def split(plan: dict, phases: list[dict], test_plan: dict | None = None, estimate: dict | None = None,
          assign: dict[str, str] | None = None, key_kind=None, decisions: dict | None = None,
          catalog: list[tuple[str, str]] | None = None) -> Result:
    """束ねた第 1 階層を原本のフェーズごとに分け、番号を振り直す。key_kind は WBS の行の key → 工程（無ければ wbs_plan の key の頭）。
    decisions は決定の記録（番号を書き換えず、読み替えを知らせる）。catalog は目録の [(文書の名前, 置く工程)]（成果物の行き先を決める）。
    人の書いた日付・名前は変えない（独立レビュー rev104 指摘 1）。道具が仮に置いた行の日付は、入ったフェーズの期間に収める。"""
    assign = {s(k): s(v) for k, v in (assign or {}).items()}
    key_kind = key_kind or _kind_of_key
    notes: list[str] = []
    record: list[dict] = []   # 束ねた行に人が書いていた値（切り直しの記録 docs/00-project/runs/ に残す）
    # (フェーズの名前, 残す木 | None, 新しい第 1 階層の行, 上げた行の前の番号, 下の行)
    out: list[tuple[str, Node | None, dict | None, str, list[Node]]] = []
    dissolved: dict[str, list[str]] = {}   # 消える束ねの行の前の番号 → 分けた先のフェーズ
    split_of: dict[str, list[str]] = {}
    old_l1: dict[str, Node] = {}
    tops_all = tree(plan.get("schedule") or [])
    taken = _singles(tops_all, phases)   # 第 1 階層にもうあるフェーズ（束ねた行から 2 度作らない）
    for top in tops_all:
        old_l1[top.no] = top
        ts = _bundle_of(top.name, phases, taken)
        if not ts:
            out.append((top.name, top, None, "", []))
            continue
        taken |= set(ts)
        split_of[top.name] = ts
        dissolved[top.no] = ts
        bundle_rows: list[tuple[dict, list[str]]] = [(top.row, ts)]   # 消える束ねの行（人の書いた担当・注記を分けた行へ写す）
        made: set[str] = set()                                        # 新しく作った第 1 階層の行（人の行でない）
        links: dict = {}                                              # (束ねた行, 項目) → 決定・出典を足した行ごとの結果
        buckets: dict[str, dict] = {t: {"up": None, "kids": []} for t in ts}

        def place(nodes: list[Node], cands: list[str]):
            for c in nodes:
                if c.no in assign and assign[c.no] in buckets:
                    buckets[assign[c.no]]["kids"].append(c)
                    continue
                m = match(c.name, phases, within=cands)
                if len(m) == 1 and match(c.name, phases) == m and not _is_mark(c.row) and buckets[m[0]]["up"] is None:
                    buckets[m[0]]["up"] = c          # フェーズの名前そのものの行は第 1 階層に上がる
                elif len(m) > 1 and c.kids:
                    dissolved[c.no] = m              # 束ねの行（結合テスト）は消して、下の行を振り分ける
                    bundle_rows.append((c.row, m))
                    place(c.kids, m)
                else:
                    cand = m or cands
                    t = cand[-1] if s(c.row.get("gate")) else cand[0]
                    buckets[t]["kids"].append(c)
                    if len(cand) > 1:
                        notes.append(f"「{c.name}」（{c.no}）は {t} に置いた。違えば --assign {c.no}=フェーズの名前 で決め直す")

        place(top.kids, ts)
        a, b = _date(top.row.get("start")), _date(top.row.get("end"))

        def _dated(t, marks):
            v = buckets[t]
            return [k.row for n in ([v["up"]] if v["up"] else []) + v["kids"] for k in n.walk()
                    if (marks or not _is_mark(k.row)) and _date(k.row.get("start")) and _date(k.row.get("end"))]
        # 期間: 大日程の下の行と、そこに入る WBS の行（key の工程か名前で決まるもの）の最初と最後（里程標・ゲートは、ほかに行が
        # あるときだけ数える）。どちらも無ければ前後のフェーズの間の空き（束ねた行の期間の中）。
        # 空きが無いとき（前後が詰まっている・どれにも行が無い）は束ねた行の期間を前から等分（独立レビュー S3: WBS の行の日付を見ていなかった）
        own = _item_dates(plan, top, ts, phases, key_kind)
        span: dict[str, tuple] = {}
        for t in ts:
            rows_t = (_dated(t, True) if _dated(t, False) or own.get(t) else []) + own.get(t, [])
            if rows_t:
                span[t] = (min(_date(r["start"]) for r in rows_t), max(_date(r["end"]) for r in rows_t))
        gap: dict[str, tuple] = {}
        for i, t in enumerate(ts):
            if t in span or not (a and b):
                continue
            prev = [span[u][1] for u in ts[:i] if u in span]
            nxt = [span[u][0] for u in ts[i + 1:] if u in span]
            g0 = max(prev) + dt.timedelta(days=1) if prev else a
            g1 = min(nxt) - dt.timedelta(days=1) if nxt else b
            if prev or nxt:
                if g0 <= g1:
                    gap[t] = (g0, g1)
        even = any(t not in span and t not in gap for t in ts)
        for i, t in enumerate(ts):
            v = buckets[t]
            up = v["up"]
            if up is not None:
                # 上げた行は人の書いた行なので、名前・日付・担当をそのまま使う（rev104 指摘 1: 仮の日付で広げていた）。
                # 日付が無いときだけ、中の行とゲートから決める
                row = dict(up.row)
                kids = up.kids + v["kids"]
                _inherit(row, t, bundle_rows, notes, up=True, links=links)
                if t in span and not (_date(row.get("start")) and _date(row.get("end"))):
                    row["start"], row["end"] = _iso(span[t][0], row.get("start")), _iso(span[t][1], row.get("end"))
            else:
                row = {"wbs": "", "task": t}
                kids = v["kids"]
                if t in span:
                    st, en = span[t]
                elif t in gap:
                    st, en = gap[t]
                elif even and a and b:
                    days = (b - a).days + 1
                    st, en = a + dt.timedelta(days=days * i // len(ts)), a + dt.timedelta(days=days * (i + 1) // len(ts) - 1)
                else:
                    st, en = a, b
                row["start"], row["end"] = _iso(st, top.row.get("start")), _iso(en, top.row.get("end"))
                if t not in span:
                    notes.append(f"「{t}」は大日程の下の行が無い。期間（{row['start']}〜{row['end']}）は"
                                 f"{'前後のフェーズの間の空き' if t in gap else '束ねた行の期間の等分'}なので、作業の行を足して決め直す")
                _inherit(row, t, bundle_rows, notes, links=links)
            if i == 0:
                for k in ("after", "depends_on", "not_after"):
                    if k in top.row and k not in row:
                        row[k] = top.row[k]
            kids.sort(key=lambda n: _seq(n.no))
            out.append((t, None, row, up.no if up else "", kids))
            if up is None:
                made.add(t)
        _report_bundles(bundle_rows, made, notes, record, links)
    # 番号を振り直す
    renumber: dict[str, str] = {}
    new_rows: list[dict] = []
    l1_of: dict[str, str] = {}   # 分けたフェーズの名前 → 新しい第 1 階層の番号

    def number(node: Node, no: str):
        renumber[node.no] = no
        new_rows.append({**node.row, "wbs": no})
        for j, k in enumerate(node.kids, 1):
            number(k, f"{no}.{j}")

    for i, (name, keep, row, up_no, kids) in enumerate(out, 1):
        no = str(i)
        if keep is not None:
            number(keep, no)
            continue
        l1_of[name] = no
        new_rows.append({**row, "wbs": no})
        if up_no:
            renumber[up_no] = no
        for j, k in enumerate(kids, 1):
            number(k, f"{no}.{j}")
    expand = {old: [l1_of[t] for t in ts if t in l1_of] for old, ts in dissolved.items()}
    for old, news in expand.items():
        if news:
            renumber.setdefault(old, news[0])
    renumber = {k: v for k, v in renumber.items() if k != v}

    def ref(x) -> list:
        k = s(x)
        if expand.get(k):
            return list(expand[k])
        return [renumber[k]] if k in renumber else [x]

    def refs(v) -> list:
        return list(dict.fromkeys(y for x in as_list(v) for y in ref(x)))

    for r in new_rows:
        for k in ("after", "depends_on", "not_after"):
            if k in r:
                r[k] = refs(r[k])
    # 詳細な WBS の行
    import wbs_plan as WP
    names_l1 = {no: n.name for no, n in old_l1.items()}
    items, keys, moved = [], {}, []
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    for it in wbs.get("items") or []:
        if not isinstance(it, dict):
            items.append(it)
            continue
        x = dict(it)
        ph = s(x.get("phase"))
        no = ph if ph in old_l1 else next((n for n, nm in names_l1.items() if nm == ph), ph)
        if no in dissolved:
            moved.append(len(items))
            ts = dissolved[no]
            key = s(x.get("key"))
            kind = key_kind(key) if key else None
            if kind not in ts:
                m = match(" ".join(s(x.get(k)) for k in ("task", "deliverable")), phases, within=ts)
                kind = m[0] if len(m) == 1 else None
            if kind is None:
                d = _date(x.get("start"))
                rows = {t: next((r for r in new_rows if s(r.get("wbs")) == l1_of.get(t)), {}) for t in ts}
                inside = [t for t in ts if d and _date(rows[t].get("start")) and _date(rows[t].get("end"))
                          and _date(rows[t]["start"]) <= d <= _date(rows[t]["end"])]
                if inside:   # 期間が重なれば、いちばん後に始まったフェーズ（その日に進んでいる最後の工程）
                    kind = max(inside, key=lambda t: (_date(rows[t]["start"]), ts.index(t)))
                    notes.append(f"WBS の行「{s(x.get('task'))} / {s(x.get('deliverable'))}」は始まりの日の期間で {kind} に置いた（工程が引けない）")
                else:
                    kind = ts[0]
                    notes.append(f"WBS の行「{s(x.get('task'))} / {s(x.get('deliverable'))}」は {kind} に置いた（工程が引けない）")
            x["phase"] = l1_of[kind]
            pre = WP.PREFIX.get(kind)
            if key and ":" in key and s(x.get("from")) in TOOL_FROM and pre and key.split(":")[0] != pre and key.split(":")[0] in WP.PREFIX.values():
                nk = f"{pre}:{key.split(':', 1)[1]}"
                keys[key] = nk
                x["key"] = nk
        elif no in renumber:
            x["phase"] = renumber[no]
        if "after" in x:
            x["after"] = refs(x["after"])
        items.append(x)
    if keys:
        for x in items:
            if isinstance(x, dict) and "after" in x:
                x["after"] = [keys.get(s(y), y) for y in x["after"]]
    _fit_dates(items, moved, new_rows, plan, dissolved, notes)
    # 大日程（master_schedule）: 束ねたフェーズは分け、ゲートは分けた先の最後
    ms = plan.get("master_schedule") if isinstance(plan.get("master_schedule"), dict) else None
    new_ms, parted = None, []
    if ms is not None:
        phs = [p for p in ms.get("phases") or [] if isinstance(p, dict)]
        ids = [int(m[1]) for p in phs for m in [PH_RE.match(s(p.get("id")))] if m]
        nxt = max(ids, default=0) + 1
        rows_by_no = {s(r["wbs"]): r for r in new_rows}
        lst = []
        for p in phs:
            parts = [t for t in match(s(p.get("name")), phases) if t in l1_of]
            if len(parts) > 1:
                for j, t in enumerate(parts):
                    q = {k: v for k, v in p.items() if k not in ("gate", "uid")}   # 分けた段は、どれも新しいフェーズ（印は _mark_parted が振る）
                    if j:
                        q["id"] = f"PH-{nxt}"
                        nxt += 1
                    q["name"], q["wbs"] = t, [l1_of[t]]
                    r = rows_by_no.get(l1_of[t]) or {}
                    for k in ("start", "end"):
                        if _date(r.get(k)) and k in p:
                            q[k] = _date(r[k]).strftime("%Y-%m")
                    if j == len(parts) - 1 and "gate" in p:
                        q["gate"] = p["gate"]
                    lst.append(q)
                parted.append((p, lst[-len(parts):]))
            else:
                q = dict(p)
                if "wbs" in q:
                    q["wbs"] = refs(q["wbs"])
                lst.append(q)
        new_ms = {**ms, "phases": lst}
    # 全体テスト計画の段: 束ねた段は分け、V 字の相手は原本
    new_tp, level_src, split_levels = None, [], {}
    pairs = {p["name"]: s(p.get("pairs_with")) for p in phases}
    if isinstance(test_plan, dict):
        lv = []
        for i, x in enumerate(test_plan.get("levels") or []):
            ts = match(s(x.get("name")), phases) if isinstance(x, dict) else []
            if len(ts) > 1 and all(_is_test(t, phases) for t in ts):
                for t in ts:
                    q = {**x, "name": t}
                    if pairs.get(t):
                        q["pairs_with"] = pairs[t]
                    if t in l1_of:
                        q["wbs"] = [l1_of[t]]
                    lv.append(q)
                    level_src.append(i)
                notes.append(f"全体テスト計画の段「{s(x.get('name'))}」を {'・'.join(ts)} に分けた。目的・範囲・入る条件は元の段の写しなので書き分ける")
                split_levels[s(x.get("name"))] = ts
            else:
                q = dict(x) if isinstance(x, dict) else x
                if isinstance(q, dict) and "wbs" in q:
                    q["wbs"] = refs(q["wbs"])
                lv.append(q)
                level_src.append(i)
        new_tp = {**test_plan, "levels": lv}
    # 見積
    new_est = None
    if isinstance(estimate, dict):
        new_est = dict(estimate)
        if isinstance(estimate.get("items"), list):
            its = []
            for x in estimate["items"]:
                if isinstance(x, dict) and s(x.get("wbs")):
                    got = ref(x["wbs"])
                    if len(got) > 1:
                        notes.append(f"見積の {s(x.get('id'))} は束ねた行（{s(x['wbs'])}）を指していたので最初の {got[0]} にした。分けるなら人が書く")
                    x = {**x, "wbs": got[0]}
                its.append(x)
            new_est["items"] = its
        wd = estimate.get("work_days")
        if isinstance(wd, dict) and isinstance(wd.get("types"), list):   # 作業の種類が引く WBS の行（rev104 指摘 3 の数え上げで見つけた）
            new_est["work_days"] = {**wd, "types": [{**x, "wbs": refs(x["wbs"])} if isinstance(x, dict) and x.get("wbs") else x
                                                    for x in wd["types"]]}
        if isinstance(estimate.get("contracts"), list):
            new_est["contracts"] = [{**c, "phases": refs(c.get("phases"))} if isinstance(c, dict) and "phases" in c else c
                                    for c in estimate["contracts"]]
    new_dl = _deliverables(plan, phases, expand, renumber, new_rows, new_ms, catalog, notes)
    _record_notes(plan, decisions, expand, renumber, new_rows, notes)
    pk = _new_phase_kinds(plan, old_l1, dissolved, renumber)
    old_pk = (plan.get("wbs") or {}).get("phase_kinds") if isinstance(plan.get("wbs"), dict) else None
    pk_changed = pk is not None and {s(k): v for k, v in (old_pk or {}).items()} != pk
    levels_changed = isinstance(test_plan, dict) and [s(x.get("name")) if isinstance(x, dict) else x for x in test_plan.get("levels") or []] \
        != [s(x.get("name")) if isinstance(x, dict) else x for x in (new_tp or {}).get("levels") or []]
    plan_changed = bool(renumber or keys or pk_changed)
    changed = plan_changed or bool(levels_changed)
    return Result(new_rows, items, new_ms, new_tp, new_est, renumber, expand, keys, notes, changed, split_of, level_src,
                  pk if pk_changed else None, bool(levels_changed), plan_changed, new_dl, split_levels, record, parted)


# 番号（WBS の行の番号）を持つ所の台帳（rev104 指摘 3）。(ファイル, キーの道, 扱い)。
# 直す: 切り直しで付け替える。知らせる: 書き換えず、読み替えを知らせる（記録・文）。
# tests/tools/test_wbs_phases_invariants.py が、見本・雛形で番号を持つのにここに無いキーを止める
DECISIONS = "docs/00-project/decisions.yaml"
REFS = [
    (PLAN, "schedule/wbs", "直す"), (PLAN, "schedule/after", "直す"), (PLAN, "schedule/depends_on", "直す"),
    (PLAN, "schedule/not_after", "直す"), (PLAN, "wbs/items/phase", "直す"), (PLAN, "wbs/items/after", "直す"),
    (PLAN, "master_schedule/phases/wbs", "直す"), (PLAN, "deliverables/wbs", "直す"),
    (PLAN, "meetings/phase", "知らせる"),          # 会議の期間を文で書く所（「2 要件定義・3〜8」）。文なので書き換えない
    (TEST_PLAN, "levels/wbs", "直す"), (ESTIMATE, "items/wbs", "直す"), (ESTIMATE, "contracts/phases", "直す"),
    (ESTIMATE, "work_days/types/wbs", "直す"),
    # 決定の記録は、決めた時の番号のまま残す（何を決めたかの記録で、番号で引く道具は無い。書き換えると記録が変わる）
    (DECISIONS, "items/schedule/wbs", "知らせる"),
]
NUM_TOKEN = re.compile(r"(?<![\d.])\d+(?:\.\d+)*(?![\d.])")


KEEP_OUT = ("status", "actual_start", "actual_end", "progress", "done")   # 写さない（まだ始まっていないフェーズが実施中になる）。知らせる
STRUCT = ("wbs", "task", "start", "end", "after", "depends_on", "not_after", "gate")   # 分けると決め直す項目（番号・名前・日付・先行・ゲート）


def _inherit(row: dict, t: str, bundle_rows: list, notes: list[str], up: bool = False, links: dict | None = None) -> None:
    """第 1 階層の行（t）に、それを含む束ねの行に人が書いた値を移す（rev104 2 回目 K5。統括の決め 2026-12-25）。知らせは _report_bundles。
    - 行き先が 1 つに決まる（束ねの行の分けた先が t だけ）: 担当も注記もほかの項目も t の行へ移す（t の行に同じ項目があれば、その行の値を残して知らせる）
    - 決まらない: 新しく作った行には、注記を写し、担当とほかの項目は注記に「前の束ねた行の担当: ○○」と残す。人の行（上げた行）は書き換えない
    - 状態と実績は写さない"""
    for src, ts in bundle_rows:
        if t not in ts:
            continue
        one, name = len(ts) == 1, s(src.get("task"))
        for k, v in src.items():
            if k in STRUCT or k in KEEP_OUT or v in (None, "", []):
                continue
            if k in LINKS:
                got = _add_link(row, k, v, t, up)
                if links is not None:
                    links.setdefault((id(src), k), []).append(got)
                continue
            if one:
                if k == "note" and s(row.get("note")) and s(v) not in s(row.get("note")):
                    row["note"] = f"{s(row['note'])}・{s(v)}"
                elif k not in row or row.get(k) in (None, "", []):
                    row[k] = v
                elif row.get(k) != v:
                    notes.append(f"束ねた行「{name}」の {_label(k)}「{_say(v)}」は、行き先の「{t}」に別の値があるので移さない。人が決める")
                continue
            if up:
                continue
            add = s(v) if k == "note" else f"前の束ねた行の{_label(k)}: {_say(v)}"
            if add not in s(row.get("note")):
                row["note"] = "・".join(x for x in (s(row.get("note")), add) if x)


LINKS = ("decision", "source")   # 分けたどの行にも当てはまる根拠。分けた行の全部（人の行も）に項目のまま足す（統括の決め 2026-12-25。source は spec_check が読む）


def _add_link(row: dict, k: str, v, t: str, human: bool) -> dict:
    """決定・出典を、分けた行に項目のまま足し、行ごとの結果を返す（rev104 #117 指摘 9。統括の決め 2026-12-25）。
    結果は 3 つ: 足した（値が無かった・一覧に無い値を足した）・同じ（もともと同じ値があり変えていない）・
    変えない（別の値があり 1 つしか書けない形なので変えていない。人が決める）"""
    add = list(v) if isinstance(v, list) else [v]
    cur = row.get(k)
    before = copy.deepcopy(cur) if cur not in (None, "", []) else None
    if before is None:
        row[k] = list(add) if isinstance(v, list) else v
        how = "足した"
    elif isinstance(cur, list):
        more = [x for x in add if x not in cur]
        cur.extend(more)
        how = "足した" if more else "同じ"
    else:
        how = "同じ" if [cur] == add else "変えない"
    return {"phase": t, "row": s(row.get("task")), "human": bool(human), "before": before,
            "after": copy.deepcopy(row.get(k)), "result": how}


def _label(k: str) -> str:
    return {"by": "担当", "note": "注記"}.get(k, k)


def _report_bundles(bundle_rows: list, made: set[str], notes: list[str], record: list[dict], links: dict | None = None) -> None:
    """束ねた行に人が書いていた値を、束ねた行ごと・項目ごとに 1 回ずつ「確かめる」に出し、記録に残す（行の名前・欄・値・移す先の候補）。
    分けた先が全部人の行（上げた行）のときは、人の行を書き換えないので、値はこの知らせと記録にだけ残る（rev104 #117 の止める指摘）。"""
    for src, ts in bundle_rows:
        name = s(src.get("task"))
        news = [t for t in ts if t in made]
        for k, v in src.items():
            if k in STRUCT or v in (None, "", []):
                continue
            if k in KEEP_OUT:
                how = f"分けた行（{'・'.join(ts)}）に写さない。どのフェーズが始まっているかを人が決め直す"
            elif k in LINKS:
                rows = (links or {}).get((id(src), k), [])
                for x in rows:
                    who = "人の行" if x["human"] else "新しく作った行"
                    if x["result"] == "足した":
                        how = f"足した（前の値「{_say(x['before']) if x['before'] is not None else 'なし'}」→ 後の値「{_say(x['after'])}」）"
                    elif x["result"] == "同じ":
                        how = f"もともと同じ値「{_say(x['before'])}」があるので変えていない"
                    else:
                        how = f"別の値「{_say(x['before'])}」があり、1 つしか書けない形なので変えていない。人が決める"
                    notes.append(f"束ねた行「{name}」の{_label(k)}「{_say(v)}」{'を' if x['result'] == '足した' else 'は'}、"
                                 f"分けた行「{x['row']}」（{who}）に{how}")
                    record.append({"from": name, "row": x["row"], "field": k, "value": v, "before": x["before"], "after": x["after"],
                                   "human": x["human"], "result": x["result"]})
                for t2 in [t2 for t2 in ts if t2 not in {x["phase"] for x in rows}]:
                    notes.append(f"束ねた行「{name}」の{_label(k)}「{_say(v)}」は、分けた行「{t2}」に写していない。人が決める")
                    record.append({"from": name, "row": t2, "field": k, "value": v, "before": None, "after": None,
                                   "human": None, "result": "写していない"})
                continue
            elif len(ts) == 1:
                how = f"行き先の「{ts[0]}」へ移した"
            elif news:
                how = (f"分けた行のうち新しく作った {'・'.join(news)} の注記に{'写した' if k == 'note' else '残した（写していない）'}"
                       + ("" if len(news) == len(ts) else f"。人の行（{'・'.join(t for t in ts if t not in made)}）は書き換えない")
                       + "。どこに置くか人が決める")
            else:
                how = "分けた先が全部人の行なので、どこにも写していない（人の行は書き換えない）。どこに置くか人が決める"
            notes.append(f"束ねた行「{name}」の{_label(k)}「{_say(v)}」は、{how}。移す先の候補: {'・'.join(ts)}")
            record.append({"row": name, "field": k, "value": v, "candidates": list(ts),
                           "kept": list(ts) if (k in LINKS or len(ts) == 1) else news})


def _say(v) -> str:
    return "・".join(s(x) for x in v) if isinstance(v, list) else s(v)


def _new_of(old: str, expand: dict, renumber: dict) -> list[str]:
    return list(expand.get(old) or ([renumber[old]] if old in renumber else []))


def _fit_dates(items: list, moved: list[int], new_rows: list[dict], plan: dict, dissolved: dict, notes: list[str]) -> None:
    """分けたフェーズに入った WBS の行の日付: 道具が仮に置いた行はフェーズの期間に収め、人の書いた行は動かさずに外れを知らせる。"""
    win = {s(r["wbs"]): (_date(r.get("start")), _date(r.get("end")), s(r.get("task"))) for r in new_rows if "." not in s(r["wbs"])}
    for i in moved:
        x = items[i]
        a, b = _date(x.get("start")), _date(x.get("end"))
        w0, w1, name = win.get(s(x.get("phase")), (None, None, ""))
        if not (a and b and w0 and w1) or (w0 <= a and b <= w1):
            continue
        import wbs_deps
        if s(x.get("from")) in TOOL_FROM and (wbs_deps.has_actual(x) or wbs_deps.has_step_dates(x)):
            # 実績か工程ごとの日付のある行は、道具の行でも予定を動かさない（wbs_deps の fixed と同じ見分け。rev104 #117 指摘 1）
            notes.append(f"WBS の行「{s(x.get('key'))} {s(x.get('task'))} / {s(x.get('deliverable'))}」は実績か工程ごとの日付があるので、"
                         f"予定（{_iso(a, '')}〜{_iso(b, '')}）を動かさない。入ったフェーズ「{name}」の期間（{_iso(w0, '')}〜{_iso(w1, '')}）の外（人が直す）")
        elif s(x.get("from")) in TOOL_FROM:
            na = min(max(a, w0), w1)
            nb = max(min(b, w1), w0)
            x["start"], x["end"] = _iso(min(na, nb), x["start"]), _iso(nb, x["end"])
        else:
            notes.append(f"人の書いた WBS の行「{s(x.get('task'))} / {s(x.get('deliverable'))}」の日付（{_iso(a, '')}〜{_iso(b, '')}）が、"
                         f"入ったフェーズ「{name}」の期間（{_iso(w0, '')}〜{_iso(w1, '')}）の外。人の日付なので動かさない（人が直す）")
    # 人の書いた大日程の下の行も、上げた行（人の日付）の外なら知らせる
    for r in new_rows:
        no = s(r["wbs"])
        if "." not in no:
            continue
        top = win.get(no.split(".")[0])
        a, b = _date(r.get("start")), _date(r.get("end"))
        if top and top[0] and top[1] and a and b and (a < top[0] or b > top[1]):
            notes.append(f"大日程の行「{no} {s(r.get('task'))}」の日付（{_iso(a, '')}〜{_iso(b, '')}）が、フェーズ「{top[2]}」の期間"
                         f"（{_iso(top[0], '')}〜{_iso(top[1], '')}）の外。人の日付どうしなので直さない（人が直す）")


def _deliverables(plan: dict, phases: list[dict], expand: dict, renumber: dict, new_rows: list[dict], new_ms, catalog, notes) -> list | None:
    """plan.yaml の deliverables の wbs を付け替える（rev104 指摘 3: 大日程の Excel の「主なアウトプット」が番号だけで引く）。
    束ねた行を指していた成果物は、名前 → 目録の文書の工程 → ゲートの順で分けた先を決める。決まらなければ最初の先に置いて知らせる。"""
    dl = plan.get("deliverables")
    if not isinstance(dl, list):
        return None
    name_of = {s(r["wbs"]): s(r.get("task")) for r in new_rows}
    out = []
    for d in dl:
        if not (isinstance(d, dict) and s(d.get("wbs"))):
            out.append(d)
            continue
        old = s(d["wbs"])
        news = _new_of(old, expand, renumber)
        if not news:
            out.append(d)
            continue
        pick = news[0] if len(news) == 1 else None
        if pick is None:
            ts = [name_of.get(n, "") for n in news]
            what = s(d.get("what"))
            m = match(what, phases, within=ts)
            if len(m) == 1:
                pick = news[ts.index(m[0])]
            if pick is None and catalog:
                c = {ph for nm, ph in catalog if nm and nm in what and ph in ts}
                if len(c) == 1:
                    pick = news[ts.index(c.pop())]
                    notes.append(f"成果物「{what}」は目録の文書の工程で {name_of[pick]}（{pick}）に置いた")
            if pick is None and s(d.get("gate")):
                g = s(d["gate"])
                hit = [n for n in news if any(s(r.get("gate")).startswith(g) and (s(r["wbs"]) == n or s(r["wbs"]).startswith(n + "."))
                                              for r in new_rows)]
                if len(hit) == 1:
                    pick = hit[0]
                    notes.append(f"成果物「{what}」はゲート {g} のあるフェーズ {name_of[pick]}（{pick}）に置いた。違えば plan.yaml の deliverables の wbs を直す")
            if pick is None:
                pick = news[0]
                notes.append(f"成果物「{what}」（{old}）の行き先が {'・'.join(ts)} のどれか決まらない。{name_of[pick]}（{pick}）に置いた。"
                             f"違えば plan.yaml の deliverables の wbs を直す")
        out.append({**d, "wbs": pick})
    return out


def _record_notes(plan: dict, decisions, expand: dict, renumber: dict, new_rows: list[dict], notes: list[str]) -> None:
    """書き換えない番号（決定の記録・会議の期間の文）の読み替えを知らせる。"""
    name_of = {s(r["wbs"]): s(r.get("task")) for r in new_rows}

    def say(old):
        return "・".join(f"{n}（{name_of.get(n, '')}）" for n in _new_of(old, expand, renumber))
    for it in (decisions or {}).get("items") or [] if isinstance(decisions, dict) else []:
        for r in it.get("schedule") or [] if isinstance(it, dict) else []:
            if isinstance(r, dict) and _new_of(s(r.get("wbs")), expand, renumber):
                notes.append(f"決定の記録 {s(it.get('id'))} の日程の wbs {s(r['wbs'])}（{s(r.get('phase'))}）は、切り直しの後は "
                             f"{say(s(r['wbs']))} と読み替える（記録は決めた時の番号のまま書き換えない）")
    for m in plan.get("meetings") or []:
        if not isinstance(m, dict):
            continue
        olds = [x for x in NUM_TOKEN.findall(s(m.get("phase"))) if _new_of(x, expand, renumber)]
        if olds:
            notes.append(f"会議「{s(m.get('name'))}」の期間「{s(m.get('phase'))}」は番号を文で書いている。切り直しの後は "
                         + "、".join(f"{x} → {say(x)}" for x in olds) + " と読み替える（文なので書き換えない。直すなら人が書く）")


def _item_dates(plan: dict, top: Node, ts: list[str], phases: list[dict], key_kind) -> dict[str, list[dict]]:
    """束ねた第 1 階層の行（top）に入る WBS の行のうち、key の工程か名前で入り先が決まるもの → 入り先のフェーズごとの行（日付のあるもの）。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    out: dict[str, list[dict]] = {}
    for x in wbs.get("items") or []:
        if not isinstance(x, dict) or s(x.get("phase")) not in (top.no, top.name):
            continue
        if not (_date(x.get("start")) and _date(x.get("end"))):
            continue
        kind = key_kind(s(x.get("key"))) if s(x.get("key")) else None
        if kind not in ts:
            m = match(" ".join(s(x.get(k)) for k in ("task", "deliverable")), phases, within=ts)
            kind = m[0] if len(m) == 1 else None
        if kind:
            out.setdefault(kind, []).append(x)
    return out


def _new_phase_kinds(plan: dict, old_l1: dict, dissolved: dict, renumber: dict) -> dict | None:
    """wbs.phase_kinds を切り直しに合わせる（独立レビュー F1）。番号の変わった行は新しい番号。分けた行（束ね）は、分けた先の名前で
    工程が引けるので外す。工程の古い名前（結合テスト）は原本の名前（内部結合テスト・外部結合テスト）に。"""
    import wbs_plan as WP
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    given = wbs.get("phase_kinds")
    if not isinstance(given, dict):
        return None
    names = {n.name: no for no, n in old_l1.items()}
    out: dict = {}
    for k, v in given.items():
        no = s(k) if s(k) in old_l1 else names.get(s(k), "")
        if no in dissolved:
            continue
        vals = v if isinstance(v, list) else [v]
        ks = list(dict.fromkeys(y for x in vals for y in ([s(x)] if s(x) in WP.KINDS else WP.kinds_of_name(s(x)))))
        nv = ks if isinstance(v, list) or len(ks) != 1 else ks[0]
        out[renumber.get(s(k), s(k)) if s(k) in old_l1 else s(k)] = nv
    return out


def _singles(tops: list[Node], phases: list[dict]) -> set[str]:
    """第 1 階層で 1 つのフェーズだけに当たる行のフェーズ。"""
    return {m[0] for n in tops for m in [match(n.name, phases)] if len(m) == 1}


def _bundle_of(name: str, phases: list[dict], taken: set[str]) -> list[str]:
    """束ねた第 1 階層の行が分かれる先（ほかの行がもう持つフェーズを除く）。束ねでなければ []。"""
    ts = match(name, phases)
    return [t for t in ts if t not in taken] if len(ts) > 1 else []


def _seq(no: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in no.split("."))


def _flat(plan: dict) -> list[Node]:
    return [n for t in tree(plan.get("schedule") or []) for n in t.walk()]


def _is_test(name: str, phases: list[dict]) -> bool:
    p = next((x for x in phases if x["name"] == name), None)
    return bool(p) and (bool(p.get("test")) or name.endswith("テスト"))


# ---------------------------------------------------------------- 確かめ（spec_check の W12）
def check(plan: dict, phases: list[dict]) -> list[tuple[str, str, str]]:
    """W12（警告）: 大日程の第 1 階層の 1 行が原本の複数のフェーズを束ねている・原本の順でない。"""
    out = []
    last, last_name = -1, ""
    tg = targets(phases)
    tops = tree(plan.get("schedule") or []) if isinstance(plan, dict) else []
    taken = _singles(tops, phases)
    for top in tops:
        ts = _bundle_of(top.name, phases, taken)
        taken |= set(ts)
        if ts:
            out.append(("warn", "W12", f"大日程の第 1 階層の {top.no}「{top.name}」がフェーズの原本の {'・'.join(ts)} を束ねている。"
                                       f"フェーズごとの行に分ける（{CMD} で案を見る。--write で番号を指す所も直す）"))
            continue
        ts = match(top.name, phases)
        if len(ts) == 1:
            i = tg.index(ts[0])
            if i < last:
                out.append(("warn", "W12", f"大日程の第 1 階層の {top.no}「{top.name}」が「{last_name}」より後にあり、フェーズの原本の順でない"))
            else:
                last, last_name = i, top.name
    return out


def check_kinds(root: pathlib.Path, plan: dict) -> list[tuple[str, str, str]]:
    """W12（警告）: 内部結合・外部結合テストのシナリオ（段は原本で決まる。integration-tests は内部結合、external-tests は外部結合）の行を置くフェーズが大日程に無い。
    そのシナリオの WBS の行は作られない（独立レビュー F9: 黙って落ちていた）。"""
    import wbs_plan as WP
    if not isinstance(plan, dict) or not any(isinstance(r, dict) for r in plan.get("schedule") or []):
        return []   # 大日程がまだ無い（置くフェーズを決める前）。大日程を作れば知らせる
    try:
        levels = WP.scenario_levels(pathlib.Path(root))
        src = WP.Source(pathlib.Path(root), WP.load(pathlib.Path(root) / WP.CATALOG) or {}, "design")
        moved = {str(i) for i, _ in src.m.levels()["moved"]}
    except Exception:   # noqa: BLE001  設計の原本が読めなければ確かめない
        return []
    pk = WP.phase_kinds(plan)
    out = []
    for kind in (WP.INNER, WP.OUTER):
        # 外部結合は external-tests.yaml に書いたシナリオだけを数える（前の版の形で外部結合に数えた結合テストは、移し残しの知らせが言う。
        # 文が「external-tests.yaml のシナリオが N 件」と言うので、数えると事実と違う文になる）。WBS の行と追跡の段は変えない
        n = sum(1 for k, v in levels.items() if v == kind and not (kind == WP.OUTER and k in moved))
        if n and kind not in pk:
            why = "外部結合テストの原本（external-tests.yaml）の" if kind == WP.OUTER else "内部結合テストの原本（integration-tests.yaml）の"
            out.append(("warn", "W12", f"{why}シナリオが {n} 件あるが、その行を置くフェーズ（{kind}）が大日程の第 1 階層に無い。"
                                       f"シナリオの WBS の行は作られない。第 1 階層に {kind} を足すか、wbs.phase_kinds で置くフェーズを決める"))
    return out


def check_levels(test_plan, phases: list[dict]) -> list[tuple[str, str, str]]:
    """W12（警告）: 全体テスト計画の段が原本の複数のテストの段を束ねている（「結合テスト」= 内部結合テストと外部結合テスト）。"""
    out = []
    for x in (test_plan or {}).get("levels") or [] if isinstance(test_plan, dict) else []:
        if not isinstance(x, dict):
            continue
        ts = match(s(x.get("name")), phases)
        if len(ts) > 1 and all(_is_test(t, phases) for t in ts):
            out.append(("warn", "W12", f"全体テスト計画の段「{s(x.get('name'))}」がフェーズの原本の {'・'.join(ts)} を束ねている。段を分ける"
                                       f"（内部結合: 作るシステムの中で完結する結合 / 外部結合: システムの外との連携。{CMD} --write で分けた写しを作る）"))
    return out


# ---------------------------------------------------------------- 書き込み（コメントと他の節を崩さない）
TOP_RE = re.compile(r"^([A-Za-z_][\w-]*):")


def _flow(r) -> str:
    return yaml.safe_dump(r, allow_unicode=True, default_flow_style=True, sort_keys=False, width=10 ** 6).strip()


def _flow_list(v) -> str:
    return _flow({"x": list(v)})[4:-1]


def _block(lines: list[str], key: str) -> tuple[int, int] | None:
    tops = [i for i, ln in enumerate(lines) if TOP_RE.match(ln)]
    at = next((i for i in tops if TOP_RE.match(lines[i]).group(1) == key), None)
    if at is None:
        return None
    end = next((i for i in tops if i > at), len(lines))
    while end - 1 > at and (not lines[end - 1].strip() or (lines[end - 1].startswith("#"))):
        end -= 1
    return at, end


def _items(lines: list[str], a: int, b: int, indent: str) -> list[tuple[int, int]]:
    """lines[a:b] の中の並びの項目（indent で始まる「- 」）ごとの (始め, 終わり)。"""
    starts = [i for i in range(a, b) if lines[i].startswith(indent + "- ")]
    out = []
    for j, st in enumerate(starts):
        en = starts[j + 1] if j + 1 < len(starts) else b
        while en - 1 > st and (not lines[en - 1].strip() or lines[en - 1].lstrip().startswith("#")):
            en -= 1
        out.append((st, en))
    return out


def write_plan(path: pathlib.Path, res: Result, plan: dict) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    # schedule: 作り直す（区切りの注記「# ---- N 名前 ----」も新しい番号で）
    blk = _block(lines, "schedule")
    if blk:
        a, b = blk
        kept = [ln for ln in lines[a + 1:b] if ln.strip().startswith("#") and not re.match(r"^\s*# ----", ln)]
        new = ["schedule:"] + [f"  {c.strip()}" for c in kept]
        for r in res.schedule:
            if "." not in s(r["wbs"]):
                new.append(f"  # ---- {r['wbs']} {s(r.get('label') or r.get('task'))} ----")
            new.append(f"  - {_flow(r)}")
        lines[a:b] = new
    # master_schedule の phases
    if res.master_schedule is not None:
        blk = _block(lines, "master_schedule")
        if blk:
            a, b = blk
            ph = next((i for i in range(a + 1, b) if re.match(r"^  phases:\s*$", lines[i])), None)
            if ph is not None:
                stop = next((i for i in range(ph + 1, b) if re.match(r"^  [A-Za-z_]", lines[i])), b)
                spans = _items(lines, ph + 1, stop, "    ")
                if spans:
                    lines[spans[0][0]:spans[-1][1]] = [f"    - {_flow(p)}" for p in res.master_schedule["phases"]]
    # wbs.items: phase・key・after だけを直す
    blk = _block(lines, "wbs")
    old_items = ((plan.get("wbs") or {}).get("items") or []) if isinstance(plan.get("wbs"), dict) else []
    if blk and old_items:
        a, b = blk
        it_at = next((i for i in range(a + 1, b) if re.match(r"^  items:\s*$", lines[i])), None)
        if it_at is not None:
            stop = next((i for i in range(it_at + 1, b) if re.match(r"^  [A-Za-z_]", lines[i])), b)
            indent = next((re.match(r"^(\s*)- ", lines[i]).group(1) for i in range(it_at + 1, stop) if re.match(r"^\s*- ", lines[i])), "    ")
            spans = _items(lines, it_at + 1, stop, indent)
            if len(spans) == len(old_items):
                for (st, en), old, new in zip(spans, old_items, res.items):
                    if not isinstance(old, dict) or old == new:
                        continue
                    text = "\n".join(lines[st:en])
                    for k in ("phase", "key", "start", "end"):   # 日付は道具が仮に置いた行だけ変わる（_fit_dates）
                        if s(old.get(k)) != s(new.get(k)):
                            text = re.sub(rf"(\b{k}:\s*)(['\"]?){re.escape(s(old.get(k)))}\2(?=[,}}\s]|$)",
                                          lambda m, v=s(new.get(k)): f'{m.group(1)}"{v}"', text, count=1)
                    if as_list(old.get("after")) != as_list(new.get("after")):
                        text = re.sub(r"(\bafter:\s*)\[[^\]]*\]", lambda m: m.group(1) + _flow_list(new["after"]), text, count=1)
                    lines[st:en] = text.split("\n")
    # deliverables: 成果物 → フェーズの番号を付け替える（rev104 指摘 3）
    if res.deliverables is not None:
        blk = _block(lines, "deliverables")
        olds = plan.get("deliverables") or []
        if blk:
            a, b = blk
            indent = next((re.match(r"^(\s*)- ", lines[i]).group(1) for i in range(a + 1, b) if re.match(r"^\s*- ", lines[i])), "  ")
            spans = _items(lines, a + 1, b, indent)
            if len(spans) != len(olds):
                raise WriteError(f"{PLAN} の deliverables の行が読めない（人が直す）")
            for (st, en), old, new in zip(reversed(spans), reversed(olds), reversed(res.deliverables)):
                if isinstance(old, dict) and s(old.get("wbs")) != s(new.get("wbs")):
                    text = "\n".join(lines[st:en])
                    text2 = re.sub(rf"(\bwbs:\s*)(['\"]?){re.escape(s(old['wbs']))}\2(?=[,}}\s]|$)",
                                   lambda m, v=s(new["wbs"]): f'{m.group(1)}"{v}"', text, count=1)
                    if text2 == text:
                        raise WriteError(f"{PLAN} の成果物「{s(old.get('what'))}」の wbs を書けない（{s(old['wbs'])} → {s(new['wbs'])} を人が直す）")
                    lines[st:en] = text2.split("\n")
    # wbs.phase_kinds: 番号と工程の名前を直す（1 行の書き方で書き直す）
    if res.phase_kinds is not None:
        blk = _block(lines, "wbs")
        if blk:
            a, b = blk
            at = next((i for i in range(a + 1, b) if re.match(r"^  phase_kinds:", lines[i])), None)
            if at is not None:
                end = next((i for i in range(at + 1, b) if lines[i].strip() and not lines[i].startswith("    ")), b)
                new_line = [f"  phase_kinds: {_flow(res.phase_kinds)}   # tools/wbs_plan.py phases が切り直しに合わせて直した"] if res.phase_kinds else []
                lines[at:end] = new_line
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


LEDGER = "docs/00-project/phases.yaml"
LOCKED = ("承認待ち", "承認済")   # 切り直しで変えないフェーズの状態（承認の記録を書き換えない）


def ledger_plan(root: pathlib.Path, plan: dict, res: Result) -> tuple[list[tuple[str, dict]], list[str]]:
    """フェーズ完了台帳（DOC-P16）を切り直しに合わせる案（独立レビュー F4）。
    ([(台帳の行の ID, 変える項目)], 止める理由)。分けたフェーズの台帳の行が承認待ち・承認済なら止める（承認の記録を書き換えない）。"""
    led = _load(root / LEDGER)
    if not isinstance(led, dict) or res.master_schedule is None:
        return [], []
    old = {s(p.get("id")): p for p in ((plan.get("master_schedule") or {}).get("phases") or []) if isinstance(p, dict)}
    new = {s(p.get("id")): p for p in res.master_schedule.get("phases") or [] if isinstance(p, dict)}
    rows = {s(r.get("id")): r for r in led.get("phases") or [] if isinstance(r, dict)}
    out, stop = [], []
    for pid, p in new.items():
        r, o = rows.get(pid), old.get(pid)
        if r is None or o is None:
            continue
        f = {}
        for k, key in (("name", "name"), ("gate", "gate"), ("plan_start", "start"), ("plan_end", "end")):
            if k in r or k in ("name", "gate"):
                if s(r.get(k)) != s(p.get(key)) and s(o.get(key)) != s(p.get(key)):
                    f[k] = s(p.get(key))
        if not f:
            continue
        if s(r.get("status")) in LOCKED:
            stop.append(f"フェーズ完了台帳の {pid}「{s(r.get('name'))}」は{s(r.get('status'))}なので、切り直しで名前・ゲートを変えない。"
                        f"分けるかは人が決める（分けないなら、大日程のその行を束ねのまま残す）")
        out.append((pid, f))
    return out, stop


def write_ledger(root: pathlib.Path, plan: dict, res: Result, changes: list[tuple[str, dict]]) -> list[str]:
    """台帳の行の名前・ゲート・予定を直し、ゲートが別のフェーズへ移った行の「ゲートの記録」の条件を対象外にし、新しいフェーズの行を足す。"""
    from intake import set_fields
    import phase_close
    path = root / LEDGER
    text = path.read_text(encoding="utf-8")
    led = yaml.safe_load(text) or {}
    moved = {s(p.get("gate")): s(p.get("id")) for p in res.master_schedule.get("phases") or [] if isinstance(p, dict) and s(p.get("gate"))}
    done = []
    for pid, f in changes:
        text = _set(text, "phases", pid, f, set_fields)
        done.append(pid)
        if "gate" in f and not f["gate"]:
            old_gate = s(next((r.get("gate") for r in led.get("phases") or [] if isinstance(r, dict) and s(r.get("id")) == pid), ""))
            for c in led.get("conditions") or []:
                if isinstance(c, dict) and s(c.get("phase")) == pid and s(c.get("check")) == "ゲートの記録":
                    text = _set(text, "conditions", s(c.get("id")), {"result": "対象外", "evidence":
                                f"フェーズを切り直し、ゲート {old_gate} は {moved.get(old_gate, '別のフェーズ')} へ移った"}, set_fields)
    yaml.safe_load(text)
    path.write_text(text, encoding="utf-8")
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        phase_close.init(root, False)   # 分けて増えたフェーズの行と条件を足す（ある行は変えない）
    return done


def _set(text: str, key: str, row_id: str, fields: dict, set_fields) -> str:
    """set_fields（行ごとの書き方の行）。1 行の書き方（{…}）の行は、その行の中の値を置き換える。"""
    try:
        return set_fields(text, key, row_id, fields)
    except ValueError:
        lines = text.split("\n")
        pat = re.compile(rf"^\s*- \{{.*\bid:\s*['\"]?{re.escape(row_id)}['\"]?[,}}]")
        i = next((j for j, ln in enumerate(lines) if pat.match(ln)), None)
        if i is None:
            raise
        ln = lines[i]
        for k, v in fields.items():
            val = _flow({"x": v})[4:-1]
            if re.search(rf"\b{k}:", ln):
                ln = re.sub(rf"(\b{k}:\s*)(\"[^\"]*\"|'[^']*'|[^,}}]*)", lambda m: m.group(1) + val, ln, count=1)
            else:
                ln = ln.rstrip()[:-1].rstrip() + f", {k}: {val}}}"
        lines[i] = ln
        return "\n".join(lines)


def write_levels(path: pathlib.Path, res: Result, old: dict) -> None:
    """全体テスト計画の levels: 番号を直し、分けた段は元の段の行を写して名前・V 字の相手・番号を変える。"""
    lines = path.read_text(encoding="utf-8").splitlines()
    blk = _block(lines, "levels")
    olds = list(old.get("levels") or [])
    if not blk or not res.test_plan:
        return
    a, b = blk
    spans = _items(lines, a + 1, b, "  ")
    if len(spans) != len(olds):
        raise WriteError(f"{TEST_PLAN} の levels の行が読めない（人が直す）")
    news = res.test_plan["levels"]
    out: list[str] = []
    for i, ((st, en), x) in enumerate(zip(spans, olds)):
        for q in [q for q, src in zip(news, res.level_src) if src == i]:
            seg = lines[st:en]
            if len(seg) == 1 and seg[0].rstrip().endswith("}"):
                out.append(f"  - {_flow(q)}")
                continue
            body = "\n".join(seg)
            for k in ("name", "pairs_with"):
                if isinstance(q, dict) and isinstance(x, dict) and s(q.get(k)) and s(q.get(k)) != s(x.get(k)):
                    body = re.sub(rf"^(\s*(?:- )?{k}:[ \t]*).*$", lambda m, v=s(q[k]): m.group(1) + v, body, count=1, flags=re.M)
            if isinstance(q, dict) and isinstance(x, dict) and as_list(q.get("wbs")) != as_list(x.get("wbs")):
                body = re.sub(r"^(\s*(?:- )?wbs:[ \t]*).*$", lambda m: m.group(1) + _flow_list(q["wbs"]), body, count=1, flags=re.M)
            out += body.split("\n")
    lines[spans[0][0]:spans[-1][1]] = out
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


def write_estimate(path: pathlib.Path, res: Result, old: dict) -> None:
    from intake import set_fields
    text = path.read_text(encoding="utf-8")
    for x, y in zip(old.get("items") or [], (res.estimate or {}).get("items") or []):
        if isinstance(x, dict) and s(x.get("wbs")) != s(y.get("wbs")) and s(x.get("id")):
            try:   # 1 行の書き方（{id: …}）も、行ごとの書き方も
                text = _set(text, "items", s(x["id"]), {"wbs": s(y["wbs"])}, set_fields)
            except (ValueError, KeyError, AttributeError) as e:
                raise WriteError(f"見積の {s(x['id'])} の wbs を書けない（{s(x['wbs'])} → {s(y['wbs'])} を人が直す）") from e
    lines = text.split("\n")
    old_t = ((old.get("work_days") or {}).get("types") or []) if isinstance(old.get("work_days"), dict) else []
    new_t = (((res.estimate or {}).get("work_days") or {}).get("types") or [])
    for x, y in zip(old_t, new_t):
        if isinstance(x, dict) and as_list(x.get("wbs")) != as_list(y.get("wbs")):
            lines = _set_type_wbs(lines, s(x.get("key")), as_list(y["wbs"]))
    for x, y in zip(old.get("contracts") or [], (res.estimate or {}).get("contracts") or []):
        if not (isinstance(x, dict) and as_list(x.get("phases")) != as_list(y.get("phases"))):
            continue
        at = next((i for i, ln in enumerate(lines) if re.search(rf"\bname:\s*['\"]?{re.escape(s(x.get('name')))}", ln)), None)
        done = False
        for j in range(at, len(lines)) if at is not None else []:
            if j > at and re.match(r"^\s*- ", lines[j]):
                break
            if re.search(r"\bphases:\s*\[", lines[j]):
                lines[j] = re.sub(r"(\bphases:\s*)\[[^\]]*\]", lambda m: m.group(1) + _flow_list(y["phases"]), lines[j], count=1)
                done = True
                break
        if not done:
            raise WriteError(f"見積の契約「{s(x.get('name'))}」の phases を書けない（{_flow_list(y['phases'])} を人が書く）")
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


def _set_type_wbs(lines: list[str], key: str, wbs: list) -> list[str]:
    """見積の work_days.types の key の行の wbs を、1 行の並び（[…]）に書き直す。行ごとの書き方も 1 行の書き方も。"""
    blk = _block(lines, "work_days")
    if not blk:
        raise WriteError(f"見積の work_days が読めない（作業 {key} の wbs を人が直す）")
    a, b = blk
    pat = re.compile(rf"^(\s*)- (?:\{{.*\b)?key:\s*['\"]?{re.escape(key)}['\"]?\s*[,}}#]?")
    at = next((i for i in range(a + 1, b) if pat.match(lines[i])), None)
    if at is None:
        raise WriteError(f"見積の作業 {key} が見つからない（wbs を人が直す）")
    if lines[at].rstrip().endswith("}") or "{" in lines[at]:
        new = re.sub(r"(\bwbs:\s*)\[[^\]]*\]", lambda m: m.group(1) + _flow_list(wbs), lines[at], count=1)
        if new == lines[at]:
            raise WriteError(f"見積の作業 {key} の wbs を書けない（人が直す）")
        return lines[:at] + [new] + lines[at + 1:]
    ind = len(pat.match(lines[at]).group(1))
    end = next((i for i in range(at + 1, b) if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= ind), b)
    w = next((i for i in range(at + 1, end) if re.match(r"^\s*wbs:", lines[i])), None)
    if w is None:
        raise WriteError(f"見積の作業 {key} の wbs を書けない（人が直す）")
    wi = len(lines[w]) - len(lines[w].lstrip())
    stop = w + 1
    while stop < end and lines[stop].strip().startswith("- ") and len(lines[stop]) - len(lines[stop].lstrip()) >= wi:
        stop += 1
    return lines[:w] + [" " * wi + "wbs: " + _flow_list(wbs)] + lines[stop:]


class WriteError(Exception):
    """書けない所がある（書き込みを全部やめる）。"""


def _load(p: pathlib.Path):
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    except yaml.YAMLError:
        return None


DOTTED = re.compile(r"(?<![\d.])\d+\.\d+(?:\.\d+)*(?![\d.])")   # 文の中の「数字.数字」（WBS の番号の候補）
NUM = re.compile(r"^\d+(?:\.\d+)*$")
TEXT_SKIP = {"meetings/phase"}   # _record_notes が別に知らせる
WBS_TEXT = re.compile(r"WBS\s*(\d+(?:\.\d+)*(?:\s*[〜~・、,]\s*\d+(?:\.\d+)*)*)")


def stale_texts(root: pathlib.Path, res: Result) -> list[str]:
    """書き換えない文の中で、切り直しで古くなる所の場所（rev104 2 回目 K4・K6）。
    - 原本の YAML の文の「WBS 2〜9」「WBS 8.2」の番号（番号が変わる・束ねの行を指す）
    - 全体テスト計画の段の一覧（levels）の外で、分けた段の古い名前を使う所（環境・テストのデータ・自動化・品質の目標・成果物）"""
    out: list[str] = []
    olds = set(res.renumber) | set(res.expand)
    news = {o: _new_of(o, res.expand, res.renumber) for o in olds}

    def walk(x, path, hits, test):
        if isinstance(x, dict):
            for k, v in x.items():
                if not (test and not path and k == "levels"):
                    walk(v, path + (str(k),), hits, test)
        elif isinstance(x, list):
            for v in x:
                walk(v, path, hits, test)
        elif isinstance(x, str):
            hits.append(("/".join(path), x))
    for p in sorted((root / "docs").rglob("*.yaml")):
        rel = str(p.relative_to(root))
        doc = _load(p)
        if doc is None:
            continue
        hits: list[tuple[str, str]] = []
        walk(doc, (), hits, rel == TEST_PLAN)
        for path, text in hits:
            wbs_spans = []
            for m in WBS_TEXT.finditer(text):
                wbs_spans.append(m.span())
                nums = re.findall(r"\d+(?:\.\d+)*", m.group(1))
                if any(n in olds for n in nums):
                    out.append(f"{rel} の {path} の文「{m.group(0)}」の番号は切り直しで変わる（文なので書き換えない。人が直す）")
            if NUM.fullmatch(text.strip()) or path in TEXT_SKIP:
                continue   # 番号そのものの値（REFS が付け替える）と、別に知らせる所
            for m in DOTTED.finditer(text):
                tok = m.group(0)
                if tok not in olds or any(a <= m.start() < b for a, b in wbs_spans):
                    continue
                head, tail = text[max(0, m.start() - 4):m.start()], text[m.end():m.end() + 2]
                if re.search(r"(§|RFP)\s*$", head) or re.match(r"\s*(倍|[:：]\d)", tail):
                    continue   # 章の番号・RFP の項番・倍率・比（4.5:1）は WBS の番号でない
                out.append(f"{rel} の {path} の文の「{tok}」は、切り直しで番号が変わる候補（{tok} → {'・'.join(news.get(tok, []))}）。"
                           f"文なので書き換えない。WBS の番号なら人が直す")
            if rel == TEST_PLAN:
                for old_name in res.split_level_names:
                    if text == old_name:   # 段の名前を値に持つ所（used_by・level など）
                        out.append(f"{rel} の {path} が分けた段の古い名前「{old_name}」を使う（段は {'・'.join(res.split_level_names[old_name])} に分けた。人が書き分ける）")
    return list(dict.fromkeys(out))


def _catalog_phases(root: pathlib.Path) -> list[tuple[str, str]]:
    """目録の文書の [(名前, WBS で置く工程)]（成果物の行き先を決める。wbs_phase の無い文書は数えない）。"""
    cat = _load(root / CATALOG) or _load(ROOT / CATALOG)
    docs = cat.get("documents") if isinstance(cat, dict) else None
    return [(s(d.get("name")), s(d.get("wbs_phase"))) for d in docs or [] if isinstance(d, dict) and s(d.get("wbs_phase"))]


def scenario_kind(root: pathlib.Path):
    """WBS の行の key → 工程。結合テストの行（it: など）は、シナリオの段（wbs_plan と同じ引き方）で内部結合か外部結合か。"""
    import wbs_plan as WP
    levels = WP.scenario_levels(root)

    def f(key: str):
        k = _kind_of_key(key)
        parts = key.split(":")
        if k in (WP.INNER, WP.OUTER) and len(parts) > 1 and parts[1] in levels:
            return levels[parts[1]]
        return k
    return f


# ---------------------------------------------------------------- 見積の作業の工程（独立レビュー F6）
TYPE_KEYS = {"key", "name", "phase", "size", "per_unit", "role", "roles"}


def _same_units(a, b) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(round(float(a[k] or 0), 1) == round(float(b[k] or 0), 1) for k in a)
    try:
        return round(float(a), 1) == round(float(b), 1)
    except (TypeError, ValueError):
        return False


def split_types(estimate: dict | None, defaults: dict, phases: list[dict]) -> tuple[dict[str, list[dict]], list[str]]:
    """見積の作業の種類（work_days.types）のうち、束ねた工程の名前（設計・テスト）を持つ行を、既定の分けた作業（split_from）に置き換える案。
    置き換えるのは前の版の既定のまま（規模の単位・役割・L6 ごとの日数が、分けた作業の和と同じ）の行だけ。人が直した行は分けずに知らせる。
    返り値: (前の key → 置き換える行の並び, 知らせる文)"""
    if not isinstance(estimate, dict) or not isinstance(estimate.get("work_days"), dict):
        return {}, []
    parts: dict[str, list[dict]] = {}
    for d in (defaults.get("work_days") or {}).get("types") or []:
        if isinstance(d, dict) and s(d.get("split_from")):
            parts.setdefault(s(d["split_from"]), []).append(d)
    out, notes = {}, []
    for t in estimate["work_days"].get("types") or []:
        if not isinstance(t, dict) or len(match(s(t.get("phase")), phases)) < 2:
            continue
        key, ps = s(t.get("key")), parts.get(s(t.get("key")), [])
        whole = {}
        for d in ps:
            pu = d.get("per_unit")
            if isinstance(pu, dict):
                for k, v in pu.items():
                    whole[k] = round(whole.get(k, 0.0) + float(v or 0), 1)
            else:
                whole = round(float(whole or 0) + float(pu or 0), 1)
        same = bool(ps) and set(t) <= TYPE_KEYS and all(s(t.get(k)) == s(ps[0].get(k)) for k in ("size",)) \
            and t.get("role") == ps[0].get("role") and t.get("roles") == ps[0].get("roles") and _same_units(t.get("per_unit"), whole)
        if same:
            out[key] = [{k: v for k, v in d.items()} for d in ps]
        else:
            notes.append(f"見積の作業 {key} は束ねた工程（{s(t.get('phase'))}）のまま。前の版の既定から人が変えた作業なので分けない"
                         f"（{'・'.join(targets([p for p in phases if p['name'] in match(s(t.get('phase')), phases)]))} に分けて phase を人が書く）")
    return out, notes


def write_types(path: pathlib.Path, plan: dict[str, list[dict]]) -> list[str]:
    """見積の原本の作業の行（1 行の flow）を、分けた作業の行に置き換える。書けなかった key を返す。"""
    lines = path.read_text(encoding="utf-8").splitlines()
    # work_days の節（次の一番上の項目まで）の中だけを探す。calculated.by_type などにも同じ key の 1 行がある
    top = re.compile(r"^[A-Za-z_][\w-]*:")
    lo = next((i for i, ln in enumerate(lines) if ln.startswith("work_days:")), len(lines))
    hi = next((i for i in range(lo + 1, len(lines)) if top.match(lines[i])), len(lines))
    left = []
    for key, rows in plan.items():
        pat = re.compile(rf"^(\s*)- \{{key:\s*['\"]?{re.escape(key)}['\"]?,")
        at = next((i for i in range(lo, hi) if pat.match(lines[i]) and lines[i].rstrip().endswith("}")), None)
        if at is None:
            left.append(key)
            continue
        ind = pat.match(lines[at]).group(1)
        lines[at:at + 1] = [f"{ind}- " + yaml.safe_dump(r, allow_unicode=True, default_flow_style=True, sort_keys=False, width=10**6).strip() for r in rows]
        hi += len(rows) - 1
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    return left


def run(root: pathlib.Path, write: bool, phases: list[dict] | None = None, assign: dict[str, str] | None = None) -> int:
    phases = phases if phases is not None else load_phases(root)
    plan = _load(root / PLAN)
    if not isinstance(plan, dict):
        print(f"wbs_plan phases: PJ 計画の原本が無い（{PLAN}）", file=sys.stderr)
        return 1
    tp, est = _load(root / TEST_PLAN), _load(root / ESTIMATE)
    try:
        kk = scenario_kind(root)
    except Exception:   # noqa: BLE001  設計の原本が読めなければ key の頭で決める
        kk = None
    res = split(plan, phases, tp if isinstance(tp, dict) else None, est if isinstance(est, dict) else None, assign, kk,
                decisions=_load(root / DECISIONS), catalog=_catalog_phases(root))
    import estimate as E
    types, type_notes = split_types(est if isinstance(est, dict) else None, E.defaults(root), phases)
    print(f"wbs_plan phases: フェーズの原本 = {'・'.join(targets(phases))}")
    for n in type_notes:
        print(f"  確かめる: {n}")
    if not res.changed and not types:
        print("  束ねた第 1 階層は無い（直すものは無い）")
        return 0
    for k, rows in types.items():
        print(f"  見積の作業を分ける: {k} → {'・'.join(s(r.get('key')) for r in rows)}（日数の和は同じ）")
    for name, ts in res.split_of.items():
        print(f"  分ける: 「{name}」→ {'・'.join(ts)}")
    print("  第 1 階層: " + "・".join(f"{r['wbs']} {s(r.get('label') or r.get('task'))}" for r in res.schedule if "." not in s(r["wbs"])))
    print("  番号の対応: " + "・".join(f"{k}→{v}" for k, v in list(res.renumber.items())[:40]) + (" …" if len(res.renumber) > 40 else ""))
    if res.keys:
        print(f"  key を直す行: {len(res.keys)}（例 " + "・".join(f"{k}→{v}" for k, v in list(res.keys.items())[:5]) + "）")
    for n in res.notes:
        print(f"  確かめる: {n}")
    if res.levels_changed and not res.plan_changed:
        print(f"  全体テスト計画の段を分ける（{TEST_PLAN}）")
    if res.phase_kinds is not None:
        print(f"  wbs.phase_kinds を直す: {_flow(res.phase_kinds)}")
    stale = stale_texts(root, res)
    for n in stale:
        print(f"  確かめる: {n}")
    led_changes, stop = ledger_plan(root, plan, res)
    for pid, f in led_changes:
        print(f"  フェーズ完了台帳の {pid} を直す: " + "・".join(f"{k} 「{v}」" for k, v in f.items()))
    for m in stop:
        print(f"  止める: {m}", file=sys.stderr)
    if not write:
        print(f"  --write で {PLAN}・{TEST_PLAN}・{ESTIMATE}・{LEDGER} に書く")
        return 1 if stop else 0
    if stop:
        print("wbs_plan phases: 承認したフェーズの台帳を変えることになるので書かない", file=sys.stderr)
        return 1
    done = _write_all(root, plan, tp, est, res, types, led_changes, phases, res.notes + type_notes + stale, _mark_parted(root, res))
    if not done:
        wbs_uid.keep(root)
    return done


FILES = (PLAN, TEST_PLAN, ESTIMATE, LEDGER)   # 切り直しが書くファイル


RUNS_DIR = "docs/00-project/runs"   # 実行の記録（文書の元ではない。render は読まない）


def _record(root: pathlib.Path, res: Result, notices: list[str]) -> tuple[str, bytes]:
    """切り直しの記録（画面を閉じても後から読めるように。統括の決め 2026-12-25）: 分けた行・番号の対応・束ねた行に人が書いていた値・知らせ。"""
    now = dt.datetime.now().astimezone()
    run_id = now.strftime("%Y%m%d-%H%M%S") + "-phase-cutover"
    rel = f"{RUNS_DIR}/{run_id}.yaml"
    body = {"run_id": run_id, "started": now.isoformat(timespec="seconds"), "split": {k: list(v) for k, v in res.split_of.items()},
            "renumber": dict(res.renumber), "bundle_values": res.record, "notices": list(dict.fromkeys(notices))}
    head = ("# フェーズの切り直し（tools/wbs_plan.py phases --write）の記録。束ねた行に人が書いていた値と、その行き先の候補を残す。\n"
            "# 道具が書く。人は bundle_values を見て、値を置く行を plan.yaml に書く\n")
    return rel, (head + yaml.safe_dump(body, allow_unicode=True, sort_keys=False, width=1000)).encode("utf-8")


def _mark_parted(root: pathlib.Path, res: Result) -> dict[str, bytes]:
    """計画の見直しを始めた案件なら、分けたフェーズに新しい印を振る。承認した計画があれば、無くなったフェーズの行き先を見直しの記録に書く: {記録のパス: 新しい中身}（書く物が無ければ空）。"""
    if not res.parted or not wbs_uid.started(root):
        return {}
    import plan_review as PV
    made, rows = iter(wbs_uid.draw(root, "p", sum(len(new) for _, new in res.parted))), []
    for old, new in res.parted:
        for q in new:
            q["uid"] = next(made)
        if s(old.get("uid")) not in ("", wbs_uid.NEW_PHASE) and wbs_uid.settled(root):
            rows.append({"version": PV.baseline(root)["version"], "uid": s(old["uid"]), "name": s(old.get("name")), "to": [q["uid"] for q in new], "why": ""})
            print(f"  無くなったフェーズの行き先を {PV.FILE} の {PV.PHASES_TO} に書く: {s(old.get('name'))} → {'・'.join(s(q['name']) for q in new)}（違えば直す）")
    if not rows:
        return {}
    text = (root / PV.FILE).read_text(encoding="utf-8")
    gone = {r["uid"] for r in rows}
    kept = [r for r in PV._rows(PV._load(root / PV.FILE), PV.PHASES_TO) if s(r.get("uid")) not in gone or PV._said(r, "to") and r.get("version") != rows[0]["version"]]   # 空のまま待っていた行は置き換える
    return {PV.FILE: PV.put_rows(text, PV.PHASES_TO, [*kept, *rows]).encode("utf-8")}


def _write_all(root, plan, tp, est, res, types, led_changes, phases, notices=(), extra=None) -> int:
    """全部のファイルの新しい中身を先に作り（写しの場所で書く）、読み直して確かめてから、まとめて置き換える（rev104 指摘 2）。
    どこかで失敗したら、置き換え済みのファイルも元に戻して 1 で終わる（半端なまま残さない。もう 1 回回せば正しく終わる）。"""
    import tempfile
    orig = {rel: (root / rel).read_bytes() for rel in FILES if (root / rel).exists()}
    with tempfile.TemporaryDirectory(prefix="wbs-phases-") as tmp:
        stage = pathlib.Path(tmp)
        try:
            for rel, data in orig.items():
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                (stage / rel).write_bytes(data)
            if res.plan_changed:
                write_plan(stage / PLAN, res, plan)
            if isinstance(tp, dict) and res.test_plan and (res.levels_changed or res.plan_changed):
                write_levels(stage / TEST_PLAN, res, tp)
            if isinstance(est, dict) and res.estimate and res.plan_changed:
                write_estimate(stage / ESTIMATE, res, est)
            if types:
                bad = write_types(stage / ESTIMATE, types)
                if bad:
                    raise WriteError(f"見積の作業 {'・'.join(bad)} を書けない（1 行の形でない。分けた作業を人が書く）")
            if (LEDGER in orig) and res.plan_changed:
                write_ledger(stage, plan, res, led_changes)
            _verify(stage, plan, res, types, phases)
            new = {rel: (stage / rel).read_bytes() for rel in orig if (stage / rel).exists()}
            if res.plan_changed:
                rec, data = _record(root, res, list(notices))
                yaml.safe_load(data.decode("utf-8"))
                new[rec] = data
                if (root / rec).exists():
                    orig.setdefault(rec, (root / rec).read_bytes())
            for rel, data in (extra or {}).items():
                yaml.safe_load(data.decode("utf-8"))
                new[rel], orig[rel] = data, (root / rel).read_bytes()
        except Exception as e:   # noqa: BLE001  どこで落ちても、案件のファイルはまだ触っていない
            print(f"wbs_plan phases: 書かない（{e}）。ファイルは前のまま", file=sys.stderr)
            return 1
    changed = [rel for rel, data in new.items() if data != orig.get(rel)]
    done: list[str] = []
    temps: list[pathlib.Path] = []
    try:
        for rel in changed:   # 同じ場所に新しい中身を置いてから、1 つずつ置き換える
            p = root / rel
            q = p.with_name(p.name + ".wbs-phases.new")
            temps.append(q)
            p.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(new[rel])
        for rel, q in zip(changed, temps):
            os.replace(q, root / rel)
            done.append(rel)
    except BaseException as e:   # noqa: BLE001  中断（Ctrl+C）でも戻してから投げ直す（rev104 #117 指摘 3）
        for rel in done:
            if rel in orig:
                (root / rel).write_bytes(orig[rel])
            elif (root / rel).exists():
                (root / rel).unlink()   # 新しく作った記録
        for q in temps:
            if q.exists():
                q.unlink()
        print(f"wbs_plan phases: 置き換えの途中で{'失敗した' if isinstance(e, Exception) else '止められた'}（{e!r}）。全部を前の中身に戻した",
              file=sys.stderr)
        if not isinstance(e, Exception):
            raise
        return 1
    print("  書いた: " + ("・".join(changed) if changed else "直すところは無かった"))
    return 0


def _human_rows(plan: dict, gone: set[str]) -> dict:
    out = {}
    for r in plan.get("schedule") or []:
        if isinstance(r, dict) and s(r.get("task")) not in gone:
            out[("schedule", s(r.get("task")))] = {k: r.get(k) for k in ("start", "end", "task", "days", "owner", "by") if k in r}
    for x in (plan.get("wbs") or {}).get("items") or [] if isinstance(plan.get("wbs"), dict) else []:
        if isinstance(x, dict) and s(x.get("from")) not in TOOL_FROM:
            out[("item", s(x.get("task")), s(x.get("deliverable")))] = {k: x.get(k) for k in ("start", "end", "task", "days", "owner", "by") if k in x}
    return out


def _verify(stage: pathlib.Path, plan: dict, res: Result, types, phases) -> None:
    """書いた写しを読み直して確かめる: 読める・番号と行の数が案のとおり・人の行が変わらない・もう 1 回切り直しても変わらない。"""
    after = _load(stage / PLAN)
    if not isinstance(after, dict):
        raise WriteError(f"{PLAN} を書いた後に読めない")
    for rel in FILES:
        if (stage / rel).exists() and _load(stage / rel) is None and (stage / rel).read_text(encoding="utf-8").strip():
            raise WriteError(f"{rel} を書いた後に読めない")
    if res.plan_changed:
        if [s(r.get("wbs")) for r in after.get("schedule") or []] != [s(r["wbs"]) for r in res.schedule]:
            raise WriteError(f"{PLAN} の schedule の番号が案と違う")
        got = [s(x.get("phase")) for x in ((after.get("wbs") or {}).get("items") or []) if isinstance(x, dict)]
        if got != [s(x.get("phase")) for x in res.items if isinstance(x, dict)]:
            raise WriteError(f"{PLAN} の wbs.items の phase が案と違う")
        if res.deliverables is not None and [s(d.get("wbs")) for d in after.get("deliverables") or [] if isinstance(d, dict)] \
                != [s(d.get("wbs")) for d in res.deliverables if isinstance(d, dict)]:
            raise WriteError(f"{PLAN} の deliverables の wbs が案と違う")
    est = _load(stage / ESTIMATE)
    if isinstance(est, dict) and res.estimate and res.plan_changed:
        if [s(x.get("wbs")) for x in est.get("items") or [] if isinstance(x, dict)] \
                != [s(x.get("wbs")) for x in res.estimate.get("items") or [] if isinstance(x, dict)]:
            raise WriteError(f"{ESTIMATE} の items の wbs が案と違う")
    gone = set(res.split_of) | {s(r.get("task")) for r in plan.get("schedule") or [] if isinstance(r, dict) and s(r.get("wbs")) in res.expand}
    old_h, new_h = _human_rows(plan, gone), _human_rows(after, gone)
    diff = [k for k in old_h if old_h[k] != new_h.get(k)]
    if diff:
        raise WriteError(f"人の書いた行が変わる: {diff[:3]}")
    tp2 = _load(stage / TEST_PLAN)
    again = split(after, phases, tp2 if isinstance(tp2, dict) else None, est if isinstance(est, dict) else None)
    if again.changed:
        raise WriteError("書いた後にもう 1 回切り直すと、まだ変わる所がある")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--write", "--apply", action="store_true")
    ap.add_argument("--assign", action="append", default=[], help="束ねた行の下の行の入り先（番号=フェーズの名前）")
    a = ap.parse_args(argv)
    assign = dict(x.split("=", 1) for x in a.assign if "=" in x)
    return run(pathlib.Path(a.root), a.write, assign=assign)


if __name__ == "__main__":
    sys.exit(main())
