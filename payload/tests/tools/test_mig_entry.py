"""/mig-team の入口の確かめ（tools/mig_entry.py）。案件種別・対象のまとまり・現行資産のパス。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import mig_entry  # noqa: E402


def make(tmp: pathlib.Path, project: str) -> pathlib.Path:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "project.yaml").write_text(f"project: {project}\n", encoding="utf-8")
    return tmp


def test_スクラッチと未定は理由を出して止める(tmp_path, capsys):
    root = make(tmp_path / "a", "{project_type: standard}")
    assert mig_entry.main(["--root", str(root)]) == 1
    assert "スクラッチ" in capsys.readouterr().err
    root = make(tmp_path / "b", '{project_type: "{{PROJECT_TYPE}}"}')
    assert mig_entry.main(["--root", str(root)]) == 1
    assert "未定" in capsys.readouterr().err


def test_混在はマイグレのまとまりだけ_マイグレは_scopes_が無くても通る(tmp_path, capsys):
    root = make(tmp_path / "a", "{project_type: migration, data_migration: 無, scopes: [{area: 受注, type: マイグレ, method: rewrite, data_migration: 有},"
                                " {area: 在庫, type: スクラッチ}]}")
    assert mig_entry.check(root) == ([], [{"area": "受注", "method": "rewrite", "data_migration": "有"}])
    root = make(tmp_path / "b", "{project_type: migration}")
    assert mig_entry.check(root) == ([], [{"area": "案件の全体", "method": "", "data_migration": "有"}])
    assert mig_entry.main(["--root", str(root)]) == 0
    assert "方式: 未確定" in capsys.readouterr().out


def test_現行資産のパスは在ってリポジトリの外(tmp_path):
    root = make(tmp_path / "repo", "{project_type: migration}")
    (root / "legacy").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    assert mig_entry.check(root, str(outside))[0] == []
    assert "リポジトリの中" in mig_entry.check(root, str(root / "legacy"))[0][0]
    assert "ディレクトリとして無い" in mig_entry.check(root, str(tmp_path / "none"))[0][0]
    assert "中に案件のリポジトリがある" in mig_entry.check(root, str(tmp_path))[0][0]   # 親を渡す
