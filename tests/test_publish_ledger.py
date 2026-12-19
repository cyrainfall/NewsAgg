# -*- coding: utf-8 -*-
"""发布账本模块的接口测试：记录写入自动同步、日期判定与平台作品解析。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".agents" / "lib"))

import publish_ledger as pl  # noqa: E402


def rec(at: str, slug: str, verdict: str = "title_found", **extra) -> dict:
    out = {"at": at, "slug": slug, "verdict": verdict, "mode": "publish"}
    out.update(extra)
    return out


class RecordPublishTest(unittest.TestCase):
    def test_record_publish_appends_runtime_and_syncs_archive(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive = pl.archive_path(root)
            archive.parent.mkdir(parents=True, exist_ok=True)
            archive.write_text(
                json.dumps(rec("2026-12-01T21:00:00+08:00", "archived-only",
                               record_id="arch-id"), ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            new = rec("2026-12-18T21:00:00+08:00", "new-post")
            result = pl.record_publish(root, new)
            self.assertTrue(result["archive_ok"])
            self.assertTrue(new.get("record_id"))
            runtime = pl.read_records(pl.runtime_path(root))
            self.assertEqual([r["slug"] for r in runtime], ["new-post"])
            merged = pl.read_records(pl.archive_path(root))
            self.assertEqual({r["slug"] for r in merged}, {"archived-only", "new-post"})

    def test_archive_sync_failure_keeps_runtime_record(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            new = rec("2026-12-18T21:00:00+08:00", "new-post")
            with mock.patch.object(pl, "sync_archive", side_effect=OSError("boom")):
                result = pl.record_publish(root, new)
            self.assertFalse(result["archive_ok"])
            self.assertIn("boom", result["archive_error"])
            self.assertEqual([r["slug"] for r in pl.read_records(pl.runtime_path(root))],
                             ["new-post"])

    def test_credential_record_stays_runtime_but_not_archive(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = rec("2026-12-18T21:00:00+08:00", "secret-post", sessionid="do-not-commit")
            result = pl.record_publish(root, bad)
            self.assertTrue(result["archive_ok"])
            self.assertEqual(result.get("skipped_for_credentials"), 1)
            self.assertEqual([r["slug"] for r in pl.read_records(pl.runtime_path(root))],
                             ["secret-post"])
            self.assertEqual(pl.read_records(pl.archive_path(root)), [])


class PublishedArticlesTest(unittest.TestCase):
    def test_predicate_keeps_only_real_longform_publishes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rows = [
                rec("2026-12-18T21:00:00+08:00", "today-ok"),
                rec("2026-12-18T21:01:00+08:00", "today-reviewing",
                    verdict="title_found:reviewing"),
                rec("2026-12-18T21:02:00+08:00", "today-draft", verdict="draft_saved"),
                rec("2026-12-18T21:03:00+08:00", "today-accidental", accidental=True),
                rec("2026-12-18T21:04:00+08:00", "today-probe", kind="weitoutiao"),
                rec("2026-12-18T21:05:00+08:00", "probe-123"),
                rec("2026-12-17T21:00:00+08:00", "yesterday"),
            ]
            pl.runtime_path(root).parent.mkdir(parents=True, exist_ok=True)
            pl.runtime_path(root).write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                encoding="utf-8",
            )
            got = {r["slug"] for r in pl.published_articles(root, "2026-12-18")}
            self.assertEqual(got, {"today-ok", "today-reviewing"})


class LocalIndexTest(unittest.TestCase):
    def test_gid_title_and_output_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "outputs").mkdir(parents=True, exist_ok=True)
            (root / "outputs" / "2026-12-18-output.md").write_text(
                "# Output Title\n\n正文\n", encoding="utf-8")
            pl.runtime_path(root).parent.mkdir(parents=True, exist_ok=True)
            pl.runtime_path(root).write_text(
                json.dumps(rec("2026-12-18T21:00:00+08:00", "2026-12-18-ledger",
                               gid="g1", title="Ledger Title",
                               title_on_platform="Platform Title"), ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            index = pl.local_index(root)
            self.assertEqual(pl.resolve_slug(index, gid="g1"), "2026-12-18-ledger")
            self.assertEqual(pl.resolve_slug(index, title="Platform Title"),
                             "2026-12-18-ledger")
            self.assertEqual(pl.resolve_slug(index, title="Ledger Title"),
                             "2026-12-18-ledger")
            self.assertEqual(pl.resolve_slug(index, title="Output Title"),
                             "2026-12-18-output")
            self.assertIsNone(pl.resolve_slug(index, title="missing"))
            self.assertEqual(index["meta"]["by_gid"], 1)
            self.assertEqual(index["meta"]["from_outputs"], 1)


if __name__ == "__main__":
    unittest.main()
