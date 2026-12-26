"""legacy — 現行の引き継ぎの原本（現行資産一覧・現行仕様書）の読み方と検査。spec_check から呼ぶ。

- LG1: 現行資産一覧の行に、業務の名前も unknown も無い
- LG2: 原本にソースの本文（プログラム・JCL・SQL の行の形）が写っている。一式と突き合わせる確かめは
  tools/legacy_scan.py（--source）で行う。ここは形で見るので、ソースが無い所（CI）でも回る
- LG3: 現行仕様書の行の根拠の誤り（根拠が無い・資産一覧に無い資産・行の範囲がファイルの外・根拠なしなのに問合せが無い）と、
  根拠の行の範囲が広すぎる行（LG3.広い。目安は templates/standards/tailoring-defaults.yaml の legacy_evidence）
- LG4: 復元の対象の資産に、根拠に引く行も、復元しない理由も無い。移さない・復元しないの理由の区分か文が欠ける（LG4.理由）。
  理由の区分が未使用なのに、呼ぶ元がある（LG4.未使用）
- LG5: 原本にパスワード・接続文字列・鍵らしい文字列がある（値は知らせに出さない）
"""
from __future__ import annotations

import re

import source_yaml as yaml

import id_shapes
import tailor

ASSETS = "docs/01-requirements/00-input/legacy-assets.yaml"
SPEC = "docs/01-requirements/00-input/legacy-spec.yaml"
# マイグレの担当が書く原本（policy.json の legacy-analyst・migration-mapper の書ける場所）。写しの確かめの対象
DOCS = (ASSETS, SPEC, "docs/01-requirements/04-plan/compare-policy.yaml", "docs/00-project/legacy-changes.yaml",
        "docs/00-project/migration-results.yaml", "docs/01-requirements/03-system/traceability.yaml",
        "docs/01-requirements/03-system/fit-gap.yaml", "docs/02-design/08-migration/incompatibilities.yaml",
        "docs/02-design/08-migration/conversion.yaml", "docs/01-requirements/shared/candidates/legacy-analyst.yaml",
        "docs/01-requirements/shared/candidates/migration-mapper.yaml")
# ソースの行の形。日本語の文には出ない並びだけを大文字で見る
CODE_SHAPES = [re.compile(p, re.M) for p in (
    r"\b(?:MOVE|ADD|SUBTRACT)\s+\S+\s+(?:TO|FROM)\s+[A-Z]",
    r"\bCOMPUTE\s+[A-Z0-9-]+\s*=",
    r"\bPIC\s+[X9SV]",
    r"\b(?:END-IF|END-PERFORM|END-EVALUATE|END-EXEC|END-READ)\b",
    r"\bPERFORM\s+UNTIL\b",
    r"\bIF\s+[A-Z][A-Z0-9]*-[A-Z0-9-]+\s*(?:=|>|<|NOT\b)",
    r"(?:IDENTIFICATION|PROCEDURE|ENVIRONMENT|DATA)\s+DIVISION",
    r"^\s*//\S*\s+(?:EXEC|DD|JOB)\s",
    r"\bSELECT\s+[A-Z_*][A-Z0-9_*, ]*\s+FROM\s+[A-Z]",
)]
TOOL_KEYS = {"name", "file", "calls", "called_by", "auto_note"}   # 現行資産一覧の行で、道具が名前とパスだけを書く項目
EVIDENCE_KEYS = ("items", "dictionary", "behaviors")   # 現行仕様書の、根拠を持つ並び
SCOPE_TYPES = ("プログラム", "JCL", "画面", "種別不明")   # 復元の対象にする資産の種類（コピー句と DDL はデータ項目の辞書の根拠に引く）
# 移さない・復元しないの理由の区分（reason_type）。文（reason）も要る。次の回は、後で復元するので分母から外さない
REASON_TYPES = ("対象外", "廃止", "未使用", "代替", "次の回")
LATER = "次の回"
# 根拠の行の範囲の目安。テーラリングの初期値の表の legacy_evidence が勝つ
WIDE = {"max_percent": 50, "max_lines": 40, "min_lines": 10}


