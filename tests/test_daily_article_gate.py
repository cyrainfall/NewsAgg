# -*- coding: utf-8 -*-
"""发布日模块的接口测试：红灯语义、跳过规则、dry-run 报告与熔断查询。

2026-12-19 重构：每日入口收成 `publish_daily.run(date, mode, root=..., publish_fn=...)`
与 `publish_daily.check_blocked(root=...)`。测试通过显式注入临时 root 与假发布内核
跨过接口，不再 monkeypatch 模块全局，也不依赖探针/观点卡的旧语义。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import publish  # noqa: E402
import publish_daily  # noqa: E402

DATE = "2026-12-19"


def _repo(td: str) -> Path:
    root = Path(td)
    (root / "outputs" / "covers").mkdir(parents=True, exist_ok=True)
    (root / ".newsagg").mkdir(parents=True, exist_ok=True)
    return root


def _article(root: Path, slug: str, *, with_cover: bool = True,
             with_h1: bool = True) -> tuple[str, Path]:
    body = "# 一个真实的标题\n\n正文段落。\n" if with_h1 else "正文段落没有一级标题。\n"
    (root / "outputs" / f"{slug}.md").write_text(body, encoding="utf-8")
    cover = root / "outputs" / "covers" / f"{slug}.png"
    if with_cover:
        cover.write_bytes(b"png")
    return slug, cover


def _env() -> dict:
    return {"TEMP": tempfile.gettempdir(), "TMP": tempfile.gettempdir()}


class FakePublish:
    def __init__(self, result=None, exc=None):
        self.result = result if result is not None else {
            "ok": True, "verdict": "title_found"}
        self.exc = exc
        self.calls: list = []

    def __call__(self, slug, cover, *, mode, root):
        self.calls.append({"slug": slug, "cover": Path(cover), "mode": mode, "root": Path(root)})
        if self.exc is not None:
            raise self.exc
        return dict(self.result)


class PublishDayTest(unittest.TestCase):
    def _run(self, root, date=DATE, mode="publish", fake=None):
        return publish_daily.run(
            date, mode, root=root,
            publish_fn=fake or FakePublish(),
            environ=_env(),
        )

    def test_success_calls_publish_and_writes_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            slug, cover = _article(root, f"{DATE}-demo")
            fake = FakePublish()
            report = self._run(root, fake=fake)
            self.assertTrue(report["ok"])
            self.assertEqual(report["article"]["verdict"], "title_found")
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(fake.calls[0]["slug"], slug)
            self.assertEqual(fake.calls[0]["cover"], cover)
            self.assertEqual(fake.calls[0]["mode"], "publish")
            path = root / "growth" / "data" / f"publish-{DATE}.json"
            self.assertTrue(path.exists())
            on_disk = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(on_disk["ok"])
            self.assertNotIn("probes", on_disk)
            self.assertNotIn("card", on_disk)

    def test_missing_article_is_a_red_light(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            report = self._run(root)
            self.assertFalse(report["ok"])
            self.assertTrue(report["article"]["missing"])
            self.assertEqual(report["article"]["severity"], "error")
            self.assertEqual(report["article"]["reason"], "no_article")

    def test_missing_cover_is_distinct_from_missing_article(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            _article(root, f"{DATE}-demo", with_cover=False)
            report = self._run(root)
            self.assertFalse(report["ok"])
            self.assertTrue(report["article"]["missing"])
            self.assertEqual(report["article"]["reason"], "no_cover")

    def test_missing_h1_in_publish_core_is_a_red_light(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            slug, cover = _article(root, f"{DATE}-demo", with_h1=False)
            result = publish.publish_article(slug, cover, mode="publish", root=root)
            self.assertFalse(result["ok"])
            self.assertEqual(result["stage"], "input")
            self.assertIn("一级标题", result["message"])

    def test_publish_failure_is_a_red_light(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            _article(root, f"{DATE}-demo")
            fake = FakePublish({"ok": False, "stage": "verify",
                                "verdict": "not_published_needs_review"})
            report = self._run(root, fake=fake)
            self.assertFalse(report["ok"])
            self.assertEqual(report["article"]["verdict"], "not_published_needs_review")

    def test_publish_exception_still_writes_a_red_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            _article(root, f"{DATE}-demo")
            report = self._run(root, fake=FakePublish(exc=RuntimeError("boom")))
            self.assertFalse(report["ok"])
            self.assertEqual(report["article"]["stage"], "exception")
            path = root / "growth" / "data" / f"publish-{DATE}.json"
            self.assertTrue(path.exists())
            self.assertFalse(json.loads(path.read_text(encoding="utf-8"))["ok"])

    def test_already_published_today_is_a_legal_skip_even_without_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            (root / ".newsagg" / "publish-ledger.jsonl").write_text(
                json.dumps({"at": f"{DATE}T21:10:00+08:00", "slug": f"{DATE}-old",
                            "mode": "publish", "verdict": "title_found",
                            "record_id": "r1"}, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            fake = FakePublish()
            report = self._run(root, fake=fake)
            self.assertTrue(report["ok"])
            self.assertIn("今天已发过长文", report["article"]["skipped"])
            self.assertEqual(fake.calls, [])

    def test_draft_does_not_consume_daily_quota(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            (root / ".newsagg" / "publish-ledger.jsonl").write_text(
                json.dumps({"at": f"{DATE}T20:10:00+08:00", "slug": f"{DATE}-draft",
                            "mode": "dry-run", "verdict": "draft_saved",
                            "record_id": "r1"}, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            fake = FakePublish()
            report = self._run(root, fake=fake)
            self.assertFalse(report["ok"])
            self.assertEqual(report["article"]["reason"], "no_article")
            self.assertEqual(fake.calls, [])

    def test_dry_run_writes_its_own_report_and_keeps_production_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            _article(root, f"{DATE}-demo")
            prod = root / "growth" / "data" / f"publish-{DATE}.json"
            prod.parent.mkdir(parents=True, exist_ok=True)
            prod.write_text('{"sentinel": true}', encoding="utf-8")
            fake = FakePublish({"ok": True, "verdict": "draft_saved"})
            report = self._run(root, mode="dry-run", fake=fake)
            self.assertTrue(report["ok"])
            self.assertEqual(fake.calls[0]["mode"], "dry-run")
            self.assertEqual(prod.read_text(encoding="utf-8"), '{"sentinel": true}')
            dry = root / "growth" / "data" / f"publish-{DATE}-dry-run.json"
            self.assertTrue(dry.exists())
            self.assertEqual(json.loads(dry.read_text(encoding="utf-8"))["mode"], "dry-run")


class BlockedTest(unittest.TestCase):
    def test_no_breaker_means_not_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            self.assertEqual(publish_daily.check_blocked(root=root),
                             {"blocked": False, "reason": None, "tripped_at": None})

    def test_breaker_is_reported_not_cleared(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = _repo(td)
            path = root / ".newsagg" / "breaker.json"
            path.write_text(json.dumps({"tripped": True, "reason": "login_lost",
                                        "tripped_at": "2026-12-19T20:00:00+08:00"}),
                            encoding="utf-8")
            got = publish_daily.check_blocked(root=root)
            self.assertTrue(got["blocked"])
            self.assertEqual(got["reason"], "login_lost")
            self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
