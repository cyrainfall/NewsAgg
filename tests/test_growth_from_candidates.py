# -*- coding: utf-8 -*-
"""候选池桥的消费者：定时任务不能拿 demo 假数据跑 plan。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from growth import from_candidates as fc
from growth.engine import score_topic


def _sample_item(**kw):
    base = {
        "title": "内存条涨 130%，自己加内存的人先扛不住",
        "source": "toutiao",
        "hot": 5748764,
        "rank": 8,
        "rank_total": 50,
        "hot_history": [
            {"rank": 20, "rank_total": 50, "hot": 100},
            {"rank": 8, "rank_total": 50, "hot": 200},
        ],
    }
    base.update(kw)
    return base


class TestClimbing(unittest.TestCase):
    def test_upward_rank_is_climbing(self):
        # (8-1)/49 - (20-1)/49 = -0.245 <= -0.10
        self.assertTrue(fc.is_climbing(_sample_item()))

    def test_flat_rank_is_not_climbing(self):
        flat = _sample_item(hot_history=[
            {"rank": 8, "rank_total": 50}, {"rank": 8, "rank_total": 50}])
        self.assertFalse(fc.is_climbing(flat))

    def test_missing_rank_total_is_not_climbing(self):
        """ADR-0056：没有 rank_total 就别拿池内名次冒充，否则把退步读成爬升。"""
        no_rt = _sample_item(hot_history=[{"rank": 20}, {"rank": 8}])
        self.assertFalse(fc.is_climbing(no_rt))

    def test_single_observation_is_not_climbing(self):
        one = _sample_item(hot_history=[{"rank": 8, "rank_total": 50}])
        self.assertFalse(fc.is_climbing(one))


class TestHotMapping(unittest.TestCase):
    def test_rank_maps_to_0_10_not_raw_millions(self):
        """hot 原始值跨源差五个数量级，必须按同源位次映射，
        否则所有条目都拿满时效分（ADR-0056）。"""
        rows = fc.load_topics_from_items([_sample_item()])
        self.assertTrue(0 <= rows[0]["hot"] <= 10)
        self.assertGreater(rows[0]["hot"], 0)
        self.assertEqual(rows[0]["hot_raw"], 5748764)

    def test_topics_are_sorted_by_hot_desc(self):
        items = [
            _sample_item(title="低", rank=45, rank_total=50),
            _sample_item(title="高", rank=2, rank_total=50),
        ]
        rows = fc.load_topics_from_items(items)
        self.assertEqual(rows[0]["title"], "高")

    def test_score_topic_consumes_the_bridge(self):
        rows = fc.load_topics_from_items([_sample_item()])
        r = score_topic(rows[0])
        self.assertIn("passed", r)
        self.assertTrue(r["score"] > 0)


class TestBrief(unittest.TestCase):
    def test_missing_pool_is_reported_not_faked(self):
        """当日候选池不存在时明确报 exists=False，不许回退 demo 假数据。"""
        self.assertEqual(fc.load_topics("1999-01-01"), [])

    def test_brief_shape(self):
        b = fc.brief("1999-01-01")
        self.assertFalse(b["exists"])
        self.assertEqual(b["n_items"], 0)
        self.assertIn("note", b)


if __name__ == "__main__":
    unittest.main()
