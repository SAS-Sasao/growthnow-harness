"""案件の設定と担当で決まる Bash の守りの判定（guard_bash が使う。標準ライブラリだけで動く）。

- publish_reason: 外へ公開・反映するコマンド（デプロイのモードが local の案件で止める）
- mode_file_write: project.yaml（反映の守りが読む値）を書き換え得るコマンド
- moves_remote_record: origin/main の記録を手で動かす git の操作
- change_approval_reason・unreadable_workflow・approval_marks: 追加開発の変更の承認（人だけが GitHub の画面で起動する）を、起動する・手で書くコマンドと書き込み
- dependency_reason: アプリの依存の定義と lock を書き換えるコマンド
コマンドの文字列で見分けるため漏れは残る（シェルのスクリプトの中身・MCP の道具は見ない）。"""
import pathlib
import re

from _lead_bash import SHELLS, expand, segments, unwrap, uv_command

# 道具の別の名前（npm のパッケージ名・短い名前）→ 表で引く名前
ALIASES = {"vc": "vercel", "netlify-cli": "netlify", "ntl": "netlify", "aws-cdk": "cdk", "firebase-tools": "firebase",
           "flyctl": "fly", "@railway/cli": "railway", "localtunnel": "lt", "neon": "neonctl", "tofu": "terraform",
           "terragrunt": "terraform", "podman": "docker", "docker-compose": "compose", "awscli": "aws"}
# 値を次の語に取る指定（副コマンドを拾うときに値を飛ばす）
VALUE_OPTIONS = {
    "vercel": ("--token", "-t", "--cwd", "--scope", "-S", "--local-config", "-A", "--global-config", "-Q", "--team", "-T"),
    "aws": ("--profile", "--region", "--endpoint-url", "--output", "--query", "--color", "--ca-bundle", "--cli-binary-format",
            "--cli-read-timeout", "--cli-connect-timeout"),
    "cdk": ("--profile", "--app", "-a", "--context", "-c", "--output", "-o", "--outputs-file", "--require-approval", "--region"),
    "gh": ("-R", "--repo", "-f", "--raw-field", "-F", "--field", "-r", "--ref", "-X", "--method", "-H", "--header"),
    "docker": ("-H", "--host", "--context", "--config", "-l", "--log-level", "-f", "--file", "-p", "--project-name",
               "--project-directory", "--env-file", "--profile", "--builder"),
    "terraform": (), "netlify": ("--auth", "--site", "--filter"),
    "npm": ("--prefix", "--registry", "--workspace", "-w"), "pnpm": ("-C", "--dir", "--filter", "-F"), "yarn": ("--cwd",),
}
# 「この副コマンドだけ通す」道具（ほかの副コマンドと、副コマンドなしは公開・反映とみなす）
READ_ONLY = {
    "vercel": ("dev", "build", "ls", "list", "inspect", "logs", "log", "whoami", "help", "pull", "login", "logout"),
    "cdk": ("synth", "synthesize", "diff", "ls", "list", "doctor", "context", "init", "acknowledge", "notices", "docs",
            "version", "metadata", "flags"),
    "ngrok": ("version", "help", "config", "update"),
    "lt": (),
    "neonctl": ("help",),
    "surge": (),
}
# 「この副コマンドは止める」道具
PUBLISHING = {
    "netlify": ("deploy", "init", "watch", "api"),
    "wrangler": ("deploy", "publish", "versions", "rollback", "secret"),
    "fly": ("deploy", "launch", "machine", "m", "scale", "ips", "certs", "secrets"),
    "railway": ("up", "deploy", "redeploy", "domain", "add", "init", "down"),
    "terraform": ("apply", "destroy", "import"),
    "pulumi": ("up", "destroy", "import"),
    "sam": ("deploy", "sync", "delete", "publish"),
    "serverless": ("deploy", "remove"), "sls": ("deploy", "remove"),
    "amplify": ("publish", "push", "delete"),
    "eb": ("deploy", "create"),
    "twine": ("upload",),
}
# gh workflow run・enable で通す workflow（アプリをどこにも反映しないもの）。名前が読めないものは止める
QUIET_WORKFLOWS = ("ci", "spec-check", "spec-release", "req-release", "visual-check", "docs-pages", "build-loop")
AWS_READ = ("describe", "get", "list", "ls", "head", "help", "lookup", "validate", "search", "filter", "batch-get", "query",
            "scan", "wait", "tail")
