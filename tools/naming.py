#!/usr/bin/env python3
"""名前の決まり（オーナー指摘 102。2026-12-20）: 業務・業務の区分・機能・画面・帳票・バッチ・外部 IF の名前は、
業務で使う用語の複合名詞（受注受付・受注確認・出荷指示・在庫引当・請求締め）で付ける。
文（「注文を受ける」「〜を登録する」）や「〜の〜」の言い換え（「受注の受け付け」）にしない。説明の文は今の平易な書き方のまま。

処理・確認・状態の呼び名も業務の漢語にする（2026-12-21）: 「販売許可の確かめ」→ 販売許可確認、「与信比べ」→ 与信確認、
状態「請求した」→ 請求確定、「出荷済み」→ 出荷済。和語と漢語の対の表は templates/standards/naming.yaml。
  T4      名前（下の条件）
  T4.状態 状態の値（states・enum の値）が「〜した」「〜ている」の形か「を」を含む・「済み」で終わる
  T4.文   原本の文が、処理・確認を和語の名詞で呼んでいる（原本ごとに 1 件にまとめる）。動詞の形と「」の中（引用）は見ない

spec_check の T4（警告）がこのモジュールを使う。誤検出を少なくするため、次のどれかに当たる名前だけを示す:
  - 文になっている: 「を」を含む・「する」「します」「した」「できる」で終わる
  - 「A の B」で B が動作の名詞（受け付け・確かめ・指示・登録・引き当て・締め…）で A が 1 語（漢字・カタカナ・英数だけ）
    → 「A + B の複合名詞」を案に出す
  - 「A の B」で A も B も 1 語（名詞どうし。合わせて 10 字まで）→ 「AB」を案に出す（出荷の実績 → 出荷実績）
  - 「の」を除いた名前（か「A の B」の「AB」）が用語集の用語にある
  - 和語の名詞（与信比べ・入力の確かめ）を含む → 対の表の漢語を案に出す
用語集の用語（term）も同じ決まりで見る（名前に使う用語は用語集にあること）。
末尾の括弧書き（「（見本）」「（2 回目）」）は外して見て、案の後ろに戻す。

  python tools/naming.py 受注の受け付け 出荷の指示     # 案を出す（確かめ用）
  python tools/naming.py migrate-sumi [--check] [--root DIR]   # 案件が持つ台帳と一覧の「〜済み」を「〜済」に書き換える
"""
from __future__ import annotations

import os
import pathlib
import re
import sys

import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
RULES = "templates/standards/naming.yaml"
# 動詞の活用の続き（これが続けば名詞で呼んでいない。「確かめなど」「確かめまで」は名詞）
VERB_TAIL = r"(?!る|た|て|れ|ず|な(?!ど)|よう|ま(?!で)|られ|合)"
NOUN_HEAD = r"[一-龥々ァ-ヶーA-Za-z0-9]"
# 前に付いても処理の対象でない 1 字（「後の突き合わせ」→「後照合」にしない）
NOT_OBJECT = {"後", "前", "時", "際", "中", "次", "今", "人", "毎"}
STATE_EDGE = re.compile(r"^[（(].*[）)]$")   # （始まり）（終わり）
ENUM_RE = re.compile(r"^enum\((.*)\)$")


def load_rules(root: pathlib.Path | None = None) -> dict:
    """案件に表があればそれ、無ければ道具と一緒に配る表。"""
    p = pathlib.Path(root) / RULES if root else None
    if p is None or not p.exists():
        p = HERE / RULES
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {"words": d.get("words") or [], "states": d.get("states") or {}, "allow": [str(x) for x in d.get("allow") or []]}


DEFAULT_RULES = load_rules()


def _word_forms(rules: dict) -> dict[str, str]:
    """和語の表記 → 案（to の先頭）。"""
    out = {}
    for w in rules.get("words") or []:
        for f in w.get("forms") or [w.get("word")]:
            if f and w.get("to"):
                out[str(f)] = str(w["to"][0])
    return out


