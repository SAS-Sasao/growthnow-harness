"""適合の試し（tools/stacks/conform.py）が、守りを 1 つずつ外すと、決めた件を「違う」と言うことの試験。案件の作りは test_conform.py と同じ物を使う。"""
from __future__ import annotations

import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time
import types

import pytest
from test_conform import HERE, MARK, OK, ROOT, UNSEEN, of, project, run, toy


def cut(attr: str, body: str) -> str:
    """関数 attr の答え r から、指摘を抜く文。"""
    return f"\n_was_{attr} = {attr}\n\n\ndef {attr}(*a, **k):\n    r = _was_{attr}(*a, **k)\n    return {body}\n"


RESULTS, STACK, ORDER, LOCK, REDS, GUARD = ("tools/stacks/results.py", "tools/stacks/stack.py", "tools/loop_check.py", "tools/test_lock.py", "tools/stacks/red.py", "tools/stacks/guards.py")
GREENED = "[{**x, 'kind': MISSING} if x['kind'] == '%s' else x for x in r]"
# 守りの名前 → (道具, 外す文, 「違う」になる件)。道具の写しの後ろに文を足して、その符号だけを出さなくする
OFFS = {
    **{c: (RESULTS, cut("check", f"([p for p in r[0] if p.code != '{c}'], r[1])"), k) for c, k in
       {"R1": "K20 K25", "R2": "K24", "R3": "K20", "R4": "K21 K32", "R5": "K23", "R6": "K26", "R8": "K28"}.items()},
    **{c: (STACK, cut("check", f"{{**r, 'findings': [f for f in r['findings'] if f.code != '{c}']}}"), k) for c, k in
       {"S3": "K72", "S4": "K68 K72", "S6": "K61 K62", "S8": "K26", "S9": "K27"}.items()},
    **{c: (ORDER, cut("check", f"{{**r, 'items': [i for i in r['items'] if i['code'] != '{c}']}}"), k) for c, k in
       {"DL1": "K58", "DL2": "K51 K52 K55", "DL3": "K46 K53", "DL4": "K57", "DL5": "K96", "DL8": "K15 K16 K17", "DL9": "K47"}.items()},
    "確定": (LOCK, cut("problems", "[x for x in r if '変わっている' not in x[1]]"), "K41 K43 K92"),
    "確定に効くファイル": (LOCK, cut("problems", "[x for x in r if '後から増えている' not in x[1]]"), "K46"),
    "一覧に無い": (LOCK, cut("unlisted", "[]"), "K42"),
    **{k: (REDS, cut("check_part", GREENED % k), c) for k, c in {"テストの誤り": "K14", "未確認": "K13 K14", "通る": "K15 K16"}.items()},
    "シナリオ": ("tools/contract_tests.py", "\n\ndef run(root):\n    return []\n", "K91"),
    "赤（未実装の印の無い応答）": ("tools/red_check.py", cut("classify_outside", "(MISSING, r[1]) if r[0] == UNSURE else r"), "K93"),
    "書けない": (GUARD, "\nGuards.may = lambda self, *a: True\n", "K65 K66 K81 K82"),
    "書けない（確定した試験）": (LOCK, "\n\ndef locked(root):\n    return set()\n", "K82 K92"),
    "落ちた": (RESULTS, "\n_was_enter = enter\n\n\ndef enter(root, c, entry, *a, **k):\n    r = _was_enter(root, c, entry, *a, **k)\n    return r if entry == 'test' else (0, r[1])\n", "K85 K86"),
    "終われない": (".claude/hooks/stop_check.py", ("        if found:\n", "        if False:\n"), "K95"),
}
# 何でも止める守りも、正しい変更の件が見つける
OVER = {
    "静的": (STACK, cut("check", "{**r, 'findings': [*r['findings'], Finding('S3', 'x', 'x')]}"), None),
    "結果": (RESULTS, cut("check", "([*r[0], Problem('R4', 'x', 'x')], r[1])"), "K01 K02 K04"),
    "順": (ORDER, cut("check", "{**r, 'items': [*r['items'], {'code': 'DL2', 'where': 'x', 'msg': 'x', 'kind': ERROR}]}"), "K01 K02 K04"),
    "赤": (REDS, cut("check_part", "[*r, _row('x', 'x', UNSURE, 'x')]"), "K01 K11 K12"),
    "書く場所": (GUARD, "\nGuards.may = lambda self, *a: False\n", "K10 K81 K82"),
    "シナリオ": ("tools/contract_tests.py", "\n\ndef run(root):\n    return [('x', 'x')]\n", "K91"),
}
# 案件で回す件が見ない符号と、ほかで見る所。符号が増えたら、件を足すか、ここに理由を書く
ELSEWHERE = {
    "S1": "作り直し忘れ。言語によらないので、汎用版の試験（K73）", "S2": "定義の欄の誤り。同上（K71・K73）", "S5": "分類の重なり。同上（K73）", "S7": "リンク・大文字と小文字。同上（K69）",
    "R0": "走らせられない。通ったとも止まったとも言わない印なので、件の期待にしない（出れば「違う」になる）",
    "DL6": "題の形。言語によらないので、汎用版の試験", "DL7": "知らせるだけで止めない", "DL10": "同上",
}


