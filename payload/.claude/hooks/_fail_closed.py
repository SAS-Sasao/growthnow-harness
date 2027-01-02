"""止める役の hook が、途中で落ちても通さないための部品。
_common.py とは別のファイルにする。同期は案件が変えた _common.py を残すので、そこに足すと、新しい hook が読み込みで落ちる。"""
import json
import os
import sys


def fail_closed(stop) -> None:
    """hook の最初に呼ぶ。途中で例外が起きたら stop(理由) で止める。
    hook が終了コード 0 と 2 以外で終わると Claude Code は操作を通すので、落ちた hook は守りが無いのと同じになる。
    これを呼ぶ前に落ちたとき（構文エラー・部品が無い）は、起動口の run.sh が止める。"""
    def on_error(kind, _error, _trace):
        here = os.path.dirname(os.path.abspath(__file__))
        if here.endswith("/growthnow-after/code/.claude/hooks"):         # 守りの写しの側。起動口を外して、案件の側で見直す（写しは after_bash が作り直す）
            try:
                os.unlink(os.path.join(here, "run.sh"))
            except OSError:
                pass
            os._exit(3)
        try:
            stop(f"hook の中で {kind.__name__} が起きて、確かめられなかった")
            code = 0
        except SystemExit as e:
            code = e.code or 0
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.excepthook = on_error


def read_strict() -> dict:
    """hook の入力。読めなければ例外にする（空の入力として通さない）。"""
    return json.load(sys.stdin)


def deny_unsure(why: str) -> None:
    """守りの hook（PreToolUse）が確かめられなかったとき。"""
    from _common import deny
    deny(f"{why}ので止めた。コマンドなら短く分けて打ち直す。続けて止まるときは人を呼ぶ"
         "（人が .claude/hooks/ の変更を git diff で見て戻し、uv sync を打つ）")
