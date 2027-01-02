"""check_levels — 警告の優先度・残す理由・フェーズゲートの記録と格上げ（オーナー承認 2026-12-22）。

警告の重さは、道具ではなくここで 1 か所で決める。道具は「直してほしいこと」を警告（warn）で出し、いつも誤りのものだけ
エラーで出す。spec_check（と data_std などの道具の --release）が、出た警告をこの grade に通す。

  優先度の表  templates/standards/check-levels.yaml（番号ごとに 高・中・低 と、効き始めるフェーズゲート）
  残す理由    docs/00-project/check-waivers.yaml（中の警告をフェーズゲートで通す理由。期限つき。案件が書く）
  ゲートの記録 docs/00-project/gate-log.yaml（通したフェーズゲートに残っていた中の警告。spec_check --record-gate が足す）

承認のタグ（req/vN・spec/vN）と改版の記録（revisions.yaml）には、そのとき残っていた警告が入らない。格上げを決めるには
通ったときの警告の一覧が要るので、記録のファイルを分けて持つ。

  C3 残す理由の形の誤り / C4 残す理由の期限切れ / C5 ゲートの記録の形の誤り（いずれもいつもエラー）
  C6 指定したゲートの記録がまだ無い（情報）
"""
from __future__ import annotations

import datetime
import pathlib
import re

import person_name
import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
TABLE = "templates/standards/check-levels.yaml"
WAIVERS = "docs/00-project/check-waivers.yaml"
GATE_LOG = "docs/00-project/gate-log.yaml"
HIGH, MID, LOW = "高", "中", "低"
GATES = {"req": 1, "spec": 2}
GATE_NAME_RE = re.compile(r"(req|spec)/v\d+")
WAIVER_KEYS = ("code", "where", "about", "reason", "approved_by", "until")
ESCALATED = "格上げ"
DEFAULT = {"level": MID, "from": "file"}
LOG_HEAD = ("# フェーズゲートの記録。通したゲートに残っていた中の警告を残し、次からの格上げを決める（tools/check_levels.py）。\n"
            "# `uv run python tools/spec_check.py --release req|spec --record-gate req/vN|spec/vN` が足す。手で直さない。\n")


