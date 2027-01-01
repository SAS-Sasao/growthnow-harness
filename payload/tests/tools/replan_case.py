"""計画の見直しの試験に使う、架空の販売管理の PJ。了承済みの見本（第 1 版と第 2 版の差の 1 枚）と同じ数になる原本を作る。

- 第 1 版: 画面 24・機能 26 の前提で契約した計画。2027-03-05 に双方が承認した
- 第 2 版: 要件定義の終わりに画面 35・機能 31 に増え、実装の人を 3 名足す案。承認はまだ
"""
import contextlib
import datetime as dt
import itertools
import pathlib
import shutil

import yaml

import doc_style as ST
import plan_review as PV

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
CATALOG = FIXTURES / "replan-documents.yaml"   # 試験だけの目録と体裁。案件が自分の物を直しても、試験は変わらない
STYLE = FIXTURES / "replan-style.yaml"
PLAN = "docs/01-requirements/04-plan/plan.yaml"
EST = "docs/01-requirements/04-plan/estimate.yaml"
RISKS = "docs/01-requirements/04-plan/risks.yaml"
FR = "docs/01-requirements/03-system/functional-requirements.yaml"
SH = "docs/01-requirements/02-business/stakeholders.yaml"
CHANGES = "docs/00-project/changes.yaml"
PHASES = "docs/00-project/phases.yaml"
REQ_END, RAISED = dt.date(2027, 5, 28), dt.date(2027, 5, 31)

NAMES = {"2": "要件定義", "3": "設計（基本・詳細）", "5": "実装", "6": "内部結合テスト", "8": "総合テスト",
         "13": "プロジェクト管理（会議体の運営・問合せと未決の管理・変更の管理）"}
COST_1 = {"2": 55400, "3": 27388, "5": 31122, "6": 6536, "8": 8403, "13": 28384}   # 千円
COST_2 = {"2": 55400, "3": 32588, "5": 36834, "6": 8793, "8": 9742, "13": 30605}


def read(root, rel):
    return yaml.safe_load((root / rel).read_text(encoding="utf-8"))


def doc(did: str) -> dict:
    """試験の目録の 1 件。"""
    return next(d for d in yaml.safe_load(CATALOG.read_text(encoding="utf-8"))["documents"] if d["id"] == did)


def _forget() -> None:
    """体裁の控えを全部消す（字の大きさ・色・字体も、読んだ体裁の値を控えている）。"""
    for f in vars(ST).values():
        if hasattr(f, "cache_clear"):
            f.cache_clear()


@contextlib.contextmanager
def own_style():
    """体裁を、試験だけの写しで当てる。"""
    was, ST.STYLE = ST.STYLE, STYLE
    _forget()
    try:
        yield
    finally:
        ST.STYLE = was
        _forget()


