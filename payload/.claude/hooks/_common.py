"""hooks の共通部品（標準ライブラリだけで動く）。"""
import fnmatch
import json
import os
import pathlib
import re
import subprocess
import sys

HOOKS = pathlib.Path(__file__).resolve().parent
LEAD_ACTIVE = ".claude/state/lead/active"   # 対話で /lead 任せる と言われた印（/lead 戻り で消す）
LEAD_MARK = "[lead-guard]"                  # 案件リードの守りで止めた印（tools/lead_run.py が数える）


def read_input(strict: bool = False) -> dict:
    """hook の入力。strict: 読めなければ例外（止める役の hook は、空の入力として通さない）。"""
    try:
        return json.load(sys.stdin)
    except Exception:
        if strict:
            raise
        return {}


def fail_closed(stop) -> None:
    """止める役の hook の最初に呼ぶ。途中で例外が起きたら stop(理由) で止める。
    hook が終了コード 0 と 2 以外で終わると Claude Code は操作を通すので、落ちた hook は守りが無いのと同じになる。"""
    def on_error(kind, _error, _trace):
        try:
            stop(f"hook の中で {kind.__name__} が起きて、確かめられなかった")
            code = 0
        except SystemExit as e:
            code = e.code or 0
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.excepthook = on_error


def root(inp: dict) -> pathlib.Path:
    return pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or HOOKS.parent.parent).resolve()


def policy() -> dict:
    return json.loads((HOOKS / "policy.json").read_text(encoding="utf-8"))


LOCAL_MODE = "デプロイのモードが local の案件。公開・反映はモードを変えてから（人が原本の値を変えて PR）"
SWITCH = ("PoC に切り替えるのは人で、人が project.yaml の run.deploy を poc にして main にマージする（AWS は aws）。"
          "切り替えた後の PoC の反映は、権限の表の N05 のとおり AI が workflow を起動し、environment の承認を人がする（マージ済みなら git fetch）")


def mode_in(text: str) -> str:
    """project.yaml の本文の run.deploy（local・poc・aws）。tools/deploy_gate.default_mode と同じく、未設定・知らない値は local
    （hooks は標準ライブラリだけで読む。run の直下の行と {…} の形だけを見る）。"""
    text = re.sub(r"(?m)(^|\s)#.*", "", text)
    block = re.search(r"(?ms)^run:(.*?)(?=^\S|\Z)", text)
    if not block:
        return "local"
    key = r"deploy[ \t]*:[ \t]*['\"]?([^\s'\",}]*)"
    if block[1].lstrip().startswith("{"):
        value = re.search(r"[{,]\s*" + key, block[1])
    else:
        indent = re.search(r"(?m)^([ \t]+)\S", block[1])
        value = indent and re.search(rf"(?m)^{indent[1]}" + key, block[1])
    mode = value[1].lower() if value else ""
    return mode if mode in ("poc", "aws") else "local"


