"""成果物の種類ごとの決まり（.claude/skills/customer-docs/references/deliverable-types.md。backlog 598）が、目録と検査からずれないこと。

- 目録（docs/documents.yaml）の文書は、どれも種類の行を 1 つ以上持つ。文書を足す・番号を変えると、行を足すまで落ちる
- 「止める検査」の番号は道具が実際に出す番号、試験の名前は実在する試験。検査を消す・番号を変えると落ちる
- 作る担当・レビューの担当の指示から、文書の番号で要る行だけを引ける（全文を読ませない）
"""
import json
import pathlib
import re
import shlex
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
REL = ".claude/skills/customer-docs/references/deliverable-types.md"
PAGE = ROOT / REL
ALL = "全種類"     # どの文書にも当てる行の印
DOC = re.compile(r"DOC-[A-Z]\d{2}(?:-[A-Z]+)?")
CODE = re.compile(r"(?:VC\.)?[A-Z]{1,3}\d{1,2}(?:\.[^\s・|]+)?")
TEST = re.compile(r"(test_\w+\.py)::(test_\w+)")
# 配る決まりの一覧。行を消す・名前を変えるときは、ここも一緒に直す（同じ文書がほかの行にもあると、消えたことが目録との照合では分からない）
THOUGHTS = [f"考え方 {n}" for n in range(1, 14)]
TYPES = ["ER 図・テーブル定義書", "状態遷移図", "体制図", "業務フロー", "全体を見せる図", "関連図・構成図", "画面・機能の一覧", "設計書・仕様書・手順書の文",
         "根拠・対応の表", "見積・金額", "WBS・線表", "一覧・台帳・レビューの記録", "アプリの画面", "説明の文書", "計画書・方針書", "スライド", "Excel", "画面で読む頁"]
COMMAND = re.compile(r"grep -e [^`\n]*deliverable-types\.md")
PART_ONLY = re.compile(r"\*\*最初に読むもの\*\*.*schemas\.md`(?: の「|（ある文書の分だけ）)")     # 原本の形の一部の節だけを読む担当（始めの 1 行に当たらない）
SCHEMAS = re.compile(r"\.claude/skills/[a-z-]+/references/schemas\.md")


def rows() -> list[list[str]]:
    """2 つの表の行: [番号か種類, 当てる文書, 当てること, 止める検査, 人か担当が見ること]。見出しと区切りの行は除く。"""
    out = []
    for ln in PAGE.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if ln.startswith("| ") and (ALL in cells[1] or DOC.search(cells[1])) and cells[0] not in ("番号", "種類"):
            assert len(cells) == 5 and all(cells), ln[:80]
            out.append(cells)
    return out


def catalogue() -> list[dict]:
    """いま作る文書（廃止した文書と、公的な様式のままの補足資料は除く）。"""
    docs = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"]
    return [d for d in docs if d.get("status") != "廃止" and not d.get("supplement")]


def known_codes() -> set[str]:
    """道具が出す検査の番号。見た目の検査（visual_check）の番号は、spec_check の同じ番号と分けて VC. を付ける。"""
    known = set(yaml.safe_load((ROOT / "templates/standards/check-levels.yaml").read_text(encoding="utf-8"))["levels"])
    emit = re.compile(r"""(?:\.(?:err|warn|fatal)\(|["'](?:error|warn)["'],)\s*["']([A-Z]{1,3}\d{1,2}(?:\.[^"'\s]+)?)["']""")
    for f in sorted((ROOT / "tools").glob("*.py")):
        head = "VC." if f.name == "visual_check.py" else ""
        known |= {head + c for c in emit.findall(f.read_text(encoding="utf-8"))}
    return known


@pytest.mark.listing
def test_目録の文書はどれも種類の行を持ち_行の文書は目録にある():
    listed = {d for r in rows() for d in DOC.findall(r[1])}
    now = {d["id"] for d in catalogue()}
    assert sorted(now - listed) == [], "種類の行に無い文書（deliverable-types.md の当たる行に番号を足す）"
    assert sorted(listed - now) == [], "目録に無い文書を指している"
    general = " ".join(r[1] for r in rows() if ALL in r[1])
    formats = {f for d in catalogue() for f in d["formats"]}
    assert formats and all(f in general for f in formats), formats