def write(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


_NEW = itertools.count(1)


def put(root, plan):
    """PJ 計画を書く。uid の無い行と、写して重なった 2 つ目からの行には、新しい印を振る（人が足した行に、道具が印を振った後の形）。"""
    for kind, rows in (("w", (plan.get("wbs") or {}).get("items") or []), ("p", (plan.get("master_schedule") or {}).get("phases") or [])):
        seen = set()
        for x in rows:
            if not x.get("uid") or x["uid"] in seen:
                x["uid"] = f"{kind}-new{next(_NEW)}"
            seen.add(x["uid"])
    write(root, PLAN, plan)


def _plan(v2: bool) -> dict:
    stones = [("契約", "2027-03-05"), ("要件の承認", "2027-05-28"), ("設計の承認", "2027-09-17" if v2 else "2027-08-27"),
              ("実装の終わり", "2027-11-12" if v2 else "2027-10-29"), ("受入の承認", "2027-12-20"), ("稼働", "2028-01-11")]
    build = {"3": ("2027-06-01", stones[2][1]), "5": ("2027-07-05", stones[3][1])}
    items = [{"uid": f"w-req{i}", "phase": "2", "area": "共通", "scope": "共通", "task": "要件定義", "deliverable": f"要件 {i}", "by": "PM", "steps": [],
              "start": s, "end": e, "status": "完了" if v2 else "未着手", **({"actual_start": s, "actual_end": e} if v2 else {})}
             for i, (s, e) in enumerate([("2027-03-08", "2027-04-02"), ("2027-04-05", "2027-05-28")], 1)]
    items += [{"uid": f"w-all{n}", "phase": n, "area": "アプリ", "scope": "共通", "task": NAMES[n], "deliverable": NAMES[n], "by": "PM", "steps": [],
               "start": s, "end": e, "status": "未着手"} for n, (s, e) in build.items()]
    return {
        "meta": {"title": "PJ 計画"},
        "milestones": [{"uid": f"m-{i}", "name": n, "date": d} for i, (n, d) in enumerate(stones)],
        "master_schedule": {"phases": [{"uid": "p-2", "id": "PH-2", "name": "要件定義", "start": "2027-03", "end": "2027-05", "wbs": ["2"], "gate": "req/v1"},
                                       {"uid": "p-3", "id": "PH-3", "name": "設計", "start": "2027-06", "end": "2027-08", "wbs": ["3"]},
                                       {"uid": "p-5", "id": "PH-5", "name": "実装", "start": "2027-07", "end": "2027-10", "wbs": ["5"]}]},
        "staffing": [{"team": "実装（いちばん多い月）", "count": 17 if v2 else 14, "side": "開発側"}],
        "meetings": [{"name": "ステアリング会議", "frequency": "月 1 回"}, {"name": "発注元の分科会", "frequency": "月 2 回"}],
        "schedule": [{"wbs": k, "task": n, "start": "2027-03-08", "end": "2027-05-28"} for k, n in NAMES.items()],
        "wbs": {"holidays": [], "items": items},
    }


def _estimate(v2: bool) -> dict:
    sizes = [{"unit": "画面", "count": 35, "from": "画面一覧"}, {"unit": "機能", "count": 31, "from": "機能要件（種類が機能）"},
             {"unit": "帳票", "count": 5, "from": "機能要件（種類が帳票）"}]
    if not v2:
        sizes[0].update(override=24, reason="契約の前提")
        sizes[1].update(override=26, reason="契約の前提")
    cost = COST_2 if v2 else COST_1
    return {"meta": {"title": "見積もり"}, "scope_basis": {"sizes": sizes}, "method": {"day_rate": 1000},
            "items": [{"id": f"ES-{i:02d}", "wbs": f"{k}.1", "effort_days": v} for i, (k, v) in enumerate(cost.items(), 1)]}


def _risks(v2: bool) -> dict:
    rows = [{"id": "RK-01", "kind": "リスク", "text": "稼働が、今のパッケージの保守の期限（2028-03-31）に間に合わない",
             "impact": "高", "likelihood": "高" if v2 else "中", "status": "対応中",
             "response": "2027-10-29 に進み具合を確かめ、遅れていれば稼働の後に回す画面を決める"},
            {"id": "RK-02", "kind": "リスク", "text": "変わらないリスク", "impact": "中", "likelihood": "低", "status": "未着手", "response": "見守る"},
            {"id": "IS-01", "kind": "課題", "text": "課題は差に出さない", "status": "対応中"}]
    if v2:
        rows.append({"id": "RK-03", "kind": "リスク", "text": "足した 3 名の立ち上がりが遅れる", "impact": "中", "likelihood": "中",
                     "status": "未着手", "response": "2027-07 の設計のレビューから参加する"})
    return {"items": rows}


def apply_plan(root: pathlib.Path, v2: bool) -> None:
    write(root, PLAN, _plan(v2))
    write(root, EST, _estimate(v2))
    write(root, RISKS, _risks(v2))


def scope_of(screens: int, functions: int) -> dict:
    return {"items": [{"id": f"FN-{i:03d}", "kind": "機能", "name": f"機能 {i}"} for i in range(1, functions + 1)]
            + [{"id": f"FN-{i:03d}", "kind": "帳票", "name": f"帳票 {i}"} for i in range(101, 106)],
            "screens": [{"id": f"SC-{i:03d}", "name": f"画面 {i}"} for i in range(1, screens + 1)]}


def make(root: pathlib.Path, approved: bool = True) -> pathlib.Path:
    """第 1 版の計画の PJ。approved なら、契約の計画を双方が承認した所まで進める。"""
    (root / "docs").mkdir(parents=True, exist_ok=True)
    shutil.copy(CATALOG, root / "docs/documents.yaml")
    apply_plan(root, False)
    write(root, FR, scope_of(24, 26))
    assert PV.init(root) == 0
    if approved:
        approve_first(root)
    return root


def approve_first(root: pathlib.Path) -> None:
    """始めの計画の写しを取り、契約で双方が承認した所まで進める。"""
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=dt.date(2027, 3, 1)) == 0
    human(root, "1", contract_change="不要")
    assert PV.approve(root, "1", "受託側", "開発側の PM", "2027-03-05") == 0
    assert PV.approve(root, "1", "発注元", "ステアリング会議", "2027-03-05") == 0


def human(root: pathlib.Path, rid: str, **fields) -> None:
    """人が書く欄を入れる（道具は書かない）。"""
    d = read(root, PV.FILE)
    next(r for r in d["reviews"] if r["id"] == rid).update(fields)
    write(root, PV.FILE, d)


def origins(root: pathlib.Path, rid: str, value) -> None:
    """足した作業の元を書く（道具は行だけを置く）。value は値か、行を受けて値を返す関数。"""
    rows = next(r for r in read(root, PV.FILE)["reviews"] if r["id"] == rid)["added"]
    human(root, rid, added=[{**x, "from": value(x) if callable(value) else value} for x in rows])


