# -*- coding: utf-8 -*-
"""表现观察模块的接口测试。

钉住 2026-12-19 重构的核心语义：
- `date` 是观察日，`published_at` 是发布日；
- 每篇文章（ours + article）只取最新一次观测；
- coverage 按成稿 slug 对齐，不再拿旧文的读回行顶替今天成稿；
- 写入口 upsert 保留旧 detail，dry-run 不落盘；
- 基准/降频判定搬进模块后可独立测试。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".agents" / "lib"))

import performance_observations as obs  # noqa: E402


def row(date: str, gid: str, *, slug: str, published_at: str,
        collected_at: str | None = None, ours: bool = True,
        kind: str | None = "article", show: int = 1000, read: int = 50,
        read_rate: float | None = 0.05, detail: dict | None = None) -> dict:
    rec = {
        "gid": gid, "slug": slug, "title": f"title-{slug}",
        "date": date, "published_at": published_at,
        "collected_at": collected_at or f"{date}T21:30:00+08:00",
        "ours": ours, "metrics": {"showCount": show, "readCount": read},
        "read_rate": read_rate,
    }
    if kind is not None:
        rec["kind"] = kind
    if detail is not None:
        rec["detail"] = detail
    return rec


class RowSemanticsTest(unittest.TestCase):
    def test_record_kind_falls_back_on_legacy_rows(self) -> None:
        self.assertEqual(obs.record_kind({"gid": "12345678901234567"}), "weitoutiao")
        self.assertEqual(obs.record_kind({"gid": "7701389368845500963"}), "article")
        self.assertEqual(obs.record_kind({"gid": "12345678901234567", "kind": "article"}),
                         "article")

    def test_latest_per_article_picks_newest_and_filters(self) -> None:
        rows = [
            row("2026-12-17", "g1", slug="a", published_at="2026-12-17T21:00:00+08:00",
                collected_at="2026-12-17T21:30:00+08:00", read=10),
            row("2026-12-18", "g1", slug="a", published_at="2026-12-17T21:00:00+08:00",
                collected_at="2026-12-18T21:30:00+08:00", read=50),
            row("2026-12-18", "g2", slug="probe", published_at="2026-12-18T21:00:00+08:00",
                kind="weitoutiao"),
            row("2026-12-18", "g3", slug="other", published_at="2026-12-18T21:00:00+08:00",
                ours=False),
            row("2026-12-18", "g4", slug="b", published_at="2026-12-18T21:00:00+08:00"),
        ]
        latest = obs.latest_per_article(rows)
        self.assertEqual([r["slug"] for r in latest], ["a", "b"])
        self.assertEqual(latest[0]["read_rate"], 0.05)
        self.assertEqual(latest[0]["metrics"]["readCount"], 50)

    def test_rows_for_publication_date_is_latest_only(self) -> None:
        rows = [
            row("2026-12-17", "g1", slug="a", published_at="2026-12-17T21:00:00+08:00",
                collected_at="2026-12-17T21:30:00+08:00"),
            row("2026-12-18", "g1", slug="a", published_at="2026-12-17T21:00:00+08:00",
                collected_at="2026-12-18T21:30:00+08:00"),
            row("2026-12-17", "g2", slug="probe", published_at="2026-12-17T21:00:00+08:00",
                kind="weitoutiao"),
        ]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            obs.write_rows(root, rows)
            picked = obs.rows_for_publication_date(root, "2026-12-17")
            self.assertEqual([r["slug"] for r in picked], ["a"])
            self.assertEqual(picked[0]["date"], "2026-12-18")


class CoverageTest(unittest.TestCase):
    def _root(self, td: str, date: str, slugs: list[str]) -> Path:
        root = Path(td)
        for slug in slugs:
            (root / "outputs").mkdir(parents=True, exist_ok=True)
            (root / "outputs" / f"{slug}.md").write_text("# 标题\n", encoding="utf-8")
        return root

    def test_covered_when_every_output_has_an_observation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            date = "2026-12-18"
            root = self._root(td, date, [f"{date}-a", f"{date}-b"])
            obs.write_rows(root, [
                row("2026-12-18", "g1", slug=f"{date}-a",
                    published_at=f"{date}T21:00:00+08:00"),
                row("2026-12-19", "g2", slug=f"{date}-b",
                    published_at=f"{date}T21:00:00+08:00",
                    collected_at="2026-12-19T21:30:00+08:00"),
            ])
            got = obs.coverage(root, date)
            self.assertTrue(got["covered"])
            self.assertEqual(got["articles_today"], 2)
            self.assertEqual([x["slug"] for x in got["observed"]], [f"{date}-a", f"{date}-b"])
            self.assertEqual(got["missing"], [])

    def test_old_articles_read_today_do_not_cover_today(self) -> None:
        # 2026-12-16 的成稿没有平台观测，当天只读回了旧文两篇。
        with tempfile.TemporaryDirectory() as td:
            date = "2026-12-16"
            root = self._root(td, date, [f"{date}-draft"])
            obs.write_rows(root, [
                row("2026-12-16", "g-old-1", slug="2026-12-14-old",
                    published_at="2026-12-14T21:00:00+08:00"),
                row("2026-12-16", "g-old-2", slug="2026-12-15-old",
                    published_at="2026-12-15T21:00:00+08:00"),
            ])
            got = obs.coverage(root, date)
            self.assertFalse(got["covered"])
            self.assertEqual(got["missing"], [f"{date}-draft"])

    def test_no_outputs_is_not_covered(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            got = obs.coverage(Path(td), "2026-12-16")
            self.assertFalse(got["covered"])
            self.assertEqual(got["articles_today"], 0)


class UpsertTest(unittest.TestCase):
    def test_update_same_day_gid_preserves_detail_and_counts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            first = row("2026-12-18", "g1", slug="a",
                        published_at="2026-12-18T21:00:00+08:00", detail={"avg": 1.2})
            res = obs.upsert(root, [first])
            self.assertEqual(len(res["new_records"]), 1)
            self.assertTrue(obs.store_path(root).exists())

            second = row("2026-12-18", "g1", slug="a",
                         published_at="2026-12-18T21:00:00+08:00", read=80,
                         detail=None)
            res2 = obs.upsert(root, [second])
            self.assertEqual(len(res2["new_records"]), 0)
            self.assertEqual(len(res2["updated_records"]), 1)
            saved = obs.read_rows(root)
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["detail"], {"avg": 1.2})
            self.assertEqual(saved[0]["metrics"]["readCount"], 80)

    def test_persist_false_does_not_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res = obs.upsert(root, [row("2026-12-18", "g1", slug="a",
                                        published_at="2026-12-18T21:00:00+08:00")],
                             persist=False)
            self.assertEqual(len(res["new_records"]), 1)
            self.assertFalse(obs.store_path(root).exists())


class ReadbackSummaryTest(unittest.TestCase):
    def test_summary_carries_status_unmatched_and_cookie_expiry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".newsagg").mkdir(parents=True, exist_ok=True)
            (root / ".newsagg" / "performance-status.json").write_text(json.dumps({
                "ok": True, "unmatched": [{"title": "x"}],
                "cookie_expiry": {"level": "expiring", "days_left": 2,
                                  "message": "cookie 快过期"},
            }, ensure_ascii=False), encoding="utf-8")
            obs.write_rows(root, [row("2026-12-18", "g1", slug="a",
                                      published_at="2026-12-18T21:00:00+08:00")])
            got = obs.readback_summary(root, "2026-12-18")
            self.assertEqual(len(got["rows"]), 1)
            self.assertEqual(got["unmatched"], [{"title": "x"}])
            self.assertEqual(got["cookie_expiry"]["level"], "expiring")


class EvaluateTest(unittest.TestCase):
    def _series(self, rates: list[float]) -> list[dict]:
        out = []
        for i, rate in enumerate(rates):
            out.append(row(
                f"2026-12-{10 + i:02d}", f"g{i}", slug=f"a{i}",
                published_at=f"2026-12-{10 + i:02d}T21:00:00+08:00",
                read_rate=rate,
            ))
        return out

    def test_cold_start_does_not_establish_baseline(self) -> None:
        got = obs.evaluate(self._series([0.1, 0.1, 0.1, 0.1]),
                           window=5, coldstart=5, low_ratio=0.5, low_streak=3)
        self.assertEqual(got["status"], "cold_start")
        self.assertIsNone(got["baseline_read_rate"])

    def test_three_low_observations_trigger_downshift(self) -> None:
        got = obs.evaluate(self._series([0.1, 0.1, 0.1, 0.1, 0.03, 0.02, 0.01]),
                           window=4, coldstart=5, low_ratio=0.5, low_streak=3)
        self.assertEqual(got["status"], "downshift")
        self.assertGreaterEqual(got["low_streak"], 3)

    def test_zero_baseline_still_triggers_on_zero_reads(self) -> None:
        got = obs.evaluate(self._series([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]),
                           window=4, coldstart=5, low_ratio=0.5, low_streak=3)
        self.assertEqual(got["status"], "downshift")


if __name__ == "__main__":
    unittest.main()
