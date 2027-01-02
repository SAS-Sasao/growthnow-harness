"""ID の形（tools/id_shapes.py）が原本で使う ID と合うこと、形の定義が 1 か所であること、形の違う参照が黙って通らないことを確かめる。

形に当たらない参照は検査されずに黙って通る。画面の ID（SC-NN）を 3 桁と書いていたため、無い画面を指してもエラーにならず、
問合せの blocks の画面も読まれなかった。
"""
import ast
import bisect
import functools
import itertools
import pathlib
import re

import id_shapes
import inquiries
import pytest
import spec_check
import yaml

from test_spec_check import OK_REQ, R, codes, make

PAYLOAD = pathlib.Path(__file__).resolve().parents[2]
BLANK = PAYLOAD / "templates/blank/原本"

def inquiry(blocks: str) -> str:
    return f"items:\n  - {{id: INQ-001, stage: 要件, status: 下書き, blocks: [{blocks}]}}\n"


def y3(root) -> str:
    return " / ".join(i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "Y3")


def template_ids() -> list[str]:
    out = []
    for p in sorted(BLANK.rglob("*.yaml")):
        out += re.findall(r"(?:^|[{,])\s*-?\s*(?:x-)?id:\s*[\"']?([A-Z]{1,4}-\d+)\b", p.read_text(encoding="utf-8"), re.M)
    return out


def test_雛形の_ID_は_ID_RE_に当たる():
    ids = template_ids()
    assert len(ids) > 30, "雛形の ID を読めていない"
    missed = sorted({i for i in ids if i.split("-")[0] not in id_shapes.UNCHECKED_KINDS and not spec_check.ID_RE.fullmatch(i)})
    assert missed == []


@pytest.mark.parametrize("ref", ["SC-99", "SC-099", "FN-999", "FN-01", "UT-1000", "BT-100", "TL-999"])
def test_無い_ID_を指すと桁が違っても_Y3(tmp_path, ref):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry(ref)
    assert ref in y3(make(tmp_path, files))