# 秘密らしい文字列の形 → 呼び名。日本語の説明（パスワードは英数字で など）には当たらないように、値は半角の並びだけを見る
SECRETS = [(re.compile(p, re.I), name) for p, name in (
    (r"(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token)\s*=\s*[!-~]{3,}", "パスワード・鍵の指定"),
    (r"(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|パスワード)\s*[:：＝]\s*[!-~]{4,}", "パスワード・鍵の指定"),
    (r"パスワード\s*=\s*[!-~]{3,}", "パスワード・鍵の指定"),
    (r"[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@", "利用者とパスワードを含む接続先"),
    (r"jdbc:[a-z0-9]+:[!-~]{6,}", "接続文字列"),
    (r"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqps?|sqlserver)://[!-~]{3,}", "接続文字列"),
    (r"(?:data source|server|host)\s*=\s*[^;]+;.*(?:user id|uid|password|pwd)\s*=", "接続文字列"),
    (r"(?:sqlplus|connect)\s+[!-.0-~]+/[!-?A-~]+@[!-~]+", "接続の指定"),
    (r"AKIA[0-9A-Z]{16}", "アクセスキー"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "秘密鍵"))]


# 「パスワードは ○○」のように、助詞や記号を挟んで値を書いた形。語の後ろの 10 字以内に、英字と数字の両方を持つ並びがあるもの
SPOKEN = re.compile(r"(?:password|passwd|pwd|パスワード)[^、。\n]{0,10}?(?:は|を|：|:|＝|=)\s*[「『\"'（(]?(?P<value>[A-Za-z0-9!@#$%^&*_+.\-]{5,})", re.I)
# 値でないもの: 方式の名前と、この道具群の ID（SC-01・LA-001 など）
NOT_SECRET = re.compile(r"(?:SHA|MD5|BCRYPT|ARGON|SCRYPT|PBKDF|AES|RSA|UTF|TLS|SSL|OAUTH|SAML|RFC|NIST|FIPS|ISO|BASE64|VARCHAR|CHAR)[-_0-9A-Z]*"
                        r"|" + id_shapes.PREFIX_NUM, re.I)


def spoken_secret(line: str, known: set[str]) -> bool:
    for m in SPOKEN.finditer(line):
        v = m.group("value").rstrip(".-")
        if re.search(r"[A-Za-z]", v) and re.search(r"[0-9]", v) and not NOT_SECRET.fullmatch(v) and v.upper() not in known:
            return True
    return False


def secrets(text: str, known: set[str] = frozenset()) -> list[tuple[int, str]]:
    """(行の番号, 呼び名) の並び。1 行につき 1 件。known は値とみなさない名前（現行の資産の名前。大文字）。"""
    out = []
    for n, ln in enumerate(text.splitlines(), 1):
        name = next((name for p, name in SECRETS if p.search(ln)), None)
        if not name and spoken_secret(ln, known):
            name = "パスワード"
        if name:
            out.append((n, name))
    return out


def load(root, rel: str) -> dict:
    p = root / rel
    if not p.is_file():
        return {}
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}   # 壊れた YAML は spec_check の別の検査で出る
    return d if isinstance(d, dict) else {}


def rows(doc: dict, key: str = "items") -> list[dict]:
    v = doc.get(key)
    return [x for x in v if isinstance(x, dict) and str(x.get("status") or "") != "削除"] if isinstance(v, list) else []


def s(v) -> str:
    return "" if v is None else str(v).strip()


def walk(v, rel: str = "", path: str = ""):
    """(場所, 文) の並び。現行資産一覧（rel = ASSETS）の行の、道具が書く名前とパスの項目は見ない。"""
    if isinstance(v, dict):
        for k, x in v.items():
            if not (rel == ASSETS and str(k) in TOOL_KEYS and path.startswith("items[")):
                yield from walk(x, rel, f"{path}.{k}" if path else str(k))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            label = x.get("id") if isinstance(x, dict) and x.get("id") else i + 1
            yield from walk(x, rel, f"{path}[{label}]")
    elif isinstance(v, str):
        yield path, v


def looks_like_code(text: str) -> bool:
    return any(p.search(text) for p in CODE_SHAPES)


def line_range(v) -> tuple[int, int] | None:
    """「21-25」「21」→ (始まり, 終わり)。読めなければ None。"""
    m = re.fullmatch(r"(\d+)(?:\s*[-〜~]\s*(\d+))?", s(v))
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    return (a, b) if 1 <= a <= b else None


def evidences(row: dict) -> list[dict]:
    v = row.get("evidence")
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def limits(root) -> dict:
    v = tailor.table(root).get("legacy_evidence")
    return {**WIDE, **(v if isinstance(v, dict) else {})}


