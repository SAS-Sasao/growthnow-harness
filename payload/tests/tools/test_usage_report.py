"""usage_report: 呼び出しごとの数の記録と頁。見本の記録は架空（tests/tools/fixtures/usage）。"""
import json
import re
import shutil
from pathlib import Path

import usage_report as ur

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures" / "usage"
SID = "00000000-0000-4000-8000-000000000001"
MODEL = "claude-opus-5-5"


def collect(records: Path, *args: str) -> int:
    return ur.main(["collect", "--root", str(ROOT), "--records", str(records), *args])


def transcript(records: Path, src: Path = FIX / "transcript") -> list[dict]:
    assert collect(records, "--transcripts", str(src)) == 0
    return ur.load_records(records)


def total(rows: list[dict]) -> dict:
    return {k: sum(r[k] for r in rows) for k in ur.KEYS}


def test_呼び出しごとの行になる(tmp_path):
    rows = transcript(tmp_path)
    assert total(rows) == {"in": 67, "out": 1870, "read": 29000, "w5": 270800, "w1": 0}
    assert {r["team"] for r in rows} == {"req-team"}
    elicitor = sorted((r for r in rows if r["agent"] == "req-elicitor"), key=lambda r: r["at"])
    assert [(r["call"], r["work"]) for r in elicitor] == [(1, "create"), (2, "review_fix")]
    assert elicitor[0]["stage"].startswith("段1") and elicitor[0]["n"] == 2 and elicitor[0]["compact"] == 1
    assert elicitor[0]["out"] == 200 + 300 + 70  # 同じ応答は 1 回だけ。圧縮の呼び出しも担当に入る
    assert elicitor[1]["n200"] == 1 and elicitor[1]["w0"] == {"w5": 250000, "w1": 0}
    reviewer = [r for r in rows if r["agent"] == "req-reviewer"]
    assert [(r["work"], r["stage"], r["round"]) for r in reviewer] == [("review", "レビュー", 1)]
    lead = [r for r in rows if r["agent"] == "lead"]
    assert {r["work"] for r in lead} == {"lead"} and sum(r["n"] for r in lead) == 4


def test_同じ呼び出しは二度足さない(tmp_path, capsys):
    first = transcript(tmp_path)
    again = transcript(tmp_path)
    assert first == again and len({r["k"] for r in again}) == len(again)
    assert len(list(tmp_path.glob("*.jsonl"))) == 1
    assert "変わりなし" in capsys.readouterr().out


def test_会話の中身とパスと個人の情報を入れない(tmp_path):
    for p in (FIX / "transcript", FIX / "stream.jsonl"):
        flag = "--stream" if p.suffix else "--transcripts"
        assert collect(tmp_path, flag, str(p)) == 0
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.jsonl"))
    names = " ".join(p.name for p in tmp_path.iterdir())
    for secret in ("秘", "someone", "/home", "@", "secret", SID, "msg_", "toolu_", "直し"):
        assert secret not in text and secret not in names, secret


def test_欠けた記録では置き換えない(tmp_path):
    full = transcript(tmp_path / "records")
    cut = tmp_path / "cut"
    shutil.copytree(FIX / "transcript", cut)
    shutil.rmtree(cut / SID / "subagents")
    assert transcript(tmp_path / "records", cut) == full
    assert collect(tmp_path / "records", "--transcripts", str(cut), "--force") == 0
    assert len(ur.load_records(tmp_path / "records")) < len(full)


