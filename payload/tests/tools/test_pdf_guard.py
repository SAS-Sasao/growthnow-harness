"""PDF と絵の部品（pymupdf）の、メモリー不足と OS 側の失敗を黙って「絵なし」にしないこと（tools/pdf_guard.py）。

pymupdf は、メモリーを取れないときも、書き出せないときも、MemoryError や OSError でなく自前の例外（FzErrorSystem）を出す。
広い受け止めがそれを拾うと、絵の欠けた成果物が、誤りも知らせも無くできる。
"""
import ast
import pathlib
import subprocess
import sys

import pytest

pymupdf = pytest.importorskip("pymupdf")

import cloud_figure as CF  # noqa: E402
import pdf_guard  # noqa: E402
import render_slides as RS  # noqa: E402

TOOLS = pathlib.Path(pdf_guard.__file__).parent
NO_MEMORY = "code=2: malloc (400000000 bytes) failed"
NO_FILE = "code=2: cannot open file 'x.png': No such file or directory"


@pytest.mark.parametrize("message, want", [(NO_MEMORY, MemoryError), ("calloc (2 x 8 bytes) failed", MemoryError),
                                           ("realloc (9 bytes) failed", MemoryError), (NO_FILE, OSError)])
def test_OS_側の失敗は_Python_の例外にして上へ渡す(message, want):
    with pytest.raises(want):
        with pdf_guard.guard():
            raise pymupdf.mupdf.FzErrorSystem(message)


@pytest.mark.parametrize("broken", [b"", "壊れた <svg".encode()])
def test_壊れた絵や無い絵は_そのままの例外(tmp_path, broken):
    (tmp_path / "a.svg").write_bytes(broken)
    for path, want in ((tmp_path / "a.svg", pymupdf.FileDataError), (tmp_path / "none.svg", pymupdf.FileNotFoundError)):
        with pytest.raises(want):
            with pdf_guard.guard():
                pymupdf.open(str(path))


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="使える番地の上限を付けて起こす（Linux）")
def test_本物のメモリー不足が_MemoryError_になる(tmp_path):
    """文の照らし方が pymupdf の実際の出方と合っていること。"""
    (tmp_path / "big.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="5000" height="5000"><rect width="9" height="9"/></svg>')
    code = f"""
import resource, sys
sys.path.insert(0, {str(TOOLS)!r})
import pdf_guard, pymupdf
doc = pymupdf.open({str(tmp_path / "big.svg")!r})
now = int(next(x.split()[1] for x in open("/proc/self/status") if x.startswith("VmSize:"))) * 1024
resource.setrlimit(resource.RLIMIT_AS, (now + 64 * 2 ** 20,) * 2)
try:
    with pdf_guard.guard():
        doc[0].get_pixmap(dpi=144, alpha=True)
except MemoryError:
    print("MemoryError")
"""
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert r.stdout.strip() == "MemoryError", r.stderr[-600:]


def icon_png(monkeypatch, tmp_path):
    monkeypatch.setitem(CF._PNG, "dir", tmp_path)
    return lambda: CF._png(next((TOOLS.parent / "templates" / "icons").rglob("*.svg")).relative_to(TOOLS.parent / "templates" / "icons").as_posix())


def tech_icon(monkeypatch, tmp_path):
    monkeypatch.setitem(RS._ICON_CACHE, "dir", tmp_path)
    monkeypatch.setitem(RS._ICON_CACHE, "table", [("Amazon S3", next(RS.ICONS.rglob("*.svg")).relative_to(RS.ICONS).as_posix())])
    return lambda: RS.tech_icons("Amazon S3")


@pytest.mark.parametrize("place", [icon_png, tech_icon])
@pytest.mark.parametrize("message, want", [(NO_MEMORY, MemoryError), (NO_FILE, OSError)])
def test_アイコンは_メモリー不足や書けないときに_黙って外さない(monkeypatch, tmp_path, place, message, want):
    call = place(monkeypatch, tmp_path)

    def short(*a, **k):
        raise pymupdf.mupdf.FzErrorSystem(message)
    monkeypatch.setattr(pymupdf, "open", short)
    with pytest.raises(want):
        call()


@pytest.mark.parametrize("place, none", [(icon_png, None), (tech_icon, [])])
def test_アイコンの絵が壊れているときは_今までどおり絵なし(monkeypatch, tmp_path, place, none):
    call = place(monkeypatch, tmp_path)

    def broken(*a, **k):
        raise pymupdf.FileDataError("壊れている")
    monkeypatch.setattr(pymupdf, "open", broken)
    assert call() == none


def _guarded(node) -> bool:
    return isinstance(node, ast.Call) and ast.unparse(node.func) == "pdf_guard.guard"


def test_pymupdf_を使う所は_全部この部品を通す():
    """後から足した呼び出しが素通りしないように、pymupdf を読み込む関数の全部で、読み込みより後の呼び出しが部品の中にあることを見る。"""
    bare, found = [], 0
    for p in sorted(TOOLS.glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        assert not [x for x in tree.body if isinstance(x, (ast.Import, ast.ImportFrom))
                    and any(a.name in ("pymupdf", "fitz") for a in x.names)], f"{p.name}: pymupdf は関数の中で読み込む"
        for f in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            names = {a.asname or a.name for x in ast.walk(f) if isinstance(x, ast.Import) for a in x.names if a.name in ("pymupdf", "fitz")}
            if not names:
                continue
            found += 1
            if any(_guarded(d) for d in f.decorator_list):
                continue
            inside = {id(x) for w in ast.walk(f) if isinstance(w, ast.With) and any(_guarded(i.context_expr) for i in w.items) for x in ast.walk(w)}
            bare += [(p.name, x.lineno) for x in ast.walk(f) if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)
                     and isinstance(x.func.value, ast.Name) and x.func.value.id in names and x.func.attr == "open" and id(x) not in inside]
    assert found >= 8 and bare == []