def text_hits(text: str, rules: dict = DEFAULT_RULES) -> list[tuple[str, str]]:
    """文の中で処理・確認を和語の名詞で呼んでいる所 → [(言い方, 案)]。「」の中（引用）は呼び出し側で外す。"""
    forms = _word_forms(rules)
    if not forms or not isinstance(text, str):
        return []
    words = "|".join(sorted(map(re.escape, forms), key=len, reverse=True))
    pat = re.compile(rf"(?:(?P<head>{NOUN_HEAD}{{1,8}})(?P<no>の)?)?(?P<word>{words}){VERB_TAIL}")
    out = []
    for m in pat.finditer(text):
        head, word = m.group("head") or "", m.group("word")
        start = m.start()
        if head in NOT_OBJECT:
            head, start = "", m.start("word")
        after = text[m.end(): m.end() + 1]
        before = text[: m.start("word")][-1:]
        if not head and not m.group("no"):   # 前に名詞が無いときは、後ろの助詞（の・は・が・を・に・で）で名詞と分かるものだけ
            if before in ("を", "と") or after not in ("の", "は", "が", "を", "に", "で"):
                continue
        elif not m.group("no") and after in ("、",):   # 「毎朝突き合わせ、」は動詞の連用中止
            continue
        phrase = text[start: m.end()]
        if phrase in rules.get("allow", []) or word in rules.get("allow", []):
            continue
        out.append((phrase, head + forms[word]))
    return out


def state_form(value, rules: dict = DEFAULT_RULES) -> list[str] | None:
    """状態の値が業務の名詞でなければ案のリスト（案が作れなければ空）。合えば None。"""
    v = str(value or "").strip()
    st = rules.get("states") or {}
    if not v or STATE_EDGE.match(v) or v in rules.get("allow", []):
        return None
    fixed = (st.get("values") or {}).get(v)
    if fixed:
        return [str(fixed)]
    if v.endswith("済み"):   # 「出荷済み」→「出荷済」（送り仮名なし。オーナー指示 2026-12-22）
        return [v[:-1]]
    if not (v.endswith("た") or v.endswith("んだ") or v.endswith(("ている", "でいる", "ていない")) or "を" in v):
        return None
    sfx = [str(x) for x in st.get("suffixes") or []]
    stems = st.get("stems") or {}
    head, verb = "", v
    if "を" in v:
        head, verb = v.rsplit("を", 1)
        head = head.replace("の", "")
    if verb.endswith("した"):
        stem = verb[:-2]
    elif verb in stems:
        stem = str(stems[verb])
        if not stem:
            return []
    else:
        return []
    if head:   # 「出荷の指示を送った」→ 目的語（出荷指示）+ 確定・済
        return [head + s for s in sfx]
    return [stem + s for s in sfx] if stem else []

# 動作の名詞 → 複合名詞での書き方（送り仮名を落とす。業務の用語として定着している形）
VERBAL = {
    "受け付け": "受付", "受付け": "受付", "受付": "受付",
    "確かめ": "確認", "確認": "確認",
    "指示": "指示", "登録": "登録", "入力": "入力", "照会": "照会", "承認": "承認", "発行": "発行", "出力": "出力",
    "引き当て": "引当", "引当て": "引当", "引当": "引当",
    "締め": "締め",
    "取り込み": "取込", "取込み": "取込", "取込": "取込",
    "取り消し": "取消", "取消し": "取消", "取消": "取消",
    "払い出し": "払出", "払出し": "払出", "払出": "払出",
    "振り分け": "振分", "振分け": "振分", "振分": "振分",
    "割り当て": "割当", "割当て": "割当", "割当": "割当",
    "消し込み": "消込", "消込み": "消込", "消込": "消込",
    "受け入れ": "受入", "受入れ": "受入", "受入": "受入",
    "問い合わせ": "問合せ", "問合せ": "問合せ",
    "計上": "計上", "更新": "更新", "管理": "管理", "集計": "集計", "作成": "作成", "送信": "送信", "受信": "受信",
    "検索": "検索", "変更": "変更", "削除": "削除", "保守": "保守", "連携": "連携", "確定": "確定", "一覧": "一覧",
    "予約": "予約", "手配": "手配", "返品": "返品", "棚卸": "棚卸", "棚卸し": "棚卸", "見積": "見積", "見積り": "見積",
}
SENTENCE_END = ("する", "します", "した", "できる", "させる", "される")
TAIL_RE = re.compile(r"\s*[（(][^（）()]*[）)]\s*$")
WORD_RE = re.compile(r"^[一-龥々ァ-ヶーA-Za-zＡ-Ｚａ-ｚ0-9]{1,10}$")   # 1 語（漢字・カタカナ・英数だけ。「止まった受注」「営業事務による受注」のような句は見ない）


