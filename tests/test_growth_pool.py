# -*- coding: utf-8 -*-
"""选题信号池的接口测试：raw 枚举、状态合并、去重、摘要与 brief 消费。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BRIEF = ROOT / ".agents" / "skills" / "newsagg-brief" / "scripts"
if str(BRIEF) not in sys.path:
    sys.path.insert(0, str(BRIEF))

import brief  # noqa: E402
from growth import hot, pool  # noqa: E402

DATE = "2026-12-18"


def _write_raw(root: Path, name: str, payload: dict) -> Path:
    d = pool.raw_dir(DATE, root=root)
    d.mkdir(parents=True, exist_ok=True)
    path = d / name
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _topic(query: str, results: list[dict], source_status: dict | None = None) -> dict:
    return {"query": query, "results": results,
            "source_status": source_status or {}}


class RawFilesTest(unittest.TestCase):
    def test_raw_files_includes_rerun_suffixes_and_excludes_judgments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_raw(root, "agents-raw.json", _topic("agents", []))
            _write_raw(root, f"agents-raw-{DATE}.json", _topic("agents", []))
            _write_raw(root, f"agents-raw-{DATE}-1.json", _topic("agents", []))
            _write_raw(root, "discover-pending.json",
                       {"report": {"topics": []}})
            _write_raw(root, "judgments.json", {"bundle_id": "x", "judgments": []})
            names = [p.name for p in pool.raw_files(DATE, root=root)]
            self.assertEqual(sorted(names), sorted([
                "agents-raw.json",
                f"agents-raw-{DATE}.json",
                f"agents-raw-{DATE}-1.json",
                "discover-pending.json",
            ]))


class SourceStatusTest(unittest.TestCase):
    def test_merge_priority_is_deterministic(self) -> None:
        raws = [
            {"source_status": {"v2ex": "partial", "hackernews": "unreachable",
                               "reddit": "no-results", "x": "ok",
                               "y": "timeout"}},
            {"source_status": {"v2ex": "unreachable", "hackernews": "no-results",
                               "reddit": "partial", "x": "unreachable",
                               "y": "unreachable"}},
        ]
        got = pool.merge_source_status(raws)
        self.assertEqual(got["v2ex"], "partial")
        self.assertEqual(got["hackernews"], "no-results")
        self.assertEqual(got["reddit"], "partial")
        self.assertEqual(got["x"], "ok")
        self.assertEqual(got["y"], "timeout")

    def test_source_problems_marks_partial(self) -> None:
        self.assertEqual(pool.source_problems({"ok": "ok", "v2ex": "partial",
                                               "juejin": "unreachable",
                                               "digg": "no-results"}),
                         {"v2ex": "partial", "juejin": "unreachable"})


class BuildPoolTest(unittest.TestCase):
    def test_dedupe_by_url_merges_sources_and_keeps_higher_hot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_raw(root, "a-raw.json", _topic("q1", [{
                "candidate_id": "u1", "source": "hackernews", "title": "Same story",
                "url": "https://x/1", "engagement": {"points": 10}, "summary": "a",
            }]))
            _write_raw(root, "b-raw.json", _topic("q2", [{
                "candidate_id": "u1", "source": "v2ex", "title": "Same story",
                "url": "https://x/1", "engagement": {"points": 20},
                "published_at": DATE, "summary": "b",
            }]))
            payload = pool.build_candidates(pool.raw_files(DATE, root=root), DATE, root=root)
            self.assertEqual(len(payload["items"]), 1)
            item = payload["items"][0]
            self.assertEqual(item["hot"], 20)
            self.assertEqual(item["sources"], ["hackernews", "v2ex"])
            self.assertEqual(item["published_at"], DATE)
            self.assertTrue(pool.candidates_path(DATE, root=root).exists())
            self.assertTrue((pool.raw_dir(DATE, root=root).parent / "sources.json").exists())

    def test_discovery_build_forms_cross_source_cluster(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_raw(root, "discover-pending.json", {
                "report": {
                    "domain": "AI coding", "source_status": {"hackernews": "ok"},
                    "topics": [
                        {"name": "Acme pricing changes", "rank": 1,
                         "sources": ["hackernews", "v2ex"],
                         "evidence_urls": ["https://x/1"]},
                        {"name": "Acme pricing shift", "rank": 2,
                         "sources": ["hackernews"],
                         "evidence_urls": ["https://x/2"]},
                    ],
                },
            })
            payload = pool.build_candidates(pool.raw_files(DATE, root=root), DATE, root=root)
            items = payload["items"]
            self.assertEqual([i["sources"] for i in items],
                             [["hackernews", "v2ex"], ["hackernews"]])
            summary = pool.summary(DATE, root=root)
            self.assertTrue(summary["ok"])
            self.assertEqual(summary["sources"], ["hackernews", "v2ex"])
            rep = hot.report(items, date=DATE, pool_summary=summary)
            self.assertEqual(rep["n_cross_source"], 1)
            self.assertEqual(rep["clusters"][0]["sources"], ["hackernews", "v2ex"])

    def test_summary_reports_problem_sources_and_missing_pool(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_raw(root, "a-raw.json", _topic("q", [{
                "candidate_id": "u1", "source": "v2ex", "title": "t",
                "url": "https://x/1",
            }], {"v2ex": "partial", "hackernews": "unreachable"}))
            pool.build_candidates(pool.raw_files(DATE, root=root), DATE, root=root)
            summary = pool.summary(DATE, root=root)
            self.assertEqual(summary["source_problems"],
                             {"v2ex": "partial", "hackernews": "unreachable"})
            missing = pool.summary("1999-01-01", root=root)
            self.assertFalse(missing["ok"])
            self.assertIn("候选池不存在", missing["reason"])


class BriefUsesPoolTest(unittest.TestCase):
    def _pool(self, root: Path) -> None:
        _write_raw(root, "discover-pending.json", {
            "report": {
                "domain": "AI coding",
                "source_status": {"v2ex": "partial", "hackernews": "ok"},
                "topics": [
                    {"name": "Acme pricing changes", "rank": 1,
                     "sources": ["hackernews", "v2ex"],
                     "evidence_urls": ["https://x/1"]},
                    {"name": "Acme pricing shift", "rank": 2,
                     "sources": ["hackernews"],
                     "evidence_urls": ["https://x/2"]},
                ],
            },
        })
        pool.build_candidates(pool.raw_files(DATE, root=root), DATE, root=root)

    def test_section_signal_reads_pool(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pool(root)
            lines = brief.section_signal(root, DATE)
            text = "\n".join(lines)
            self.assertIn("池 2 条 / 1 个跨源簇", text)
            self.assertIn("**pricing**", text)

    def test_section_actions_reports_source_problems_from_pool(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pool(root)
            text = "\n".join(brief.section_actions(root, DATE))
            self.assertIn("源降级：v2ex=partial", text)


if __name__ == "__main__":
    unittest.main()
