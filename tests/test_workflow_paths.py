# -*- coding: utf-8 -*-
"""守卫：CI workflow 不得再引用已归档的路径。

2026-12 重构把 newsagg-collect / newsagg-triage / GROWTH.md / growth/engine.py 等移进
archive/，但 newsagg-tests.yml 还留着 `bash -n .../run_all.sh` —— 下次 push 就红。
这条测试把「workflow 引用了已归档路径」变成显式红灯，避免重构后 CI 静默失效。
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

ARCHIVED = [
    ".agents/skills/newsagg-collect",
    ".agents/skills/newsagg-triage",
    "run_all.sh",
    "growth/engine.py",
    "growth/craft.py",
    "growth/claim.py",
    "GROWTH.md",
    "CRAFT.md",
]


def _without_comments(text: str) -> str:
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


class WorkflowArchivedPathTest(unittest.TestCase):
    def test_workflows_do_not_reference_archived_paths(self):
        files = sorted(WORKFLOWS.glob("*.yml"))
        self.assertTrue(files, "没有找到任何 workflow 文件")
        for wf in files:
            text = _without_comments(wf.read_text(encoding="utf-8"))
            for token in ARCHIVED:
                self.assertNotIn(
                    token, text,
                    f"{wf.name} 仍引用已归档路径 {token!r}；请改指向仍存在的脚本或删掉该步骤",
                )


if __name__ == "__main__":
    unittest.main()
