# -*- coding: utf-8 -*-
"""增长引擎的唯一消费者（ADR-0057 的教训：测试必须有人跑）。

跑法：python -m unittest tests.test_growth -v
CI：.github/workflows/newsagg-tests.yml 会把本文件一并 discover。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from growth.engine import (
    CONFIG,
    CST,
    build_plan,
    diagnose,
    data_freshness,
    latest_per_article,
    load_ctr_log,
    load_performance,
    probe_window,
    review,
    score_title,
    score_topic,
)


def _perf_rows():
    """最小可控样本：一篇高 CTR、一篇低 CTR、一篇进大池。"""
    return [
        {"gid": "a", "ours": True, "collected_at": "2026-11-06T21:00:00",
         "published_at": "2026-11-05T21:00:00", "title": "旧稿 A",
         "metrics": {"showCount": 2000, "readCount": 0}},
        {"gid": "b", "ours": True, "collected_at": "2026-11-06T21:00:00",
         "published_at": "2026-11-04T21:00:00", "title": "赢家 B",
         "metrics": {"showCount": 1000, "readCount": 30}},
        {"gid": "c", "ours": True, "collected_at": "2026-11-06T21:00:00",
         "published_at": "2026-11-03T21:00:00", "title": "大池 C",
         "metrics": {"showCount": 8000, "readCount": 20}},
        {"gid": "d", "ours": False, "collected_at": "2026-11-06T21:00:00",
         "published_at": "2026-11-02T21:00:00", "title": "别人的",
         "metrics": {"showCount": 9, "readCount": 9}},
        # 计数滞后伪值：read > show（ADR-0081 的 120% 阅读率），绝不能当赢家
        {"gid": "e", "ours": True, "collected_at": "2026-11-06T21:00:00",
         "published_at": "2026-11-01T21:00:00", "title": "伪值 E",
         "metrics": {"showCount": 5, "readCount": 6}},
        # 小样本噪音：19 展 3 读 = 15.8%，不该被加推
        {"gid": "f", "ours": True, "collected_at": "2026-11-06T21:00:00",
         "published_at": "2026-10-31T21:00:00", "title": "噪音 F",
         "metrics": {"showCount": 19, "readCount": 3}},
    ]


class TestTitleGate(unittest.TestCase):
    def test_abstract_ending_is_hard_rejected(self):
        r = score_title("Meta 开源 8160 亿参数模型：模型免费，运维不免费")
        self.assertTrue(r["hard_fail"], "抽象指标收尾必须拒发")
        self.assertFalse(r["passed"])

    def test_bare_percentage_ending_is_hard_rejected(self):
        r = score_title("想靠 AI 做副业的人：年入 10 万美元的只有 2.4%")
        self.assertTrue(any("裸数字" in x for x in r["hard_fail"]))

    def test_forbidden_clickbait_word_is_hard_rejected(self):
        r = score_title("重磅！AI 要变天了震惊")
        self.assertTrue(any("标题党" in x for x in r["hard_fail"]))

    def test_length_hard_limit(self):
        self.assertFalse(score_title("好")["hard_fail"] == [])  # 1 字
        self.assertTrue(score_title("好")["hard_fail"])

    def test_reader_side_question_passes_gate(self):
        r = score_title("打工人用 Cursor，为啥有人省了 2 小时？")
        self.assertFalse(r["hard_fail"], r["hard_fail"])
        self.assertTrue(r["passed"], f"score={r['score']} reasons={r['reasons']}")
        self.assertTrue(r["tags"]["curiosity_gap"])
        self.assertTrue(r["tags"]["reader_situation"])

    def test_reader_side_contrast_passes_gate(self):
        r = score_title("被裁后我把简历里的经验删了，面试反而多了 3 个")
        self.assertTrue(r["passed"], f"score={r['score']} reasons={r['reasons']}")

    def test_industry_overview_scores_low(self):
        r = score_title("AI 行业进入新阶段：模型格局全景观察")
        self.assertLess(r["score"], CONFIG["title_publish_gate"])

    def test_brand_stuffing_penalized(self):
        base = "被裁后我把简历里的经验删了，面试反而多了 3 个"
        stuffed = "Claude Gemini GPT 后删简历，面试反而多了 3 个"
        self.assertLess(score_title(stuffed)["score"], score_title(base)["score"])

    def test_score_is_bounded(self):
        for t in ["", "震惊", "被裁后我把简历删了，面试反而多了 3 个"]:
            r = score_title(t)
            self.assertGreaterEqual(r["score"], 0)
            self.assertLessEqual(r["score"], 100)


class TestTopicScoring(unittest.TestCase):
    def test_pain_concrete_actionable_passes(self):
        r = score_topic({"title": "被裁后投 30 份简历没回音，问题在 AI 经验那栏",
                         "hot": 9, "climbing": True})
        self.assertTrue(r["passed"], r)

    def test_industry_overview_fails_gate(self):
        r = score_topic({"title": "AI 行业进入新阶段：模型格局全景观察", "hot": 10})
        self.assertFalse(r["passed"], r)
        self.assertTrue(r["overview"])

    def test_timeliness_from_hot_and_climbing(self):
        self.assertTrue(score_topic({"title": "工资被压怎么算", "hot": 9})["parts"]["timeliness"])
        self.assertTrue(score_topic({"title": "工资被压怎么算", "climbing": True})["parts"]["timeliness"])

    def test_score_bounded(self):
        for t in [{"title": ""}, {"title": "被裁工资岗位替代加班", "hot": 99, "climbing": True}]:
            self.assertLessEqual(score_topic(t)["score"], 100)


class TestFunnel(unittest.TestCase):
    def test_latest_per_article_dedups_by_gid(self):
        rows = _perf_rows() + [{"gid": "a", "ours": True,
                                "collected_at": "2026-11-07T21:00:00",
                                "metrics": {"showCount": 2500, "readCount": 5}}]
        got = latest_per_article(rows)
        # 6 个唯一 gid（a~f）；a 被新快照覆盖
        self.assertEqual(len(got), 6)
        self.assertEqual(next(x for x in got if x["gid"] == "a")["metrics"]["showCount"], 2500)

    def test_diagnose_reflects_baseline(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "performance.jsonl"
            p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in _perf_rows()),
                         encoding="utf-8")
            diag = diagnose(p)
        self.assertEqual(diag["articles"], 5)   # ours=False 被排除，含伪值/噪音行
        self.assertEqual(diag["total_read"], 59)
        self.assertEqual(diag["total_show"], 11024)
        self.assertAlmostEqual(diag["ctr"], 59 / 11024, places=5)
        self.assertEqual(diag["gap"], 10000 - 59)
        self.assertIn("不可达", diag["verdict"])

    def test_load_performance_tolerates_bad_lines(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.jsonl"
            p.write_text("not json\n" + json.dumps(_perf_rows()[0]) + "\n\n", encoding="utf-8")
            self.assertEqual(len(load_performance(p)), 1)


class TestPlan(unittest.TestCase):
    def test_plan_produces_probes_with_scores(self):
        topics = [
            {"title": "被裁后投 30 份简历没回音，问题在 AI 经验那栏", "hot": 9, "climbing": True},
            {"title": "AI 行业进入新阶段：模型格局全景观察", "hot": 10},
        ]
        plan = build_plan(topics, date="2026-11-07")
        self.assertEqual(plan["n_probes"], 3)
        for p in plan["probes"]:
            self.assertIn("score", p)
            self.assertIn("passed", p)
        self.assertIn("stop_rule", plan)

    def test_plan_excludes_overview_topic(self):
        plan = build_plan([
            {"title": "AI 行业进入新阶段：模型格局全景观察", "hot": 10},
            {"title": "被裁后工资被压怎么算这笔账", "hot": 8},
        ])
        self.assertTrue(all("全景" not in p["topic"] for p in plan["probes"]))

    def test_plan_probes_are_all_publishable(self):
        """plan 交给写作方的每条标题都必须过发布门。

        曾经有一版模板生成的六条里只有两条 PASS——等于把不可发布的标题
        当「当日计划」交出去，而脚本还报成功。这是「记录了但没有消费者」
        的变体：计划本身也得被检验。
        """
        plan = build_plan([
            {"title": "内存条涨 130%，自己加内存的人先扛不住", "hot": 9, "climbing": True},
            {"title": "AI 基建裁员还没来，先来的是机房批不批", "hot": 8, "climbing": True},
        ])
        self.assertEqual(plan["n_probes"], 6)
        for p in plan["probes"]:
            with self.subTest(title=p["title"]):
                self.assertTrue(p["passed"], f"{p['title']} score={p['score']} hard={p['hard_fail']}")


class TestReviewLoop(unittest.TestCase):
    def test_review_writes_negatives_and_tomorrow_rewrite(self):
        with tempfile.TemporaryDirectory() as d:
            perf = Path(d) / "performance.jsonl"
            log = Path(d) / "ctr-log.jsonl"
            perf.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in _perf_rows()),
                            encoding="utf-8")
            rv = review(perf, ctr_log=log)
            self.assertEqual(rv["n_articles"], 5)
            # 赢家 B (3%) 应被识别，大池 C 单独作为信号报到
            self.assertTrue(any(w["title"] == "赢家 B" for w in rv["winners"]))
            self.assertTrue(any(s["title"] == "大池 C" for s in rv["big_pool_signals"]))
            # 高展现但低 CTR（大池 C：20/8000=0.25%）不能自动算赢家：
            # 复制它的结构只会放大「加推了却没人点」的失败。
            self.assertFalse(any(w["title"] == "大池 C" for w in rv["winners"]))
            # 计数伪值 E 与小样本噪音 F 都不能被加推（ADR-0081 同族）
            self.assertFalse(any(w["title"] in ("伪值 E", "噪音 F") for w in rv["winners"]))
            # 旧稿 A (0%) 应停投并写回负样本
            self.assertTrue(any(l["title"] == "旧稿 A" for l in rv["losers"]))
            # 小样本 F 不写回负样本（冷启动豁免）
            self.assertFalse(any(l["title"] == "噪音 F" for l in rv["losers"]))
            self.assertTrue(rv["tomorrow_rewrite"].startswith("复制赢家"))
            lines = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
            self.assertEqual(len(lines), len(rv["losers"]))
            self.assertTrue(all(x["kind"] == "negative" for x in lines))


class TestDataFreshness(unittest.TestCase):
    """采集断供时，review 不能把「读到旧快照」伪装成「今天没变化」。"""

    def test_fresh_snapshot_not_stale(self):
        f = data_freshness([{"collected_at": datetime.now(CST).isoformat()}])
        self.assertFalse(f["stale"])
        self.assertLess(f["age_hours"], 1)

    def test_old_snapshot_is_stale(self):
        f = data_freshness([{"collected_at": "2020-01-01T00:00:00"}])
        self.assertTrue(f["stale"])
        self.assertGreater(f["age_hours"], 24 * 365)

    def test_probe_window_only_counts_recent_own_posts(self):
        now = datetime.now(CST)
        rows = [
            {"ours": True, "collected_at": now.isoformat(),
             "published_at": (now - timedelta(hours=6)).isoformat(), "title": "今天的探针"},
            {"ours": True, "collected_at": now.isoformat(),
             "published_at": (now - timedelta(days=5)).isoformat(), "title": "五天前"},
            {"ours": False, "collected_at": now.isoformat(),
             "published_at": (now - timedelta(hours=3)).isoformat(), "title": "别人的"},
        ]
        self.assertEqual([g["title"] for g in probe_window(rows)], ["今天的探针"])

    def test_stale_review_says_no_probe_samples(self):
        with tempfile.TemporaryDirectory() as d:
            perf = Path(d) / "performance.jsonl"
            log = Path(d) / "ctr-log.jsonl"
            rows = [{"gid": "x", "ours": True, "collected_at": "2020-01-01T00:00:00",
                     "published_at": "2019-12-01T00:00:00", "title": "旧稿 X",
                     "metrics": {"showCount": 1000, "readCount": 1}}]
            perf.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
                            encoding="utf-8")
            diag = diagnose(perf)
            rv = review(perf, ctr_log=log)
        self.assertTrue(diag["data_stale"])
        self.assertEqual(diag["probes_sent_in_window"], 0)
        self.assertTrue(rv["data_stale"])
        self.assertIn("未更新", rv["data_note"])
        self.assertEqual(rv["probes_sent_in_window"], [])
        self.assertIn("没有探针样本", rv["tomorrow_rewrite"])


class TestNegativeLog(unittest.TestCase):
    """负样本表：写进去必须有人读，且重复 review 不能灌水。"""

    def test_load_dedups_repeated_snapshots(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "ctr-log.jsonl"
            row = {"at": "2026-11-07T22:00:00", "kind": "negative",
                   "title": "模型打五折，未必是好事", "ctr": 0.0004, "show": 2491, "read": 1}
            log.write_text("\n".join(json.dumps(row, ensure_ascii=False) for _ in range(3)) + "\n",
                           encoding="utf-8")
            self.assertEqual(len(load_ctr_log(log)), 1)

    def test_review_write_is_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            perf = Path(d) / "performance.jsonl"
            log = Path(d) / "ctr-log.jsonl"
            perf.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in _perf_rows()),
                            encoding="utf-8")
            rv1 = review(perf, ctr_log=log)
            n1 = len([x for x in log.read_text(encoding="utf-8").splitlines() if x.strip()])
            rv2 = review(perf, ctr_log=log)
            n2 = len([x for x in log.read_text(encoding="utf-8").splitlines() if x.strip()])
        self.assertEqual(rv1["negatives_written"], len(rv1["losers"]))
        self.assertEqual(rv2["negatives_written"], 0)
        self.assertEqual(rv2["negatives_skipped"], len(rv2["losers"]))
        self.assertEqual(n1, n2)

    def test_idempotent_even_when_log_has_several_measurements(self):
        # 同一标题在日志里有多条测量（不同 show）时，幂等判定必须看**全量行**，
        # 不能看去重视图（去重视图只留最差那条，会漏掉别的测量 → 重复追加）。
        with tempfile.TemporaryDirectory() as d:
            perf = Path(d) / "performance.jsonl"
            log = Path(d) / "ctr-log.jsonl"
            perf.write_text(json.dumps({"gid": "a", "ours": True,
                                        "collected_at": "2026-11-07T22:00:00",
                                        "published_at": "2026-11-06T21:00:00",
                                        "title": "旧稿 A",
                                        "metrics": {"showCount": 800, "readCount": 1}},
                                       ensure_ascii=False), encoding="utf-8")
            rows = [
                {"kind": "negative", "title": "旧稿 A", "ctr": 0.002, "show": 500, "read": 1},
                {"kind": "negative", "title": "旧稿 A", "ctr": 0.00125, "show": 800, "read": 1},
            ]
            log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                           encoding="utf-8")
            rv = review(perf, ctr_log=log)
        self.assertEqual(rv["negatives_written"], 0)
        self.assertEqual(rv["negatives_skipped"], 1)

    def test_measured_duplicate_title_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "ctr-log.jsonl"
            log.write_text(json.dumps({"kind": "negative", "title": "模型打五折，未必是好事",
                                       "ctr": 0.0004, "show": 2491, "read": 1},
                                      ensure_ascii=False) + "\n", encoding="utf-8")
            # 只改标点与空白：归一化后是同一题，再发一次 = 零信息
            r = score_title("模型打五折 未必是好事？", ctr_log=log)
        self.assertTrue(any("同题已实测过" in x for x in r["hard_fail"]), r["hard_fail"])
        self.assertTrue(r["prior_evidence"] and r["prior_evidence"][0]["exact"])
        self.assertFalse(r["passed"])

    def test_new_shape_is_not_blocked_by_old_failures(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "ctr-log.jsonl"
            log.write_text(json.dumps({"kind": "negative", "title": "模型打五折，未必是好事",
                                       "ctr": 0.0004, "show": 2491, "read": 1},
                                      ensure_ascii=False) + "\n", encoding="utf-8")
            r = score_title("打工人用 Cursor，为啥有人省了 2 小时？", ctr_log=log)
        self.assertFalse(any("同题已实测过" in x for x in r["hard_fail"]), r["hard_fail"])
        self.assertTrue(r["passed"], r)


class TestConfig(unittest.TestCase):
    def test_weights_sum_to_100(self):
        pos = sum(v for k, v in CONFIG["title_weights"].items() if not k.endswith("_penalty"))
        self.assertEqual(pos, 100)

    def test_gates_ordered(self):
        self.assertGreater(CONFIG["title_publish_gate"], 0)
        self.assertGreater(CONFIG["ctr_breakout"], CONFIG["ctr_stop"])


if __name__ == "__main__":
    unittest.main()