LOCAL_URL = re.compile(r"https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)")
PUBLISH_URL = re.compile(r"api\.github\.com/\S*dispatches|api\.vercel\.com/v1/integrations/deploy|api\.netlify\.com/build_hooks")
SSH_VALUE = "bcDEeFIiJLlmOoPpSWw"
DEPLOY_SCRIPT = re.compile(r"(^|/)deploy/[^/]+\.sh$")
# unwrap が外さない前置きと、その値を次の語に取る指定（unwrap 側が外すようになれば、ここは素通りになる）
PREFIXES = {"nice": ("-n", "--adjustment"), "ionice": ("-c", "-n", "-p"), "stdbuf": ("-i", "-o", "-e"), "setsid": (),
            "sudo": ("-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U"), "doas": ("-u", "-C"),
            "xargs": ("-I", "-n", "-P", "-L", "-d", "-E", "-a", "-s")}


def tool_name(word: str) -> str:
    """語を道具の名前にする。場所（./node_modules/.bin/）と版（@69.5.1）は外す。"""
    if word.startswith("@"):
        name = "@" + word[1:].split("@")[0]
    else:
        name = word.rpartition("/")[2].split("@")[0]
    return ALIASES.get(name, name)


def positionals(tool: str, args: list[str]) -> list[str]:
    out, takes = [], VALUE_OPTIONS.get(tool, ())
    rest = list(args)
    while rest:
        a = rest.pop(0)
        if a.startswith("-") and a != "-":
            if a in takes and rest:
                rest.pop(0)
        else:
            out.append(a)
    return out


def option_value(args: list[str], *names: str) -> str | None:
    for i, a in enumerate(args):
        key, eq, value = a.partition("=")
        if key in names:
            return value if eq else (args[i + 1] if i + 1 < len(args) else "")
    return None


def runner_target(words: list[str]) -> list[str] | None:
    """npx・pnpm dlx・uv run などの、後ろで走らせる語。そういう形でなければ None。"""
    head, rest = tool_name(words[0]), list(words[1:])
    if head == "uv":
        _, sub, inner = uv_command(words)
        if sub == "run" and inner:
            return inner
        if sub == "tool" and "run" in words:
            rest = words[words.index("run") + 1:]
        else:
            return None
    elif head in ("npm", "pnpm", "yarn", "bun"):
        found = positionals(head if head in VALUE_OPTIONS else "npm", rest)
        if not found:
            return None
        if found[0] in ("exec", "x", "dlx"):
            rest = rest[rest.index(found[0]) + 1:]
        elif head in ("pnpm", "yarn") and (tool_name(found[0]) in READ_ONLY or tool_name(found[0]) in PUBLISHING):
            return rest[rest.index(found[0]):]                 # pnpm vercel deploy
        else:
            return None
    elif head == "python" or re.fullmatch(r"python[\d.]*", head):
        return rest[rest.index("-m") + 1:] if "-m" in rest[:-1] else None
    elif head not in ("npx", "bunx", "pnpx", "uvx", "pipx"):
        return None
    if head == "pipx" and rest[:1] == ["run"]:
        rest = rest[1:]
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option == "--":
            break
        if option in ("-c", "--call") and rest:
            return ["sh", "-c", rest[0]]
        if option in ("-p", "--package", "--from", "--with", "--python") and rest:
            rest.pop(0)
    return rest or None


def bare(words: list[str]) -> list[str]:
    """前置き（nice・sudo など。重ね書きも）と、timeout の指定の残りの秒数を外した語。eval は sh -c の形にする。"""
    words = list(words)
    while words:
        name = words[0].rpartition("/")[2]
        if name in PREFIXES:
            takes, words = PREFIXES[name], words[1:]
            while words and words[0].startswith("-"):
                if words.pop(0) in takes and words:
                    words.pop(0)
        elif re.fullmatch(r"\d+(\.\d+)?[smhd]?", name):        # timeout -s KILL 60 の 60（コマンドの名前は数だけにならない）
            words = words[1:]
        elif name == "eval" and len(words) > 1:
            return ["sh", "-c", " ".join(words[1:])]
        else:
            rest = unwrap(words)[1]
            if rest == words:
                return words
            words = rest
    return words


