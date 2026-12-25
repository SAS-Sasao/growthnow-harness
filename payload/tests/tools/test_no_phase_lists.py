"""フェーズの名前の並びを道具に文字で書いていないことの検査（オーナー 2026-12-25「フェーズの単位の切り出しができていない個所ありそうだ」）。

フェーズ（工程）の順・名前はフェーズの原本の 1 か所で決め、道具はそこから読む（tools/wbs_phases.py の load_phases）。
道具のコードの中の並び（list・tuple・set の値と dict の鍵）に、原本のフェーズを 2 つ以上指す名前（別名を含む）があれば失敗にする。
原本を変えても、文字で書いた並びは変わらず、成果物ごとにフェーズの切り方がずれるため。
並びでないもの（1 つのフェーズの言い換えの並び・タプルへの代入）は数えない。直さない理由のあるものは ALLOW に理由を書く。
汎用版と、同期した後の案件の両方で回る（tests/tools/test_no_legacy_paths.py と同じ形）。
"""
import ast
import pathlib

import wbs_phases as P

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"

# ファイル名:並びを持つ名前（代入の左辺か関数の名前）→ 直さない理由
ALLOW = {
    "deliverable_spec.py:KIND_OF_STAGE": "目録の文書の stage（成果物一覧の段の区分。要件定義・設計・テスト）→ その区分の文書を作る工程の既定。"
                                         "フェーズの並びでなく、文書ごとの wbs_phase が勝つ。区分の名前は成果物一覧の列の値",
    "wbs_catalog.py:KIND_OF_STAGE": "deliverable_spec.py の KIND_OF_STAGE と同じ（目録の stage の区分 → 文書を作る工程の既定）",
    "wbs_plan.py:_TEST_TEAM": "体制の役割の名前（テストチーム・実装チーム・開発チーム）からチームを引く言葉。フェーズの並びでない",
    "wbs_plan.py:_WORDS_BY_PREFIX": "工程ごとに、体制の役割の名前からチームを引く言葉（設計チーム・実装チーム）。フェーズの並びでない",
    "inquiries.py:NEEDED_BY": "問合せの回答の要る時期の選択肢（提案・要件定義・設計）。フェーズの並びでなく、答えを待つ 3 つの関門の区分で、"
                              "案件の問合せ一覧の値と docs/lists.yaml のプルダウンが同じ文字を持つ。変えると既存の問合せの値が読めなくなる",
}


BUNDLE = "（束ね）"


def phase_of() -> dict[str, str]:
    """名前・別名 → フェーズの名前（WBS で束ねる相手があれば相手）。束ねの言葉（設計・結合テスト・テスト）も数える（独立レビュー F7 の (b)）。"""
    out = {}
    phases = P.load_phases()
    for p in phases:
        to = p.get("wbs_group") or p["name"]
        for n in [p["name"], *(p.get("aliases") or [])]:
            out[n] = to
    for w in P._generic(phases):
        out.setdefault(w, w + BUNDLE)
    return out


def owner_names(tree: ast.AST) -> dict[int, str]:
    """各ノードの id → それを含む一番内側の代入の左辺の名前か関数の名前。"""
    out: dict[int, str] = {}

    def walk(node, name):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            tg = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(tg, ast.Name):
                name = tg.id
            elif isinstance(tg, ast.Attribute):
                name = tg.attr
        out[id(node)] = name
        for ch in ast.iter_child_nodes(node):
            walk(ch, name)

    walk(tree, "")
    return out