def mark_in(root: pathlib.Path, version: int, phase: str, name: str, step: str = "") -> str:
    """計画の版の写しにある、作業の印（step を書けば、その手順の印）。name は成果物の名前。"""
    return next(k for k, v in PV.copy_of(root, version)["works"].items() if v[1] == phase and v[2][3] == name) + (f"#{step}" if step else "")


ASKS = [{"ask": "増えた画面と機能を、稼働の日までに作るか", "proposal": "作る。人を 3 名足し、稼働の日は変えない",
         "otherwise": "下の「ほかの案」から選ぶ", "due": "2027-06-04"},
        {"ask": "増える費用を、変更契約で結ぶか", "proposal": "結ぶ。増える額は {費用の差}", "otherwise": "設計に入れない", "due": "2027-06-11"}]
NOTES = [{"part": "範囲", "item": "画面", "why": "業務の分科会で、マスタの管理と照会の画面が要ると分かった"},
         {"part": "範囲", "item": "機能", "why": "パスワードの再設定や営業日の登録など、運用に要る機能を足した"},
         {"part": "日程", "item": "設計の承認", "why": "設計する画面と機能が増えた"},
         {"part": "日程", "item": "実装の終わり", "why": "人を足して、設計の遅れのうち 1 週間を取り戻す"},
         {"part": "日程", "item": "受入の承認", "why": ""}, {"part": "日程", "item": "稼働", "why": ""},
         {"part": "体制", "item": "実装（いちばん多い月）", "why": "2027-08 から 2027-11 まで"}, {"part": "体制", "item": "発注元の分科会", "why": ""},
         {"part": "日程", "item": "延びた作業", "why": "設計する画面と機能が増えた"},
         {"part": "費用", "item": "工数の合計", "why": "足した画面と機能の分"}]   # 社内の記録だけに残る（差の 1 枚には出ない）
ALTERNATIVES = [{"plan": "足した画面と機能を、稼働の後に作る", "cost_diff": 0, "cost_note": "後で別に見積もる", "go_live": "2028-01-11",
                 "why_not": "マスタを画面で直せず、稼働の後の手作業が増える"},
                {"plan": "人を足さず、稼働を後ろへずらす", "cost_diff": 16729000, "go_live": "2028-03-06",
                 "why_not": "今のパッケージの保守の期限まで 1 か月に満たない"}]


def second(root: pathlib.Path) -> pathlib.Path:
    """要件定義の終わりに第 2 版の案を起こし、人が理由・ほかの案・契約の変更の要否を書いた所まで。"""
    apply_plan(root, True)
    write(root, FR, scope_of(35, 31))
    assert PV.propose(root, trigger="フェーズの終わり", refs=["PH-2"], today=RAISED,
                      reason="要件を決めた結果、画面と機能の数が、契約のときの前提より増えた") == 0
    human(root, "2", asks=ASKS, notes=NOTES, alternatives=ALTERNATIVES, meeting="ステアリング会議", contract_change="要")
    return root


def _sample_works(v2: bool) -> list[dict]:
    """見本の作業: 設計 29 件（うち 3 件をやめ、26 件を延ばす）と、実装 12 件（どれも延ばし、終わりは区切り「実装の終わり」より 1 週間後）。"""
    def rows(n, count, start, before, after):
        return [{"uid": f"w-{n}-{i:02d}", "phase": n, "area": "アプリ", "scope": "共通", "task": NAMES[n], "deliverable": f"{'帳票' if n == '3' and i > 26 else '画面'} {i:02d}", "by": "PM", "steps": [],
                 "start": start, "end": after if v2 else before, "status": "未着手"} for i in range(1, count + 1)]
    return rows("3", 26 if v2 else 29, "2027-06-01", "2027-08-27", "2027-09-17") + rows("5", 12, "2027-07-05", "2027-10-29", "2027-11-19")


def sample(root: pathlib.Path) -> pathlib.Path:
    """了承済みの見本（差の 1 枚）と同じ値の PJ。第 2 版の案を起こし、人が理由を書いた所まで。"""
    make(root, approved=False)

    def put(v2):
        plan = read(root, PLAN)
        plan["wbs"]["items"] = plan["wbs"]["items"][:2] + _sample_works(v2)
        write(root, PLAN, plan)
    put(False)
    approve_first(root)
    second(root)
    put(True)
    assert PV.propose(root, rid="2", today=RAISED) == 0      # 写しを取り直す
    why = {"フェーズの終わり（実装）": "足した画面の試験と直しを、実装の終わりの確かめの後に続ける", "延びた作業": "設計する画面と機能が増えた",
           "消えた作業": "帳票の 1 つを作らないと決めた（CR-002）"}
    human(root, "2", notes=[n for n in NOTES if n["item"] not in why] + [{"part": "日程", "item": k, "why": v} for k, v in why.items()])
    return root
