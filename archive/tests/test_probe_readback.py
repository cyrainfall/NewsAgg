# -*- coding: utf-8 -*-
"""探针读回：微头条必须真的进得了 review（2026-11-11 修的那处静默失明）。

## 事故形状

`performance.py` 把微头条落库时写 `ours: false`（ADR-0047 的本意只是「不占**文章**
基准序列」）。而 `latest_per_content` / `probe_window` / `diagnose` / `review`
四处都在用 `if not r.get("ours"): continue` 过滤——于是 11-09、11-10 各发 6 条探针，
`review` 里 `n_probes` 仍然是 0，`winners=0`。探针发得再多也读不回来，
而「没测到」看起来和「全败」一模一样。

修法不是把 `ours` 改成 True（那会让探针消耗长文的冷启动豁免），
而是给微头条一个独立字段 + 一个统一判据 `belongs_to_us()`。

这里钉住三件事：
1. 判据本身：文章看 `ours`，微头条看 `ours_probe`，历史行退回 `kind+matched`。
2. 端到端：一份只有探针的 performance.jsonl，`review` / `diagnose` 必须看得见它。
3. 分页：作品列表只回 10 条时，翻页要能补回来，且服务端不认 page 时不能空转。

跑法：python -m unittest tests.test_probe_readback -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CST = timezone(timedelta(hours=8))
PERF = ROOT / ".agents" / "skills" / "newsagg-performance" / "scripts"
for path in (ROOT, PERF):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from growth.engine import belongs_to_us, diagnose, review  # noqa: E402


def _row(gid: str, *, kind: str, ours: bool, ours_probe=None,
         show=2000, read=10, hours_ago=1.0, date="2026-11-10",
         matched=True, title="标题") -> dict:
    now = datetime(2026, 11, 11, 12, 0, tzinfo=CST)
    published = (now - timedelta(hours=hours_ago)).isoformat()
    row = {"date": date, "gid": gid, "kind": kind, "title": title,
           "ours": ours, "matched": matched, "slug": f"probe-{gid}",
           "published_at": published, "collected_at": now.isoformat(),
           "metrics": {"showCount": show, "readCount": read}}
    if ours_probe is not None:
        row["ours_probe"] = ours_probe
    return row


class BelongsToUsTest(unittest.TestCase):

    def test_article_uses_ours(self) -> None:
        self.assertTrue(belongs_to_us({"ours": True, "kind": "article"}))
        self.assertFalse(belongs_to_us({"ours": False, "kind": "article"}))

    def test_new_probe_uses_ours_probe(self) -> None:
        self.assertTrue(belongs_to_us({"ours": False, "ours_probe": True,
                                       "kind": "weitoutiao"}))
        self.assertFalse(belongs_to_us({"ours": False, "ours_probe": False,
                                        "kind": "weitoutiao"}))

    def test_legacy_probe_row_without_new_field(self) -> None:
        """11-11 之前落库的行没有 ours_probe：靠 kind+matched 认回来。"""
        self.assertTrue(belongs_to_us({"ours": False, "kind": "weitoutiao",
                                       "matched": True}))
        self.assertFalse(belongs_to_us({"ours": False, "kind": "weitoutiao",
                                        "matched": False}))

    def test_short_gid_without_kind_is_probe(self) -> None:
        """老记录没有 kind 字段：gid ≤17 位按微头条判（ADR-0047 实测）。"""
        self.assertTrue(belongs_to_us({"ours": False, "gid": "1881392485269515",
                                       "matched": True}))


class ProbeReadbackTest(unittest.TestCase):
    """只有探针的一份快照，读回侧必须看见它们。"""

    def _write(self, td: str, rows: list) -> Path:
        path = Path(td) / "performance.jsonl"
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                        encoding="utf-8")
        return path

    def test_review_counts_probes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            perf = self._write(td, [
                _row("1881392485269515", kind="weitoutiao", ours=False,
                     ours_probe=True, show=40, read=1, title="探针一"),
                _row("1881392598913227", kind="weitoutiao", ours=False,
                     ours_probe=True, show=35, read=0, title="探针二"),
            ])
            got = review(path=perf, ctr_log=Path(td) / "ctr-log.jsonl")
            self.assertEqual(got["n_probes"], 2, "两条微头条必须被 review 看见")
            sent = got["probes_sent_in_window"]
            sent_n = len(sent) if isinstance(sent, list) else int(sent)
            self.assertGreaterEqual(sent_n, 2, "窗口计数必须真的数到这两条探针")

    def test_review_sees_legacy_probe_rows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            perf = self._write(td, [
                _row("1881392485269515", kind="weitoutiao", ours=False,
                     ours_probe=None, show=40, read=1),
            ])
            got = review(path=perf, ctr_log=Path(td) / "ctr-log.jsonl")
            self.assertEqual(got["n_probes"], 1)

    def test_diagnose_reports_probes_in_window(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            perf = self._write(td, [
                _row("1881392485269515", kind="weitoutiao", ours=False,
                     ours_probe=True, show=40, read=1),
            ])
            got = diagnose(path=perf)
            self.assertEqual(got["probes_sent_in_window"], 1)
            self.assertEqual(got["articles"], 0, "探针不能算成长文漏斗")

    def test_article_baseline_unaffected_by_probes(self) -> None:
        """探针进来之后，长文漏斗的 articles/CTR 仍只算文章。"""
        with tempfile.TemporaryDirectory() as td:
            perf = self._write(td, [
                _row("7706199752769126921", kind="article", ours=True,
                     show=1000, read=5, title="长文"),
                _row("1881392485269515", kind="weitoutiao", ours=False,
                     ours_probe=True, show=40, read=1),
            ])
            got = diagnose(path=perf)
            self.assertEqual(got["articles"], 1)
            self.assertEqual(got["total_show"], 1000)
            self.assertEqual(got["total_read"], 5)


class PaginationTest(unittest.TestCase):
    """作品列表只回 10 条 → 翻页补齐；服务端不认 page 时立刻停。"""

    def setUp(self) -> None:
        import performance as perf_mod
        self.mod = perf_mod

    def test_pages_are_merged_and_deduped(self) -> None:
        def fake_fetch(pub, root, account, limit, page=1):
            pages = {
                1: [{"gid": f"g{i}", "title": f"t{i}", "kind": "article",
                     "metrics": {"showCount": 1, "readCount": 0}} for i in range(10)],
                2: [{"gid": f"g{i}", "title": f"t{i}", "kind": "article",
                     "metrics": {"showCount": 1, "readCount": 0}} for i in range(8, 16)],
            }
            if page not in pages:
                return {}, {"error": "empty page"}
            return {"items": [{"data": pages[page]}]}, {"page": page}

        original = self.mod.fetch_content_list
        original_extract = self.mod.extract_articles
        try:
            self.mod.fetch_content_list = fake_fetch
            self.mod.extract_articles = lambda raw: (raw["items"][0]["data"], {})
            articles, meta = self.mod._fetch_via_browser(None, Path("."), "default", 20)
        finally:
            self.mod.fetch_content_list = original
            self.mod.extract_articles = original_extract

        gids = [a["gid"] for a in articles]
        self.assertEqual(len(gids), len(set(gids)), "页间重叠必须去重")
        self.assertEqual(len(articles), len(gids))
        self.assertEqual(len(articles), 16, "两页 10+8 去重后 16 条")
        self.assertEqual(meta["pages"], 2)

    def test_server_ignoring_page_does_not_spin(self) -> None:
        calls = {"n": 0}

        def fake_fetch(pub, root, account, limit, page=1):
            calls["n"] += 1
            return ({"items": [{"data": [{"gid": "g1", "title": "t",
                                          "kind": "article",
                                          "metrics": {"showCount": 1, "readCount": 0}}]}]},
                    {"page": page})

        original = self.mod.fetch_content_list
        original_extract = self.mod.extract_articles
        try:
            self.mod.fetch_content_list = fake_fetch
            self.mod.extract_articles = lambda raw: (raw["items"][0]["data"], {})
            articles, meta = self.mod._fetch_via_browser(None, Path("."), "default", 20)
        finally:
            self.mod.fetch_content_list = original
            self.mod.extract_articles = original_extract

        self.assertEqual(len(articles), 1)
        self.assertTrue(meta.get("page_ignored"))
        self.assertEqual(calls["n"], 2, "第一页有新内容，第二页重复 → 停，不能再翻")


if __name__ == "__main__":
    unittest.main()
