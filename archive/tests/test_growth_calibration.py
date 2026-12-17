# -*- coding: utf-8 -*-
"""打分器校准回归（ADR-0099）。

这两个 bug 是同一个形状：**判据的输入比判据想表达的东西弱**，
与 ADR-0081（每日限额门从未生效）、ADR-0091（闸门从不触发）、
ADR-0098（草稿占住了去重位）同族。

1. `PAIN_MARKERS` 里的单字「裁」把「总裁 / 副总裁 / 裁定」全当成裁员信号：
   2026-11-13 实测，「黄仁勋辞去英伟达总裁」那条拿到 50 分，其中 25 分
   来自「总裁」的「裁」——一条人事新闻白拿了痛点分。
2. 热度加分写成 `min(10, int(hot // 10))`，而 `hot` 在上游已被归一化成
   0~10（ADR-0056 的「同源位次」口径），于是 `//10` 恒为 0，
   只有 hot=10 才得 1 分。注释承诺的「最多 +10」实际最多 +1，
   等于「当天最热」和「榜尾」在选题分上没有区别。
"""
import unittest

from growth.engine import CONFIG, PAIN_MARKERS, score_topic


class TestPainMarkers(unittest.TestCase):
    def test_zongcai_is_not_a_layoff_signal(self):
        r = score_topic({"title": "黄仁勋辞去英伟达总裁、首席执行官和董事会成员职务",
                         "hot": 9})
        self.assertFalse(r["parts"]["pain"], r)
        self.assertEqual(r["score"], 25 + 9, r)   # 只剩时效 + 热度

    def test_real_layoff_words_still_hit(self):
        for title in ("腾讯裁员 50% 是真的吗", "被裁后投了 30 份简历", "公司裁掉了整个多模态团队"):
            self.assertTrue(score_topic({"title": title, "hot": 5})["parts"]["pain"], title)

    def test_no_single_char_cai_in_markers(self):
        self.assertNotIn("裁", PAIN_MARKERS)
        for w in ("总裁", "副总裁", "裁定", "裁量"):
            self.assertFalse(any(m in w and len(m) < 2 for m in PAIN_MARKERS), w)


class TestHotBonus(unittest.TestCase):
    def test_bonus_reaches_design_ceiling(self):
        """hot=9 → +9，hot=10 → +10（旧实现两次都是 +0）。"""
        t = {"title": "与任何词表都不沾的标题"}
        a = score_topic({**t, "hot": 9})["score"]
        b = score_topic({**t, "hot": 10})["score"]
        self.assertEqual(b - a, 1)
        # 超过量程后不再加分（封顶 10）
        self.assertEqual(score_topic({**t, "hot": 99})["score"], b)

    def test_rank_one_beats_rank_tail(self):
        """榜一与榜尾的选题分必须拉开——这正是「事件量级」的门槛所在。"""
        head = score_topic({"title": "与任何词表都不沾的标题", "hot": 10})["score"]
        tail = score_topic({"title": "与任何词表都不沾的标题", "hot": 0.5})["score"]
        self.assertGreaterEqual(head - tail, 9)


class TestConfigVersion(unittest.TestCase):
    def test_version_present(self):
        self.assertIsInstance(CONFIG.get("config_version"), str)
        self.assertTrue(CONFIG["config_version"])

    def test_daily_plan_reports_version(self):
        from growth import from_candidates
        self.assertEqual(from_candidates.brief("2026-11-13")["config_version"],
                         CONFIG["config_version"])


if __name__ == "__main__":
    unittest.main()
