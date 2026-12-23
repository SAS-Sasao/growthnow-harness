"""revisions — 成果物の改版履歴（版・日付・変更の概要・承認者）を作る。

全ての成果物（HTML・PowerPoint・Excel・公的な様式の Word・Excel）に同じ行を出す（オーナー指摘 2026-12-20）。
行は次の 3 つから作る:

1. 承認のタグ（req/vN・spec/vN。要件のタグは任意で、客先の承認の記録を残したいときだけ打つ。2026-12-21）: その文書の原本が、前の承認から変わったタグごとに 1 行（版 = vN、日付 = タグの日付）
2. 原本の変更の記録（git log）: 承認したタグの間で、その文書の原本を変えたコミットの数（〔原本の変更 N 件〕）
3. 案件が書く改版の記録 `docs/00-project/revisions.yaml`: 版ごとの変更の概要と承認者

    revisions:
      - version: req/v1              # この改版が付く承認のタグ（承認の前は、これから打つタグ）
        date: 2026-12-19             # 省くとタグの日付（承認の前は原本の日付）
        docs: [DOC-R01, DOC-R02]     # 省くと、同じ頭（req・spec）の全部の文書
        summary: 要件定義の初版。業務フロー 9 つと機能要件 47 件
        approved_by: SH-01           # 人の ID（呼び名で出す）か名前

承認の前の版（原本が最新のタグから変わった）は「v(N+1)案」の行。要件のタグを打たない案件では、要件の文書は「v1案」の行のまま進む（設計はタグを待たない）。承認者は revisions.yaml に書いた人（まだ承認していない）。

生成物を毎回同じ中身にする決まり（render.py の --check）との関係:
- 日付・版の「案」・〔原本の変更 N 件〕は --check で比べない（render.norm が消す）。タグを打った直後に作り直しを求めないため
- 承認前の行には git log を使わない（コミットのたびに数が変わり、作り直した直後でも --check が合わなくなるため）
"""
from __future__ import annotations

import pathlib
import re
import subprocess

import yaml

FILE = "docs/00-project/revisions.yaml"
COLUMNS = [("version", "版", 9), ("date", "日付", 12), ("summary", "変更の概要", 60), ("approver", "承認者", 18)]
UNSET = "未記入"
GIT_NOTE = re.compile(r"〔原本の変更[^〕]*〕")   # render.norm が消す（コミットの数は比べない）


def _git(root: pathlib.Path, *a) -> list[str] | None:
    r = subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)
    return [x for x in r.stdout.split("\n") if x.strip()] if r.returncode == 0 else None


class Broken(ValueError):
    """改版の記録（FILE）が読めない・形が違う。黙って空にしない（render はエラー、spec_check は E4）。"""


def problems(root: pathlib.Path) -> list[str]:
    """改版の記録の問題（読めない・形が違う・版の無い行）。無ければ空。"""
    p = pathlib.Path(root) / FILE
    if not p.exists():
        return []
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        return [f"YAML として読めない（{mark.line + 1} 行目）" if mark else "YAML として読めない"]
    rows_ = d.get("revisions") if isinstance(d, dict) else d
    if rows_ is None:
        return []
    if not isinstance(rows_, list):
        return ["revisions が行の並び（リスト）になっていない"]
    out = []
    for i, r in enumerate(rows_, 1):
        if not isinstance(r, dict):
            out.append(f"{i} 行目が「version: …」の形になっていない")
        elif not r.get("version"):
            out.append(f"{i} 行目に version（承認のタグ）が無い")
    return out


def load(root: pathlib.Path) -> list[dict]:
    """案件が書く改版の記録。無ければ空。読めない・形が違えば Broken（黙って空にしない）。"""
    bad = problems(root)
    if bad:
        raise Broken(f"{FILE}: " + "・".join(bad))
    p = pathlib.Path(root) / FILE
    if not p.exists():
        return []
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    rows_ = d.get("revisions") if isinstance(d, dict) else d
    return [r for r in rows_ or [] if isinstance(r, dict) and r.get("version")]


def _num(tag: str) -> int | None:
    m = re.search(r"/v(\d+)", str(tag))
    return int(m.group(1)) if m else None


def _entries(recs: list[dict], prefix: str, n: int, doc_id: str) -> list[dict]:
    out = []
    for r in recs:
        v = str(r.get("version", ""))
        if v.split("/")[0] != prefix or _num(v) != n:
            continue
        docs = r.get("docs")
        if docs and doc_id not in [str(x) for x in (docs if isinstance(docs, list) else [docs])]:
            continue
        out.append(r)
    return out


