# -*- coding: utf-8 -*-
"""叙事观测镜的消费者（ADR-0057：测试必须有人跑）。

刻意**不测**「哪篇写得更好」——那是读者说了算，不是断言说了算。
这里钉的是：观测镜不撒谎（只观察、不判定、不拦发、不误读元信息）。
"""
from __future__ import annotations

import io
import unittest
from pathlib import Path

from growth import craft

ROOT = Path(__file__).resolve().parents[1]
ORIG = ROOT / "outputs" / "2026-11-05-ai-takes-entry-level-jobs.md"
REWRITE = ROOT / "growth" / "data" / "craft-rewrite-2026-11-05.md"


class TestObserveIsNotAJudge(unittest.TestCase):
    def test_no_verdict_fields(self):
        """观测镜绝不能长出 score / passed / ok —— 一长出来就会被接成硬门。"""
        o = craft.observe("# 标题\n\n一句话。\n")
        for forbidden in ("score", "passed", "ok", "gate", "reject", "fail"):
            self.assertNotIn(forbidden, o, f"{forbidden} 会把观测镜变成发布门")

    def test_reminders_are_questions_not_judgements(self):
        """提醒是问句，不是「不合格」。"""
        o = craft.observe("# 标题\n\n一句话。\n")
        self.assertIsInstance(o["reminders"], list)
        for r in o["reminders"]:
            self.assertIsInstance(r, str)
            self.assertNotIn("不合格", r)
            self.assertNotIn("拒发", r)

    def test_empty_and_short_input_do_not_crash(self):
        for t in ("", "# 只有标题", "没有标题的一句话。"):
            o = craft.observe(t)
            self.assertIn("chars", o)
            self.assertIn("ending_shape", o)
            self.assertGreaterEqual(o["chars"], 0)

    def test_observe_is_deterministic(self):
        t = "# t\n\n他接过凭证，翻到下一页。\n\n所以判断是空的。"
        self.assertEqual(craft.observe(t), craft.observe(t))


class TestBodyOnly(unittest.TestCase):
    def test_meta_sections_are_not_read_as_prose(self):
        """第一版把文末「改写说明」表格读进了正文，量到自己的说明书。"""
        t = "# 真标题\n\n一沓凭证递到新人手里，让他核对。\n\n## 改写说明（不是正文）\n\n| 原稿 | 重写 |\n|---|---|\n| 一沓凭证递到新人手里 | 他接过凭证 |\n"
        o = craft.observe(t)
        self.assertNotIn("改写说明", o.get("title", ""))
        # 表格里的「他接过凭证」不能被当成正文在场帧
        samples = " ".join(o["embodied_frame_samples"])
        self.assertNotIn("|", samples)
        self.assertLess(o["chars"], 200)

    def test_blockquote_meta_is_stripped(self):
        t = "# 标题\n\n> 这一行是元说明，不是正文：他接过凭证。\n\n正文只有一句。"
        o = craft.observe(t)
        self.assertNotIn("元说明", " ".join(o["embodied_frame_samples"]))


class TestEmbodiedFrames(unittest.TestCase):
    def test_action_frame_is_detected(self):
        """「一沓凭证递到新人手里」必须被看见——这是 CRAFT.md 1.2 的核心形状。"""
        frames = craft._embodied_frames("一沓凭证递到新人手里，让他核对")
        self.assertTrue(frames, "最典型的在场帧被漏检，说明观测镜失明")

    def test_argumentative_sentence_is_not_a_frame(self):
        """「他设想了一个部门：整理资料、核对报表」是论证，不是画面。"""
        frames = craft._embodied_frames(
            "他设想了一个业务规模基本稳定的部门：原本要招几个助理整理资料、核对报表、起草方案")
        self.assertEqual(frames, [], "论证句被误标成在场帧")

    def test_long_sentence_is_not_a_frame(self):
        long = "他打开屏幕看着那一长串数字然后慢慢把每一笔都核对了一遍又退回重做还记下原因"
        self.assertEqual(craft._embodied_frames(long), [])


class TestInternalLeaks(unittest.TestCase):
    """编辑部的工作台不能出现在读者的稿子里（2026-11-12 那篇开口就是「候选池」）。"""

    def test_pipeline_words_are_reported(self):
        o = craft.observe("# 标题\n\n今天候选池里有三条放在一起看很有意思。\n")
        self.assertEqual(o["internal_leak_words"], ["候选池"])
        self.assertTrue(
            any("内部词汇" in r for r in o["reminders"]),
            "漏了内部词却没提醒，等于观测镜对这种错失明",
        )

    def test_clean_prose_has_no_leak(self):
        o = craft.observe("# 标题\n\n一沓凭证递到新人手里。\n")
        self.assertEqual(o["internal_leak_words"], [])

    def test_leak_is_not_a_gate(self):
        """泄漏是观察值，不是 hard_fail：观测镜不拦发（CRAFT.md 第 2 节）。"""
        o = craft.observe("# 标题\n\n今天候选池里有三条。\n")
        for forbidden in ("score", "passed", "gate", "reject"):
            self.assertNotIn(forbidden, o)


