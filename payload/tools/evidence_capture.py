"""evidence_capture — E2E の手順ごとに、画面・アプリのログ・DB の前後を道具が取り、結果の記録（results.jsonl）に結ぶ（backlog 350）。

決め: 要る所のログと DB の記録も道具が取り、人の手の貼り付けをなくす。
撮り方の約束: .claude/skills/build-loop/references/evidence.md。成績書（Excel）にするのは tools/evidence_book.py。

E2E（pytest + Playwright）からの使い方:

    rec = Recorder(root, root / "out/evidence" / run_name, run_meta)
    with rec.step("IT-01", "P1", 2, page=page, db=[{"table": "order_header", "where": "order_no = 'J00000001'"}]) as rid:
        page.set_extra_http_headers({"X-Request-ID": rid})   # api のログをこの ID で絞る
        page.get_by_role("button", name="受注を登録").click()
    rec.expect("IT-01", "P1", 1, actual="…", result="OK", page=page)

- 画面: 手順の後に page.screenshot（1280×800・全頁でなく画面の範囲・動きを止める・カーソルを隠す）
- ログ: 手順の始まりから終わりまでの api のログ（docker compose logs --since --until）。要求の ID（X-Request-ID）を含む行に絞る。
  要求の ID を持たない処理（バッチ）は request_id=None で時刻の範囲だけで絞る
- DB: 手順の前と後に、表ごとに SELECT（docker compose exec の psql。読むだけの取引）。個人の情報らしい列は書く前に伏せる
- 取る物（どの手順でどの表を取るか）は結合テスト仕様の原本の evidence の欄から決める（evidence_book.capture_plan）
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from typing import Callable, Iterator

import source_yaml as yaml

MASK = "＊伏せ＊"
# 個人の情報らしい列の名前（エンティティの属性に personal: true が無くても伏せる）。業務の名前（商品名・医療機関名）は伏せない
PII_RE = re.compile(r"(e?mail|tel|phone|fax|address|addr|birth|password|passwd|token|secret|kana|person_name|employee_name|"
                    r"contact_name|user_name|login_name|my_number|postal|zip)", re.I)
# 人名らしい _name の列（業務の名前 product_name・institution_name 等は伏せない。レビューの指摘 10）
PERSON_NAME_RE = re.compile(r"(^|_)(last|first|full|family|given|middle|customer|patient|doctor|staff|contact|person|user|employee|member|"
                            r"owner|recipient|sender|applicant|approver|requester|guardian|representative)_?name$", re.I)
# ログの行の中のメールと電話の形（ログはファイルに書く前に伏せる。check は伏せていない行を誤りにする）
LOG_PII_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|(?<![\d:.T-])0\d{1,4}-\d{1,4}-\d{3,4}(?!\d)|(?<!\d)0[5789]0\d{8}(?!\d)")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")
BAD_WHERE_RE = re.compile(r";|--|/\*|\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|call|do)\b", re.I)
ROW_LIMIT = 200   # 条件（where）のある表で取る行の上限。超えたら切り捨てを記録し、check の誤りにする（条件を絞り直す）
NEWEST = 20       # 条件の無い表（既定の取り方）で取る、主キーの新しい順の行の数。古い行の変化は見えないので check で知らせる
RUN_KEYS = ("spec_tag", "commit", "executor", "started")   # 回の頭に必ず要る欄（どれかが欠けた回の記録は OK にしない）
SHOT = {"full_page": False, "animations": "disabled", "caret": "hide"}


def _run(args: list[str]) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True, encoding="utf-8").stdout


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")   # 秒の下まで（ログの範囲を秒で切り捨てない。レビューの指摘 9）


def _plus_second(t: str) -> str:
    """docker compose logs --until は、その時刻の前までを返す。終わりの秒の中のログを落とさないよう 1 秒足す。"""
    try:
        return (dt.datetime.fromisoformat(t) + dt.timedelta(seconds=1)).isoformat(timespec="seconds" if "." not in t else "milliseconds")
    except ValueError:
        return t


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- 記録の控え（OK は「今の仕様の文・同じ版・同じ回」の記録だけから出す）
def _digest(v) -> str:
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def run_sha(meta: dict) -> str:
    """回の頭（版・実施者・始めた時刻）の控え。フォルダを使い回す・回の頭だけを差し替えると、記録の行の控えと合わなくなる。"""
    return _digest([str(meta.get(k) or "") for k in RUN_KEYS])


def spec_sha(item: dict, pattern: dict) -> str:
    """実施したときの仕様の文（前提・入力・手順・期待値）の控え。後で仕様を直したら合わなくなり、前の記録の OK を使わない。"""
    return _digest([pattern.get("precondition") or item.get("precondition")] + [pattern.get(k) for k in ("input", "steps", "expected")])


def spec_pattern(root: pathlib.Path, it: str, pattern: str) -> tuple[dict, dict] | None:
    """結合テストの原本の (シナリオ, パターン)。無ければ None。"""
    import level_cover as LC
    for lv, src in LC.SOURCE.items():
        p = root / "docs/02-design/06-tests" / src
        if not lv.endswith("結合") or not p.is_file():
            continue
        y = yaml.safe_load(p.read_text(encoding="utf-8"))
        items = y.get("items") if isinstance(y, dict) else None
        for x in items if isinstance(items, list) else []:
            if isinstance(x, dict) and str(x.get("id")) == it:
                for pt in x["patterns"] if isinstance(x.get("patterns"), list) else []:
                    if isinstance(pt, dict) and str(pt.get("id")) == pattern:
                        return x, pt
    return None


def started_at(meta: dict) -> dt.datetime | None:
    """回の始めの時刻。時差（+09:00）の無い・読めない値は None（回の後先を決められない）。"""
    try:
        t = dt.datetime.fromisoformat(str(meta.get("started") or ""))
    except ValueError:
        return None
    return t if t.tzinfo else None


def _head_check(meta: dict) -> None:
    lack = [k for k in RUN_KEYS if not meta.get(k)]
    if lack:
        raise ValueError(f"回の頭に {'・'.join(lack)} が無い（版・実施者・時刻の分からない記録は成績書で OK にならない）")
    if started_at(meta) is None:
        raise ValueError(f"回の頭の started は時差の付いた ISO 8601 で書く（例 2028-02-15T10:00:00+09:00）: {meta['started']!r}")


def unit_shas(root: pathlib.Path) -> dict[str, str]:
    """単体テストの仕様のケースごとの控え {UT: 文の控え}。同じ番号が 2 つあれば空の文字（どちらの結果か分からない）。"""
    out: dict[str, str] = {}
    for p in sorted((root / "specs/unit").rglob("*.yaml")) if (root / "specs/unit").is_dir() else []:
        for ut in (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("items") or []:
            if isinstance(ut, dict) and ut.get("id"):
                out[str(ut["id"])] = "" if str(ut["id"]) in out else _digest(ut)
    return out


def unit_head(root: pathlib.Path, meta: dict) -> pathlib.Path:
    """単体テストの回の頭 out/evidence/unit/run.json を、pytest を回す直前に書く（今の仕様のケースの控えを入れる）。"""
    _head_check(meta)
    d = root / "out/evidence/unit"
    d.mkdir(parents=True, exist_ok=True)
    (d / "run.json").write_text(json.dumps({**meta, "units": unit_shas(root)}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return d / "run.json"


def stop_mark(e: BaseException) -> dict:
    """手順を止めた例外の印。NG（error）は Exception と pytest の Failed（pytest.fail）だけ。
    KeyboardInterrupt・SystemExit などは中断（aborted）、pytest.skip・pytest.xfail は飛ばし（skipped）で、どちらも判定は未実施
    （最後の見直し F1。飛ばした試験や Ctrl-C で止めた回を不合格と出さない）。"""
    first = str(e).strip().splitlines()[0] if str(e).strip() else ""
    text = f"{type(e).__name__}: {first}"[:300]
    names = {c.__name__ for c in type(e).__mro__}   # pytest の例外は __module__ が builtins に見えるので、祖先の名前で見る
    pytest_outcome = "OutcomeException" in names
    if pytest_outcome and names & {"Skipped", "XFailed"}:   # XFailed は Failed の子なので先に見る
        return {"skipped": text}
    if isinstance(e, Exception) or (pytest_outcome and "Failed" in names):
        return {"error": text}
    return {"aborted": text}


def is_personal(col: str, personal: list[str] | None = None) -> bool:
    return col in (personal or []) or bool(PII_RE.search(col) or PERSON_NAME_RE.search(col))


def mask_log(line: str) -> str:
    return LOG_PII_RE.sub(MASK, line)


def entities(root: pathlib.Path) -> dict[str, dict]:
    """表の名前 → {name, key（主キーの列）, personal（personal: true の列）, labels（列 → 論理名）}。specs/design/*/entities/*.yaml から。"""
    out = {}
    for p in sorted(root.glob("specs/design/*/entities/*.yaml")):
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        if not isinstance(d, dict) or not d.get("table"):
            continue
        attrs = [a for a in d.get("attributes") or [] if isinstance(a, dict)]
        out[str(d["table"])] = {"name": str(d.get("name") or ""), "key": [str(a["column"]) for a in attrs if a.get("pk") and a.get("column")],
                                "personal": [str(a["column"]) for a in attrs if a.get("personal") and a.get("column")],
                                "labels": {str(a["column"]): str(a.get("name") or "") for a in attrs if a.get("column") and a.get("name")}}
    return out


def mask_rows(rows: list[dict], personal: list[str]) -> tuple[list[dict], list[str]]:
    """個人の情報らしい列（personal: true か名前の規則）の値を伏せる。伏せた列の名前も返す。"""
    cols = sorted({c for r in rows for c in r if is_personal(c, personal)})
    return [{k: (MASK if k in cols and v not in (None, "") else v) for k, v in r.items()} for r in rows], cols


def request_id(it: str, pattern: str, no: int, kind: str = "S") -> str:
    p = int(pattern[1:]) if pattern[1:].isdigit() else 0
    return f"{it}_P{p:02d}_{kind}{no:02d}" if kind == "S" else f"{it}_P{p:02d}_{kind}{no}"


class Recorder:
    """1 回の実施（out/evidence/<回>/）の記録係。run.json を書き、手順ごとに results.jsonl に 1 行足す。"""

    def __init__(self, root: pathlib.Path, evdir: pathlib.Path, meta: dict, runner: Callable[[list[str]], str] | None = None,
                 compose: list[str] | None = None, api: str = "api", db: str = "db", clock: Callable[[], str] | None = None):
        self.root, self.dir, self.meta = pathlib.Path(root), pathlib.Path(evdir), dict(meta)
        self.run = runner or _run
        self.compose = compose or ["docker", "compose"]
        self.api, self.db, self.clock = api, db, clock or _now
        self.ent = entities(self.root)
        _head_check(self.meta)
        used = [f for f in ("run.json", "results.jsonl") if (self.dir / f).exists()]
        if used:   # 使い回すと、前の版の記録が今の版の結果に見える
            raise FileExistsError(f"{self.dir} には前の回の記録（{'・'.join(used)}）がある。回ごとに新しいフォルダにする"
                                  "（1 回の実施で Recorder は 1 つ。pytest なら scope=\"session\" の fixture で作る）")
        self.dir.mkdir(parents=True, exist_ok=True)
        self._spec: dict[tuple[str, str], str] = {}
        (self.dir / "run.json").write_text(json.dumps(self.meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # -- 取る
    def select(self, table: str, where: str = "", newest: int | None = None) -> tuple[list[dict], int]:
        """表の行（主キーの降順。新しい行を必ず含める）と、条件に合う行の全体の数。取る数は newest か ROW_LIMIT まで。"""
        if not IDENT_RE.match(table or ""):
            raise ValueError(f"表の名前が識別子でない: {table!r}")
        if where and BAD_WHERE_RE.search(where):
            raise ValueError(f"条件に SELECT 以外の字がある: {where!r}")
        key = self.ent.get(table, {}).get("key") or []
        order = ", ".join(f"{k} desc" for k in key) if key else "1"
        cond = f" where ({where})" if where else ""
        limit = int(newest) if newest else ROW_LIMIT
        sql = (f"select json_build_object('rows', coalesce(json_agg(t), '[]'), 'total', (select count(*) from {table}{cond})) "
               f"from (select * from {table}{cond} order by {order} limit {limit}) t")
        out = self.run(self.compose + ["exec", "-T", self.db, "sh", "-c",
                                       'psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" '
                                       '-c "set default_transaction_read_only = on" -c "$0"', sql])
        text = out.strip().splitlines()[-1] if out.strip() else "[]"
        got = json.loads(text)
        if isinstance(got, dict):
            rows = got.get("rows") if isinstance(got.get("rows"), list) else []
            return rows, int(got.get("total") or len(rows))
        return (got, len(got)) if isinstance(got, list) else ([], 0)

    def logs(self, since: str, until: str, rid: str | None) -> list[str]:
        out = self.run(self.compose + ["logs", "--no-color", "--timestamps", "--since", since, "--until", _plus_second(until), self.api])
        lines = [ln for ln in out.splitlines() if ln.strip()]
        return [ln for ln in lines if rid in ln] if rid else lines

    # -- 記録
    def _append(self, rec: dict) -> None:
        k = (str(rec.get("it")), str(rec.get("pattern")))
        if k not in self._spec:   # 仕様の文は 1 回の間に変わらない前提で、最初に読んだ控えを使う
            got = spec_pattern(self.root, *k)
            self._spec[k] = spec_sha(*got) if got else ""
        rec = {**rec, "run_sha": run_sha(self.meta), **({"spec_sha": self._spec[k]} if self._spec[k] else {})}
        with (self.dir / "results.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _shot(self, page, name: str, mask: list | None = None) -> str | None:
        """画面を撮る。mask は Playwright の locator の一覧（その所を塗って撮る。架空でないデータが映る所に使う）。"""
        if page is None:
            return None
        page.screenshot(path=str(self.dir / name), **SHOT, **({"mask": list(mask)} if mask else {}))
        return name

    def _seal(self, rec: dict) -> None:
        """記録の行に、指すファイル（画像・ログ・DB の記録）の sha256 を書く。撮った後の差し替えを check が見つける（レビューの指摘 8）。"""
        sums = {str(rec[k]): sha256(self.dir / str(rec[k])) for k in ("image", "log", "db") if rec.get(k) and (self.dir / str(rec[k])).is_file()}
        if sums:
            rec["sha256"] = sums

    def _free(self, name: str) -> str:
        """この回でまだ使っていないファイルの名前（拡張子なし）。同じ手順を撮り直しても、前の画像・ログ・DB を上書きしない。"""
        n, out = 1, name
        while any((self.dir / f"{out}{x}").exists() for x in (".png", ".log", ".db.json")):
            n += 1
            out = f"{name}_{n}回目"
        return out

    @contextlib.contextmanager
    def step(self, it: str, pattern: str, no: int, page=None, db: list[dict] | None = None, log: bool = True,
             rid: str | None = "auto", scenario: str = "", mask: list | None = None) -> Iterator[str]:
        """手順 no の前に DB を取り、手順（with の中）の後に画面・ログ・DB を取って記録に 1 行足す。yield は要求の ID。"""
        name = request_id(it, pattern, no, "S")
        rid = name if rid == "auto" else rid
        db = list(db or [])
        for d in db:   # 取る前に形を確かめる（途中で落ちて前だけの記録を残さない）
            if not isinstance(d, dict) or set(d) - {"table", "where", "newest"}:   # wher と書いて表全体を取らない
                raise ValueError(f"取る表の指定は table・where・newest で書く: {d!r}")
            if not IDENT_RE.match(str(d.get("table") or "")) or (d.get("where") and BAD_WHERE_RE.search(str(d["where"]))):
                raise ValueError(f"取る表の指定が正しくない: {d!r}")
        self._append({"kind": "begin", "it": it, "pattern": pattern, "no": no, "at": _now()})   # 終わりの行が無ければ、途中で落ちたと分かる
        before = {i: self.select(str(d["table"]), str(d.get("where") or ""), d.get("newest")) for i, d in enumerate(db)}
        start = self.clock()
        mark: dict = {}
        try:
            yield rid or ""
        except BaseException as e:   # 手順で止まっても記録の行は残す（指摘 2）。例外はどれも投げ直す
            mark = stop_mark(e)
            raise
        finally:
            self._after(it, pattern, no, self._free(name), rid, start, page, db, log, before, scenario, mark, mask)

    def _after(self, it: str, pattern: str, no: int, name: str, rid: str | None, start: str, page, db: list[dict], log: bool,
               before: dict, scenario: str, mark: dict, mask: list | None = None) -> None:
        """手順の後に取る物。止まった手順（error あり）では、取るのに失敗しても元の例外を隠さず、失敗を記録に書く。
        中断（aborted）と飛ばし（skipped）では画面・ログ・DB を取りにいかない（Ctrl-C の後に待たせない）。印だけ残す。"""
        end = self.clock()
        rec: dict = {"kind": "step", "it": it, "pattern": pattern, "no": no, "at": end, **mark}
        if scenario:
            rec["scenario"] = scenario
        error = mark.get("error", "")
        if mark and not error:
            self._append(rec)
            return
        try:
            self._take(rec, name, rid, start, end, page, db, log, before, mask)
        except Exception as e:
            rec["capture_error"] = f"{type(e).__name__}: {e}"[:300]
            if not error:   # 行は残してから投げ直す（行が無いと、前の回の結果が出てしまう）
                self._seal(rec)
                self._append(rec)
                raise
        self._seal(rec)
        self._append(rec)

    def _take(self, rec: dict, name: str, rid: str | None, start: str, end: str, page, db: list[dict], log: bool, before: dict,
              mask: list | None = None) -> None:
        img = self._shot(page, f"{name}.png", mask)
        if img:
            rec["image"] = img
        if log:
            lines = self.logs(start, end, rid)
            (self.dir / f"{name}.log").write_text("".join(mask_log(ln) + "\n" for ln in lines), encoding="utf-8")
            rec["log"] = f"{name}.log"
        if db:
            tables, masked = [], set()
            for i, d in enumerate(db):
                t = str(d["table"])
                personal = self.ent.get(t, {}).get("personal") or []
                rows_b, total_b = before[i]
                rows_a, total_a = self.select(t, str(d.get("where") or ""), d.get("newest"))
                b, mb = mask_rows(rows_b, personal)
                a, ma = mask_rows(rows_a, personal)
                masked |= set(mb) | set(ma)
                entry = {"table": t, "name": self.ent.get(t, {}).get("name", ""), "where": str(d.get("where") or ""),
                         "key": self.ent.get(t, {}).get("key") or [], "labels": self.ent.get(t, {}).get("labels") or {},
                         "total_before": total_b, "total_after": total_a,
                         "truncated": len(rows_b) < total_b or len(rows_a) < total_a, "before": b, "after": a}
                if d.get("newest"):
                    entry["newest"] = int(d["newest"])
                tables.append(entry)
            (self.dir / f"{name}.db.json").write_text(
                json.dumps({"tables": tables, "masked": sorted(masked)}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            rec["db"] = f"{name}.db.json"

    def expect(self, it: str, pattern: str, no: int, actual: str, result: str, page=None, mask: list | None = None) -> None:
        """期待値 no の確かめ（actual と OK・NG）。page を渡すと確かめた画面も残す。"""
        if result not in ("OK", "NG"):
            raise ValueError("result は OK か NG")
        rec = {"kind": "expect", "it": it, "pattern": pattern, "no": no, "actual": actual, "result": result, "at": self.clock()}
        img = self._shot(page, f"{self._free(request_id(it, pattern, no, 'E'))}.png", mask)
        if img:
            rec["image"] = img
        self._seal(rec)
        self._append(rec)


if __name__ == "__main__":   # 道具として直接は呼ばない（E2E から import する）
    sys.exit("evidence_capture は E2E のテストから import して使う（使い方は先頭の説明）")
