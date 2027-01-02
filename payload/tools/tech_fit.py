"""tech_fit — 選んだ技術（言語・枠組み・DB）が、選んだ置き場所で動くかを、公式の頁から作った対応の表と照らす。

  uv run python tools/tech_fit.py <命令> [--root 案件]
    check [--stage req|design]  技術スタックの原本（tech-stack.yaml）を照らす。段を書かなければ、設計の原本があれば設計、無ければ要件の案
    rfp <ファイル>…             RFP などの文（.md・.txt）から技術と置き場所の名前を読んで照らす。名前を読むだけなので、知らせるだけ
    recheck                     表の出典の頁を読み直し、引用した文が消えた行・頁の日付が変わった行を出す（外へつなぐ。表は書き換えない）

  結果は 4 つ: 使える / 条件つき / 使えない / 未確認。表に無い組・確かめた日の古い行は未確認で、使えると数えない。
  表   templates/standards/tech-fit.yaml（汎用版の標準）と docs/00-project/tech-fit.yaml（案件が自分で確かめた行。同じ形）
  止める物は、設計の段の「使えない」だけ。決定の記録（DC）を tech-stack.yaml の fit.accept に書けば通す。
  spec_check は同じ照らしを TF1（設計の確定。凍結で止まる）と TF2（要件の案。知らせるだけ）で出す。

終了コード: 0 = 止める物が無い / 1 = 設計の段に使えない組がある・fit の欄の誤り / 2 = 走らせられない（原本や表が読めない）。
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import html
import pathlib
import re
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402

TABLE = "templates/standards/tech-fit.yaml"
OWN = "docs/00-project/tech-fit.yaml"
SOURCES = {"design": "docs/02-design/00-architecture/tech-stack.yaml", "req": "docs/01-requirements/03-system/tech-stack.yaml"}
DECISIONS = "docs/00-project/decisions.yaml"
SCHEMA = 1
OK, COND, NG, UNKNOWN = STATES = ("使える", "条件つき", "使えない", "未確認")
ROW_KEYS = {"tech", "at", "state", "versions", "others", "beta", "condition", "checked", "evidence"}
FIT_KEYS = {"tech", "place", "at", "accept"}
RUNS = ("言語", "枠組み")                     # 適合の試しの対象になる種類（案件の部品の技術）
TBD = re.compile(r"(TBD|未定|未決)?")
VERSION = re.compile(r"v?(\d+(?:\.\d+)*)(?:\.x)?(?:\s*LTS)?", re.I)
AFTER = re.compile(r"\s*\(?\s*v?(\d+(?:\.\d+)*)")       # 名前のすぐ後ろの版
PAGE_DATE = re.compile(r"last ?updated:\s*(\d{4}-\d{2}-\d{2})", re.I)


class TableError(Exception):
    """対応の表を使えない。"""


class CannotRun(Exception):
    """照らす物を読めない。"""


@dataclasses.dataclass(frozen=True)
class Hit:
    id: str
    kind: str            # techs / places
    version: str | None = None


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
    guessed: bool = False          # 名前から読んだ（fit に決まった値が無い）

    def text(self) -> str:
        return "。".join(self.why)


@dataclasses.dataclass(frozen=True)
class Unread:
    id: str
    layer: str
    choice: str


def today_jst() -> datetime.date:
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()


def _list(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def _under(version: str, key: str) -> bool:
    """版 version が、表の版 key の中か（点で区切って比べる。3.1 は 3.10 を含まない）。"""
    return version == key or version.startswith(key + ".")


# ---------------------------------------------------------------- 対応の表
def _evidence_errors(where: str, row: dict, today: datetime.date) -> list[str]:
    out = []
    if not _list(row.get("evidence")):
        out.append(f"{where}: evidence（公式の頁の url と quote）が無い")
    for e in _list(row.get("evidence")):
        e = e if isinstance(e, dict) else {}
        if not str(e.get("url") or "").startswith("https://"):
            out.append(f"{where}: evidence の url が https の頁でない")
        if not _list(e.get("quote")) or not all(isinstance(q, str) and q.strip() for q in _list(e.get("quote"))):
            out.append(f"{where}: evidence の quote（根拠の文の写し）が無い")
    if not isinstance(row.get("checked"), datetime.date) or row["checked"] > today:
        out.append(f"{where}: checked（確かめた日。今日まで）が無いか、先の日")
    return out


def table_errors(data: dict, today: datetime.date) -> list[str]:
    if data.get("schema") != SCHEMA:
        return [f"schema が {data.get('schema')}。この道具が読めるのは {SCHEMA}"]
    out, seen = [], set()
    techs, places = data.get("techs") or {}, data.get("places") or {}
    for pid, p in places.items():
        for n in _list(p.get("notes")):
            out += _evidence_errors(f"places.{pid}.notes", n, today)
    for r in _list(data.get("rows")):
        where = f"{r.get('tech')} × {r.get('at')}"
        out += [f"{where}: 知らない欄 {k}" for k in r if k not in ROW_KEYS]
        if r.get("tech") not in techs:
            out.append(f"{where}: tech が techs に無い")
        if r.get("at") not in places or places[r["at"]].get("members"):
            out.append(f"{where}: at が places に無いか、まとめの置き場所")
        if (r.get("tech"), r.get("at")) in seen:
            out.append(f"{where}: 同じ組が 2 行ある")
        seen.add((r.get("tech"), r.get("at")))
        if r.get("state") not in STATES or r.get("others", UNKNOWN) not in (UNKNOWN, NG):
            out.append(f"{where}: state は {'・'.join(STATES)}、others は {UNKNOWN}・{NG} のどれか")
        if r.get("beta") and r.get("state") == OK:
            out.append(f"{where}: ベータの物を「{OK}」にしている（{COND}にする）")
        if r.get("state") in (COND, NG) and not r.get("condition"):
            out.append(f"{where}: {r['state']}なのに condition が無い")
        for v, until in (r.get("versions") or {}).items():
            if not isinstance(v, str):
                out.append(f"{where}: 版 {v} に引用符が無い")
            if until is not None and not isinstance(until, datetime.date):
                out.append(f"{where}: 版 {v} の期限が日付でない")
        out += _evidence_errors(where, r, today)
    return out


class Table:
    def __init__(self, data: dict, today: datetime.date, own: dict | None = None):
        self.today = today
        self.data = {**data, "techs": dict(data.get("techs") or {}), "places": dict(data.get("places") or {}), "rows": list(data.get("rows") or [])}
        errors = table_errors(data, today)
        if own:
            for k in ("techs", "places"):
                errors += [f"{OWN}: {k}.{x} は標準の表にある" for x in own.get(k) or {} if x in self.data[k]]
                self.data[k].update(own.get(k) or {})
            errors += [f"{OWN}: {e}" for e in table_errors({**self.data, "rows": _list(own.get("rows"))}, today)]
        if errors:
            raise TableError("対応の表の誤り:\n  " + "\n  ".join(errors))
        self.rows = {(r["tech"], r["at"]): r for r in self.data["rows"]}
        self.own = {(r["tech"], r["at"]) for r in _list((own or {}).get("rows"))}
        self.rows.update({(r["tech"], r["at"]): r for r in _list((own or {}).get("rows"))})     # 案件が確かめた行が勝つ
        names = []
        for kind in ("techs", "places"):
            for key, v in self.data[kind].items():
                names += [(n, kind, key, True) for n in v["names"]] + [(n, kind, key, False) for n in _list(v.get("bare"))]
                names += [(n, None, None, False) for n in _list(v.get("ignore"))]
        names.sort(key=lambda x: -len(x[0]))           # 長い名前から当てる（JavaScript を Java と読まない）
        self._names = names
        self._any = re.compile("|".join(rf"(?<![A-Za-z0-9])(?:{re.escape(n)})(?![A-Za-z])" for n, *_ in names))
        self._of = {n: (kind, key, versioned) for n, kind, key, versioned in reversed(names)}

    def name(self, kind: str, key: str) -> str:
        return self.data[kind][key]["name"]

    def label(self, tech: str, version: str | None, place: str | None) -> str:
        return f"{self.name('techs', tech)}{' ' + version if version else ''} × {self.name('places', place) if place else '（置き場所が無い）'}"

    # ---- 文の読み取り
    def read(self, text: str) -> list[Hit]:
        """文に出る技術と置き場所の名前を、書いた順に返す。後ろに版があれば一緒に読む。"""
        text = unicodedata.normalize("NFKC", str(text or ""))
        hits: list[Hit] = []
        for m in self._any.finditer(text):
            kind, key, versioned = self._of[m.group()]
            if kind is None:
                continue
            v = AFTER.match(text, m.end()) if versioned and kind == "techs" else None
            hit = Hit(key, kind, v.group(1) if v else None)
            if hit not in hits:
                hits.append(hit)
        told = {h.id for h in hits if h.version}
        return [h for h in hits if h.version or h.id not in told]

    # ---- 1 つの組
    def judge(self, tech: str, version: str | None, place: str) -> Result:
        members = self.data["places"][place].get("members")
        if members:
            return self._group(tech, version, place, members)
        row, label = self.rows.get((tech, place)), self.label(tech, version, place)
        if row is None:
            return Result(tech, version, place, UNKNOWN, self._no_row(tech, place), label)
        state, why = row["state"], [str(row["condition"])] if row.get("condition") else []
        if row.get("beta"):
            why.append("ベータの機能")
        old = (self.today - row["checked"]).days > self.data["stale_days"]
        if old:
            why.append(f"確かめた日（{row['checked']}）が古い。頁を読み直す")
        if state != NG:
            state, more = self._version(row, version, state)
            why += more
            if old and state != NG:
                state = UNKNOWN
        return Result(tech, version, place, state, why, label, row)

    def _version(self, row: dict, version: str | None, state: str) -> tuple[str, list[str]]:
        known = row.get("versions") or {}
        if not known:
            return state, [f"頁に版の条件が無いので、版（{version}）は照らしていない"] if version else []
        shown = "・".join(known)
        if version is None:
            return COND, [f"版を決める（表にある版: {shown}）"]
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

    def _no_row(self, tech: str, place: str) -> list[str]:
        why = [f"表に無い。確かめる頁: {self.data['places'][place]['docs']}"]
        base = self.data["techs"][tech].get("language")
        if base and (base, place) in self.rows:
            b = self.judge(base, None, place)
            why.append(f"土台の {self.name('techs', base)} は「{b.state}」（{b.text()}）" if b.why else f"土台の {self.name('techs', base)} は「{b.state}」")
        return why

    def _group(self, tech, version, place, members) -> Result:
        kind = self.data["techs"][tech]["kind"]
        each = [self.judge(tech, version, m) for m in members if kind in self.data["places"][m]["checks"]]
        states = {r.state for r in each}
        state = states.pop() if len(states) == 1 else COND if states & {OK, COND} else UNKNOWN
        head = "サービスを決めていない" if len({r.state for r in each}) == 1 else "サービスによる"
        parts = [f"{self.name('places', r.place)} は「{r.state}」{'（' + r.text() + '）' if r.why else ''}" for r in each]
        return Result(tech, version, place, state, [f"{head}: " + "、".join(parts)], self.label(tech, version, place))


def load(root: pathlib.Path, today: datetime.date) -> Table:
    def one(p):
        try:
            data = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            raise TableError(f"{p.name} を読めない: {str(e).splitlines()[0]}") from e
        if not isinstance(data, dict):
            raise TableError(f"{p.name} の形が違う（欄の組でない）")
        return data
    std = root / TABLE
    std = std if std.exists() else pathlib.Path(__file__).resolve().parent.parent / TABLE
    return Table(one(std), today, one(root / OWN) if (root / OWN).exists() else None)


# ---------------------------------------------------------------- 技術スタックの原本
@dataclasses.dataclass
class Use:
    tech: str
    version: str | None
    rows: tuple
    on: tuple = ()
    guessed: bool = True


class Report:
    def __init__(self, table: Table):
        self.table = table
        self.results: list[Result] = []
        self.places: list[tuple[str, str]] = []      # (行の番号, 置き場所)
        self.unread: list[Unread] = []
        self.problems: list[str] = []

    def stops(self) -> list[Result]:
        return [r for r in self.results if r.state == NG and not r.accepted]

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
                elif r.state == NG and r.guessed:
                    out.append(f"    名前から読んだ結果。読み違いなら、行に fit: {{tech: [{r.tech}], at: [置き場所の番号]}} の形で決まった値を書く")
                if r.row:
                    own = "案件が確かめた行。" if (r.tech, r.place) in self.table.own else ""
                    urls = "・".join(dict.fromkeys(e["url"] for e in r.row["evidence"]))
                    out.append(f"    {own}根拠: {urls}（{r.row['checked']} に確かめた）")
        if self.unread:
            out.append(f"表に無い名前の行（{len(self.unread)} 件。照らしていない）: " + "、".join(f"{u.id} {u.layer}「{u.choice}」" for u in self.unread))
        notes = [(p, n) for p in dict.fromkeys(self._shown_places()) for n in _list(self.table.data["places"][p].get("notes"))]
        if notes:
            out.append("置き場所の注意（組によらない）")
            out += [f"  {self.table.name('places', p)}: {n['text']}（{n['evidence'][0]['url']}・{n['checked']}）" for p, n in notes]
        if any(r.state == UNKNOWN for r in self.results):
            out.append(f"未確認の確かめ方: (1) 上の頁で、技術の名前と版を探す (2) 見つけた文・URL・日付を {OWN} の rows に書く（形は {TABLE} と同じ） "
                       "(3) もう一度打つ。頁に無ければ、小さな物を実際に置いて動かし、結果を決定の記録に残す")
        out += [f"欄の誤り: {p}" for p in self.problems]
        return "\n".join(out)

    def _shown_places(self):
        for _, p in self.places:
            yield from self.table.data["places"][p].get("members") or [p]


def _version_of(item: dict, problems: list[str]) -> str | None:
    v = item.get("version")
    if isinstance(v, float):
        problems.append(f"{item.get('id')}: version {v} に引用符が無い（3.10 が 3.1 になる）。引用符で囲む")
        return None
    m = VERSION.fullmatch(str(v).strip()) if v is not None and not isinstance(v, bool) else None
    return m.group(1) if m else None


def _read_item(item: dict, rep: Report) -> tuple[list[Use], dict]:
    """1 行から、技術と（行の番号つきの）置き場所を読む。fit があれば、その値だけを使う。"""
    t, rid = rep.table, str(item.get("id") or "?")
    hits = t.read(item.get("choice"))
    version = _version_of(item, rep.problems)
    fit = item.get("fit")
    if fit is None:
        uses = [h for h in hits if h.kind == "techs"]
        places = [h.id for h in hits if h.kind == "places"]
        if not hits and not TBD.fullmatch(str(item.get("choice") or "").strip()):
            rep.unread.append(Unread(rid, str(item.get("layer") or ""), str(item.get("choice"))))
        rep.places += [(rid, p) for p in dict.fromkeys(places)]
        if version and len(uses) == 1:
            uses = [Hit(uses[0].id, "techs", version)]
        return [Use(h.id, h.version, (rid,)) for h in uses], {}
    if not isinstance(fit, dict):
        rep.problems.append(f"{rid}: fit は {{tech: [..], place: [..], at: [..]}} の形で書く")
        return [], {}
    rep.problems += [f"{rid}: fit に知らない欄 {k}（書けるのは {'・'.join(sorted(FIT_KEYS))}）" for k in fit if k not in FIT_KEYS]

    def known(key, kind):
        vals = [str(x) for x in _list(fit.get(key))]
        rep.problems.extend(f"{rid}: fit の {key} の {x} が対応の表に無い" for x in vals if x not in t.data[kind])
        return [x for x in vals if x in t.data[kind]]
    techs, on = known("tech", "techs"), tuple(known("at", "places"))
    rep.places += [(rid, p) for p in dict.fromkeys([*known("place", "places"), *on])]
    read = {h.id: h.version for h in hits}
    accept = {}
    for a in _list(fit.get("accept")):
        if isinstance(a, dict) and a.get("tech") and a.get("at") and a.get("decision"):
            accept[str(a["tech"]), str(a["at"])] = str(a["decision"])
        else:
            rep.problems.append(f"{rid}: fit の accept は {{tech: 技術, at: 置き場所, decision: DC-NNN}} の形で書く")
    return [Use(x, version if version and len(techs) == 1 else read.get(x), (rid,), on, False) for x in techs], accept


def _places_for(t: Table, kind: str, places: list[str]) -> list[str]:
    """その種類の技術を照らす置き場所。個別のサービスが書いてあれば、まとめの名前（AWS など）は外す。"""
    def checks(p):
        v = t.data["places"][p]
        return any(kind in t.data["places"][m]["checks"] for m in v["members"]) if v.get("members") else kind in v["checks"]
    fit = [p for p in dict.fromkeys(places) if checks(p)]
    return [p for p in fit if not any(x in fit for x in [*_list(t.data["places"][p].get("members")), *_list(t.data["places"][p].get("also"))])]


def _pair(rep: Report, uses: list[Use], accept: dict, conform: dict | None) -> None:
    t = rep.table
    have = {u.tech for u in uses}
    for u in list(uses):                       # 枠組みだけを書いた案件は、土台の言語も照らす
        base = t.data["techs"][u.tech].get("language")
        if base and base not in have:
            have.add(base)
            uses.append(Use(base, None, u.rows, u.on, u.guessed))
    everywhere = [p for _, p in rep.places]
    for u in uses:
        kind = t.data["techs"][u.tech]["kind"]
        here = _places_for(t, kind, list(u.on)) or _places_for(t, kind, everywhere)
        if kind in RUNS:                       # at は動かす場所とつなぐ DB を別々に絞る。動かす場所だけを書いても、DB の照らしを落とさない
            every = _places_for(t, kind, everywhere)
            here = [p for db in (False, True) for p in ([x for x in here if _is_db(t, x) is db] or [x for x in every if _is_db(t, x) is db])]
        if not here:
            rep.results.append(Result(u.tech, u.version, None, UNKNOWN, ["どこに置くかが、技術スタックに書かれていない"],
                                      t.label(u.tech, u.version, None), rows=u.rows, guessed=u.guessed))
        for p in here:
            r = t.judge(u.tech, u.version, p)
            r.rows, r.guessed = u.rows, u.guessed
            r.accepted = accept.get((u.tech, p)) if r.state == NG else None
            if conform is not None and r.state == OK and kind in RUNS and not _is_db(t, p):
                _conform(r, conform)
            rep.results.append(r)


def _is_db(t: Table, place: str) -> bool:
    """DB だけの置き場所（言語は、動かすのでなくつなぐ側になる）。"""
    return "枠組み" not in {c for m in t.data["places"][place].get("members") or [place] for c in t.data["places"][m]["checks"]}


def _conform(r: Result, conform: dict) -> None:
    """使えるには、公式の頁の根拠と、適合の試し（守りがその部品で効くかの試し）の合格の両方が要る。"""
    got = [conform.get(i) for i in r.rows]
    if not got or not all(got):
        r.state = COND
        r.why.insert(0, "適合の試しに落ちている" if False in got else "公式の頁では使える。適合の試しの合格の記録がまだ無い")


def check_stack(doc: dict, table: Table, decisions: dict | None = None, conform: dict | None = None) -> Report:
    """tech-stack.yaml の中身を照らす。conform は {行の番号: 適合の試しに通ったか}。None なら見ない（要件の段）。"""
    rep = Report(table)
    uses: list[Use] = []
    accept: dict = {}
    for item in _list((doc or {}).get("items")):
        if isinstance(item, dict) and str(item.get("status") or "") != "削除":
            got, ok = _read_item(item, rep)
            accept.update(ok)
            for u in got:
                same = next((x for x in uses if (x.tech, x.version, x.on, x.guessed) == (u.tech, u.version, u.on, u.guessed)), None)
                if same:
                    same.rows += u.rows
                else:
                    uses.append(u)
    told = {str(d.get("id")) for d in _list((decisions or {}).get("items")) if isinstance(d, dict)}
    for pair, dc in list(accept.items()):
        if dc not in told:
            rep.problems.append(f"fit の accept の {dc} が決定の記録（{DECISIONS}）に無い")
            del accept[pair]
    _pair(rep, uses, accept, conform)
    return rep


def check_text(text: str, table: Table) -> tuple[Report, list[tuple[int, str]]]:
    """文（RFP など）から読んだ技術と置き場所を照らす。読んだ行も返す（打ち消しの文を人が見分けるため）。"""
    rep, uses, lines = Report(table), [], []
    for n, line in enumerate(text.splitlines(), 1):
        hits = table.read(line)
        if hits:
            lines.append((n, line.strip()))
        for h in hits:
            if h.kind == "places":
                rep.places.append((str(n), h.id))
            elif not any((u.tech, u.version) == (h.id, h.version) for u in uses):
                uses.append(Use(h.id, h.version, ()))
    told = {u.tech for u in uses if u.version}
    _pair(rep, [u for u in uses if u.version or u.tech not in told], {}, None)
    return rep, lines


# ---------------------------------------------------------------- spec_check から
def _yaml(path: pathlib.Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise CannotRun(f"{path.name} を読めない: {str(e).splitlines()[0]}") from e
    if not isinstance(data, dict):
        raise CannotRun(f"{path.name} の形が違う（欄の組でない）")
    return data


def _stage_report(root: pathlib.Path, stage: str, today: datetime.date) -> Report:
    dec = root / DECISIONS
    # 適合の試しの記録の形はまだ決まっていない。決まるまで設計の段は「記録が無い」として扱う
    return check_stack(_yaml(root / SOURCES[stage]), load(root, today), _yaml(dec) if dec.exists() else {}, {} if stage == "design" else None)


def spec_findings(root: pathlib.Path, today: datetime.date | None = None) -> list[tuple[str, str, str, str]]:
    """（重さ, 番号, 場所, 知らせ）。設計の確定があればそれだけを、無ければ要件の案を見る。"""
    stage = next((s for s in ("design", "req") if (root / SOURCES[s]).exists()), None)
    if not stage:
        return []
    where = SOURCES[stage]
    try:
        rep = _stage_report(root, stage, today or today_jst())
    except TableError as e:
        return [("error", "TF1", TABLE, str(e))]
    except CannotRun:
        return []                              # 壊れた原本は Y1 が出す
    out = [f"{'・'.join(r.rows)} {r.label} は使えない（{r.text()}）。置き場所か技術を変える。使う理由があれば、決定の記録を fit.accept に書く" for r in rep.stops()]
    out += rep.problems
    if stage == "design":
        return [("warn", "TF1", where, m) for m in out]
    return [("warn", "TF2", where, m) for m in out]


# ---------------------------------------------------------------- 表の見直し
def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)).replace("**", "")).strip()


def _fetch(url: str) -> str:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "generic-docs-fetcher/1.0"})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read().decode("utf-8", errors="replace")


def recheck(table: Table, fetch=_fetch):
    """（行, 理由）を返す。表は書き換えない（人が頁を読み、行と checked を直す）。"""
    pages: dict[str, tuple[str, str] | OSError] = {}
    targets = list(table.data["rows"]) + [{"tech": "（注意）", "at": p, "evidence": n["evidence"]}
                                          for p, v in table.data["places"].items() for n in _list(v.get("notes"))]
    for row in targets:
        why = []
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
                why.append(f"{url} を読めない（{got}）")
                continue
            why += [f"{url} に引用の文が無い: {q}" for q in _list(e["quote"]) if _plain(q) not in got[1]]
            m = PAGE_DATE.search(got[0])
            if m and e.get("page") and m.group(1) != str(e["page"]):
                why.append(f"{url} の頁の日付が {e['page']} から {m.group(1)} に変わった")
        if why:
            yield row, "。".join(dict.fromkeys(why))


# ---------------------------------------------------------------- 命令
def _check(root: pathlib.Path, stage: str | None, today: datetime.date) -> int:
    stage = stage or next((s for s in ("design", "req") if (root / SOURCES[s]).exists()), "req")
    rep = _stage_report(root, stage, today)
    print(f"{'設計の確定' if stage == 'design' else '要件の案'}（{SOURCES[stage]}）")
    print(rep.text())
    stops = rep.stops() if stage == "design" else []
    print(f"止める物 {len(stops)} 件" + ("。技術か置き場所を変えるか、決定の記録を起こして fit.accept に書く" if stops else ""))
    return 1 if stops or rep.problems else 0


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
        if rep.results:
            print(rep.text())
    return 0


def _recheck(root: pathlib.Path, today: datetime.date) -> int:
    table = load(root, today)
    found = list(recheck(table))
    for row, why in found:
        print(f"{row['tech']} × {row['at']}: {why}")
    print(f"見直す行 {len(found)} 件。頁を読み、行と checked を直す")
    return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
    ap.add_argument("--today", type=datetime.date.fromisoformat, default=None, help="試験のために今日の日付を決める")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("--stage", choices=sorted(SOURCES))
    sub.add_parser("rfp").add_argument("files", nargs="+", type=pathlib.Path)
    sub.add_parser("recheck")
    a = ap.parse_args(argv)
    today = a.today or today_jst()
    try:
        if a.cmd == "check":
            return _check(a.root, a.stage, today)
        return _rfp(a.root, a.files, today) if a.cmd == "rfp" else _recheck(a.root, today)
    except (TableError, CannotRun) as e:
        print(f"tech_fit: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