@pytest.mark.listing
def test_止める検査の番号と試験は実在する():
    defined = {f.name: set(re.findall(r"^def (test_\w+)", f.read_text(encoding="utf-8"), re.M))
               for f in (ROOT / "tests/tools").glob("test_*.py")}
    known, bad, seen = known_codes(), [], 0
    for r in rows():
        if r[3] == "なし":
            continue
        for item in r[3].split("・"):
            t = TEST.fullmatch(item)
            ok = t[2] in defined.get(t[1], ()) if t else bool(CODE.fullmatch(item)) and item in known
            seen += 1
            if not ok:
                bad.append(f"{r[0]}: {item}")
    assert bad == [] and seen > 30


@pytest.mark.listing
def test_考え方と種類の行は_1_つも消えない():
    assert [r[0] for r in rows()] == THOUGHTS + TYPES


def pulled(text: str, doc: str) -> list[str]:
    """指示に書いてある引くコマンドを、文書の番号を入れてそのまま打ち、返った行の先頭の欄を返す。"""
    found = COMMAND.findall(text)
    assert len(found) == 1, found
    cmd = re.sub(r"\{文書の番号\}|DOC-[A-Z]\d{2}", doc, found[0])
    assert doc in cmd, cmd
    r = subprocess.run(shlex.split(cmd), cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, f"{cmd}: {r.stderr}"
    return [ln.strip("| ").split(" | ")[0] for ln in r.stdout.splitlines()]


@pytest.mark.listing
def test_指示に書いた引くコマンドを打つと_考え方の全部とその文書の行が返る():
    places = sorted(p for p in (ROOT / ".claude").rglob("*.md") if COMMAND.search(p.read_text(encoding="utf-8")))
    assert len(places) >= 7, places
    for p in places:
        for doc in ("DOC-D26", "DOC-R01", "DOC-R05", "DOC-T01", "DOC-P03"):
            want = [r[0] for r in rows() if ALL in r[1] or doc in DOC.findall(r[1])]
            assert pulled(p.read_text(encoding="utf-8"), doc) == want and set(THOUGHTS) < set(want), p.name


def test_番号で引くと要る行だけが返る():
    lines = PAGE.read_text(encoding="utf-8").splitlines()
    table = [ln for ln in lines if ln.startswith("| ")]
    total = len(PAGE.read_text(encoding="utf-8"))
    for d in catalogue():
        hit = [ln for ln in lines if ALL in ln or d["id"] in ln]
        own = [ln for ln in hit if ALL not in ln]
        assert own and set(hit) < set(table), d["id"]        # 説明の文は当たらず、表の行だけが返る
        assert sum(map(len, hit)) < total * 0.7, d["id"]


@pytest.mark.listing
def test_作る担当とレビューの担当と統括の指示から読める():
    harness = (ROOT / ".claude/HARNESS.md").read_text(encoding="utf-8")
    assert sum("deliverable-types.md" in ln for ln in harness.splitlines()) == 1
    assert "](references/deliverable-types.md)" in (ROOT / ".claude/skills/customer-docs/SKILL.md").read_text(encoding="utf-8")
    policy = json.loads((ROOT / ".claude/hooks/policy.json").read_text(encoding="utf-8"))["agents"]
    area = ("docs/01-requirements/", "docs/02-design/", "deliverables/")
    writers = {a for a, paths in policy.items() if any(p.startswith(area) for p in paths)}
    defs = {a: (ROOT / f".claude/agents/{a}.md").read_text(encoding="utf-8") for a in policy}
    # 図解とレビューの担当と、原本の形の一部の節だけを読む担当は、自分の定義に引くコマンドを持つ
    direct = {"doc-visualizer", "req-reviewer", "design-reviewer"} | {a for a in writers if PART_ONLY.search(defs[a])}
    assert len(writers) > 15 and {"test-planner", "migration-planner", "legacy-analyst"} <= direct
    for a in sorted(writers | direct):
        via = [s for s in SCHEMAS.findall(defs[a]) if COMMAND.search("\n".join((ROOT / s).read_text(encoding="utf-8").splitlines()[:12]))]
        assert COMMAND.search(defs[a]) or (a not in direct and via), a


def test_公開してよい書き方():
    text = PAGE.read_text(encoding="utf-8")
    assert not re.search(r"オーナー|FB-\d|指摘 ?\d|20\d\d-\d\d-\d\d", text)
    assert not any(w in text for w in ("/" + "home/", "/" + "tmp/"))   # 手元のパス（この行が公開の grep に掛からない形）
