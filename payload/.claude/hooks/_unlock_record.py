"""確定した試験を外す承認の記録（docs/00-project/test-unlocks.yaml）に書く命令を見つける（guard_bash が、担当と人がいない間に使う。標準ライブラリだけで動く）。

手元のファイルに書く形のほかに、GitHub の API で main に直に書く形・中の言語で書く形・フォルダを移ってから書く形を見る。
読むだけの命令と、文の中（コメント・申し出・コミットの題）に名前が出るだけの命令は通し、どちらとも言い切れない物は止める。
限り: 文字の照合なので、名前が命令の中に出ない形（別のファイルに書いた台本・変数で組み立てた名前）は見えない。最後は枝の保護と CODEOWNERS の承認が止める。"""
import re
from urllib.parse import unquote

from _lead_bash import SHELLS, segments, shell_args, unwrap
from _shell_text import read_shell

NAME = "test-unlocks"
PATH = f"docs/00-project/{NAME}.yaml"
TOLD = f"{PATH}（確定した試験を外す承認の記録）は人だけが書く。理由を書いて tools/lock_release.py ask で申し出て、次へ進む"
READS = ("cat", "head", "tail", "less", "grep", "rg", "egrep", "fgrep", "ls", "wc", "stat", "file", "diff", "cmp", "sha256sum", "test", "[", "[[", "echo", "printf", "yq", "jq", "git-tag-read", "cd", "sort", "uniq", "cut")
CODE = re.compile(r"(python[\d.]*|node|perl|ruby|php|deno|bun|awk|gawk)")
GIT_WRITES = {"apply", "am", "checkout", "restore", "update-index", "rm", "mv", "read-tree", "hash-object", "cherry-pick", "revert", "stash", "reset", "fast-import"}
WEB_WRITES = re.compile(r"(?<!\S)(-X|--request|--method|-d|-f|-F|-T|--data\S*|--(raw-)?field|--input|--json|--upload-file|--(post|body)-\S*)(?=[=\s]|$|[A-Z])")


def named(words: list[str]) -> bool:
    return NAME in unquote(" ".join(words)).lower()


def writes(words: list[str], stdin: bool) -> bool:
    """1 つの命令が記録に書くか。stdin は、heredoc の本文に記録の名前があるか。"""
    head, text = words[0].rpartition("/")[2], " ".join(words)
    code = next((i for i, w in enumerate(words) if CODE.fullmatch(w.rpartition("/")[2])), None)
    if code is not None and head not in ("git", "gh"):
        rest = words[code + 1:]
        inline = not rest or rest[0] == "-" or any(re.match(r"-\w*[ceE]$|--eval|--print", w) for w in rest[:3]) or "awk" in words[code]
        return inline and (named(rest) or stdin)                 # 道具のファイルを走らせる形は、引数の文に名前が出てもよい
    if head == "git":
        return bool(GIT_WRITES & set(words[1:4])) and (named(words) or stdin)
    if head == "patch":
        return named(words) or stdin
    if not named(words):
        return False
    if head == "gh" and words[1:2] != ["api"]:
        return False
    if head in ("gh", "curl", "wget"):
        get = re.search(r"(-X|--request|--method)[=\s]*GET\b", text)
        return bool(WEB_WRITES.search(text)) and not get and (head != "gh" or bool(re.search(r"contents/|/git/|graphql", unquote(text))))
    if head == "sed":
        return any(re.match(r"-[a-zA-Z]*i|--in-place", w) for w in words[1:]) or bool(re.search(r"(^|[;\d/$ ])w\s", text))
    if head in ("cp", "rsync", "install"):
        to = words[-1].split("/")
        return to[:2] != ["", "tmp"] or ".." in to                # 一時の置き場へ写して読む形だけを通す
    return head not in READS


def record_written(cmd: str, depth: int = 0) -> bool:
    if NAME not in unquote(cmd).lower():
        return False
    found = read_shell(cmd)
    if found is None or depth > 4:
        return True                                              # 引用符や括弧が読み切れない
    plain, inner = found
    if re.search(rf"(?<![0-9&])[0-9&]?>{{1,2}}\|?\s*[\"']?[^\s;&|<>\"']*{NAME}", plain, re.I):
        return True
    body = "<<" in cmd and NAME not in unquote(plain).lower()
    for part in segments(plain):
        env, words = unwrap(part)
        if named(env) or {"xargs", "parallel"} & {w.rpartition("/")[2] for w in part[:3]}:
            return True                                          # 変数か、後から渡す形。書く所が読めない
        if not words:
            continue
        if words[0].rpartition("/")[2] in SHELLS:
            code = shell_args(words)[0]
            if record_written(code, depth + 1) if code else body:
                return True
        elif writes(words, body):
            return True
    return any(record_written(x, depth + 1) for x in inner)