def commands(cmd: str, depth: int = 0):
    """コマンドの中で走らせる語の並び。前置き・bash -c の中・$( ) の中・npx などの後ろまで。"""
    text = cmd.replace("`", " ; ")
    found = [words for _, words in expand(text)]
    if depth < 2:      # 引用符の中の $( ) はシェルが走らせる（heredoc の本文は走らせる語ではないので読まない）
        for inner in re.findall(r"\$\(([^()]*)\)", text):
            if "<<" not in inner:
                yield from commands(inner, depth + 1)
    for words in found:
        words = bare(words)
        for _ in range(4):
            if not words:
                break
            yield words
            if tool_name(words[0]) in SHELLS and depth < 2:
                for i, a in enumerate(words[1:-1], 1):
                    if re.fullmatch(r"-\w*c", a):
                        yield from commands(words[i + 1], depth + 1)
            target = runner_target(words)
            words = bare(target) if target else []


def reverse_forward(args: list[str]) -> bool:
    """ssh の -R（相手の側の口を手元へつなぐ = 手元を外へ出す）。"""
    rest, hosts = list(args), 0
    while rest and hosts < 2:                      # 接続先の次の語からは、相手で走らせるコマンド
        a = rest.pop(0)
        if not a.startswith("-") or a == "-":
            hosts += 1
            continue
        for i, c in enumerate(a[1:], 1):
            if c == "R":
                return True
            if c in SSH_VALUE:
                value = a[i + 1:] or (rest.pop(0) if rest else "")
                if c == "o" and value.lower().startswith("remoteforward"):
                    return True
                break
    return False


def aws_publishes(args: list[str]) -> bool:
    if "--version" in args or LOCAL_URL.match(option_value(args, "--endpoint-url") or ""):
        return False
    found = positionals("aws", args)
    if len(found) < 2 or found[0] in ("configure", "help", "sso"):
        return False
    service, op = found[0], found[1]
    if service == "s3" and op in ("cp", "sync"):
        return any(a.startswith(("s3://", "$")) for a in found[3:])     # 行き先が S3。手元への取り込みは通す
    return not op.startswith(AWS_READ)


def workflow_publishes(args: list[str]) -> bool:
    found = positionals("gh", args)
    if found[:1] == ["api"]:
        return any("dispatches" in a for a in args)
    if found[:2] not in (["workflow", "run"], ["workflow", "enable"]):
        return False
    name = found[2] if len(found) > 2 else ""
    return re.sub(r"\.ya?ml$", "", name.rpartition("/")[2]) not in QUIET_WORKFLOWS


def tunnels(words: list[str]) -> str | None:
    """1 つのコマンドが手元の口を外に出す（鍵の要らないものも含む）なら、その呼び名。"""
    head, args = tool_name(words[0]), words[1:]
    if args and args[0] in ("--version", "--help", "-h", "version"):
        return None
    found = positionals(head, args)
    sub = found[0] if found else ""
    if head in ("ssh", "autossh"):
        return "ssh -R" if reverse_forward(args) else None
    if head == "tailscale":
        return "tailscale funnel" if sub == "funnel" and found[1:2] not in (["status"], ["reset"]) and found[-1:] != ["off"] else None
    if head == "cloudflared":
        return "cloudflared tunnel" if "--url" in args or (sub == "tunnel" and found[1:2] not in (["list"], ["info"], ["help"])) else None
    if head == "ngrok":
        return f"ngrok {sub}" if sub and sub not in READ_ONLY["ngrok"] else None
    return "lt" if head == "lt" else None


