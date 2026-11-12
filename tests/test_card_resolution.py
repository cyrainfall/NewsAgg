# -*- coding: utf-8 -*-
"""今日观点卡的解析：自动入口必须把卡带进账本（ADR-0037）。

## 为什么这个测试必须存在

2026-11-10 实测：`publish_daily.py` 调 `publish.py` 时从来不传 `--card-file`，
于是账本里每篇长文 `card_file=null`。三个后果都不是「少一个字段」那么轻：

1. 循环 C 无法把表现数据归因回卡——ADR-0037 的目的直接消失；
2. 同结构冷却失去依据（11-09 那篇「刚用过」在确定性判据里不可见）；
3. 谁在复用同一张卡只能靠人回忆。

这里钉住解析顺序（sidecar 优先、plan 兜底、卡不存在要报警）与一条更重要的
纪律：**缺卡不拦发布**。卡是记录问题，内容才是内容问题；把记录缺失做成发布
失败，等于用一次静默的空稿换一次失败（ADR-0011 同族：别让不可逆动作承担可修的错误）。

跑法：python -m unittest tests.test_card_resolution -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import publish_daily  # noqa: E402


def _repo(td: str) -> Path:
    repo = Path(td)
    (repo / "knowledge" / "cards").mkdir(parents=True)
    (repo / "growth" / "data").mkdir(parents=True)
    return repo


def _card(repo: Path, name: str) -> None:
    (repo / "knowledge" / "cards" / name).write_text(
        "---\nstatus: active\n---\n\n# 卡\n", encoding="utf-8")


class CardResolutionTest(unittest.TestCase):

    def test_sidecar_wins(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo, "x.md")
            (repo / "growth" / "data" / "card-2026-11-11.txt").write_text(
                "x.md\n", encoding="utf-8")
            got = publish_daily.resolve_card(repo, "2026-11-11")
            self.assertEqual(got["file"], "x.md")
            self.assertEqual(got["source"], "card-<date>.txt")
            self.assertEqual(got["warnings"], [])

    def test_sidecar_tolerates_bullet_and_blank_lines(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo, "y.md")
            (repo / "growth" / "data" / "card-2026-11-11.txt").write_text(
                "\n\n- y.md  \n", encoding="utf-8")
            self.assertEqual(publish_daily.resolve_card(repo, "2026-11-11")["file"], "y.md")

    def test_plan_line_is_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo, "z.md")
            (repo / "growth" / "data" / "plan-2026-11-11.md").write_text(
                "# 计划\n\ncard: z.md\n\n正文……\n", encoding="utf-8")
            got = publish_daily.resolve_card(repo, "2026-11-11")
            self.assertEqual(got["file"], "z.md")
            self.assertEqual(got["source"], "plan-2026-11-11.md")

    def test_sidecar_beats_plan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo, "a.md")
            _card(repo, "b.md")
            (repo / "growth" / "data" / "card-2026-11-11.txt").write_text("a.md", encoding="utf-8")
            (repo / "growth" / "data" / "plan-2026-11-11.md").write_text(
                "card: b.md\n", encoding="utf-8")
            self.assertEqual(publish_daily.resolve_card(repo, "2026-11-11")["file"], "a.md")

    def test_missing_card_file_warns_but_does_not_raise(self) -> None:
        """sidecar 指向不存在的卡 → 报 warning、返回 None，绝不抛异常拦住发布。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            (repo / "growth" / "data" / "card-2026-11-11.txt").write_text(
                "ghost.md\n", encoding="utf-8")
            got = publish_daily.resolve_card(repo, "2026-11-11")
            self.assertIsNone(got["file"])
            self.assertTrue(any("ghost.md" in w for w in got["warnings"]))

    def test_no_card_anywhere_warns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            got = publish_daily.resolve_card(repo, "2026-11-11")
            self.assertIsNone(got["file"])
            self.assertTrue(any("card-<日期>.txt" in w for w in got["warnings"]))


if __name__ == "__main__":
    unittest.main()
