"""全員が使う画面の使う人の足し忘れ（spec_check の V6。backlog 637）。

参画者を足したとき、ログイン・メニュー・パスワードの変更・エラーの案内・ヘルプの使う人に足し忘れると、
画面と使う人の表で、共通の画面が社内の画面に数えられる（表の形が黙って変わる）。
"""
import pathlib
import textwrap

import pytest
import spec_check

PEOPLE = ["SH-01", "SH-02", "SH-03", "SH-04", "SH-05"]


def repo(root: pathlib.Path, screens: list[str], design: str = "") -> pathlib.Path:
    """社内の 5 役割（SH-01〜05）と社外の 1 役割（SH-90）。SH-05 は受注の画面だけを使う前提で、画面の行は引数で渡す。"""
    sh = "".join(f"  - {{id: {i}, role: 役割 {i}, side: 発注元}}\n" for i in PEOPLE) + "  - {id: SH-90, role: 取引先の担当, side: 発注元の取引先}\n"
    files = {
        "project.yaml": "project: {business: sales}\n",
        "docs/01-requirements/02-business/stakeholders.yaml": "items:\n" + sh,
        "docs/01-requirements/03-system/functional-requirements.yaml":
            "items:\n  - {id: FN-001, title: 受注の登録}\nscreens:\n  - {id: SC-09, name: 受注登録, type: 登録・更新, users: "
            f"[{', '.join(PEOPLE)}], functions: [FN-001]}}\n" + "".join(f"  - {s}\n" for s in screens),
    }
    if design:
        files["docs/02-design/02-screens/screens.yaml"] = textwrap.dedent(design)
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return root


def v6(root: pathlib.Path) -> list[str]:
    rep = spec_check.Report()
    spec_check.check_screens(spec_check.Repo(root, rep), rep)
    return [i["msg"] for i in rep.items if i["code"] == "V6"]


def screen(no: int, name: str, kind: str, users: list[str]) -> str:
    return f"{{id: SC-{no:02d}, name: {name}, type: {kind}, users: [{', '.join(users)}]}}"


@pytest.mark.parametrize("name, kind", [("ログイン", "ログイン・認証"), ("メニュー", "メニュー"), ("パスワードの変更", "登録・更新"),
                                        ("エラー案内", "照会"), ("ヘルプ", "照会")])
def test_全員が使う画面に_社内の役割が_1_つか_2_つだけ無いと知らせる(tmp_path, name, kind):
    got = v6(repo(tmp_path / "1", [screen(1, name, kind, PEOPLE[:4] + ["SH-90"])]))
    assert len(got) == 1 and "SC-01" in got[0] and "SH-05" in got[0] and "SH-90" not in got[0], got
    got = v6(repo(tmp_path / "2", [screen(1, name, kind, PEOPLE[:3])]))
    assert len(got) == 1 and "SH-04" in got[0] and "SH-05" in got[0], got


def test_全員がそろう画面_半分しか使わない画面_全員向けでない画面_使う人が未定の画面は知らせない(tmp_path):
    assert v6(repo(tmp_path, [screen(1, "ログイン", "ログイン・認証", PEOPLE), screen(2, "管理のメニュー", "メニュー", PEOPLE[:2]),
                              screen(3, "受注の一覧", "一覧", PEOPLE[:4]), "{id: SC-04, name: ヘルプ, type: 照会, users: [TBD]}",
                              screen(5, "取引先のログイン", "ログイン・認証", ["SH-90"])])) == []


def test_設計の画面の権限の役割が_要件の使う人に無いと知らせる(tmp_path):
    design = """
        items:
          - {id: SC-09, name: 受注登録, roles: [SH-01, SH-90]}
          - {id: SC-10, name: 要件に無い画面, roles: [SH-01]}
        """
    got = v6(repo(tmp_path, [], design))
    assert len(got) == 1 and "SC-09" in got[0] and "SH-90" in got[0] and "SH-01" not in got[0], got


@pytest.mark.parametrize("name", ["取込エラー一覧", "エラーデータの修正", "ヘルプデスクの受付一覧", "初期パスワードの発行"])
def test_名前に_エラー_ヘルプ_パスワード_があるだけの業務の画面は知らせない(tmp_path, name):
    assert v6(repo(tmp_path, [screen(1, name, "一覧", PEOPLE[:4])])) == []
