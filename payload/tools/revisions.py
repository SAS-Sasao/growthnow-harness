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

版の上げ方（文書の版。名前と決まりは label と version_rules が 1 か所の定義。PJ 計画書の表と図もここから作る）:
- 承認の後の直しは、内容の改訂なら次の版の案「v2案」になり、承認すると「v2」
- 誤字・体裁だけの直しは、改版の記録に版（例 `req/v1.1`）を書くと、承認なしで「v1.1」になる。記録を書いた時点の原本が v1.1 で、
  その後に原本を変えると（次の記録が無ければ）「v2案」に戻る。行の追加・削除と、数字・ID の変更がある直しはマイナーにできない

生成物を毎回同じ中身にする決まり（render.py の --check）との関係:
- 日付・版の「案」・〔原本の変更 N 件〕は --check で比べない（render.norm が消す）。タグを打った直後に作り直しを求めないため
- 承認前の行には git log を使わない（コミットのたびに数が変わり、作り直した直後でも --check が合わなくなるため）
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import unicodedata

import yaml

FILE = "docs/00-project/revisions.yaml"
COLUMNS = [("version", "版", 9), ("date", "日付", 12), ("summary", "変更の概要", 60), ("approver", "承認者", 18)]
UNSET = "未記入"
MINOR_APPROVER = "承認不要（誤字・体裁）"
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


def label(major: int, minor: int = 0, draft: bool = False) -> str:
    """版の名前（v1・v1.1・v2案）。道具が出す版も、計画書の表も、この関数で作る。"""
    return f"v{major}" + (f".{minor}" if minor else "") + ("案" if draft else "")


def version_rules() -> list[dict]:
    """版の上げ方の決まり（PJ 計画書の「版数の付け方」の表と図の行）。"""
    return [
        {"version": label(1, draft=True), "when": "承認の前。作成と、内部レビュー・客先レビューの指摘の反映の間", "approve": "要らない",
         "reason": "まだ合意していない内容だと分かるようにする"},
        {"version": label(1), "when": "発注元が承認した", "approve": "承認した版", "reason": "以後の変更の基準にする"},
        {"version": label(1, 1) + "（マイナー）", "when": "承認の後の、誤字・体裁だけの直し。行の追加・削除と、数字・ID の変更が無いもの",
         "approve": "要らない（改版履歴に書いて知らせる）", "reason": "合意した内容が変わらないので、承認の手間をかけない", "optional": True},
        {"version": label(2) + "（メジャー）", "when": "承認の後の、内容の改訂（要件・設計・範囲・費用・日程）。承認するまでは " + label(2, draft=True),
         "approve": "再び承認する", "reason": "合意した内容が変わるので、あらためて合意する"},
    ]


def _ver(v: str) -> tuple[int, int] | None:
    m = re.search(r"/v(\d+)(?:\.(\d+))?", str(v))
    return (int(m.group(1)), int(m.group(2) or 0)) if m else None


GATE = re.compile(r"(?<![\w/])(req|spec)/v(\d+)(?![\w.])")
GATE_WORDS = {"req": "要件の承認", "spec": "設計の承認"}


def gate_words(v):
    """PJ 計画の原本のフェーズゲートの版（req/v1・spec/v1）を、発注元が読む呼び名（要件の承認・設計の承認）にした写し。
    生成（render.py・render_slides.py）が読むときに当てる。検査と承認の道具は原本のままを読む。"""
    if isinstance(v, dict):
        return {k: gate_words(x) for k, x in v.items()}
    if isinstance(v, list):
        return [gate_words(x) for x in v]
    if isinstance(v, str):
        return GATE.sub(lambda m: GATE_WORDS[m.group(1)] + ("" if m.group(2) == "1" else f"（第 {m.group(2)} 版）"), v)
    return v


def _num(tag: str) -> int | None:
    v = _ver(tag)
    return v[0] if v else None


def _skeleton(v):
    """誤字の直しでは変わらないはずの形: 項目の名前・行の数・数・文の中の数字と ID。"""
    if isinstance(v, dict):
        return {str(k): _skeleton(x) for k, x in v.items() if k != "meta"}
    if isinstance(v, list):
        return [_skeleton(x) for x in v]
    if isinstance(v, str):
        return re.findall(r"[A-Z]{1,4}-?\d+|\d+(?:\.\d+)*", unicodedata.normalize("NFKC", v))
    return v


def _show(root: pathlib.Path, rev: str, rel: str):
    """rev の時点の rel（rev が空なら今のファイル）を読む。無い・読めないは None。"""
    if rev:
        r = subprocess.run(["git", "-C", str(root), "show", f"{rev}:{rel}"], capture_output=True, text=True)
        text = r.stdout if r.returncode == 0 else None
    else:
        p = root / rel
        text = p.read_text(encoding="utf-8") if p.exists() else None
    try:
        return None if text is None else yaml.safe_load(text)
    except yaml.YAMLError:
        return None


def _applies(r: dict, doc_id: str | None) -> bool:
    docs = r.get("docs")
    return not docs or doc_id is None or doc_id in [str(x) for x in (docs if isinstance(docs, list) else [docs])]