_IF_NAME = re.compile(r"^(.+?)\s*(からの|への|との)\s*(.+)$")
_IF_DIR = {"からの": "in", "への": "out", "との": "both"}
_PARTY_TAIL = re.compile(r"(システム|EDI|サービス|サイト|基盤|サーバ|アプリ|ツール|銀行|会社|機関)$")


def external_if(fn: dict, parties: tuple = ()) -> dict:
    """外部IF の機能の行 → {party: 相手（分からなければ ""）, dir: in・out・both（書いていなければ None）, rest: 名前の残り}。

    相手は counterpart、無ければ名前の「{相手}からの／への／との」か、末尾の括弧（「出荷指示連携（倉庫管理システム）」。
    システム・銀行などの形か parties にある名前のときだけ）。向きは direction か、名前の「からの／への／との」。推して埋めない。
    """
    name = re.sub(r"\s+", " ", str(fn.get("name") or "")).strip()
    party = str(fn.get("counterpart") or "").strip()
    way = str(fn.get("direction") or "").strip().lower()
    way = way if way in ("in", "out", "both") else None
    rest = name
    m = _IF_NAME.match(name)
    if m:
        party, way, rest = party or m.group(1).strip(), way or _IF_DIR[m.group(2)], m.group(3)
    core, tail = split_tail(rest)
    inner = tail[1:-1].strip()
    if inner and core:
        if not party and (_PARTY_TAIL.search(inner) or inner in parties):
            party = inner
        rest = core.strip()
    return {"party": party, "dir": way, "rest": rest}


def sumi(value) -> str:
    """状態の値の前の書き方（「回答済み」）を今の書き方（「回答済」）にそろえて比べる。案件の既存のデータを読めるようにする。"""
    v = "" if value is None else str(value).strip()
    return v[:-1] if v.endswith("済み") else v


# 同期で配らない（案件が持つ）台帳と一覧。ここの状態の値だけを書き換える（説明の文は変えない。設計の状態の値は T4.状態 で直す）
STATUS_FILES = ("docs/00-project/environments.yaml", "docs/00-project/harness-feedback.yaml")
LISTS_FILE = "docs/lists.yaml"
STATUS_RE = re.compile(r"""^([^#\n]*?\bstatus[ \t]*:[ \t]*["']?[一-龥ぁ-んァ-ヶ]{1,10}?済)み""", re.M)
VALUE_RE = re.compile(r"""(済)み(?=["']?[ \t]*[,\]])""")
OLD_FOLDER = "02.レビュー指摘対応済み"   # 前の既定のフォルダ名（今は「〜済」。pj_manage.DEFAULT_FOLDERS）


def _sumi_lists(text: str) -> tuple[str, int]:
    """lists.yaml の values の値（[a, b] の形と、- の並び）だけを直す。"""
    out, total, indent = [], 0, None
    for line in text.split("\n"):
        code = line.split("#", 1)[0]
        tail = line[len(code):]
        depth = len(code) - len(code.lstrip(" "))
        if indent is not None and code.strip() and not (code.lstrip().startswith("- ") and depth >= indent):
            indent = None
        n = 0
        if "values:" in code:
            head, vals = code.split("values:", 1)
            vals, n = VALUE_RE.subn(r"\1", vals)
            code = head + "values:" + vals
            if not vals.strip():
                indent = depth
        elif indent is not None and code.lstrip().startswith("- "):
            code, n = re.subn(r"""済み(?=["']?[ \t]*$)""", "済", code)
        total += n
        out.append(code + tail)
    return "\n".join(out), total