def test_stream_は_result_の合計に一致し_対話の記録があれば使わない(tmp_path):
    assert collect(tmp_path, "--stream", str(FIX / "stream.jsonl")) == 0
    rows = ur.load_records(tmp_path)
    assert total(rows) == {"in": 30, "out": 5000, "read": 7500, "w5": 4700, "w1": 0}
    assert all(r["est"] == 1 and r["src"] == "s" for r in rows)
    by_agent = {a: sum(r["out"] for r in rows if r["agent"] == a) for a in ("fr-analyst", "lead")}
    assert by_agent["fr-analyst"] > by_agent["lead"]  # 書いた量の割合で割り当てる
    assert collect(tmp_path, "--stream", str(FIX / "stream.jsonl")) == 0
    assert ur.load_records(tmp_path) == rows
    # 同じセッションの対話の記録があるとき
    done = tmp_path / "done"
    transcript(done)
    sid_stream = tmp_path / "same.jsonl"
    body = (FIX / "stream.jsonl").read_text(encoding="utf-8").replace("000000000002", "000000000001")
    sid_stream.write_text(body, encoding="utf-8")
    before = ur.load_records(done)
    assert collect(done, "--stream", str(sid_stream)) == 0
    assert ur.load_records(done) == before


def page(tmp_path: Path, records: Path, prices: Path | None = None) -> tuple[str, dict]:
    out = tmp_path / "page" / "index.html"
    args = ["build", "--root", str(ROOT), "--records", str(records), "--out", str(out)]
    assert ur.main(args + (["--prices", str(prices)] if prices else [])) == 0
    html = out.read_text(encoding="utf-8")
    blob = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1)
    return html, json.loads(blob)


def test_頁ができて数が合う(tmp_path):
    rows = transcript(tmp_path / "records")
    html, data = page(tmp_path, tmp_path / "records")
    t = total(rows)
    want = (t["in"] * 4 + t["out"] * 20 + t["read"] * 0.2 + t["w5"] * 5 + t["w1"] * 8) / 1e6
    assert abs(sum(r["usd"] for r in data["rows"]) - want) < 1e-5
    assert len(data["rows"]) == len(rows) and data["prices"]["missing"] == []
    assert data["teams"]["req-team"] == "要件定義チーム"
    assert data["prices"]["source"].startswith("https://") and re.fullmatch(r"\d{4}-\d\d-\d\d", data["prices"]["checked"])
    assert "__DATA__" not in html and not re.search(r"<(script|link|img)[^>]+(src|href)=", html)


def test_担当の概要は定義と合っている():
    summaries = ur.agent_summaries(ROOT)
    for agent in ur.load_definitions(ROOT)["agents"]:
        assert agent in summaries, (f"templates/usage/agents.yaml の {agent} が無いか、定義の description が変わった。"
                                    f"summary を見直して from を {ur.description_mark(ROOT, agent)} にする")
        assert len(summaries[agent]) <= 20, agent
    assert summaries["lead"].startswith("統括")


def test_定義が変わった担当や無い担当は概要を出さない(tmp_path):
    (tmp_path / ".claude/agents").mkdir(parents=True)
    (tmp_path / "templates/usage").mkdir(parents=True)
    (tmp_path / ".claude/agents/a.md").write_text("---\nname: a\ndescription: 新しい役割\n---\n", encoding="utf-8")
    (tmp_path / "templates/usage/agents.yaml").write_text(
        "agents:\n  a: {summary: 古い概要, from: '000000000000'}\n  gone: {summary: 消えた担当, from: '000000000000'}\n",
        encoding="utf-8")
    assert ur.agent_summaries(tmp_path) == {}


def test_頁に担当の概要を載せる(tmp_path):
    transcript(tmp_path / "records")
    html, data = page(tmp_path, tmp_path / "records")
    assert data["agents"]["req-elicitor"] and data["agents"]["lead"].startswith("統括") and "概要なし" in html


def test_単価の無いモデルは費用を出さない(tmp_path):
    transcript(tmp_path / "records")
    prices = tmp_path / "prices.yaml"
    prices.write_text("source: https://example.com\nchecked: '2026-01-01'\nmodels:\n  claude-opus-5-5: {in: 4}\n",
                      encoding="utf-8")
    _, data = page(tmp_path, tmp_path / "records", prices)
    assert data["prices"]["missing"] == [MODEL] and all(r["usd"] is None for r in data["rows"])


def test_記録が無くても頁はできる(tmp_path):
    _, data = page(tmp_path, tmp_path / "none")
    assert data["rows"] == []