def _minor_check(root: pathlib.Path, r: dict, doc_id: str | None, rels: list[str], tag: str) -> tuple[bool, str, bool]:
    """マイナーの記録 r を確かめる。(記録を書いた時点でマイナーにできる直しか, できないときの理由, 今の原本がその時点のままか)。
    docs を省いた記録は、原本が変わった文書だけに効く。"""
    v = str(r["version"])
    found = _git(root, "log", "-n1", "--format=%H", f"-S{v}", "--", FILE) or []
    anchor = found[0] if found else ""   # 記録をまだコミットしていなければ、今の原本
    changed = False
    for rel in rels:
        before, at = _show(root, tag, rel), _show(root, anchor, rel)
        if before is None or at is None or _skeleton(before) != _skeleton(at):
            return False, f"改版の記録の {v} はマイナーにできない（{rel} に行の追加・削除か、数字・ID の変更がある）", False
        changed = changed or before != at
    if rels and not r.get("docs") and not changed:
        return False, "", False
    current = not anchor or not rels or not ((_git(root, "diff", "--name-only", anchor, "--", *rels) or [])
                                             or (_git(root, "status", "--porcelain", "--untracked-files=all", "--", *rels) or []) and
                                             any(_show(root, "", x) != _show(root, anchor, x) for x in rels))
    return True, "", current


def _minors(recs: list[dict], prefix: str, major: int, doc_id: str | None) -> list[dict]:
    hit = [r for r in recs if str(r.get("version", "")).split("/")[0] == prefix and (_ver(r.get("version", "")) or (0, 0))[0] == major
           and _ver(r.get("version", ""))[1] and _applies(r, doc_id)]
    return sorted(hit, key=lambda r: _ver(r["version"])[1])


def minor(root: pathlib.Path, recs: list[dict], prefix: str, major: int, doc_id: str | None, rels: list[str]) -> tuple[int, str]:
    """承認の版 v{major} の後の、今の原本のマイナーの番号（無ければ 0）と、記録があるのにマイナーにならない理由（無ければ空）。
    doc_id が None の文書（成果物一覧のように全部の原本から作る文書）には、どの文書向けの記録も効く。"""
    root = pathlib.Path(root)
    hit = _minors(recs, prefix, major, doc_id)
    if not hit:
        return 0, ""
    last = hit[-1]
    ok, why, current = _minor_check(root, last, doc_id, rels, f"{prefix}/v{major}")
    if ok and current:
        return _ver(last["version"])[1], ""
    if ok:
        why = f"改版の記録の {last['version']} の後に原本が変わっている（誤字・体裁だけの直しなら、次の版の記録を足す）"
    return 0, why


def _entries(recs: list[dict], prefix: str, n: int, doc_id: str) -> list[dict]:
    out = []
    for r in recs:
        v = str(r.get("version", ""))
        if v.split("/")[0] != prefix or _ver(v) != (n, 0):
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
        for r in _minors(recs, prefix, _num(t), doc_id):   # 承認なしで出した版（誤字・体裁だけの直し）
            if _minor_check(root, r, doc_id, rels, t)[0]:
                out.append({"version": label(*_ver(r["version"])), "date": str(r.get("date") or today), "approved": True,
                            "summary": _summary([r]), "approver": _approver([r], name_of) if r.get("approved_by") else MINOR_APPROVER})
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
        if v.split("/")[0] != prefix or _num(v) is None or _ver(v)[1] or f"v{_num(v)}" in have:
            continue
        docs = r.get("docs")
        if docs and doc_id not in [str(x) for x in (docs if isinstance(docs, list) else [docs])]:
            continue
        if working and _num("x/" + working[0]) is not None and _num(v) > _num("x/" + working[0]):
            continue   # これから先の版の記録は出さない
        out.append({"version": f"v{_num(v)}", "date": str(r.get("date") or ""), "approved": True,
                    "summary": _summary([r]), "approver": _approver([r], name_of)})
        have.add(f"v{_num(v)}")
    out.sort(key=lambda r: _ver("x/" + r["version"]) or (0, 0))
    return out


def table_rows(revs: list[dict]) -> list[list[str]]:
    """表の行（版・日付・変更の概要・承認者）。承認前の版は版の「案」で分かる（承認の前後で他の欄の形を変えない。--check のため）。"""
    return [[r["version"], r["date"] or "—", r["summary"], r["approver"]] for r in revs]


def lead(revs: list[dict]) -> str:
    """改版履歴の頁の冒頭の文。"""
    if not revs:
        return "まだ版が無い。承認のタグを打つか、改版の記録に版を書くと、ここに行が出る。"
    last = revs[-1]["version"] if isinstance(revs[-1], dict) else revs[-1][0]   # 行の辞書か、表の行（table_rows）
    return (f"この文書の版の移り変わり。いまの版は {last}（「案」が付く版は承認の前）。"
            "変更の概要と承認者は案件の改版の記録から、版と日付は承認の記録から作った。")
