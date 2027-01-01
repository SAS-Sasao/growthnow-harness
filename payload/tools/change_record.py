#!/usr/bin/env python3
"""change_record — 追加開発（変更の要求）の承認の記録。main に入った台帳と中身のファイルが正で、記録が main に入った件は動かない。

- 台帳は docs/00-project/changes.yaml、中身は docs/00-project/changes/CR-NNN.yaml。承認か却下の記録（approved_*・rejected_*）は、人が GitHub の
  画面で起動する workflow「変更の承認」（change-approve）だけが書く（tools/change_file.py の approve）
- 指紋（approved_file）は、中身のファイルと、台帳のうち発注元が見て承認する欄（件名・理由・基準の版・日程・費用・品質・契約の扱い・影響する要件）を含む。
  社内の工数（effort_days）と、後から分かる欄（反映した版・入れる版・契約の締結日・会議体）は含まない
- 判断（承認・却下）は手で書かず、記録と指紋の一致から導く（decide）。「保留」だけは手で書ける
- 前の形の記録: 中身のファイルをもともと持たず、指紋の無い承認が main にある件（この仕組みの前からの台帳）。手で書いた判断をそのまま読み、止めない
- main で記録のある件を直したいときは、新しい番号で変更を起こし、中身の withdraws に前の番号を書いて承認を受ける

guard は、承認の欄が変わる依頼（PR）を、承認の workflow が出した物でなければ止める（.github/workflows/spec-check.yml が毎回回す）。見るのは、枝の名前・
依頼を出した人・枝の commit が workflow の 1 つだけか・変わるのが片方の側だけか。commit の作者の名前は手でも書けるので、わざと似せた物までは見分けない
（依頼を main に入れる人が、題の側と中身を確かめる）。hook は、うっかりの起動と書き込みを手前で止める補助である。
"""
from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import change_log as CL  # noqa: E402
import impact  # noqa: E402
import source_yaml as yaml  # noqa: E402

FOLDER = "docs/00-project/changes"
SIDES = {label: side for side, label in CL.APPROVALS}   # 受託側 → vendor・発注元 → client
APPROVED, REJECTED, HELD = CL.DECISIONS
SIDE_KEYS = {side: tuple(f"approved_{side}_{k}" for k in ("by", "on", "login")) for side in SIDES.values()}
REJECT_KEYS = ("rejected_side", "rejected_by", "rejected_on", "rejected_login")
MARKS = (*(k for ks in SIDE_KEYS.values() for k in ks), "approved_file", "approved_commit", "new_ids", *REJECT_KEYS)   # workflow だけが書く欄
DECIDED = ("decision", "decided_by", "decided_on")
SEEN = ("title", "content", "reason", "kind", "baseline", "contract", "contract_change")                    # 発注元が見て承認する欄（指紋に含む）
INTERNAL = ("effort_days",)                                                                                # impact のうち、社内だけの欄
BRANCH, BOT = "change-approve/", "github-actions[bot]"
FLOW = "変更の承認"
BOT_MAIL = "41898282+github-actions[bot]@users.noreply.github.com"   # change-approve.yml の git config と同じ
s = CL._s


def path_of(cid: str) -> str:
    return f"{FOLDER}/{cid}.yaml"


def _plain(v):
    """比べるための形。空の値は書いていないのと同じ、日付と数は文字と同じに見る。"""
    if isinstance(v, dict):
        return {k: x for k in v if (x := _plain(v[k])) not in ("", [], {})}
    return [_plain(x) for x in v] if isinstance(v, list) else s(v)


def terms(row: dict | None) -> dict:
    """台帳のうち、発注元が見て承認する欄。"""
    row = row or {}
    return _plain({**{k: row.get(k) for k in SEEN}, "impact": {k: v for k, v in CL._impact(row).items() if k not in INTERNAL}})


