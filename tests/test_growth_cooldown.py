# -*- coding: utf-8 -*-
"""同结构冷却：长文写不写的唯一确定性判据（2026-11-10 定）。

## 为什么这个测试必须存在

旧规则「有 CTR ≥0.5% 且展现 ≥200 的赢家才写」在 2026-11-10 空转：
两条赢家都过线（0.61%/491、0.60%/998），09:00 仍以「结构昨天刚用过」为由不写。
规则没拦住任何东西，判断发生在规则之外——同一份数据换一天可以得出相反结论。

于是把「同结构」降级成可计算的时间条件：**同一结构冷却 3 天才可复用**
（与分拣层 card cooldown 同一条，ADR-0019 / ADR-0083）。这里钉住三件事：

1. 冷却边界是 `days_since < 3` 才算冷却中，正好 3.0 天放行（否则「3 天」会被
   悄悄读成「4 天」）。
2. 只看卡片 `last_written` 不够：2026-11-09 那篇长文的 `card_file=null`，
   没有任何卡片被更新，`blocked` 会是空 —— 账本必须参与判定。
3. 未挂卡的长文不能成为绕过整条规则的洞，单独一桶冷却。

跑法：python -m unittest tests.test_growth_cooldown -v
"""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from growth.engine import CONFIG, CST, structure_cooldown


def _card(path: Path, name: str, last_written=None, status="active") -> None:
    lines = ["---", f"issue: {name}", f"status: {status}", "created: 2026-10-01"]
    if last_written:
        lines.append(f"last_written: {last_written}")
    lines += ["---", "", f"# {name}", "", "## 当前判断", "", "占位。", ""]
    (path / name).write_text("\n".join(lines), encoding="utf-8")


def _ledger(repo: Path, rows: list) -> None:
    ledger = repo / ".newsagg" / "publish-ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8")


def _repo(td: str) -> Path:
    repo = Path(td)
    (repo / "knowledge" / "cards").mkdir(parents=True)
    return repo


def _article(at: str, card=None, verdict="title_found", slug="a") -> dict:
    return {"at": at, "slug": slug, "kind": "article", "mode": "publish",
            "verdict": verdict, "card_file": card}


class CooldownGateTest(unittest.TestCase):

    def test_card_written_one_day_ago_is_blocked(self) -> None:
        """昨天刚成文 → 今天不能用同一结构，且给出可复用日期。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "x.md", last_written="2026-11-09")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual([c["file"] for c in got["blocked"]], ["x.md"])
            self.assertEqual(got["blocked"][0]["reusable_on"], "2026-11-12")
            self.assertEqual(got["eligible"], [])

    def test_boundary_three_days_is_allowed(self) -> None:
        """正好 3.0 天必须放行——「冷却 3 天」不是「冷却 4 天」。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "x.md", last_written="2026-11-07")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual([c["file"] for c in got["eligible"]], ["x.md"])
            self.assertEqual(got["eligible"][0]["days_since"], 3.0)

    def test_two_days_ago_still_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "x.md", last_written="2026-11-08")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual([c["file"] for c in got["blocked"]], ["x.md"])

    def test_never_written_card_is_eligible(self) -> None:
        """冷却期防的是复读，不是新卡。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "new.md")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual([c["file"] for c in got["eligible"]], ["new.md"])

    def test_retired_card_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "dead.md",
                  last_written="2026-11-09", status="retired")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual(got["eligible"], [])
            self.assertEqual(got["blocked"], [])

    def test_ledger_overrides_stale_card_field(self) -> None:
        """卡片字段停在旧日期，但账本说昨天发过这张卡 → 必须判冷却。

        2026-11-09 实测：卡片 `last_written` 与实际发布脱节时，只看卡片会
        把「刚用过」的结构判成可写。
        """
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "x.md", last_written="2026-10-01")
            _ledger(repo, [_article("2026-11-09T22:00:00+08:00", card="x.md")])
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual([c["file"] for c in got["blocked"]], ["x.md"])
            self.assertLess(got["blocked"][0]["days_since"], 3.0)

    def test_unpublished_failure_does_not_consume_cooldown(self) -> None:
        """`publish_failed` 没发出去，不占用冷却额度。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "x.md", last_written="2026-10-01")
            _ledger(repo, [_article("2026-11-09T22:00:00+08:00", card="x.md",
                                    verdict="publish_failed")])
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual([c["file"] for c in got["eligible"]], ["x.md"])

    def test_uncarded_article_blocks_uncarded_writing(self) -> None:
        """没挂卡的长文自成一体冷却，否则 `card_file=null` 就是绕过规则的后门。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _ledger(repo, [_article("2026-11-09T22:00:00+08:00", card=None,
                                    slug="2026-11-09-uncarded")])
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertTrue(got["uncarded_cooldown"]["blocked"])
            self.assertEqual(got["uncarded_cooldown"]["last"], "2026-11-09")
            self.assertEqual(got["uncarded_cooldown"]["reusable_on"], "2026-11-12")

    def test_uncarded_bucket_expires_after_three_days(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _ledger(repo, [_article("2026-11-06T22:00:00+08:00", card=None)])
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertFalse(got["uncarded_cooldown"]["blocked"])

    def test_missing_ledger_falls_back_to_cards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "x.md", last_written="2026-11-09")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertTrue(got["ok"])
            self.assertEqual([c["file"] for c in got["blocked"]], ["x.md"])
            self.assertFalse(got["uncarded_cooldown"]["blocked"])
            self.assertIsNone(got["uncarded_cooldown"]["last"])

    def test_default_span_matches_config_and_triage(self) -> None:
        """默认 3 天必须与 CONFIG 和分拣层的 --cooldown-days 默认值同数。"""
        self.assertEqual(CONFIG["structure_cooldown_days"], 3)
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual(got["days"], 3)

    def test_must_write_is_always_true(self) -> None:
        """用户指令（2026-11-12）：长文日更不能空窗——冷却不决定「写不写」。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "x.md", last_written="2026-11-09")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertTrue(got["must_write"])
            self.assertTrue(got["blocked"], "冷却事实仍然要如实报出来")
            self.assertEqual(got["pick"]["file"], "x.md", "冷却中也要给出今天能写的那张")

    def test_pick_prefers_longest_rested_card(self) -> None:
        """eligible 非空时，pick 取间隔最大的那张（最不容易复读）。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "recent.md", last_written="2026-11-07")
            _card(repo / "knowledge" / "cards", "oldest.md", last_written="2026-10-01")
            _card(repo / "knowledge" / "cards", "cooling.md", last_written="2026-11-09")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual(got["pick"]["file"], "oldest.md")
            self.assertFalse(got["pick"].get("forced"))

    def test_pick_is_forced_but_never_null_when_all_cooling(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            _card(repo / "knowledge" / "cards", "a.md", last_written="2026-11-08")
            _card(repo / "knowledge" / "cards", "b.md", last_written="2026-11-09")
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertEqual(got["eligible"], [])
            self.assertTrue(got["pick"].get("forced"))
            self.assertEqual(got["pick"]["file"], "a.md", "取 days_since 最大（最早解冻）的那张")

    def test_pick_null_only_when_no_cards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            got = structure_cooldown(date="2026-11-10", root=repo)
            self.assertIsNone(got["pick"])
            self.assertIn("建卡", got["pick_reason"])

    def test_date_defaults_to_today(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            got = structure_cooldown(root=repo)
            self.assertEqual(got["date"], datetime.now(CST).strftime("%Y-%m-%d"))


if __name__ == "__main__":
    unittest.main()