def publishes(words: list[str]) -> str | None:
    """1 つのコマンドが外へ公開・反映するなら、その呼び名。"""
    head, args = tool_name(words[0]), words[1:]
    if DEPLOY_SCRIPT.search(words[0]) or head in (*SHELLS, "source", "."):
        return next((a for a in [words[0], *args] if DEPLOY_SCRIPT.search(a)), None)
    if args and args[0] in ("--version", "--help", "-h", "version"):
        return None
    if what := tunnels(words):
        return what
    found = positionals(head, args)
    sub = found[0] if found else ""
    shown = f"{head} {sub}".strip()
    if head in ("curl", "wget", "http", "https"):
        return head if any(PUBLISH_URL.search(a) for a in args) else None
    if head == "gh":
        return f"gh {' '.join(found[:3])}" if workflow_publishes(args) else None
    if head == "aws":
        return "aws " + " ".join(found[:2]) if aws_publishes(args) else None
    if head == "docker":
        push = sub == "push" or found[1:2] == ["push"] or "--push" in args or \
            (sub in ("buildx", "build") and any("type=registry" in a or "push=true" in a for a in args))
        return "docker push" if push else None
    if head == "compose":
        return "docker compose push" if "push" in found[:1] else None
    if head == "vercel":
        if sub == "env" and found[1:2] in (["ls"], ["pull"], ["list"]):
            return None
        return None if sub in READ_ONLY["vercel"] else shown
    if head == "netlify" and (sub.startswith(("sites:", "env:set", "env:unset", "env:import")) or (sub == "dev" and "--live" in args)):
        return shown
    if head == "wrangler" and sub == "pages" and found[1:2] in (["deploy"], ["publish"]):
        return "wrangler pages deploy"
    if head == "terraform" and sub == "state" and found[1:2] in (["rm"], ["push"]):
        return "terraform state"
    if head in ("firebase", "gcloud", "copilot") and any(p == "deploy" or p.endswith(":deploy") for p in found):
        return f"{head} deploy"
    if head == "az" and (found[:2] == ["webapp", "up"] or (sub == "deployment" and "create" in found)):
        return "az " + " ".join(found[:3])
    if head in ("npm", "pnpm", "yarn", "bun", "uv") and (sub == "publish" or found[:2] == ["npm", "publish"]):
        return f"{head} publish"
    if head in ("npm", "pnpm", "yarn", "bun"):
        script = found[1] if sub in ("run", "run-script") and len(found) > 1 else sub
        return f"{head} run {script}" if script.startswith("deploy") else None
    if head == "make":
        return next((f"make {p}" for p in found if p.startswith(("deploy", "publish"))), None)
    if head in ("vercel", "cdk", "neonctl", "surge"):
        if head in ("cdk", "neonctl") and not sub:
            return None
        return None if sub in READ_ONLY[head] else shown
    return shown if sub in PUBLISHING.get(head, ()) else None


def publish_reason(cmd: str) -> str | None:
    return next((what for words in commands(cmd) if (what := publishes(words))), None)


# 人の承認と鍵の設定（environment・承認の待ち・secret・変数）。AI は読むだけ。変数は、本番の承認の例外（DEPLOY_APPROVAL）を持つ
APPROVAL_PATH = re.compile(r"pending_deployments|/environments(/|\?|$)|actions/(secrets|variables)|deployment_protection_rule|review_custom_gates"
                           r"|/branches/.+?/protection|/rulesets(/|\?|$)")          # main の保護は、非公開のリポジトリの代わりの壁
APPROVAL_GRAPHQL = re.compile(r"approveDeployments|rejectDeployments|(create|update|delete)(Environment|BranchProtectionRule|RepositoryRuleset)")
GRAPHQL_FILE = re.compile(r"^(-[fF]|--field=|--raw-field=)?query=@|^--input")            # 中身が読めない形
BODY_FLAGS = ("-f", "-F", "-d", "--field", "--raw-field", "--input", "--data", "--data-raw", "--data-binary", "--form", "--post-data")
CURL_BODY = ("--data", "--data-raw", "--data-binary", "--data-ascii", "--data-urlencode", "--json", "--form", "--form-string",
             "--upload-file")
CURL_VALUE = "AbcCdDeEFhHKmoPQrtTuUwxXyYz"            # 値を取る 1 文字の指定


