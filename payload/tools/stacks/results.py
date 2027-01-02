"""results — 部品の試験の入口を走らせ、結果のファイルを読んで、確定した UT と照らす。

  from stacks import guards, results
  found, told = results.check(root, guards.load(root), "api")      # found が空なら合格。told は知らせ（止めない）

合否は結果のファイルで決める。終了コードは食い違いを見つけるためだけに使う（入口が失敗を飲み込む・組み立てが落ちる）。
合格の条件は 1 つ: 終わりの値が 0 で、確定した UT が全部 1 回以上出て、全部の試験に印（落ちた・飛ばした・知らない物）が無い。
符号: R0 確かめていない（走らせられない・時間切れ） / R1 結果が無い・読めない・前の物・数が合わない / R2 終了コードと結果の食い違い / R3 0 件 / R4 落ちた /
R5 飛ばした・合格と言えない印 / R6 確定した UT が走っていない / R8 1 つの名前に UT が 2 つ
終わりの守り（hooks）も読むので、標準の部品だけで書く。言語の名前はここに書かない（試験が止める）。
"""
from __future__ import annotations

import dataclasses
import datetime
import json
import os
import pathlib
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

import id_shapes
import test_lock
from stacks import launch
from stacks.unit_numbers import Numbers

PASS, FAIL, SKIP, ODD = "合格", "落ちた", "飛ばした", "合格と言えない"
GOOD = {"passed", "pass", "success", "successful", "succeeded", "ok", "run", "completed"}      # status と result の、合格を表す値。ほかの値は合格にしない
QUIET = {"properties", "property", "system-out", "system-err", "attachments", "output"}       # 合否を表さない中身
GROUP = "（組）"                              # 試験の行に出ない失敗の名前の頭
NOT_RUN = (126, 127)                          # 入口の中の道具が無い・動かせない、の終了コード（POSIX の殻）
OLD = 2                                       # 秒。ファイルの時刻と時計の粗さの分
ZONE = 15 * 3600                              # 秒。時差の書かれていない時刻は、どの時差でも前の物と言えるときだけ前の物とする
TOOL = pathlib.Path(__file__).with_stem("environment")      # 道具と DB をそろえる物。YAML を読むので、ここには読み込まず、別の過程で走らせる
WAIT = 1200                                   # 秒。道具の導入・DB の起動・初めの戻しの合わせた上限
TAIL = 1500                                   # 字。入口の出力の終わり
TOOL_TAIL = 8000                              # 字。そろえる物の出力の終わり。渡さなかった環境変数の名前が、落ちた理由の後ろに 2,000 字を超えて並ぶ
SCRATCH = ".claude/state/tmp"                 # 結果の置き場を作る所（Git は無視する）


@dataclasses.dataclass(frozen=True)
class Case:
    name: str
    group: str                                # 入れ物（クラスなど）の名前
    state: str
    text: str                                 # 落ちた・飛ばした理由
    uts: frozenset[int]                       # 名前にある番号。入れ物の名前にある番号は数えない


@dataclasses.dataclass
class Run:
    code: int | None                          # None は、走らせられなかった・時間切れ
    cases: list[Case]
    bad: list[str]                            # 結果として使えない理由
    tail: str
    empty: bool = False                       # 結果のファイルが 1 つも無い


@dataclasses.dataclass(frozen=True)
class Problem:
    code: str
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.code} {self.where}: {self.message}"


# ---------------------------------------------------------------- 読む
def _tag(e: ET.Element) -> str:
    return e.tag.rpartition("}")[2] if isinstance(e.tag, str) else ""


def _count(e: ET.Element, name: str) -> int:
    value = e.get(name) or "0"
    return int(value) if value.isdecimal() else 1                          # 数でない値は、あったと見る


def _wrong(tag: str) -> bool:
    return tag.lower().endswith(("failure", "error"))                       # 走らせ直して通った試験の flakyFailure・rerunError も落ちた物


def _case(e: ET.Element, numbers: Numbers) -> Case:
    marks = [(t, c) for c in e if (t := _tag(c)) and t not in QUIET]
    bad = [c for t, c in marks if _wrong(t)]
    skipped = [c for t, c in marks if t == "skipped"]
    odd = [t for t, _ in marks if not _wrong(t) and t != "skipped"]
    odd += [f"{k}={v}" for k in ("status", "result") if (v := e.get(k)) is not None and v.lower() not in GOOD]
    state = FAIL if bad else SKIP if skipped else ODD if odd else PASS
    said = [" ".join(filter(None, [c.get("type"), c.get("message"), "".join(c.itertext())])) for c in bad or skipped]
    name = e.get("name") or ""
    return Case(name, e.get("classname") or "", state, " ".join(said or odd).strip(), frozenset(numbers.all(name)))


