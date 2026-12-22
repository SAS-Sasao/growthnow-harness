"""gen_fingerprint — 生成器のうち、出来上がりに効き得る定義だけを取り出す（成果物の指紋の対象を絞る。backlog 151）。

PowerPoint の指紋を生成器のファイル丸ごとで作ると、同じファイルの Excel・Word・HTML 向けの直しでも古くなる。
そこで入口の生成器（render_slides）から名前の参照をたどり、届く定義の本文だけを返す。手で保つ一覧は持たない。

たどり方（迷う所は広く取る。取りこぼすと、見た目が変わったのに古くならない）:
- `別名.名前`・`from X import 名前`・同じファイルの名前の参照をたどる（関数の中の import も見る）
- 定義でない一番外側の文と、飾り（decorator）の付いた定義は、そのモジュールに届けば常に含める
- 別名をそのまま渡す（getattr 等）・定義の見つからない名前・globals()・sys.modules は、そのモジュールを丸ごと含める
コメントと空行は、定義の中のものだけが指紋に入る。
"""
from __future__ import annotations

import ast
import functools
import pathlib


def _bound(node) -> list | None:
    """一番外側の文が定義する名前。None は定義でない文（常に含める）。"""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name).split(".")[0] for a in node.names]
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = []
        for t in targets:
            for x in t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t]:
                if not isinstance(x, ast.Name):   # X["a"] = … や X.b = … は常に含める
                    return None
                names.append(x.id)
        return names
    return None


def _skipped(node) -> bool:
    """出来上がりに効かない文（説明の文字列・`if __name__ == "__main__":`・__future__）。"""
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return True
    if isinstance(node, ast.ImportFrom) and node.module == "__future__":
        return True
    return isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and getattr(node.test.left, "id", "") == "__name__"


class _Module:
    def __init__(self, path: pathlib.Path, local: set):
        self.text = path.read_text(encoding="utf-8")
        tree = ast.parse(self.text)
        self.items = [n for n in tree.body if not _skipped(n)]
        self.by_name: dict = {}
        self.always = []
        for i, node in enumerate(self.items):
            names = _bound(node)
            if names is None or getattr(node, "decorator_list", None):
                self.always.append(i)
            for n in names or []:
                self.by_name.setdefault(n, []).append(i)
        self.aliases: dict = {}   # 別名 → 同じ tools/ のモジュール
        self.from_names: dict = {}   # 名前 → (モジュール, 元の名前)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name in local:
                        self.aliases[a.asname or a.name] = a.name
            elif isinstance(node, ast.ImportFrom) and node.module in local and not node.level:
                for a in node.names:
                    self.from_names[a.asname or a.name] = (node.module, a.name)

    def source(self, indexes) -> str:
        lines = self.text.splitlines()
        out = []
        for i in sorted(indexes):
            node = self.items[i]
            start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
            out.append("\n".join(lines[start - 1:node.end_lineno]))
        return "\n".join(out)


def _walk(tools: pathlib.Path, entry: str, roots: tuple) -> dict:
    local = {p.stem for p in tools.glob("*.py")}
    mods: dict = {}
    taken: dict = {}   # モジュール → 含める文の番号
    whole: set = set()
    queue: list = []

    def module(name: str) -> _Module:
        if name not in mods:
            mods[name] = _Module(tools / f"{name}.py", local)
            taken[name] = set()
            queue.extend((name, i) for i in _take(name, mods[name].always))
        return mods[name]

    def _take(name: str, indexes) -> list:
        new = [i for i in indexes if i not in taken[name]]
        taken[name].update(new)
        return new

    def take_whole(name: str) -> None:
        m = module(name)
        whole.add(name)
        queue.extend((name, i) for i in _take(name, range(len(m.items))))

    def need(name: str, attr: str) -> None:
        if attr.startswith("__") and attr.endswith("__"):
            return
        m = module(name)
        if attr in m.from_names:
            need(*m.from_names[attr])
        if attr in m.aliases:
            take_whole(m.aliases[attr])
        if attr in m.by_name:
            queue.extend((name, i) for i in _take(name, m.by_name[attr]))
        elif attr not in m.from_names and attr not in m.aliases:
            take_whole(name)

    take_whole(entry)
    for mod, attr in roots:
        need(mod, attr)
    while queue:
        name, i = queue.pop()
        m = mods[name]
        consumed = set()
        for x in ast.walk(m.items[i]):   # 幅優先なので、属性は中の名前より先に来る
            if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name):
                if x.value.id in m.aliases:
                    consumed.add(id(x.value))
                    need(m.aliases[x.value.id], x.attr)
                elif x.value.id == "sys" and x.attr == "modules" and name != entry:
                    take_whole(name)
            elif isinstance(x, ast.Name) and id(x) not in consumed:
                if x.id == "globals":
                    take_whole(name)
                elif x.id in m.aliases:
                    take_whole(m.aliases[x.id])
                else:
                    if x.id in m.from_names:
                        need(*m.from_names[x.id])
                    if x.id in m.by_name:
                        queue.extend((name, j) for j in _take(name, m.by_name[x.id]))
    return {n: m.text if n in whole else m.source(taken[n]) for n, m in mods.items()}


@functools.lru_cache(maxsize=8)
def _cached(tools: str, entry: str, roots: tuple, stamp: tuple) -> dict:
    return _walk(pathlib.Path(tools), entry, roots)


def reachable(tools: pathlib.Path, entry: str, roots: tuple = ()) -> dict:
    """{モジュール名: 指紋に入れる本文}。entry は丸ごと、ほかは entry と roots（(モジュール, 名前)）から届く定義だけ。"""
    stamp = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(tools.glob("*.py")))
    return _cached(str(tools), entry, tuple(roots), stamp)