def fingerprint(doc, row: dict | None) -> str:
    """承認する中身の指紋。並び・注記・折り返しの書き方だけの違いでは変わらない。"""
    body = {"file": doc if isinstance(doc, dict) else None, "ledger": terms(row)}
    return hashlib.sha1(json.dumps(body, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]


def signed(row: dict | None) -> list[str]:
    """承認の記録（人と日）がある側。"""
    return [side for side in SIDES.values() if CL._approved(row or {}, side)]


def rejected(row: dict | None) -> bool:
    return bool(s((row or {}).get("rejected_by")) and s((row or {}).get("rejected_on")))


def is_approved(row: dict | None, doc) -> bool:
    """双方の承認があり、指紋が今の中身と合う。"""
    return len(signed(row)) == len(SIDES) and not rejected(row) and s(row.get("approved_file")) == fingerprint(doc, row)


def by_hand(row: dict | None) -> bool:
    """手で書いた判断か承認があり、指紋が無い。"""
    row = row or {}
    return not s(row.get("approved_file")) and not rejected(row) and (s(row.get("decision")) in (APPROVED, REJECTED) or bool(signed(row)))


def decide(row: dict, doc, old: bool) -> dict:
    """判断・判断した人・判断した日。前の形の記録（old）は、手で書いた物をそのまま読む。"""
    if old:
        return {k: row.get(k) for k in DECIDED}
    if rejected(row):
        return {"decision": REJECTED, "decided_by": s(row.get("rejected_by")), "decided_on": CL.day(row.get("rejected_on"))}
    if is_approved(row, doc):
        return {"decision": APPROVED, "decided_by": s(row.get("approved_client_by")),
                "decided_on": max(CL.day(row.get(f"approved_{side}_on")) for side in SIDES.values())}
    return {"decision": HELD if s(row.get("decision")) == HELD else "", "decided_by": "", "decided_on": ""}


# ---------------------------------------------------------------- 読む
def files(root: pathlib.Path) -> dict[str, dict | str]:
    """{番号（ファイルの名前）: 中身}。読めないときは、中身の代わりに理由の文。"""
    return {p.stem: _parse(p.read_text(encoding="utf-8")) for p in sorted((root / FOLDER).glob("*.yaml"))}


def unread(root: pathlib.Path) -> list[str]:
    """中身のファイルの置き場にあるのに、名前が違うので読まないファイル（CR-002.yml など）。"""
    return sorted(p.name for p in (pathlib.Path(root) / FOLDER).glob("CR-*") if p.is_file() and p.suffix != ".yaml")


def _parse(text: str) -> dict | str:
    try:
        doc = yaml.safe_load(text)
        return doc if isinstance(doc, dict) else "中身が項目の組でない"
    except yaml.YAMLError as e:
        return "YAML として読めない" + (f"（{e.problem_mark.line + 1} 行目）" if getattr(e, "problem_mark", None) else "")


def main_ref(root: pathlib.Path) -> str | None:
    """正とする main。遠隔の写し（origin/main）が無い所では手元の main。どちらも無ければ None。"""
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        if impact.git(root, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}").returncode == 0:
            return ref
    return None


def text_at(root: pathlib.Path, ref: str, rel: str) -> str | None:
    r = impact.git(root, "show", f"{ref}:./{rel}")
    return r.stdout if r.returncode == 0 else None


def at(root: pathlib.Path, ref: str) -> tuple[dict[str, dict], dict[str, dict | str]]:
    """1 つの版の台帳と中身のファイル（{番号: 行}, {番号: 中身}）。返した物は書き換えない。"""
    sha = impact.git(root, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}").stdout.strip()
    return _at(pathlib.Path(root), sha or ref)


@functools.lru_cache(maxsize=16)
def _at(root: pathlib.Path, ref: str) -> tuple[dict[str, dict], dict[str, dict | str]]:
    text = text_at(root, ref, CL.FILE)
    try:
        rows = CL._items(yaml.safe_load(text)) if text else []
    except yaml.YAMLError:
        rows = []
    names = impact.git(root, "ls-tree", "--name-only", ref, f"./{FOLDER}/").stdout.splitlines()
    docs = {pathlib.PurePosixPath(n).stem: _parse(text_at(root, ref, path_of(pathlib.PurePosixPath(n).stem)) or "") for n in names if n.endswith(".yaml")}
    return {s(r.get("id")): r for r in rows}, docs


def in_use(root: pathlib.Path) -> bool:
    """追加開発を使っている案件か（台帳か中身のファイルが、手元か main にある）。"""
    root = pathlib.Path(root)
    if CL.load(root) or any((root / FOLDER).glob("*.yaml")) or unread(root):
        return True
    ref = main_ref(root)
    return bool(ref and impact.git(root, "ls-tree", "--name-only", ref, f"./{CL.FILE}", f"./{FOLDER}/").stdout.strip() and any(at(root, ref)))


# ---------------------------------------------------------------- 1 件ずつ、main と手元を合わせて読む
@dataclasses.dataclass
class Case:
    """変更 1 件。row と doc は、main で記録のある件では main の物（手元の書き換えは problems に出す）。"""
    cid: str
    row: dict | None
    doc: dict | str | None
    old: bool = False            # 前の形の記録
    settled: bool = False        # 双方の承認が main にある（main が分からない所では手元）
    dropped: str = ""            # この件をやめた変更の番号（その承認が main にある）
    here: bool = True            # 手元に行か中身のファイルがある
    draft: dict | None = None    # main と違う、手元の中身（まだ記録の無い件）
    problems: list[tuple[str, str]] = dataclasses.field(default_factory=list)   # [(error か warn, 文)]

    @property
    def decision(self) -> str:
        return s(decide(self.row or {}, self.doc, self.old)["decision"])


REDO = "直すときは、元に戻してから新しい番号で変更を起こし、中身の withdraws に {cid} を書いて承認を受ける"


def _sealed(row: dict | None) -> bool:
    """workflow が書いた記録（指紋つきの承認か、却下）がある。"""
    return bool(row) and (bool(s(row.get("approved_file"))) or rejected(row))


def _mark(row: dict, key: str) -> str:
    """記録の欄の値。番号の並び（new_ids）は、つないで 1 つの字にする。"""
    v = row.get(key)
    return "・".join(map(s, v)) if isinstance(v, list) else s(v)


def _moved_marks(was: dict, now: dict) -> list[str]:
    """記録の欄のうち、足しただけでない変わり方をした物。もう一方の側の承認と、双方がそろう前の却下は足してよい。"""
    out = []
    for k in MARKS:
        a, b = _mark(was, k), _mark(now, k)
        if a == b:
            continue
        empty = next((ks for ks in (*SIDE_KEYS.values(), REJECT_KEYS) if k in ks), ())
        blank = bool(empty) and not any(s(was.get(x)) for x in empty)
        if not blank or empty == REJECT_KEYS and len(signed(was)) == len(SIDES):
            out.append(k)
    return out


def book(root: pathlib.Path) -> dict[str, Case]:
    """{番号: Case}。main が先に進んだだけの枝（枝の側で触っていない行）は、main の行で読む。"""
    root = pathlib.Path(root)
    rows, docs = {s(r.get("id")): r for r in CL.load(root)}, files(root)
    ref = main_ref(root)
    if ref is None:
        out = {c: Case(c, rows.get(c), docs.get(c), old=c in rows and c not in docs and by_hand(rows[c])) for c in [*rows, *(d for d in docs if d not in rows)]}
        for k in out.values():
            k.settled = is_approved(k.row, k.doc) if k.row else False
        return _withdrawn(out)
    mrows, mdocs = at(root, ref)
    fork = impact.git(root, "merge-base", "HEAD", ref).stdout.strip()
    brows, bdocs = at(root, fork) if fork else (mrows, mdocs)
    out = {}
    for cid in [*rows, *(d for d in docs if d not in rows), *(m for m in [*mrows, *mdocs] if m not in rows and m not in docs)]:
        if cid in out:
            continue
        r, d, m, md = rows.get(cid), docs.get(cid), mrows.get(cid), mdocs.get(cid)
        here = r is not None or d is not None
        if not here and cid not in brows and cid not in bdocs:
            continue                                                 # 枝を切った後に、main で起こした件
        if _plain(r) == _plain(brows.get(cid)):
            r = m
        if d == bdocs.get(cid):
            d = md
        out[cid] = _case(cid, r, d, m, md, here)
    return _withdrawn(out)


def _case(cid: str, r, d, m, md, here: bool) -> Case:
    redo = REDO.format(cid=cid)
    if _sealed(m):
        k = Case(cid, m, md, here=here, settled=is_approved(m, md))
        if r is None:
            k.problems.append(("error", f"承認か却下の記録が main にある件を、台帳から消している。{redo}"))
        else:
            seen, now = terms(m), terms(r)
            moved = [_label(x) for x in seen | now if x != "impact" and seen.get(x) != now.get(x)]
            a, b = seen.get("impact", {}), now.get("impact", {})
            moved += [_label(x) for x in a | b if a.get(x) != b.get(x)]
            moved += [_label(x) for x in _moved_marks(m, r)]
            if s(r.get("decision")) in (APPROVED, REJECTED) and s(r.get("decision")) not in (s(m.get("decision")), k.decision):
                moved.append("判断")
            if moved:
                k.problems.append(("error", f"承認か却下の記録が main にある件の{'・'.join(dict.fromkeys(moved))}が、main と違う。{redo}"))
            else:
                k.row = {**r, **{x: r.get(x) for x in MARKS if _mark(r, x)}}   # 後から分かる欄と、もう一方の側の承認
        if d != md:
            k.problems.append(("error", f"承認か却下の記録が main にある件の、変更の中身のファイルを{'消している' if d is None else '書き換えている' if md is not None else '後から足している'}。{redo}"))
        return k
    k = Case(cid, r, d if d is not None else md, here=here)
    before = d is None and md is None and by_hand(m)      # 前の形の記録
    k.old = before and by_hand(r)
    if d is None and md is not None and r is not None:
        k.problems.append(("error", f"main にある変更の中身のファイル（{path_of(cid)}）を消している。やめるなら、「{FLOW}」で却下を記録する"))
    elif r is None and m is not None:
        k.problems.append(("warn", f"main の台帳にある件を消している。やめるなら、行を残して「{FLOW}」で却下を記録する"))
    elif before and (terms(r), _marks(r)) != (terms(m), _marks(m)):
        k.problems.append(("warn", "前の形の記録（指紋の無い承認）を書き換えている。何を承認したかが後から分からなくなるので、直すなら新しい番号で起こす"))
    elif by_hand(r) and not k.old:
        k.problems.append(("warn", f"台帳に、変更の中身の指紋（approved_file）が無い承認か判断がある。承認とみなさない。GitHub の画面の「{FLOW}」で記録する"))
    if isinstance(d, dict) and isinstance(md, dict) and d != md:
        k.draft = md
    return k


def _withdrawn(cases: dict[str, Case]) -> dict[str, Case]:
    """効いている件がやめると書いた件に、その番号を入れる。やめた件の withdraws は効かない（「やめる件」をやめれば、元の件がまた効く）。"""
    by: dict[str, list[str]] = {}
    for k in cases.values():
        for x in (k.doc.get("withdraws") or []) if k.settled and isinstance(k.doc, dict) else []:
            if s(x) in cases and s(x) != k.cid:
                by.setdefault(s(x), []).append(k.cid)

    def stopper(cid: str, path: tuple[str, ...] = ()) -> str:
        return next((w for w in by.get(cid, ()) if w not in path and not stopper(w, (*path, cid))), "")

    for cid in by:
        cases[cid].dropped = stopper(cid)
    return cases


def effective(rows: dict[str, dict], docs: dict[str, dict | str]) -> dict[str, Case]:
    """1 つの版の台帳と中身で、双方の承認がある件（やめた件は dropped に、やめた番号が入る）。"""
    return _withdrawn({c: Case(c, r, docs.get(c), settled=True) for c, r in rows.items() if is_approved(r, docs.get(c))})


def behind(root: pathlib.Path, known) -> list[str]:
    """main で効いているのに、この枝がまだ知らない件（枝を切った後に main で起こし、承認した件）。"""
    ref = main_ref(pathlib.Path(root))
    return [c for c, k in effective(*at(root, ref)).items() if not k.dropped and c not in known] if ref else []


# ---------------------------------------------------------------- 承認が main に入った順
@dataclasses.dataclass(frozen=True)
class Approval:
    at: int          # 大きいほど後
    commit: str      # 双方の承認が初めてそろった main の commit（作業ツリーにだけあるときは空）
    sure: bool       # 履歴が足りて、順が決まるか


_MARK_LINES = re.compile(r"(?m)^.*\b(?:id|approved_\w+|rejected_\w+)\b.*$")


def approvals(root: pathlib.Path) -> dict[str, Approval]:
    """{番号: 双方の承認が main に入った所}。main の最初の親だけをたどる台帳の履歴から出す（squash・merge・rebase のどれで入れても同じ）。"""
    root = pathlib.Path(root)
    ref = main_ref(root)
    tip = impact.git(root, "rev-parse", "-q", "--verify", f"{ref or 'HEAD'}^{{commit}}").stdout.strip()
    out = dict(_approvals(root, tip)) if tip else {}
    if ref is None:      # main が分からない所では、手元の台帳の承認も読む
        late = [c for r in CL.load(root) if (c := s(r.get("id"))) not in out and len(signed(r)) == len(SIDES) and not rejected(r)]
        out |= {c: Approval(1, "", len(late) == 1) for c in late}
    return out


@functools.lru_cache(maxsize=16)
def _approvals(root: pathlib.Path, tip: str) -> dict[str, Approval]:
    commits = impact.git(root, "log", "--first-parent", "--diff-merges=first-parent", "--format=%H", tip, "--", f"./{CL.FILE}").stdout.split()
    both = lambda text: {s(r.get("id")): s(r.get("approved_file")) for r in CL._items(impact._load(text))   # noqa: E731
                         if len(signed(r)) == len(SIDES) and not rejected(r)}
    left, out, marks, now = None, {}, None, {}
    for n, sha in enumerate(commits):
        text = text_at(root, sha, CL.FILE) or ""
        if (lines := _MARK_LINES.findall(text)) != marks:       # 承認の欄が変わらない版は読み直さない
            marks, now = lines, both(text)
        if left is None:
            left = dict(now)
        gone = [c for c in left if now.get(c) != left[c]]       # この版ではまだ承認がそろっていない。1 つ新しい版で入った
        out |= {c: Approval(-n + 1, commits[n - 1], True) for c in gone}
        left = {c: m for c, m in left.items() if c not in gone}
        if not left:
            break
    full = impact.git(root, "rev-parse", "--is-shallow-repository").stdout.strip() != "true"
    return out | {c: Approval(-len(commits) + 1, commits[-1], full) for c in left or {}}


LABELS = {"title": "件名", "content": "内容", "reason": "理由", "kind": "種類", "baseline": "基準にした版", "contract": "契約の扱い", "contract_change": "契約の変更",
          "requirements": "影響する要件", "documents": "影響する成果物", "schedule_effect": "日程の影響", "schedule": "日程の影響", "cost_effect": "費用の影響",
          "cost_amount": "費用の額", "cost": "費用の影響", "quality": "品質の影響", "approved_file": "指紋", "approved_commit": "承認した時点の記録",
          "new_ids": "新しい機能の番号"}


def _label(key: str) -> str:
    for side, name in CL.APPROVALS:
        if key in SIDE_KEYS[side]:
            return f"{name}の承認"
    return "却下の記録" if key in REJECT_KEYS else LABELS.get(key, key)


# ---------------------------------------------------------------- CI の壁
def _marks(row: dict | None) -> dict[str, str]:
    row = row or {}
    out = {k: v for k in (*MARKS, *DECIDED[1:]) if (v := _mark(row, k))}
    return out | ({"decision": s(row["decision"])} if s(row.get("decision")) in (APPROVED, REJECTED) else {})


def _commits(root: pathlib.Path, base: str, sha: str) -> str:
    """枝の commit（base に無い物）が承認の workflow の 1 つだけでなければ、その理由の文。"""
    r = impact.git(root, "log", "--format=%an <%ae>%x09%cn <%ce>", f"{base}..{sha}", "--")
    who = r.stdout.splitlines()
    if r.returncode:
        return f"依頼の枝の先端（{sha}）を読めない。git の履歴を全部取ってから回す"
    if len(who) != 1:
        return f"枝の commit が {len(who)} つある。承認の workflow が出す commit は 1 つだけで、後から足さない"
    return "" if who[0] == "\t".join([f"{BOT} <{BOT_MAIL}>"] * 2) else f"枝の commit の作者が {BOT} でない（{who[0].split(chr(9))[0]}）"


def guard(root, base: str, head: str, author: str, sha: str = "HEAD") -> list[str]:
    """承認の欄（人・日・指紋・却下・判断）が base から変わる依頼を、承認の workflow が出した物でなければ止める理由の文。変わらなければ空。
    sha は依頼の枝の先端（CI が取り出すのは、main と試しに合わせた commit なので、別に渡す）。"""
    root = pathlib.Path(root)
    fork = impact.git(root, "merge-base", "HEAD", base).stdout.strip()
    if not fork:
        return [f"比べる元（{base}）が無いので、承認の欄が変わったかを確かめられない。git の履歴を全部取ってから回す"]
    was, now = at(root, fork)[0], {s(r.get("id")): r for r in CL.load(root)}
    moved = [c for c in dict.fromkeys([*was, *now]) if _marks(was.get(c)) != _marks(now.get(c))]
    if not moved:
        return []
    out = []
    if not head.startswith(BRANCH):
        out.append(f"承認の workflow の枝（{BRANCH}…）でない（{head or '名前が無い'}）")
    if author != BOT:
        out.append(f"依頼を出した人が、承認の workflow でない（{author or '名前が無い'}）")
    if out:
        return [f"{'・'.join(moved)} の承認・却下・判断の欄が変わっている。承認の記録は、人が GitHub の画面の「{FLOW}」で起動した依頼だけが変える: {'。'.join(out)}"]
    if moved != [head.removeprefix(BRANCH).rpartition("-")[0]]:      # 枝の名前は change-approve/<変更の番号>-<実行の番号>
        out.append(f"枝の番号と違う件の承認の欄が変わっている（{'・'.join(moved)}）")
    for c in dict.fromkeys([*was, *now]):
        a, b = ({k: v for k, v in _plain(x.get(c) or {}).items() if k not in MARKS} for x in (was, now))
        if a != b:
            out.append(f"{c} の、承認でない欄も変わっている")
        elif c in now and c in was and (bad := _moved_marks(was[c], now[c])) and _sealed(was[c]):
            out.append(f"{c} の、前からある記録（{'・'.join(dict.fromkeys(map(_label, bad)))}）が変わっている")
        sides = [ks for ks in (*SIDE_KEYS.values(), REJECT_KEYS) if any(s((was.get(c) or {}).get(k)) != s((now.get(c) or {}).get(k)) for k in ks)]
        if len(sides) > 1:
            out.append(f"{c} の{'と'.join(_label(ks[0]) for ks in sides)}が、一緒に変わっている。1 つの依頼で変えるのは、片方の側だけ")
    if why := _commits(root, base, sha):
        out.append(f"{why}。この依頼を閉じて、「{FLOW}」を起動し直す")
    names = set(impact.git(root, "-c", "core.quotepath=false", "diff", "--name-only", "--relative", fork).stdout.splitlines())
    other = sorted(n for n in names if n != CL.FILE and not n.startswith("deliverables/"))
    if other:
        out.append(f"台帳と成果物のほかのファイルが混ざっている（{'・'.join(other[:3])}{' ほか' if len(other) > 3 else ''}）")
    return out