def scan(path: pathlib.Path, names: dict[str, str]) -> list[tuple[str, int, list[str]]]:
    """(並びの持ち主, 行, 当たったフェーズ)。タプルへの代入（a, b = "x", "y"）の右辺は並びでないので数えない。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    owner = owner_names(tree)
    unpack = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Tuple)}
    out = []
    for n in ast.walk(tree):
        if id(n) in unpack:
            continue
        if isinstance(n, (ast.List, ast.Tuple, ast.Set)):
            vals = n.elts + [y for x in n.elts if isinstance(x, (ast.List, ast.Tuple, ast.Set)) for y in x.elts]   # 組の中の組も（F7 の (a)）
        elif isinstance(n, ast.Dict):
            vals = [k for k in n.keys if k is not None]
        else:
            continue
        hit = [names[v.value] for v in vals if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value in names]
        hit = list(dict.fromkeys(hit))
        if len(hit) >= 2:
            out.append((owner.get(id(n), ""), n.lineno, hit))
    # 組の中の組は、外の組で数えたら内の組では数えない
    seen = {}
    for o, ln, hit in out:
        seen.setdefault((o, ln), hit)
    return [(o, ln, h) for (o, ln), h in seen.items()]


def test_組の中の組と束ねの言葉も数える(tmp_path):
    p = tmp_path / "x.py"
    p.write_text('LEVELS = (("T02", "総合テスト"), ("T03", "結合テスト"), ("T04", "単体テスト"))\nW = ("設計", "実装")\n', encoding="utf-8")
    got = [(o, ln) for o, ln, _ in scan(p, phase_of())]
    assert got == [("LEVELS", 1), ("W", 2)]


def test_探し方は並びだけを数え_言い換えとタプルへの代入は数えない(tmp_path):
    p = tmp_path / "x.py"
    p.write_text('A = ["基本設計", "詳細設計"]\nB = ("実装", "製造")\nC, D = "要件定義", "移行"\n'
                 'def f():\n    return {"総合テスト": 1, "受入テスト": 2}\nE = "基本設計と詳細設計"\n', encoding="utf-8")
    got = [(o, ln) for o, ln, _ in scan(p, phase_of())]
    assert got == [("A", 1), ("f", 5)]


def test_道具はフェーズの名前の並びを文字で持たない():
    names = phase_of()
    found = []
    for path in sorted(TOOLS.glob("*.py")):
        for owner, line, hit in scan(path, names):
            if f"{path.name}:{owner}" in ALLOW:
                continue
            found.append(f"tools/{path.name}:{line} {owner}: {'・'.join(hit)}")
    assert not found, "フェーズの並びはフェーズの原本から読む（tools/wbs_phases.py の load_phases）:\n" + "\n".join(found)


def test_例外の表に使っていない行が無い():
    names = phase_of()
    used = {f"{path.name}:{o}" for path in TOOLS.glob("*.py") for o, _, _ in scan(path, names)}
    assert not set(ALLOW) - used, f"直したので外す: {sorted(set(ALLOW) - used)}"


# ---------------------------------------------------------------- 文の中の並び（担当の定義・Skill・雛形・目録。F7 の (c)・F5・F8）
# 文の中で「単体・結合・総合・受入」「要件定義・設計・実装・テスト」のように、束ねの言葉（結合・設計・テスト）を含むフェーズの並びを書くと、
# 原本の段（内部結合・外部結合、基本設計・詳細設計）と食い違う。文書: ファイル → (当たった並び, 直さない理由)
TEXT_ALLOW = {
    "deliverable_spec.py:KIND_OF_STAGE": "目録の文書の stage（成果物一覧の段の区分。要件定義・設計・テスト）→ その区分の文書を作る工程の既定。"
                                         "フェーズの並びでなく、文書ごとの wbs_phase が勝つ。区分の名前は成果物一覧の列の値",
    "wbs_catalog.py:KIND_OF_STAGE": "deliverable_spec.py の KIND_OF_STAGE と同じ（目録の stage の区分 → 文書を作る工程の既定）",
    "wbs_plan.py:_TEST_TEAM": "体制の役割の名前（テストチーム・実装チーム・開発チーム）からチームを引く言葉。フェーズの並びでない",
    "wbs_plan.py:_WORDS_BY_PREFIX": "工程ごとに、体制の役割の名前からチームを引く言葉（設計チーム・実装チーム）。フェーズの並びでない",
    ("templates/standards/methods.yaml", "要件定義・方式設計・実装・結合"): "出典（共通フレーム 2013）の工程の名前の引用",
    ("templates/standards/methods.yaml", "単体・結合・総合"): "出典（DS-120）の文の引用",
    ("docs/documents.yaml", "要件定義・設計・テスト"): "担当の分野の言い方（読み手の欄）で、フェーズの並びでない",
    ("docs/documents.yaml", "設計・テスト・移行"): "対応表がつなぐ先の分野の言い方で、フェーズの並びでない",
    (".claude/skills/req-docs/references/schemas.md", "設計・実装・テスト"): "体制の役割から担当のチームを引く言葉（wbs_plan の TEAM_WORDS）で、フェーズの並びでない",
    (".claude/skills/req-docs/references/schemas.md", "設計・実装・テスト・移行"): "deps の説明（作業の分野）で、フェーズの並びでない",
}
TEXT_FILES = [".claude/agents/*.md", ".claude/skills/**/*.md", "templates/**/*.yaml", "docs/documents.yaml"]


def text_runs(text: str) -> list[str]:
    """文の中の、束ねの言葉を含むフェーズの並び（3 つ以上を「・」「、」でつないだもの）。"""
    import re
    names = phase_of()
    short = {n[:-3] for n in names if n.endswith("テスト") and len(n) > 3}
    toks = sorted(set(names) | short, key=len, reverse=True)
    tok = "(?:" + "|".join(re.escape(x) for x in toks) + ")"
    bad = {w for w, v in names.items() if v.endswith(BUNDLE)} | {w[:-3] for w, v in names.items() if v.endswith(BUNDLE) and w.endswith("テスト") and len(w) > 3}
    out = []
    for m in re.finditer(rf"{tok}(?:[・、]{tok}){{2,}}", text):
        if any(x in bad for x in re.split("[・、]", m.group(0))):
            out.append(m.group(0))
    return out


def test_文の並びの探し方():
    assert text_runs("テストの段は単体・結合・総合・受入の 4 つ") == ["単体・結合・総合・受入"]
    assert text_runs("単体・内部結合・外部結合・総合・受入") == []
    assert text_runs("フェーズ（要件定義・設計・実装・テスト・移行）") == ["要件定義・設計・実装・テスト・移行"]


def test_担当の定義と雛形と目録の文はフェーズの古い分け方の並びを書かない():
    found = []
    for pat in TEXT_FILES:
        for path in sorted(ROOT.glob(pat)):
            rel = path.relative_to(ROOT).as_posix()
            for i, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for run in text_runs(ln):
                    if (rel, run) not in TEXT_ALLOW:
                        found.append(f"{rel}:{i} {run}")
    assert not found, "フェーズの段は原本の単位で書く（単体・内部結合・外部結合・総合・受入。docs/documents.yaml の legend.phases）:\n" + "\n".join(found)