def sends_write(args: list[str]) -> bool:
    """gh api・curl の指定が、読み取りでない形か。"""
    method = option_value(args, "-X", "--method", "--request") \
        or next((a[2:] for a in args if a.startswith("-X") and len(a) > 2), None)
    if method:
        return method.upper() not in ("GET", "HEAD")
    return any(a.partition("=")[0] in BODY_FLAGS or (a[:2] in ("-f", "-F", "-d") and len(a) > 2) for a in args)


def curl_writes(args: list[str]) -> bool:
    """curl の指定が、読み取りでない形か。小文字の -f は失敗を値で返す指定。まとめ書き（-fsSX）も読む。"""
    method, body = None, False
    for i, a in enumerate(args):
        if a.startswith("--"):
            key, eq, value = a.partition("=")
            if key == "--request":
                method = value if eq else "".join(args[i + 1:i + 2])
            body |= key in CURL_BODY
        elif a.startswith("-"):
            for j, letter in enumerate(a[1:], 1):
                if letter == "X":
                    method = a[j + 1:] or "".join(args[i + 1:i + 2])
                body |= letter in "dFT"
                if letter in CURL_VALUE:          # この後ろの文字は値
                    break
    return method.upper() not in ("GET", "HEAD") if method else body


def approves(words: list[str]) -> str | None:
    head, args = tool_name(words[0]), words[1:]
    if head == "gh":
        found = positionals("gh", args)
        if found[:1] and found[0] in ("secret", "variable") and found[1:2] and found[1] in ("set", "delete", "remove"):
            return f"gh {found[0]} {found[1]}"
        if found[:1] == ["api"]:
            if "graphql" in found[1:2]:
                if any(APPROVAL_GRAPHQL.search(a) for a in args):
                    return "gh api graphql（承認・environment・枝の保護の変更）"
                if any(GRAPHQL_FILE.search(a) for a in args):
                    return "gh api graphql（query をファイルから渡すと中身が読めない。-f query='...' で渡す）"
            if any(APPROVAL_PATH.search(a) for a in args) and sends_write(args):
                return "gh api（承認・environment・secret・変数・枝の保護への書き込み）"
    if head in ("curl", "wget", "http", "https") and (curl_writes if head == "curl" else sends_write)(args) \
            and any("api.github.com" in a and APPROVAL_PATH.search(a) for a in args):
        return f"{head}（承認・environment・secret・変数・枝の保護への書き込み）"
    return None


def approval_reason(cmd: str) -> str | None:
    return next((what for words in commands(cmd) if (what := approves(words))), None)


# 追加開発の変更の承認。記録は workflow「変更の承認」（change-approve）だけが書き、人だけが起動する。
# ここで止めるのは、うっかりの起動と書き込みである。最後の壁は CI（tools/change_record.py の guard）に置く
TALK = {"git", "grep", "egrep", "fgrep", "rg"}      # 引数の文を走らせない道具。探す語や commit の文に承認の命令が出てきても止めない（$( ) の中は別に見る）
APPROVE_FLOW = re.compile(r"\bworkflow\s+(run|enable)\b[^;&|]*((?<![\w-])change-approve|変更の承認)|workflows/change-approve[^/\s]*/(dispatches|enable)|"
                          r"change_log\.py[\"']?(\s+-\S+(\s+[^-\s]\S*)?)*\s+approve\b|\bchange_file\b(?!\.py)[\s\S]*?(\bapprove\s*\(|\bimport\s[^\n;]*\bapprove\b)")
MARK = r"(?:approved_(?:vendor|client)_\w+|approved_file|approved_commit|new_ids|rejected_\w+|decided_by|decided_on|decision)"
MARK_VALUE = re.compile(rf"(?<!\w)[\"']?(id|{MARK})[\"']?[ \t]*:[ \t]*(\"[^\"\n]*\"|'[^'\n]*'|[^,}}\n]*)([^\n]*)\n?([ \t]*)([^\n]*)")
LEDGER = "docs/00-project/changes.yaml"
LEDGER_WRITE = re.compile(r"(\bsed\b[^;|]*\s(-\w*i|--in-place)|\bperl\b[^;|]*\s-\w*i|\byq\b[^;|]*\s(-\w*i|--inplace)|>\s*[\"']?\S*changes\.yaml|"
                          r"\btee\b[^;|]*changes\.yaml|write_text|\bopen\([^)]*[\"'][wa]\+?[\"'])")
