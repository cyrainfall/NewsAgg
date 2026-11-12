# -*- coding: utf-8 -*-
"""ADR-0097 选题判据：内涵（反方句式）+ 外壳（主语测试）。

这些测试存在的理由只有一个：证明判据真的会拦东西。
一条「记录了但没有消费者」的规则，就是这个仓库反复栽过的坑（ADR-0058）。
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from growth import claim
from growth.engine import CONFIG

GOOD = ("主流说 AI 提效人人受益，我不同意，因为公司省下的时间会先变成更短的工期，"
        "接外包的前端报价按人天算，同样的活现在只值三天。")


class TestClaim(unittest.TestCase):
    def test_good_claim_passes(self):
        r = claim.check_claim(GOOD)
        self.assertTrue(r["ok"], r["hard_fail"])
        self.assertTrue(r["shape"]["opponent"])
        self.assertTrue(r["shape"]["dissent"])
        self.assertTrue(r["shape"]["reason"])

    def test_restatement_fails_for_missing_opponent(self):
        # 只陈述事实 + 一句评论：没有要反驳的对象
        r = claim.check_claim("某公司发布了新模型，参数更大，价格更低了。")
        self.assertFalse(r["ok"])
        self.assertTrue(any("反方" in f for f in r["hard_fail"]))

    def test_no_dissent_fails(self):
        r = claim.check_claim("主流都认为 AI 会替代初级岗位，这个说法近年很流行。")
        self.assertFalse(r["ok"])
        self.assertTrue(any("分歧" in f for f in r["hard_fail"]))

    def test_no_reason_fails(self):
        r = claim.check_claim("主流说裁员是效率问题，我不同意。")
        self.assertFalse(r["ok"])
        self.assertTrue(any("理由" in f for f in r["hard_fail"]))

    def test_too_short_fails(self):
        r = claim.check_claim("主流说好，我不同意")
        self.assertFalse(r["ok"])

    def test_too_long_warns_but_passes(self):
        r = claim.check_claim(GOOD * 8)
        self.assertTrue(r["ok"], r["hard_fail"])
        self.assertTrue(r["warnings"])

    def test_config_has_markers(self):
        for k in ("claim_opponent_markers", "claim_dissent_markers",
                  "claim_reason_markers"):
            self.assertTrue(CONFIG.get(k), f"CONFIG 缺 {k}")


class TestSubject(unittest.TestCase):
    def test_person_subject_passes(self):
        for t in ("被裁后我把简历里的「AI 经验」删了，面试反而多了 3 个",
                  "打工人用 Cursor，为啥有人省了 2 小时？",
                  "接外包的前端，这类单子的报价这半年被压了三成"):
            r = claim.check_subject(t)
            self.assertTrue(r["ok"], (t, r["hard_fail"]))
            self.assertTrue(r["person_hits"])

    def test_industry_subject_fails(self):
        for t in ("AI 行业进入新阶段：模型格局全景观察",
                  "2026 年大模型市场规模与趋势综述"):
            r = claim.check_subject(t)
            self.assertFalse(r["ok"], t)
            self.assertTrue(any("主语测试" in f for f in r["hard_fail"]))

    def test_industry_opener_warns_but_passes(self):
        r = claim.check_subject("行业裁员：我投了 30 份简历没回音")
        self.assertTrue(r["ok"], r["hard_fail"])
        self.assertTrue(r["warnings"])

    def test_empty_title_fails(self):
        r = claim.check_subject("   ")
        self.assertFalse(r["ok"])

    def test_person_words_come_from_existing_markers(self):
        # 不另造词表：主语测试用的就是 score_title 那两份词表
        self.assertTrue(claim.PERSON_WORDS)
        from growth.engine import READER_MARKERS, SUBJECT_MARKERS
        self.assertEqual(claim.PERSON_WORDS,
                         list(READER_MARKERS) + list(SUBJECT_MARKERS))


class TestPlan(unittest.TestCase):
    def _write(self, body: str) -> Path:
        d = Path(tempfile.mkdtemp(prefix="newsagg-claim-"))
        p = d / "plan-2026-11-13.md"
        p.write_text(body, encoding="utf-8")
        return p

    def test_missing_plan_fails(self):
        r = claim.check_plan(Path(tempfile.gettempdir()) / "no-such-plan.md")
        self.assertFalse(r["ok"])
        self.assertFalse(r["section_found"])

    def test_missing_section_fails(self):
        p = self._write("# plan\n\n## 基线\n\nCTR 0.19%\n")
        r = claim.check_plan(p)
        self.assertFalse(r["ok"])
        self.assertFalse(r["section_found"])
        self.assertIn("判断（反方句式）", r["hard_fail"][0])

    def test_section_with_good_claim_passes(self):
        p = self._write(
            "# plan\n\n## 判断（反方句式）\n\n" + GOOD + "\n\n## 长文\n\n这里写正文\n")
        r = claim.check_plan(p)
        self.assertTrue(r["ok"], r["hard_fail"])
        self.assertTrue(r["section_found"])
        # 段落必须在下个标题处停住，不能把后面的正文也算进内涵
        self.assertNotIn("这里写正文", r["text"])

    def test_section_with_restatement_fails(self):
        p = self._write(
            "## 判断（反方句式）\n\n某公司发布新模型，参数更大，价格更低。\n")
        r = claim.check_plan(p)
        self.assertFalse(r["ok"])


class TestCheckAll(unittest.TestCase):
    def test_probe_needs_only_subject(self):
        r = claim.check_all("打工人用 Cursor，为啥有人省了 2 小时？", None)
        self.assertTrue(r["ok"])
        self.assertIsNone(r["claim"])

    def test_long_article_needs_both(self):
        r = claim.check_all("AI 行业进入新阶段：模型格局全景观察", GOOD)
        self.assertFalse(r["ok"])          # 外壳没过
        self.assertTrue(r["claim"]["ok"])  # 内涵过了

    def test_both_bad(self):
        r = claim.check_all("市场趋势观察", "某公司发了新模型。")
        self.assertFalse(r["ok"])
        self.assertFalse(r["claim"]["ok"])


if __name__ == "__main__":
    unittest.main()
