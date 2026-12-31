"""methods — 方法の台帳（MT-）の検査・状態の計算・頁と担当の定義の節の生成（backlog 250）。

分野の実務の方法を出典つきで 1 か所に持ち、担当の定義・点検表・検査がその ID を引く。方法が当たっているかは
人が宣言せず、方法の「求めること」の項目ごとに、確かめる検査（check-levels.yaml の番号）と、その番号が出ることを
わざと崩した見本で確かめる単体テスト（sample）があるかから、この道具が計算する。

  台帳      templates/standards/methods.yaml（sources: 出典の一覧 / methods: 方法 / customs: 出典の無い慣習 / no_method）
  凍結      templates/standards/methods-baseline.yaml（台帳を入れた時点の担当・点検表・観点・検査の番号。ME4 を掛けない）
  頁        汎用版の docs/methods.md と docs/sources.md（このファイルから作る。手で直さない）
  担当の節  .claude/agents/*.md の「## 方法（…）」の節（このファイルから作る。手で直さない）

  uv run python tools/methods.py --check [--json]   # ME1〜ME10（エラーがあれば 1 で終わる）
  uv run python tools/methods.py sync              # 頁と担当の定義の節を作り直す
  uv run python tools/methods.py status [MT-…]     # 計算した状態
  uv run python tools/methods.py status --gaps     # 当て率を上げる候補（分ける項目・足す見本・backlog ごとの上がり）

状態の計算: 項目のすべてが数えられる確かめを持てば 当てた、1 つ以上なら 一部、0 なら 未。台帳に書けるのは
当てない（reason）と 置き換え（superseded_by）だけ。数えられる確かめ = check なら番号が表に在り、sample のテストが在って
その番号と assert を持つ（テスト自体は CI が回すので、番号が出なければ CI が落ちる）。field を持つ項目は、その欄が空の原本に
在るときだけ数える（ME8 のうち「欄が無ければ数えない」の側。欄を足す PR で残りを入れる）。

  ME1 台帳の形（必須の項目・ID の形・重なり・消した ID・状態を手で書いた）        エラー
  ME2 applied_to の先が無い・行番号で指している                                  エラー
  ME3 verified_by の先が無い・sample が無いかその番号を確かめていない              エラー
  ME4 凍結の後に足した担当・点検表・観点・検査が、方法の ID も no_method の区分も持たない  エラー
  ME5 担当の定義の節が台帳から作ったものと違う・台帳に無い MT- の ID を書いた        エラー
  ME6 本文未確認か転載だけの出典に依る方法を 一部 に留めた                          情報
  ME7 見直しの日が 1 年より前・出典の期限切れ                                        警告
  ME8 転載・事例の値を既定にした・慣習に既定の値がある（エラー）／欄が無く数えない（情報）
  ME9 出典の一覧の形（種別・実務の記事の書き手）・引かれない出典・無い出典を引いた・頁が台帳と違う  エラー
  ME10 plan が「済」「未（番号）」「足さない（理由）」の形でない・状態や backlog と合わない  エラー

実務の記事（kind: practitioner）は方法の practice.articles と慣習の seen_in から引く。1 本を決まりにしない。
別々の書き手（会社は publisher、個人は writer の番号）の記事が 2 本以上あれば、頁に「実務で広く見られる」と出す（道具が数える）。
"""
from __future__ import annotations

import argparse
import ast
import datetime
import functools
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import source_yaml as yaml  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
LEDGER = "templates/standards/methods.yaml"
BASELINE = "templates/standards/methods-baseline.yaml"
LEVELS = "templates/standards/check-levels.yaml"
AGENTS = ".claude/agents"
CHECKLISTS = "templates/checklists"
VIEWPOINTS = ".claude/skills/review/references/viewpoints.md"
BLANK = "templates/blank/原本"

# ID の形は tools/id_shapes.py に置く（方法の ID は移行の MT-数字 と別の種類。ほかの形はその中を読まない）
DOMAINS = id_shapes.METHOD_DOMAINS
ID_RE = re.compile(id_shapes.METHOD_FORMAT + "$")
ANY_ID_RE = id_shapes.METHOD_RE
SRC_RE = re.compile(id_shapes.SOURCE_FORMAT + "$")
CUSTOM_RE = re.compile(id_shapes.CUSTOM_FORMAT + "$")
APPLIED, PARTLY, NOT_YET, NOT_APPLIED, SUPERSEDED = "当てた", "一部", "未", "当てない", "置き換え"
COMPUTED = (APPLIED, PARTLY, NOT_YET)
BODY = ("読んだ", "一部", "未確認")
COPY = ("原本", "著者の頁", "第三者の転載")
# 出典の種別: 規格 / 公的な手引き・方法の原典 / 実務の記事（1 社・1 人の実例）/ 慣習（出典なし）
KINDS = ("standard", "public-guide", "practitioner", "custom")
AUTHOR_KINDS = ("会社の技術ブログ", "個人")
WRITER_RE = re.compile(id_shapes.WRITER_FORMAT + "$")   # 個人の書き手は名前・ハンドルを載せず、台帳の中の番号で別々かを数える
STANCES = ("supports", "differs", "related")   # 慣習と同じことを言う / 別のやり方・別の値 / 関係するだけ
WIDE = 2   # 別々の書き手の記事がこの数以上同じことを言えば「実務で広く見られる」
TARGET_KINDS = ("agent", "checklist", "schema", "viewpoint", "tool")
VERIFY_KINDS = ("check", "test", "measure")
VALUE_FROM = ("出典", "転載", "事例", "PJ")
NO_METHOD = ("内部の整合", "汎用版の作りの決め", "オーナー指摘")
LINE_REF = re.compile(r"(:\d+(-\d+)?$|#L\d+|\bline\s*\d+|\d+\s*行目)")
SECTION = "## 方法（tools/methods.py sync が台帳から作る。手で直さない）"
STALE_DAYS = 365


class Report:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, level: str, code: str, where: str, msg: str) -> None:
        self.items.append({"level": level, "code": code, "where": where, "msg": msg})

    def err(self, code, where, msg):
        self.add("error", code, where, msg)

    def warn(self, code, where, msg):
        self.add("warn", code, where, msg)

    def info(self, code, where, msg):
        self.add("info", code, where, msg)

    @property
    def errors(self):
        return [i for i in self.items if i["level"] == "error"]

    def codes(self, level: str | None = None) -> set[str]:
        return {i["code"] for i in self.items if level is None or i["level"] == level}


_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)   # 台帳は大きいので、在れば C の読み手を使う（結果は同じ）


def _yaml(p: pathlib.Path):
    return yaml.load(p.read_text(encoding="utf-8"), Loader=_LOADER) if p.exists() else None


def _list(v) -> list:
    return v if isinstance(v, list) else ([] if v in (None, "") else [v])


def _date(v):
    if isinstance(v, datetime.date):
        return v
    try:
        return datetime.date.fromisoformat(str(v))
    except ValueError:
        return None