class TestRemindersAreDeduplicated(unittest.TestCase):
    def test_no_duplicate_reminders(self):
        """同一句话不该出现两遍——旧版把「没有声音」追加了两次。"""
        o = craft.observe("# 标题\n\n今天候选池里有三条放在一起看很有意思。\n")
        self.assertEqual(len(o["reminders"]), len(set(o["reminders"])))


class TestRewrite20261112(unittest.TestCase):
    """11-12 那篇被用户判为「不像给读者读的文章」：这里钉住它的重写稿与那笔账。"""

    REWRITE12 = ROOT / "growth" / "data" / "craft-rewrite-2026-11-12.md"
    # 首发原稿已被用户删除、正文已替换成修订版；原稿留档在这里（见其文件头的说明）。
    ORIG12 = ROOT / "growth" / "data" / "superseded-2026-11-12-self-hosted-llm-ops-cost.md"
    LIVE12 = ROOT / "outputs" / "2026-11-12-self-hosted-llm-ops-cost.md"

    def test_original_leaked_pipeline_vocabulary(self):
        o = craft.observe(craft.load(self.ORIG12))
        self.assertIn("候选池", o["internal_leak_words"])
        self.assertEqual(o["embodied_frames"], 0)

    def test_rewrite_is_clean_and_has_a_body(self):
        t = craft.load(self.REWRITE12)
        o = craft.observe(t)
        self.assertEqual(o["internal_leak_words"], [])
        self.assertGreaterEqual(o["embodied_frames"], 1)
        self.assertLessEqual(o["chars"], 1500, "RULES 第 4 节：全文 ≤1500 字")

    def test_rewrite_keeps_real_anchors(self):
        t = craft.load(self.REWRITE12)
        for anchor in ("1792", "256GB/s", "224", "32", "763B", "381GB",
                       "1.2 元", "三套适配器", "CVE"):
            self.assertIn(anchor, t, f"真实锚点 {anchor} 丢了")

    def test_live_outputs_file_is_the_corrected_version(self):
        """首发被删、正文已替换：线上这篇必须就是修订版，且同样干净。"""
        o = craft.observe(self.LIVE12.read_text(encoding="utf-8"))
        self.assertEqual(o["internal_leak_words"], [])
        self.assertGreaterEqual(o["embodied_frames"], 1)
        self.assertLessEqual(o["chars"], 1500)

    def test_arithmetic_in_the_article_holds(self):
        """正文里那四个数是算出来的，不是写上去的：这条测试替读者复核一遍。"""
        per_s = 224                  # 1792GB/s ÷ 8GB（原文换算）
        day = per_s * 86400
        month = day * 30             # 一个月满负荷 token
        self.assertAlmostEqual(day / 1e4, 1935, delta=5)          # ≈1900 万/天
        self.assertAlmostEqual(month / 1e8, 5.8, delta=0.05)      # ≈5.8 亿/月
        yuan = month / 1e6 * 1.2     # 输出价 1.2 元/百万 token
        self.assertAlmostEqual(yuan, 696, delta=5)                # ≈700 元
        self.assertAlmostEqual(30000 / yuan, 43, delta=1)         # ≈43 倍
        self.assertAlmostEqual(30000 / 1.2 * 1e6 / 1e8, 250, delta=1)  # 3 万元 = 250 亿 token


class TestCompare(unittest.TestCase):
    def test_compare_reports_deltas_not_a_winner(self):
        c = craft.compare(craft.load(ORIG), craft.load(REWRITE))
        self.assertIn("delta", c)
        self.assertIn("note", c)
        self.assertNotIn("winner", c)
        self.assertNotIn("better", c)
        # 重写稿确实更「可见」（画面密度），这是可观测事实而非评分
        self.assertGreater(c["after"]["scene_per_1k"], c["before"]["scene_per_1k"])
        self.assertGreater(c["after"]["one_sentence_paragraphs"],
                           c["before"]["one_sentence_paragraphs"])

    def test_rewrite_uses_only_real_anchors(self):
        """素材纪律：重写稿不得凭空加数字/经历。核对原稿里的关键锚点仍在。"""
        t = craft.load(REWRITE)
        for anchor in ("35691", "2428", "6.3%", "6.4 万", "7.15 万", "7.76 万",
                       "1.36 万", "8 月 17 日", "超八成", "谭寅亮"):
            self.assertIn(anchor, t, f"真实锚点 {anchor} 丢了")

    def test_rewrite_does_not_fabricate_author_autobiography(self):
        """「在场」不等于编造经历：不得出现自传式第一人称。"""
        body = craft._body_only(craft.load(REWRITE))
        for phrase in ("我去年", "我带过", "我实习时", "我刚入行", "我当年"):
            self.assertNotIn(phrase, body)


class TestCliWiring(unittest.TestCase):
    def test_craft_subcommands_exist(self):
        src = (ROOT / "growth" / "__main__.py").read_text(encoding="utf-8")
        for cmd in ('"craft"', '"craft-compare"', '"craft-demo"'):
            self.assertIn(cmd, src)

    def test_craft_is_exported(self):
        import growth
        self.assertTrue(hasattr(growth, "craft"))


if __name__ == "__main__":
    unittest.main()