def migrate_sumi(root: pathlib.Path, write: bool = True) -> list[tuple[str, int]]:
    """案件が持つ台帳（問合せ・環境の記録・汎用版への要望）と一覧（lists.yaml）の「〜済み」を「〜済」に。[(ファイル, 件数)]。"""
    root = pathlib.Path(root)
    base = root / "docs/01-requirements"
    files = [root / f for f in (*STATUS_FILES, LISTS_FILE)] + (sorted(base.rglob("inquiries.yaml")) if base.is_dir() else [])
    done = []
    for p in files:
        if not p.is_file():
            continue
        with open(p, encoding="utf-8", newline="") as f:   # 改行の形を変えない
            text = f.read()
        rel = p.relative_to(root).as_posix()
        new, n = _sumi_lists(text) if rel == LISTS_FILE else STATUS_RE.subn(r"\1", text)
        if n:
            done.append((rel, n))
            if write:
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(new)
    return done


def old_folders(root: pathlib.Path) -> list[tuple[str, bool]]:
    """前の既定の名前のレビューのフォルダ。[(相対パス, 隣に新しい名前のフォルダもあるか)]。"""
    root = pathlib.Path(root)
    out = []
    for here, dirs, _ in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "out")]
        if OLD_FOLDER in dirs:
            out.append(((pathlib.Path(here) / OLD_FOLDER).relative_to(root).as_posix(), OLD_FOLDER[:-1] in dirs))
    return out


def split_tail(name: str) -> tuple[str, str]:
    """末尾の括弧書きを外す（「受注の登録（見本）」→ 「受注の登録」「（見本）」）。"""
    m = TAIL_RE.search(name)
    return (name[: m.start()], name[m.start():].strip()) if m else (name, "")


def advise(name, terms: set[str] | frozenset[str] = frozenset(), rules: dict = DEFAULT_RULES) -> tuple[str, str] | None:
    """名前が決まりに合わなければ (理由, 案) を返す。案が出せないときは案を空にする。合えば None。"""
    if not isinstance(name, str) or not name.strip():
        return None
    core, tail = split_tail(name.strip())
    core = core.strip()
    if not core:
        return None
    if "を" in core or core.endswith(SENTENCE_END):
        return "文（「〜を〜」「〜する」）になっている", ""
    for w, to in _word_forms(rules).items():
        if w in core and core not in rules.get("allow", []):
            m = re.fullmatch(rf"({NOUN_HEAD}*)の?{re.escape(w)}", core)   # 「A の比べ」「A比べ」だけ案を作る（句は人が決める）
            return "処理・確認の呼び名が和語", (m.group(1) + to + tail) if m else ""
    if "の" not in core:
        return None
    flat = core.replace(" の ", "の").replace(" ", "")
    joined = flat.replace("の", "")
    if joined in terms:
        return "用語集の用語を「の」で言い換えている", joined + tail
    parts = flat.split("の")
    for i in range(len(parts) - 1):
        a, b = parts[i], parts[i + 1]
        if a + b in terms:
            return "用語集の用語を「の」で言い換えている", "の".join(parts[:i] + [a + b] + parts[i + 2:]) + tail
    if len(parts) == 2:
        a, b = parts
        if b in VERBAL and WORD_RE.match(a):
            return "「〜の〜」の言い換え", a + VERBAL[b] + tail
        if WORD_RE.match(a) and WORD_RE.match(b) and len(a + b) <= 10:   # 名詞どうし（出荷の実績・契約の単価）
            return "「〜の〜」の言い換え", a + b + tail
    return None


REQ_TARGETS = {   # 要件の原本: ファイル → [(行の並びの項目, 人が読む種類)]
    "business-requirements.yaml": [("processes", "業務")],
    "functional-requirements.yaml": [("items", "機能"), ("screens", "画面")],
}
DESIGN_TARGETS = {
    "functions.yaml": "機能", "screens.yaml": "画面", "batches.yaml": "バッチ", "reports.yaml": "帳票", "interfaces.yaml": "外部 IF",
}
KIND_OF_FN = {"帳票": "帳票", "外部IF": "外部 IF", "外部 IF": "外部 IF", "データ": "データ"}