def generic(root: pathlib.Path) -> bool:
    """汎用版のリポジトリの payload/ で回しているか（案件のリポジトリには bin/ が無い）。"""
    return root.name == "payload" and (root.parent / "bin/sync_projects.py").exists()


# ---------------------------------------------------------------- 読む
class Ctx:
    """台帳と、台帳が指す先（検査の表・担当・点検表・観点・テスト）を読んだもの。"""

    def __init__(self, root: pathlib.Path) -> None:
        self.root = pathlib.Path(root)
        self.ledger = _yaml(self.root / LEDGER) or {}
        self.baseline = _yaml(self.root / BASELINE) or {}
        self.level_rows = (_yaml(self.root / LEVELS) or {}).get("levels") or {}
        self.levels = set(self.level_rows)
        self.methods = [m for m in _list(self.ledger.get("methods")) if isinstance(m, dict)]
        self.by_id = {m.get("id"): m for m in self.methods}
        self.sources = {s.get("id"): s for s in _list(self.ledger.get("sources")) if isinstance(s, dict)}
        self._tests: dict[str, dict[str, str]] = {}

    # 先の在る・無い（1 回の検査の中では変わらないので覚えておく）
    def agents(self) -> set[str]:
        return {p.stem for p in (self.root / AGENTS).glob("*.md")}

    @functools.cached_property
    def _checklists(self) -> dict[str, set[str]]:
        out = {}
        for p in sorted((self.root / CHECKLISTS).glob("*.yaml")):
            d = _yaml(p) or {}
            out[p.stem] = {str(i.get("id")) for i in _list(d.get("items")) if isinstance(i, dict)}
        return out

    def checklists(self) -> dict[str, set[str]]:
        return self._checklists

    def viewpoints(self) -> set[str]:
        p = self.root / VIEWPOINTS
        out, who = set(), None
        if not p.exists():
            return out
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"## .*（(.+)）", line)
            if m:
                who = [w.strip() for w in m.group(1).split("・")]
                continue
            m = re.match(r"\| ([^|]+?) \|", line)
            if m and who and m.group(1) not in ("観点",) and not m.group(1).startswith("---"):
                out |= {f"{w}#{m.group(1)}" for w in who}
        return out

    def test_funcs(self, rel: str) -> dict[str, str]:
        """テストのファイルの関数の名前 → 本文。"""
        if rel not in self._tests:
            p = self.root / rel
            funcs = {}
            if p.suffix == ".py" and p.exists():
                src = p.read_text(encoding="utf-8")
                for n in ast.walk(ast.parse(src)):
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        funcs[n.name] = ast.get_source_segment(src, n) or ""
            self._tests[rel] = funcs
        return self._tests[rel]

    def has_level(self, code: str) -> bool:
        return code in self.levels or code.split(".")[0] in self.levels


def _schema_has(doc, path: list[str]) -> bool:
    if not path:
        return True
    if isinstance(doc, dict):
        return path[0] in doc and _schema_has(doc[path[0]], path[1:])
    if isinstance(doc, list):
        return any(_schema_has(x, path) for x in doc)
    return False


def blank_has(root: pathlib.Path, ref: str) -> bool:
    """`file.yaml#a.b`（空の原本のファイルの名前とキーのパス）が在るか。"""
    name, _, key = ref.partition("#")
    for p in (root / BLANK).rglob(name.rsplit("/", 1)[-1]):
        if name in p.as_posix() and _schema_has(_yaml(p), [k for k in key.split(".") if k]):
            return True
    return False


def target_exists(ctx: Ctx, kind: str, ref: str) -> bool:
    if kind == "agent":
        return ref in ctx.agents()
    if kind == "checklist":
        f, _, i = ref.partition("#")
        items = ctx.checklists().get(f.removesuffix(".yaml"))
        return items is not None and (not i or i in items)
    if kind == "viewpoint":
        return ref in ctx.viewpoints()
    if kind == "schema":
        return blank_has(ctx.root, ref)
    if kind == "tool":
        f, _, fn = ref.partition("#")
        p = ctx.root / "tools" / f
        if not p.exists():
            return False
        if not fn:
            return True
        tree = ast.parse(p.read_text(encoding="utf-8"))
        return any(isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == fn for n in tree.body)
    return False


# ---------------------------------------------------------------- 状態の計算
def sample_ok(ctx: Ctx, code: str, sample) -> str | None:
    """見本のテストが、その番号を崩した入力で確かめているか。問題があれば理由を返す。"""
    if not sample:
        return "sample（その番号が出ることを確かめるテスト）が無い"
    rel, _, name = str(sample).partition("::")
    if not name or not rel.startswith("tests/"):
        return f"sample の形が `tests/…py::テストの名前` でない（{sample}）"
    body = ctx.test_funcs(rel).get(name)
    if body is None:
        return f"sample のテストが無い（{sample}）"
    if not re.search(r"""["']%s(\.[^"']*)?["']""" % re.escape(code), body) or "assert" not in body:
        return f"sample のテストが {code} を assert していない（{sample}）"
    return None


def verify_ok(ctx: Ctx, v: dict) -> str | None:
    kind, ref = v.get("kind"), str(v.get("ref") or "")
    if kind == "check":
        if not ctx.has_level(ref):
            return f"検査の番号 {ref} が check-levels.yaml に無い"
        return sample_ok(ctx, ref, v.get("sample"))
    if kind == "test":
        rel, _, name = ref.partition("::")
        return None if name and name in ctx.test_funcs(rel) else f"テストが無い（{ref}）"
    if kind == "measure":
        return f"測定（{ref}）の置き場がまだ無い（数えない）"
    return f"確かめの種類 {kind} を知らない（{', '.join(VERIFY_KINDS)}）"


def item_counts(ctx: Ctx, item: dict) -> bool:
    vs = [v for v in _list(item.get("verified_by")) if isinstance(v, dict)]
    if not any(verify_ok(ctx, v) is None for v in vs):
        return False
    field = item.get("field")
    if field:
        return blank_has(ctx.root, str(field)) and any(v.get("kind") == "check" and verify_ok(ctx, v) is None for v in vs)
    return True


def cited(m: dict) -> list[str]:
    s = m.get("source") or {}
    return [s.get("ref")] + _list(s.get("also"))


def capped(ctx: Ctx, m: dict) -> str | None:
    """ME6: 当てたにしない理由（本文未確認・転載だけ）。"""
    if (m.get("source") or {}).get("body") == "未確認":
        return "出典の本文を確かめていない"
    copies = {(ctx.sources.get(r) or {}).get("copy") for r in cited(m) if r}
    if copies and copies <= {"第三者の転載"}:
        return "出典が第三者の転載だけ"
    kinds = {(ctx.sources.get(r) or {}).get("kind") for r in cited(m) if r}
    if kinds and kinds <= {"practitioner", "custom"}:
        return "出典が実務の記事だけ（1 社・1 人の実例）"
    return None


