"""道具と守りの写しを、どの案件でもない場所に 1 つ作る。

launch は、道具のある案件で無人の作業が動いていると、承認の前の入口を起こさない。この木の道具をそのまま打つと、
隣で回っている試験（無人の目印を付けて hook や道具を打つ物）まで無人の作業に見え、入口を起こす試験が時々落ちる。入口を起こす試験は、この写しを打つ。

守りは、案件の直下の作り方の定義とデプロイのモードで答えが変わる。この木を案件として渡すと、配った先の案件の決めで試験が落ちる。守りの試験は、plain() が返す素の案件を渡す。"""
import functools
import pathlib
import shutil
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
KEEP = []                                                           # 試験の過程が終わるまで残し、終わったら消える


@functools.cache
def own() -> pathlib.Path:
    KEEP.append(tempfile.TemporaryDirectory(prefix="own-tools-"))
    at = pathlib.Path(KEEP[-1].name).resolve()
    for d in ("tools", ".claude/hooks"):
        shutil.copytree(ROOT / d, at / d, ignore=shutil.ignore_patterns("__pycache__"))
    return at


@functools.cache
def plain() -> pathlib.Path:
    """同梱の組み合わせの、作ったままの案件: 作り方の定義が無く、デプロイのモードは local。守りが読む物だけを置く。"""
    KEEP.append(tempfile.TemporaryDirectory(prefix="plain-case-"))
    at = pathlib.Path(KEEP[-1].name).resolve() / "case"
    for d in ("tools", "templates/standards", ".claude"):
        shutil.copytree(ROOT / d, at / d, ignore=shutil.ignore_patterns("__pycache__", "state", "settings.local.json"))
    (at / "project.yaml").write_text("run:\n  deploy: local\n", encoding="utf-8")
    return at
