"""CI の道具を入れる台本（tools/ci_apt.sh）。取得は時間の上限を付けて 3 回まで試し、入れる段は途中で止めない。

apt-get と sudo は偽物を PATH の先頭に置く（手元のパッケージには触らない）。
"""
import os
import pathlib
import shutil
import subprocess
import sys
import textwrap

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "tools/ci_apt.sh"
pytestmark = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("timeout"), reason="bash と coreutils の timeout が要る")


def run(tmp_path, group, fail=0, sleep=0, **env):
    """(終了コード, apt-get の呼び出しの列, 出力)。download は fail 回まで失敗し、sleep 秒かかる。"""
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
    (bin_ / "apt-get").write_text(textwrap.dedent("""\
        #!/bin/sh
        echo "$*" >> "$LOG"
        case "$*" in
          *--download-only*)
            sleep "$SLEEP"
            n=$(grep -c -- --download-only "$LOG")
            [ "$n" -le "$FAIL" ] && exit 100 ;;
        esac
        exit 0
        """))
    for f in bin_.iterdir():
        f.chmod(0o755)
    log = tmp_path / "log"
    log.write_text("")
    r = subprocess.run(["bash", str(SCRIPT), group], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "LOG": str(log),
                            "FAIL": str(fail), "SLEEP": str(sleep), "APT_CACHE": str(tmp_path / "cache"), **env})
    return r.returncode, log.read_text().splitlines(), r.stdout + r.stderr


def kinds(calls):
    return ["update" if c.endswith(" update") else "autoclean" if c.endswith(" autoclean")
            else "download" if "--download-only" in c else "install" for c in calls]


def test_取得してから入れ_取ったパッケージは決めた場所に置く(tmp_path):
    code, calls, _ = run(tmp_path, "office")
    assert code == 0 and kinds(calls) == ["update", "download", "install", "autoclean"]   # 古い版の .deb を置き場に積まない
    assert all(f"Dir::Cache::Archives={tmp_path / 'cache'}" in c for c in calls) and (tmp_path / "cache/partial").is_dir()
    assert "libreoffice-impress" in calls[-2] and "fonts-noto-cjk" in calls[-2]


def test_HTML_の組はフォントだけを入れる(tmp_path):
    code, calls, _ = run(tmp_path, "fonts")
    assert code == 0 and "fonts-noto-cjk" in calls[-2] and "libreoffice" not in " ".join(calls)


def test_取得の失敗は_3_回まで試し_3_回とも駄目なら入れずに落ちる(tmp_path):
    code, calls, out = run(tmp_path, "office", fail=2)
    assert code == 0 and kinds(calls) == ["update", "download", "download", "download", "install", "autoclean"] and "再試行" in out
    code, calls, out = run(tmp_path, "office", fail=3)
    assert code != 0 and "install" not in kinds(calls) and kinds(calls).count("download") == 3


def test_取得が時間の上限を超えたら打ち切って試し直す(tmp_path):
    code, calls, _ = run(tmp_path, "office", sleep=5, APT_DOWNLOAD_LIMIT="1")
    assert code != 0 and kinds(calls).count("download") == 3 and "install" not in kinds(calls)


def test_知らない組は落ちる(tmp_path):
    assert run(tmp_path, "nothing")[0] != 0
