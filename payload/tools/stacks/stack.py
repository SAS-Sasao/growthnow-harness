"""stack — 作り方の定義（どの部品を、どの技術で、どこに、どう走らせるか）を確かめ、守りが読む JSON を作る。

  uv run python tools/stacks/stack.py <命令> [--root 案件]
    compile              原本（docs/02-design/00-architecture/build-definition.yaml）から JSON を作る。形に誤りがあれば作らない
    compile --bundled    同梱の定義の JSON を作る（汎用版を直すとき）
    check [--json]       定義と実物の静的な確かめ（下の S1〜S9）と、まだ試験の無い部品・見ていない物の知らせ
    classify <パス>…     パスの部品と分類を、タブ区切りで 1 行ずつ出す。まだ無いファイルでもよい
    moved --base <ref>   <ref> の定義で分け直し、実装・契約の試験・試験の走り方から外れたファイルと、消えた契約の試験と、定義の欄の差を
                         1 行ずつ出す（PR で人が見る）
    fields               欄の表と分類の表（手引きに貼る物）

  S1 JSON が原本と合わない / S2 定義の欄の誤り・理由の無い空・入口の実物が無い / S3 部品の中の、どの分類にも当たらないファイル /
  S4 部品でも汎用版の置き場所でもないファイル・同期の記録に無い道具のファイル（汎用版の場所にある実装らしいファイルは知らせるだけ）/ S5 2 つ以上の分類か部品に当たるファイル・確定の対象の場所（tests/steps など）にある実装 /
  S6 契約の試験でない分類と outside のファイルに、契約の試験の番号（UT）がある / S7 1 つの実体に 2 つの名前（大文字と小文字だけの違い・リンク）/
  S8 単体テスト仕様と確定の一覧の UT の部品が決まらない・確定の一覧が仕様やファイルと合わない / S9 実装に汎用版の内部の語がある

案件が定義を持たなければ同梱の定義で見て、指摘は知らせるだけにする（動いている案件を同期で止めない）。
終了コード: 0 = 誤り 0 件 / 1 = 誤りがある / 2 = 走らせられない（Git でない・原本が読めない・確定の一覧が読めない）。
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import id_shapes  # noqa: E402
import source_yaml as yaml  # noqa: E402
import test_lock  # noqa: E402
if __name__ == "__main__" and not hasattr(test_lock, "OUTER"):       # 同期は、案件が変えた道具を前の版のまま残す
    print(f"stack: tools/{pathlib.Path(test_lock.__file__).name} が前の版。/sync-projects の差分を取り込む", file=sys.stderr)
    sys.exit(2)
from stacks import definition as D  # noqa: E402
from stacks import launch  # noqa: E402
from stacks.unit_numbers import Numbers as _Numbers  # noqa: E402

TECH = "docs/02-design/00-architecture/tech-stack.yaml"
MODULES = "docs/02-design/05-modules/modules.yaml"
UNITS = "specs/unit"
SYNC = ".harness/lock.yaml"
CODES = {"S1": "JSON が原本と合わない", "S2": "定義の欄の誤り", "S3": "分類に当たらない", "S4": "置き場所が分からない", "S5": "2 つに当たる・確定の対象の場所が実装",
         "S6": "契約の試験でない所に契約の試験の番号", "S7": "1 つの実体に 2 つの名前", "S8": "UT の部品が決まらない・確定の一覧と合わない", "S9": "実装に汎用版の内部の語"}
ENTRIES = ("setup", "build", "test", "lint", "start", "db_reset", "seed", "programs")
FORMATS = ("junit-xml",)                                      # results に書ける結果の形
SYNCED = ("templates", "tests/tools", "tools")                # 同期の記録に無いファイルを置けない場所（.claude と .github は案件も足す）
CLOSED = tuple(p for p in D.HARNESS_PLACES if p not in ("db", "docker", "tests/steps"))     # 部品の根にできない場所
# 実装が知らなくてよい汎用版の語: 道具と守りが読む環境変数（試験が実物と照らす）・手引きの未実装の印・設計で使った名前・入口と一覧の場所
INNER_NAMES = ("CLAUDECODE", "GROWTHNOW_LEAD", "GROWTHNOW_LOOP", "GROWTHNOW_MASK_DICT", "HARNESS_SCRATCH_DIR", "RED_CHECK_REPORT", "RED_CHECK_MARKS", "CONTRACT_REPORT", "CI_SCOPE", "CI_SKIP_E2E",
               "DEPLOY_APPROVAL", "E2E_CAPTURE_DIR", "GN_NOT_IMPLEMENTED", "GN_RESULTS")
INNER = re.compile(rf"(?<![A-Za-z0-9_])(?:{'|'.join(INNER_NAMES)})(?![A-Za-z0-9_])|{re.escape(D.ENTRY)}/|{re.escape(test_lock.LOCKS)}")
URL = re.compile(r"http://127\.0\.0\.1:(\d{1,5})/\S*")
# 実装の言語を表さない拡張子（文書・データ・画面の材料）
PLAIN = frozenset("md txt csv tsv json yaml yml toml xml html css svg png jpg jpeg gif webp ico woff woff2 pdf xlsx".split())
COMPONENT_ID = re.compile(r"[a-z][a-z0-9-]*")
WILD = re.compile(r"[*?{}!]")
KINDS = {int: "整数", str: "文字", list: "並び", dict: "欄の組", bool: "true か false", (str, list): "文字か並び"}


@dataclasses.dataclass(frozen=True)
class Field:
    kind: type | tuple
    need: str            # 必須 / 書くか理由 / 任意 / 組の中（親の欄を書いたとき）
    reader: str          # 読む所
    what: str


REASON = "書くか理由"
# 欄の一覧。ここが正で、手引きの表はここから作る。この形を配った後に足す欄は「任意」だけ（必須や「書くか理由」を足すと、今ある定義が全部誤りになる）。
# 名前や意味を変える・消す・必須にするときは schema を上げる
FIELDS = {
    "schema": Field(int, "必須", "全部", f"形の版。今は {D.SCHEMA}。知らない番号は読まない"),
    "components": Field(list, "必須", "全部", "部品の並び。1 つ以上"),
    "outside": Field(list, "任意", "静的な確かめ", "部品でも汎用版の置き場所でもないファイル。`{glob, reason}` の並び"),
    "own_ddl": Field(dict, "任意", "表の作成の確かめ", "表の作成の文を案件が自分で持つ印。`{glob, reason}`。`glob` に当たる分だけを設計と照らさず、「照らしていない」と出す。ほかの分は照らす"),
    "id": Field(str, "必須", "全部", "部品の名前。小文字の英字から始まる英数字とハイフン。入口のフォルダ・modules.yaml の `component`・確定の一覧が、この名前で指す"),
    "bundle": Field(str, "任意", "全部", "同梱の部品の名前。書いたら、ほかに書けるのは `id`・`stack` と、`files` の追加だけ（`!` は書けない。同梱の分類と重なれば誤り）"),
    "stack": Field(list, REASON, "技術の組の確かめ・承認の表", "tech-stack.yaml の行の番号（TS-01）の並び"),
    "roots": Field(list, "必須", "全部", "部品のフォルダ。複数書ける。入れ子なら内側の部品が勝つ。`.` は直下（汎用版の置き場所を除いた全部）"),
    "files": Field(dict, "必須", "守り・確定・順の確かめ", "分類ごとの glob。根の下の全部のファイルが、どれか 1 つに当たる"),
    "entry": Field(dict, "任意", "CI・担当", "入口。`script/gn/<部品>/` の下の、実行できるファイル"),
    "entry.setup": Field(str, REASON, "CI", "道具と依存を、`env.tools` に書いた版で入れる"),
    "entry.build": Field(str, REASON, "CI", "組み立てる"),
    "entry.test": Field(str, REASON, "CI・赤の確かめ", "契約の試験と細部の試験を走らせ、渡されたフォルダに結果を書く"),
    "entry.lint": Field(str, REASON, "CI", "点検の道具を走らせる"),
    "entry.start": Field(str, REASON, "シナリオの試験", "部品を起こす。常駐する物は前に出たまま動き、止める合図で終わる。終わる物は処理をして終わる"),
    "entry.db_reset": Field(str, REASON, "CI・シナリオの試験", "DB を、表と決まった初期の値だけがある状態に戻す。`env.services` が無ければ要らない"),
    "entry.seed": Field(str, "任意", "画面の試験", "見本データを入れる。部品が全部起きた後に呼ばれる。無ければ、見本データは空のままと知らせる"),
    "entry.programs": Field(str, "任意", "プログラム一覧", "実装のファイルを読み、実コードの行数と呼ぶ相手を JSON で答える読み手。無ければ同梱の読み手が読める種類だけを数える"),
    "results": Field(dict, REASON, "CI・赤の確かめ", "試験の結果の形。`entry.test` が無ければ要らない"),
    "results.unit": Field(str, "組の中", "CI・赤の確かめ", f"{'・'.join(FORMATS)} のどれか"),
    "red": Field(dict, REASON, "赤の確かめ・順の確かめ", "実装の前の赤の見分け方。`entry.test` が無ければ要らない"),
    "red.skeleton": Field(bool, "任意", "順の確かめ", "骨組み（署名と印だけの実装）を、試験の確定より前に置く技術か。書かなければ false"),
    "red.marker": Field((str, list), "組の中", "赤の確かめ", "未実装の印。落ちた試験の知らせにこの文字があるときだけ、正しい赤と認める。文字か、文字の並び（どれか 1 つでよい）。1 つ 4 文字以上"),
    "red.isolate": Field(bool, "任意", "赤の確かめ", "1 件の中断が残りの試験を止める技術か。true なら、足りない番号だけを 1 件ずつ走らせ直す。書かなければ false"),
    "alive": Field(dict, REASON, "シナリオの試験", "起きたことの確かめ方。常駐する物は `url` と `expect`、終わる物は `exit` だけ。`entry.start` が無ければ要らない"),
    "alive.url": Field(str, "組の中", "シナリオの試験", "応答を見る URL。`http://127.0.0.1:番号/道筋` の形で全部書く。番号は部品ごとに変える"),
    "alive.expect": Field(int, "組の中", "シナリオの試験", "応答の番号（100 から 599。例は 200）"),
    "alive.exit": Field(int, "組の中", "シナリオの試験", "終了コード（0 から 255。例は 0）"),
    "env": Field(dict, REASON, "CI", "試験に要る道具の版と DB。案件の側が用意する"),
    "env.tools": Field(list, "任意", "CI", "`{name, version}` の並び。version は引用符で囲む。入った版の頭と照らす（\"24\" なら 24 の中のどれでもよい）"),
    "env.services": Field(str, "任意", "CI", "DB などを起こす compose のファイル。CI が起こし、healthcheck の合格まで待つ"),
    "env.pass": Field(list, "任意", "入口を走らせる所", "入口に渡す、手元の環境変数の名前の並び（JAVA_HOME など）。`PATH`・`HOME`・言語・証明書・代理の設定は、書かなくても渡る。つなぐ先と鍵になり得る名前は書けない"),
    "dependency_commands": Field(list, REASON, "守り", "依存を変える命令の頭の並び。実装と試験の担当には打たせない。包みの命令（`./mvnw` など）も書く"),
    "screens": Field(dict, REASON, "画面の共通化の確かめ", "画面の置き場所。根の下のフォルダ"),
    "screens.shared": Field(str, "組の中", "画面の共通化の確かめ", "共通の部品"),
    "screens.internal": Field(str, "任意", "画面の共通化の確かめ", "社内向けの画面"),
    "screens.external": Field(str, "任意", "画面の共通化の確かめ", "社外向けの画面"),
    "unit_id": Field(str, "任意", "静的な確かめ・結果の読み取り", "試験の名前の中の番号の形。番号の所だけを ( ) で囲んだ正規表現。書かなければ UT-001・UT_001・UT001。題を行の頭や表に書く技術では書く"),
    "timeout": Field(int, "任意", "CI・赤の確かめ", "試験の入口を 1 回走らせて待つ秒。書かなければ 600"),
    "absent": Field(dict, "任意", "承認の表", "書かない欄 → 無くてよい理由。入口は `entry.` を付けずに書く。層の向き（`layers`）はどの技術でもまだ見ないので、代わりの確かめ方を書ける"),
}
TOP = ("schema", "components", "outside", "own_ddl")
ABSENT = {"layers": None, **{f.removeprefix("entry."): f for f, x in FIELDS.items() if x.need == REASON}}    # absent に書ける名前 → 欄
# 分類の意味（書く担当は definition.WRITERS）
MEANING = {
    "source": "実装。広く書いてよく、ほかの分類にも当たればそちらが勝つ",
    "test": "契約の試験。確定の対象",
    "internal": "実装の担当が書く細部の試験。契約の試験の番号は置けない",
    "control": "試験の走り方を変える物。確定の一覧に入り、後から足せない",
    "depends": "依存の定義",
    "generated": "道具が作る物。`{glob, from, command}`（元のファイル・作り直す入口）か `{glob, reason}`（作り直して比べない理由）",
    "other": "上のどれでもない物。`{glob, reason}`",
}


class CannotRun(Exception):
    """確かめを始められない（終了コード 2）。"""


@dataclasses.dataclass(frozen=True)
class Finding:
    code: str
    where: str
    message: str
    level: str = "error"                                      # notice は知らせるだけ


def field_table() -> str:
    rows = [f"| `{'' if n in TOP else '部品.'}{n}` | {KINDS[f.kind]} | {f.need} | {f.reader} | {f.what} |" for n, f in FIELDS.items()]
    return "\n".join(["| 欄 | 型 | 要るか | 読む所 | 意味 |", "|---|---|---|---|---|", *rows])


def class_table() -> str:
    rows = [f"| `{k}` | {MEANING[k]} | {f'`{w}`' if w else '手では書かない（`command` の入口だけが作る）'} |" for k, w in D.WRITERS.items()]
    return "\n".join(["| 分類 | 意味 | 書く担当 |", "|---|---|---|", *rows])


# ---------------------------------------------------------------- 原本を読む
def _twice(text: str) -> list[str]:
    """同じ組の中で 2 度書いた欄（YAML の読み手は後の方だけを黙って残す）。"""
    out, todo = [], [yaml.compose(text, Loader=yaml.SafeLoader)]
    while todo:
        at = todo.pop()
        if isinstance(at, yaml.MappingNode):
            seen = set()
            for k, v in at.value:
                if isinstance(k.value, str):
                    if k.value in seen:
                        out.append(f"{k.start_mark.line + 1} 行目の {k.value}")
                    seen.add(k.value)
                todo.append(v)
        elif isinstance(at, yaml.SequenceNode):
            todo += at.value
    return out


def _filled(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _marks(c: dict) -> list:
    """未実装の印の並び。"""
    marker = (c.get("red") or {}).get("marker")
    return marker if isinstance(marker, list) else [marker]


def _port(url) -> int | None:
    m = URL.fullmatch(url) if isinstance(url, str) else None
    return int(m[1]) if m and 0 < int(m[1]) < 65536 else None


def _under(path: str, place: str) -> bool:
    return path == place or path.startswith(place + "/")


class _Form:
    """1 つの定義の形の確かめ（S2）。場所は components.<部品>.<欄> で出す。"""

    def __init__(self, data: dict, have: dict[str, dict], bundle: bool):
        self.data, self.have, self.bundle = data, have, bundle      # bundle: 同梱の定義そのものを見る
        self.out: list[Finding] = []
        self.roots: dict[str, str] = {}                             # 根（大文字と小文字をならす）→ 部品

    def bad(self, where: str, message: str) -> None:
        self.out.append(Finding("S2", where, message))

    def unknown(self, where: str, have, known) -> None:
        for k in have:
            if k not in known:
                self.bad(f"{where}{k}", f"知らない欄（書けるのは {'・'.join(known)}）")

    def typed(self, where: str, value, field: str) -> bool:
        kind = FIELDS[field].kind
        if value is None or isinstance(value, kind) and not (kind is int and isinstance(value, bool)):
            return True
        self.bad(where, f"{KINDS[kind]}で書く")
        return False

    def run(self) -> list[Finding]:
        d = self.data
        if why := D.schema_error(d.get("schema")):
            self.bad("schema", why)
            return self.out
        self.unknown("", d, TOP)
        parts = d.get("components")
        if not isinstance(parts, list) or not parts or not all(isinstance(c, dict) for c in parts):
            self.bad("components", "部品を 1 つ以上、欄の組の並びで書く")
            return self.out
        for name, n in collections.Counter(str(c.get("id")) for c in parts).items():
            if n > 1:
                self.bad(f"components.{name}.id", "同じ名前の部品が 2 つある")
        for c in parts:                                             # 根は先に集める（glob がほかの部品の根の下を指さないか）
            full = self.have.get(str(c["bundle"]), {}) if "bundle" in c else c
            for r in full.get("roots") if isinstance(full.get("roots"), list) else []:
                key = D.nfc(str(r)).casefold()
                if self.roots.setdefault(key, str(c.get("id"))) != str(c.get("id")):
                    self.bad(f"components.{c.get('id')}.roots", f"根 {r} が部品 {self.roots[key]} と同じ")
        for c in parts:
            self.component(c, f"components.{c.get('id')}")
        self.ports(parts)
        self.seeds(parts)
        if self.typed("outside", d.get("outside"), "outside"):
            for o in d.get("outside") or []:
                self.reasoned("outside", o)
        if d.get("own_ddl") is not None:
            self.reasoned("own_ddl", d["own_ddl"])
        return self.out

    def reasoned(self, where: str, item, inside: bool = False) -> None:
        """{glob, reason} の組。inside は部品の根の中だけに効く物で、最初のフォルダを名前で書かなくてよい。"""
        if not isinstance(item, dict) or set(item) != {"glob", "reason"} or not _filled(item["glob"]) or not _filled(item["reason"]):
            self.bad(where, f"{{glob: …, reason: 理由}} の組で書く: {item}")
        elif why := D.glob_error(item["glob"]) or ("除く書き方（!）は書けない" if item["glob"][0] == "!" else None) or \
                ("最初のフォルダは名前で書く（全部は外せない）" if not inside and re.match(r"[^/]*[*?{]", item["glob"]) else None):
            self.bad(where, f"{item['glob']}: {why}")

    def component(self, c: dict, at: str) -> None:
        if not isinstance(c.get("id"), str) or not COMPONENT_ID.fullmatch(c["id"]):
            self.bad(f"{at}.id", "小文字の英字から始まる英数字とハイフンで書く（script/gn/ の下のフォルダの名前にもなる）")
            return                                                  # ほかの欄は部品の名前で場所を決めるので、先に名前を直す
        if "bundle" in c:
            self.unknown(f"{at}.", c, ("id", "bundle", "stack", "files"))
            if c["bundle"] not in list(self.have):
                self.bad(f"{at}.bundle", f"同梱の部品に無い名前（ある: {'・'.join(self.have)}）")
            if self.typed(f"{at}.stack", c.get("stack"), "stack"):
                self.rows(c, at)
            if "files" in c and self.typed(f"{at}.files", c["files"], "files"):
                self.places({"id": c.get("id"), "files": c["files"], "roots": (self.have.get(str(c["bundle"])) or {}).get("roots") or ["."]}, at, set())
                for kind, globs in (c["files"] or {}).items():
                    for g in globs if isinstance(globs, list) else []:
                        if str(g.get("glob") if isinstance(g, dict) else g).startswith("!"):
                            self.bad(f"{at}.files.{kind}", f"{g}: 同梱の部品には足すだけ。除く書き方（!）は書けない")
            return
        own = [f for f in FIELDS if "." not in f and f not in (*TOP, "bundle")]
        self.unknown(f"{at}.", c, own)
        wrong = {f for f in own if f != "id" and not self.typed(f"{at}.{f}", c.get(f), f)}
        c = {k: v for k, v in c.items() if k not in wrong}          # 型の違う欄は 1 度だけ言い、中は見ない
        for field in ("entry", "results", "red", "alive", "env", "screens"):
            have, known = c.get(field) or {}, [f.split(".")[1] for f in FIELDS if f.startswith(field + ".")]
            self.unknown(f"{at}.{field}.", have, known)
            bad = {k for k in known if not self.typed(f"{at}.{field}.{k}", have.get(k), f"{field}.{k}")}
            wrong |= {f"{field}.{k}" for k in bad}
            if have:
                c[field] = {k: v for k, v in have.items() if k not in bad}
        self.places(c, at, wrong)
        self.reasons(c, at, wrong)
        self.rows(c, at)
        self.running(c, at, wrong)
        self.extras(c, at)

    def places(self, c: dict, at: str, wrong: set[str]) -> None:
        if not c.get("roots") and "roots" not in wrong:
            self.bad(f"{at}.roots", "部品の根（フォルダ）を 1 つ以上書く")
        for r in c.get("roots") or []:
            if r == ".":
                continue
            why = "文字で書く" if not isinstance(r, str) else D.glob_error(r) or ("glob は書けない" if WILD.search(r) else None) or \
                next((f"{p}/ は汎用版と人が使う場所" for p in CLOSED if _under(r, p)), None)
            if why:
                self.bad(f"{at}.roots", f"{r}: {why}")
        files = c.get("files") or {}
        if not files and "files" not in wrong:
            self.bad(f"{at}.files", "分類ごとの glob を書く")
        self.unknown(f"{at}.files.", files, D.CLASSES)
        for kind in D.CLASSES:
            where, rows = f"{at}.files.{kind}", files.get(kind) or []
            if not isinstance(rows, list):
                self.bad(where, "並びで書く")
                continue
            globs = []
            for g in rows:
                before = len(self.out)
                if kind == "other":
                    self.reasoned(where, g, inside=True)
                elif kind == "generated":
                    self.generated(where, g, c)
                elif not isinstance(g, str):
                    self.bad(where, f"glob を文字で書く: {g}")
                elif why := D.glob_error(g):
                    self.bad(where, f"{g}: {why}")
                if len(self.out) == before:
                    globs.append(g["glob"] if isinstance(g, dict) else g)
            for g in globs:
                if c.get("roots") and (why := self.reach(c, g)):
                    self.bad(where, f"{g}: {why}")
            if globs and all(g.startswith("!") for g in globs):
                self.bad(where, "除く書き方（!）だけでは、何にも当たらない")

    def generated(self, where: str, g, c: dict) -> None:
        home = f"{D.ENTRY}/{c.get('id')}/"
        if isinstance(g, dict) and "command" not in g and "from" not in g:
            self.reasoned(where, g, inside=True)
        elif not isinstance(g, dict) or set(g) != {"glob", "from", "command"} or not _filled(g["glob"]) or not _filled(g["command"]) \
                or not isinstance(g["from"], list) or not g["from"] or not all(map(_filled, g["from"])):
            self.bad(where, f"{{glob, from: [元のファイル], command: 作り直す入口}} か {{glob, reason: 比べない理由}} の組で書く: {g}")
        elif why := D.glob_error(g["glob"]) or next(filter(None, map(D.glob_error, g["from"])), None) or self.home(g["command"], home):
            self.bad(where, f"{g['glob']}: {why}")

    @staticmethod
    def home(path: str, home: str) -> str | None:
        """入口を置いてよい場所か。"""
        ok = path.startswith(home) and not D.glob_error(path) and not WILD.search(path)
        return None if ok else f"入口は {home} の下に置く（人の承認が要る場所）: {path}"

    def reach(self, c: dict, glob: str) -> str | None:
        """届かない glob（書いても黙って何にも当たらない）の理由。"""
        if glob.startswith("!") or "/" not in glob:
            return None
        fixed = re.match(r"(?:[^/*?{]+/)*", glob)[0].rstrip("/")     # 名前で書いた所まで
        roots = [r for r in c.get("roots") or [] if isinstance(r, str)]
        named = [r for r in roots if r != "."]
        if closed := next((p for p in D.HARNESS_PLACES if fixed and _under(fixed, p) and not any(_under(fixed, r) for r in named)), None):
            return f"{closed}/ は汎用版と人が使う場所"
        if fixed and "." not in roots and not any(_under(fixed, r) or _under(r, fixed) for r in roots):
            return f"部品の根（{'・'.join(roots)}）の外。glob はリポジトリの直下から書く"
        inner = [r for r in self.roots if _under(D.nfc(fixed).casefold(), r)]
        owner = self.roots[max(inner, key=len)] if inner else str(c.get("id"))
        return f"部品 {owner} の根の下なので、効かない" if owner != str(c.get("id")) else None

    def reasons(self, c: dict, at: str, wrong: set[str]) -> None:
        """書くか、absent に理由を書くか。両方・どちらも無いは誤り。"""
        absent, entry = c.get("absent") or {}, c.get("entry") or {}
        value = {name: entry.get(name) if name in ENTRIES else c.get(name) for name in ABSENT}
        for k, why in absent.items():
            if k not in ABSENT:
                self.bad(f"{at}.absent.{k}", f"理由を書ける欄でない（書けるのは {'・'.join(ABSENT)}）")
            elif not _filled(why):
                self.bad(f"{at}.absent.{k}", "無い理由を書く")
            elif value[k]:
                self.bad(f"{at}.absent.{k}", "欄を書いているのに、無い理由もある")
        # 入口が無ければ要らない物と、DB が無ければ要らない物
        need = {"results": entry.get("test"), "red": entry.get("test"), "alive": entry.get("start"), "db_reset": (c.get("env") or {}).get("services")}
        for name, field in ABSENT.items():
            if field and not value[name] and name not in absent and need.get(name, True) and not {field, field.split(".")[0], "absent"} & wrong \
                    and not (self.bundle and field == "stack"):       # 同梱の部品は、案件の技術の行を知らない
                self.bad(f"{at}.{field}", f"空。無いのが正しければ absent の {name} に理由を書く")

        if (reset := entry.get("db_reset")) and not (c.get("env") or {}).get("services") and not {"env", "env.services"} & wrong \
                and not self.home(str(reset), f"{D.ENTRY}/{c.get('id')}/"):       # 場所の誤りは、別に出る
            self.bad(f"{at}.entry.db_reset", "env.services の無い部品は、DB を戻す入口を持てない（どの DB に打つかを確かめられない）。ファイルだけの DB は、試験が自分の一時のフォルダに作る")

    def rows(self, c: dict, at: str) -> None:
        for s in c.get("stack") or []:
            if not re.fullmatch(id_shapes.of("TS"), str(s)):
                self.bad(f"{at}.stack", f"技術スタックの行の番号（TS-01 の形）で書く: {s}")

    def running(self, c: dict, at: str, wrong: set[str]) -> None:
        entry, red, alive = c.get("entry") or {}, c.get("red") or {}, c.get("alive") or {}
        for k in ENTRIES:
            if entry.get(k) and (why := self.home(entry[k], f"{D.ENTRY}/{c.get('id')}/")):
                self.bad(f"{at}.entry.{k}", why)
        if entry.get("test") and "files" not in wrong and not (c.get("files") or {}).get("test"):
            self.bad(f"{at}.files.test", "試験の入口があるのに、契約の試験の置き場所が無い")
        if c.get("results") and "results.unit" not in wrong and c["results"].get("unit") not in FORMATS:
            self.bad(f"{at}.results.unit", f"結果の形は {'・'.join(FORMATS)} のどれか")
        marks = _marks(c)
        if red and "red.marker" not in wrong and (not marks or any(not isinstance(m, str) or len(m.strip()) < 4 for m in marks)):
            self.bad(f"{at}.red.marker", "未実装の印を、空白を除いて 4 文字以上の文字（か、その並び）で書く。短い印は、ほかの失敗にも当たる")
        if alive and not any(w.startswith("alive.") for w in wrong) and set(alive) not in ({"url", "expect"}, {"exit"}):
            self.bad(f"{at}.alive", "常駐する物は url と expect、終わる物は exit だけを書く")
        if "url" in alive and not _port(alive["url"]):
            self.bad(f"{at}.alive.url", f"http://127.0.0.1:番号/道筋 の形で全部書く（番号は 1 から 65535）: {alive['url']}")
        for k, low, high in (("expect", 100, 599), ("exit", 0, 255)):
            if k in alive and not low <= alive[k] <= high:
                self.bad(f"{at}.alive.{k}", f"{low} から {high} で書く")

    def seeds(self, parts: list[dict]) -> None:
        """見本データは、道具が起こした DB にだけ入れる。"""
        entry, env = ([x if isinstance(x := c.get(k), dict) else {} for c in parts] for k in ("entry", "env"))
        if not any(e.get("services") for e in env):
            for c, e in zip(parts, entry, strict=True):
                if e.get("seed"):
                    self.bad(f"components.{c.get('id')}.entry.seed", "道具が起こす DB（env.services）が無い案件には書けない。手元の設定が指す、開発用や外の DB に入る")

    def ports(self, parts: list[dict]) -> None:
        """部品を一緒に起こすので、番号（ポート）は重ねられない。"""
        seen = {}
        for c in parts:
            alive = c.get("alive")
            port = _port(alive.get("url")) if isinstance(alive, dict) else None
            if port and seen.setdefault(port, c.get("id")) != c.get("id"):
                self.bad(f"components.{c.get('id')}.alive.url", f"番号 {port} が部品 {seen[port]} と同じ。一緒に起こせない")

    def extras(self, c: dict, at: str) -> None:
        for t in (c.get("env") or {}).get("tools") or []:
            if not isinstance(t, dict) or set(t) != {"name", "version"} or not all(map(_filled, t.values())):
                self.bad(f"{at}.env.tools", f"{{name: 道具, version: \"版\"}} の組で書く。版は引用符で囲む（3.10 が 3.1 になる）: {t}")
        for x in (c.get("env") or {}).get("pass") or []:
            if why := launch.pass_error(x):
                self.bad(f"{at}.env.pass", f"{x}: {why}")
        for x in c.get("dependency_commands") or []:
            if not _filled(x):
                self.bad(f"{at}.dependency_commands", f"命令の頭を文字で書く: {x}")
        screens, roots = c.get("screens") or {}, [str(r) for r in c.get("roots") or []]
        if screens and not screens.get("shared"):
            self.bad(f"{at}.screens.shared", "共通の部品の置き場所を書く")
        for k, path in screens.items():
            if f"screens.{k}" in FIELDS and path and (D.glob_error(path) or WILD.search(path) or "." not in roots and not any(_under(path, r) for r in roots)):
                self.bad(f"{at}.screens.{k}", f"部品の根の下のフォルダを書く: {path}")
        if c.get("timeout") is not None and c["timeout"] < 1:
            self.bad(f"{at}.timeout", "1 以上の秒で書く")
        if c.get("unit_id"):
            try:
                groups = re.compile(c["unit_id"]).groups
            except re.error:
                groups = 0
            if groups != 1:
                self.bad(f"{at}.unit_id", "番号の所だけを ( ) で囲んだ正規表現で書く")


def read_text(text: str, name: str, bundle: bool = False) -> tuple[dict, list[Finding]]:
    """(原本の中身, 形の誤り)。YAML として読めなければ CannotRun。"""
    try:
        data, twice = yaml.safe_load(text), _twice(text)
    except yaml.YAMLError as e:
        raise CannotRun(f"{name} が YAML として読めない: {' '.join(str(e).split())[:300]}") from None
    if not isinstance(data, dict):
        raise CannotRun(f"{name} の一番外が欄の組でない（schema: と components: から書く）")
    if twice:
        return data, [Finding("S2", name, f"同じ欄を 2 度書いている（後の方だけが効く）: {'・'.join(twice)}")]
    return data, _Form(data, {} if bundle else D.bundles(), bundle).run()


def read(path: pathlib.Path, bundle: bool = False) -> tuple[dict, list[Finding]]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise CannotRun(f"{path.name} が読めない: {e}") from None
    return read_text(text, path.name if bundle else D.DEFINITION, bundle)


def compiled(data: dict, path: pathlib.Path) -> dict:
    return {"from": test_lock.digest(path), **data}


# ---------------------------------------------------------------- 実物
def _git(root: pathlib.Path, *args: str) -> str | None:
    """git の出力。名前が UTF-8 でなくても落ちない。失敗は None。"""
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    return None if p.returncode else os.fsdecode(p.stdout)


def listing(root: pathlib.Path) -> list[str]:
    """Git が持つファイルと、まだ足していないファイル（無視する物は除く）。リンクはリンクのまま、入れ子のリポジトリ（サブモジュール）はフォルダのまま 1 件で返す。"""
    out = _git(root, "ls-files", "-z", "-co", "--exclude-standard")
    if out is None:
        raise CannotRun(f"Git のファイルの一覧が取れない（{root} は Git の作業場所か）")
    return sorted({x.rstrip("/") for x in out.split("\0") if x and os.path.lexists(root / x)})


def _text(path: pathlib.Path) -> str:
    data = path.read_bytes()
    return "" if b"\0" in data else data.decode("utf-8", errors="replace")


def _link(root: pathlib.Path, d: D.Definition, rel: str) -> str | None:
    """リンクの名前と実体で分けが変わる（片方の名前で、もう片方の守りを抜けられる）理由。部品に関わらないリンクは None。"""
    mine, (owner, _) = d.place(rel), d.owner(rel)
    real = os.path.realpath(root / rel)
    to = os.path.relpath(real, os.path.realpath(root)).replace(os.sep, "/")
    inside = not _under(to, "..")
    touches = inside and (d.owner(to + "/x")[0] or any(_under(r, to) for c in d.components for r in c.roots))
    if owner is None and not mine.claims and not touches:
        return None
    if not inside:
        return "リンクの先がリポジトリの外"
    if not os.path.exists(real):
        return f"リンクの先が無い（{to}）"
    if os.path.isdir(real):
        return f"フォルダへのリンク（{to}）。中のファイルに 2 つの名前が付く"
    other = d.place(to)
    return None if (mine.component, mine.kind) == (other.component, other.kind) else f"リンクの先（{to}）と分類が違う"


def _given(root: pathlib.Path) -> set[str] | None:
    """同期の記録にあるファイル。記録が無ければ None（汎用版そのもの・まだ同期していない案件）。"""
    path = root / SYNC
    if not path.is_file():
        return None
    try:
        return set((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("files") or {})
    except (OSError, UnicodeDecodeError, yaml.YAMLError, AttributeError) as e:
        raise CannotRun(f"{SYNC} が読めない: {' '.join(str(e).split())[:200]}") from None


def _nowhere(d: D.Definition, f: str, harness: bool, given: set[str] | None) -> str | None:
    """部品の外のファイルが、置いてよい所にない理由。"""
    if given and f in given or D.hit(d.outside, f):
        return None
    if harness:
        hidden = given is not None and any(_under(f, p) for p in SYNCED)
        return "汎用版の道具の置き場所にあるのに、同期の記録に無い。部品の中へ動かすか、outside に理由を書く" if hidden else None
    if f in test_lock.OUTER or D.hit(D.HARNESS_FILES, f):
        return None
    return "部品の根の下でも汎用版の置き場所でもない。部品に入れるか、outside に理由を書く"


def _ext(path: str) -> str:
    return pathlib.PurePosixPath(path).suffix.lower().lstrip(".")


def _lookalike(d: D.Definition, kept: list[tuple[str, D.Place]], closed: list[str], given: set[str] | None) -> list[Finding]:
    """汎用版と人の場所にある、部品の実装と同じ拡張子のファイル（守りの外に置いた実装かもしれない物）。場所ごとに 1 件で知らせる。"""
    kinds = {_ext(f): at.component for f, at in kept if at.kind == "source" and _ext(f) and _ext(f) not in PLAIN}
    examples = tuple(f"{D.ENTRY}/{c.id}/conform/" for c in d.components)
    found = collections.defaultdict(list)
    for f in closed:
        place = next(p for p in D.HARNESS_PLACES if _under(f, p))
        unknown = given is None and place in (*SYNCED, ".claude", ".github")         # 同期の記録が無ければ、配った物と見分けられない
        if _ext(f) in kinds and not unknown and not d.held(f) and not f.startswith(examples) \
                and f not in (given or ()) and not D.hit(d.outside, f):
            found[place].append(f)
    return [Finding("S4", place, f"部品 {kinds[_ext(fs[0])]} の実装と同じ拡張子のファイルが {len(fs)} 件ある（{_line(fs[0])} など）。実装なら部品の根の下へ動かす。"
                                 "実装でなければ outside に理由を書く", "notice") for place, fs in found.items()]


def sort_files(root: pathlib.Path, d: D.Definition, specified: set[int], files: list[str]) -> tuple[list[Finding], dict[str, collections.Counter]]:
    """S3〜S7・S9 と、部品ごとの分類の件数。specified は単体テスト仕様にある番号。"""
    out, counts, seen, given, kept, closed = [], {c.id: collections.Counter() for c in d.components}, {}, _given(root), [], []
    tail = "正しい置き場所へ動かすか、定義に分類を足す（同梱の部品にも files で足せる）" if d.own else "同梱の定義に無い技術や置き方なら、作り方の定義が要る"
    for f in files:
        at, path, (owner, harness) = d.place(f), root / f, d.owner(f)
        link = path.is_symlink()
        if link and (why := _link(root, d, f)):
            out.append(Finding("S7", f, why))
            continue
        if not at.claims and (owner is None or "/" not in f and D.hit(D.HARNESS_FILES, f)):
            if not link and path.is_file() and _ext(f) not in PLAIN and D.hit(d.outside, f):
                kept.append((f, D.Place(None, "outside")))
            if why := _nowhere(d, f, harness, given):
                out.append(Finding("S4", f, why))
            elif harness:
                closed.append(f)
            continue
        twin = seen.setdefault(D.nfc(f).casefold(), f)
        if twin != f:
            out.append(Finding("S7", f, f"{twin} と大文字と小文字（か濁点の持ち方）だけが違う。1 つのファイルになる OS がある"))
        if path.is_dir() and not link:
            out.append(Finding("S3", f, "部品の中に別のリポジトリ（サブモジュール）がある。中のファイルを分けられない"))
        elif not at.claims:
            if f in (given or ()) or f in test_lock.OUTER:    # 汎用版が配った物は、案件が動かせない
                continue
            out.append(Finding("S3", f, f"部品 {at.component} のどの分類にも当たらない。{tail}"))
        elif at.kind is None:
            out.append(Finding("S5", f, f"2 つ以上に当たる（{'・'.join(f'{c} の {k}' for c, k in at.claims)}）。片方の glob から ! で除く"))
        elif at.kind in ("source", "internal") and d.held(f):
            out.append(Finding("S5", f, f"確定の対象の場所なのに、分類が {at.kind}。test か control にする"))
        else:
            counts[at.component][at.kind] += 1
            if not link and (at.kind in ("source", "internal", "test") or _ext(f) not in PLAIN):
                kept.append((f, at))
    return out + _lookalike(d, kept, closed, given) + _insides(root, d, kept, specified), counts


def _insides(root: pathlib.Path, d: D.Definition, kept: list[tuple[str, D.Place]], specified: set[int]) -> list[Finding]:
    """中身の確かめ（S6・S9）。"""
    numbers = {c.id: _Numbers(c) for c in d.components}
    marks = {c.id: _marks(c.data) for c in d.components}
    spoken = {c.id: {x for g in c.globs["source"] for x in re.findall(r"\w+", g.rpartition("*.")[2])} for c in d.components}     # 実装の glob が名指しする拡張子
    out, real, written = [], set(specified), []
    for f, at in kept:
        text = _text(root / f)
        if at.kind == "test":
            real |= numbers[at.component].all(text)
            if not d.own and _ext(f) not in spoken[at.component] | PLAIN and numbers[at.component].titled(text):
                out.append(Finding("S3", f, f"部品 {at.component} の実装と違う拡張子の、契約の試験。同梱の道具では走らない。作り方の定義が要る"))
            continue
        if at.kind not in ("source", "internal"):             # 走りもせず、実装の担当の目にも触れない所
            found = set().union(*(numbers[c].named(text) for c in ([at.component] if at.component else numbers)))
            written += [(f, at.kind, found)] if found else []
            continue
        if found := numbers[at.component].stated(text) if at.kind == "internal" else numbers[at.component].named(text):
            written.append((f, at.kind, found))
        if word := next((m[0] for m in INNER.finditer(text) if m[0] not in marks[at.component]), None):
            out.append(Finding("S9", f, f"汎用版の内部の語（{word}）がある。実装は、試験されているかどうかを知らない形にする"))
    for f, kind, found in written:                            # 実装では、契約の試験か仕様に実在する番号だけを言う
        if hit := sorted(found if kind == "internal" else found & real):
            out.append(Finding("S6", f, f"契約の試験の番号（{'・'.join(f'UT-{n:03}' for n in hit[:3])}）があるのに、分類が {kind}"
                                        "（試験の glob の書き間違いか、試験の置き違い）"))
    return out


def _items(path: pathlib.Path) -> list[dict]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise CannotRun(f"{path.name} が読めない: {' '.join(str(e).split())[:300]}") from None
    rows = data.get("items") if isinstance(data, dict) else None
    return [i for i in rows if isinstance(i, dict)] if isinstance(rows, list) else []


def units(root: pathlib.Path, d: D.Definition) -> tuple[dict[str, str], list[Finding], dict[int, str]]:
    """(単体テスト仕様の UT → 部品, 指摘, 番号 → 仕様の UT)。

    契約の試験を持つ部品が 1 つならその部品、2 つ以上ならモジュール（modules.yaml）の component で引く。"""
    able = [c.id for c in d.components if c.globs["test"]]
    rows = [i for p in sorted((root / UNITS).rglob("*.yaml")) for i in _items(p) if i.get("id")]
    made = {str(m.get("id")): m.get("component") for m in (_items(root / MODULES) if (root / MODULES).is_file() else [])}
    bad = {p.relative_to(root).as_posix(): "拡張子が .yml。どの道具も .yaml だけを読むので、この仕様は黙って消える" for p in sorted((root / UNITS).rglob("*.yml"))}
    out = {}
    for i in rows:
        ut, target = str(i["id"]), i.get("target")
        md = str((target if isinstance(target, dict) else {}).get("module") or "")
        name = made.get(md)
        if name is None and len(able) == 1:
            out[ut] = able[0]
        elif name in able:
            out[ut] = name
        elif not able:
            bad[ut] = "契約の試験（files.test）を持つ部品が無い"
        elif name is not None:
            bad[md] = f"component の {name} は、契約の試験を持つ部品でない（ある: {'・'.join(able)}）"
        elif md in made:
            bad[md] = f"契約の試験を持つ部品が 2 つ以上ある（{'・'.join(able)}）ので、modules.yaml の行に component を書く"
        else:
            bad[ut] = f"target.module（{md or '無い'}）が modules.yaml に無いので、部品が決まらない"
    return out, [Finding("S8", k, why) for k, why in bad.items()], {int(m[1]): str(i["id"]) for i in rows if (m := re.fullmatch(id_shapes.of("UT", capture=True), str(i["id"])))}


def locked_units(root: pathlib.Path, d: D.Definition, names: dict[int, str], by_ut: dict[str, str]) -> tuple[dict[str, list[tuple[str, str]]], list[Finding]]:
    """確定の一覧（名前 → 確定した（UT, 部品）の並び）と、一覧が定義・仕様・ファイルと合わない所。names は番号 → 仕様の UT、by_ut は仕様の UT → 部品。

    一覧の形: {"feature": …, "files": {パス: 指紋}, "uts": [{"id": "UT-001", "component": "api"}]}。1 つの一覧に 2 つの部品の UT が入ってよい。
    uts の無い一覧（欄を足す前に作った物）は、確定したファイルの中の番号と、そのファイルの部品で読む（定義の無い案件なら同梱の部品になる）。"""
    locks, unread = test_lock.load(root)
    if unread:
        raise CannotRun(f"{test_lock.LOCKS}/{'・'.join(unread)} が読めない")
    have, numbers, out, bad, clear, heads = {c.id for c in d.components}, {c.id: _Numbers(c) for c in d.components}, {}, [], {}, {}
    there: set[tuple[str, str]] = set()                       # どれかの確定したファイルの中にある（UT, 部品）
    for name, lock in locks.items():
        bad += [Finding("S8", f, f"確定した試験（{name}）なのに、定義では確定の対象でない（分類は {d.place(f).kind or '無し'}）。試験の glob を直す")
                for f in lock["files"] if not d.held(f)]
        texts = [(at.component, _text(root / f)) for f in lock["files"] if (at := d.place(f)).kind == "test" and (root / f).is_file()]
        found = {(names.get(n, f"UT-{n:03}"), c) for c, text in texts for n in numbers[c].stated(text)}
        heads[name] = {names.get(n, f"UT-{n:03}") for c, text in texts for n in numbers[c].titled(text)}
        there |= found
        if "uts" not in lock:
            out[name] = sorted(found)
            continue
        rows = lock["uts"] if isinstance(lock["uts"], list) else [lock["uts"]]
        fine = [r for r in rows if isinstance(r, dict) and re.fullmatch(id_shapes.of("UT"), str(r.get("id"))) and str(r.get("component")) in have]
        if len(fine) < len(rows):
            bad.append(Finding("S8", f"{test_lock.LOCKS}/{name}.json", "uts の行が {id, component} の組でないか、component が定義に無い: "
                                                                       f"{next(r for r in rows if r not in fine)}"))
        else:
            clear[name] = fine
        out[name] = sorted({(r["id"], r["component"]) for r in fine})
    listed = {ut for rows in out.values() for ut, _ in rows}
    for name in clear:
        whys = [f"{ut} は仕様では {by_ut[ut]}、一覧では {c}" for ut, c in out[name] if by_ut.get(ut, c) != c]
        whys += [f"{ut}（{c}）が、確定したファイルのどれにも無い" for ut, c in out[name] if (ut, c) not in there]
        whys += [f"{ut} は確定したファイルにあるのに、どの一覧の uts にも無い" for ut in sorted(heads[name] - listed)]
        if whys:
            bad.append(Finding("S8", f"{test_lock.LOCKS}/{name}.json", f"{len(whys)} 件: " + "・".join(whys[:5])))
    return out, bad


def wanted(locked: dict[str, list[tuple[str, str]]]) -> dict[str, list[str]]:
    """部品 → 結果に求める UT。確定の一覧に載った物だけ（仕様をまとめて凍結し、1 機能ずつ作っても止まらない）。"""
    out = collections.defaultdict(set)
    for rows in locked.values():
        for ut, component in rows:
            out[component].add(ut)
    return {c: sorted(uts) for c, uts in out.items()}


def pending(root: pathlib.Path, d: D.Definition, counts: dict[str, collections.Counter], want: dict[str, list[str]]) -> dict[str, str]:
    """「まだ試験が無い」部品 → 知らせの文。契約の試験のファイルも、確定の一覧の行も 1 件も無い間だけ（1 件でも確定した後の 0 件は不合格）。"""
    held = {at.component for lock in test_lock.load(root)[0].values() for at in map(d.place, lock["files"]) if at.kind != "control"} | set(want)
    out = {}
    for c in d.components:
        if c.globs["test"] and not counts[c.id]["test"] and c.id not in held:
            lost = [r for r in c.roots if not (root / r).is_dir()]
            out[c.id] = "契約の試験が 1 件も無く、確定もしていない（" + (f"フォルダ {'・'.join(lost)} もまだ無い。" if lost else "") + \
                f"実装は {counts[c.id]['source']} 件）"
    return out


def unseen(d: D.Definition, counts: dict[str, collections.Counter]) -> list[str]:
    """汎用版が見ていない物。黙って合格にしないために毎回出す。"""
    out, own = [], d.data.get("own_ddl")
    for c in d.components:
        absent = c.data.get("absent") or {}
        out += [f"部品 {c.id} の生成物 {g['glob']} は、作り直して比べていない（{g['reason']}）"
                for g in (c.data.get("files") or {}).get("generated") or [] if "command" not in g]
        if why := absent.get("layers"):
            out.append(f"部品 {c.id} の層の向きは見ていない（{why}）")
        if c.globs["test"] and not (c.data.get("entry") or {}).get("test"):
            out.append(f"部品 {c.id} の契約の試験は、定義の入口からは走らせていない（{absent.get('test')}）")
        if c.globs["source"] and not counts[c.id]["source"] and sum(counts[c.id].values()):
            out.append(f"部品 {c.id} は、ファイルがあるのに実装（source）が 0 件（まだ作っていないか、ほかの分類が実装を取っている）")
    if own:
        out.append(f"表の作成の文 {own['glob']} は、設計と照らしていない（{own['reason']}）")
    return out


def _against(root: pathlib.Path, d: D.Definition, files: list[str]) -> list[Finding]:
    """定義の欄と実物: 入口のファイル・compose のファイル・技術スタックの行・案件が持つ表の作成の文。"""
    out, own = [], d.data.get("own_ddl")
    if own and not any(D.hit((own["glob"],), f) for f in files):
        out.append(Finding("S2", "own_ddl", f"{own['glob']} に当たるファイルが無い"))
    rows = {str(i.get("id")) for i in _items(root / TECH)} if (root / TECH).is_file() else None
    for c in d.components:
        commands = [g["command"] for g in (c.data.get("files") or {}).get("generated") or [] if "command" in g]
        for path in [*(c.data.get("entry") or {}).values(), *commands]:
            if path and (not (root / path).is_file() or not os.access(root / path, os.X_OK)):
                out.append(Finding("S2", path, f"部品 {c.id} の入口が無いか、実行の印が付いていない"))
        services = (c.data.get("env") or {}).get("services")
        if services and not (root / services).is_file():
            out.append(Finding("S2", f"components.{c.id}.env.services", f"{services} が無い"))
        if rows is not None and (lost := [s for s in c.data.get("stack") or [] if s not in rows]):
            out.append(Finding("S2", f"components.{c.id}.stack", f"技術スタックに無い行: {'・'.join(lost)}"))
    return out


def misnamed(files: list[str]) -> list[Finding]:
    """定義に似た名前のファイル。名前が違うと定義が無いと見て、同梱の定義で動く。"""
    like = [f for f in files if f not in (D.DEFINITION, D.COMPILED) and re.sub(r"[\W_]", "", f.rpartition("/")[2]).lower().startswith("builddefinition")]
    return [Finding("S1", f, f"作り方の定義に似た名前だが、定義として読んでいない。定義なら名前を {D.DEFINITION} にする", "notice") for f in like]


def check(root: pathlib.Path) -> dict:
    """確かめの全部。"""
    own, out, files = D.has_own(root), [], listing(root)
    if own:
        data, out = read(root / D.DEFINITION)
        if out:                                               # 形に誤りがある定義で分けても、指摘が増えるだけで読めない
            return {"definition": "案件", "findings": out, "counts": {}, "pending": {}, "units": {}, "locked": {}, "wanted": {}, "unseen": []}
        d = D.Definition(D.expand(data))
        try:
            same = json.loads((root / D.COMPILED).read_text(encoding="utf-8")) == compiled(data, root / D.DEFINITION)
        except (OSError, ValueError):
            same = False
        out = [] if same else [Finding("S1", D.COMPILED, f"原本と合わない。作り直す: {D.COMPILE}")]
        out += _against(root, d, files)
    else:
        d = D.bundled()
    out += misnamed(files)
    by_ut, lost, names = units(root, d)
    found, counts = sort_files(root, d, set(names), files)
    locked, wrong = locked_units(root, d, names, by_ut)
    want = wanted(locked)
    out += found + lost + wrong
    return {"definition": "案件" if own else f"同梱（{D.DEFAULT}）", "counts": counts, "pending": pending(root, d, counts, want), "units": by_ut,
            "locked": locked, "wanted": want, "unseen": unseen(d, counts), "findings": out if own else [dataclasses.replace(f, level="notice") for f in out]}


def _rows(d: D.Definition) -> dict[str, dict[str, str]]:
    """部品（定義の全体は空の名前）→ 欄 → 値の文。欄は数え上げず、定義にある物を全部出す（欄を足しても、差に出し忘れない）。"""
    def text(value) -> str:
        if isinstance(value, list) and all(isinstance(x, (str, dict)) and (isinstance(x, str) or "glob" in x) for x in value):
            return " ".join(x if isinstance(x, str) else x["glob"] for x in value)
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    def flat(data: dict) -> dict[str, str]:
        out = {}
        for k, v in data.items():
            if isinstance(v, dict) and k in ("entry", "results", "red", "alive", "env"):
                out |= {f"{k}.{x}": text(y) for x, y in v.items()}
            else:
                out[k] = text(v)
        return out

    out = {"": flat({k: v for k, v in d.data.items() if k not in ("schema", "components", "from")})}
    for c in d.components:
        data = {k: v for k, v in c.data.items() if k not in ("id", "bundle", "roots", "files", "added")}
        out[c.id] = {"の根": " ".join(c.roots), **{f"の {k}": " ".join(v) for k, v in c.globs.items()}, **{f"の {k}": v for k, v in flat(data).items()}}
    return out


def moved(root: pathlib.Path, base: str) -> list[tuple[str, str, str]]:
    """base の定義で分け直し、守りの対象から外れた物を（パス, 前の分け, 今の分け）で返す。

    実装・契約の試験・試験の走り方から別の分類になったファイル、消えた契約の試験（同じ変更で動かすと、分けの差には出ない）、
    定義のどの欄の差も（まだファイルの無い所の変更は、ファイルの差には出ない）。"""
    if _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}") is None:
        raise CannotRun(f"比べる元 {base} が無い")
    text = _git(root, "show", f"{base}:./{D.DEFINITION}")
    given = _git(root, "show", f"{base}:./tools/stacks/{D.DEFAULT}/{D.BUNDLED}.json")        # 元の版の同梱の定義。無ければ今の物
    have = D.parse(given, f"{base} の同梱の定義") if given else None
    if text is None:                                          # 元に定義が無ければ同梱の定義で分ける
        old = D.Definition(have) if have else D.bundled()
    else:
        data, out = read_text(text, f"{base} の定義")
        if out:
            raise CannotRun(f"{base} の定義に誤りがあるので、分け直せない（{out[0].where}: {out[0].message}）")
        old = D.Definition(D.expand(data, {**D.bundles(), **{c["id"]: c for c in have["components"]}} if have else None))
    new, rows, now = D.load(root), [], listing(root)
    for f in now:
        a, b = old.place(f), new.place(f)
        if a.kind in ("source", "test", "control") and (b.component, b.kind) != (a.component, a.kind):
            rows.append((f, f"{a.component} {a.kind}", f"{b.component or '-'} {b.kind or '-'}"))
    for f in sorted(set((_git(root, "ls-tree", "-r", "-z", "--name-only", base) or "").split("\0")) - {"", *now}):
        if (a := old.place(f)).kind in ("test", "control"):
            rows.append((f, f"{a.component} {a.kind}", "消えた"))
    if text is not None:                                      # 初めて定義を書く変更では、全部が差になるので出さない
        a, b = _rows(old), _rows(new)
        for c in [*(c for c in b if c not in a), *a]:
            if c not in b:
                rows.append((f"（定義）部品 {c}", "ある", "無い"))
                continue
            rows += [(f"（定義）部品 {c}", "無い", "ある")] if c not in a else []
            was, now_ = a.get(c, {}), b[c]
            rows += [(f"（定義）{c} {k}" if c else f"（定義）{k}", was.get(k) or "-", now_.get(k) or "-")
                     for k in dict.fromkeys([*now_, *was]) if (was.get(k) or "-") != (now_.get(k) or "-")]
    return rows


# ---------------------------------------------------------------- 命令
def _line(text: str) -> str:
    return text if text.isprintable() else ascii(text)        # 改行などのある名前で、行を割らせない


def _print(findings: list[Finding]) -> None:
    for f in sorted(findings, key=lambda f: (f.code, f.where)):
        print(f"{'誤り' if f.level == 'error' else '知らせ'} {f.code} | {_line(f.where)} | {f.message}")


def _compile(root: pathlib.Path, bundle: bool) -> int:
    pairs = [(p, p.with_suffix(".json")) for p in sorted(D.HERE.glob(f"*/{D.BUNDLED}.yaml"))] if bundle else [(root / D.DEFINITION, root / D.COMPILED)]
    code = 0
    for source, to in pairs:
        data, out = read(source, bundle)
        _print(out)
        if out:
            code = 1
            continue
        to.write_text(json.dumps(compiled(data, source), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"作った: {to.name}（部品 {len(data['components'])}）")
    return code


def _check(root: pathlib.Path, as_json: bool) -> int:
    r = check(root)
    errors = sum(f.level == "error" for f in r["findings"])
    if as_json:
        rows = [dataclasses.asdict(f) for f in sorted(r["findings"], key=lambda f: (f.code, f.where))]
        print(json.dumps({**r, "findings": rows, "pending": [{"component": k, "message": v} for k, v in r["pending"].items()]}))
        return 1 if errors else 0
    _print(r["findings"])
    for name, count in r["counts"].items():
        print(f"部品 {name}: " + ("・".join(f"{k} {count[k]}" for k in D.CLASSES if count[k]) or "ファイルはまだ無い"))
    for name, why in r["pending"].items():
        print(f"まだ無い: 部品 {name} は{why}")
    for why in r["unseen"]:
        print(f"見ていない: {why}")
    print(f"check: {r['definition']}の定義。誤り {errors} 件・知らせ {len(r['findings']) - errors} 件")
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[2])
    sub = ap.add_subparsers(dest="cmd", required=True)
    cmd = {name: sub.add_parser(name) for name in ("compile", "check", "classify", "moved", "fields")}
    for p in cmd.values():
        p.add_argument("--root", type=pathlib.Path, default=argparse.SUPPRESS)      # 命令の後にも書ける
    cmd["compile"].add_argument("--bundled", action="store_true")
    cmd["check"].add_argument("--json", action="store_true")
    cmd["classify"].add_argument("paths", nargs="+")
    cmd["moved"].add_argument("--base", required=True)
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")         # 名前が UTF-8 でないファイルも、落ちずに出す
    try:
        if (a.root / D.DEFINITION).is_file() and not hasattr(test_lock, "own"):
            raise CannotRun(f"tools/{pathlib.Path(test_lock.__file__).name} が前の版で、定義の試験を確定できない。/sync-projects の差分を取り込む")
        if a.cmd == "compile":
            return _compile(a.root, a.bundled)
        if a.cmd == "check":
            return _check(a.root, a.json)
        if a.cmd == "fields":
            print(field_table(), class_table(), sep="\n\n")
        elif a.cmd == "moved":
            for row in moved(a.root, a.base):
                print(*map(_line, row), sep="\t")
        else:
            d = D.load(a.root)
            for p in a.paths:
                at = d.place(p)
                print(_line(p), at.component or "-", at.kind or "-", sep="\t")
        return 0
    except (CannotRun, D.DefinitionError) as e:
        print(f"stack: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
