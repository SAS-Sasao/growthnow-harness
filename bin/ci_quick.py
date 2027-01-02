#!/usr/bin/env python3
"""ci_quick — CI の最初に回す、決まりの見張りのテストの一覧（ci.yml の quick の job）。

    python3 bin/ci_quick.py root       # 根から見たファイル（tests/harness の下）
    python3 bin/ci_quick.py payload    # payload から見たファイル（tests/tools の下）

番号の形・項目の日本語名・置き場所の直書き・客先向けの語のような決まりの違反は、短いテストで分かる。一番遅い組が終わるまで
待たせずに、先に知らせる。ここに載せても後の全件（root と shard の job）からは外さない。
足すのは、短く（目安の秒が 90 以下）、決まりの違反を見るテストだけ。
"""
from __future__ import annotations

import sys

ROOT = ("agent_models", "blank_words", "build_docs", "ci_shard", "client_words", "conduct_map", "conflict_markers", "dev_skills",
        "git_start", "headless_env", "listing_marks", "methods_pages", "no_graphql", "pinned_fetches", "project_ci", "release_flow", "source_yaml_entry", "yaml_flow")
PAYLOAD = ("agent_models", "ci_shard", "customer_words", "gen_fingerprint", "git_start", "headless_env", "id_shapes",
           "id_shapes_methods", "import_base", "lead_conduct", "methods", "naming", "no_legacy_paths", "no_phase_lists",
           "render_labels", "usage_report")
SIDES = {"root": ("tests/harness", ROOT), "payload": ("tests/tools", PAYLOAD)}


def paths(side: str) -> list[str]:
    folder, names = SIDES[side]
    return [f"{folder}/test_{name}.py" for name in names]


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in SIDES:
        sys.exit("使い方: python3 bin/ci_quick.py root|payload")   # 空のまま pytest に渡すと全件を回してしまう
    print("\n".join(paths(sys.argv[1])))
