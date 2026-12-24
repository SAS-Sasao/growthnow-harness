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
    "inquiries.py:NEEDED_BY": "問合せの回答の要る時期の選択肢（提案・要件定義・設計）。フェーズの並びでなく、答えを待つ 3 つの関門の区分で、"
                              "案件の問合せ一覧の値と docs/lists.yaml のプルダウンが同じ文字を持つ。変えると既存の問合せの値が読めなくなる",
}


def phase_of() -> dict[str, str]:
    """名前・別名 → フェーズの名前（WBS で束ねる相手があれば相手）。"""
    out = {}
    for p in P.load_phases():
        to = p.get("wbs_group") or p["name"]
        for n in [p["name"], *(p.get("aliases") or [])]:
            out[n] = to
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
            vals = n.elts
        elif isinstance(n, ast.Dict):
            vals = [k for k in n.keys if k is not None]
        else:
            continue
        hit = [names[v.value] for v in vals if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value in names]
        hit = list(dict.fromkeys(hit))
        if len(hit) >= 2:
            out.append((owner.get(id(n), ""), n.lineno, hit))
    return out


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
