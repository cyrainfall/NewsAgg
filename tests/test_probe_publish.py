# -*- coding: utf-8 -*-
"""微头条探针发布层与「探针能被读回」的唯一消费者。

跑法：python -m unittest tests.test_probe_publish -v

覆盖三件在 2026-11-08 之前**没有**的事：
1. 探针队列的合法性判定（标题硬门、正文长度、去重）；
2. 反查能在作品列表里按正文/标题找回一条微头条并取出 gid；
3. `review` 读回时**看得见微头条**——否则每天真正在做实验的那几条
   会从所有判据里消失（本仓反复出现的「记录了但没有消费者」）。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import publish as pub  # noqa: E402
import publish_probe as pp  # noqa: E402
import publish_daily as pd  # noqa: E402

from growth import engine  # noqa: E402


def _rules():
    tr = pub._load_title_rules()
    return tr, tr.load_rules(ROOT)


class TestProbeValidation(unittest.TestCase):
    def test_good_probe_passes(self):
        tr, rules = _rules()
        c = pp.classify_probe({
            "title": "打工人遇内存涨价，为啥反而省了 2 小时？",
            "body": "因为先算了一笔账再决定不买。130% 是部件的价签，17% 是整机的价签。",
        }, rules, tr)
        self.assertTrue(c["ok"], c["problems"])

    def test_overlong_title_rejected(self):
        tr, rules = _rules()
        c = pp.classify_probe({"title": "打" * 40, "body": "正" * 60}, rules, tr)
        self.assertFalse(c["ok"])
        self.assertTrue(any("长度" in p for p in c["problems"]))

    def test_short_body_rejected(self):
        tr, rules = _rules()
        c = pp.classify_probe({"title": "打工人遇内存涨价，反而省了 2 小时",
                               "body": "太短"}, rules, tr)
        self.assertFalse(c["ok"])

    def test_forbidden_word_rejected_by_title_gate(self):
        tr, rules = _rules()
        c = pp.classify_probe({"title": "震惊！内存要涨价了",
                               "body": "正文" * 30}, rules, tr)
        self.assertFalse(c["ok"])


class TestProbeVerify(unittest.TestCase):
    def _payload(self, gid="1234567890123456", text=None):
        text = text or "打工人遇内存涨价，反而省了 2 小时\n\n先别下单，算一笔账再决定。"
        return {"items": [{"data": [{"assembleCell": {"itemCell": {
            "articleBase": {"gidStr": gid, "title": "", "content": text,
                            "articleURL": f"https://www.toutiao.com/a{gid}"}}}}]}]}

    def test_match_by_body(self):
        hit = pp.match_probe(self._payload(), "标题对不上", "先别下单，算一笔账再决定。")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["gid"], "1234567890123456")

    def test_no_match_returns_none(self):
        self.assertIsNone(pp.match_probe(self._payload(), "完全不同的标题", "完全不同的正文"))

    def test_bad_payload_is_safe(self):
        self.assertIsNone(pp.match_probe({"items": "nope"}, "标题", "正文"))


class TestProbeLedger(unittest.TestCase):
    def test_dedupe_by_title_and_body(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".newsagg").mkdir()
            rec = {"at": "2026-11-08T21:00:00+08:00", "kind": "weitoutiao",
                   "title": "打工人遇内存涨价，反而省了 2 小时",
                   "body_sha256": pp._sha("同一段正文" * 10), "verdict": "title_found"}
            pub.ledger_mod.make_record_id(rec)
            (root / ".newsagg" / "publish-ledger.jsonl").write_text(
                json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
            titles, hashes = pp.ledger_fingerprints(root)
            self.assertTrue(titles)
            self.assertTrue(hashes)
            self.assertIsNotNone(pp.already_sent(
                root, {"title": "打工人遇内存涨价，反而省了2小时"}, titles, hashes))
            self.assertIsNotNone(pp.already_sent(
                root, {"title": "别的标题", "body": "同一段正文" * 10}, titles, hashes))
            self.assertIsNone(pp.already_sent(
                root, {"title": "新标题", "body": "新正文" * 10}, titles, hashes))

    def test_draft_saved_does_not_block_a_real_publish(self):
        """草稿不是「已发过」：09:00 的 dry-run 会在平台留 draft_saved 行。

        2026-11-12 / 11-13 连续两天探针 0 条真发，原因就是 09:00 自检产生的
        dry-run 草稿进了同一个账本，21:00 的去重把它当成「同标题已发过」。
        draft_saved 的 gid 是 null——平台上只有草稿，没有作品。
        """
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".newsagg").mkdir()
            rec = {"at": "2026-11-13T09:21:42+08:00", "kind": "weitoutiao",
                   "title": "你上一场面试考的手写算法",
                   "body_sha256": pp._sha("正文" * 10),
                   "verdict": "draft_saved", "gid": None}
            pub.ledger_mod.make_record_id(rec)
            (root / ".newsagg" / "publish-ledger.jsonl").write_text(
                json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
            titles, hashes = pp.ledger_fingerprints(root)
            self.assertIsNone(
                pp.already_sent(root, {"title": "你上一场面试考的手写算法",
                                       "body": "正文" * 10}, titles, hashes),
                "草稿行不该挡住真发")

    def test_failed_publish_does_not_block_a_retry(self):
        """发失败（publish_failed / login_lost）同样不该永久占坑。"""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".newsagg").mkdir()
            rec = {"at": "2026-11-12T21:00:00+08:00", "kind": "weitoutiao",
                   "title": "发失败的那条", "body_sha256": "",
                   "verdict": "publish_failed", "gid": None}
            pub.ledger_mod.make_record_id(rec)
            (root / ".newsagg" / "publish-ledger.jsonl").write_text(
                json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
            titles, hashes = pp.ledger_fingerprints(root)
            self.assertIsNone(pp.already_sent(
                root, {"title": "发失败的那条"}, titles, hashes))


        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".newsagg").mkdir()
            lines = []
            for kind, slug in (("weitoutiao", "probe-1"), ("article", "2026-11-08-x")):
                rec = {"at": "2026-11-08T21:00:00+08:00", "kind": kind, "slug": slug,
                       "title": slug, "verdict": "title_found", "gid": "1"}
                pub.ledger_mod.make_record_id(rec)
                lines.append(json.dumps(rec, ensure_ascii=False))
            (root / ".newsagg" / "publish-ledger.jsonl").write_text(
                "\n".join(lines) + "\n", encoding="utf-8")
            got = pp.count_probes_today(root, "2026-11-08")
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["slug"], "probe-1")


class TestDailyEntry(unittest.TestCase):
    def test_find_article_requires_same_day_and_cover(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "outputs" / "covers").mkdir(parents=True)
            (root / "outputs" / "2026-11-08-x.md").write_text("# 标题\n\n正文", encoding="utf-8")
            self.assertIsNone(pd.find_article(root, "2026-11-08"))   # 还没封面
            (root / "outputs" / "covers" / "2026-11-08-x.png").write_bytes(b"png")
            self.assertEqual(pd.find_article(root, "2026-11-08")[0], "2026-11-08-x")
            self.assertIsNone(pd.find_article(root, "2026-11-09"))   # 跨日不自动补发


class TestReviewSeesProbes(unittest.TestCase):
    """复查 2026-11-08 之前的结构性盲区：微头条被 latest_per_article 丢掉。"""

    def _rows(self):
        now = datetime.now(engine.CST)
        collected = (now - timedelta(minutes=10)).isoformat(timespec="seconds")
        return [
            # 两条探针：一条高 CTR（赢家），一条低 CTR（停投）
            {"gid": "1234567890123456", "kind": "weitoutiao", "ours": True,
             "collected_at": collected, "published_at": (now - timedelta(hours=2)).isoformat(),
             "title": "探针赢家", "metrics": {"showCount": 1000, "readCount": 30}},
            {"gid": "1234567890123457", "kind": "weitoutiao", "ours": True,
             "collected_at": collected, "published_at": (now - timedelta(hours=3)).isoformat(),
             "title": "探针输家", "metrics": {"showCount": 1000, "readCount": 1}},
            # 一篇长文：高 CTR，但不应与探针混在一起判定
            {"gid": "7696532785528160795", "kind": "article", "ours": True,
             "collected_at": collected, "published_at": (now - timedelta(days=3)).isoformat(),
             "title": "长文", "metrics": {"showCount": 1000, "readCount": 50}},
        ]

    def test_review_pools_probes_and_counts_window(self):
        with tempfile.TemporaryDirectory() as d:
            perf = Path(d) / "perf.jsonl"
            perf.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in self._rows()),
                            encoding="utf-8")
            rv = engine.review(perf, ctr_log=Path(d) / "ctr-log.jsonl")
            self.assertEqual(rv["n_probes"], 2)
            self.assertEqual(rv["n_articles"], 1)
            self.assertEqual(rv["pool_source"], "probes")
            self.assertEqual([w["title"] for w in rv["winners"]], ["探针赢家"])
            self.assertEqual([l["title"] for l in rv["losers"]], ["探针输家"])
            self.assertTrue(rv["probes_sent_in_window"])
            self.assertTrue(all(p["kind"] == "weitoutiao"
                                for p in rv["probes_sent_in_window"]))

    def test_diagnose_keeps_funnel_on_articles(self):
        with tempfile.TemporaryDirectory() as d:
            perf = Path(d) / "perf.jsonl"
            perf.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in self._rows()),
                            encoding="utf-8")
            diag = engine.diagnose(perf)
            self.assertEqual(diag["articles"], 1)      # 探针不算一篇
            self.assertEqual(len(diag["probes_in_window"]), 2)


if __name__ == "__main__":
    unittest.main()
