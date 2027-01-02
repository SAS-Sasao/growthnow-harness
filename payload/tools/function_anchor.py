#!/usr/bin/env python3
"""function_anchor — 機能要件（守る原則つき）。機能ごとに、誰が・いつ・何のために行う作業かを原本から引き、守る原則と並べる。

設計と実装で迷ったら、ここへ戻って決める（決まりは .claude/rules/spec-anchor.md）。業務ごとの基本設計書（DOC-D03）の「機能要件」の
シート（tools/anchor_sheet.py）と、実装の担当が読む出力（show）は、同じ引き方（Anchor.row）から作る。

範囲は project.yaml の project.anchor_businesses に業務の名前で書く。書いていない案件では、シートも検査も何も変わらない。

  uv run python tools/function_anchor.py show FN-001                     # 最新の凍結の版（spec/vN）の機能要件を出す。無ければ作業ツリー
  uv run python tools/function_anchor.py show --feature sales/order      # その feature のタグ（@FN-NNN）の機能を全部
  uv run python tools/function_anchor.py show FN-001 --ref 作業ツリー
  uv run python tools/function_anchor.py diff --feature sales/order      # 凍結の後に変わったもの（FA4。知らせるだけで、終了コードは 0）

引く元（同じ値を 2 か所に書かない）
  支える作業・誰が・いつ … 業務フローの手順（fn・actor・前の手順・分かれる条件）と、主の業務要件の量（volume.when）。
                           手順に出てこない機能は、機能要件の when（いつ）と roles（使う人）
  何のために             … 主の業務要件の purpose と kpi。主は main_br、無ければ手順が指す業務要件（1 つに決まるとき）、br が 1 つならそれ
  守る原則               … 機能要件の principles（番号・文・根拠）。確かめ方は機能一覧の principle_checks（シナリオの名前か UT）
  いつから・由来         … 追加開発で変えた・足した原則だけ、根拠の下に「第 3 版から（CR-001 で変更）」と出す（変更のファイルと台帳の反映した版から）
  根拠の呼び方           … 指す問合せ・決定の状態から決める。回答の無い決めは「開発側の仮置き（発注元の回答待ち）」

検査（spec_check が呼ぶ。範囲に入れた業務だけ）
  FA1 誰が・いつ・何のためにが、引けず書いてもいない / when・main_br の書き方が違う / 範囲に書いた業務が無い
  FA2 原則が 6 つ以上・番号の重なりと欠け・根拠が無い・書き方が違って読めない / 前の版（最新の spec/vN と origin/main。今の枝との分かれ目で読む）と比べた番号の付け替え・使い回し・黙った削除
      FA2.採用 は、人が選んだ（status: 採用）原則が 1 つも無い機能を、凍結の検査（--release spec）で知らせる（止めない）
  FA3 確かめ方の無い原則・実在しないシナリオや UT・無い原則を指す行
  FA4 凍結の後に、目的・原則・決まりが変わった・範囲の機能を足した・消した（diff だけが出す。注記と名前の対応表の言い換えは数えない）。
      案と採用の入れ替わり・範囲から外した業務・凍結の版を今の枝に取り込んでいないことは、件数に入れずに 1 行ずつ添える。
      凍結した版の project.yaml に範囲の設定があるときだけ比べる（設定を入れた後の、次の凍結から効く）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import design_books as DB  # noqa: E402
import id_shapes  # noqa: E402
import impact  # noqa: E402
import source_yaml as yaml  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
MOST = 5                                    # 1 機能の原則の数の上限
STATUS = ("案", "採用")                     # 採用 = 人が選んだ。書いていなければ案
ANSWERED = ("回答済", "反映済")             # 問合せの状態（docs/lists.yaml の inquiry_status）のうち、発注元の回答があるもの
PROVISIONAL = "仮置き"                      # 決定の文の頭に付ける語（開発側が置いた決め）
WAITING = "開発側の仮置き（発注元の回答待ち）"
SYSTEM = "システム（自動）"
WORKTREE = "作業ツリー"
UNDECIDED = "（まだ決めていない）"
FR_FILE, FN_FILE = "functional-requirements.yaml", "functions.yaml"
ITEMS = (("work", "支える作業"), ("who", "誰が"), ("when", "いつ"), ("why", "何のために"), ("principles", "守る原則"), ("rules", "決まり"),
         ("exceptions", "例外"))
s, as_list = DB.s, DB.as_list


def _set(v) -> str:
    """決まっている値だけを返す（空と TBD は空にする）。"""
    t = s(v)
    return "" if t.upper().startswith("TBD") else t


def _end(t: str) -> str:
    return t if t.endswith(("。", "。）")) else t + "。"


def scope_of(project) -> list[str]:
    """範囲の業務の名前。設定が無い・空なら空。"""
    v = (project or {}).get("anchor_businesses") if isinstance(project, dict) else None
    return [s(x) for x in v if s(x)] if isinstance(v, list) else []


def _number(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else None


def _dicts(v) -> list[dict]:
    return [x for x in as_list(v) if isinstance(x, dict)]


def _dropped(v, key: str, what: str) -> str:
    """_dicts で捨てる物（並びでない値・辞書でない行）があれば、書き方の誤りの文。無ければ空。"""
    if v in (None, "") or isinstance(v, list) and len(v) == len(_dicts(v)):
        return ""
    bad = [x for x in v if not isinstance(x, dict)][:1] if isinstance(v, list) else [v]
    return f" {key} の書き方が違い、読めない（「{s(bad[0])[:30]}」）。1 行ずつ {what} の組で書く"


def _odd(v) -> str:
    """文か ID で書く欄に、辞書や並びが入っていれば、その中身。無ければ空。"""
    return next((s(x)[:30] or "空" for x in as_list(v) if isinstance(x, (dict, list))), "")


class Anchor:
    """1 つの版の原本から、機能要件を引く。"""

    def __init__(self, m: DB.Model):
        self.m = m
        self.scope = scope_of(m.project)
        self._refs: dict | None = None
        self._steps: dict | None = None
        self._since: dict | None = None

    # -- 範囲
    def in_scope(self, g: dict) -> bool:
        return g["name"] in self.scope

    def functions(self) -> list[str]:
        return [f for g in self.m.businesses() if self.in_scope(g) for f in g["functions"]]

    def all_functions(self) -> set[str]:
        return {f for g in self.m.businesses() for f in g["functions"]}

    # -- 業務フローの手順
    def _flow(self) -> dict[str, list[tuple[dict, dict, str, list]]]:
        """{機能: [(業務, 手順, 業務の区分, 前の手順からの道)]}。道 = [(人かシステムの手順の名前, [分かれる条件])]。"""
        if self._steps is not None:
            return self._steps
        out: dict[str, list] = {}
        for p in self.m.bp.values():
            flow = _dicts(p.get("flow"))
            key = lambda st: s(st.get("id")).rsplit("-", 1)[-1]  # noqa: E731
            by, prev = {key(st): st for st in flow}, {}
            for i, st in enumerate(flow):
                goes = [(s(x), "") for x in as_list(st.get("next"))] + [(s(b.get("to")), s(b.get("when"))) for b in _dicts(st.get("branch"))]
                if not goes and s(st.get("kind")) != "end" and i + 1 < len(flow):   # 行き先を書いていない手順は、並びの次へ進む
                    goes = [(key(flow[i + 1]), "")]
                for to, cond in goes:
                    prev.setdefault(to.rsplit("-", 1)[-1], []).append((key(st), cond))

            def paths(at: str, conds: list, seen: frozenset) -> list:
                got = []
                for k, cond in prev.get(at, []):
                    st = by.get(k)
                    if st is None or k in seen:
                        continue
                    more = ([(self._label(st), cond)] if cond else []) + conds
                    if s(st.get("kind")) == "decision":
                        got += paths(k, more, seen | {k})
                    else:
                        got.append((self._label(st), more))
                return got

            phases = {s(x.get("id")): s(x.get("name")) for x in _dicts(p.get("phases"))}
            now = ""
            for st in flow:
                now = phases.get(s(st.get("phase")), s(st.get("phase"))) or now
                for f in as_list(st.get("fn")):
                    out.setdefault(s(f), []).append((p, st, now, paths(key(st), [], frozenset({key(st)}))))
        self._steps = out
        return out

    @staticmethod
    def _label(st: dict) -> str:
        return s(st.get("label") or st.get("step"))

    @staticmethod
    def _condition(name: str, cond: str) -> str:
        return (f"「{name}」" if name.endswith(("か", "？", "?")) else name) + f"が「{cond}」"

    def _when_of(self, steps: list) -> list[str]:
        out = []
        for _, st, _, ways in steps:
            for name, conds in ways:
                cond = "で、".join(self._condition(*c) for c in conds)
                out.append(f"「{name}」の後" + (f"、{cond}のとき。" if cond else "。"))
            if not ways and s(st.get("kind")) == "start":
                out.append("業務の始まり。")
        return list(dict.fromkeys(out))

    def main_br(self, fid: str) -> str:
        """何のためにを引く業務要件。1 つに決まらなければ空。"""
        fr = self.m.fr.get(fid) or {}
        if s(fr.get("main_br")):
            return s(fr["main_br"])
        refs = {s(st.get("ref")) for _, st, _, _ in self._flow().get(fid, []) if s(st.get("ref"))}
        brs = [s(b) for b in as_list(fr.get("br")) if s(b)]
        return refs.pop() if len(refs) == 1 else brs[0] if len(brs) == 1 else ""

    # -- 根拠
    def _state(self) -> dict[str, dict]:
        """問合せと決定の行 {ID: 行}。"""
        if self._refs is None:
            self._refs = {}
            root = self.m.root
            files = sorted((root / "docs/01-requirements").rglob("inquiries.yaml")) + [root / "docs/00-project/decisions.yaml"] if root else []
            for p in files:
                doc = self.m._yaml(p)
                for x in _dicts(doc.get("items") if isinstance(doc, dict) else None):
                    self._refs[s(x.get("id"))] = x
        return self._refs

    def _basis_kind(self, b: dict) -> str:
        """根拠 1 つの種類: 回答 / 仮置き / 開発側 / 文書。問合せを直に指していなければ、決定の根拠の問合せの状態で見る。"""
        rows = self._state()
        decided = [rows.get(s(i)) or {} for i in as_list(b.get("decided_by"))]
        asked = [s(i) for i in as_list(b.get("inquiry"))] or [s(i) for d in decided for i in as_list(d.get("basis")) if s(i).startswith("INQ-")]
        if any(s(d.get("decision")).startswith(PROVISIONAL) for d in decided) or \
                any(s((rows.get(i) or {}).get("status")) not in ANSWERED for i in asked):
            return "仮置き"
        return "回答" if asked else "開発側" if decided else "文書"

    def basis_text(self, p: dict) -> str:
        by: dict[str, list[str]] = {}
        for b in _dicts(p.get("basis")):
            by.setdefault(self._basis_kind(b), []).append(s(b.get("name")))
        parts = [f"{head}（{'・'.join(by[k])}）" for k, head in (("回答", "発注元の回答"), ("文書", "発注元の文書"), ("開発側", "開発側の決め")) if k in by]
        if "仮置き" in by:
            parts.append(f"{'・'.join(by['仮置き'])}は開発側の仮置き" if parts else WAITING)
        return "。\n".join(parts)

    def _changed(self) -> dict[tuple[str, str], str]:
        """追加開発で変わった・足した原則の「いつから・由来」（tools/change_file.py の since）。変更の記録の無い案件では空。"""
        if self._since is None:
            import change_file   # 向こうが impact を読むので、使うときに読む
            root = self.m.root
            self._since = change_file.since(root) if root and (pathlib.Path(root) / change_file.FOLDER).is_dir() else {}
        return self._since

    # -- 1 機能
    def checks_of(self, fid: str) -> list[dict]:
        return _dicts(next((f for f in self.m.items("functions") if s(f.get("id")) == fid), {}).get("principle_checks"))

    def row(self, fid: str) -> dict:
        m, fr, steps = self.m, self.m.fr.get(fid) or {}, self._flow().get(fid, [])
        br = m.br.get(self.main_br(fid)) or {}
        g = m.business_of(fid)
        work = [f"{self._label(st)}（業務「{s(p.get('name'))}」{'の' + ph if ph else ''}）" for p, st, ph, _ in steps]
        if not steps and g:
            work = [f"業務「{g['name']}」（業務フローの手順には出てこない）"]
        who, seen = [], set()
        base = lambda x: re.sub(r"（[^（）]*）$", "", x)  # noqa: E731
        actors = [s(st.get("actor")) for _, st, _, _ in steps if _set(st.get("actor"))]
        for a in actors + [s(r) for r in as_list(fr.get("roles")) if _set(r)]:
            person = m.pp.by_id.get(a) or next((x for x in m.pp.by_id.values() if s(x.get("role")) == a), None) or \
                next((x for x in m.pp.by_id.values() if base(s(x.get("role"))) == a), None)
            name = m.pp.name(s(person.get("id"))) if person else SYSTEM if re.fullmatch(id_shapes.of("AR"), a) else a   # 名簿に無い名前は、人かもしれないのでそのまま出す
            if name in seen or a in {base(x) for x in seen}:   # 役割に括弧書きが付いていても、同じ人は 1 回だけ
                continue
            seen.add(name)
            place = "・".join(s(x) for x in as_list((person or {}).get("location")) if _set(x))
            who += [name] + ([place] if place else [])
        volume = _set(br["volume"].get("when")) if isinstance(br.get("volume"), dict) else ""
        written = [_end(_set(x)) for x in as_list(fr.get("when")) if _set(x)]
        flow = self._when_of(steps)
        busy = [_end(volume)] if volume else []
        why = [_end(_set(br.get("purpose")))] if _set(br.get("purpose")) else []
        if why:
            why += [f"目標: {re.split('（', s(k.get('name')))[0]}を{s(k.get('target'))}" for k in _dicts(br.get("kpi")) if _set(k.get("target"))]
        checks = {_number(c.get("principle")): c for c in self.checks_of(fid)}
        names = {s(u.get("id")): _set(u.get("name")) for u in m.units}
        rules = []
        for p in _dicts(fr.get("principles")):
            c = checks.get(_number(p.get("number"))) or {}
            tests = [s(x) for x in as_list(c.get("scenarios")) if s(x)] + \
                [" ".join(x for x in (s(u), names.get(s(u))) if x) + "（単体テスト）" for u in as_list(c.get("units")) if s(u)]
            rules.append({"number": _number(p.get("number")), "label": f"原則 {s(p.get('number'))}", "text": s(p.get("text")),
                          "basis": "\n".join(x for x in (self.basis_text(p), self._changed().get((fid, s(p.get("number"))), "")) if x), "tests": tests, "gap": s(c.get("gap")), "units": [s(u) for u in as_list(c.get("units"))],
                          "chosen": s(p.get("status")) == "採用"})
        return {"id": fid, "name": m.name(fid), "work": work, "who": who, "when": flow + busy + written if flow else written + busy,
                "when_known": bool(flow or written), "why": why, "principles": rules,
                "chosen": all(p["chosen"] for p in rules),
                "rules": [s(x) for x in as_list(fr.get("rules")) if s(x)], "exceptions": [s(x) for x in as_list(fr.get("exceptions")) if s(x)]}


def plain_view(rel: str, doc):
    """機能要件のシートのための欄（impact.ADDED_KEYS）を除いた原本。ほかの文書は、これで作って今までの形のままにする。"""
    keys = impact.added_keys(rel)
    if not keys or not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        return doc
    return doc | {"items": [{k: v for k, v in x.items() if k not in keys} if isinstance(x, dict) else x for x in doc["items"]]}


# ---------------------------------------------------------------- 版ごとに読む
def load(root, catalog: dict | None = None) -> Anchor:
    root = pathlib.Path(root)
    p = root / "project.yaml"
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    pr = doc.get("project") if isinstance(doc, dict) else {}
    return Anchor(DB.Model(root, catalog, pr if isinstance(pr, dict) else {}))


def frozen_tag(root) -> str | None:
    """最新の凍結の版のタグ（spec/vN の N がいちばん大きいもの）。"""
    r = impact.git(pathlib.Path(root), "tag", "-l", "spec/v*")
    got = sorted((int(m.group(1)), t) for t in r.stdout.split() if (m := re.fullmatch(r"spec/v(\d+)", t))) if r.returncode == 0 else []
    return got[-1][1] if got else None


def _at(root: pathlib.Path, ref: str, rel: str) -> str:
    r = impact.git(root, "show", f"{ref}:./{rel}")
    return r.stdout if r.returncode == 0 else ""


class Frozen:
    """版 ref の原本を一時の置き場に出して読む（with で使い、終わったら消える）。作業中の変更は見えない。"""

    def __init__(self, root, ref: str):
        self.root, self.ref = pathlib.Path(root), ref

    def __enter__(self) -> Anchor:
        self.tmp = tempfile.TemporaryDirectory(prefix="function-anchor-")
        out = pathlib.Path(self.tmp.name)
        files = impact.snapshot(self.root, self.ref)
        files["project.yaml"] = _at(self.root, self.ref, "project.yaml")
        for rel, body in files.items():
            p = out / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
        return load(out)

    def __exit__(self, *exc) -> None:
        self.tmp.cleanup()


# ---------------------------------------------------------------- 検査（FA1〜FA3）
def _numbers(fr: dict) -> tuple[dict[int, str], set[int]]:
    """(生きている原則 {番号: 文}, 欠番)。"""
    return ({n: s(p.get("text")) for p in _dicts(fr.get("principles")) if (n := _number(p.get("number")))},
            {n for p in _dicts(fr.get("principles_retired")) if (n := _number(p.get("number")))})


def _before(root: pathlib.Path, rel: str) -> list[tuple[str, dict[str, dict]]]:
    """番号を比べる前の版: [(呼び名, {機能: 行})]。最新の凍結の版と origin/main（どちらも無ければ空）。
    どちらも、今の枝との分かれ目（merge-base）で読む。先端で読むと、取り込みの遅れた枝で、後から入った原則が消えたように見える。"""
    out = []
    for ref in (frozen_tag(root), "origin/main"):
        fork = impact.git(root, "merge-base", "HEAD", ref).stdout.strip() or ref if ref else ""   # 浅く取った所では分かれ目が分からないので先端で読む
        text = _at(root, fork, rel) if fork else ""
        try:
            doc = yaml.safe_load(text) if text else None
        except yaml.YAMLError:
            doc = None
        if isinstance(doc, dict):
            out.append((ref, {s(x.get("id")): x for x in _dicts(doc.get("items"))}))
    return out


def _number_changes(fr: dict, old: dict, ref: str) -> dict[str, str]:
    """前の版との番号の食い違い {見分ける鍵: 文}。文だけの直し・並べ替えは出さない。"""
    (now, gone), (was, was_gone) = _numbers(fr), _numbers(old)
    out = {}
    for n in sorted(was_gone & set(now)):
        out[f"reuse{n}"] = f"原則 {n} は {ref} で欠番にした番号で、使い回している。使っていない番号を付ける"
    for n in sorted(was_gone - gone - set(now)):
        out[f"gone{n}"] = f"原則 {n} の欠番の記録が {ref} から消えている。principles_retired に戻す"
    moved = {n: t for n, t in now.items() if t and n not in gone for k, old_t in was.items() if old_t == t and k != n and now.get(k) != t}
    for n, t in sorted(moved.items()):
        out[f"moved{n}"] = f"原則 {n} の番号は、{ref} からの付け替えになっている（「{t[:20]}」）。番号は付けたら変えない。元の番号に戻す"
    for n in sorted(set(was) - set(now) - gone):
        out[f"lost{n}"] = f"原則 {n} が {ref} から黙って消えている。消すなら principles_retired に番号と理由を書いて欠番にする"
    return out


def check(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    raw = repo.project.get("anchor_businesses") if isinstance(repo.project, dict) else None
    if raw in (None, "", []) or not DB.as_list((repo.d(FN_FILE) or {}).get("items")):
        return []
    if not isinstance(raw, list):
        return [("warn", "FA1", "project.yaml", "anchor_businesses（機能要件の範囲）が業務の名前の並びでない（例: [受注]）")]
    a = Anchor(DB.Model(repo.root, repo.catalog, repo.project))
    names = [g["name"] for g in a.m.businesses()]
    out = [("warn", "FA1", "project.yaml", f"anchor_businesses（機能要件の範囲）に書いた業務「{x}」が無い（ある業務: {'・'.join(names)}）")
           for x in a.scope if x not in names]
    fr_at, fn_at = repo.rp(FR_FILE), repo.dp(FN_FILE)
    before = _before(repo.root, fr_at)
    scenarios, units = {f["name"] for f in a.m.features}, {s(u.get("id")) for u in a.m.units}
    for fid in a.functions():
        r, fr = a.row(fid), a.m.fr.get(fid) or {}
        head = f"{fid}（{r['name']}）"
        # FA1
        brs = [s(b) for b in as_list(fr.get("br"))]
        if odd := _odd(fr.get("when")):
            out.append(("warn", "FA1", fr_at, f"{head}の when の書き方が違い、文にならない（「{odd}」）。いつを文で 1 つずつ書く"))
        if isinstance(fr.get("main_br"), (dict, list)):
            out.append(("warn", "FA1", fr_at, f"{head}の main_br の書き方が違う（「{s(fr['main_br'])[:30]}」）。業務要件の ID を 1 つだけ書く"))
        elif s(fr.get("main_br")) and s(fr["main_br"]) not in brs:
            out.append(("warn", "FA1", fr_at, f"{head}の main_br {s(fr['main_br'])} が、その機能の br に無い"))
        lack = [t for ok, t in (
            (r["who"], "誰が（業務フローの手順の actor か、機能要件の roles）"),
            (r["when_known"], "いつ（業務フローの手順に出すか、機能要件の when に書く）"),
            (r["why"], "何のために（" + ("業務要件が 2 つ以上あり、どれが主か決まらない。main_br に書く" if len(brs) > 1 and not a.main_br(fid) else
                                "業務要件の purpose") + "）")) if not ok]
        if lack:
            out.append(("warn", "FA1", fr_at, f"{head}の機能要件に無いもの: {'・'.join(lack)}"))
        # FA2
        ps, retired = _dicts(fr.get("principles")), _dicts(fr.get("principles_retired"))
        add = lambda msg: out.append(("warn", "FA2", fr_at, f"{head}の{msg}"))  # noqa: E731
        for msg in (_dropped(fr.get("principles"), "principles", "number・text・basis"),
                    _dropped(fr.get("principles_retired"), "principles_retired", "number・reason")):
            if msg:
                add(msg)
        if len(ps) > MOST:
            add(f"原則が {len(ps)} ある。{MOST} つまでに絞る（外した原則は principles_retired に番号と理由を残す）")
        nums = [_number(p.get("number")) for p in ps]
        gone = [_number(p.get("number")) for p in retired]
        if None in nums + gone:
            add("原則の番号（number）が 1 からの数でない")
        for n in sorted({n for n in nums if n and nums.count(n) > 1}):
            add(f"原則 {n} の番号が重なっている")
        for n in sorted({n for n in nums if n and n in gone}):
            add(f"原則 {n} は欠番にした番号で、使い回している。使っていない番号を付ける")
        for p in ps:
            label = f"原則 {s(p.get('number'))} " if s(p.get("number")) else "番号の無い原則"
            if odd := _odd(p.get("text")):
                add(f"{label}の text の書き方が違い、文にならない（「{odd}」）")
            if not s(p.get("text")):
                add(f"{label}に文（text）が無い")
            basis = _dicts(p.get("basis"))
            if msg := _dropped(p.get("basis"), "basis", "name と ID"):
                add(f"{label}の{msg}")
            if not basis or any(not s(b.get("name")) or not any(as_list(b.get(k)) for k in ("inquiry", "decided_by", "source")) for b in basis):
                add(f"{label}に根拠が無い（basis に、名前 name と、問合せ inquiry・決定 decided_by・文書 source のどれかの ID を書く）")
            if p.get("status") is not None and s(p.get("status")) not in STATUS:
                add(f"{label}の status が「{s(p.get('status'))}」（{'・'.join(STATUS)} のどちらか）")
        for p in retired:
            if not s(p.get("reason")):
                add(f"欠番の原則 {s(p.get('number'))} に理由（reason）が無い")
        if release == "spec" and not any(s(p.get("status")) == "採用" for p in ps):
            out.append(("warn", "FA2.採用", fr_at, f"{head}に、人が選んだ守る原則が 1 つも無い（" + (
                f"案が {len(ps)} つ。文書には「守る原則（案）」と出る" if ps else f"文書には「{UNDECIDED}」と出る") + "。知らせるだけで、凍結は止めない）"))
        found: dict[str, str] = {}
        for ref, rows in before:
            for k, msg in _number_changes(fr, rows.get(fid) or {}, ref).items():
                found.setdefault(k, msg)
        used = {n for n in nums + gone if n}
        for n in sorted(set(range(1, max(used, default=0) + 1)) - used):
            found.setdefault(f"lost{n}", f"原則の番号の {n} が無い。消した原則なら principles_retired に番号と理由を書いて欠番にする（ほかの番号は詰めない）")
        for k, msg in found.items():
            if not (k.startswith("reuse") and int(k[5:]) in gone):   # 今の原本だけで分かる使い回しは上で言った
                add(msg)
        # FA3
        add3 = lambda msg: out.append(("warn", "FA3", fn_at, f"{head}の{msg}"))  # noqa: E731
        rows, line = a.checks_of(fid), next((f for f in a.m.items("functions") if s(f.get("id")) == fid), {})
        if msg := _dropped(line.get("principle_checks"), "principle_checks", "principle と scenarios・units"):
            add3(msg)
        for n in sorted({n for n in nums if n}):
            if not any(_number(c.get("principle")) == n and (as_list(c.get("scenarios")) or as_list(c.get("units"))) for c in rows):
                add3(f"原則 {n} に確かめ方が無い（principle_checks に、シナリオの名前 scenarios か単体テスト units を 1 つ以上書く）")
        for c in rows:
            label = f"原則 {s(c.get('principle'))} "
            if _number(c.get("principle")) not in nums:
                add3(f" principle_checks が、機能要件に無い{label}を指している")
            for x in as_list(c.get("scenarios")):
                if s(x) not in scenarios:
                    add3(f"{label}の確かめ方が、実在しないシナリオ「{s(x)}」を指している")
            for x in as_list(c.get("units")):
                if s(x) not in units:
                    add3(f"{label}の確かめ方が、実在しない単体テスト {s(x)} を指している")
    return out


# ---------------------------------------------------------------- 凍結の後の変更（FA4）
def _lines(r: dict, key: str) -> list[str]:
    if key == "principles":
        return [f"{p['label']}: {p['text']}" for p in r["principles"]]
    return r[key]


def changes(root, fns: list[str] | None = None) -> dict:
    """最新の凍結の版と作業ツリーの、機能要件の差: {tag, note, items: [{fn, name, item, was, now}], skipped: [(機能, 比べなかった理由)]}。
    比べるのは、どちらかの版で範囲に入っている機能。片方の版にしか無い機能は、item を「機能」、足した側・消した側の一言を now にする。
    ほかに添えるもの: status（案と採用の入れ替わりの文）・left（範囲から外した業務の名前）・behind（凍結の版が今の枝の履歴に無い）。"""
    root = pathlib.Path(root)
    tag = frozen_tag(root)
    if not tag:
        return {"tag": None, "note": "凍結の版（spec/vN）が無い", "items": [], "skipped": []}
    old_scope = yaml.safe_load(_at(root, tag, "project.yaml") or "{}") or {}
    if not scope_of(old_scope.get("project")):
        return {"tag": tag, "note": f"{tag} は範囲（anchor_businesses）の設定を入れる前の版なので比べない。次の凍結から比べる", "items": [], "skipped": []}
    pairs = impact.rename_pairs(root)
    now_a, items, skipped, status = load(root), [], [], []
    with Frozen(root, tag) as was_a:
        was_all, now_all = was_a.all_functions(), now_a.all_functions()
        ours = list(dict.fromkeys(was_a.functions() + now_a.functions()))
        for fid in ours if fns is None else fns:
            if fid not in was_all and fid not in now_all:
                skipped.append((fid, f"{tag} にも今の原本にも無い"))
            elif fid not in ours:
                skipped.append((fid, "範囲（anchor_businesses）の業務の機能でない"))
            elif fid not in was_all or fid not in now_all:
                said = f"{tag} に無い（凍結の後に足した）" if fid not in was_all else "今の原本に無い（凍結の後に消した）"
                items.append({"fn": fid, "name": (now_a if fid in now_all else was_a).m.name(fid), "item": "機能", "was": [], "now": [said]})
            else:
                old, new = was_a.row(fid), now_a.row(fid)
                before = {p["number"]: p["chosen"] for p in old["principles"]}
                status += [f"{fid}（{new['name']}）の原則 {p['number']} は、凍結した版では{STATUS[before[p['number']]]}、いまは{STATUS[p['chosen']]}"
                           for p in new["principles"] if before.get(p["number"], p["chosen"]) != p["chosen"]]
                for key, name in ITEMS:
                    a, b = _lines(old, key), _lines(new, key)
                    same_a, same_b = ([impact._renamed(x, pairs) for x in v] for v in (a, b))   # 比べるときだけ、名前の対応表で言い換える
                    if sorted(same_a) != sorted(same_b):   # 並べ替えだけは変更に数えない
                        items.append({"fn": fid, "name": new["name"], "item": name, "was": [x for x, y in zip(a, same_a) if y not in same_b],
                                      "now": [x for x, y in zip(b, same_b) if y not in same_a]})
        out = (now_all if fns is None else now_all & set(fns)) - set(now_a.functions())
        left = [g["name"] for g in was_a.m.businesses() if was_a.in_scope(g) and out & set(g["functions"])]
    behind = impact.git(root, "merge-base", "--is-ancestor", tag, "HEAD").returncode == 1
    return {"tag": tag, "note": "", "items": items, "skipped": skipped, "status": status, "left": left, "behind": behind}


# ---------------------------------------------------------------- 実装の担当が読む出力
def markdown(a: Anchor, fid: str) -> str:
    r = a.row(fid)
    out = [f"## {fid} {r['name']}", ""]
    for key, name in ITEMS[:4]:
        out.append(f"- {name}: " + (" ".join(x.replace("\n", "") for x in r[key]) or "（決まっていない）"))
    draft, picked = "（案。まだ人が選んでいない）", any(p["chosen"] for p in r["principles"])   # 全部が案なら見出しで 1 回だけ言う
    out += ["", "守る原則" + (draft if r["principles"] and not picked else "")]
    out += [f"- {p['label']}{draft if picked and not p['chosen'] else ''}: {p['text']} 〔根拠: {p['basis'].replace(chr(10), '')}〕〔確かめ方: "
            + ("・".join([x for x in p["tests"] if not x.endswith("（単体テスト）")] + p["units"]) or "無い") + (f"。※ {p['gap']}" if p["gap"] else "") + "〕"
            for p in r["principles"]] or [f"- {UNDECIDED}"]
    for key, name in ITEMS[5:]:
        out += ["", name] + ([f"- {name} {i}: {t}" for i, t in enumerate(r[key], 1)] or ["- 無い"])
    return "\n".join(out)


def feature_functions(root: pathlib.Path, names: list[str]) -> list[str]:
    import freeze_scope
    ids = {i for rel in freeze_scope._feature_files(root, names) for i in freeze_scope.TAG_RE.findall((root / rel).read_text(encoding="utf-8"))}
    return sorted(i for i in ids if i.startswith("FN-"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=["show", "diff"])
    ap.add_argument("fn", nargs="*", help="機能の ID（FN-NNN）")
    ap.add_argument("--feature", action="append", default=[], help="specs/features からの名前。そのタグの機能を全部")
    ap.add_argument("--ref", help=f"show が読む版（既定は最新の spec/vN。無ければ{WORKTREE}）")
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    try:
        fns = list(dict.fromkeys(a.fn + (feature_functions(root, a.feature) if a.feature else [])))
        if a.feature and not fns:   # 絞りが空のまま続けると、範囲の全部の機能を出してしまう
            print(f"function_anchor: {'・'.join(a.feature)} のシナリオに機能のタグ（@FN-NNN）が無い。見る機能を ID で指定する")
            return 0
        if a.what == "diff":
            return _diff(root, fns or None)
        return _show(root, fns, a.ref or frozen_tag(root) or WORKTREE)
    except ValueError as e:
        print(f"function_anchor: {e}", file=sys.stderr)
        return 2


def _show(root: pathlib.Path, fns: list[str], ref: str) -> int:
    def put(an: Anchor) -> int:
        ids = fns or an.functions()
        lack = [f for f in ids if f not in an.m.fr]
        if lack or not ids:
            print(f"function_anchor: {ref} の機能要件に {'・'.join(lack) or '範囲の機能'} が無い", file=sys.stderr)
            return 2
        print(f"# 機能要件（{ref}）\n\n" + "\n\n".join(markdown(an, f) for f in ids))
        return 0
    if ref == WORKTREE:
        return put(load(root))
    with Frozen(root, ref) as an:
        return put(an)


def _diff(root: pathlib.Path, fns: list[str] | None) -> int:
    res = changes(root, fns)
    more = [f"業務「{x}」を、凍結の後に範囲（anchor_businesses）から外している。その機能の機能要件は検査されない" for x in res.get("left", [])] + res.get("status", [])
    if res["note"]:
        print(f"function_anchor: {res['note']}")
    elif res["items"]:
        if res["behind"]:
            print(f"function_anchor: 凍結した版 {res['tag']} が、今の枝の履歴に無い。枝が凍結の前に分かれたのなら、取り込んでから比べる"
                  "（取り込む前の「いま」は、変えた・消したのでなく、古いだけのことがある）")
        print(f"FA4 凍結した版 {res['tag']} の後に、機能要件が変わっている（{len(res['items'])} 件。知らせるだけ）")
        for c in res["items"]:
            if c["item"] == "機能":
                print(f"- {c['fn']}（{c['name']}）は、{c['now'][0]}")
            else:
                print(f"- {c['fn']}（{c['name']}）の{c['item']}\n  - 凍結した版: {'／'.join(c['was']) or '（無い）'}\n  - いま: {'／'.join(c['now']) or '（無い）'}")
    elif not more and (fns is None or len(res["skipped"]) < len(fns)):
        print(f"function_anchor: 凍結した版 {res['tag']} から、機能要件は変わっていない")
    for x in more:
        print(f"function_anchor: {x}")
    for fid, why in res["skipped"]:
        print(f"function_anchor: {fid} は比べていない。{why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
