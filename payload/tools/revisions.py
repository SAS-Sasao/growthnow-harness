"""revisions — 成果物の改版履歴（版・日付・改版した所・変更の概要・改版者・レビュー者・承認者）と、表紙の人（作成者・レビュー者・承認者）を作る。

全ての成果物（HTML・PowerPoint・Excel・公的な様式の Word・Excel）に同じ行を出す（オーナー指摘 2026-12-20）。
行は次の 3 つから作る:

1. 承認のタグ（req/vN・spec/vN。要件のタグは任意で、客先の承認の記録を残したいときだけ打つ。2026-12-21）: その文書の原本が、前の承認から変わったタグごとに 1 行（版 = vN、日付 = タグの日付）
2. 原本の変更の記録（git log）: 承認したタグの間で、その文書の原本を変えたコミットの数（〔原本の変更 N 件〕）
3. 案件が書く改版の記録 `docs/00-project/revisions.yaml`: 版ごとの直した件（だれが・どこを・どう直し・だれが見たか）と承認者。1 件が 1 行になる

    revisions:
      - version: req/v1              # この改版が付く承認のタグ（承認の前は、これから打つタグ）
        date: 2026-12-19             # 省くとタグの日付（承認の前は原本の日付）
        docs: [DOC-R01, DOC-R02]     # 省くと、同じ頭（req・spec）の全部の文書
        approved_by: SH-01           # 版に 1 つ。人の ID か役割の名前
        changes:                     # 直した件ごと（同じ版を何人かで直したら、人と所ごとに分ける）
          - {by: SH-11, place: 全体, summary: 要件定義の初版。業務フロー 9 つと機能要件 47 件, reviewed_by: SH-13}

人の名前は people.People.byname で参画者の表から引く。表紙の人は別に書かせず、行から引く（byline）。
changes の無い前からの記録（version・summary・approved_by）も読める。改版者とレビュー者は「未記入」と出る。

承認の前の版（原本が最新のタグから変わった）は「v(N+1)案」の行。要件のタグを打たない案件では、要件の文書は「v1案」の行のまま進む（設計はタグを待たない）。承認者は revisions.yaml に書いた人（まだ承認していない）。

版の上げ方（文書の版。版の名前・改訂の種別・承認の経路はこのファイルが 1 か所の定義で、PJ 計画書の表と図もここから作る）:
- 版は v1・v2…（承認のタグの番号）と、承認の前の「v(N+1)案」だけ。小さい版（vN.M の形）は作らない
  （共有の場の版の管理では、小さい版は下書きを指すので、承認済の版と取り違える）
- 承認の後の直しは、改版の記録に改訂の種別 `kind`（内容 / 誤字・体裁）・理由 `reason`・承認者 `approved_by` を書く。種別は開発側の PM が決める
- 内容の改訂は発注元が承認し、誤字・体裁だけの直しは開発側の PM が承認する（どちらも、承認してからタグを打つと v(N+1) になる）
- 誤字・体裁だけと書いた版は、前の版との差に行の追加・削除や数字・ID の変更が無いことを道具が確かめる（skeleton_changes）。
  差があれば作業中でもエラーにする。ほかの欠けは作業中は警告・フェーズゲートはエラー
  言葉の意味が変わっていないかは道具では分からないので、承認する人が差分を読む

生成物を毎回同じ中身にする決まり（render.py の --check）との関係:
- 日付・版の「案」・〔原本の変更 N 件〕は --check で比べない（render.norm が消す）。タグを打った直後に作り直しを求めないため
- 承認前の行には git log を使わない（コミットのたびに数が変わり、作り直した直後でも --check が合わなくなるため）
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import unicodedata

import source_yaml as yaml

import id_shapes
import people as people_mod

FILE = "docs/00-project/revisions.yaml"
COLUMNS = [("version", "版", 7), ("date", "日付", 12), ("place", "改版した所", 24), ("summary", "変更の概要", 56),
           ("author", "改版者", 18), ("reviewer", "レビュー者", 18), ("approver", "承認者", 18)]   # 幅は Excel の列の字数
HEAD = [c[1] for c in COLUMNS]
UNSET = "未記入"
NO_REVIEW = "—"   # 誤字・体裁だけの版のレビュー者（再びのレビューを求めない決まり。書き忘れの UNSET と見分ける）
WHOLE = "全体"   # 初版の改版した所（書かなければ、文書の全体を作った行として出す）
KIND_CONTENT, KIND_TYPO = "内容", "誤字・体裁"
KINDS = {KIND_CONTENT: "内容の改訂", KIND_TYPO: "誤字・体裁の直し"}
DECIDER = "開発側の PM"
IS_PERSON = re.compile(id_shapes.of("SH"))   # 参画者の ID
CLIENT_SIDE = "発注元"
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
        elif re.search(r"/v\d+\.\d", str(r["version"])):
            out.append(f"{i} 行目の version「{r['version']}」が小数の版（req/v2 の形にする。誤字・体裁だけの直しは kind: {KIND_TYPO}）")
        elif r.get("kind") and str(r["kind"]) not in KINDS:
            out.append(f"{i} 行目の kind「{r['kind']}」は {KIND_CONTENT} か {KIND_TYPO} にする")
        elif "changes" in r:
            c = r["changes"]
            if not isinstance(c, list) or not c or not all(isinstance(x, dict) for x in c):
                out.append(f"{i} 行目の changes が「- {{by: …, place: …, summary: …, reviewed_by: …}}」の並びになっていない")
            elif any("approved_by" in x for x in c):
                out.append(f"{i} 行目の changes の中に approved_by がある（承認は版に 1 つ。version と同じ段に書く）")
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


def label(major: int, draft: bool = False) -> str:
    """版の名前（v1・v2案）。道具が出す版も、計画書の表も、この関数で作る。"""
    return f"v{major}" + ("案" if draft else "")


def version_rules() -> list[dict]:
    """版の上げ方の決まり（PJ 計画書の「版数の付け方」の表と図の行）。head は図の箱の見出し（表の版の列は version）。"""
    draft = f"承認までは {label(2, draft=True)}"
    return [
        {"version": label(1, draft=True), "kind": "作成中（承認の前）", "approve": "なし",
         "reason": f"{CLIENT_SIDE}がまだ合意していない内容と分かるようにする"},
        {"version": label(1), "kind": "初版の承認", "approve": CLIENT_SIDE, "reason": "以後の変更の基準にする"},
        {"version": label(2), "head": f"{label(2)}（{KIND_TYPO}）", "kind": f"{KINDS[KIND_TYPO]}（行の増減と数字・ID の変更なし）",
         "approve": f"{DECIDER}（{CLIENT_SIDE}に知らせる）", "reason": f"合意した内容が変わらない。{draft}", "optional": True},
        {"version": label(2), "head": f"{label(2)}（{KINDS[KIND_CONTENT]}）", "kind": f"{KINDS[KIND_CONTENT]}（要件・設計・範囲・費用・日程）",
         "approve": f"{CLIENT_SIDE}が再び承認する", "reason": f"合意した内容が変わるので合意し直す。{draft}"},
    ]


def route_rules() -> list[dict]:
    """改訂の承認の経路（PJ 計画書の「改訂の承認の経路」の表の行）。"""
    return [
        {"kind": KINDS[KIND_CONTENT], "approve": f"{DECIDER}が種別を決め、{CLIENT_SIDE}が承認する", "notify": "レビューの依頼で知らせる",
         "object": "レビューで指摘する"},
        {"kind": KINDS[KIND_TYPO], "approve": f"{DECIDER}が差分を読んで意味が変わらないことを確かめ、承認する",
         "notify": "直した箇所と改版履歴を、レビューの依頼と同じ方法で知らせる",
         "object": f"いつでも「内容の改訂だ」と申し出られる。申し出があれば内容の改訂にして{CLIENT_SIDE}の承認を取り直す（それまでは前の承認の版が正）"},
    ]


def _ver(v: str) -> int | None:
    m = re.search(r"/v(\d+)(?![\d.])", str(v))
    return int(m.group(1)) if m else None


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
    return _ver(str(tag).removesuffix("案"))


SKELETON = re.compile(rf"{id_shapes.BODY_RE.pattern}|\d+(?:\.\d+)*")


def _skeleton(v):
    """誤字の直しでは変わらないはずの形: 項目の名前・行の数・数・文の中の数字と ID。"""
    if isinstance(v, dict):
        return {str(k): _skeleton(x) for k, x in v.items() if k != "meta"}
    if isinstance(v, list):
        return [_skeleton(x) for x in v]
    if isinstance(v, str):
        return SKELETON.findall(unicodedata.normalize("NFKC", v))   # ID と数だけを抜く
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


def skeleton_changes(root: pathlib.Path, rels: list[str], base: str, target: str = "") -> list[str]:
    """base から target（空は今のファイル）の間に、誤字・体裁では説明できない差（行の追加・削除、数字・ID、ファイルの増減）がある原本。"""
    root = pathlib.Path(root)
    out = []
    for rel in rels:
        a, b = _show(root, base, rel), _show(root, target, rel)
        if (a is None and b is None):
            continue
        if a is None or b is None or _skeleton(a) != _skeleton(b):
            out.append(rel)
    return out


def _entries(recs: list[dict], prefix: str, n: int, doc_id: str | None) -> list[dict]:
    """版 {prefix}/v{n} の改版の記録。doc_id を渡すと、その文書に付くものだけ。"""
    out = []
    for r in recs:
        v = str(r.get("version", ""))
        if v.split("/")[0] != prefix or _ver(v) != n:
            continue
        docs = r.get("docs")
        if docs and doc_id is not None and doc_id not in [str(x) for x in (docs if isinstance(docs, list) else [docs])]:
            continue
        out.append(r)
    return out


def _ids(v) -> list[str]:
    return [str(x) for x in (v if isinstance(v, list) else [v] if v else [])]


def _who(r: dict) -> list[str]:
    return _ids(r.get("approved_by"))


def kind_problems(root: pathlib.Path, recs: list[dict], prefix: str, n: int, doc_id: str | None, rels: list[str],
                  people: dict | None = None, base: str = "", target: str = "") -> list[tuple[bool, str]]:
    """2 版目からの改版の記録の欠けと食い違いを (作業中もエラーにするか, 文) で返す。記録が無い・種別や理由や承認者が無い・
    内容の改訂を発注元が承認していない・誤字・体裁だけと書いた版に行や数字・ID の差がある（これは認めない）。
    道具は黙ってどちらかの種別に決めない。people: 人の ID → 行（side で発注元かを見る）。base: 前の版のタグ（差を見る）。"""
    if n < 2:
        return []
    name = f"{prefix}/v{n}"
    ents = _entries(recs, prefix, n, doc_id)
    if not ents:
        return [(False, f"{name} の改版の記録が無い。{DECIDER}が改訂の種別（kind: {KIND_CONTENT} か {KIND_TYPO}）・理由（reason）・承認者（approved_by）を書く")]
    out = []
    for r in ents:
        kind = str(r.get("kind") or "")
        if kind not in KINDS:
            out.append((False, f"{name} の改版の記録に改訂の種別（kind: {KIND_CONTENT} か {KIND_TYPO}）が無い。{DECIDER}が決めて書く"))
        if not str(r.get("reason") or "").strip():
            out.append((False, f"{name} の改版の記録に改訂の理由（reason）が無い"))
        if not _who(r):
            out.append((False, f"{name} の改版の記録に承認者（approved_by）が無い"))
        elif kind == KIND_CONTENT:
            sides = [str((people or {}).get(x, {}).get("side") or "") for x in _who(r)]
            if all(sides) and CLIENT_SIDE not in sides:
                out.append((False, f"{name} は内容の改訂なので、承認者は{CLIENT_SIDE}にする（{'・'.join(_who(r))} は{CLIENT_SIDE}でない）"))
    if base and all(str(r.get("kind")) == KIND_TYPO for r in ents):
        for rel in skeleton_changes(root, rels, base, target):
            out.append((True, f"{name} は{KINDS[KIND_TYPO]}としているが、{rel} に行の追加・削除か数字・ID の変更がある。"
                              f"kind: {KIND_CONTENT} にして{CLIENT_SIDE}の承認を取る"))
    return list(dict.fromkeys(out))


def outsiders(recs: list[dict], pp) -> list[tuple[str, str, str]]:
    """承認者・改版者・レビュー者に ID の代わりに直に書いた文字のうち、参画者の表の人も決まった立場も指さない物（表に無い人の名前など）:
    [(版, 欄の名前, 文字)]。未定の語と伏せ字は名前でないので入れない。検査 E4 と、Pages の公開の守り（build_pages.names_gap）が使う。"""
    import kickoff
    said = [(str(r.get("version")), w, x) for r in recs
            for w, ids in [("承認者", _who(r))] + [(w, _ids(c.get(k))) for c in r.get("changes") or [] for k, w in (("by", "改版者"), ("reviewed_by", "レビュー者"))]
            for x in ids]
    return [(v, w, x) for v, w, x in dict.fromkeys(said)
            if not IS_PERSON.fullmatch(x) and kickoff.has_name({"name": x}) and not pp.knows(x)]


PERSON_KEYS = [("by", "改版者"), ("place", "改版した所"), ("reviewed_by", "レビュー者")]
WRONG = "誤り"   # いつもエラー


def people_problems(root: pathlib.Path, recs: list[dict], people: dict | None, release: str | None = None,
                    gate_name: str | None = None) -> list[tuple[str, str]]:
    """改版の記録の人の欠けと誤りを (出し方, 文) で返す。出し方は WRONG（いつもエラー）か E4（作業中は警告・承認の直前はエラー）。
    2 版目からは、改版者・改版した所・レビュー者の抜けと、同じ文書に付く記録の間の承認者の食い違いを言う（誤字・体裁だけの版は
    レビュー者を求めない）。people: 人の ID → 行。空なら、ID が参画者の表に有るかは見ない（直に書いた名前は空でも見る）。"""
    pp = people_mod.People(list((people or {}).values()))
    vers = {(str(r["version"]).split("/")[0], _ver(r["version"])) for r in recs}
    out = []
    for prefix, n in sorted((p, n) for p, n in vers if p in SOURCE_DIRS and n and (not release or p == release)):
        name, ents = f"{prefix}/v{n}", _entries(recs, prefix, n, None)
        changes = [(r, c) for r in ents for c in r.get("changes") or [{}]]
        for r in ents if n > 1 else []:
            of = "・".join(_ids(r.get("docs"))) or f"{prefix} の全部の文書"
            for k, c in enumerate(r.get("changes") or [{}], 1):
                lack = [(key, w) for key, w in PERSON_KEYS if not c.get(key) and not (key == "reviewed_by" and str(r.get("kind")) == KIND_TYPO)]
                if lack:
                    out.append(("E4", f"{name}（{of}）の改版の記録の {k} 件目に、{'・'.join(w for _, w in lack)}が無い。changes の {k} 件目に "
                                      f"{'・'.join(key for key, _ in lack)} を書く（書くまで改版履歴に「{UNSET}」と出る）。"
                                      "名前の分からない人は、参画者の表に役割だけの行を足して、その ID を書く"))
        for x in dict.fromkeys(y for _, c in changes for y in _ids(c.get("by")) + _ids(c.get("reviewed_by")) if not IS_PERSON.fullmatch(y)):
            out.append((WRONG, f"{name} の改版者かレビュー者「{x}」が参画者の ID（SH-…）でない。受け持つ人の ID を書く。道具の名前は書かない"))
        for x in dict.fromkeys(x for _, w, x in outsiders(ents, pp) if w == "承認者"):
            out.append((WRONG, f"{name} の承認者「{x}」が参画者の表に無い。{people_mod.PEOPLE_FILE} にその人の行を足し、approved_by に ID（SH-…）を書く。"
                               "役割で書くなら、表の役割か部署と同じ文字にする（直すまで、文書の承認者は「名前は未確認」と出る）"))
        used = [x for r, c in changes for x in _ids(c.get("by")) + _ids(c.get("reviewed_by")) + _who(r)]
        for x in dict.fromkeys(y for y in used if people and IS_PERSON.fullmatch(y) and y not in people):
            out.append((WRONG, f"{name} の {x} が参画者の表に無い。PJ を抜けた人も行を消さず、参加する期間（period の to）を終わらせる"))
        docs = [(set(_ids(r.get("docs"))), set(_who(r))) for r in ents if _who(r)]
        if any(a != b and (not d or not e or d & e) for i, (d, a) in enumerate(docs) for e, b in docs[i + 1:]):
            out.append(("E4", f"{name} の承認者（approved_by）が、同じ文書に付く記録の間で違う。承認は版に 1 つにする"))
    return out


def _tag(root: pathlib.Path, name: str) -> str:
    """タグがあれば name、無ければ空。"""
    return name if _git(root, "rev-parse", "-q", "--verify", f"refs/tags/{name}") else ""


def doc_problems(root: pathlib.Path, recs: list[dict], prefix: str, latest: int, doc_id: str | None, rels: list[str],
                 people: dict | None, approved: bool) -> list[str]:
    """文書 1 つの、いまの版の改版の記録の問題（render の警告）。latest: 最新の承認の版の番号。
    approved: いまの原本が v{latest} のまま。False なら次の版の案（記録がまだ無いのは作業の途中なので言わない）。
    前の版から原本が変わっていない文書は見ない。"""
    root = pathlib.Path(root)
    n = latest if approved else latest + 1
    if n < 2:
        return []
    base = _tag(root, f"{prefix}/v{n - 1}")
    target = f"{prefix}/v{latest}" if approved else ""
    if base and not any(_show(root, base, r) != _show(root, target, r) for r in rels):
        return []
    if not approved and not _entries(recs, prefix, n, doc_id):
        return []
    return [m for _, m in kind_problems(root, recs, prefix, n, doc_id, rels, people, base, target)]


SOURCE_DIRS = {"req": ["docs/01-requirements"], "spec": ["docs/01-requirements", "docs/02-design", "specs"]}


def gate_problems(root: pathlib.Path, recs: list[dict], people: dict | None, release: str | None,
                  gate_name: str | None = None) -> list[tuple[bool, str]]:
    """改版の記録の欠けと食い違い（spec_check の E4。(作業中もエラーにするか, 文)）。2 版目からの記録を全部見る。
    release と gate_name（承認の直前）なら、その版は記録が無いことも言い、今の原本を前の版と比べる。"""
    root = pathlib.Path(root)
    gate = (gate_name.split("/")[0], _ver(gate_name)) if release and gate_name else None
    vers = {(str(r["version"]).split("/")[0], _ver(r["version"])) for r in recs}
    if gate and gate[1]:
        vers.add(gate)
    out = []
    for prefix, n in sorted((p, n) for p, n in vers if p in SOURCE_DIRS and n and n > 1 and (not release or p == release)):
        base = _tag(root, f"{prefix}/v{n - 1}")
        target = "" if (prefix, n) == gate else _tag(root, f"{prefix}/v{n}")
        rels = []
        if base:
            dirs = SOURCE_DIRS[prefix]
            changed = (_git(root, "-c", "core.quotepath=false", "diff", "--name-only", base, *([target] if target else []), "--", *dirs) or [])
            if not target:
                changed += _git(root, "-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard", "--", *dirs) or []
            rels = [r for r in dict.fromkeys(changed) if r.endswith((".yaml", ".yml"))]
        out += kind_problems(root, recs, prefix, n, None, rels, people, base, target)
    return out


def _names(ids: list[str], name_of, key: str = "") -> str:
    """人の並びを名前に。承認者だけは、前からの記録の役割の名前（参画者の表の人を指す文字）を書いたまま出す（people.People.byname）。
    改版者とレビュー者の ID でない文字と、表に無い人の名前は出さない（道具の名前や、表の印の外の名前が文書に出るため。検査 E4 が止める）。"""
    show = lambda x: x if not name_of else name_of(x) if key == "approver" or IS_PERSON.fullmatch(x) else people_mod.NO_NAME   # noqa: E731
    return "、".join(dict.fromkeys(show(x) for x in ids)) or UNSET


def _joined(entries: list[dict], key: str) -> str:
    return "。".join(dict.fromkeys(str(r[key]).strip().rstrip("。") for r in entries if r.get(key)))


def _changes(entries: list[dict]) -> list[dict]:
    """版の記録から、直した件（改版者と改版した所の組）を書いた順に並べる。changes の無い前からの記録は、合わせて 1 件にする。"""
    typo = bool(entries) and all(str(r.get("kind")) == KIND_TYPO for r in entries)
    made = [{**c, "typo": str(r.get("kind")) == KIND_TYPO} for r in entries for c in r.get("changes") or []]
    text = _joined(entries, "summary")
    if not made:
        return [{"summary": text, "typo": typo}]
    if text:   # 版の概要と両方あれば、最初の行の頭に出す
        made[0] = {**made[0], "summary": "。".join(x for x in (text, str(made[0].get("summary") or "").strip()) if x)}
    return made


def _version_rows(version: str, date: str, approved: bool, entries: list[dict], name_of, git_note: str = "") -> list[dict]:
    """版 1 つの行。直した件ごとに 1 行で、版・日付・承認者はどの行も同じ（承認は版に 1 つ）。
    2 版目からは概要の頭に改訂の種別を出す（発注元が、自分の承認を通った版かを見分ける）。版の理由と原本の変更の数は最初の行だけ。"""
    first = (_num("x/" + version) or 1) == 1
    kinds = [] if first else list(dict.fromkeys(KINDS[str(r["kind"])] for r in entries if str(r.get("kind")) in KINDS))
    head = f"（{'・'.join(kinds)}）" if kinds else ""
    reason = "" if first else _joined(entries, "reason")
    approvers = [x for r in entries for x in _who(r)]
    out = []
    for i, c in enumerate(_changes(entries)):
        tail = (f"（理由: {reason}）" if reason and i == 0 else "") + (git_note if i == 0 else "")
        out.append({"version": version, "date": date, "approved": approved,
                    "place": str(c.get("place") or "").strip() or (WHOLE if first else UNSET),
                    "summary": head + (str(c.get("summary") or "").strip().rstrip("。") or UNSET) + tail,
                    "ids": {"author": _ids(c.get("by")), "reviewer": _ids(c.get("reviewed_by")), "approver": approvers}})
        out[-1].update({k: _names(v, name_of, k) for k, v in out[-1]["ids"].items()})
        if c.get("typo") and not c.get("reviewed_by"):
            out[-1]["reviewer"] = NO_REVIEW
    return out


BYLINE = [("author", "作成者"), ("reviewer", "レビュー者"), ("approver", "承認者")]   # 表紙に出す人と見出し


def byline(revs: list[dict], pp) -> list[tuple[str, str]]:
    """表紙（この文書について）の人: [(見出し, 名前（所属）)]。原本に別に書かせず、改版履歴の行から引く。
    作成者は初版の改版者、レビュー者と承認者はいまの版の行の人。pp: people.People。版の行が無ければ空。"""
    if not revs:
        return []
    out = []
    for k, head in BYLINE:
        made = [r for r in revs if r["version"] == revs[0 if k == "author" else -1]["version"]]
        ids = [x for r in made for x in r["ids"][k]]
        out.append((head, _names(ids, pp.with_org, k) if ids else NO_REVIEW if all(r[k] == NO_REVIEW for r in made) else UNSET))
    return out


def not_in_ledger(revs: list[dict], log: list[dict], pp) -> list[tuple[str, str]]:
    """改版履歴のレビュー者のうち、レビュー記録表の同じ版で「レビュー」をした人にいない人: [(版, 名前)]。
    log: 記録表の行（version・person・work）。その版の記録が無ければ言わない。記録表にだけいる人も言わない（レビューには何人も出るため）。"""
    seen: dict[int, set] = {}
    for x in log:
        n = _num("x/" + str(x.get("version") or "").strip())
        if n and str(x.get("work") or "").strip() == "レビュー" and x.get("person"):
            seen.setdefault(n, set()).add(re.sub(r"\s+", "", str(x["person"])))
    out = [(r["version"], pp.byname(i)) for r in revs for i in r["ids"]["reviewer"]
           if seen.get(_num("x/" + r["version"])) and not pp.known_as(i) & seen[_num("x/" + r["version"])]]
    return list(dict.fromkeys(out))


def _date(entries: list[dict], fallback: str) -> str:
    return next((str(r["date"]) for r in entries if r.get("date")), fallback)


def rows(root: pathlib.Path, doc_id: str, prefix: str, rels: list[str], working: tuple[str, str] | None,
         today: str, name_of=None, recs: list[dict] | None = None) -> list[dict]:
    """改版履歴の行（古い順。同じ版の中は書いた順）。COLUMNS の列と approved: bool。直した件ごとに 1 行。

    prefix: 承認のタグの頭（req・spec）。rels: この文書の原本（root からの相対パス）。
    working: (版, 状態) = render.doc_version の結果。状態が「作成中」なら承認前の行を足す。
    name_of: 人の ID → 名前（people.People.byname）。recs: 読んだ改版の記録（省くと load。壊れていれば Broken）。"""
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
            out += _version_rows(f"v{_num(t)}", _date(ents, tag_date), True, ents, name_of, f"〔原本の変更 {n} 件〕" if n else "")
        prev = t
    if working and working[1] == "作成中":
        n = _num("x/" + working[0]) or (_num(tags[-1]) + 1 if tags else 1)
        ents = _entries(recs, prefix, n, doc_id)
        out += _version_rows(working[0], _date(ents, today), False, ents, name_of)
    # 承認のタグの無い版の記録（ハーネスを入れる前の版など）は、記録のとおりに足す
    have = {r["version"].rstrip("案") for r in out}
    for n in dict.fromkeys(_num(r["version"]) for r in recs if str(r["version"]).split("/")[0] == prefix):
        ents = _entries(recs, prefix, n, doc_id) if n is not None else []
        if not ents or f"v{n}" in have:
            continue
        if working and _num("x/" + working[0]) is not None and n > _num("x/" + working[0]):
            continue   # これから先の版の記録は出さない
        out += _version_rows(f"v{n}", _date(ents, ""), True, ents, name_of)
    out.sort(key=lambda r: _num("x/" + r["version"].rstrip("案")) or 0)
    return out


NONE_YET = "改版の記録はまだ無い"   # 版が無いときの表の升（客先が読むので、文書の状態だけを書く）
EMPTY = [[NONE_YET if k == "summary" else "—" for k, *_ in COLUMNS]]   # 版が無いときの表の行


def table_rows(revs: list[dict]) -> list[list[str]]:
    """表の行（COLUMNS の順）。承認前の版は版の「案」で分かる（承認の前後で他の欄の形を変えない。--check のため）。"""
    return [[r[k] or "—" for k, *_ in COLUMNS] for r in revs]


def lead(revs: list[dict]) -> str:
    """改版履歴の頁の冒頭の文。"""
    if not revs:
        return f"初版の承認前のため、{NONE_YET}。"
    last = revs[-1]["version"] if isinstance(revs[-1], dict) else revs[-1][0]   # 行の辞書か、表の行（table_rows）
    return (f"この文書の版の移り変わり。いまの版は {last}（「案」が付く版は承認の前）。"
            "変更の概要と、改版者・レビュー者・承認者は案件の改版の記録から、版と日付は承認の記録から作った。")
