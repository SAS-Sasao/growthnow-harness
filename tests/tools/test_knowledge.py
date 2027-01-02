"""知見の索引を語で引く道具（tools/knowledge.py。backlog の番号は changelog に）。

偽の索引（JSON Lines）を手元のファイルと手元の HTTP の両方で渡し、引ける・絞れる・源が無いと止まる・
壊れた行を数える・許可の一覧に無い域を印す、を確かめる。本物の索引（外のリポジトリ）には触れない。
"""
from __future__ import annotations

import gzip
import http.server
import json
import pathlib
import threading

import pytest

import knowledge as K

ROWS = [
    {"date": "2026-12-20", "kind": "digest", "title": "EVM で進捗を見える化した話", "url": "https://zenn.dev/a/articles/evm",
     "source": "Zenn", "section": "技術スタック", "theme": "開発プラクティス・設計", "summary": "出来高で遅れを早く見つける", "days": 2},
    {"date": "2026-08-01", "kind": "digest", "title": "リスク管理表を毎週見直す", "url": "https://qiita.com/b/items/risk",
     "source": "Qiita", "section": "技術スタック", "theme": "開発プラクティス・設計", "summary": "リスクの識別と監視", "days": 1},
    {"date": "2026-09-10", "kind": "digest", "title": "移行リハーサルを 3 回した", "url": "https://example.com/blog/migration",
     "source": "はてブ", "section": "技術スタック", "theme": "データ基盤", "summary": "本番の手順と時間を測る", "days": 1},
    {"date": "2026-12-07", "kind": "erp", "title": "PJ 運営ガイド", "url": "https://example.org/erp/pj.html",
     "source": "ERP の文書", "section": "運営ガイド", "theme": "会議体 / リスクと課題", "summary": "定例と EVM の使い方", "days": 1},
]


def write_index(path: pathlib.Path, rows=ROWS, extra: str = "") -> pathlib.Path:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows) + extra, encoding="utf-8")
    return path


@pytest.fixture
def index(tmp_path):
    return write_index(tmp_path / "index.jsonl")


@pytest.fixture(autouse=True)
def no_env(monkeypatch):
    monkeypatch.delenv(K.ENV_SOURCES, raising=False)
    monkeypatch.delenv(K.ENV_ALLOWED, raising=False)
    monkeypatch.delenv("HARNESS_SCRATCH_DIR", raising=False)


def run(capsys, *argv):
    code = K.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_語をすべて含む行だけを返し_日付と題と_URL_を出す(index, capsys):
    code, out, err = run(capsys, "search", "EVM", "進捗", "--source", str(index))
    assert code == 0
    lines = out.strip().splitlines()
    assert len(lines) == 1
    assert lines[0].split("\t")[:4] == ["2026-12-20", "digest", "EVM で進捗を見える化した話", "https://zenn.dev/a/articles/evm"]
    assert "原文" in err   # 索引の要約を出典にしない注意が必ず出る


def test_語は題_要約_テーマ_種別の欄のどれに在ってもよく_大小を問わない(index, capsys):
    code, out, _ = run(capsys, "search", "evm", "--source", str(index))
    urls = [ln.split("\t")[3] for ln in out.strip().splitlines()]
    assert set(urls) == {"https://zenn.dev/a/articles/evm", "https://example.org/erp/pj.html"}
    assert urls[0] == "https://zenn.dev/a/articles/evm"   # 題に当たる行を先に出す


def test_any_ではどれかの語を含む行を返す(index, capsys):
    _, out, _ = run(capsys, "search", "リスク", "リハーサル", "--any", "--source", str(index))
    assert len(out.strip().splitlines()) == 3


def test_種別と日付で絞れる(index, capsys):
    _, out, _ = run(capsys, "search", "EVM", "--kind", "erp", "--source", str(index))
    assert [ln.split("\t")[1] for ln in out.strip().splitlines()] == ["erp"]
    _, out, _ = run(capsys, "search", "リスク", "--any", "--since", "2026-09-01", "--source", str(index))
    assert all(ln.split("\t")[0] >= "2026-09-01" for ln in out.strip().splitlines())
    assert "qiita.com" not in out


def test_件数の上限を守り_超えた数を知らせる(index, capsys):
    _, out, err = run(capsys, "search", "技術スタック", "--limit", "1", "--source", str(index))
    assert len(out.strip().splitlines()) == 1
    assert "3 件中 1 件" in err