def deploy_mode(base: pathlib.Path) -> str:
    """作業中の project.yaml のモード。ファイルが無ければ local。"""
    try:
        return mode_in((base / "project.yaml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return "local"


# git の場所を差し替える環境変数（記録を読む git には引き継がない）と、設定を差し替える環境変数
GIT_PLACE = re.compile(r"GIT_(DIR|COMMON_DIR|WORK_TREE|NAMESPACE|OBJECT_DIRECTORY|ALTERNATE_OBJECT_DIRECTORIES)")
GIT_SETTING = re.compile(r"GIT_CONFIG(_\w+)?")
GITHUB_URL = re.compile(r"(?:https://(?:[^/@\s]+@)?|ssh://git@|git@)github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?")
FETCH_MESSAGES = ("fetch", "pull", "update by push", "clone")
RECORD = "refs/remotes/origin/main"


def record_git(base: pathlib.Path, *a, as_fetch: bool = False) -> str | None:
    """origin/main の記録を読む git。失敗は None。
    ふだんは全体の設定と設定の環境変数を使わずに読む。as_fetch は fetch が使うのと同じ設定（system・global・include も）で読む。"""
    env = {k: v for k, v in os.environ.items() if not GIT_PLACE.fullmatch(k) and (as_fetch or not GIT_SETTING.fullmatch(k))}
    if not as_fetch:
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    try:
        p = subprocess.run(["git", "--no-replace-objects", *a], cwd=base, env=env, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def repo_of(url: str) -> str | None:
    """GitHub の URL が指すリポジトリ（owner/repo）。GitHub の形でなければ None。"""
    m = GITHUB_URL.fullmatch(url)
    return m[1].lower() if m else None


def untrusted_record(base: pathlib.Path) -> str | None:
    """手元の origin/main の記録を信じられない理由。信じられれば None。
    手元の記録はスクリプトで書き換えられるので、取り寄せ先の設定と、最後の fetch の値（reflog）を突き合わせる。"""
    found = record_git(base, "config", "--show-scope", "--get-regexp", r"^(url\..*\.(push)?insteadof|remote\..*\.(url|fetch))$",
                       as_fetch=True)
    urls = []
    for line in (found or "").splitlines():
        scope, _, entry = line.partition("\t")
        key, _, value = entry.partition(" ")
        own = scope in ("local", "worktree")
        if key.startswith("url.") and own:          # 全体の設定の書き換えは、下の行き先の突き合わせで見る
            return "このリポジトリの git の設定に url の insteadOf がある"
        if key == "remote.origin.url" and own:
            urls.append(value)
        elif key.startswith("remote.") and key.endswith(".fetch"):
            source, _, dest = value.lstrip("+").partition(":")
            if "remotes/origin/" in dest and not (key == "remote.origin.fetch" and source.startswith("refs/heads/")
                                                 and dest == "refs/remotes/origin/" + source[len("refs/heads/"):]):
                return f"{key} が別の枝を origin の記録に取り込む指定になっている"
    if not urls or not all(repo_of(u) for u in urls):
        return "origin の URL が GitHub の形でない"
    # 全体の設定も当てた後の行き先（insteadOf・url の足し込み）が、このリポジトリの origin と同じか
    for direction in ([], ["--push"]):
        real = record_git(base, "remote", "get-url", "--all", *direction, "origin", as_fetch=True)
        if real is None or {repo_of(u) for u in [*urls, *real.splitlines()]} != {repo_of(urls[0])}:
            return "git の設定（利用者の全体の設定を含む）で origin の行き先が別の所に変わる"
    tip = record_git(base, "rev-parse", "--verify", "--quiet", RECORD)
    log = record_git(base, "log", "-g", "-1", "--format=%H%x09%gs", RECORD)
    if log:
        last, _, message = log.partition("\t")
        if last != tip or not message.startswith(FETCH_MESSAGES):
            return "origin/main が最後の fetch の値と違う"
    else:       # clone した直後は packed-refs だけで reflog が無い。reflog の無い個別のファイルは手で置かれた形
        common = record_git(base, "rev-parse", "--git-common-dir")
        if common is None or (base / common / RECORD).is_file():
            return "origin/main に fetch の記録が無い"
    return None


def merged_mode(base: pathlib.Path) -> str:
    """main に入った project.yaml のモード（origin/main の記録を読む。読めなければ local）。
    完全な参照名と --no-replace-objects で、同じ名前の枝・タグや差し替えの指定にはだまされない。"""
    text = record_git(base, "show", f"{RECORD}:./project.yaml")
    return "local" if text is None else mode_in(text)


def local_source(base: pathlib.Path) -> str | None:
    """反映の守りが local と見るときの、その理由。作業中と main のどちらかが local なら local
    （作業中の値は AI が触れ得るので、人がマージした値も local でないときだけ外す）。main の記録が信じられないときも local。"""
    if deploy_mode(base) == "local":
        return "作業中の project.yaml の run.deploy（未設定も local）"
    if merged_mode(base) == "local":
        return "main に入った project.yaml の run.deploy（未設定・読めないときも local）"
    if why := untrusted_record(base):
        return (f"main の記録が信じられない: {why}。人が git の設定を戻して git fetch origin する（戻らないときは、人が "
                "git update-ref -d refs/remotes/origin/main の後に git fetch origin）")
    return None


def rel(path: str, base: pathlib.Path) -> str | None:
    """プロジェクトからの相対パス。プロジェクトの外なら None。"""
    p = pathlib.Path(path)
    if not p.is_absolute():
        p = base / p
    try:
        return p.resolve().relative_to(base).as_posix()
    except ValueError:
        return None


def match(path: str, globs) -> bool:
    return any(fnmatch.fnmatch(path, g) for g in globs)


def test_locks():
    """tools/test_lock.py（確定の一覧。標準ライブラリだけで動く）。"""
    sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
    import test_lock
    return test_lock


def lead_session(inp: dict) -> bool:
    """人がいない間の案件リードのセッションか（担当を含む）。人と話しているふつうのセッションは絞らない。"""
    return os.environ.get("GROWTHNOW_LEAD") == "1" or (root(inp) / LEAD_ACTIVE).exists()


def lead_config(inp: dict):
    """(tools/lead_authority のモジュール, 合わせた権限の表)。読めなければ例外（呼ぶ側は止める側に倒す）。"""
    sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
    import lead_authority
    return lead_authority, lead_authority.load(root(inp))


def who(inp: dict) -> str:
    """どの担当で起きたか。メインのセッションは空。ループ（Actions）のメインは loop-main。案件リードのメインは lead。"""
    a = inp.get("agent_type") or ""
    if not a and os.environ.get("GROWTHNOW_LOOP") == "1":
        return "loop-main"
    if not a and lead_session(inp):
        return "lead"
    return a


def deny_unsure(why: str) -> None:
    """守りの hook（PreToolUse）が確かめられなかったとき。"""
    deny(f"{why}ので止めた。コマンドなら短く分けて打ち直す。続けて止まるときは人を呼ぶ"
         "（人が .claude/hooks/ の変更を git diff で見て戻し、uv sync を打つ）")


def deny(reason: str) -> None:
    if os.environ.get("GROWTHNOW_LEAD") == "1" and not reason.startswith(LEAD_MARK):
        reason = f"{LEAD_MARK} {reason}"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def context(event: str, text: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, ensure_ascii=False))