def _stale(stamp: str | None, since: float) -> bool:
    """結果の中の時刻が、走らせ始めるより前か。"""
    try:
        at = datetime.datetime.fromisoformat((stamp or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return False                                                        # 書き方が分からない時刻は、ファイルの時刻だけで見る
    zoned = at.tzinfo is not None
    return (at if zoned else at.replace(tzinfo=datetime.timezone.utc)).timestamp() < since - (60 if zoned else ZONE)


def read(folder: pathlib.Path, numbers: Numbers, since: float) -> tuple[list[Case], list[str]]:
    """(試験, 結果として使えない理由)。folder の下の全部の *.xml を読む。"""
    cases, bad = [], []
    there = [p for p in sorted(folder.rglob("*")) if not p.is_dir() or p.is_symlink()]
    files = [p for p in there if p.suffix == ".xml"]
    if not files:
        other = "・".join(p.relative_to(folder).as_posix() for p in there[:3])
        return [], ["渡したフォルダに結果のファイル（*.xml）が無い" + (f"（あるのは {other}）" if other else "")]
    for p in files:
        rel = p.relative_to(folder).as_posix()
        if p.is_symlink() or not p.is_file():
            bad.append(f"{rel} がファイルでない（リンクは読まない）")
            continue
        if p.stat().st_mtime < since - OLD:
            bad.append(f"{rel} は、走らせる前からある結果（前の結果を写さず、試験を走らせて書く）")
            continue
        try:
            data = p.read_bytes()
            if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
                raise ValueError("実体の宣言がある")
            top = ET.fromstring(data)
            if _tag(top) not in ("testsuites", "testsuite"):
                raise ValueError(f"一番外が {_tag(top)}")
        except (ET.ParseError, ValueError, LookupError) as e:
            bad.append(f"{rel} を結果として読めない（{e}）")
            continue
        suites = [e for e in top.iter() if _tag(e) in ("testsuites", "testsuite")]
        if any(_stale(e.get("timestamp"), since) for e in suites):
            bad.append(f"{rel} の中の時刻が、走らせ始めるより前（前の結果の写し）")
            continue
        mine = [_case(e, numbers) for e in top.iter() if _tag(e) == "testcase"]
        if any(not c.name.strip() for c in mine):
            bad.append(f"{rel} に、名前の無い試験がある")
        cases += mine
        for e in suites:                                                    # 集計の数は合否に使わない。試験の行と違えば、行が抜けている
            rows = [x for x in e.iter() if _tag(x) == "testcase"]
            if e.get("tests") is not None and _count(e, "tests") not in (len(rows), len([x for x in e if _tag(x) == "testcase"])):
                bad.append(f"{rel} の試験の数（tests={e.get('tests')}）と、試験の行の数（{len(rows)}）が違う")
            if _count(e, "skipped") + _count(e, "disabled") and not any(_case(x, numbers).state in (SKIP, ODD) for x in rows):
                bad.append(f"{rel} に飛ばした数があるのに、どの試験かの印が無い")
        loose = [c for e in suites for c in e if _wrong(_tag(c))]
        said = max((_count(e, "failures") + _count(e, "errors") for e in suites), default=0)
        if loose or said and not any(c.state == FAIL for c in mine):       # 試験の行に出ない失敗（読み込みや後始末で落ちた）
            why = " ".join(filter(None, [loose[0].get("message"), "".join(loose[0].itertext())])).strip() if loose else f"組の失敗の数が {said}"
            cases.append(Case(f"{GROUP}{rel}", "", FAIL, why, frozenset()))
    return cases, bad


# ---------------------------------------------------------------- 走らせる
def enter(root: pathlib.Path, c, entry: str, args=(), limit: float | None = None, values: dict | None = None, past: bool = False) -> tuple[int | None, str]:
    """部品 c の入口を 1 回走らせる。(終了コード, 出力の終わり)。終了コードが None なら、走らせられなかった・時間切れ・出力が多すぎた。

    入口は entry の名前（test など）か場所。うまくいかなければ、訳と、渡さなかった環境変数の名前も出力に足す。
    past は launch と同じ（人がいない間でも、main が前に指した版の入口を通す。赤の見直しの写しの中だけで使う）。"""
    got = launch.run(root, c.data, entry, args, values=values, seconds=limit or limit_of(c), past=past)
    tail = got.out.strip()[-TAIL:]
    return got.code, "\n".join(filter(None, [got.why, tail] if got.code is None else [tail, got.why]))


def limit_of(c) -> int:
    return c.data.get("timeout") or 600


def has_database(c) -> bool:
    return bool((c.data.get("env") or {}).get("services"))


def _tool(root: pathlib.Path, c, args, limit: float, **more: str) -> tuple[int | None, str]:
    """道具と DB をそろえる物を、別の過程で走らせる（出力を、終わりの守りの返事に混ぜない）。

    入口ではないので、手元の環境変数を全部渡す。入口に渡す物は、その道具が選ぶ。"""
    got = launch.run(root, c.data, sys.executable, args, values={**os.environ, **more}, seconds=limit)
    tail = got.out.strip()[-TOOL_TAIL:]
    return got.code, tail if got.code is not None else f"{limit:g} 秒で終わらないか、走らせられない。{tail}"


def environment_run(root: pathlib.Path, c, command: str, limit: float, past: bool = False, **more: str) -> tuple[int | None, str]:
    """そろえる物の命令（prepare・down）を打つ。"""
    return _tool(root, c, [str(TOOL), command, "--root", str(root), "--component", c.id, *(["--past"] if past else [])], limit, **more)


# 戻した物だけが、今のつなぐ先を知っている。戻した同じ過程から、値をファイルで受け取る
RESET = """import importlib.util, json, sys
path, root, part, out, past = sys.argv[1:]
spec = importlib.util.spec_from_file_location("gn_environment", path)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
try:
    env = tool.Environment(root, [part], past=past == "past")
    env.reset()
except (tool.Failed, tool.CannotRun) as e:
    sys.exit(str(e))
with open(out, "w", encoding="utf-8") as f:
    json.dump(env.values, f)
"""


def database(root: pathlib.Path, c, limit: float, past: bool = False) -> tuple[dict, str]:
    """(接続の値, 戻せない理由)。自分が起こした DB だけを戻す（手元の設定の、開発用の DB を消さない）。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        out = pathlib.Path(tmp) / "values.json"
        code, tail = _tool(root, c, ["-c", RESET, str(TOOL), str(root), c.id, str(out), "past" if past else "now"], limit)
        if code != 0:
            return {}, f"試験の前に DB を戻せない（db_reset。終了コード {'無し' if code is None else code}）: {tail}"
        return json.loads(out.read_text(encoding="utf-8")), ""


def run(root: pathlib.Path, c, ids=(), limit: float | None = None, past: bool = False) -> Run:
    """部品 c の試験の入口を 1 回走らせ、結果を読む。ids は UT-001 の形の番号（無ければ全部）。"""
    limit = limit or limit_of(c)
    until = time.monotonic() + limit
    values = None
    if has_database(c):
        values, why = database(root, c, limit, past)
        if why:
            return Run(None, [], [why], why)
    (root / SCRATCH).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root / SCRATCH, ignore_cleanup_errors=True) as out:
        folder, since = pathlib.Path(out).resolve(), time.time()
        code, tail = enter(root, c, "test", [str(folder), *ids], max(1, until - time.monotonic()), values, past)
        if code is None:
            return Run(None, [], [tail], tail)
        return Run(code, *read(folder, Numbers(c), since), tail, not any(p.is_file() for p in folder.rglob("*.xml")))


# ---------------------------------------------------------------- 照らす
def _ut(n: int) -> str:
    return f"UT-{n:03}"


def locked(root: pathlib.Path, g, locks: dict | None = None) -> dict[str, set[int]]:
    """部品 → 確定した UT の番号。uts の無い一覧（前の形）は、確定したファイルの中の番号で読む。解いている一覧は数えない。"""
    out: dict[str, set[int]] = {}
    for lock in (test_lock.load(root)[0] if locks is None else locks).values():
        if lock.get("unlocked"):
            continue
        if "uts" in lock:
            rows = {(int(m[1]), str(r.get("component"))) for r in lock["uts"] if isinstance(r, dict)
                    and (m := re.fullmatch(id_shapes.of("UT", capture=True), str(r.get("id"))))}
        else:
            rows = {u for f in lock["files"] if (root / f).is_file() for u in g.units(f, (root / f).read_text(encoding="utf-8", errors="replace"))}
        for n, part in rows:
            out.setdefault(part, set()).add(n)
    return out


def _short(text: str, size: int = 300) -> str:
    return " ".join(text.split())[:size]


def judge(c, r: Run, want: set[int]) -> tuple[list[Problem], list[str]]:
    """(指摘, 知らせ)。want は、この部品の確定した UT の番号。"""
    at, out, told = f"部品 {c.id}", [], []
    if r.bad:
        why = "・".join(r.bad)
        return [Problem("R0", at, f"確かめていない: {why}") if r.code is None else Problem("R1", at, why + (f"。入口の出力: {_short(r.tail)}" if r.tail else ""))], told
    failed = [x for x in r.cases if x.state == FAIL]
    if r.code and not failed:
        out.append(Problem("R2", at, f"落ちた試験の印が無いのに、入口が {r.code} で終わった（組み立てか入口の失敗）: {_short(r.tail)}"))
    if not r.code and failed:
        out.append(Problem("R2", at, "落ちた試験があるのに、入口が 0 で終わった（失敗を飲み込んでいる）"))
    if not r.cases:
        return [*out, Problem("R3", at, "走った試験が 0 件")], told
    out += [Problem("R4", x.name, f"落ちた: {_short(x.text)}") for x in failed]
    odd = [x for x in r.cases if x.state in (ODD, SKIP)]
    out += [Problem("R5", x.name, f"{x.state}: {_short(x.text)}") for x in odd]
    ran = set().union(*(x.uts for x in r.cases if len(x.uts) == 1))          # 2 つの番号がある名前は、どちらを確かめたか分からない
    boxed = {n for x in r.cases for n in Numbers(c).all(x.group)} - ran
    out += [Problem("R6", _ut(n), "確定したのに、走った試験の中に無い" + ("（番号が入れ物の名前にだけある。試験の名前に書く）" if n in boxed else "")) for n in sorted(want - ran)]
    twice = [x for x in r.cases if len(x.uts) > 1]
    out += [Problem("R8", x.name, "1 つの試験の名前に UT が 2 つ以上ある（1 つずつの試験に分ける）") for x in twice]
    if more := sorted(ran - want):                                           # 確定していない試験を止めるのは、確定の確かめ（test_lock・S8）
        told.append(f"{at}: 走った試験の {'・'.join(map(_ut, more[:5]))}{' ほか' if len(more) > 5 else ''} が、確定の一覧に無い")
    return out, told


def absent(c, entry: str) -> str:
    return str((c.data.get("absent") or {}).get(entry) or "理由が無い")


def check(root: pathlib.Path, g, part: str, limit: float | None = None) -> tuple[list[Problem], list[str]]:
    """部品 part の試験を全部走らせて照らす。(指摘, 知らせ)。"""
    c, want = g.parts[part], locked(root, g).get(part, set())
    have = {g.kind(f) for f in g.files() if g.component(f) is c}
    if not (c.data.get("entry") or {}).get("test"):
        return [], [f"部品 {part} の試験は走らせる入口が無いので、見ていない（{absent(c, 'test')}。確定した UT {len(want)} 件）"]
    r = run(root, c, limit=limit)
    fresh = not want and "test" not in have and part not in g.locked_parts(f for x in test_lock.load(root)[0].values() for f in x["files"])
    if fresh and r.code is not None and not r.cases and (not r.bad or r.empty):     # 契約の試験をまだ書いていない部品
        if r.code == 0 or r.code not in NOT_RUN and not have & {"source", "internal"}:      # 試験が無いと 0 以外で終わる道具もある。実装か細部の試験があれば、組み立ての失敗と見分けられない
            return [], [f"まだ無い: 部品 {part} は、契約の試験が 1 件も無く、確定もしていない"]
        why = "入口の中の道具が無いか、動かせない" if r.code in NOT_RUN else "実装か細部の試験があるのに、試験が 1 件も走っていない。組み立ての失敗か、試験が無いと 0 以外で終わる道具（入口で 0 に直す）"
        return [Problem("R2", f"部品 {part}", f"入口が {r.code} で終わった（{why}）: {_short(r.tail)}")], []
    found, told = judge(c, r, want)
    return found, [*told, f"部品 {part}: 試験 {len(r.cases)} 件・確定した UT {len(want)} 件"]


def report(found: list[Problem], most: int = 20) -> str:
    rows = [str(p) for p in found[:most]]
    return "\n".join(rows + ([f"ほか {len(found) - most} 件"] if len(found) > most else []))