def wide_evidence(row: dict, by_id: dict[str, dict], lim: dict) -> dict[str, tuple[int, int]]:
    """1 行の根拠が広すぎる資産 → (引いた行数, 資産の行数)。

    行（業務ルール 1 つ）の根拠の行数を全部の資産で合わせて max_lines を超えれば、引いた資産の全部が広い。
    超えなくても、同じ資産の根拠を合わせて min_lines 行を超えて資産の max_percent % を超えれば、その資産が広い。
    別々の行（文）に分けて引く形は、ここでは分からない。
    """
    cited: dict[str, set[int]] = {}
    for e in evidences(row):
        aid, got = s(e.get("asset")), line_range(e.get("lines"))
        total = int((by_id.get(aid) or {}).get("lines") or 0)
        if not got or not total:
            continue
        a, b = got[0], min(got[1], total)   # ファイルの外は別の LG3
        cited.setdefault(aid, set()).update(range(a, b + 1))
    every = sum(len(v) for v in cited.values()) > lim["max_lines"]
    out = {}
    for aid, lines in cited.items():
        total, n = int(by_id[aid]["lines"]), len(lines)
        if every or (n > lim["min_lines"] and n * 100 > total * lim["max_percent"]):
            out[aid] = (n, total)
    return out


def spec_rows(spec: dict) -> list[dict]:
    return [x for key in EVIDENCE_KEYS for x in rows(spec, key)]


def has_reason(row: dict) -> bool:
    """理由の区分が決まった値で、文もあるか。"""
    return s(row.get("reason_type")) in REASON_TYPES and bool(s(row.get("reason")))


def reason_label(row: dict) -> str:
    kind, text = s(row.get("reason_type")), s(row.get("reason"))
    return f"{kind}（{text}）" if kind and text else kind or text


def dropped(asset: dict) -> bool:
    """移さないと決めて、復元の分母から外す資産（理由の区分と文があり、次の回でない）。"""
    return s(asset.get("decision")) == "移さない" and has_reason(asset) and s(asset.get("reason_type")) != LATER


def in_scope(assets: dict) -> list[dict]:
    """復元の対象の資産: プログラム・JCL・画面・種別不明のうち、一式にあって、理由つきで移さないと決めていないもの。"""
    return [x for x in rows(assets) if s(x.get("type")) in SCOPE_TYPES and not x.get("missing") and not dropped(x)]


def excluded(spec: dict) -> dict[str, str]:
    """復元しない資産 → 理由。分母から外す（理由の区分と文があり、次の回でない行）。"""
    return {s(x.get("asset")): reason_label(x) for x in rows(spec, "not_restored") if has_reason(x) and s(x.get("reason_type")) != LATER}


def deferred(spec: dict) -> dict[str, str]:
    """次の回に復元する資産 → 理由。LG4 は出さず、分母には残す。"""
    return {s(x.get("asset")): reason_label(x) for x in rows(spec, "not_restored") if has_reason(x) and s(x.get("reason_type")) == LATER}


def left_out(assets: dict, spec: dict) -> list[dict]:
    """復元の分母から外した資産 [{asset, name, type, how, reason_type, reason}]。外した数と中身は、率の出力と現行仕様書の 5 章に出す。"""
    skip = {s(x.get("asset")): x for x in rows(spec, "not_restored") if has_reason(x) and s(x.get("reason_type")) != LATER}
    out = []
    for x in rows(assets):
        aid = s(x.get("id"))
        if s(x.get("type")) not in SCOPE_TYPES or x.get("missing"):
            continue
        row, how = (x, "移さない") if dropped(x) else (skip.get(aid), "復元しない")
        if row:
            out.append({"asset": aid, "name": s(x.get("name")), "how": how, "reason_type": s(row.get("reason_type")), "reason": s(row.get("reason"))})
    return out


def by_reason(items: list[dict]) -> str:
    """区分ごとの件数（「廃止 1・未使用 2」）。"""
    return "・".join(f"{k} {n}" for k in REASON_TYPES if (n := sum(1 for x in items if x["reason_type"] == k)))