def article_uses(ctx: Ctx, uses, stance: str | None = None) -> tuple[int, int]:
    """（記事の数・別々の書き手の数）。stance を渡せば、その立場の記事だけ数える。"""
    refs = {u.get("ref") for u in _list(uses) if isinstance(u, dict) and (stance is None or u.get("stance") == stance)}
    return len(refs), len({writer(ctx.sources.get(r) or {}) or r for r in refs})


def writer(s: dict) -> str | None:
    """書き手の数え方の鍵。個人は writer の番号、会社は会社名。"""
    return s.get("writer") if s.get("author_kind") == "個人" else s.get("publisher")


def breadth(ctx: Ctx, uses) -> str:
    """慣習の広がり。同じことを言う記事（stance: supports）の書き手の数で決める。"""
    if not _list(uses):
        return "記事なし"
    n, w = article_uses(ctx, uses, "supports")
    dn, _ = article_uses(ctx, uses, "differs")
    tail = f"。別のやり方・別の値の記事 {dn} 本" if dn else ""
    if w >= WIDE:
        return f"実務で広く見られる（同じことを言う記事 {n} 本・書き手 {w}{tail}）"
    if n:
        return f"実例 1 社・1 人（記事 {n} 本{tail}。既定にしない）"
    return f"同じことを言う記事は無い（{f'別のやり方・別の値の記事 {dn} 本' if dn else '関係する記事だけ'}）"


def ask_hint(ctx: Ctx, c: dict) -> str:
    """D4「会社ごとに 1 回聞く」ときに見せる案（既定にしない）。書き手の数は道具が数える。"""
    h = c.get("ask_hint") if isinstance(c, dict) else None
    if not isinstance(h, dict) or not h.get("values"):
        return "出典なし"
    refs = set(_list(h.get("refs")))
    uses = [u for u in _list(c.get("seen_in")) if isinstance(u, dict) and u.get("ref") in refs]
    _, w = article_uses(ctx, uses)
    differs = any(u.get("stance") == "differs" for u in uses)
    return f"{w} 社・人の実例で {h['values']}" + ("（台帳の慣習の値と違う）" if differs else "")


def method_articles(ctx: Ctx, uses) -> str:
    n, w = article_uses(ctx, uses)
    return f"記事 {n} 本・書き手 {w}（どれも 1 社・1 人の実例）" if n else "記事なし"


def status(ctx: Ctx, m: dict) -> tuple[str, int, int, str | None]:
    """（状態・数えた項目・項目の数・当てたにしなかった理由）。"""
    if m.get("status") in (NOT_APPLIED, SUPERSEDED):
        return m["status"], 0, 0, None
    items = [i for i in _list(m.get("requires")) if isinstance(i, dict)]
    n = sum(item_counts(ctx, i) for i in items)
    st = APPLIED if items and n == len(items) else (PARTLY if n else NOT_YET)
    why = capped(ctx, m) if st == APPLIED else None
    return (PARTLY if why else st), n, len(items), why


def coverage(ctx: Ctx) -> tuple[int, int]:
    sts = [status(ctx, m)[0] for m in ctx.methods]
    return sum(s in (APPLIED, PARTLY) for s in sts), sum(s in COMPUTED for s in sts)


def gaps(ctx: Ctx) -> dict:
    """当て率を上げる候補を数で出す（status --gaps）。

    split: 項目の一部だけを確かめる検査（partial）がある項目。covers を 1 つの項目に分けて結べば、その項目が数えられる。
           見本が項目を崩していない（why_not_bound）ものは、見本を足すまで結べないので別に数える。
    backlog: 番号ごとに、その作業で検査を 1 つでも結べば 未 → 一部 になる方法の数（当て率の上がりの上限）と、まだ数えない項目の数。
    """
    split, blocked, by_backlog, unplanned = [], [], {}, []
    for m in ctx.methods:
        st, n, total, _ = status(ctx, m)
        if st not in COMPUTED:
            continue
        for i in _list(m.get("requires")):
            for p in _list((i or {}).get("partial")):
                row = {"method": m["id"], "item": i.get("id"), "ref": p.get("ref"), "covers": p.get("covers"), "missing": p.get("missing"),
                       "gain": int(st == NOT_YET)}
                (blocked if p.get("why_not_bound") else split).append(row)
        if st == NOT_YET and not _list(m.get("backlog")) and not str(m.get("plan") or "").startswith("足さない（"):
            unplanned.append(m["id"])
        for b in _list(m.get("backlog")):
            e = by_backlog.setdefault(b, {"methods": [], "gain": 0, "items": 0})
            e["methods"].append(m["id"])
            e["gain"] += int(st == NOT_YET)
            e["items"] += total - n
    gain_split = len({r["method"] for r in split if r["gain"]})
    gain_all = len({x for e in by_backlog.values() for x in e["methods"] if status(ctx, ctx.by_id[x])[0] == NOT_YET})
    return {"split": split, "blocked": blocked, "backlog": dict(sorted(by_backlog.items())), "gain_split": gain_split,
            "gain_backlog": gain_all, "unplanned": unplanned, "coverage": coverage(ctx)}