def test_json_では行をそのまま返す(index, capsys):
    _, out, _ = run(capsys, "search", "リハーサル", "--json", "--source", str(index))
    row = json.loads(out.strip().splitlines()[0])
    assert row["url"] == "https://example.com/blog/migration" and row["summary"] == "本番の手順と時間を測る"


def test_源が無いと_2_で止まり_足し方を出す(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, out, err = run(capsys, "search", "EVM")
    assert code == 2 and out == ""
    assert "源が無い" in err and K.ENV_SOURCES in err and "knowledge" in err


def test_源に届かないと_2_で止まる(tmp_path, capsys):
    code, _, err = run(capsys, "search", "EVM", "--source", str(tmp_path / "無い.jsonl"))
    assert code == 2 and "届かない" in err


def test_届かない源があっても_届いた源で引き_届かない源を知らせる(index, tmp_path, capsys):
    code, out, err = run(capsys, "search", "EVM", "--source", str(tmp_path / "無い.jsonl"), "--source", str(index))
    assert code == 0 and "zenn.dev" in out and "届かない" in err


def test_壊れた行と欄の欠けた行を数えて知らせ_残りで引く(tmp_path, capsys):
    p = write_index(tmp_path / "i.jsonl", extra='{"date": "2026-01-01"\n{"title": "URL の無い行"}\n')
    code, out, err = run(capsys, "search", "EVM", "--source", str(p))
    assert code == 0 and "zenn.dev" in out
    assert "読めない行 2" in err


def test_環境変数の源を使い_引数の源が先に立つ(index, tmp_path, capsys, monkeypatch):
    other = write_index(tmp_path / "other.jsonl", rows=[dict(ROWS[0], url="https://zenn.dev/other")])
    monkeypatch.setenv(K.ENV_SOURCES, str(other))
    _, out, _ = run(capsys, "search", "EVM", "進捗")
    assert "https://zenn.dev/other" in out
    _, out, _ = run(capsys, "search", "EVM", "進捗", "--source", str(index))
    assert "https://zenn.dev/other" not in out


def test_project_yaml_の_knowledge_の源を読む(index, tmp_path, capsys, monkeypatch):
    (tmp_path / "project.yaml").write_text(
        "project:\n  name: x\n# 知見の索引\nknowledge:\n  sources:\n"
        f"    - name: 手元の蓄え\n      index: \"{index}\"\n"
        "run:\n  limit_minutes: 180\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code, out, _ = run(capsys, "search", "EVM", "進捗")
    assert code == 0 and "zenn.dev/a/articles/evm" in out
    assert K.sources_from_project(tmp_path / "project.yaml") == [("手元の蓄え", str(index))]


def test_project_yaml_の源が空なら源なしとする(tmp_path):
    (tmp_path / "project.yaml").write_text("knowledge:\n  sources: []\n  # - name: 例\n  #   index: https://example.com/i.jsonl\n", encoding="utf-8")
    assert K.sources_from_project(tmp_path / "project.yaml") == []


PAYLOAD = pathlib.Path(__file__).resolve().parents[2]
GENERIC = pytest.mark.skipif(not (PAYLOAD.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


@GENERIC
def test_配る_project_yaml_の既定は源なしで_例だけを書く():
    # project.yaml は案件を作るときだけ写す雛形（harness.yaml の template）。案件の側では案件が源を書くので見ない
    p = PAYLOAD / "project.yaml"
    assert K.sources_from_project(p) == []
    assert "knowledge:" in p.read_text(encoding="utf-8")


def test_許可の一覧に無い域の行に印を付ける(index, tmp_path, capsys):
    allowed = tmp_path / "allowed.txt"
    allowed.write_text("# 例\nzenn.dev\n*.example.org\n", encoding="utf-8")
    _, out, _ = run(capsys, "search", "EVM", "リハーサル", "--any", "--allowed-domains", str(allowed), "--source", str(index))
    marks = {ln.split("\t")[3]: ln.split("\t")[4] for ln in out.splitlines()}
    assert marks["https://zenn.dev/a/articles/evm"] == ""
    assert marks["https://example.org/erp/pj.html"] == ""     # *. は下位の域に当たる
    assert "許可の一覧に無い" in marks["https://example.com/blog/migration"]


class _Handler(http.server.BaseHTTPRequestHandler):
    body = b""

    def do_GET(self):  # noqa: N802
        data = self.body
        self.send_response(200)
        if "gzip" in self.headers.get("Accept-Encoding", ""):
            data = gzip.compress(data)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def test_URL_の源を取り_gzip_を解く(index, capsys):
    _Handler.body = index.read_bytes()
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_port}/index.jsonl"
        code, out, _ = run(capsys, "search", "リハーサル", "--source", url)
        assert code == 0 and "example.com/blog/migration" in out
    finally:
        srv.shutdown()


def test_sources_は源ごとに行数と日付の幅を出す(index, capsys):
    code, out, _ = run(capsys, "sources", "--source", str(index))
    assert code == 0
    assert "4 行" in out and "2026-08-01〜2026-12-20" in out


# ---------------------------------------------------------------- 源がリポジトリの写し（フォルダ）のとき
def checkout(tmp_path) -> pathlib.Path:
    """知見の源のリポジトリの写し: docs/knowledge/index.jsonl と、行の doc が指す本文。"""
    root = tmp_path / "knowledge-repo"
    (root / "docs/knowledge").mkdir(parents=True)
    (root / "docs/erp").mkdir(parents=True)
    (root / "digest").mkdir()
    rows = [dict(ROWS[3], doc="docs/erp/pj.md"), dict(ROWS[0], doc="digest/2026-12-20.md"), dict(ROWS[1], doc="digest/2026-12-20.md")]
    write_index(root / "docs/knowledge/index.jsonl", rows=rows)
    (root / "docs/erp/pj.md").write_text("# PJ 運営ガイド\n\n移行リハーサルは 2 回行う。\n", encoding="utf-8")
    (root / "digest/2026-12-20.md").write_text("| 1 | 移行リハーサルの記事 | Zenn | 要約 |\n", encoding="utf-8")
    return root


def test_源がフォルダなら_その下の_docs_knowledge_index_jsonl_を読む(tmp_path, capsys):
    root = checkout(tmp_path)
    code, out, _ = run(capsys, "search", "EVM", "進捗", "--source", str(root))
    assert code == 0 and "zenn.dev/a/articles/evm" in out


def test_フォルダに索引が無ければ届かないとし_付け忘れを知らせる(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    code, _, err = run(capsys, "search", "EVM", "--source", str(tmp_path / "empty"))
    assert code == 2 and "docs/knowledge/index.jsonl" in err


def test_project_yaml_の相対のパスは_project_yaml_の置き場から読む(tmp_path, capsys, monkeypatch):
    root = checkout(tmp_path)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "project.yaml").write_text("knowledge:\n  sources:\n    - name: 蓄え\n      index: ../knowledge-repo\n", encoding="utf-8")
    monkeypatch.chdir(proj)
    code, out, _ = run(capsys, "search", "EVM", "進捗")
    assert code == 0 and "zenn.dev/a/articles/evm" in out


def test_body_は_1_行だけの文書の本文も引き_題に無い語で当たる(tmp_path, capsys):
    root = checkout(tmp_path)
    _, out, _ = run(capsys, "search", "移行リハーサル", "--source", str(root))
    assert out.strip() == ""                       # 題・要約・見出しには無い
    code, out, err = run(capsys, "search", "移行リハーサル", "--body", "--source", str(root))
    assert code == 0
    assert [ln.split("\t")[3] for ln in out.splitlines()] == ["https://example.org/erp/pj.html"]
    assert "本文" in out.splitlines()[0].split("\t")[4]


def test_body_は_多くの行が指す文書_日ごとのまとめ_の本文を数えない(tmp_path, capsys):
    root = checkout(tmp_path)
    _, out, _ = run(capsys, "search", "移行リハーサル", "--body", "--source", str(root))
    assert "zenn.dev" not in out and "qiita.com" not in out   # 日ごとのファイルの別の記事に当たっても、その日の全部の行を出さない


def test_引いた後に_源へ書き込まない注意を必ず出す(tmp_path, capsys):
    # 試験の名前に注意の語を入れない（tmp_path の名前に入り、届かない時の報告のパスで偽って通る）
    root = checkout(tmp_path)
    code, _, err = run(capsys, "search", "EVM", "--source", str(root))
    assert code == 0 and "源は読むだけ" in err
