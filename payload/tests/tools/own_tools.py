"""道具と守りの写しを、どの案件でもない場所に 1 つ作る。

launch は、道具のある案件で無人の作業が動いていると、承認の前の入口を起こさない。この木の道具をそのまま打つと、
隣で回っている試験（無人の目印を付けて hook や道具を打つ物）まで無人の作業に見え、入口を起こす試験が時々落ちる。入口を起こす試験は、この写しを打つ。"""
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