UNREAD_NAME = re.compile(r"^\d+$|[$`{]")
UNREAD_PATH = re.compile(r"workflows/(\d+|[^/\s]*[$`{][^/\s]*)/(dispatches|enable)")


def change_approval_reason(cmd: str) -> str | None:
    """変更の承認を起動する・道具の中から記録する・台帳の承認の欄をコマンドで書くなら、その呼び名。"""
    ran = list(commands(cmd))
    runs = [" ".join(words) for words in ran if tool_name(words[0]) not in TALK]
    if any(map(APPROVE_FLOW.search, runs)) or (runs and "<<" in cmd or not ran) and APPROVE_FLOW.search(cmd):     # heredoc の本文は語に分けないので、全文でも見る
        return "承認の起動"
    if "changes.yaml" in cmd and LEDGER_WRITE.search(cmd) and re.search(rf"\b{MARK}\b(?!\\?[\"']?\s*:\s*(\\?''|\\?\"\\?\"|保留)?\s*($|[\n,}}/|]))", cmd):
        return "台帳の承認の欄への書き込み"
    return None


def unreadable_workflow(cmd: str) -> str | None:
    """名前を読めない workflow の起動（番号・変数・名前なし）。承認の起動かどうかを見分けられない。"""
    for words in commands(cmd):
        head, args = tool_name(words[0]), words[1:]
        if head == "gh" and "--help" not in args and "-h" not in args:
            found = positionals("gh", args)
            if found[:2] in (["workflow", "run"], ["workflow", "enable"]) and (len(found) < 3 or UNREAD_NAME.search(found[2])):
                return f"gh {' '.join(found[:3])}"
        if head in ("gh", "curl", "wget", "http", "https") and (hit := next((a for a in args if UNREAD_PATH.search(a)), None)):
            return f"{head} {hit}"
    return None


def approval_marks(text: str) -> list[tuple[str, str, str]]:
    """台帳の本文にある承認の欄 [(番号, 欄, 値)]。空の欄と、判断の「保留」は数えない。行の書き方（1 行の組・折り返し）は問わない。"""
    out, cid = [], ""
    body = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("#")) + "\n"
    pos = 0
    while m := MARK_VALUE.search(body, pos):
        pos = m.end(2)
        key, value = m.group(1), re.sub(r"\s+#.*$", "", m.group(2)).strip()
        if value in ("", "|", ">", "|-", ">-", "|+", ">+") and not m.group(3).strip():      # 次の行に書いた値
            indent = len(body[body.rfind("\n", 0, m.start()) + 1:m.start()].replace("-", " "))
            value = m.group(5).strip() if len(m.group(4)) > indent else ""
        value = value.strip("\"'").strip()
        if key == "id":
            cid = value
        elif value and value not in ("null", "~") and not (key == "decision" and value == "保留"):
            out.append((cid, key, value))
    return sorted(out)


def tunnel_reason(cmd: str) -> str | None:
    return next((what for words in commands(cmd) if (what := tunnels(words))), None)


def changes_dependencies(words: list[str]) -> str | None:
    head, args = tool_name(words[0]), words[1:]
    if head == "uv":
        found = [a for a in args if not a.startswith("-")]
        sub = found[0] if found else ""
        if sub in ("add", "remove") or (sub in ("lock", "sync") and any(
                a == "-U" or a == "-P" or a.startswith(("--upgrade", "-P")) for a in args)):
            return f"uv {sub}"
    if head in ("npm", "pnpm", "yarn", "bun"):
        found = positionals(head if head in VALUE_OPTIONS else "npm", args)
        sub = found[0] if found else ""
        if sub in ("uninstall", "un", "remove", "rm", "r", "unlink", "update", "up", "upgrade", "dedupe") \
                or (sub in ("install", "i", "add", "in", "isntall", "link") and len(found) > 1) \
                or found[:2] in (["pkg", "set"], ["pkg", "delete"]):
            return f"{head} {sub}"
    return None