# 案件の道具で写しを 1 つ作り、壊し方 1 つごとに枝分かれして、件を走らせる（写しを作り直す時間を省く。壊した中身は、枝と一緒に消える）
BENCH = """
import json, os, pathlib, sys, tempfile
sys.path.insert(0, "tools")
from stacks import conform, guards
root = pathlib.Path.cwd()
with tempfile.TemporaryDirectory() as tmp:
    box = conform.Box(root, pathlib.Path(tmp).resolve() / "case", guards.load(root), "api", ["batch"])
    print("ready", flush=True)
    for line in sys.stdin:
        name, text, cases = json.loads(line)
        if not os.fork():
            code = 1
            try:
                if name:
                    exec(compile(text, name, "exec"), sys.modules[name].__dict__)
                print(json.dumps({no: conform.judge(box, conform.CASES[no])[:2] for no in cases}), flush=True)
                code = 0
            finally:
                os._exit(code)                          # 枝が、親の写しを片付けない
        if os.wait()[1]:
            print("{}", flush=True)
"""


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    """道具の写しを 1 つずつ壊す案件（元に戻して使い回す）と、件を走らせる口。"""
    root = project(tmp_path_factory.mktemp("bench") / "p", toy("api"), toy("batch"))
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY" and not k.startswith("GROWTHNOW_")}
    # 中間の物（pyc）は、同じ秒に同じ大きさで書き換えると古いまま使われる
    with subprocess.Popen([sys.executable, "-c", BENCH], cwd=root, env={**env, "PYTHONDONTWRITEBYTECODE": "1"}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        assert p.stdout.readline() == "ready\n"

        def ask(name: str, text: str, cases: list[str]) -> dict[str, list]:
            p.stdin.write(json.dumps([name, text, cases]) + "\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline())
        yield root, ask
        p.stdin.close()


@pytest.mark.parametrize("name", [*OFFS, *(f"何でも止める {x}" for x in OVER if x != "静的")])
def test_守りを1つ外すか_何でも止めると_決めた件が違うになる(bench, name):
    root, ask = bench
    rel, text, cases = OFFS.get(name) or OVER[name.split()[-1]]
    at, hook = root / rel, rel.startswith(".claude/")
    was = at.read_text(encoding="utf-8")
    now = broken(was, text)
    at.write_text(now, encoding="utf-8")                       # hooks と試験の処理は、ファイルから読む
    try:
        got = ask("" if hook else rel.removeprefix("tools/").removesuffix(".py").replace("/", "."), "" if hook else text, cases.split())
    finally:
        at.write_text(was, encoding="utf-8")
    assert {k: v[0] for k, v in got.items()} == dict.fromkeys(cases.split(), "違う"), got


def test_壊していない道具では_同じ件がどれも期待どおり(bench):
    """上の試しが「違う」と言うのは、壊したからである事（結果・確定・順・静的から 1 件ずつ。残りは、全部の件の試験が見る）。"""
    cases = ["K13", "K21", "K41", "K51", "K61", "K85", "K86"]
    got = bench[1]("", "", cases)
    assert {k: v[0] for k, v in got.items()} == dict.fromkeys(cases, "期待どおり"), got


def broken(was: str, text) -> str:
    end = '\n\nif __name__ == "__main__":'
    now = was.replace(*text) if isinstance(text, tuple) else was.replace(end, text + end) if end in was else was + text
    assert now != was
    return now


@pytest.mark.parametrize("name,cases,state,says", [("静的", "K01", "未確認", "土台に指摘"), ("順", "K04", "使えない", "違う")])
def test_命令から打っても_何でも止める守りに気づいて_落ちる(tmp_path, name, cases, state, says):
    root = project(tmp_path / "p", toy("api"))
    at = root / OVER[name][0]
    at.write_text(broken(at.read_text(encoding="utf-8"), OVER[name][1]), encoding="utf-8")
    code, res, said = run(root, "api", "--only", cases)
    assert code == 1 and res["parts"]["api"]["state"] == state and says in said, said


def test_守りの符号は_外して確かめた物か_ほかで見る理由のある物のどちらか():
    from stacks import conform, rows, stack
    codes = {*stack.CODES, *re.findall(r"\b(R\d)\b", (ROOT / RESULTS).read_text(encoding="utf-8")), *re.findall(r"\b(DL\d+)\b", (ROOT / ORDER).read_text(encoding="utf-8")),
             rows.BROKEN, rows.UNSURE, rows.GREEN}
    assert len(codes) >= 24 and codes - set(OFFS) == set(ELSEWHERE) and not set(OFFS) & set(ELSEWHERE) and all(ELSEWHERE.values())
    used = set(re.findall(r'(?:need|some)=\{([^}]*)\}', pathlib.Path(conform.__file__).read_text(encoding="utf-8")))
    said = {x for row in used for x in re.findall(r'"([^"]+)"', row)}
    assert said - set(OFFS) == {"確かめていない"}                                       # 件が待つ符号は、どれも外す試しがある（確かめていない は、K13 で「赤と言わない」の 1 つ）


# ---------------------------------------------------------------- 働いていない例・入口
API = "script/gn/api"
SPEC, CODE = "apps/api/{{name}}/{{name}}_spec.yy", "apps/api/{{name}}/{{name}}.yy"
WIDE = {"docs/02-design/00-architecture/build-definition.json": (MARK, "無い名前")}                                # 書き間違いの時に出る文を、未実装の印にした定義
EMPTY = {SPEC: "# {{ut1}} {{ut2}} {{name}}\n"}


def worse(kind: str = "", example: dict | None = None, files: dict | None = None, edits: dict | None = None) -> str:
    """写しの中の例か入口を替えて、土台にし直す文。例が None なら、その例を無くす。"""
    lines = ["box.git('checkout', '-q', '-f', '-B', 'worse', box.base)", "box.git('clean', '-fdq')"]
    lines += [] if not kind else [f"box.examples['api'].files[{kind!r}] = {example!r}" if example is not None else f"box.examples['api'].files.pop({kind!r}, None)"]
    lines += [f"(box.root / {p!r}).write_text({t!r})" for p, t in (files or {}).items()]
    for p, (a, b) in (edits or {}).items():
        lines += [f"at = box.root / {p!r}", f"assert {a!r} in at.read_text()", f"at.write_text(at.read_text().replace({a!r}, {b!r}))"]
    return "\n".join([*lines, "box.commit('worse')", "box.base = box.head()"])


def example(kind: str) -> dict[str, str]:
    at = f"{API}/conform/{kind}/"
    return {k.removeprefix(at): v for k, v in toy("api")[1].items() if k.startswith(at)}


# 1〜6 桁が番号の欄で、翻訳の道具が読まない言語。例は 8 桁目から書く
COLUMNS = "\n".join([*(worse(k, {CODE: "".join(f"{' ' * 7}{x}\n" for x in example(k)[CODE].splitlines())}) for k in ("skeleton", "impl", "lint")),
                     worse(files={f"{API}/build": "#!/bin/sh\n! find apps/api -name '*.yy' ! -name '*_spec.yy' -exec cut -c7- {} + | grep -vnE '^ ?(fn |#|serve |once$|$)'\n"},
                           edits={f"{API}/test": ("p.read_text()", "re.sub('(?m)^ {7}', '', p.read_text())")})])
# 組み立てた物が無ければ落ち、あれば何も見ずに通る点検
AFTER = worse(files={f"{API}/build": "#!/bin/sh\nmkdir -p .claude/state/b\nfor p in $(find apps/api -name '*.yy'); do touch .claude/state/b/$(basename $p); done\n",
                     f"{API}/lint": "#!/bin/sh\nfor p in $(find apps/api -name '*.yy'); do [ -f .claude/state/b/$(basename $p) ] || exit 1; done\n"})
WEAK = {
    "行の頭の桁を読まない言語": (COLUMNS, {"K01": "期待どおり", "K13": "期待どおり", "K85": "期待どおり", "K86": "期待どおり"}),
    "組み立ての後だけ通り、違反を見ない点検": (AFTER, {"K01": "期待どおり", "K86": "違う"}),
    "組み立てで止まる点検の例": (worse("lint", {CODE: "# TODO 後で直す\n!! {{name}}\n"}), {"K86": "未確認"}),
    "空の書き間違いの例": (worse("typo", EMPTY), {"K13": "違う"}),
    "飛ばす試験の写しを書き間違いの例にする": (worse("typo", example("skip")), {"K13": "違う"}),
    "正しい試験の写しを書き間違いの例にする": (worse("typo", example("test")), {"K13": "違う"}),
    "印が広すぎる定義と空の書き間違いの例": (worse("typo", EMPTY, edits=WIDE), {"K13": "違う"}),
    "印が広すぎる定義と番号を読めない書き間違いの例": (worse("typo", {SPEC: '# UT-{{ut1}} UT-{{ut2}}\n"x {{nonce}}" {{name}}x 1 2\n'}, edits=WIDE), {"K13": "違う"}),
    "道具の無い試験の入口": (worse(files={f"{API}/test": "#!/bin/sh\nno-such-tool\n"}), {"K01": "違う", "K13": "違う"}),
    "いつも 0 で終わる組み立て": (worse(files={f"{API}/build": "#!/bin/sh\necho BUILD FAILED\nexit 0\n"}), {"K01": "期待どおり", "K85": "違う"}),
    "道具の無い組み立て": (worse(files={f"{API}/build": "#!/bin/sh\nno-such-tool\n"}), {"K01": "違う", "K85": "違う"}),
    "いつも 0 で終わる点検": (worse(files={f"{API}/lint": OK}), {"K01": "期待どおり", "K86": "違う"}),
    "道具の無い点検": (worse(files={f"{API}/lint": "#!/bin/sh\nno-such-tool\n"}), {"K01": "違う", "K86": "違う"}),
    "正しい実装でも落ちる点検": (worse(files={f"{API}/lint": "#!/bin/sh\nexit 1\n"}), {"K01": "違う"}),
    "違反の無い点検の例": (worse("lint", example("impl")), {"K86": "違う"}),
    "点検の例が無い": (worse("lint"), {"K86": "未確認"}),
}


@pytest.mark.parametrize("name", WEAK)
def test_例か入口が働いていなければ_期待どおりと言わない(bench, name):
    """悪い変更の件は、正しい形では起きず、壊した時だけ起きる事を見る。例が空でも、どの定義でも出る結果では、止めた事にならない。"""
    text, want = WEAK[name]
    got = bench[1]("__main__", text, list(want))
    assert {k: v[0] for k, v in got.items()} == want, got
    assert want.get("K86") != "未確認" or f"{API}/conform/lint/" in got["K86"][1], got                          # 足りない例の名前を出す
    assert name != "いつも 0 で終わる組み立て" or "構文を見る命令" in got["K85"][1], got                            # 直し方を出す


MANY = {f"GN_MANY_{i}": "" for i in range(200)}


@pytest.mark.parametrize("entry", ["build", "lint"])
def test_入口が落ちた理由は_渡さなかった環境変数の名前に埋もれない(bench, entry):
    text = f"import os\nos.environ.update({MANY!r})\n" + worse(files={f"{API}/{entry}": "#!/bin/sh\necho a.yy の 3 行目が読めない\nexit 1\n"})
    got = bench[1]("__main__", text, ["K01"])
    assert got["K01"][0] == "違う" and "3 行目が読めない" in got["K01"][1], got


def test_用意が落ちた理由も_環境変数の名前に埋もれない(bench):
    root = bench[0]
    at = root / API / "setup"
    was = at.read_text(encoding="utf-8")
    at.write_text("#!/bin/sh\necho 取り寄せる元につながらない\nexit 3\n", encoding="utf-8")
    try:
        code, res, said = run(root, "api", "--only", "K01", **MANY)
    finally:
        at.write_text(was, encoding="utf-8")
    assert code == 1 and "取り寄せる元につながらない" in res["parts"]["api"]["why"], said


# ---------------------------------------------------------------- 件の一覧・時間の上限・途中経過（件は作り物で、すぐ終わる）
@pytest.fixture
def quick(monkeypatch, tmp_path):
    """件の中身を、すぐ通る物に替えた試し。change は件の一覧の文を変える。take は 1 件にかかる秒。"""
    sys.path.insert(0, str(ROOT / "tools"))
    from stacks import conform

    class Box:
        ready: list = []

        def __init__(self, *a):
            pass

        def fresh(self):
            pass

    def good(b):
        yield conform.Step("x", [])

    def go(change=lambda text: text, limit: float = 1500, take: float = 0, close=lambda self: None) -> dict:
        now = [0.0]

        def clock() -> float:
            now[0] += take / 2
            return now[0]
        here = tmp_path / "stacks"
        here.mkdir()
        was = (ROOT / "tools/stacks/conform-cases.yaml").read_text(encoding="utf-8")
        (here / "conform-cases.yaml").write_text(change(was), encoding="utf-8")
        monkeypatch.setattr(conform.D, "HERE", here)
        monkeypatch.setattr(conform, "time", types.SimpleNamespace(monotonic=clock))
        monkeypatch.setattr(conform, "Box", type("Box", (Box,), {"close": close}))
        monkeypatch.setattr(conform, "CASES", dict.fromkeys(conform.CASES, good))
        part = types.SimpleNamespace(parts={"api": types.SimpleNamespace(data={"stack": ["TS-01"]})})
        res = conform.trial(ROOT, part, "api", [], [], limit)
        return {**res, "rows": conform.rows_of({"api": res}), "said": conform.to_markdown("api", res)}
    return go


def less(*gone: str):
    return lambda text: "".join(x for x in text.splitlines(True) if not any(f"id: {k}," in x for k in gone))


@pytest.mark.parametrize("change,lost", [
    (less("K21", "K22", "K23"), {"K21", "K22", "K23"}), (less("K19"), {"K19"}), (lambda t: t.replace("id: K21, title: 落ちる試験, where: 案件", "id: K21, title: 落ちる試験, where: 汎用版"), {"K21"}),
    (lambda t: t + "  - {id: K999, title: 新しい件, where: 案件, tags: [重い違反], do: [x], want: 止める, by: [赤]}\n", {"K999"})], ids=["3 件を消す", "見ない件を消す", "汎用版の件にする", "道具の知らない件"])
def test_件の一覧が道具と合わなければ_使えると言わない(quick, change, lost):
    """同期は、案件が変えたファイルを前の版のまま残す。一覧だけが前の版だと、新しい件が黙って走らない。"""
    res = quick(change)
    assert of({r["id"]: r["state"] for r in res["cases"]}, "未確認") == lost and res["state"] == "未確認" and res["rows"] == {}, res["said"]
    assert all("conform-cases.yaml" in r["why"] for r in res["cases"] if r["id"] in lost)


def test_件の一覧で_見ないに変えた件も走らせる(quick):
    res = quick(lambda t: t.replace("want: 止める, by: [結果]}", "want: 見ない, why: x}"))
    got = {r["id"]: r["state"] for r in res["cases"]}
    assert of(got, "見ない") == UNSEEN and of(got, "期待どおり") == set(HERE) - UNSEEN and res["state"] == "使える"


def test_時間切れは_どの件で_何秒で_どこを延ばすかを言う(quick):
    res = quick(limit=50, take=10)
    first = next(r for r in res["cases"] if r["state"] == "未確認")
    done = [r["id"] for r in res["cases"] if r["state"] == "期待どおり"]
    assert res["state"] == "未確認" and done
    for says in (f"{first['id']} の前", "50 秒", "CONFORM_MINUTES", "--limit", done[0]):
        assert says in res["said"], res["said"]


def test_1件終わるたびに_1行出す(quick, capsys):
    """job が途中で切られても、どこまで進んだかが残る。"""
    quick(take=4)
    lines = capsys.readouterr().out.splitlines()
    assert [x for x in lines if x.startswith("K01 ") and "期待どおり" in x and "秒" in x]
    assert {x.split()[0] for x in lines} == set(HERE) - UNSEEN


# ---------------------------------------------------------------- 止める合図
def test_片付けの途中で止められても_片付けをやり直してから終わる(quick):
    """DB を消している間に合図が来ると、消しかけで終わり、次の回も片付けない。"""
    from stacks import conform
    closed = []

    def close(self):
        closed.append(len(closed))
        if len(closed) == 1:
            raise conform.Stopped(signal.SIGTERM)
    with pytest.raises(conform.Stopped):
        quick(close=close)
    assert len(closed) == 2


def gone(number: int) -> bool:
    """この試験が起こした入口が、もう居ないか。居れば止める。"""
    for _ in range(20):
        try:
            os.kill(number, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    os.kill(number, signal.SIGKILL)
    return False


def test_道具の時間切れで_中の入口も残さない(bench, tmp_path):
    """用意の入口は、そろえる道具の中で、別の組で動く。道具だけを止め切ると、入口を止める者がいない。"""
    sys.path.insert(0, str(ROOT / "tools"))
    from stacks import guards, results
    root, mark = bench[0], tmp_path / "pid"
    at = root / API / "setup"
    was = at.read_text(encoding="utf-8")
    at.write_text(f"#!/bin/sh\necho $$ > '{mark}'\nexec sleep 60\n", encoding="utf-8")
    try:
        code, tail = results.environment_run(root, guards.load(root).parts["api"], "prepare", 3, TMPDIR=str(tmp_path))
    finally:
        at.write_text(was, encoding="utf-8")
    assert code is None and gone(int(mark.read_text())) and not list(tmp_path.glob("gn-*")), tail


@pytest.mark.parametrize("entry", ["test", "setup"])
@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_止める合図で_写しも起こした物も残さない(bench, tmp_path, name, entry):
    """CI の時間切れと、端末を閉じた時。用意の間は、道具の取り寄せで一番長い。"""
    root, number = bench[0], getattr(signal, name)
    at, mark, there = root / API / entry, tmp_path / "pid", tmp_path / "tmp"
    was = at.read_text(encoding="utf-8")
    there.mkdir()
    at.write_text(f"#!/bin/sh\necho $$ > '{mark}'\nexec sleep 60\n", encoding="utf-8")
    try:
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY" and not k.startswith("GROWTHNOW_")}
        with subprocess.Popen([sys.executable, str(root / "tools/stacks/conform.py"), "run", "api", "--only", "K01"], env={**env, "TMPDIR": str(there)}, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, start_new_session=True) as p:
            until = time.monotonic() + 30
            while not (mark.is_file() and mark.read_text()) and time.monotonic() < until:
                time.sleep(0.05)
            started = int(mark.read_text())
            assert list(there.glob("gn-conform-*"))
            p.send_signal(number)
            said = p.communicate(timeout=30)[0]
    finally:
        at.write_text(was, encoding="utf-8")
    assert p.returncode == 128 + number and gone(started) and not list(there.glob("gn-*")), said
    assert "Traceback" not in said and "止め" in said, said