def gaps_text(ctx: Ctx) -> str:
    g = gaps(ctx)
    got, total = g["coverage"]
    out = [f"当て率 {got} / {total}", "",
           f"## 項目を分ければ結べる（{len(g['split'])} 件。当て率 +{g['gain_split']}）",
           "| 方法 | 項目 | 検査 | 分けて結ぶ部分 | 残る部分 |", "|---|---|---|---|---|"]
    out += [f"| {r['method']} | {r['item']} | {r['ref']} | {_cell(r['covers'])} | {_cell(r['missing'])} |" for r in g["split"]]
    out += ["", f"## 見本を足せば結べる（{len(g['blocked'])} 件。見本が項目を崩していない）", "| 方法 | 項目 | 検査 | 確かめる部分 |", "|---|---|---|---|"]
    out += [f"| {r['method']} | {r['item']} | {r['ref']} | {_cell(r['covers'])} |" for r in g["blocked"]]
    out += ["", "## backlog の番号ごとの上がり（上限。その作業で検査を 1 つ結べば 未 → 一部）", "",
            f"全部の番号を終えたときの上がりの上限: +{g['gain_backlog']}（方法の重なりを除く）。", "",
            "| 番号 | 当て率の上がり | まだ数えない項目 | 方法 |", "|---|---|---|---|"]
    out += [f"| {b} | +{e['gain']} | {e['items']} | {'・'.join(e['methods'])} |" for b, e in g["backlog"].items()]
    out += ["", f"## 未 のまま backlog の番号が無い（{len(g['unplanned'])} 件。上げる作業が決まっていない）", ""]
    out += [f"- {x}" for x in g["unplanned"]] or ["- なし"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 検査
def check_form(ctx: Ctx, rep: Report) -> None:
    """ME1"""
    led = ctx.ledger
    for k in ("sources", "methods"):
        if not isinstance(led.get(k), list) or not led.get(k):
            rep.err("ME1", LEDGER, f"`{k}:` の並びが無い")
    seen = set()
    for n, m in enumerate(_list(led.get("methods"))):
        mid = (m or {}).get("id") if isinstance(m, dict) else None
        where = f"{LEDGER}#{mid or n}"
        if not isinstance(m, dict) or not mid or not ID_RE.match(str(mid)):
            rep.err("ME1", where, "ID が `MT-{分野}-{2 桁}` でない")
            continue
        if mid in seen:
            rep.err("ME1", where, "ID が重なっている")
        seen.add(mid)
        if m.get("domain") != mid.split("-")[1]:
            rep.err("ME1", where, "domain が ID の分野と違う")
        for k in ("name", "kind", "source", "requires", "reviewed_on"):
            if m.get(k) in (None, "", [], {}):
                rep.err("ME1", where, f"`{k}` が無い")
        if m.get("kind") not in (None, "方法"):
            rep.err("ME1", where, "kind は 方法（出典の無い慣習は customs: に置く）")
        src = m.get("source") or {}
        if not src.get("ref") or not src.get("read") or src.get("body") not in BODY:
            rep.err("ME1", where, f"source に ref・read・body（{'・'.join(BODY)}）が要る")
        items = _list(m.get("requires"))
        if not 1 <= len(items) <= 5:
            rep.err("ME1", where, "requires の項目は 1〜5 つ")
        ids = [i.get("id") for i in items if isinstance(i, dict)]
        if len(ids) != len(items) or len(set(ids)) != len(ids) or any(not re.fullmatch(r"[a-e]", str(i)) for i in ids):
            rep.err("ME1", where, "requires の各項目に重ならない id（a〜e）が要る")
        for i in items:
            if isinstance(i, dict) and (not i.get("text") or not isinstance(i.get("verified_by", []), list)):
                rep.err("ME1", f"{where}.{i.get('id')}", "項目に text と verified_by の並びが要る")
        st = m.get("status")
        if st in COMPUTED:
            rep.err("ME1", where, f"状態 {st} は書かない（道具が項目の確かめから計算する）")
        elif st == NOT_APPLIED and not m.get("reason"):
            rep.err("ME1", where, "当てない には reason が要る")
        elif st == SUPERSEDED and m.get("superseded_by") not in ctx.by_id:
            rep.err("ME1", where, "置き換え には在る ID の superseded_by が要る")
        elif st not in (None, NOT_APPLIED, SUPERSEDED):
            rep.err("ME1", where, f"状態に書けるのは {NOT_APPLIED}・{SUPERSEDED} だけ")
        if _date(m.get("reviewed_on")) is None:
            rep.err("ME1", where, "reviewed_on が日付でない")
    for gone in sorted(set(_list(ctx.baseline.get("method_ids"))) - seen):
        rep.err("ME1", f"{LEDGER}#{gone}", "凍結の一覧にある ID が台帳から消えた（行は消さず 置き換え にする。番号は使い回さない）")
    cseen = set()
    for c in _list(led.get("customs")):
        cid = (c or {}).get("id") if isinstance(c, dict) else None
        if not cid or not CUSTOM_RE.match(str(cid)) or cid in cseen or not c.get("text"):
            rep.err("ME1", f"{LEDGER}#customs", f"慣習の行に重ならない ID（CU-NN）と text が要る（{cid}）")
        cseen.add(cid)
        for u in _list(c.get("seen_in") if isinstance(c, dict) else None):
            if not isinstance(u, dict) or u.get("stance") not in STANCES or not u.get("ref") or not u.get("says"):
                rep.err("ME1", f"{LEDGER}#{cid}", f"慣習の実務の記事に ref・says・stance（{'・'.join(STANCES)}）が要る")
    for e in _list(led.get("no_method")):
        if not isinstance(e, dict) or e.get("category") not in NO_METHOD or not e.get("ref") or not e.get("target"):
            rep.err("ME1", f"{LEDGER}#no_method", f"no_method の行に target・category（{'・'.join(NO_METHOD)}）・ref が要る（{e}）")


def check_applied(ctx: Ctx, rep: Report) -> None:
    """ME2"""
    for m in ctx.methods:
        for t in _list(m.get("applied_to")):
            kind, ref = (t or {}).get("kind"), str((t or {}).get("ref") or "")
            where = f"{LEDGER}#{m.get('id')}.applied_to"
            if LINE_REF.search(ref):
                rep.err("ME2", where, f"行番号で指している（{ref}）。ファイルとキー・関数の名前で書く")
            elif kind not in TARGET_KINDS:
                rep.err("ME2", where, f"applied_to の種類 {kind} を知らない（{', '.join(TARGET_KINDS)}）")
            elif not target_exists(ctx, kind, ref):
                rep.err("ME2", where, f"{kind} の先が無い（{ref}）")


def check_verified(ctx: Ctx, rep: Report) -> None:
    """ME3"""
    for m in ctx.methods:
        for i in _list(m.get("requires")):
            for v in _list((i or {}).get("verified_by")):
                why = verify_ok(ctx, v or {})
                if why:
                    rep.err("ME3", f"{LEDGER}#{m.get('id')}.{i.get('id')}", why + "（この項目は数えない）")


def inventory(ctx: Ctx) -> dict[str, set[str]]:
    return {"agents": ctx.agents(), "checklists": set(ctx.checklists()), "viewpoints": ctx.viewpoints(), "check_levels": set(ctx.levels)}


def check_new(ctx: Ctx, rep: Report) -> None:
    """ME4: 凍結の後に足したものだけ。"""
    if not ctx.baseline:
        rep.err("ME4", BASELINE, "凍結の一覧が無い")
        return
    excused = {(e.get("target_kind"), e.get("target")) for e in _list(ctx.ledger.get("no_method")) if isinstance(e, dict)}
    cited_by = {"agents": set(), "checklists": set(), "viewpoints": set(), "check_levels": set()}
    for m in ctx.methods:
        for t in _list(m.get("applied_to")):
            k = {"agent": "agents", "checklist": "checklists", "viewpoint": "viewpoints"}.get((t or {}).get("kind"))
            if k:
                ref = str(t.get("ref"))
                cited_by[k].add(ref.partition("#")[0].removesuffix(".yaml") if k == "checklists" else ref)
        for i in _list(m.get("requires")):
            for v in _list((i or {}).get("verified_by")):
                if (v or {}).get("kind") == "check":
                    cited_by["check_levels"].add(str(v.get("ref")))
    for code, row in ctx.level_rows.items():
        if isinstance(row, dict) and row.get("method") in ctx.by_id:
            cited_by["check_levels"].add(code)
    for c in ctx.checklists():
        meta = (_yaml(ctx.root / CHECKLISTS / f"{c}.yaml") or {}).get("meta") or {}
        if any(x in ctx.by_id for x in _list(meta.get("method"))):
            cited_by["checklists"].add(c)
    kinds = {"agents": "agent", "checklists": "checklist", "viewpoints": "viewpoint", "check_levels": "check"}
    for k, now in inventory(ctx).items():
        for name in sorted(now - set(_list(ctx.baseline.get(k)))):
            if name not in cited_by[k] and (kinds[k], name) not in excused:
                rep.err("ME4", f"{k}#{name}", "新しく足したのに、方法の ID を引いていない（台帳の applied_to・verified_by か、"
                        f"no_method に区分 {'・'.join(NO_METHOD)} と参照を書く）")


def agent_section(ctx: Ctx, agent: str) -> str:
    rows = []
    for m in ctx.methods:
        if any((t or {}).get("kind") == "agent" and t.get("ref") == agent for t in _list(m.get("applied_to"))):
            st, n, total, _ = status(ctx, m)
            how = sorted({str(v.get("ref")) for i in _list(m.get("requires")) if item_counts(ctx, i)
                          for v in _list(i.get("verified_by")) if verify_ok(ctx, v) is None})
            req = " / ".join(f"{i.get('id')}. {i.get('text')}" for i in _list(m.get("requires")))
            rows.append(f"| {m['id']} | {m.get('name')} | {req} | {st}（{n}/{total}） | {'・'.join(how) or 'まだ無い'} |")
    out = [SECTION, ""]
    if not rows:
        out.append("台帳で引く方法はまだ無い。方法や実務の記事を調べるときは、先に知見の索引を引く（`.claude/HARNESS.md` の「方法・実務の記事を調べるとき」）。")
    else:
        out += ["作業はこの方法に照らして進める。求めることは台帳（`templates/standards/methods.yaml`）の requires、"
                "確かめ方の「まだ無い」は検査が無く、自分で照らして結果に書く。"
                "台帳に無い方法や実務の記事を調べるときは、先に知見の索引を引く（`.claude/HARNESS.md` の「方法・実務の記事を調べるとき」）。", "",
                "| ID | 方法 | 求めること | 状態（確かめた項目） | 確かめ方 |", "|---|---|---|---|---|", *rows]
    return "\n".join(out) + "\n"


def split_section(text: str) -> tuple[str, str | None]:
    """（節の前の本文・節）。節は SECTION から終わりまで（いつも本文の最後に置く）。"""
    i = text.find(SECTION)
    return (text, None) if i < 0 else (text[:i], text[i:])


def check_agents(ctx: Ctx, rep: Report) -> None:
    """ME5"""
    for p in sorted((ctx.root / AGENTS).glob("*.md")):
        body, sec = split_section(p.read_text(encoding="utf-8"))
        rel = f"{AGENTS}/{p.name}"
        if sec is None:
            rep.err("ME5", rel, "方法の節が無い（`uv run python tools/methods.py sync` で作る）")
        elif sec != agent_section(ctx, p.stem):
            rep.err("ME5", rel, "方法の節が台帳から作ったものと違う（手で直さず台帳を直して sync）")
        for x in sorted(set(ANY_ID_RE.findall(body)) - set(ctx.by_id)):
            rep.err("ME5", rel, f"台帳に無い方法の ID {x} を書いている")
    for p in sorted((ctx.root / CHECKLISTS).glob("*.yaml")):
        for x in sorted(set(ANY_ID_RE.findall(p.read_text(encoding="utf-8"))) - set(ctx.by_id)):
            rep.err("ME5", f"{CHECKLISTS}/{p.name}", f"台帳に無い方法の ID {x} を書いている")


def check_caps(ctx: Ctx, rep: Report) -> None:
    """ME6"""
    for m in ctx.methods:
        st, n, total, why = status(ctx, m)
        if why:
            rep.info("ME6", f"{LEDGER}#{m['id']}", f"項目 {n}/{total} を確かめたが、{why}ので 一部 に留めた")


def check_age(ctx: Ctx, rep: Report, today: datetime.date) -> None:
    """ME7"""
    for m in ctx.methods:
        d = _date(m.get("reviewed_on"))
        if d and (today - d).days > STALE_DAYS:
            rep.warn("ME7", f"{LEDGER}#{m['id']}", f"出典と当て方の見直しが {d} から 1 年を過ぎた")
        for r in cited(m):
            e = _date((ctx.sources.get(r) or {}).get("expires"))
            if e and e < today:
                rep.warn("ME7", f"{LEDGER}#{m['id']}", f"出典 {r} の期限（{e}）を過ぎた")


PLAN_RE = re.compile(r"^(済|未（(?P<nums>\d+(?:・\d+)*)）|足さない（(?P<why>[^）]+)）)")


def check_plan(ctx: Ctx, rep: Report) -> None:
    """ME10: plan の頭の形と、計算した状態・backlog の番号を照らす。
    止めるのは、状態が 未・一部 なのに plan が「済」・plan の番号と backlog の番号が違う・
    未 なのに上げる作業も上げない理由も無い・形の無い plan。
    番号の作業が本当にその項目を確かめるか、「足さない」の理由が妥当かは見ない（着手とレビューに残る）。"""
    for m in ctx.methods:
        st = status(ctx, m)[0]
        if st not in COMPUTED:
            continue
        where = f"{LEDGER}#{m['id']}.plan"
        plan = str(m.get("plan") or "")
        f = PLAN_RE.match(plan)
        backlog = sorted(int(b) for b in _list(m.get("backlog")) if str(b).isdigit())
        if not f:
            rep.err("ME10", where, "plan は「済」「未（番号・番号）」「足さない（理由）」のどれかで始める")
        elif f.group(1) == "済" and st != APPLIED:
            rep.err("ME10", where, f"plan が 済 なのに、計算した状態は {st}（確かめの無い項目が残る）")
        elif f.group("nums") and st == APPLIED:
            rep.err("ME10", where, "当てた になったのに plan が 未 のまま（済 に直す）")
        elif f.group("nums") and sorted(int(n) for n in f.group("nums").split("・")) != backlog:
            rep.err("ME10", where, f"plan の番号（{f.group('nums')}）と backlog（{'・'.join(map(str, backlog)) or 'なし'}）が違う")
        elif f.group("why") and backlog:
            rep.err("ME10", where, "plan が 足さない なのに backlog の番号がある")


def check_values(ctx: Ctx, rep: Report) -> None:
    """ME8（PR-1 の分: 既定にしない側と、欄が無ければ数えない側）"""
    for m in ctx.methods:
        for v in _list((m.get("practice") or {}).get("values")):
            if not isinstance(v, dict) or v.get("from") not in VALUE_FROM:
                rep.err("ME8", f"{LEDGER}#{m.get('id')}", f"値の出どころ from は {'・'.join(VALUE_FROM)}（{v}）")
            elif v.get("default") and v.get("from") in ("転載", "事例"):
                rep.err("ME8", f"{LEDGER}#{m.get('id')}", f"{v.get('from')}の値を汎用版の既定にしている（{v.get('value')}）")
        for i in _list(m.get("requires")):
            f = (i or {}).get("field")
            if f and not blank_has(ctx.root, str(f)):
                rep.info("ME8", f"{LEDGER}#{m.get('id')}.{i.get('id')}", f"PJ で決める欄 {f} が空の原本に無いので、この項目は数えない")
    for c in _list(ctx.ledger.get("customs")):
        if isinstance(c, dict) and ("default" in c or "values" in c):
            rep.err("ME8", f"{LEDGER}#{c.get('id')}", "出典の無い慣習に既定の値を持たせている")
        h = c.get("ask_hint") if isinstance(c, dict) else None
        if h is None:
            continue
        where = f"{LEDGER}#{c.get('id')}.ask_hint"
        refs = _list((h or {}).get("refs")) if isinstance(h, dict) else []
        seen = {u.get("ref"): u for u in _list(c.get("seen_in")) if isinstance(u, dict)}
        uses = [seen[r] for r in refs if r in seen]
        stances = {u.get("stance") for u in uses}
        if not isinstance(h, dict) or not h.get("values") or "default" in h:
            rep.err("ME8", where, "聞くときの案は values と refs だけ持つ（default を持たせない。既定にしない）")
        elif len(uses) != len(refs) or not uses or any(not u.get("numbers") for u in uses):
            rep.err("ME8", where, "案の refs は、この慣習の seen_in にあって数（numbers）を持つ記事に限る")
        elif len(stances) != 1 or stances - {"supports", "differs"}:
            rep.err("ME8", where, "案の refs は同じ立場（supports か differs のどちらか）の記事にそろえる")
        elif article_uses(ctx, uses)[1] < WIDE:
            rep.err("ME8", where, f"別々の書き手 {WIDE} 未満の記事を聞くときの案にしている（1 本だけの記事を決まりにしない）")
    owners = [(m.get("id"), (m.get("practice") or {}).get("articles")) for m in ctx.methods]
    owners += [(c.get("id"), c.get("seen_in")) for c in _list(ctx.ledger.get("customs")) if isinstance(c, dict)]
    for oid, uses in owners:
        for u in _list(uses):
            if isinstance(u, dict) and ("default" in u or any(isinstance(n, dict) and "default" in n for n in _list(u.get("numbers")))):
                rep.err("ME8", f"{LEDGER}#{oid}", f"実務の記事の数を既定にしている（{u.get('ref')}。記事の数は実例として載せるだけ）")


def check_sources(ctx: Ctx, rep: Report) -> None:
    """ME9（頁の食い違いは check_pages）"""
    for sid, s in ctx.sources.items():
        where = f"{LEDGER}#{sid}"
        if not sid or not SRC_RE.match(str(sid)):
            rep.err("ME9", where, "出典の ID が `SRC-…` でない")
        for k in ("title", "publisher", "edition", "fetched"):
            if not s.get(k):
                rep.err("ME9", where, f"`{k}` が無い")
        if not s.get("url") and not s.get("unreachable"):
            rep.err("ME9", where, "url が無い（取れなかったなら unreachable に理由）")
        if s.get("copy") not in COPY:
            rep.err("ME9", where, f"copy は {'・'.join(COPY)}")
        if s.get("copy") == "第三者の転載" and not s.get("via"):
            rep.err("ME9", where, "第三者の転載には via（どこに載っていた写しか）が要る")
        if s.get("kind") not in KINDS:
            rep.err("ME9", where, f"種別 kind が無いか知らない値（{'・'.join(KINDS)}）")
        if s.get("kind") == "practitioner" and (s.get("author_kind") not in AUTHOR_KINDS or not s.get("site")):
            rep.err("ME9", where, f"実務の記事には書き手の種別 author_kind（{'・'.join(AUTHOR_KINDS)}）と site が要る")
        # 公開のリポジトリに個人の情報を載せない。止めるのは、個人の記事の publisher に名前・ハンドルを書くことと、
        # 会社の記事の publisher に括弧で人の名前を足すこと。題・言っていること・URL の中の名前は道具では分からない（レビューに残る）
        if s.get("kind") == "practitioner" and s.get("author_kind") == "個人" and (s.get("publisher") != "個人" or not WRITER_RE.match(str(s.get("writer") or ""))):
            rep.err("ME9", where, "個人の記事は publisher: 個人 と writer: 個人-NN にする（本名・ハンドルは載せない。URL から辿れる）")
        if s.get("kind") == "practitioner" and s.get("author_kind") == "会社の技術ブログ" and re.search(r"[（(]", str(s.get("publisher") or "")):
            rep.err("ME9", where, "会社の記事の publisher は会社名だけにする（括弧で人の名前を足さない）")
    used = set()
    for m in ctx.methods:
        refs = cited(m) + _list((m.get("practice") or {}).get("source"))
        refs += [v.get("ref") for v in _list((m.get("practice") or {}).get("values")) if isinstance(v, dict) and v.get("ref")]
        refs += [u.get("ref") for u in _list((m.get("practice") or {}).get("articles")) if isinstance(u, dict)]
        for r in refs:
            if r and r not in ctx.sources:
                rep.err("ME9", f"{LEDGER}#{m.get('id')}", f"出典 {r} が sources: に無い")
            used.add(r)
    for c in _list(ctx.ledger.get("customs")):
        for u in _list((c or {}).get("seen_in") if isinstance(c, dict) else None):
            r = (u or {}).get("ref")
            if r not in ctx.sources:
                rep.err("ME9", f"{LEDGER}#{c.get('id')}", f"出典 {r} が sources: に無い")
            used.add(r)
    used |= {s.get("via") for s in ctx.sources.values()}
    for sid in sorted(set(ctx.sources) - used):
        rep.err("ME9", f"{LEDGER}#{sid}", "どの方法からも引かれていない出典")


def check_pages(ctx: Ctx, rep: Report) -> None:
    """ME9: 汎用版の頁が台帳から作ったものと同じか。"""
    if not generic(ctx.root):
        return
    for p, text in pages(ctx).items():
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            rep.err("ME9", p.relative_to(ctx.root.parent).as_posix(), "頁が台帳から作ったものと違う（`uv run python tools/methods.py sync`）")


def check(root: pathlib.Path, today: datetime.date | None = None) -> Report:
    ctx, rep = Ctx(root), Report()
    if not ctx.ledger:
        rep.err("ME1", LEDGER, "台帳が無い")
        return rep
    check_form(ctx, rep)
    check_applied(ctx, rep)
    check_verified(ctx, rep)
    check_new(ctx, rep)
    check_agents(ctx, rep)
    check_caps(ctx, rep)
    check_age(ctx, rep, today or datetime.date.today())
    check_values(ctx, rep)
    check_plan(ctx, rep)
    check_sources(ctx, rep)
    check_pages(ctx, rep)
    return rep


# ---------------------------------------------------------------- 頁と節
def _cell(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).replace("|", "｜").strip()


DOMAIN_NAMES = {"PM": "PJ 管理", "RQ": "要件定義", "DS": "設計", "IM": "実装", "TS": "テスト", "RV": "レビュー",
                "SC": "インフラ・セキュリティ", "MG": "移行", "OP": "運用・保守", "WR": "文書の読みやすさ", "UI": "UI",
                "KZ": "改善の回し方", "CI": "CI とテストの速さ"}


STATUS_MEANS = {APPLIED: "求めることの全部を、検査が確かめている", PARTLY: "求めることの 1 つ以上を、検査が確かめている",
                NOT_YET: "確かめる検査がまだ無い", NOT_APPLIED: "当てないと決めた。理由は表にある", SUPERSEDED: "ほかの方法に替えた"}


def anchor(heading: str) -> str:
    """見出しの飛び先の名前（手引きの HTML を作る bin/build_docs.py と同じ決まり）。"""
    return re.sub(r"\W+", "-", heading).strip("-")


def methods_page(ctx: Ctx) -> str:
    got, total = coverage(ctx)
    counts = {}
    for m in ctx.methods:
        counts[status(ctx, m)[0]] = counts.get(status(ctx, m)[0], 0) + 1
    used = [d for d in DOMAINS if any(m.get("domain") == d for m in ctx.methods)]
    heads = [f"{d} {DOMAIN_NAMES[d]}" for d in used]
    out = ["# 方法の台帳", "",
           "この頁で分かること: AI のチームが成果物を作るときに照らす、分野の実務の方法と、当てているかどうか。", "",
           "- 工程ごとの表で、方法・出典・求めること・今の状態を引く",
           "- 状態は人が書かず、確かめる検査とそのテストがあるかを道具が見て決める",
           "- 実務の記事は実例として引く。1 本の記事を決まりにはしない", "",
           "| 項目 | 内容 |", "|---|---|",
           "| 対象 | PJ 管理から運用・保守までの方法と、ハーネスの直し方の方法 |",
           "| 読む人 | 成果物の決まりの根拠を知りたい PM・担当者、汎用版を直す担当 |",
           "| 関連 | 出典の題・版・URL は[出典の一覧](./sources.md)、書き方の決まりは[書き方の決まり](./rules.md) |", "",
           "工程から探す: " + "・".join(f"[{h.split(' ', 1)[1]}](#s-{anchor(h)})" for h in heads), "",
           "**今の状態**", "",
           f"当てている割合は **{got} / {total}** である（「当てた」と「一部」の数を、「当てない」「置き換え」を除いた数で割る）。", "",
           "| 状態 | 数 | 意味 |", "|---|---|---|"]
    out += [f"| {k} | {counts.get(k, 0)} | {STATUS_MEANS[k]} |" for k in STATUS_MEANS]
    out += ["", "出典の本文を確かめていない方法、出典が第三者の転載だけの方法、出典が実務の記事だけの方法は、「当てた」にしない。本文を確かめていない出典に依る方法: "
            + ("、".join(m["id"] for m in ctx.methods if (m.get("source") or {}).get("body") == "未確認") or "無い") + "。", "",
            "この頁は `payload/tools/methods.py sync` が、`payload/templates/standards/methods.yaml` から作る（手で直さない）。", ""]
    for dom in DOMAINS:
        ms = [m for m in ctx.methods if m.get("domain") == dom]
        if not ms:
            continue
        out += [f"## {dom} {DOMAIN_NAMES[dom]}", "", "| ID | 方法 | 出典（読んだ所） | 求めること | 状態 | 確かめ方 | 実務の記事 | backlog |",
                "|---|---|---|---|---|---|---|---|"]
        for m in ms:
            st, n, t, why = status(ctx, m)
            src = m.get("source") or {}
            title = (ctx.sources.get(src.get("ref")) or {}).get("title", src.get("ref"))
            how = sorted({str(v.get("ref")) for i in _list(m.get("requires")) if item_counts(ctx, i)
                          for v in _list(i.get("verified_by")) if verify_ok(ctx, v) is None})
            req = " / ".join(f"{i.get('id')}. {i.get('text')}" for i in _list(m.get("requires")))
            stc = st if st not in COMPUTED else f"{st}（{n}/{t}）" + (f"。{why}" if why else "")
            if st == NOT_APPLIED:
                stc += f"。{m.get('reason')}"
            n, w = article_uses(ctx, (m.get("practice") or {}).get("articles"))
            arts = f"[{n} 本・書き手 {w}](#{m['id'].lower()})" if n else "—"
            out.append(f"| {m['id']} | {_cell(m.get('name'))} | {_cell(title)}（{_cell(src.get('read'))}） | {_cell(req)} | {_cell(stc)} | "
                       f"{'・'.join(how) or '—'} | {arts} | {'・'.join(str(b) for b in _list(m.get('backlog'))) or '—'} |")
        out.append("")
    cus = _list(ctx.ledger.get("customs"))
    if cus:
        out += ["## 出典の無い慣習", "", "公的な手引きに出典を見つけられなかったもの。既定の値にしない。別々の書き手の実務の記事が "
                f"{WIDE} 本以上同じことを言うものは「実務で広く見られる」とする（道具が数える。記事の数は実例で、目安にしない）。", "",
                "会社ごとに 1 回聞くとき（D4）の案は、数を持つ別々の書き手の記事が "
                f"{WIDE} 本以上あるものだけ値の幅で示す。案は聞くときに見せるだけで、既定の値にしない。", "",
                "| ID | 慣習 | 分野 | 探した所 | 実務の記事 | 会社ごとに聞くときの案 | 当てるなら |", "|---|---|---|---|---|---|---|"]
        for c in cus:
            b = breadth(ctx, c.get("seen_in"))
            b = f"[{b}](#{str(c.get('id')).lower()})" if c.get("seen_in") else b
            out.append(f"| {c.get('id')} | {_cell(c.get('text'))} | {_cell(c.get('domain'))} | {_cell(c.get('searched'))} | {b} | "
                       f"{_cell(ask_hint(ctx, c))} | {_cell(c.get('where'))} |")
        out.append("")
    out += ["## 実務の記事が言っていること", "",
            "方法と慣習ごとに、実務の人の記事（Zenn・Qiita・はてなブックマーク経由の記事・note・会社の技術ブログ）が言っていることと数。"
            "どれも 1 社・1 人の実例で、数は目安にしない。題・書き手・URL は [出典の一覧](./sources.md)。"
            "「本文:」は台帳を作る側が本文を取り直して照らした一文。付いていないものは記事を読んだ担当の要約のまま。", ""]
    owners = [(m["id"], m.get("name"), (m.get("practice") or {}).get("articles")) for m in ctx.methods]
    owners += [(c.get("id"), c.get("text"), c.get("seen_in")) for c in cus]
    for oid, name, uses in owners:
        if not _list(uses):
            continue
        out += [f"### {oid} {_cell(name)}", "", breadth(ctx, uses) if str(oid).startswith("CU-") else method_articles(ctx, uses), ""]
        for u in _list(uses):
            s = ctx.sources.get(u.get("ref")) or {}
            mark = {"supports": "【同じ】", "differs": "【別】", "related": "【関係】"}.get(u.get("stance"), "")
            nums = "。数: " + "・".join(f"{_cell(n.get('value'))}（{_cell(n.get('context'))}）" for n in _list(u.get("numbers"))) if u.get("numbers") else ""
            body = f"。本文: 「{_cell(u.get('quote'))}」" if u.get("quote") else "。担当の要約のまま（本文の一文とは照らしていない）"
            out.append(f"- {mark}{_cell(u.get('says'))}{nums}{body}（{u.get('ref')}: [{_cell(s.get('title'))}]({s.get('url')})、{_cell(s.get('author_kind'))}、{_cell(s.get('edition'))}）")
        out.append("")
    return "\n".join(out)


LABELS = {"standard": "規格", "public-guide": "公的な手引き・方法の原典", "practitioner": "実務の記事", "custom": "慣習"}


def sources_page(ctx: Ctx) -> str:
    users: dict[str, set[str]] = {}
    for m in ctx.methods:
        refs = cited(m) + _list((m.get("practice") or {}).get("source"))
        refs += [u.get("ref") for u in _list((m.get("practice") or {}).get("articles")) if isinstance(u, dict)]
        for r in refs:
            users.setdefault(r, set()).add(m["id"])
    for c in _list(ctx.ledger.get("customs")):
        for u in _list(c.get("seen_in") if isinstance(c, dict) else None):
            users.setdefault((u or {}).get("ref"), set()).add(c.get("id"))
    who = lambda sid: "・".join(sorted(users.get(sid, set()))) or "—"
    out = ["# 出典の一覧", "",
           "この頁で分かること: 方法の台帳が引く、規格・手引き・記事の題と版と URL。", "",
           "- 方法の手順は、規格と公的な手引きに依る",
           "- 実務の記事は、現場の数・失敗・工夫として引く。1 社・1 人の実例である",
           "- 原文はリポジトリに置かない。取り直すときは、URL と取得日で取る", "",
           "| 項目 | 内容 |", "|---|---|",
           "| 対象 | [方法の台帳](./methods.md)が引く出典の全部 |",
           "| 読む人 | 決まりの根拠の原文を読みたい人、汎用版を直す担当 |",
           "| 関連 | どの方法に当てたかは[方法の台帳](./methods.md) |", "",
           "この頁は `payload/tools/methods.py sync` が、`payload/templates/standards/methods.yaml` の `sources:` から作る（手で直さない）。", "",
           "## 規格・公的な手引き・方法の原典", "",
           "「原本か転載か」: 原本 = 発行元が公開している版。著者の頁 = 著者が自分で置いた版。第三者の転載 = 発行元でない所の写し、"
           "またはほかの文書が引いた値（原本と照らすまで、その値を既定にしない）。", "",
           "| ID | 題 | 版 | 発行元 | URL | 取得日 | 原本か転載か | 種別 | 引いている方法 | 取れなかった理由・注記 |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for sid, s in ctx.sources.items():
        if s.get("kind") == "practitioner":
            continue
        url = s.get("url")
        note = "。".join(_cell(x) for x in (s.get("unreachable"), s.get("url_note"), s.get("via") and f"転載の元: {s.get('via')}") if x)
        out.append(f"| {sid} | {_cell(s.get('title'))} | {_cell(s.get('edition'))} | {_cell(s.get('publisher'))} | "
                   f"{f'<{url}>' if url else '—'} | {s.get('fetched')} | {_cell(s.get('copy'))} | {LABELS.get(s.get('kind'), '—')} | "
                   f"{who(sid)} | {note or '—'} |")
    arts = [(sid, s) for sid, s in ctx.sources.items() if s.get("kind") == "practitioner"]
    if arts:
        out += ["", "## 実務の記事", "", "「公開日」は記事の日付。「書き手」は会社の技術ブログなら会社名、個人の記事なら台帳の中の番号"
                "（本名・ハンドルは載せない。同じ番号は同じ書き手で、別々の書き手の数を数えるのに使う）。", "",
                "| ID | 題 | 公開日 | 書き手 | 書き手の種別 | 載っている所 | URL | 取得日 | 引いている方法・慣習 |", "|---|---|---|---|---|---|---|---|---|"]
        for sid, s in arts:
            out.append(f"| {sid} | {_cell(s.get('title'))} | {_cell(s.get('edition'))} | {_cell(writer(s))} | {_cell(s.get('author_kind'))} | "
                       f"{_cell(s.get('site'))} | <{s.get('url')}> | {s.get('fetched')} | {who(sid)} |")
    return "\n".join(out) + "\n"


def pages(ctx: Ctx) -> dict[pathlib.Path, str]:
    docs = ctx.root.parent / "docs"
    return {docs / "methods.md": methods_page(ctx), docs / "sources.md": sources_page(ctx)}


def sync(root: pathlib.Path) -> list[pathlib.Path]:
    ctx, wrote = Ctx(root), []
    for p in sorted((ctx.root / AGENTS).glob("*.md")):
        text = p.read_text(encoding="utf-8")
        body, _ = split_section(text)
        new = body.rstrip("\n") + "\n\n" + agent_section(ctx, p.stem)
        if new != text:
            p.write_text(new, encoding="utf-8")
            wrote.append(p)
    if generic(ctx.root):
        for p, t in pages(ctx).items():
            if not p.exists() or p.read_text(encoding="utf-8") != t:
                p.write_text(t, encoding="utf-8")
                wrote.append(p)
    return wrote


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", choices=["sync", "status"])
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--gaps", action="store_true", help="status と一緒に。当て率を上げる候補（分ける項目・足す見本・backlog ごとの上がり）")
    ap.add_argument("--root", default=str(HERE))
    ap.add_argument("--today", help="ME7 の基準の日（テスト用。既定は今日）")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    if a.cmd == "sync":
        for p in sync(root):
            print(f"書いた: {p}")
        return 0
    if a.cmd == "status":
        ctx = Ctx(root)
        if a.gaps:
            print(json.dumps(gaps(ctx), ensure_ascii=False, indent=1) if a.json else gaps_text(ctx), end="")
            return 0
        for m in ctx.methods:
            if not a.ids or m["id"] in a.ids:
                st, n, t, why = status(ctx, m)
                print(f"{m['id']}\t{st}\t{n}/{t}\t{why or ''}")
        got, total = coverage(ctx)
        print(f"当て率 {got} / {total}")
        return 0
    rep = check(root, _date(a.today) if a.today else None)
    if a.json:
        print(json.dumps(rep.items, ensure_ascii=False, indent=1))
    else:
        for i in sorted(rep.items, key=lambda x: (x["code"], x["level"] != "error")):
            print(f"| { {'error': 'エラー', 'warn': '警告', 'info': '情報'}[i['level']]} | {i['code']} | {i['where']} | {i['msg']} |")
        got, total = coverage(Ctx(root))
        print(f"methods: エラー {len(rep.errors)} 件 / 警告 {sum(i['level'] == 'warn' for i in rep.items)} 件 / 当て率 {got} / {total}")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