def dependency_reason(cmd: str) -> str | None:
    return next((what for words in commands(cmd) if (what := changes_dependencies(words))), None)


MODE_FILE = "project.yaml"
INTERPRETER = re.compile(r"python[\d.]*|node(js)?|deno|bun|ruby|perl|php")
WRITERS = ("tee", "truncate", "rm", "unlink", "shred", "sponge", "patch", "ed", "ex", "vi", "vim", "nvim", "nano", "emacs", "mv")
COPIERS = ("cp", "install", "rsync", "ln")


def is_mode_file(word: str) -> bool:
    return word.rstrip("/").rpartition("/")[2] == MODE_FILE


def runs_tool(args: list[str]) -> bool:
    """python などが、案件の道具（tools/）か pytest を走らせているだけか。"""
    for i, a in enumerate(args):
        if a == "-m":
            return args[i + 1:i + 2] == ["pytest"]
        if a == "-" or re.fullmatch(r"-[a-zA-Z]*[ce]", a):
            return False
        if not a.startswith("-"):
            return a.startswith(("tools/", "./tools/")) or "/tools/" in a
    return False


def writes_mode_file(words: list[str], mentioned: bool, base: pathlib.Path, target=is_mode_file) -> str | None:
    head, args = words[0].rpartition("/")[2], words[1:]
    if INTERPRETER.fullmatch(head):
        return head if mentioned and not runs_tool(args) else None
    if head == "dd":
        return head if any(a.startswith("of=") and target(a[3:]) for a in args) else None
    if not any(target(a) for a in args):
        return None
    flags = [a for a in args if a.startswith("-")]
    if head in WRITERS:
        return head
    if head in ("sed", "gsed") and any(a.startswith("--in-place") or re.match(r"-[a-zA-Z]*i", a) for a in flags):
        return "sed -i"
    if head == "yq" and any(a == "--inplace" or re.match(r"-[a-zA-Z]*i", a) for a in flags):
        return "yq -i"
    if head in ("awk", "gawk") and "inplace" in args:
        return "awk -i inplace"
    if head in COPIERS:
        found = [a for a in args if not a.startswith("-")]
        dest = option_value(args, "-t", "--target-directory") or (found[-1] if found else "")
        return head if target(dest) or (target is is_mode_file and (base / dest).resolve() == base) else None   # 根へ同じ名前で写す形も
    if head == "git" and next((a for a in args if a in ("checkout", "restore", "rm", "mv")), None):
        return "git checkout・restore・rm・mv"
    return None


# インタプリタのコードが .git の設定・参照を「書く」形（読むだけは止めない）。.git と、記録のどれかと、書く呼び出しがそろうもの
GIT_FOLDER = re.compile(r"\.git(?![\w.-])")
RECORD_NAME = re.compile(r"(?<![\w.-])(config(\.worktree)?|refs|packed-refs|logs)(?![\w-])")
MODE_ARG = r"""(['"])[rbt]*[wax+][rwaxbt+]*"""          # open の書く指定（'w'・'a'・'r+' など）
WRITE_CALL = re.compile(rf"""(,|\bopen\()\s*(mode\s*=\s*)?{MODE_ARG}\3|['"]\+?>>?['"]|>>\s*\S*\.git/"""
                        r"""|write_text|write_bytes|\.write\(|writeFile|appendFile|createWriteStream|os\.(replace|rename)|\.rename(Sync)?\("""
                        r"""|shutil\.|copyFile|symlink|hardlink_to|File\.write|file_put_contents""")


def writes_git_record(cmd: str) -> str | None:
    """インタプリタで .git の設定か参照を書き換える形があれば、その呼び名。"""
    if not (GIT_FOLDER.search(cmd) and RECORD_NAME.search(cmd)):
        return None
    for words in commands(cmd):
        head = words[0].rpartition("/")[2]
        if INTERPRETER.fullmatch(head) and (WRITE_CALL.search(cmd) or (head in ("perl", "ruby") and any(
                re.match(r"-[a-zA-Z]*i", a) for a in words[1:]))):
            return head
    return None