def test_問合せの候補の番号は画面と読まない(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry("C-SC-01")
    assert y3(make(tmp_path, files)) == ""


def test_要件の想定の画面を指しても_Y3_にしない(tmp_path):
    files = dict(OK_REQ)
    files[R("functional-requirements.yaml")] = OK_REQ[R("functional-requirements.yaml")].rstrip() + """
        screens:
          - {id: SC-01, name: 受注登録, functions: [FN-001], status: 想定}
    """
    files[R("inquiries.yaml")] = inquiry("SC-01")
    assert y3(make(tmp_path, files)) == ""


def test_画面の問合せの対応が両方向なら_B1_も_link_も出さない(tmp_path, capsys):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry("SC-30")
    files[R("screens.yaml", "docs/02-design")] = "items:\n  - {id: SC-30, name: 受注一覧, fn: [FN-001], inquiry: INQ-001}\n"
    root = make(tmp_path, files)
    assert "B1" not in codes(root, level="info")
    inquiries.link(root, True)
    assert "link（dry-run）: 0 件" in capsys.readouterr().out


def test_画面の問合せの対応が片方向なら_B1(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry("SC-30")
    files[R("screens.yaml", "docs/02-design")] = "items:\n  - {id: SC-30, name: 受注一覧, fn: [FN-001]}\n"
    assert "B1" in codes(make(tmp_path, files), level="info")


def test_桁あふれの問合せの番号でも対応の片方向を見る(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-1000, stage: 要件, status: 下書き, blocks: [FN-001]}\n"
    assert "B1" in codes(make(tmp_path, files), level="info")


def test_追跡表の行は_現行に無い新規の行も指せる(tmp_path):
    files = dict(OK_REQ)
    files[R("traceability.yaml")] = "items:\n  - {id: TL-001, business: main, function: 受注, class: 踏襲}\nnew:\n  - {id: TL-101}\n"
    files[R("inquiries.yaml")] = inquiry("TL-001, TL-101")
    assert y3(make(tmp_path, files)) == ""


# ---------------------------------------------------------------- ID の形の定義は 1 か所（tools/id_shapes.py）
# 書き方（字面）ではなく働きで見る。ソースの正規表現の定数を全部集め、ID の見本に当てる。当たれば自前の ID の形
_KINDS = sorted({i.split("-")[0] for i in template_ids()} | set(id_shapes.KINDS) | {"IB", "HF", "SS", "ZZ"})
_IDS = [f"{k}-{n}" for k in _KINDS for n in ("1", "01", "001", "0001")] + ["C-SC-01"]   # 最後は採番前の問合せの候補
_NOT_IDS = ("word", "ABC", "ab-cd", "word 12", "受注")    # ここにも当たる形（.+ ・ [\w-]+ ・末尾の数字 など）は ID の形ではない
_AROUND = ("{}", "@{}", "（{}）", " {} ")                # 前後に決まった字が要る形（タグ・かっこ書き）
# 前後の字ごとに、(ID の見本, ID でない語) を (当てる文, 始まり, 終わり) で持つ。正規表現は数千あるので、文を作り直さない
_SAMPLES = [[[(a.format(w), a.index("{}"), a.index("{}") + len(w)) for w in words] for words in (_IDS, _NOT_IDS)] for a in _AROUND]
_LOOKS_REGEX = re.compile(r"\\[dwsbDWSB]|\[[^\]]+\]|\(\?|^\^|\$$")
_JS_LITERAL = re.compile(r"(?<![\w<])/((?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[ ])+)/[gimsuy]*(?=[\s.,;)\]]|$)")   # JS の /…/


def _walk(tree) -> tuple[list, set[int]]:
    """(全部の節（ast.walk と同じ順）, 中で id_shapes を使う節の id)。道具の節は 170 万あるので、たどるのは 1 回だけにする。"""
    nodes, begins, users = [tree], [], []
    for n in nodes:   # たどりながら後ろへ足す。n の子は nodes[begins[n の番目] : 次の始まり]
        begins.append(len(nodes))
        for field in n._fields:
            v = getattr(n, field, None)
            if isinstance(v, ast.AST):
                nodes.append(v)
            elif isinstance(v, list):
                nodes += [x for x in v if isinstance(x, ast.AST)]
        if isinstance(n, ast.Name) and n.id == "id_shapes":
            users.append(len(begins) - 1)
    shaped: set[int] = set()
    for i in users:   # 親は、始まりが i 以下の最後の節
        while id(nodes[i]) not in shaped:
            shaped.add(id(nodes[i]))
            i = bisect.bisect_right(begins, i) - 1 if i else 0
    return nodes, shaped


def _parts(node, names: dict[str, str], shaped: set[int]) -> list:
    """文字列の式を、定数の部分（str）と実行時に決まる部分（None）に分ける。id_shapes から読む部分は空にする。"""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else [None]
    if isinstance(node, ast.JoinedStr):
        return [x for v in node.values for x in _parts(v.value if isinstance(v, ast.FormattedValue) else v, names, shaped)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _parts(node.left, names, shaped) + _parts(node.right, names, shaped)
    if isinstance(node, ast.Name) and node.id in names:
        return [names[node.id]]
    return [""] if id(node) in shaped else [None]


def regex_constants(source: str) -> list[str]:
    """ソースの中の正規表現の定数（組み立てる式は 1 本にし、JS の /…/ は取り出す）。説明の文字列は除く。
    % の書式・str.format・join で組んだものは拾わない。"""
    tree = ast.parse(source)
    nodes, shaped = _walk(tree)
    skip = {id(n.body[0].value) for n in nodes
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}
    names = {n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
             and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}
    out = []
    for node in nodes:   # 外側の式を先にたどるので、組み立てた式の部品は 2 度見ない
        if id(node) in skip or not isinstance(node, (ast.Constant, ast.JoinedStr, ast.BinOp)):
            continue
        parts = _parts(node, names, shaped)
        fixed = "".join(x for x in parts if x)
        if not fixed:
            continue
        skip |= {id(n) for n in ast.walk(node)}
        if not _LOOKS_REGEX.search(fixed):
            continue
        fills = ("[A-Z]{1,4}", r"\d+") if None in parts else ("",)   # 実行時の部分は接頭か番号とみなす
        out += ["".join(fill if x is None else x for x in parts) for fill in fills]
        if "\n" in fixed:
            out += _JS_LITERAL.findall(fixed)
    return out


@functools.cache
def reads_id(pattern: str) -> bool:
    """見本の ID を丸ごと読み、ID でない語は同じ所で読まない。"""
    for flags in (0, re.I):
        try:
            rx = re.compile(pattern, flags)
        except (re.error, OverflowError):
            return False

        def covers(sample: tuple[str, int, int]) -> bool:
            text, start, end = sample
            return rx.search(text) is not None and any(m.start() <= start and m.end() >= end for m in rx.finditer(text))

        for ids, words in _SAMPLES:
            if any(map(covers, ids)) and not any(map(covers, words)):
                return True
    return False


def homemade_in(source: str) -> list[str]:
    return sorted({p for p in regex_constants(source) if reads_id(p)})


@pytest.mark.parametrize("code", [
    r"X = re.compile(r'\bSH-\d{2,3}\b')", r"X = re.compile(r'^(BT|IF)-\d+')", r"X = re.compile(r'\bINQ-(\d{3})\b')",
    r"X = re.compile(r'@([A-Z]{2,3}-\d{2,3})\b')", r"X = re.compile(r'[（(]?[A-Z]{1,4}-\d{2,4}[）)]?')",
    r"X = re.compile(r'^SS-\d{2}$')", r"X = re.compile(r'^(?:[A-Z]{1,6}(?:-[A-Z0-9]{1,8})+|\d+(?:\.\d+)*)$')",
    r"X = re.compile(r'^([A-Z]{1,6}(?:-[A-Z]{1,4})?)-\d+$')", r"X = re.compile(r'[A-Z]+[-]\d+')",
    r"X = re.compile(r'[B-Z][A-Z]?-?[0-9][0-9]')", r"X = re.compile('(?:' + '|'.join(k) + r')-\d+')",
    r"X = re.compile(rf'\b{prefix}-\d+\b')", 'JS = "const a = 1;\\nconst R = /\\\\b[A-Z]{1,4}-\\\\d+/g;\\n"',
])
def test_自前の形の見つけ方は書き方によらず拾う(code):
    assert homemade_in(f"import re\n{code}\n")


@pytest.mark.parametrize("code", [
    r"X = re.compile(r'\d{4}-\d{2}-\d{2}')", r"X = re.compile(r'[\w.-]+')", r"X = re.compile(r'(\S+)')",
    r"X = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')", r"X = re.compile(r'\b[A-F](?:\.\d+)+')",
    """X = re.compile(rf'{id_shapes.of("SH", "AR")}$')""", r"X = f'IB-{n:04d}'", r"X = 'SC-01 の画面'",
])
def test_ID_でない形は拾わない(code):
    assert homemade_in(f"import re\n{code}\n") == []


NOT_ID: dict[tuple[str, str], str] = {}   # (ファイル, 正規表現): ID の形ではないと言える理由


@pytest.mark.listing
def test_ID_の形は_id_shapes_だけに書く():
    files = [p for base in ("tools", ".claude/hooks") for p in sorted((PAYLOAD / base).rglob("*.py")) if p.name != "id_shapes.py"]
    assert len(files) > 50
    found = {(p.relative_to(PAYLOAD).as_posix(), rx) for p in files for rx in homemade_in(p.read_text(encoding="utf-8"))}
    assert set(NOT_ID) <= found, "除外した正規表現が無くなった。NOT_ID から外す"
    assert sorted(found - set(NOT_ID)) == [], "ID の形は tools/id_shapes.py に足して、そこから読む"


# ---------------------------------------------------------------- 参照の種類 × 形の違い
ALL_KINDS = sorted(id_shapes.KINDS)
MALFORMED = {
    "接尾辞": lambda k: f"{k}-01a",
    "区切りなし": lambda k: f"{k}01",
    "全角の横棒": lambda k: f"{k}－01",
    "小文字": lambda k: f"{k.lower()}-01",
}


def messages(root, code: str) -> str:
    return "\n".join(i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == code)


@pytest.mark.parametrize("key", ["blocks", "fn"])   # blocks は地の文も入る項目、fn は ID だけの項目
def test_参照の種類ごとに形の違う書き方は黙って通らない(tmp_path, key):
    over = [f"{k}-99999" for k in id_shapes.CHECKED_KINDS]                        # 桁違い（形は ID。無いので Y3）
    bad = [f(k) for k in ALL_KINDS for f in MALFORMED.values()]              # 形の違う書き方（Y6）
    files = dict(OK_REQ)
    values = ", ".join(f'"{v}"' for v in over + bad)
    files[R("inquiries.yaml")] = f"items:\n  - {{id: INQ-001, stage: 要件, status: 下書き, {key}: [{values}]}}\n"
    root = make(tmp_path, files)
    items = spec_check.run(root, None, False).items
    y3, y6 = ("\n".join(i["msg"] for i in items if i["code"] == c) for c in ("Y3", "Y6"))
    assert [v for v in over if f"の {v} が" not in y3] == [] and [v for v in bad if f"「{v}」" not in y6] == []


def test_地の文と空の値は_Y6_にしない(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = ('items:\n  - {id: INQ-001, stage: 要件, status: 下書き, blocks: ["開発の環境を作る日（2027-09）", "EC2 を 2 台", '
                                  '"S3", "SC-01 の画面", "C-SC-01", ""], fn: [TBD, FN-001], to: ["取り消し", "2028-03"]}\n')
    assert "Y6" not in codes(make(tmp_path, files), level="warn")


def test_ID_だけの項目に名前を書くと_Y6(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = 'items:\n  - {id: INQ-001, stage: 要件, status: 下書き, fn: ["受注の登録"], screens: ["SC-01、SC02"]}\n'
    y6 = messages(make(tmp_path, files), "Y6")
    assert "受注の登録" in y6 and "SC02" in y6


DEFINITION = "docs/02-design/00-architecture/build-definition.yaml"


def test_作り方の定義の_無い理由の文は_参照として読まない(tmp_path):
    """理由はふつうの文で、番号が無くても、番号の話をしていてもよい。読むと、画面の無い部品のある案件で設計の凍結が通らない。"""
    from stacks import stack
    keys = sorted(stack.ABSENT)
    assert {"screens", "layers", "build"} <= set(keys)
    absent = {k: why for k, why in zip(keys, itertools.cycle(["画面が無い", "SC-99 は別の部品が持つ", "SC01 と同じ"]))}
    part = {"id": "api", "stack": ["TS-99"], "roots": ["apps/api"], "absent": absent}
    root = make(tmp_path, {**OK_REQ, DEFINITION: yaml.safe_dump({"schema": 1, "components": [part]}, allow_unicode=True)})
    found = [i for i in spec_check.run(root, None, False).items if i["code"] in ("Y3", "Y6") and "build-definition" in i["where"]]
    assert found == []


def test_作り方の定義でも_理由のほかの項目の書き損じは出る(tmp_path):
    root = make(tmp_path, {**OK_REQ, DEFINITION: "schema: 1\ncomponents:\n- {id: api, fn: [FN01], apis: [API-999], absent: {screens: 画面が無い}}\n"})
    found = {(i["code"], i["msg"].split(" ")[0]) for i in spec_check.run(root, None, False).items if "build-definition" in i["where"]}
    assert {("Y6", "fn"), ("Y3", "apis")} <= found and ("Y6", "screens") not in found


# ---------------------------------------------------------------- 種類の名前と、一覧が載っている文書（案件概要の「ID の読み方」と成果物一覧の凡例の元）
CATALOG = yaml.safe_load((PAYLOAD / "docs/documents.yaml").read_text(encoding="utf-8"))


@pytest.mark.listing
def test_ID_の種類は全部_名前と_一覧が載っている文書を持つ():
    """種類を足したら名前と文書も書く（書かないと、読み手が ID の意味を引けない）。"""
    assert [k for k in id_shapes.KINDS if not id_shapes.KIND_NAMES.get(k) or not id_shapes.KIND_DOCS.get(k)] == []
    assert sorted(set(id_shapes.KIND_NAMES) ^ set(id_shapes.KINDS)) == [] and sorted(set(id_shapes.KIND_DOCS) ^ set(id_shapes.KINDS)) == []
    live = {d["id"] for d in CATALOG["documents"] if d.get("status") != "廃止"}
    assert [(k, d) for k, ds in id_shapes.KIND_DOCS.items() for d in ds if d not in live] == []


def test_成果物一覧の凡例は_文書の中の_ID_の種類を_id_shapes_から出し_社内向けの文書の種類は出さない():
    import render
    import tailor
    items = dict(render.legend_items(CATALOG))["文書の中の ID の頭の文字"]
    got = dict(items)
    inner = {d["id"] for d in CATALOG["documents"] if tailor.internal(d)}
    want = [k for k in id_shapes.KINDS if not set(id_shapes.KIND_DOCS[k]) <= inner]
    assert sorted(got) == sorted(want) and "ES" not in got
    for k in want:
        assert got[k].startswith(id_shapes.KIND_NAMES[k]) and id_shapes.KIND_DOCS[k][0] in got[k], k
    assert not [v for v in got.values() for d in inner if d in v]


def test_文の中の参照を言い換える語は_種類の名前と同じ所から来る():
    import people
    # IN だけは短い言い方（「入力の IN-001」が「入力の受け取った資料と発言の整理の行」になるため）
    assert {k: w for k, w in people.REF_WORD.items() if w != id_shapes.KIND_NAMES[k]} == {"IN": "入力の整理"} and len(people.REF_WORD) == 8
