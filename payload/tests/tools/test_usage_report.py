"""usage_report: 呼び出しごとの数の記録と頁。見本の記録は架空（tests/tools/fixtures/usage）。"""
import datetime
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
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


# ---------------------------------------------------------------- 読み直し・始まりの前置き・知らせ・保持時間（603）
T0 = datetime.datetime(2026, 1, 5, 0, 0, tzinfo=datetime.timezone.utc)


def _at(sec: float) -> str:
    return (T0 + datetime.timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _resp(sec, mid, read=0, w5=0, w1=0, stop="end_turn", model=MODEL):
    return {"type": "assistant", "timestamp": _at(sec), "sessionId": SID,
            "message": {"id": mid, "model": model, "stop_reason": stop, "content": [{"type": "text", "text": "秘の返事"}],
                        "usage": {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": read,
                                  "cache_creation_input_tokens": w5 + w1,
                                  "cache_creation": {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": w1}}}}


def _notice(sec, kind=None, content="秘の知らせ", meta=False):
    row = {"type": "user", "timestamp": _at(sec), "sessionId": SID, "isMeta": meta, "message": {"content": content}}
    if kind:
        row["origin"] = {"kind": kind}
    return row


def _session(tmp_path: Path, main: list[dict], agents: dict[str, list[dict]] | None = None) -> Path:
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    dump = lambda rows: "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)  # noqa: E731
    (src / f"{SID}.jsonl").write_text(dump(main), encoding="utf-8")
    for aid, rows in (agents or {}).items():
        sub = src / SID / "subagents"
        sub.mkdir(parents=True, exist_ok=True)
        (sub / f"agent-{aid}.jsonl").write_text(dump(rows), encoding="utf-8")
        (sub / f"agent-{aid}.meta.json").write_text('{"agentType": "req-elicitor"}', encoding="utf-8")
    return src


def _sum_pairs(rows: list[dict], key: str) -> dict:
    out: dict[str, list[int]] = {}
    for r in rows:
        for k, (n, t) in (r.get(key) or {}).items():
            have = out.setdefault(k, [0, 0])
            have[0] += n
            have[1] += t
    return out


def _sum_counts(rows: list[dict], key: str) -> dict:
    out: dict[str, int] = {}
    for r in rows:
        for k, n in (r.get(key) or {}).items():
            out[k] = out.get(k, 0) + n
    return out


@pytest.mark.parametrize("gap, cls", [(1, "5m"), (300, "5m"), (301, "1h"), (3600, "1h"), (3601, "over"), (86400, "over")])
def test_読み直しは_間隔の長さで_3_つに分ける(tmp_path, gap, cls):
    src = _session(tmp_path, [_resp(0, "a", w5=50_000), _resp(gap, "b", read=0, w5=52_000)])
    rows = transcript(tmp_path / "records", src)
    assert _sum_pairs(rows, "re") == {cls: [1, 50_010]}   # 前の応答の文脈の量（入力 10 + 作成 50,000）を超えて数えない


@pytest.mark.parametrize("prev, read, written, counted", [
    (50_000, 45_000, 6_000, False),    # ほとんど読めた
    (50_000, 25_010, 26_000, False),   # 読めなかった分が半分より少ない
    (50_000, 25_000, 26_000, True),    # ちょうど半分を超えた
    (9_000, 0, 9_500, False),          # 小さい会話は数えない（1 万トークン未満）
    (50_000, 0, 8_000, False),         # 文脈が半分より小さくなった（圧縮や切り詰め。読み直しではない）
])
def test_読み直しと数える条件(tmp_path, prev, read, written, counted):
    src = _session(tmp_path, [_resp(0, "a", w5=prev), _resp(600, "b", read=read, w5=written)])
    assert bool(_sum_pairs(transcript(tmp_path / "records", src), "re")) is counted


def test_圧縮の後の作り直しは読み直しに数えない(tmp_path):
    boundary = {"type": "system", "subtype": "compact_boundary", "timestamp": _at(550), "sessionId": SID}
    src = _session(tmp_path, [_resp(0, "a", w5=50_000), boundary, _resp(600, "b", read=0, w5=40_000)])
    assert _sum_pairs(transcript(tmp_path / "records", src), "re") == {}


def test_始まりの前置きは_会話ごとの最初の応答の量(tmp_path):
    main = [_resp(0, "a", w5=30_000), _resp(10, "b", read=30_000, w5=1_000)]
    agent = [_resp(20, "x", read=8_000, w5=4_000), _resp(30, "y", read=12_000, w5=500)]
    rows = transcript(tmp_path / "records", _session(tmp_path, main, {"a1": agent}))
    starts = {r["agent"]: (r.get("starts", 0), r.get("start", 0)) for r in rows if r.get("starts")}
    assert starts == {"lead": (1, 30_010), "req-elicitor": (1, 12_010)}


def test_知らせで起きた回数は種類ごとに数え_途中で届いた分と人の入力は数えない(tmp_path):
    queued = {"type": "attachment", "timestamp": _at(45), "sessionId": SID,
              "attachment": {"type": "queued_command", "commandMode": "task-notification", "prompt": "秘"}}
    fire = {"type": "system", "subtype": "scheduled_task_fire", "timestamp": _at(70), "sessionId": SID}
    result = _notice(48, content=[{"type": "tool_result", "tool_use_id": "t", "content": "秘"}])
    main = [_resp(0, "a"), _notice(10, "task-notification"), _resp(11, "b"), _notice(20, "peer", meta=True), _resp(21, "c"),
            _notice(30, "human"), _resp(31, "d"), _notice(40), _resp(41, "e", stop="tool_use"), queued, result,
            _resp(50, "f"), fire, _notice(71, meta=True), _resp(72, "g")]
    mate = '<teammate-message teammate_id="lead">秘</teammate-message>'
    agent = [_notice(1, content=mate), _resp(2, "x"), _notice(100, "coordinator", meta=True), _resp(101, "y", stop="tool_use"),
             _notice(102, "coordinator", meta=True), _resp(103, "z"), _notice(110, content=mate), _resp(111, "w")]
    rows = transcript(tmp_path / "records", _session(tmp_path, main, {"a1": agent}))
    assert _sum_counts([r for r in rows if r["agent"] == "lead"], "wake") == {"task": 1, "peer": 1, "timer": 1}
    assert _sum_counts([r for r in rows if r["agent"] == "req-elicitor"], "wake") == {"lead": 1, "peer": 1}


def _ttl_usd(tmp_path: Path, src: Path) -> tuple[float, float]:
    transcript(tmp_path / "records", src)
    _, data = page(tmp_path, tmp_path / "records")
    return sum(r["t5"] for r in data["rows"]), sum(r["t1"] for r in data["rows"])


def test_保持時間の比べ_5分の記録は_間が5分超の読み直しを1時間なら読みにする(tmp_path):
    src = _session(tmp_path, [_resp(0, "a", w5=50_000), _resp(600, "b", read=0, w5=52_000)])
    t5, t1 = _ttl_usd(tmp_path, src)
    # 単価（claude-opus-5-5）: 5 分の作成 5・1 時間の作成 8・読み 0.2（USD / 100 万トークン）
    assert t5 == pytest.approx(102_000 * 5 / 1e6, abs=1e-6)
    assert t1 == pytest.approx(((102_000 - 50_010) * 8 + 50_010 * 0.2) / 1e6, abs=1e-6)


def test_保持時間の比べ_1時間の記録は_間が5分超の読みを5分なら書き直しにする(tmp_path):
    src = _session(tmp_path, [_resp(0, "a", w1=50_000), _resp(600, "b", read=50_010, w1=2_000)])
    t5, t1 = _ttl_usd(tmp_path, src)
    assert t5 == pytest.approx((52_000 + 50_010) * 5 / 1e6, abs=1e-6)
    assert t1 == pytest.approx((52_000 * 8 + 50_010 * 0.2) / 1e6, abs=1e-6)


@pytest.mark.parametrize("gap", [300, 3601])
def test_保持時間の比べ_5分以内と1時間超の間は_作成の単価の差だけ(tmp_path, gap):
    src = _session(tmp_path, [_resp(0, "a", w5=50_000), _resp(gap, "b", read=50_010, w5=2_000)])
    t5, t1 = _ttl_usd(tmp_path, src)
    assert (t5, t1) == (pytest.approx(52_000 * 5 / 1e6, abs=1e-6), pytest.approx(52_000 * 8 / 1e6, abs=1e-6))


def test_新しい欄にも会話の中身を残さず_頁に欄と保持時間の選び方を出す(tmp_path):
    main = [_resp(0, "a", w5=50_000), _notice(500, "task-notification"), _resp(600, "b", w5=52_000)]
    rows = transcript(tmp_path / "records", _session(tmp_path, main))
    assert all(r["v"] == 2 for r in rows)
    text = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "records").glob("*.jsonl"))
    assert "秘" not in text and "notification" not in text and SID not in text
    html, data = page(tmp_path, tmp_path / "records")
    for word in ("会話の読み直し", "始まりの前置き", "知らせで起きた回数", "保持時間の選び方", "promptCacheTtl", "subagentPromptCacheTtl"):
        assert word in html, word
    assert sum(r["re_n"] for r in data["rows"]) == 1 and sum(r["re_usd"] for r in data["rows"]) == pytest.approx(50_010 * 5 / 1e6, abs=1e-6)


def test_対話の記録でない分と前の版の記録は_新しい欄の対象にしない(tmp_path):
    assert collect(tmp_path / "records", "--stream", str(FIX / "stream.jsonl")) == 0
    _, data = page(tmp_path, tmp_path / "records")
    assert data["rows"] and all(r["v"] == 0 and r["t5"] == 0 and r["t1"] == 0 for r in data["rows"])


# ---------------------------------------------------------------- 大きい記録でもメモリを食わない
BIG_BYTES = 100 * 1024 * 1024
PEAK_MB = 200
# 取り込みを別のプロセスで回し、使ったメモリの山（VmHWM。exec で数え直される）を最後の行に出す
MEASURE = """
import sys
sys.path.insert(0, sys.argv[1])
import usage_report as ur
code = ur.main(sys.argv[2:])
peak = next(int(x.split()[1]) for x in open("/proc/self/status") if x.startswith("VmHWM"))
print("peak_kb", peak)
sys.exit(code)
"""


def _big_records(main: Path, stream: bool) -> int:
    """大きい記録を 1 行ずつ書き出す（試験の側もためない）。道具の結果は、細かい値がたくさん入る形にする。応答の数を返す。"""
    sid_key = "session_id" if stream else "sessionId"
    names = [f"f{i}" for i in range(700)]
    count, size = 0, 0
    main.parent.mkdir(parents=True, exist_ok=True)
    sub = main.with_suffix("") / "subagents"
    files = [main]
    if not stream:
        sub.mkdir(parents=True)
        (sub / "agent-a1.meta.json").write_text('{"agentType": "req-elicitor"}', encoding="utf-8")
        files.append(sub / "agent-a1.jsonl")
    for path in files:
        with open(path, "w", encoding="utf-8") as f:
            part = 0
            while part < BIG_BYTES // len(files):
                resp = _resp(count, f"msg-{count}", read=20_000, w5=100)
                result = _notice(count, content=[{"type": "tool_result", "tool_use_id": f"t{count}", "content": "x" * 500}])
                result["toolUseResult"] = {"filenames": names}
                for row in (resp, result):
                    row.pop("sessionId")
                    row[sid_key] = SID
                    line = json.dumps(row) + "\n"
                    part += len(line)
                    f.write(line)
                count += 1
            size += part
    assert size >= BIG_BYTES
    return count


@pytest.mark.parametrize("stream", [False, True], ids=["対話の記録", "stream-json"])
def test_大きい記録でも_使うメモリは_200MB_を超えない(tmp_path, stream):
    resource = pytest.importorskip("resource")
    if not Path("/proc/self/status").exists():
        pytest.skip("メモリの山を読めない OS")
    src = tmp_path / "src" / f"{SID}.jsonl"
    count = _big_records(src, stream)

    def limit():   # 直っていないときに、PC のメモリを使い切らない
        resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))

    flag = "--stream" if stream else "--transcripts"
    done = subprocess.run([sys.executable, "-c", MEASURE, str(ROOT / "tools"), "collect", "--root", str(ROOT),
                           "--records", str(tmp_path / "records"), flag, str(src)],
                          capture_output=True, text=True, preexec_fn=limit)
    assert done.returncode == 0, done.stderr[-2000:]
    peak = int(done.stdout.split()[-1]) / 1024
    assert peak <= PEAK_MB, f"{peak:.0f}MB"
    assert sum(r["n"] for r in ur.load_records(tmp_path / "records")) == count   # 読み飛ばしていない


def test_単価の無いモデルの保持時間の比べは_0_円にせず_数なしにする(tmp_path):
    src = _session(tmp_path, [_resp(0, "a", w5=50_000, model="claude-unknown-9"),
                              _resp(600, "b", w5=52_000, model="claude-unknown-9")])
    transcript(tmp_path / "records", src)
    html, data = page(tmp_path, tmp_path / "records")
    assert [(r["re_usd"], r["t5"], r["t1"]) for r in data["rows"]] == [(None, None, None)] * len(data["rows"])
    assert sum(r["re_n"] for r in data["rows"]) == 1      # 回数は数える
    assert "単価の無いモデルの行は、金額と下の表に入れていない" in html