def mode_file_write(cmd: str, base: pathlib.Path) -> str | None:
    """project.yaml（か git の参照のファイル）を書き換え得るコマンドがあれば、その呼び名。読むだけのコマンドは None。"""
    mentioned = MODE_FILE in cmd
    return next((what for words in commands(cmd) if (what := writes_mode_file(words, mentioned, base))), None)


# 利用者と端末の git の設定（insteadOf などで origin の行き先を変えられる）
USER_GIT_CONFIG = re.compile(r"(^|/)\.gitconfig$|(\.config|XDG_CONFIG_HOME\}?)/git/config$|(^|/)etc/gitconfig$")
JOIN = r"""(/|['"]\s*[,/+]\s*['"]?)"""                  # パスの区切りと、部分をつなぐ書き方
USER_GIT_CONFIG_CODE = re.compile(rf"\.gitconfig(?![\w.-])|etc/gitconfig|\.config{JOIN}git{JOIN}config(?![\w.-])")


def is_user_config(word: str) -> bool:
    return bool(USER_GIT_CONFIG.search(word))


def user_config_write(cmd: str, targets: list[str], base: pathlib.Path) -> str | None:
    """利用者の git の設定を書き換え得るコマンドがあれば、その呼び名。targets は書き込み先（らしきもの）。"""
    if found := next((t for t in targets if is_user_config(t)), None):
        return found
    mentioned = bool(USER_GIT_CONFIG_CODE.search(cmd) and WRITE_CALL.search(cmd))
    return next((what for words in commands(cmd) if (what := writes_mode_file(words, mentioned, base, is_user_config))), None)


# git の行き先や設定を差し替える指定（origin/main の記録を偽れる）
GIT_ENV = re.compile(r"(GIT_CONFIG(_(?!NOSYSTEM)\w+)?|GIT_DIR|GIT_COMMON_DIR|GIT_SSH(_COMMAND)?|GIT_PROXY_COMMAND|GIT_EXEC_PATH)\+?=")
HOME_ENV = re.compile(r"(HOME|XDG_CONFIG_HOME)\+?=")
DECLARES = ("export", "declare", "typeset", "readonly", "local")


def git_override(cmd: str) -> str | None:
    """git の設定や場所を差し替える指定があれば、その名前。HOME の差し替えは git を打つときだけ見る。"""
    for part in segments(cmd):
        env, words = unwrap(part)
        if words[:1] and words[0] in DECLARES:
            env = env + words[1:]
        if found := next((e for e in env if GIT_ENV.match(e)), None):
            return found.partition("=")[0]
    for env, words in expand(cmd):
        if words[:1] and words[0].rpartition("/")[2] == "git":
            if found := next((e for e in env if GIT_ENV.match(e) or HOME_ENV.match(e)), None):
                return found.partition("=")[0]
        elif found := next((e for e in env if GIT_ENV.match(e)), None):     # bash -c の中
            return found.partition("=")[0]
    return None


def moves_remote_record(sub: str, args: list[str]) -> bool:
    """origin/main の記録（remote の設定と refs/remotes）を、fetch の通常の動きでなく手で動かす git の操作か。"""
    found = [a for a in args if not a.startswith("-")]
    if sub == "update-ref":
        return "--stdin" in args or any("remotes/" in a for a in args)
    if sub == "symbolic-ref":
        return any("remotes/" in a for a in found) and (len(found) > 1 or "-d" in args or "--delete" in args)
    if sub == "remote":
        return found[:1] != [] and found[0] in ("add", "set-url", "remove", "rm", "rename")
    if sub == "config":
        keys = [a for a in found if a.startswith(("remote.", "url."))]
        writing = len(found) > 1 and found[0] != "get"
        return bool(keys) and (writing or any(a.startswith(("--unset", "--add", "--replace-all", "--remove-section",
                                                           "--rename-section")) for a in args))
    if sub in ("fetch", "pull", "push"):
        return any(":" in a and re.match(r"(refs/)?remotes/", a.partition(":")[2]) for a in args)
    return False