def check_spec(assets: dict, spec: dict, rep, lim: dict | None = None) -> None:
    lim = lim or WIDE
    by_id = {s(x.get("id")): x for x in rows(assets)}
    seen: set[str] = set()
    for key in EVIDENCE_KEYS:
        for n, x in enumerate(rows(spec, key), 1):
            label = s(x.get("id")) or f"{key} の {n} 行目"
            ev = evidences(x)
            if s(x.get("confidence")) == "根拠なし":
                if not s(x.get("inquiry")):
                    rep.err("LG3", SPEC, f"{label}: 根拠なしなのに問合せの番号（inquiry）が無い")
            elif not ev:
                rep.err("LG3", SPEC, f"{label}: 根拠（evidence）が無い。根拠が無いことは confidence: 根拠なし にして問合せに回す")
            for e in ev:
                aid = s(e.get("asset"))
                seen.add(aid)
                asset = by_id.get(aid)
                if asset is None:
                    rep.err("LG3", SPEC, f"{label}: 根拠の資産 {aid or '（空）'} が現行資産一覧に無い")
                    continue
                got = line_range(e.get("lines"))
                if got is None:
                    rep.err("LG3", SPEC, f"{label}: 根拠の行の範囲「{s(e.get('lines'))}」が読めない（例: 21-25）")
                elif got[1] > int(asset.get("lines") or 0):
                    rep.err("LG3", SPEC, f"{label}: 根拠の行 {got[0]}-{got[1]} が {aid} の {asset.get('lines') or 0} 行の外")
            wide = wide_evidence(x, by_id, lim)
            if wide:
                where = "、".join(f"{aid} の {total} 行のうち {cnt} 行" for aid, (cnt, total) in wide.items())
                rep.warn("LG3.広い", SPEC, f"{label}: 根拠の行の範囲が広い（{where}）。1 つの文の根拠は合わせて {lim['max_lines']} 行まで。その文の元になる行だけを指す")
    if not (spec_rows(spec) or rows(spec, "not_restored")):   # 仕様書を書き始める前は出さない
        return
    skip = excluded(spec) | deferred(spec)
    for x in in_scope(assets):
        aid = s(x.get("id"))
        if aid not in seen and aid not in skip:
            rep.warn("LG4", SPEC, f"{aid}（{s(x.get('name'))}）を根拠に引く行も、復元しない理由（not_restored）も無い")


def check(repo, rep) -> None:
    """spec_check の LG1〜LG5。原本が無ければ何もしない。"""
    assets = load(repo.root, ASSETS)
    known = {s(x.get("name")).upper() for x in rows(assets)}
    for rel in DOCS:
        p = repo.root / rel
        if p.is_file():
            for n, name in secrets(p.read_text(encoding="utf-8", errors="replace"), known):
                rep.err("LG5", rel, f"{n} 行目に{name}らしい文字列がある。値を写さず、役割の名前で書く")
    for x in rows(assets):
        if not s(x.get("business")):
            rep.warn("LG1", ASSETS, f"{s(x.get('id'))}（{s(x.get('name'))}）に業務の名前も unknown も無い")
    spec = load(repo.root, SPEC)
    how = f"理由の区分（reason_type: {'・'.join(REASON_TYPES)}）と理由の文（reason）が要る"
    for x in rows(assets):
        if s(x.get("decision")) == "移さない" and not has_reason(x):
            rep.warn("LG4.理由", ASSETS, f"{s(x.get('id'))}（{s(x.get('name'))}）は移さないのに、{how}")
    unused = {s(x.get("id")) for x in rows(assets) if s(x.get("decision")) == "移さない" and s(x.get("reason_type")) == "未使用"}
    unused |= {s(x.get("asset")) for x in rows(spec, "not_restored") if s(x.get("reason_type")) == "未使用"}
    for x in rows(assets):
        if s(x.get("id")) in unused and x.get("called_by"):
            callers = x["called_by"] if isinstance(x["called_by"], list) else [x["called_by"]]
            rep.warn("LG4.未使用", ASSETS, f"{s(x.get('id'))}（{s(x.get('name'))}）は理由の区分が未使用なのに、呼ぶ元がある（{'・'.join(map(s, callers))}）。"
                                           "区分を直すか、呼ぶ元も移さないかを確かめる")
    for x in rows(spec, "not_restored"):
        if not has_reason(x):
            rep.warn("LG4.理由", SPEC, f"復元しない資産 {s(x.get('asset'))} に、{how}")
    check_spec(assets, spec, rep, limits(repo.root))
    for rel, doc in ((ASSETS, assets), (SPEC, spec)):
        for where, text in walk(doc, rel):
            if looks_like_code(text):
                rep.err("LG2", rel, f"{where} にソースの本文の形の行がある。業務の言葉の文にし、根拠は資産の ID と行の範囲で指す")