def _rows(doc, key: str) -> list[dict]:
    rows = doc.get(key) if isinstance(doc, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def named(repo) -> list[tuple[str, str, str, str]]:
    """名前の決まりを当てる行: (ファイル, 種類, 何の名前か〈ID〉, 名前)。業務の区分（phases）と画面の短い名前（label）も見る。"""
    out = []
    for fname, targets in REQ_TARGETS.items():
        doc = repo.r(fname)
        for key, kind in targets:
            for r in _rows(doc, key):
                k = KIND_OF_FN.get(str(r.get("kind") or ""), kind) if key == "items" else kind
                out.append((repo.rp(fname), k, str(r.get("id") or ""), r.get("name")))
                if key == "screens" and r.get("label") and r.get("label") != r.get("name"):
                    out.append((repo.rp(fname), "画面の短い名前", str(r.get("id") or ""), r.get("label")))
                if key == "processes":
                    for ph in _rows(r, "phases"):
                        out.append((repo.rp(fname), "業務の区分", f"{r.get('id')} の {ph.get('id') or ''}".strip(), ph.get("name")))
    bdoc = repo.r("business-requirements.yaml")
    ov = bdoc.get("overview") if isinstance(bdoc, dict) else None   # 業務全体図の札（渡すもの）
    for ln in _rows(ov, "links"):
        out.append((repo.rp("business-requirements.yaml"), "渡すもの", "", ln.get("what")))
    for t in _rows(repo.r("glossary.yaml"), "items"):   # 名前に使う用語そのもの
        out.append((repo.rp("glossary.yaml"), "用語", str(t.get("id") or ""), t.get("term")))
    for fname, kind in DESIGN_TARGETS.items():
        for r in _rows(repo.d(fname), "items"):
            out.append((repo.dp(fname), kind, str(r.get("id") or ""), r.get("name")))
    return out


def glossary_terms(repo) -> set[str]:
    return {str(t.get("term")).strip() for t in _rows(repo.r("glossary.yaml"), "items") if t.get("term")}


def _enum_values(type_text) -> list[str]:
    m = ENUM_RE.match(str(type_text or "").strip())
    return [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []


def _transition_values(states) -> list[str]:
    if not isinstance(states, dict):
        return []
    vals = [str(x) for x in states.get("order") or [] if x]
    for t in states.get("transitions") or []:
        if isinstance(t, dict):
            vals += [str(t[k]) for k in ("from", "to") if t.get(k)]
    return list(dict.fromkeys(vals))


def _typed(node) -> list[str]:
    """原本のどこかにある type: enum(...) の値（画面の項目・外部 IF の項目）。"""
    out = []
    if isinstance(node, dict):
        out += _enum_values(node.get("type"))
        for v in node.values():
            out += _typed(v)
    elif isinstance(node, list):
        for v in node:
            out += _typed(v)
    return out


def state_owners(repo) -> list[tuple[str, str, list[str]]]:
    """(原本, 何の状態か, 値)。状態を決める所（業務・エンティティ）が先。画面と外部 IF の値は、そこに無いものだけ。"""
    out = []
    for bp in _rows(repo.r("business-requirements.yaml"), "processes"):
        vals = _transition_values(bp.get("states"))
        if vals:
            of = (bp.get("states") or {}).get("of") or bp.get("name")
            out.append((repo.rp("business-requirements.yaml"), f"業務 {bp.get('id')}（{of}）の状態", vals))
    for eid, e in repo.entities.items():
        where = e.get("_file") or eid
        vals = _transition_values(e.get("states"))
        if vals:
            out.append((where, f"{eid}（{e.get('name')}）の状態", vals))
        for a in e.get("attributes") or []:
            ev = _enum_values(a.get("type")) if isinstance(a, dict) else []
            if ev:
                out.append((where, f"{eid}（{e.get('name')}）の{a.get('name')}", ev))
    seen = {v for _, _, vals in out for v in vals}
    late = [(s.get("_file") or sid, f"画面 {sid}", _typed(s)) for sid, s in repo.screens.items()]
    late += [(repo.dp(n), n, _typed(repo.d(n))) for n in ("screens.yaml", "interfaces.yaml")]
    for where, label, vals in late:
        vals = [v for v in dict.fromkeys(vals) if v not in seen]
        if vals:
            seen.update(vals)
            out.append((where, f"{label} の項目", vals))
    return out


def check_state_values(repo, rep, rules: dict) -> None:
    done: set[tuple[str, str]] = set()
    for where, label, vals in state_owners(repo):
        bad = []
        for v in vals:
            ideas = state_form(v, rules)
            if ideas is None or (where, v) in done:
                continue
            done.add((where, v))
            bad.append(f"{v}→{'・'.join(ideas)}" if ideas else v)
        if bad:
            rep.warn("T4.状態", where, f"{label}の値が業務の名詞の形でない（{'、'.join(bad)}）。動詞の形は〜確定・〜済、「済み」は「済」にする。"
                                       "状態を変えるときは、決定表・遷移・画面・テストの同じ値も直す")


SKIP_TEXT_FILES = {"rfp-items.yaml", "requests.yaml", "intake.yaml", "inquiries.yaml", "glossary.yaml"}   # 客の言葉の引用と、避ける言い方の一覧
SKIP_TEXT_KEYS = {"avoid", "customer_terms", "quote"}
QUOTE_RE = re.compile(r"「[^「」]*」")


def _strings(node, key=None):
    if isinstance(node, dict):
        for k, v in node.items():
            if k not in SKIP_TEXT_KEYS and k != "_file":
                yield from _strings(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, key)
    elif isinstance(node, str):
        yield node


def text_sources(repo) -> list[tuple[str, list[str]]]:
    """(原本, 文のリスト)。要件と設計の原本・詳細の YAML・受け入れのシナリオ。"""
    out = [(repo.rp(n), list(_strings(d))) for n, d in repo.req.items() if n not in SKIP_TEXT_FILES]
    out += [(repo.dp(n), list(_strings(d))) for n, d in repo.design.items() if n not in SKIP_TEXT_FILES]
    out += [(x.get("_file") or i, list(_strings(x))) for group in (repo.entities, repo.rules, repo.screens) for i, x in group.items()]
    for f in repo.features:
        lines = [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith(("#", "@"))]
        out.append((str(f.relative_to(repo.root)), lines))
    return out


def check_text(repo, rep, rules: dict) -> None:
    for where, texts in text_sources(repo):
        found: dict[tuple[str, str], int] = {}
        for t in texts:
            for hit in text_hits(QUOTE_RE.sub("", t), rules):
                found[hit] = found.get(hit, 0) + 1
        if found:
            rows = sorted(found.items(), key=lambda kv: -kv[1])
            shown = "、".join(f"{p}→{i} {n} か所" for (p, i), n in rows[:8]) + ("、ほか" if len(rows) > 8 else "")
            rep.warn("T4.文", where, f"文の中の処理・確認の呼び名が和語（{shown}）。業務の漢語にする（合わせて {sum(found.values())} か所）")


def check(repo, rep) -> None:
    """spec_check の T4（警告）。同じ ID の同じ名前は 1 回だけ示す（要件と設計で同じ機能の名前を持つため）。"""
    rules = load_rules(getattr(repo, "root", None))
    terms = glossary_terms(repo)
    seen: set[tuple[str, str]] = set()
    for where, kind, rid, name in named(repo):
        r = advise(name, terms, rules)
        if r is None or (rid, name) in seen:
            continue
        seen.add((rid, name))
        why, idea = r
        who = f"{kind}「{name}」" + (f"（{rid}）" if rid else "")
        if idea:
            core = split_tail(idea)[0]
            note = "用語集にある" if core in terms else f"用語集に「{core}」が無い。業務の用語なら足す"
            rep.warn("T4", where, f"{who}: {why}。業務用語の複合名詞「{idea}」にする（{note}）")
        else:
            rep.warn("T4", where, f"{who}: {why}。名前は業務用語の複合名詞（「受注受付」の形）にし、文は説明の欄に書く")
    check_state_values(repo, rep, rules)
    check_text(repo, rep, rules)


def _migrate(argv: list[str]) -> int:
    check = "--check" in argv
    root = pathlib.Path(argv[argv.index("--root") + 1]) if "--root" in argv else HERE
    done = migrate_sumi(root, write=not check)
    for rel, n in done:
        print(f"{rel}: {n} 件")
    total = sum(n for _, n in done)
    print(f"migrate-sumi: {total} 件" + ("（書き換えていない。--check を外すと書き換える）" if check and total else "を書き換えた" if total else "（前の「済み」は無い）"))
    return 1 if check and total else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["migrate-sumi"]:
        return _migrate(argv[1:])
    for n in argv:
        r = advise(n)
        print(f"{n}: " + ("合う" if r is None else f"{r[0]}" + (f" → {r[1]}" if r[1] else "")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
