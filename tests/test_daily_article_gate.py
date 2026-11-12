# -*- coding: utf-8 -*-
"""长文日更闸：缺稿必须报红，而不是「合法跳过」（2026-11-12 用户指令）。

## 为什么这条必须有一个测试

在 2026-11-12 之前，「当天没有成稿」是**设计内的合法结果**：`publish_daily.py`
把它写成 `{"skipped": "当天无成稿+封面"}`，`ok` 仍然是 `true`。于是：

- 11-10：09:00 主动判定不写 → 21:00 报 `ok: true`；
- 11-11：09:00 什么都没产出 → 21:00 还是 `ok: true`。

两天连续空窗，两天的报告都是绿的。看板上「一切正常」，实际上一个增长点都没跑。
用户指令把这层语义改掉了：**长文每天必须一篇**。缺稿是上游失败，必须在发布当天
就变红，否则「保证」只是口号。

这里钉住的边界同样重要——下面这些**不是**失败，否则闸门会天天误报：
探针队列不存在、显式 `--skip-probes` / `--skip-article`、「今天已发过长文」。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import publish_daily  # noqa: E402


class MissingArticleReportTest(unittest.TestCase):

    def test_missing_article_is_an_error_not_a_skip(self) -> None:
        blk = publish_daily.missing_article_report("2026-11-11")
        self.assertTrue(blk["missing"])
        self.assertTrue(blk["required"])
        self.assertEqual(blk["severity"], "error")
        self.assertIn("09:00", blk["how_to_fix"])

    def test_missing_article_makes_the_run_fail(self) -> None:
        report = {"probes": {"skipped": "--skip-probes"},
                  "article": publish_daily.missing_article_report("2026-11-11")}
        self.assertFalse(publish_daily.overall_ok(report))


class OverallOkTest(unittest.TestCase):
    """哪些情形仍然算成功——闸门不能把「本来没事」判成失败。"""

    def test_probe_queue_missing_is_legal(self) -> None:
        report = {"probes": {"stage": "input", "queue_exists": False,
                             "message": "队列不存在"},
                  "article": {"ok": True}}
        self.assertTrue(publish_daily.overall_ok(report))

    def test_explicit_skips_are_legal(self) -> None:
        report = {"probes": {"skipped": "--skip-probes"},
                  "article": {"skipped": "--skip-article"}}
        self.assertTrue(publish_daily.overall_ok(report))

    def test_already_published_today_is_legal(self) -> None:
        report = {"probes": {"ok": True},
                  "article": {"skipped": "今天已发过长文（ADR-0014 每日 1 篇）"}}
        self.assertTrue(publish_daily.overall_ok(report))

    def test_probe_failure_fails_the_run(self) -> None:
        report = {"probes": {"ok": False, "rc": 1, "stage": "auth"},
                  "article": {"ok": True}}
        self.assertFalse(publish_daily.overall_ok(report))

    def test_article_publish_failure_fails_the_run(self) -> None:
        report = {"probes": {"skipped": "--skip-probes"},
                  "article": {"ok": False, "verdict": "publish_failed"}}
        self.assertFalse(publish_daily.overall_ok(report))

    def test_skip_flag_does_not_mask_missing_article(self) -> None:
        """`--skip-article` 是显式动作；缺稿是隐式失败，两者不能混为一谈。"""
        report = {"probes": {"skipped": "--skip-probes"},
                  "article": {"skipped": "--skip-article"}}
        self.assertTrue(publish_daily.overall_ok(report))
        report["article"] = publish_daily.missing_article_report("2026-11-11")
        self.assertFalse(publish_daily.overall_ok(report))


if __name__ == "__main__":
    unittest.main()
