# -*- coding: utf-8 -*-
"""last30days → NewsAgg 候选池 / 事件簇 的最小回归测试。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from growth import adapter, hot  # noqa: E402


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

# 两个源、两个不同标题，共享一个非泛词 review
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


class AdapterTest(unittest.TestCase):
    def test_convert_keeps_candidate_shape(self):
        items = adapter.convert(RAW)
        self.assertEqual(len(items), 3)
        first = items[0]
        for key in ("source", "title", "url", "hot", "rank", "rank_total", "shape"):
            self.assertIn(key, first)
        self.assertEqual(first["shape"], "last30days")
        self.assertEqual(first["hot"], 103)
        self.assertEqual(first["cluster_id"], 0)

    def test_build_candidates_writes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw.json"
            raw.write_text(json.dumps(RAW, ensure_ascii=False), encoding="utf-8")
            old_root = adapter.repo_root
            adapter.repo_root = lambda: Path(tmp)  # type: ignore
            try:
                payload = adapter.build_candidates([raw], "2026-12-16")
            finally:
                adapter.repo_root = old_root
            self.assertEqual(len(payload["items"]), 3)
            self.assertEqual(payload["source_status"]["reddit"], "auth-failed")
            self.assertTrue((Path(tmp) / ".newsagg" / "candidates" / "2026-12-16.json").exists())


class HotTest(unittest.TestCase):
    def test_cross_source_cluster_by_shared_term(self):
        items = adapter.convert(RAW_TWO_SOURCE)
        cs = hot.cluster(items)
        labels = [c["label"] for c in cs]
        self.assertIn("review", labels)
        review = next(c for c in cs if c["label"] == "review")
        self.assertEqual(review["n_sources"], 2)
        self.assertEqual(review["n_titles"], 2)

    def test_same_title_same_source_is_not_cross_source(self):
        # 两条同标题、但仍只有一个源：不能算跨源
        items = [{"title": "alpha beta", "source": "v2ex"},
                 {"title": "alpha beta", "source": "v2ex"}]
        cs = hot.cluster(items)
        self.assertTrue(all(c["n_sources"] == 1 for c in cs))

    def test_report_pool_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".newsagg" / "candidates").mkdir(parents=True)
            payload = {"date": "2026-12-16", "items": adapter.convert(RAW_TWO_SOURCE),
                       "source_status": {"v2ex": "ok", "hackernews": "ok"}}
            (root / ".newsagg" / "candidates" / "2026-12-16.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            old = hot.REPO
            hot.REPO = root  # type: ignore
            try:
                rep = hot.report("2026-12-16")
            finally:
                hot.REPO = old
            self.assertTrue(rep["ok"])
            self.assertEqual(rep["n_cross_source"], 1)


if __name__ == "__main__":
    unittest.main()
