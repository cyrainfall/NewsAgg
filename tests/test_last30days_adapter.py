# -*- coding: utf-8 -*-
"""last30days 两种方言 → 规范选题信号，以及跨源聚类的回归测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from growth import adapter, hot, pool  # noqa: E402


RAW = {
    "query": "AI coding agents",
    "source_status": {"hackernews": "ok", "v2ex": "ok", "reddit": "auth-failed"},
    "results": [
        {"candidate_id": "u1", "cluster": 0, "source": "hackernews", "title": "AI agents shift review",
         "url": "https://a/1", "engagement": {"points": 100, "comments": 3},
         "published_at": "2026-12-15", "summary": "s"},
        {"candidate_id": "u2", "cluster": 0, "source": "v2ex", "title": "AI agents shift review",
         "url": "https://a/2", "engagement": {"points": 20, "comments": 1},
         "published_at": "2026-12-15", "summary": "s"},
        {"candidate_id": "u3", "cluster": 1, "source": "v2ex", "title": "本地 MCP 网关",
         "url": "https://a/3", "engagement": {"points": 1}, "published_at": "2026-12-14"},
    ],
}

RAW_TWO_SOURCE = {
    "query": "AI coding agents",
    "source_status": {"hackernews": "ok", "v2ex": "ok"},
    "results": [
        {"candidate_id": "x1", "source": "hackernews",
         "title": "AI agents shift the review bottleneck",
         "url": "https://b/1", "engagement": {"points": 100, "comments": 3},
         "published_at": "2026-12-15"},
        {"candidate_id": "x2", "source": "v2ex",
         "title": "为什么 review 越来越像瓶颈",
         "url": "https://b/2", "engagement": {"points": 20, "comments": 1},
         "published_at": "2026-12-15"},
    ],
}

RAW_DISCOVERY = {
    "report": {
        "domain": "AI coding / developer tools",
        "source_status": {"hackernews": "ok", "v2ex": "partial", "reddit": "unreachable"},
        "topics": [
            {"name": "Acme pricing changes", "rank": 1,
             "why_spiking": "why", "sources": ["hackernews", "v2ex"],
             "evidence_urls": ["https://c/1"], "momentum": "building",
             "corroboration_count": 2,
             "engagement_by_source": {"hackernews": {"points": 10, "comments": 1}}},
            {"name": "Acme pricing shift", "rank": 2,
             "why_spiking": "why", "sources": ["hackernews"],
             "evidence_urls": ["https://c/2"], "momentum": "new",
             "corroboration_count": 1,
             "engagement_by_source": {"hackernews": {"points": 5, "comments": 0}}},
        ],
    },
}


class AdapterTest(unittest.TestCase):
    def test_convert_keeps_normalized_shape(self):
        items = adapter.convert(RAW)
        self.assertEqual(len(items), 3)
        first = items[0]
        for key in ("id", "title", "url", "sources", "hot", "rank", "rank_total",
                    "origin", "cluster_id", "published_at"):
            self.assertIn(key, first)
        self.assertEqual(first["origin"], "topic")
        self.assertEqual(first["sources"], ["hackernews"])
        self.assertEqual(first["hot"], 103)
        self.assertEqual(first["cluster_id"], 0)
        for legacy in ("source", "shape", "cover", "niche_hits", "first_seen",
                       "hot_history", "seen_in_last_run"):
            self.assertNotIn(legacy, first)

    def test_discovery_topics_keep_real_source_set(self):
        items = adapter.convert(RAW_DISCOVERY)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["origin"], "discovery")
        self.assertEqual(items[0]["sources"], ["hackernews", "v2ex"])
        self.assertEqual(items[1]["sources"], ["hackernews"])
        self.assertEqual(items[0]["evidence_urls"], ["https://c/1"])
        self.assertEqual(items[0]["corroboration_count"], 2)

    def test_legacy_single_source_is_still_readable(self):
        self.assertEqual(pool.item_sources({"source": "v2ex"}), ["v2ex"])
        self.assertEqual(pool.item_sources({"sources": ["hackernews", "v2ex"]}),
                         ["hackernews", "v2ex"])


class HotTest(unittest.TestCase):
    def test_cross_source_cluster_by_shared_term(self):
        items = adapter.convert(RAW_TWO_SOURCE)
        cs = hot.cluster(items)
        labels = [c["label"] for c in cs]
        self.assertIn("review", labels)
        review = next(c for c in cs if c["label"] == "review")
        self.assertEqual(review["n_sources"], 2)
        self.assertEqual(review["n_titles"], 2)

    def test_discovery_topic_uses_real_sources_for_cross_source(self):
        # 旧实现把 source 写成 "last30days-discovery"（单值），这里必须数
        # 真实 sources 集合：两个话题合起来有 hackernews + v2ex 两个源。
        items = adapter.convert(RAW_DISCOVERY)
        cs = hot.cluster(items)
        self.assertTrue(cs, "discovery 的多源话题应能形成跨源簇")
        self.assertIn("pricing", [c["label"] for c in cs])
        cluster = next(c for c in cs if c["label"] == "pricing")
        self.assertEqual(cluster["sources"], ["hackernews", "v2ex"])

    def test_same_title_same_source_is_not_cross_source(self):
        items = [
            {"title": "alpha beta", "sources": ["v2ex"], "hot": 1},
            {"title": "alpha beta", "sources": ["v2ex"], "hot": 1},
        ]
        cs = hot.cluster(items)
        self.assertTrue(all(c["n_sources"] == 1 for c in cs))

    def test_report_has_no_legacy_plan_fields(self):
        rep = hot.report(adapter.convert(RAW_TWO_SOURCE), date="2026-12-16",
                         pool_summary={"items": 2, "sources": ["hackernews", "v2ex"],
                                       "source_status": {}})
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["n_cross_source"], 1)
        for c in rep["clusters"]:
            self.assertNotIn("must_cover", c)
            self.assertNotIn("in_plan", c)


if __name__ == "__main__":
    unittest.main()