def _s(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def load_table(root: pathlib.Path | None = None) -> dict:
    """案件に表があればそれ、無ければ道具と一緒に配る表。"""
    p = pathlib.Path(root) / TABLE if root else None
    if p is None or not p.exists():
        p = HERE / TABLE
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {"levels": d.get("levels") or {}, "carried_gates": int((d.get("escalation") or {}).get("carried_gates") or 2)}


def entry(table: dict, rule: str) -> dict:
    lv = table["levels"]
    return lv.get(rule) or lv.get(rule.split(".")[0]) or {**DEFAULT, "unknown": True}


def stage_of(ent: dict, where: str) -> str:
    """この警告が効き始めるフェーズゲート（req か spec）。"""
    f = ent.get("from") or "file"
    if f in GATES:
        return f
    return "spec" if str(where).startswith(("docs/02-design/", "specs/")) else "req"


def applies(gate: str | None, stage: str) -> bool:
    return bool(gate) and GATES[gate] >= GATES[stage]


def _place(where) -> str:
    return re.sub(r":\d+$", "", _s(where))   # 行番号は直すたびに動くので比べない


def key_of(code: str, where: str, msg: str) -> tuple[str, str, str]:
    """ゲートをまたいで同じ警告かを比べる鍵。かっこの中の一覧と件数は、直しの途中で変わるので外す。"""
    t = _s(msg)
    while True:
        u = re.sub(r"（[^（）]*）", "", t)
        if u == t:
            break
        t = u
    t = re.sub(r"(?<![A-Za-z0-9-])\d[\d,.]*\s*(?=件|個|本|字|行|回|つ)", "N ", t)
    return code, _place(where), t


def _date(v) -> datetime.date | None:
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    try:
        return datetime.date.fromisoformat(_s(v))
    except ValueError:
        return None


def _read(path: pathlib.Path, key: str) -> tuple[list, str]:
    """(行の並び, 形の問題)。無いファイルは空。"""
    if not path.exists():
        return [], ""
    try:
        d = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return [], f"YAML を読めない: {str(e).splitlines()[0]}"
    if d is None:
        return [], ""
    if not isinstance(d, dict) or set(d) - {key} or not isinstance(d.get(key) or [], list):
        return [], f"形が違う（{key}: の下に行を並べる）"
    return list(d.get(key) or []), ""


def load_waivers(root: pathlib.Path, table: dict, today: datetime.date) -> tuple[list[dict], list[tuple[str, str]]]:
    """(効く残す理由, [(C3|C4, 中身)])。形の誤った行と期限の切れた行は効かない。"""
    rows, bad = _read(pathlib.Path(root) / WAIVERS, "waivers")
    problems = [("C3", bad)] if bad else []
    mids = {k.split(".")[0] for k, v in table["levels"].items() if v.get("level") == MID}
    out = []
    for i, r in enumerate(rows, 1):
        head = f"残す理由の {i} 行目"
        if not isinstance(r, dict):
            problems.append(("C3", f"{head}が項目の形でない"))
            continue
        head += f"（{_s(r.get('code')) or '番号なし'}）"
        unknown = [str(k) for k in r if k not in WAIVER_KEYS]
        lack = [k for k in WAIVER_KEYS if k != "about" and not _s(r.get(k))]
        until = _date(r.get("until"))
        if unknown:
            problems.append(("C3", f"{head}に知らない項目 {'・'.join(unknown)} がある（使える項目: {'・'.join(WAIVER_KEYS)}）"))
        elif lack:
            problems.append(("C3", f"{head}に {'・'.join(lack)} が無い"))
        elif why := person_name.problem(r["approved_by"], pathlib.Path(root), roles=True):
            problems.append(("C3", f"{head}の approved_by「{_s(r['approved_by'])}」は承認した人にならない（{why}）。承認した人の名前か役割を書く"))
        elif until is None:
            problems.append(("C3", f"{head}の期限（until）「{_s(r.get('until'))}」が日付（YYYY-MM-DD）でない"))
        elif _s(r.get("code")) not in mids:
            problems.append(("C3", f"{head}: 残す理由を書けるのは中の番号だけ（高は直す。低は書かなくても止まらない）"))
        elif until < today:
            problems.append(("C4", f"{head}の期限（{until.isoformat()}）が切れている（直すか、理由と期限を承認し直す）"))
        else:
            out.append({**r, "until": until})
    return out, problems


def load_gate_log(root: pathlib.Path) -> tuple[list[dict], list[tuple[str, str]]]:
    rows, bad = _read(pathlib.Path(root) / GATE_LOG, "gates")
    problems = [("C5", bad)] if bad else []
    out = []
    for i, r in enumerate(rows, 1):
        ok = isinstance(r, dict) and r.get("gate") in GATES and _s(r.get("version")) and isinstance(r.get("open") or [], list)
        if not ok or any(not isinstance(x, dict) or not _s(x.get("code")) or not _s(x.get("msg")) for x in r.get("open") or []):
            problems.append(("C5", f"ゲートの記録の {i} 件目の形が違う（gate・version・open[code・where・msg]）"))
            continue
        out.append({**r, "keys": {key_of(_s(x["code"]), x.get("where"), x["msg"]) for x in r.get("open") or []}})
    return out, problems


def _matches(w: dict, item: dict) -> bool:
    place, at = _place(item["where"]), _place(w["where"])
    return _s(w["code"]) == item["code"] and place == at and (not _s(w.get("about")) or _s(w.get("about")) in item["msg"])


def escalation(key: tuple, stage: str, records: list[dict], gate_name: str | None, carried: int) -> str:
    """格上げの理由。無ければ空。いま確かめているゲート（gate_name）の記録は数えない。"""
    past = [r for r in records if r["version"] != gate_name and applies(r["gate"], stage)]
    seen = [i for i, r in enumerate(past) if key in r["keys"]]
    if not seen:
        return ""
    if any(key not in r["keys"] for r in past[seen[0] + 1:]):
        return "直した後に再び出た"
    if len(seen) >= carried:
        return f"{len(seen)} 回のゲートをまたいで残った"
    return ""


def grade(items: list[dict], release: str | None, root: pathlib.Path, gate_name: str | None = None,
          today: datetime.date | None = None) -> list[dict]:
    """警告に重さを当てる。items は {level, code, where, msg, rule?}。返すのは同じ形に priority・raw を足したもの
    （level は error・warn・info）。残す理由と記録の形の問題も足して返す。"""
    root = pathlib.Path(root)
    today = today or datetime.date.today()
    table = load_table(root)
    waivers, problems = load_waivers(root, table, today)
    records, log_problems = load_gate_log(root)
    out = []
    for it in items:
        it = {**it, "raw": it["msg"], "priority": ""}
        out.append(it)
        if it["level"] != "warn":
            continue
        ent = entry(table, it.get("rule") or it["code"])
        level = it["priority"] = ent.get("level") if ent.get("level") in (HIGH, MID, LOW) else MID
        stage = stage_of(ent, it["where"])
        if ent.get("unknown"):
            it["msg"] += "（優先度の表に無い番号。中として扱う）"
        if level == LOW:
            it["level"] = "info"
            continue
        if level == MID:
            why = escalation(key_of(it["code"], it["where"], it["raw"]), stage, records, gate_name, table["carried_gates"])
            if why:
                level = it["priority"] = HIGH
                it["msg"] = f"【{ESCALATED}: {why}】{it['msg']}"
        if not applies(release, stage):
            continue
        w = next((w for w in waivers if _matches(w, it)), None) if level == MID else None
        if w:
            it["msg"] += f"（残す理由: {_s(w['reason'])}。承認 {_s(w['approved_by'])}・期限 {w['until'].isoformat()}）"
        else:
            it["level"] = "error"
    for code, msg in problems + log_problems:
        where = GATE_LOG if code == "C5" else WAIVERS
        out.append({"level": "error", "code": code, "where": where, "msg": msg, "raw": msg, "priority": ""})
    if release and gate_name and not any(r["version"] == gate_name for r in records):
        msg = (f"ゲート {gate_name} の記録がまだ無い。無いと次の格上げを決められない（承認の前に "
               f"--record-gate {gate_name} で足してコミットする）")
        out.append({"level": "info", "code": "C6", "where": GATE_LOG, "msg": msg, "raw": msg, "priority": ""})
    return out


def grade_results(results: list[tuple], release: str | None, root: pathlib.Path) -> list[tuple]:
    """道具の CLI 用。[(level, code, [where,] msg)] を同じ形で返す（番号の「.名前」は外す）。"""
    items = []
    for r in results:
        level, code, *rest = r
        items.append({"level": level, "code": code.split(".")[0], "rule": code,
                      "where": rest[0] if len(rest) == 2 else "", "msg": rest[-1]})
    graded = grade(items, release, root)
    wide = bool(results) and len(results[0]) == 4
    return [(g["level"], g["code"], g["where"], g["msg"]) if wide else (g["level"], g["code"], g["msg"]) for g in graded]


def record_gate(root: pathlib.Path, release: str, name: str, items: list[dict], today: datetime.date | None = None) -> str:
    """通ったゲート name に残っている中の警告を記録に足す（同じ名前の記録は置き換える）。items は grade の結果。"""
    if not GATE_NAME_RE.fullmatch(name) or not name.startswith(release + "/"):
        raise ValueError(f"ゲートの名前は {release}/vN の形にする（{name}）")
    if any(i["level"] == "error" for i in items):
        raise ValueError("エラーが残っているゲートは記録しない")
    root = pathlib.Path(root)
    table = load_table(root)
    open_ = []
    for it in items:
        if it["level"] == "warn" and it.get("priority") == MID and not it.get("out_of_scope"):   # 部分の凍結の対象外は通していない
            if applies(release, stage_of(entry(table, it.get("rule") or it["code"]), it["where"])):
                row = {"code": it["code"], "where": _place(it["where"]), "msg": it["raw"]}
                if row not in open_:
                    open_.append(row)
    p = root / GATE_LOG
    rows, bad = _read(p, "gates")
    if bad:
        raise ValueError(f"{GATE_LOG}: {bad}")
    rows = [r for r in rows if not (isinstance(r, dict) and r.get("version") == name)]
    rows.append({"gate": release, "version": name, "date": (today or datetime.date.today()).isoformat(), "open": open_})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(LOG_HEAD + yaml.safe_dump({"gates": rows}, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    return f"{GATE_LOG} に {name} を記録した（残っていた中の警告 {len(open_)} 件）"