def _approver(entries: list[dict], name_of) -> str:
    names = []
    for r in entries:
        v = r.get("approved_by")
        for x in (v if isinstance(v, list) else [v] if v else []):
            names.append(name_of(str(x)) if name_of else str(x))
    return "・".join(dict.fromkeys(names)) or UNSET


def _summary(entries: list[dict]) -> str:
    return "。".join(str(r["summary"]).strip().rstrip("。") for r in entries if r.get("summary")) or UNSET


def _date(entries: list[dict], fallback: str) -> str:
    return next((str(r["date"]) for r in entries if r.get("date")), fallback)


def rows(root: pathlib.Path, doc_id: str, prefix: str, rels: list[str], working: tuple[str, str] | None,
         today: str, name_of=None, recs: list[dict] | None = None) -> list[dict]:
    """改版履歴の行（古い順）。{version, date, summary, approver, approved: bool}。

    prefix: 承認のタグの頭（req・spec）。rels: この文書の原本（root からの相対パス）。
    working: (版, 状態) = render.doc_version の結果。状態が「作成中」なら承認前の行を足す。
    name_of: 人の ID → 呼び名（people.People.name）。recs: 読んだ改版の記録（省くと load。壊れていれば Broken）。"""
    root = pathlib.Path(root)
    recs = load(root) if recs is None else recs
    tags = sorted((t for t in (_git(root, "tag", "-l", f"{prefix}/v*") or []) if _num(t) is not None), key=_num)
    out, prev = [], None
    for t in tags:
        if rels and not all(_git(root, "cat-file", "-e", f"{t}:{r}") is not None for r in rels):
            continue   # この版の時点では、まだこの文書の原本が無い
        changed = True
        if prev is not None and rels:
            changed = bool(_git(root, "diff", "--name-only", prev, t, "--", *rels))
        if changed:
            rng = f"{prev}..{t}" if prev else t
            n = len(_git(root, "rev-list", rng, "--", *rels) or []) if rels else 0
            ents = _entries(recs, prefix, _num(t), doc_id)
            tag_date = (_git(root, "log", "-1", "--format=%cs", t) or [""])[0]
            out.append({"version": f"v{_num(t)}", "date": _date(ents, tag_date), "approved": True,
                        "summary": _summary(ents) + (f"〔原本の変更 {n} 件〕" if n else ""),
                        "approver": _approver(ents, name_of)})
        prev = t
    if working and working[1] == "作成中":
        n = _num("x/" + working[0]) or (_num(tags[-1]) + 1 if tags else 1)
        ents = _entries(recs, prefix, n, doc_id)
        out.append({"version": working[0], "date": _date(ents, today), "approved": False,
                    "summary": _summary(ents), "approver": _approver(ents, name_of)})
    # 承認のタグの無い版の記録（ハーネスを入れる前の版など）は、記録のとおりに足す
    have = {r["version"].rstrip("案") for r in out}
    for r in recs:
        v = str(r.get("version", ""))
        if v.split("/")[0] != prefix or f"v{_num(v)}" in have or _num(v) is None:
            continue
        docs = r.get("docs")
        if docs and doc_id not in [str(x) for x in (docs if isinstance(docs, list) else [docs])]:
            continue
        if working and _num("x/" + working[0]) is not None and _num(v) > _num("x/" + working[0]):
            continue   # これから先の版の記録は出さない
        out.append({"version": f"v{_num(v)}", "date": str(r.get("date") or ""), "approved": True,
                    "summary": _summary([r]), "approver": _approver([r], name_of)})
        have.add(f"v{_num(v)}")
    out.sort(key=lambda r: _num("x/" + r["version"]) or 0)
    return out


NONE_YET = "改版の記録はまだ無い"   # 版が無いときの表の升（客先が読むので、文書の状態だけを書く）


def table_rows(revs: list[dict]) -> list[list[str]]:
    """表の行（版・日付・変更の概要・承認者）。承認前の版は版の「案」で分かる（承認の前後で他の欄の形を変えない。--check のため）。"""
    return [[r["version"], r["date"] or "—", r["summary"], r["approver"]] for r in revs]


def lead(revs: list[dict]) -> str:
    """改版履歴の頁の冒頭の文。"""
    if not revs:
        return f"初版の承認前のため、{NONE_YET}。"
    last = revs[-1]["version"] if isinstance(revs[-1], dict) else revs[-1][0]   # 行の辞書か、表の行（table_rows）
    return (f"この文書の版の移り変わり。いまの版は {last}（「案」が付く版は承認の前）。"
            "変更の概要と承認者は案件の改版の記録から、版と日付は承認の記録から作った。")
