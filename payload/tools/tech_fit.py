"""tech_fit — 選んだ技術（言語・枠組み・DB）が、選んだ置き場所で動くかを、公式の頁から作った対応の表と照らす。

  uv run python tools/tech_fit.py <命令> [--root 案件]
    check [--stage req|design]  技術スタックの原本（tech-stack.yaml）の fit の欄を照らす。段を書かなければ、設計の原本があれば設計、無ければ要件の案
    draft [--stage req|design]  fit の無い行の choice・version の文を読み、fit の下書きと読めない語を出す（原本は書き換えない）
    rfp <ファイル>…             RFP などの文（.md・.txt）から技術と置き場所の名前を読んで照らす。名前を読むだけなので、知らせるだけ
    recheck                     表の出典の頁を読み直し、引用した文が消えた行・頁の日付が変わった行を出す（外へつなぐ。表は書き換えない）

  結果は 4 つ: 使える / 条件つき / 使えない / 未確認。表に無い組・確かめた日の古い行は未確認で、使えると数えない。
  表   templates/standards/tech-fit.yaml（汎用版の標準）と docs/00-project/tech-fit.yaml（案件が自分で確かめた行。同じ形）
  止める・通すは fit の欄だけで決め、文から読んだ名前では決めない（文と fit が食い違いそうなときは知らせる）。
  止める物は、設計の段の「使えない」と fit の誤り。使えない組は、決定の記録（DC）の番号を fit.accept に書けば通す。
  要件の案か設計の確定の、どちらかの原本の先頭に fit_required: true があれば、fit の無い行も誤りにする。どちらにも無い案件（前の版から
  来た物）では、件数を知らせるだけ。外すときは両方を false にし、fit_off に理由と承認した人の名前を書く。
  凍結の検査には、全部の行の扱い（文・書いた番号・照らした結果・照らさない理由）を 1 行ずつ出す。推した知らせに漏れがあっても、人が見て分かる。
  spec_check は同じ照らしを TF1（設計の確定。凍結で止まる）と TF2（要件の案と、止めない知らせ）で出す。

終了コード: 0 = 止める物が無い・要件の案 / 1 = 設計の段に使えない組か fit の誤りがある / 2 = 走らせられない（原本や表が読めない）。
  recheck は 0 = 変わりなし / 4 = 見直す行があるか、未確認に落ちる期限が近い / 3 = 変わった行は無いが、読めない頁があった / 2 = 走らせられない
  （1 は使わない。Python が例外で落ちたときの値と区別するため）。
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import difflib
import html
import pathlib
import re
import sys
import unicodedata
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import person_name  # noqa: E402
import source_yaml as yaml  # noqa: E402

TABLE = "templates/standards/tech-fit.yaml"
OWN = "docs/00-project/tech-fit.yaml"
SOURCES = {"design": "docs/02-design/00-architecture/tech-stack.yaml", "req": "docs/01-requirements/03-system/tech-stack.yaml"}
DECISIONS = "docs/00-project/decisions.yaml"
SCHEMA = 1
OK, COND, NG, UNKNOWN = STATES = ("使える", "条件つき", "使えない", "未確認")
RUNS = ("言語", "枠組み")                     # 適合の試しの対象になる種類（案件の部品の技術）
EMBED = "組み込みDB"                          # アプリに入る DB。版を別に選ばない
KINDS = (*RUNS, "DB", EMBED)
OTHER = "other"                               # 表に無い技術・置き場所を表す番号。name に名前を書く
UNREAD = "読めなかった: "
GONE = ""                                      # 無くなった頁の中身
UNSEEN = "見ていない物: 使用許諾・アプリの大きさと実行時間（上限を出すだけで、比べない）・地域とデータの持ち出し"
SOON = 30                                     # 古くなる何日前から知らせるか
ROW_KEYS = {"tech", "at", "state", "versions", "min", "others", "beta", "condition", "checked", "evidence"}
TABLE_KEYS = {"schema", "stale_days", "near_days", "exact", "techs", "places", "rows"}
OWN_KEYS = {"schema", "techs", "places", "hosts", "rows"}
FIT_KEYS = ("tech", "at", "place", "name", "accept", "none")
MARK, OFF = "fit_required", "fit_off"          # 原本の先頭の欄: 全部の行に fit を求める印・外した理由と承認
OFF_KEYS = ("reason", "approved_by")
TBD = re.compile(r"(TBD|未定|未決)?", re.I)
NUMBER = re.compile(r"\d+(?:\.\d+)*")
VERSION = re.compile(r"v?(\d+(?:\.\d+)*)(?:\.x)?(?:\s*LTS)?", re.I)
AFTER = re.compile(r"\s*[(:]?\s*v?(\d+(?:\.\d+)*)", re.I)       # 名前のすぐ後ろの版
LOOSE = re.compile(r"(?:\.x)?\s*(?:以上|以降|以下|未満|より|または|もしくは|or\b|[〜~+<>^]|[/・、,-]\s*v?\d|か\s*v?\d)", re.I)   # 版が 1 つに決まらない書き方
WORD = re.compile(r"[A-Za-z][\w+#.]*(?:[ /-][A-Za-z0-9][\w+#.]*)*", re.A)
WRITTEN = re.compile(r"(?<![\d.])\d+(?:\.\d+)*")                # 文に出る番号
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")       # 改行と見られる字・端末の制御
PAGE_DATE = re.compile(r"last ?updated:\s*(\d{4}-\d{2}-\d{2})", re.I)


class TableError(Exception):
    """対応の表を使えない。where は、直すファイル。"""

    def __init__(self, text: str, where: str = TABLE):
        super().__init__(text)
        self.where = where


class CannotRun(Exception):
    """照らす物を読めない。"""


@dataclasses.dataclass(frozen=True)
class Hit:
    id: str
    kind: str            # techs / places
    version: str | None = None
    bare: bool = dataclasses.field(default=False, compare=False)     # 実行環境と違う番号を持つ名前（C# など）


@dataclasses.dataclass
class Result:
    tech: str
    version: str | None
    place: str | None
    state: str
    why: list[str]
    label: str
    row: dict | None = None
    rows: tuple = ()               # 元になった tech-stack.yaml の行
    accepted: str | None = None    # 通した決定の番号

    def text(self) -> str:
        return "。".join(self.why)


@dataclasses.dataclass
class Draft:
    id: str
    choice: str
    fit: dict | None
    unread: list[str]


def today_jst() -> datetime.date:
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()


def _list(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def _words(v) -> bool:
    """空でない文字だけの、空でない並びか。"""
    return isinstance(v, list) and bool(v) and all(isinstance(x, str) and x.strip() for x in v)


def _is_date(v) -> bool:
    return type(v) is datetime.date          # 時刻の付いた値は、日付と比べられない


def _under(version: str, key: str) -> bool:
    """版 version が、表の版 key の中か（点で区切って比べる。3.1 は 3.10 を含まない）。"""
    return version == key or version.startswith(key + ".")


def _older(a: str, b: str) -> bool:
    x, y = ([int(n) for n in v.split(".")] for v in (a, b))
    size = max(len(x), len(y))
    return x + [0] * (size - len(x)) < y + [0] * (size - len(y))


# ---------------------------------------------------------------- 対応の表の検査
def _quotes(e: dict) -> list:
    return _list(e.get("quote"))


def _evidence_errors(where: str, row: dict, today: datetime.date) -> list[str]:
    out = []
    if not isinstance(row.get("evidence"), list) or not row["evidence"]:
        out.append(f"{where}: evidence（公式の頁の url と quote の並び）が無い")
    for e in _list(row.get("evidence")):
        e = e if isinstance(e, dict) else {}
        if not isinstance(e.get("url"), str) or not _host(e["url"]):
            out.append(f"{where}: evidence の url が https の頁でない")
        if not _words(_quotes(e)):
            out.append(f"{where}: evidence の quote（根拠の文の写し）が無い")
        if e.get("page") is not None and not _is_date(e["page"]):
            out.append(f"{where}: evidence の page（頁の更新日）が日付でない")
    if not _is_date(row.get("checked")) or row["checked"] > today:
        out.append(f"{where}: checked（確かめた日。今日まで。時刻は書かない）が無いか、先の日")
    return out


def _host(url: str) -> str:
    """頁の持ち主が分かる所まで。GitHub は誰でも置けるので、持ち主の名前まで見る。https でなければ空。"""
    try:
        u = urllib.parse.urlsplit(url)
        host = u.hostname or ""
    except ValueError:
        return ""
    if u.scheme != "https" or "." not in host:
        return ""
    owner = u.path.strip("/").split("/")[0].lower()
    return f"{host}/{owner}" if host in ("github.com", "raw.githubusercontent.com") else host


def _names_errors(techs: dict, places: dict, today: datetime.date) -> list[str]:
    """techs と places の形。"""
    out = []
    for kind, group in (("techs", techs), ("places", places)):
        for key, v in group.items():
            where = f"{kind}.{key}"
            if not isinstance(key, str) or not isinstance(v, dict):
                out.append(f"{where}: 番号（文字）: {{name: …, names: […]}} の形でない")
                continue
            if key == OTHER or "@" in key:
                out.append(f"{where}: {OTHER} と @ の付く番号は使えない（{OTHER} は、表に無い物を表す）")
            if not isinstance(v.get("name"), str) or not v["name"].strip():
                out.append(f"{where}: name が無い")
            for k, needed in (("names", True), ("bare", False), ("ignore", False)):
                if (needed or v.get(k) is not None) and not (_words(v.get(k)) and all(_chunks(n) for n in v[k])):
                    out.append(f"{where}: {k} は、名前の並びで書く")
            if kind == "techs":
                base = v.get("language")
                if v.get("kind") not in KINDS:
                    out.append(f"{where}: kind は {'・'.join(KINDS)} のどれか")
                elif (v["kind"] == "枠組み") != (base is not None):
                    out.append(f"{where}: language（土台の言語）は、枠組みにだけ、必ず書く")
                elif base is not None and not (isinstance(base, str) and isinstance(techs.get(base), dict) and techs[base].get("kind") == "言語"):
                    out.append(f"{where}: language の {base} が、techs の言語に無い")
                continue
            members = v.get("members")
            if members is not None:
                if not _words(members) or any(not isinstance(places.get(m), dict) or places[m].get("members") is not None for m in members):
                    out.append(f"{where}: members は、まとめでない置き場所の番号の並びで書く")
            elif not _words(v.get("checks")) or set(v["checks"]) - set(KINDS) or not isinstance(v.get("docs"), str) or not _host(v["docs"]):
                out.append(f"{where}: checks（{'・'.join(KINDS)} の並び）と docs（https の頁）が要る")
            if v.get("also") is not None and not (_words(v["also"]) and all(a in places for a in v["also"])):
                out.append(f"{where}: also は、置き場所の番号の並びで書く")
            if v.get("notes") is not None and not isinstance(v["notes"], list):
                out.append(f"{where}: notes は並びで書く")
                continue
            for n in v.get("notes") or []:
                if not isinstance(n, dict) or not isinstance(n.get("text"), str) or not n["text"].strip():
                    out.append(f"{where}.notes: text が無い")
                else:
                    out += _evidence_errors(f"{where}.notes", n, today)
    return out


def _row_errors(rows, techs: dict, places: dict, today: datetime.date, keys: set) -> list[str]:
    if not isinstance(rows, list):
        return ["rows は並びで書く"]
    out, seen = [], set()
    for n, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            out.append(f"rows の {n} 行目: {{tech: …, at: …, state: …}} の形でない")
            continue
        tech, at, where = str(r.get("tech")), str(r.get("at")), f"{r.get('tech')} × {r.get('at')}"
        out += [f"{where}: 知らない欄 {k}" for k in r if k not in keys]
        if tech not in techs:
            out.append(f"{where}: tech が techs に無い")
        if at not in places or places[at].get("members"):
            out.append(f"{where}: at が places に無いか、まとめの置き場所")
        if (tech, at) in seen:
            out.append(f"{where}: 同じ組が 2 行ある")
        seen.add((tech, at))
        state = r.get("state")
        if state not in list(STATES) or r.get("others", UNKNOWN) not in [UNKNOWN, NG]:
            out.append(f"{where}: state は {'・'.join(STATES)}、others は {UNKNOWN}・{NG} のどれか")
        if not isinstance(r.get("beta", False), bool):
            out.append(f"{where}: beta は true か false")
        if r.get("beta") and state == OK:
            out.append(f"{where}: ベータの物を「{OK}」にしている（{COND}にする）")
        if r.get("condition") is not None and not (isinstance(r["condition"], str) and r["condition"].strip()):
            out.append(f"{where}: condition は文字で書く")
        if state in (COND, NG) and not r.get("condition"):
            out.append(f"{where}: {state}なのに condition が無い")
        for k in ("versions", "min"):
            if not isinstance(r.get(k) or {}, dict) or r.get(k) in ([], "", 0, False):
                out.append(f"{where}: {k} は {{…: …}} の形で書く")
        for v, until in r["versions"].items() if isinstance(r.get("versions"), dict) else ():
            if not isinstance(v, str) or not NUMBER.fullmatch(v):
                out.append(f"{where}: 版 {v} に引用符が無いか、数字と点の版でない")
            if until is not None and not _is_date(until):
                out.append(f"{where}: 版 {v} の期限が日付でない")
        for t, v in r["min"].items() if isinstance(r.get("min"), dict) else ():
            if t not in [tech, (techs.get(tech) or {}).get("language")] or not isinstance(v, str) or not NUMBER.fullmatch(v):
                out.append(f"{where}: min は {{その技術か土台の言語の番号: \"最低の版\"}} の形で、版を引用符で囲む")
        if "decision" in r and not (isinstance(r["decision"], str) and r["decision"].strip()):
            out.append(f"{where}: decision は決定の番号（DC-NNN）で書く")
        out += _evidence_errors(where, r, today)
    return out


def table_errors(data, today: datetime.date) -> list[str]:
    """標準の表の誤り。"""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or isinstance(data["schema"], bool):
        return [f"schema が {data.get('schema') if isinstance(data, dict) else 'ない'}。この道具が読めるのは {SCHEMA}"]
    out = [f"知らない欄 {k}" for k in data if k not in TABLE_KEYS]
    out += [f"{k} は 1 以上の日数で書く" for k in ("stale_days", "near_days") if type(data.get(k)) is not int or data[k] < 1]
    out += [f"{k} は {{番号: …}} の形で書く" for k in ("techs", "places") if not isinstance(data.get(k), dict) or not data[k]]
    if out:
        return out
    out = _names_errors(data["techs"], data["places"], today)
    if out:
        return out
    names = {n for g in ("techs", "places") for v in data[g].values() for n in v["names"]}
    exact = data.get("exact")
    if exact is not None and not (_words(exact) and set(exact) <= names):
        out.append("exact は、names にある名前の並びで書く")
    return out + _row_errors(data.get("rows"), data["techs"], data["places"], today, ROW_KEYS)


def _own_errors(own, std: dict, today: datetime.date) -> list[str]:
    """案件の表の誤り。標準より厳しく、頁のホスト・引用の中身・公式の「使えない」を弱めていないかも見る。"""
    if not isinstance(own, dict):
        return ["欄の組（rows: …）でない"]
    out = [f"知らない欄 {k}（書けるのは {'・'.join(sorted(OWN_KEYS))}）" for k in own if k not in OWN_KEYS]
    if own.get("schema", SCHEMA) != SCHEMA:
        out.append(f"schema が {own['schema']}。この道具が読めるのは {SCHEMA}")
    out += [f"{k} は {{番号: …}} の形で書く" for k in ("techs", "places") if not isinstance(own.get(k) or {}, dict) or own.get(k) in ([], "", 0, False)]
    if own.get("hosts") is not None and not _words(own["hosts"]):
        out.append("hosts は、公式の頁のホストの名前の並びで書く")
    if out:
        return out
    techs, places = own.get("techs") or {}, own.get("places") or {}
    out = [f"{k}.{x} は標準の表にある" for k, v in (("techs", techs), ("places", places)) for x in v if x in std[k]]
    techs, places = {**techs, **std["techs"]}, {**places, **std["places"]}
    out += _names_errors(techs, places, today)
    if out:
        return out
    rows = own.get("rows") if own.get("rows") is not None else []
    out = _row_errors(rows, techs, places, today, ROW_KEYS | {"decision"})
    if out:
        return out
    told = [e["url"] for r in std["rows"] for e in r["evidence"]] + [p["docs"] for p in std["places"].values() if p.get("docs")]
    hosts = {_host(u) for u in told} | {h.lower() for h in own.get("hosts") or []}
    rules = {(r["tech"], r["at"]): r for r in std["rows"]}
    for r in rows:
        where = f"{r['tech']} × {r['at']}"
        out += [f"{where}: {_host(e['url'])} は、標準の表に出てくる公式の頁のホストでない。ほかの公式の頁なら、hosts にホストの名前を書く"
                for e in r["evidence"] if _host(e["url"]) not in hosts]
        text = " ".join(q for e in r["evidence"] for q in _quotes(e))
        names = [techs[r["tech"]]["name"], *techs[r["tech"]]["names"], *(r.get("versions") or {})]
        if len(text) < 20:
            out.append(f"{where}: 引用（quote）が短い。20 字以上、根拠と分かる所まで写す")
        elif not any(n.lower() in text.lower() for n in names):
            out.append(f"{where}: 引用（quote）に、技術の名前も版も無い")
        if _weakens(r, rules.get((r["tech"], r["at"]))) and not r.get("decision"):
            out.append(f"{where}: 標準の表（公式の頁）の「{NG}」を弱めている。決定の記録を起こし、decision に番号（DC-NNN）を書く")
    return out


def _weakens(own: dict, std: dict | None) -> bool:
    """案件の行が、標準の「使えない」を使えるか未確認に変えるか。"""
    if not std or own["state"] == NG:
        return False
    return std["state"] == NG or std.get("others") == NG and (
        own.get("others") != NG or any(not any(_under(v, k) for k in std["versions"]) for v in own.get("versions") or {}))


# ---------------------------------------------------------------- 対応の表
def _chunks(name: str) -> list[str]:
    return [x for x in re.split(r"[ .\-]+", name) if x]


def _pattern(name: str, exact: bool) -> str:
    """名前の、大小・空白・点・ハイフンの揺れを吸う形。普通の語と重なる名前（exact）は、大小が同じか、すぐ後ろに版があるときだけ。"""
    body = (r"\." if name.startswith(".") else "") + r"[ .\-_]*".join(re.escape(x) for x in _chunks(name))
    return rf"(?-i:{body})|{body}(?= *v?\d)" if exact else body


class Table:
    def __init__(self, data: dict, today: datetime.date, own: dict | None = None):
        self.today = today
        errors = table_errors(data, today)
        if errors:
            raise TableError("対応の表の誤り:\n  " + "\n  ".join(errors), TABLE)
        self.own: dict[tuple, dict] = {}
        self.eased: set[tuple] = set()               # 案件の行が、公式の「使えない」を弱めた組
        self.data = {**data, "techs": dict(data["techs"]), "places": dict(data["places"]), "rows": list(data["rows"])}
        self.rows = {(r["tech"], r["at"]): r for r in data["rows"]}
        if own is not None:
            errors = _own_errors(own, data, today)
            if errors:
                raise TableError(f"案件の対応の表（{OWN}）の誤り:\n  " + "\n  ".join(errors), OWN)
            for k in ("techs", "places"):
                self.data[k].update(own.get(k) or {})
            self.own = {(r["tech"], r["at"]): r for r in own.get("rows") or []}
            self.eased = {k for k, r in self.own.items() if _weakens(r, self.rows.get(k))}
            self.rows.update(self.own)                # 案件が確かめた行が勝つ
        names = []
        for kind in ("techs", "places"):
            for key, v in self.data[kind].items():
                names += [(n, Hit(key, kind)) for n in v["names"]] + [(n, Hit(key, kind, bare=True)) for n in v.get("bare") or []]
                names += [(n, None) for n in v.get("ignore") or []]
        names.sort(key=lambda x: -len(x[0]))           # 長い名前から当てる（JavaScript を Java と読まない）
        exact = set(data.get("exact") or [])
        self._hits = [h for _, h in names]
        self._any = re.compile("(?<![A-Za-z0-9])(?:" + "|".join(f"({_pattern(n, n in exact)})" for n, _ in names) + ")(?![A-Za-z])", re.I)

    def name(self, kind: str, key: str) -> str:
        return self.data[kind][key]["name"]

    def label(self, tech: str, version: str | None, place: str | None) -> str:
        return f"{self.name('techs', tech)}{' ' + version if version else ''} × {self.name('places', place) if place else '（置き場所が無い）'}"

    # ---- 文の読み取り（下書きと知らせだけに使う。止める・通すには使わない）
    def scan(self, text) -> list[tuple[int, int, Hit | None]]:
        """名前の出る所（始まり・終わり・読んだ物）。text は NFKC にした文。"""
        out = []
        for m in self._any.finditer(text):
            hit, end = self._hits[m.lastindex - 1], m.end()
            v = AFTER.match(text, end) if hit and hit.kind == "techs" and not hit.bare else None
            if v and not LOOSE.match(text, v.end()):
                hit, end = dataclasses.replace(hit, version=v.group(1)), v.end()
            out.append((m.start(), end, hit))
        return out

    def read(self, text) -> list[Hit]:
        """文に出る技術と置き場所の名前を、書いた順に返す。後ろに、1 つに決まる版があれば一緒に読む。"""
        hits = list(dict.fromkeys(h for *_, h in self.scan(_nfkc(text)) if h))
        told = {h.id for h in hits if h.version}
        return [h for h in hits if h.version or h.id not in told]

    # ---- 1 つの組
    def judge(self, tech: str, version: str | None, place: str, bases: tuple = ()) -> Result:
        """技術 1 つ × 置き場所 1 つ。bases は、一緒に動かす土台の言語の版。"""
        if self.data["places"][place].get("members"):
            return self._group(tech, version, place, bases)
        row, label = self.rows.get((tech, place)), self.label(tech, version, place)
        if row is None:
            return Result(tech, version, place, UNKNOWN, self._no_row(tech, place), label)
        state, why = row["state"], [row["condition"]] if row.get("condition") else []
        if row.get("beta"):
            why.append("ベータの機能")
        old = (self.today - row["checked"]).days > self.data["stale_days"]
        if old:
            why.append(f"確かめた日（{row['checked']}）が古い。頁を読み直す")
        if state != NG:
            state, more = self._version(row, version, state)
            why += more
            if state != UNKNOWN and version is not None:
                state, more = self._base(row, bases, state)
                why += more
            if old:                              # 「ほかの版は使えない」も、新しい版が出ていれば外れる
                state = UNKNOWN
        return Result(tech, version, place, state, why, label, row)

    def _version(self, row: dict, version: str | None, state: str) -> tuple[str, list[str]]:
        known, least = row.get("versions") or {}, (row.get("min") or {}).get(row["tech"])
        shown = "・".join(known)
        if version is None:
            if self.data["techs"][row["tech"]]["kind"] == EMBED:
                return state, []
            return COND, [f"版を決める（表にある版: {shown}）" if known else "版を決める"]
        if least and least != version and _under(least, version):
            return COND, [f"細かい版まで決める（{least} 以上が要る）"]
        if least and _older(version, least):
            return COND, [f"{least} 以上が要る（書いてある版は {version}）"]
        if not known:
            return (state, []) if least else (COND, [f"頁に版の条件が無いので、版 {version} は照らしていない"])
        key = next((k for k in known if _under(version, k)), None)
        if key is None:
            near = [k for k in known if _under(k, version)]
            if near:
                return COND, [f"細かい版まで決める（{'・'.join(near)}）"]
            return row.get("others", UNKNOWN), [f"版 {version} は表に無い（表にある版: {shown}）"]
        until = known[key]
        if until and until <= self.today:
            return COND, [f"版 {key} は期限（{until}）を過ぎている"]
        if until and (until - self.today).days <= self.data["near_days"]:
            return COND, [f"版 {key} の期限（{until}）が近い"]
        return state, [f"版 {key} の期限は {until}"] if until else []

    def _base(self, row: dict, bases: tuple, state: str) -> tuple[str, list[str]]:
        """枠組みが求める、土台の言語の最低の版。言語の版がどれも古ければ、その枠組みは動かない。"""
        base = self.data["techs"][row["tech"]].get("language")
        least = (row.get("min") or {}).get(base)
        if state == NG or not least:
            return state, []
        need = f"土台の {self.name('techs', base)} は {least} 以上が要る"
        if not bases:
            return COND, [f"{need}。{self.name('techs', base)} の版が書かれていない"]
        low = [b for b in bases if _older(b, least) and not _under(least, b)]
        if len(low) == len(bases):
            return NG, [f"{need}（書いてある版は {'・'.join(low)}）"]
        if low or any(b != least and _under(least, b) for b in bases):
            return COND, [f"{need}（書いてある版は {'・'.join(bases)}）。どの版で動かすかを、同じ行の tech に並べて書く"]
        return state, []

    def _no_row(self, tech: str, place: str) -> list[str]:
        why = [f"表に無い。確かめる頁: {self.data['places'][place]['docs']}"]
        base = self.data["techs"][tech].get("language")
        if base and (base, place) in self.rows:
            b = self.judge(base, None, place)
            why.append(f"土台の {self.name('techs', base)} は「{b.state}」（{b.text()}）" if b.why else f"土台の {self.name('techs', base)} は「{b.state}」")
        return why

    def _group(self, tech, version, place, bases) -> Result:
        each = [self.judge(tech, version, m, bases) for m in self.data["places"][place]["members"] if self.checks(m, self.data["techs"][tech]["kind"])]
        states = {r.state for r in each}
        state = UNKNOWN if not states else states.pop() if len(states) == 1 else COND if states & {OK, COND} else UNKNOWN
        head = "サービスを決めていない" if len({r.state for r in each}) == 1 else "サービスによる"
        parts = [f"{self.name('places', r.place)} は「{r.state}」{'（' + r.text() + '）' if r.why else ''}" for r in each]
        return Result(tech, version, place, state, [f"{head}: " + "、".join(parts)], self.label(tech, version, place))

    def checks(self, place: str, kind: str) -> bool:
        """その置き場所が、その種類の技術と照らす相手か。"""
        v = self.data["places"][place]
        return any(kind in self.data["places"][m]["checks"] for m in v["members"]) if v.get("members") else kind in v["checks"]

    def is_db(self, place: str) -> bool:
        """DB だけの置き場所（言語は、動かすのでなくつなぐ側になる）。"""
        return not self.checks(place, "枠組み")


def _nfkc(text) -> str:
    return unicodedata.normalize("NFKC", "" if text is None else str(text))


def load(root: pathlib.Path, today: datetime.date) -> Table:
    def one(p, where):
        try:
            return yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            raise TableError(f"{where} を読めない: {str(e).splitlines()[0]}", where) from e
    std = root / TABLE
    std = std if std.exists() else pathlib.Path(__file__).resolve().parent.parent / TABLE
    data = one(std, TABLE)
    if not (root / OWN).exists():
        return Table(data, today)
    own = one(root / OWN, OWN)
    return Table(data, today, {} if own is None else own)


# ---------------------------------------------------------------- 技術スタックの原本
@dataclasses.dataclass
class Use:
    """1 行の技術 1 つ。"""
    tech: str
    version: str | None = None
    rows: tuple = ()
    on: tuple = ()                 # at の置き場所
    away: tuple = ()               # at に書いた、表に無い置き場所の名前
    accept: dict = dataclasses.field(default_factory=dict)
    name: str = ""                 # 表に無い技術の名前
    spots: list = dataclasses.field(default_factory=list)


class Report:
    def __init__(self, table: Table):
        self.table, self.required = table, False     # required: fit の無い行を誤りにする案件か
        self.results: list[Result] = []
        self.places: list[tuple[str, str]] = []      # (行の番号, 置き場所)
        self.away: list[tuple[str, str]] = []        # (行の番号, 表に無い置き場所の名前)
        self.nones: list[tuple[str, str]] = []       # (行の番号, 照らさない理由)
        self.rows: list[str] = []                    # 行ごとの扱い。fit の無い行も、1 行ずつ
        self.missing: list[str] = []                 # fit の無い行の番号
        self.problems: list[str] = []                # 欄の誤り。設計の段で止める
        self.notices: list[str] = []                 # 止めない知らせ

    def stops(self) -> list[Result]:
        return [r for r in self.results if r.state == NG and not r.accepted]

    def summary(self) -> str:
        """照らした組の数と、条件つき・未確認の名前。凍結の時にも出す。"""
        pairs = sum(r.tech != OTHER and r.place not in (None, OTHER) for r in self.results)
        out = [f"照らした組 {pairs} 件" + ("" if pairs else "（技術と置き場所の組を 1 つも照らしていない）")]
        for state in (NG, COND, UNKNOWN, OK):
            names = list(dict.fromkeys(r.label for r in self.results if r.state == state))
            if names:
                out.append(f"{state} {len(names)} 件" + ("" if state == OK else f"（{'、'.join(names)}）"))
        if self.nones:
            out.append(f"照らさない行 {len(self.nones)} 件（{'・'.join(i for i, _ in self.nones)}）")
        return "・".join(out)

    def text(self) -> str:
        out = []
        for state in (NG, COND, UNKNOWN, OK):
            rows = [r for r in self.results if r.state == state]
            if rows:
                out.append(f"{state}（{len(rows)} 件）")
            for r in rows:
                ids = f"{'・'.join(r.rows)}  " if r.rows else ""
                out.append(f"  {ids}{r.label}" + (f": {r.text()}" if r.why else ""))
                if r.accepted:
                    out.append(f"    決定 {r.accepted} で通した")
                if r.row:
                    own = "案件が確かめた行。" if (r.tech, r.place) in self.table.own else ""
                    urls = "・".join(dict.fromkeys(e["url"] for e in r.row["evidence"]))
                    out.append(f"    {own}根拠: {urls}（{r.row['checked']} に確かめた）")
        if self.rows:
            out += ["行ごとの扱い（文と、書いた番号を見比べる）", *(f"  {r}" for r in self.rows)]
        notes = [(p, n) for p in dict.fromkeys(self._shown_places()) for n in self.table.data["places"][p].get("notes") or []]
        if notes:
            out.append("置き場所の注意（組によらない）")
        for p, n in notes:
            old = "古い注意。頁を読み直す。" if (self.table.today - n["checked"]).days > self.table.data["stale_days"] else ""
            out.append(f"  {self.table.name('places', p)}: {old}{n['text']}（{n['evidence'][0]['url']}・{n['checked']}）")
        if any(r.state == UNKNOWN for r in self.results):
            out.append(f"未確認の確かめ方: (1) 上の頁で、技術の名前と版を探す (2) 見つけた文・URL・日付を {OWN} の rows に書く（形は {TABLE} と同じ） "
                       "(3) もう一度打つ。頁に無ければ、小さな物を実際に置いて動かし、結果を決定の記録に残す")
        out += [f"知らせ: {n}" for n in self.notices] + [f"欄の誤り: {p}" for p in self.problems]
        return "\n".join([*out, *([UNSEEN] if self.results else []), self.summary()])

    def _shown_places(self):
        for _, p in self.places:
            yield from self.table.data["places"][p].get("members") or [p]


def _read_fit(rid: str, fit, rep: Report) -> list[Use]:
    """1 行の fit を読む。決まった形から外れた物は、推さずに誤りにする。"""
    t = rep.table

    def bad(text):
        rep.problems.append(f"{rid}: {text}")
    if fit is None or fit == {} or fit == []:
        bad("fit が空。tech（技術）・place（置き場所）・none（どちらでもない理由）のどれかを書く")
        return []
    if not isinstance(fit, dict):
        bad("fit は {tech: [java@21], at: [aws-ecs]} の形で書く")
        return []
    for k in fit:
        if k not in FIT_KEYS:
            bad(f"fit に知らない欄 {k}（書けるのは {'・'.join(FIT_KEYS)}）")
    if "none" in fit:
        more = [str(k) for k in fit if k != "none" and k in FIT_KEYS]
        why = fit["none"]
        if more:
            bad(f"fit の none と一緒に書けない欄: {'・'.join(more)}")
        elif not isinstance(why, str) or TBD.fullmatch(why.strip()):
            bad("fit の none に理由が無い。技術でも置き場所でもない理由を書く")
        else:
            rep.nones.append((rid, why.strip()))
        return []
    if "tech" not in fit and ("place" not in fit or "at" in fit or "accept" in fit):
        bad("fit に tech が無い。技術の行は tech: [番号@版]、置き場所の行は place、どちらでもない行は none に理由を書く")
    name = fit.get("name")
    named = isinstance(name, str) and bool(name.strip())
    asked = False

    def values(key, kind):
        """（番号, 後ろの版の文字か None）を返す。"""
        nonlocal asked
        if key not in fit:
            return
        if not _words(fit[key]):
            bad(f"fit の {key} は並びで、中身を文字で書く（{key}: [{'java@21' if key == 'tech' else 'aws-ecs'}]）")
            return
        for x in dict.fromkeys(v.strip() for v in fit[key]):
            i, at, v = x.partition("@") if key == "tech" else (x, "", "")
            if i == OTHER:
                asked = True
                if at:
                    bad(f"fit の {key} の {OTHER} に版は書けない。name に「名前と版」を書く")
                elif named:
                    yield i, None
            elif i not in t.data[kind]:
                near = [h.id for h in t.read(i) if h.kind == kind]
                bad(f"fit の {key} の {x} が対応の表に無い" + (f"（{near[0]} のことか）" if near else f"。番号は {TABLE} の {kind}。表に無い物は {OTHER} と name で書く"))
            else:
                yield i, v if at else None
    techs = []
    for i, v in values("tech", "techs"):
        if v is not None and not NUMBER.fullmatch(v):
            bad(f"fit の tech の {i}@{v} は、版が 1 つに決まっていない。数字と点だけで書く（{i}@21 の形。範囲・「または」・latest は書けない）")
            continue
        if v is None and i != OTHER and t.data["techs"][i]["kind"] != EMBED:
            bad(f"fit の tech の {i} に版が無い。{i}@版 の形で、1 つに決めて書く")
        techs.append((i, v))
    at, place = [i for i, _ in values("at", "places")], [i for i, _ in values("place", "places")]
    if asked and not named:
        bad(f"fit に {OTHER} を書いたときは、name に表に無い物の名前を書く")
    if "name" in fit and not asked:
        bad(f"fit の name は、{OTHER} を書いたときだけ使う")
    rep.places += [(rid, p) for p in dict.fromkeys([*place, *at]) if p != OTHER]
    away = (name.strip(),) if OTHER in at else ()
    rep.away += [(rid, name.strip())] if OTHER in [*place, *at] else []
    accept = _read_accept(fit, t, bad)
    return [Use(i, v, (rid,), tuple(p for p in at if p != OTHER), away, accept, name.strip() if i == OTHER else "") for i, v in techs]


def _read_accept(fit: dict, t: Table, bad) -> dict:
    out = {}
    if "accept" in fit and not (isinstance(fit["accept"], list) and fit["accept"]):
        bad("fit の accept は並びで書く（accept: [{tech: 技術, at: 置き場所, decision: DC-NNN}]）")
        return out
    for a in fit.get("accept") or []:
        if not isinstance(a, dict) or set(a) != {"tech", "at", "decision"} or not all(isinstance(v, str) and v.strip() for v in a.values()):
            bad("fit の accept は {tech: 技術, at: 置き場所, decision: DC-NNN} の形で書く（技術に版は付けない）")
        elif a["tech"] not in t.data["techs"] or a["at"] not in t.data["places"]:
            bad(f"fit の accept の {a['tech']} × {a['at']} が対応の表に無い")
        else:
            out[a["tech"], a["at"]] = a["decision"].strip()
    return out


def _decisions(source) -> tuple[set[str], set[str]]:
    """（決定の番号, 後の決定が取り消した番号）。"""
    data = source() if callable(source) else source
    if data is not None and not isinstance(data, dict):
        raise CannotRun(f"{DECISIONS} の形が違う（items: の付いた欄の組でない）")
    rows = [d for d in _list((data or {}).get("items")) if isinstance(d, dict)]
    return {str(d.get("id")) for d in rows}, {str(x) for d in rows for x in _list(d.get("supersedes"))}


def _check_decisions(rep: Report, uses: list[Use], source) -> None:
    """通す根拠の決定が、在って生きているか。決定を使わない案件では、決定の記録を読まない。"""
    asked = [(f"{u.rows[0]}: fit の accept", u.accept, pair) for u in uses for pair in u.accept]
    asked += [(f"{OWN} の {r['tech']} × {r['at']}", None, r["decision"]) for r in rep.table.own.values() if r.get("decision")]
    if not asked:
        return
    try:
        told, dead = _decisions(source)
    except CannotRun as e:
        rep.problems.append(str(e))
        for u in uses:
            u.accept.clear()
        return
    for who, accept, key in asked:
        dc = accept.get(key) if accept is not None else key
        if dc is None or dc in told - dead:
            continue
        text = f"{who} の {dc} は" + ("、後の決定で取り消されている" if dc in told else f"決定の記録（{DECISIONS}）に無い")
        if text not in rep.problems:
            rep.problems.append(text)
        if accept is not None:
            del accept[key]


def _places_for(t: Table, kind: str, places) -> list[str]:
    """その種類の技術を照らす置き場所。個別のサービスが書いてあれば、まとめの名前（AWS など）は外す。"""
    fit = [p for p in dict.fromkeys(places) if t.checks(p, kind)]
    here = set(places)
    return [p for p in fit if not here & {*(t.data["places"][p].get("members") or []), *(t.data["places"][p].get("also") or [])}]


def _spots(rep: Report, u: Use) -> tuple[list[str], list[str], list[str]]:
    """その技術を照らす（置き場所, 表に無い置き場所の名前, 書いてあるが表が扱わない置き場所）。at があれば、それだけを見る。"""
    t, kind = rep.table, rep.table.data["techs"][u.tech]["kind"]
    every = _places_for(t, kind, [p for _, p in rep.places])
    if not u.on and not u.away:
        return every, list(dict.fromkeys(n for _, n in rep.away)), []
    here = _places_for(t, kind, u.on)
    odd = [] if here else list(u.on)
    if kind in RUNS:                       # at は動かす場所とつなぐ DB を別々に絞る。動かす場所だけを書いても、DB の照らしを落とさない
        for db in (False, True):
            if not any(t.is_db(p) is db for p in here) and (db or not u.away):
                here = here + [p for p in every if t.is_db(p) is db]
    return here, list(u.away), odd


def _pair(rep: Report, uses: list[Use], conform: dict | None) -> None:
    t = rep.table
    others, uses = [u for u in uses if u.tech == OTHER], [u for u in uses if u.tech != OTHER]
    have = {u.tech for u in uses}
    for u in list(uses):                       # 枠組みだけを書いた案件は、土台の言語も照らす
        base = t.data["techs"][u.tech].get("language")
        if base and base not in have and not any((x.tech, x.on, x.away) == (base, u.on, u.away) for x in uses):
            uses.append(Use(base, None, u.rows, u.on, u.away, u.accept))
    used = set()
    for u in uses:
        u.spots = _spots(rep, u)
    for u in uses:
        here, away, odd = u.spots
        kind, base = t.data["techs"][u.tech]["kind"], t.data["techs"][u.tech].get("language")
        label = t.label(u.tech, u.version, None).split(" × ")[0]
        for p in here:
            langs = [x for x in uses if x.tech == base and x.version]
            bases = [x.version for x in langs if set(x.rows) & set(u.rows)] or [x.version for x in langs if p in x.spots[0]]
            r = t.judge(u.tech, u.version, p, tuple(dict.fromkeys(bases)))
            r.rows = u.rows
            if r.state == NG:
                r.accepted = u.accept.get((u.tech, p))
                used |= {(i, u.tech, p) for i in u.rows}
            if conform is not None and r.state == OK and kind in RUNS and not t.is_db(p):
                _conform(r, conform)
            rep.results.append(r)
        rep.results += [Result(u.tech, u.version, OTHER, UNKNOWN, ["表に無い置き場所。その置き場所の公式の頁で確かめる"], f"{label} × {n}", rows=u.rows) for n in away]
        rep.results += [Result(u.tech, u.version, p, UNKNOWN, [f"この置き場所に{kind}を置く組は、表が扱わない"], t.label(u.tech, u.version, p), rows=u.rows) for p in odd]
        if not here and not away and not odd:
            rep.results.append(Result(u.tech, u.version, None, UNKNOWN, ["どこに置くかが、技術スタックに書かれていない"], t.label(u.tech, u.version, None), rows=u.rows))
    for u in others:
        rep.results.append(Result(OTHER, None, None, UNKNOWN, ["表に無い技術。置き場所の公式の頁で確かめる"], u.name, rows=u.rows))
    extra = dict.fromkeys((i, *pair) for u in [*uses, *others] for pair in u.accept for i in u.rows if (i, *pair) not in used)
    rep.notices += [f"{i}: fit の accept の {tech} × {at} は、この行の使えない組でない（書いてあっても何も通さない）" for i, tech, at in extra]


def _conform(r: Result, conform: dict) -> None:
    """使えるには、公式の頁の根拠と、適合の試し（守りがその部品で効くかの試し）の合格の両方が要る。"""
    got = [conform.get(i) for i in r.rows]
    if not got or not all(got):
        r.state = COND
        r.why.insert(0, "適合の試しに落ちている" if False in got else "公式の頁では使える。適合の試しの合格の記録がまだ無い")


def _versions_differ(rep: Report, item: dict, rid: str, mine: list[Use]) -> None:
    """fit の版が、choice・version の文に出る番号のどれとも合わないときに知らせる。名前は読まない（名前の読み違いで黙らないため）。"""
    text = " ".join(str(item[k]) for k in ("choice", "version") if item.get(k) is not None)
    told = WRITTEN.findall(_nfkc(text))
    out = [f"{u.tech}@{u.version}" for u in mine if u.version and told and not any(_under(n, u.version) or _under(u.version, n) for n in told)]
    if out:
        rep.notices.append(f"{rid}: fit の {'・'.join(out)} の版が、文「{_line(text)}」に出てこない")


def _line(value) -> str:
    """改行と制御文字を空白にして 1 行にする。切らない（後ろにある技術の名前や版が、見えないまま通るため）。"""
    return CONTROL.sub(" ", str(value)).strip()


def _row_line(rep: Report, item: dict, rid: str) -> str:
    """1 行の扱い。文の読み取りを使わず、書いてある物と結果だけを並べる。"""
    head = f"{rid}「{_line(item.get('choice'))}」" + (f"・版「{_line(item['version'])}」" if item.get("version") is not None else "") + " → "
    if "fit" not in item:
        return head + "fit が無い。照らしていない"
    fit = item["fit"] if isinstance(item["fit"], dict) else {}
    out = []
    if "none" in fit:
        out.append(f"照らさない: {_line(fit['none'])}")
    if fit.get("name"):
        out.append(f"表に無い: {_line(fit['name'])}")
    for key, label in (("tech", "技術"), ("at", "置く場所"), ("place", "置き場所")):
        if fit.get(key):
            out.append(f"{label} {_line('・'.join(str(x) for x in _list(fit[key])))}")
    for state in (NG, COND, UNKNOWN, OK):
        names = [r.label + (f"。決定 {r.accepted} で通した" if r.accepted else "") for r in rep.results if rid in r.rows and r.state == state]
        if names:
            out.append(f"{state}（{'、'.join(names)}）")
    if any(p.startswith(f"{rid}: ") for p in rep.problems):
        out.append("fit の誤りがある")
    return head + "・".join(out)


def _mismatch(rep: Report, item: dict, rid: str, uses: list[Use]) -> None:
    """文（choice・version・name・none の理由）に出る表の名前が、fit に無いときに知らせる（読み違いもあるので、止めない）。"""
    t = rep.table
    mine = {p for i, p in rep.places if i == rid}
    places = mine or {p for _, p in rep.places}
    out = []
    fit = item["fit"] if isinstance(item["fit"], dict) else {}
    texts = (item.get("choice"), item.get("version"), fit.get("name"), fit.get("none"))
    for h in {h.id: h for text in texts for h in t.read(text)}.values():
        name = t.name(h.kind, h.id)
        if h.kind == "places":
            v = t.data["places"][h.id]
            if not places & {h.id, *(v.get("members") or []), *(v.get("also") or [])}:
                out.append(name)
            continue
        if not any(u.tech == h.id for u in uses):
            out.append(name)
    if out:
        rep.notices.append(f"{rid}: 文に出る {'・'.join(dict.fromkeys(out))} が、fit に無い。使う物なら fit に足す（使わない物ならこのままでよい）")


def _live(doc) -> list[tuple[str, dict]]:
    """照らす行（番号, 行）。削除にした行は外す。"""
    return [(str(i.get("id") or "?"), i) for i in _list(doc.get("items")) if isinstance(i, dict) and str(i.get("status") or "").strip() != "削除"]


def _like_mark(key) -> bool:
    """印（fit_required・fit_off）か、それに似た名前か。"""
    k = str(key).lower()
    return k.startswith("fit") or "fit" in re.split(r"[^a-z]+", k) or difflib.SequenceMatcher(None, k, MARK).ratio() > 0.8


def _marks(rep: Report, docs: list[dict]) -> None:
    """印（fit_required）を、要件の案と設計の確定の両方から読む。1 行の書き忘れで守りが外れないよう、どちらかにあれば効かせる。"""
    said = [d[MARK] for d in docs if MARK in d]
    for d in docs:
        odd = [("先頭", k) for k in d if k not in (MARK, OFF)] + [("meta の中", k) for k in (d["meta"] if isinstance(d.get("meta"), dict) else ())]
        odd += [(f"{i.get('id') or '?'} の行の中", k) for i in _list(d.get("items")) if isinstance(i, dict) for k in i if k != "fit"]
        rep.problems += [f"印の場所か名前が違う（{where}の {_line(k)}）。全部の行に fit を求める印は、原本の先頭に {MARK}、外すときは {OFF} と書く" for where, k in odd if _like_mark(k)]
    rep.problems += [f"{MARK} は true か false で書く（{v}）" for v in said if not isinstance(v, bool)]
    rep.required = any(v is not False for v in said)
    offs = [d[OFF] for d in docs if OFF in d]
    if rep.required or not (said or offs):
        return
    good = [o for o in offs if isinstance(o, dict) and set(o) == set(OFF_KEYS) and all(isinstance(v, str) and not TBD.fullmatch(v.strip()) for v in o.values())]
    if bad := next((o for o in good if person_name.problem(o["approved_by"], roles=True)), None):
        rep.problems.append(f"{OFF} の approved_by「{_line(bad['approved_by'])}」は承認した人にならない（{person_name.problem(bad['approved_by'], roles=True)}）。承認した人の名前を書く")
    elif good and len(good) == len(offs):
        rep.notices.append(f"全部の行に fit を求める印を外している（理由: {_line(good[0]['reason'])}。承認: {_line(good[0]['approved_by'])}）")
    else:
        rep.problems.append(f"{MARK} を外すときは、{OFF}: {{reason: 外した理由, approved_by: 承認した人の名前}} を書く")


def check_stack(doc, table: Table, decisions=None, conform: dict | None = None, other=None) -> Report:
    """tech-stack.yaml の中身を照らす。other はもう一方の段の原本（印だけを読む）。decisions は決定の記録か、それを読む関数。conform は {行の番号: 適合の試しに通ったか}。None なら見ない（要件の段）。"""
    doc = {} if doc is None else doc
    if not isinstance(doc, dict):
        raise CannotRun("tech-stack.yaml の形が違う（items: の付いた欄の組でない）")
    rep = Report(table)
    _marks(rep, [d for d in (doc, other) if isinstance(d, dict)])
    if rep.required and not _live(doc):
        rep.problems.append("照らす行が 1 つも無い。使う技術と置き場所を items に書く")
    if not isinstance(doc.get("items") or [], list) or any(not isinstance(i, dict) for i in doc.get("items") or []):
        (rep.problems if rep.required else rep.notices).append("items に、行（{id: …, choice: …}）の形でない物がある。照らしていない")
    uses: list[Use] = []
    missing, told = rep.missing, []
    for rid, item in _live(doc):
        if "fit" not in item:
            missing.append(rid)
            continue
        mine = _read_fit(rid, item["fit"], rep)
        told.append((rid, item))
        _versions_differ(rep, item, rid, mine)
        for u in mine:
            same = next((x for x in uses if (x.tech, x.version, x.on, x.away, x.accept, x.name) == (u.tech, u.version, u.on, u.away, u.accept, u.name)), None)
            if same:
                same.rows += u.rows
            else:
                uses.append(u)
    if rep.required:
        rep.problems += [f"{i}: fit が無い。tech_fit.py draft で下書きを出し、確かめて書く" for i in missing]
    elif missing:
        rep.notices.append(f"fit の無い行 {len(missing)} 件（{'・'.join(missing)}）。照らしていない。tech_fit.py draft で下書きを出せる")
    for rid, item in told:
        _mismatch(rep, item, rid, uses)
    _check_decisions(rep, uses, decisions)
    _pair(rep, uses, conform)
    _table_notices(rep)
    rep.rows = [_row_line(rep, item, rid) for rid, item in _live(doc)]
    return rep


def _table_notices(rep: Report) -> None:
    t = rep.table
    for r in {(r.tech, r.place): r for r in rep.results if (r.tech, r.place) in t.eased}.values():
        rep.notices.append(f"{t.name('techs', r.tech)} × {t.name('places', r.place)} は、公式の頁の「{NG}」を、案件の表の行が変えている（決定 {t.own[r.tech, r.place]['decision']}）")
    left = {(r.tech, r.place): (r.row["checked"] + datetime.timedelta(days=t.data["stale_days"])) for r in rep.results if r.row and r.row["state"] != NG}
    soon = [d for d in left.values() if 0 <= (d - t.today).days <= SOON]
    if soon:
        rep.notices.append(f"使った行のうち {len(soon)} 件が、{min(soon)} を過ぎると「{UNKNOWN}」に落ちる。tech_fit.py recheck で頁を見直し、checked を直す（標準の表は同期で受け取る）")


def check_text(text: str, table: Table) -> tuple[Report, list[tuple[int, str]]]:
    """文（RFP など）から読んだ技術と置き場所を照らす。読んだ行も返す（打ち消しの文を人が見分けるため）。知らせるだけに使う。"""
    rep, uses, lines = Report(table), [], []
    for n, line in enumerate(text.splitlines(), 1):
        hits = table.read(line)
        if hits:
            lines.append((n, line.strip()))
        for h in hits:
            if h.kind == "places":
                rep.places.append((str(n), h.id))
            elif not any((u.tech, u.version) == (h.id, h.version) for u in uses):
                uses.append(Use(h.id, h.version))
    told = {u.tech for u in uses if u.version}
    _pair(rep, [u for u in uses if u.version or u.tech not in told], None)
    return rep, lines


def hidden(doc):
    """照らす欄（fit・fit_required・fit_off）を除いた中身。道具が読む値なので、文書には出さない（tools/render.py が使う）。"""
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        return doc
    rows = [{k: v for k, v in i.items() if k != "fit"} if isinstance(i, dict) else i for i in doc["items"]]
    return {k: rows if k == "items" else v for k, v in doc.items() if k not in (MARK, OFF)}


# ---------------------------------------------------------------- fit の下書き
def draft(doc, table: Table) -> list[Draft]:
    """fit の無い行の文を読んで、fit の下書きと読めない語を返す。人が確かめて書き写す物で、照らしには使わない。"""
    if doc is not None and not isinstance(doc, dict):
        raise CannotRun("tech-stack.yaml の形が違う（items: の付いた欄の組でない）")
    return [_draft(rid, item, table) for rid, item in _live(doc or {}) if "fit" not in item]


def _draft(rid: str, item: dict, t: Table) -> Draft:
    choice, more = _nfkc(item.get("choice")), item.get("version")
    more = _nfkc(more) if isinstance(more, str) else ""          # 引用符の無い版（3.10 が 3.1 になる）は使わない
    hits, extra = t.read(choice), t.read(more)
    techs = [h for h in hits if h.kind == "techs"] + [h for h in extra if h.kind == "techs" and h.id not in {x.id for x in hits}]
    only = VERSION.fullmatch(more.strip())
    tech = []
    for h in techs:
        v = h.version or next((x.version for x in extra if x.id == h.id and x.version), None)
        if not v and only and len(techs) == 1 and not h.bare:
            v = only.group(1)
        tech.append(f"{h.id}@{v}" if v else h.id)
    places = list(dict.fromkeys(h.id for h in [*hits, *extra] if h.kind == "places"))
    fit = {**({"tech": tech} if tech else {}), **({"at" if tech else "place": places} if places else {})}
    unread = []
    for text in (choice, more):
        rest, at = "", 0
        for start, end, _ in t.scan(text):
            rest, at = rest + text[at:start] + "\n", end
        unread += [w.rstrip(".") for w in WORD.findall(rest + text[at:]) if w not in ("LTS", "v", "x")]
    return Draft(rid, choice, fit or None, list(dict.fromkeys(unread)) if fit else [choice])


def _flow(fit: dict) -> str:
    return "{" + ", ".join(f"{k}: [{', '.join(v)}]" for k, v in fit.items()) + "}"


# ---------------------------------------------------------------- spec_check から
def _yaml(path: pathlib.Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise CannotRun(f"{path.name} を読めない: {str(e).splitlines()[0]}") from e


def _stage(root: pathlib.Path) -> str | None:
    return next((s for s in ("design", "req") if (root / SOURCES[s]).exists()), None)


def _stage_report(root: pathlib.Path, stage: str, today: datetime.date) -> Report:
    dec = root / DECISIONS
    # 適合の試しの記録の形はまだ決まっていない。決まるまで設計の段は「記録が無い」として扱う
    other = root / SOURCES["req" if stage == "design" else "design"]
    return check_stack(_yaml(root / SOURCES[stage]), load(root, today), lambda: _yaml(dec) if dec.exists() else {}, {} if stage == "design" else None,
                       _yaml(other) if other.exists() else None)


def _no_design(root: pathlib.Path) -> list[tuple[str, str, str, str]]:
    """凍結の時に、要件の案が照らしを求めている（か、印の書き方が誤っている）のに、設計の原本がファイルごと無い。"""
    rep, doc = Report(None), _yaml(root / SOURCES["req"])
    _marks(rep, [doc] if isinstance(doc, dict) else [])
    return [("warn", "TF1", SOURCES["design"], f"要件の案は全部の行に fit を求めているのに、設計の原本（{SOURCES['design']}）が無い。技術と置き場所を確定して書く")] \
        if rep.required or rep.problems else []


def spec_findings(root: pathlib.Path, today: datetime.date | None = None, freeze: bool = False) -> list[tuple[str, str, str, str]]:
    """（重さ, 番号, 場所, 知らせ）。設計の確定があればそれだけを、無ければ要件の案を見る。重さ info は、凍結でも止めない知らせ。
    freeze は、仕様の凍結の時か。設計の原本が無いことを見て、行ごとの扱いも出す。fit を求めない案件の fit の無い行は、件数の知らせに番号が出るので、ここでは省く。"""
    stage = _stage(root)
    if not stage:
        return []
    where, code = SOURCES[stage], "TF1" if stage == "design" else "TF2"
    hard = "error" if stage == "design" else "warn"
    absent = []
    try:
        absent = _no_design(root) if freeze and stage == "req" else []
        rep = _stage_report(root, stage, today or today_jst())
    except TableError as e:
        return [*absent, (hard, code, e.where, str(e))]
    except CannotRun as e:
        return [*absent, (hard, code, where, str(e))]
    out = [f"{'・'.join(r.rows)} {r.label} は使えない（{r.text()}）。技術か置き場所を変える。そこに置かない技術なら fit の at に置く場所を書く。"
           "使うと決めたら、決定の記録を起こして fit の accept に番号を書く" for r in rep.stops()]
    shown = [r for r in rep.rows if rep.required or not any(r.startswith(f"{i}「") for i in rep.missing)] if freeze else []
    return absent + [("warn", code, where, m) for m in out + rep.problems] + [("info", "TF2", where, m) for m in [rep.summary(), *rep.notices, *shown]]


# ---------------------------------------------------------------- 表の見直し
def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)).replace("**", "")).strip()


def _quoted(quote: str, page: str) -> bool:
    """引用の文が頁にあるか。" … " は、間を 60 字まで省いた印（頁の直しで変わる細かい番号を、引用に入れないため）。"""
    parts = [re.escape(x) for x in _plain(quote).split(" … ")]
    return re.search(".{0,60}?".join(parts), page) is not None


def _fetch(url: str) -> str:
    import http.client
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "generic-docs-fetcher/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return res.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):                 # 読めないのでなく、根拠の頁が無くなった
            return GONE
        raise
    except http.client.HTTPException as e:       # 途中で切れた・壊れた返事。OSError でないので、読めない頁に揃える
        raise OSError(f"{type(e).__name__}: {e}") from e


def recheck(table: Table, fetch=_fetch):
    """（行, 理由）を返す。表は書き換えない（人が頁を読み、行と checked を直す）。読めた頁に変わりが無く、読めない頁があるだけの行は、理由が UNREAD で始まる。"""
    pages: dict[str, tuple[str, str] | OSError] = {}
    targets = [*table.data["rows"], *table.own.values()] + [{"tech": "（注意）", "at": p, "evidence": n["evidence"]}
                                          for p, v in table.data["places"].items() for n in v.get("notes") or []]
    for row in targets:
        why, lost = [], []
        for e in row["evidence"]:
            url = e["url"]
            if url not in pages:
                try:
                    raw = fetch(url)
                    pages[url] = (raw, _plain(raw))
                except OSError as err:
                    pages[url] = err
            got = pages[url]
            if isinstance(got, OSError):
                lost.append(f"{url} を読めない（{got}）")
                continue
            if got[0] == GONE:
                why.append(f"{url} の頁が無くなった（404・410 か、中身が空）")
                continue
            why += [f"{url} に引用の文が無い: {q}" for q in _quotes(e) if not _quoted(q, got[1])]
            m = PAGE_DATE.search(got[0])
            if m and e.get("page") and m.group(1) != str(e["page"]):
                why.append(f"{url} の頁の日付が {e['page']} から {m.group(1)} に変わった")
        if why or lost:
            yield row, ("" if why else UNREAD) + "。".join(dict.fromkeys([*why, *lost]))


# ---------------------------------------------------------------- 命令
def _check(root: pathlib.Path, stage: str | None, today: datetime.date) -> int:
    stage = stage or _stage(root) or "req"
    rep = _stage_report(root, stage, today)
    print(f"{'設計の確定' if stage == 'design' else '要件の案'}（{SOURCES[stage]}）")
    print(rep.text())
    count = len(rep.stops()) + len(rep.problems) if stage == "design" else 0
    print(f"止める物 {count} 件" + ("。技術か置き場所か fit を直すか、決定の記録を起こして fit.accept に書く" if count else ""))
    return 1 if count else 0


def _draft_all(root: pathlib.Path, stage: str | None, today: datetime.date) -> int:
    stage = stage or _stage(root) or "req"
    rows = draft(_yaml(root / SOURCES[stage]), load(root, today))
    print(f"fit の下書き（{SOURCES[stage]} の、fit の無い行 {len(rows)} 件）。文から名前を読んだだけなので、確かめてから行に書く")
    for d in rows:
        print(f"{d.id}  {d.choice}")
        if d.fit:
            print(f"    fit: {_flow(d.fit)}")
            if any("@" not in x for x in d.fit.get("tech", [])):
                print("    版を 1 つに決めて、番号@版 の形で足す")
        if d.unread:
            print(f"    読めない: {'・'.join(d.unread)}（表に無い技術か置き場所なら {OTHER} と name、どちらでもなければ none に理由。表に名前があれば番号で足す）")
    return 0


def _rfp(root: pathlib.Path, files: list[pathlib.Path], today: datetime.date) -> int:
    table = load(root, today)
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise CannotRun(f"{f} を読めない: {e}") from e
        rep, lines = check_text(text, table)
        print(f"{f.name}（名前を読んだだけ。「使わない」と書いた文も拾うので、下の行を人が見る）")
        print("\n".join(f"  {n} 行目: {s}" for n, s in lines) or "  表にある名前は出てこない")
        print(rep.text())
    return 0


def _recheck(root: pathlib.Path, today: datetime.date) -> int:
    table = load(root, today)
    found = list(recheck(table))
    for row, why in found:
        print(CONTROL.sub(" ", f"{row['tech']} × {row['at']}: {why}"))      # 頁の側から来た字で、行を割らせない
    lost = sum(why.startswith(UNREAD) for _, why in found)
    ends = [r["checked"] + datetime.timedelta(days=table.data["stale_days"]) for r in table.rows.values() if r["state"] != NG]
    near = [d for d in ends if (d - today).days <= SOON]
    print(f"見直す行 {len(found) - lost} 件（頁を読み、行と checked を直す）。読めなかった行 {lost} 件（変わったかは分からない。後でもう一度打つ）")
    if near:
        past = sum(d < today for d in near)
        print(f"期限: {len(near) - past} 行が {SOON} 日以内に「{UNKNOWN}」へ落ちる（早い物は {min((d for d in near if d >= today), default='無し')} まで）。すでに落ちた行 {past} 件")
    return 4 if len(found) > lost or near else 3 if lost else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
    ap.add_argument("--today", type=datetime.date.fromisoformat, default=None, help="試験のために今日の日付を決める")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "draft"):
        sub.add_parser(name).add_argument("--stage", choices=sorted(SOURCES))
    sub.add_parser("rfp").add_argument("files", nargs="+", type=pathlib.Path)
    sub.add_parser("recheck")
    a = ap.parse_args(argv)
    today = a.today or today_jst()
    try:
        if a.cmd in ("check", "draft"):
            return (_check if a.cmd == "check" else _draft_all)(a.root, a.stage, today)
        return _rfp(a.root, a.files, today) if a.cmd == "rfp" else _recheck(a.root, today)
    except (TableError, CannotRun) as e:
        print(f"tech_fit: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
