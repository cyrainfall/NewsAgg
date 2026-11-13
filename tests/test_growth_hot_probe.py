# -*- coding: utf-8 -*-
"""热点补投通道（ADR-0099 Phase 3）的回归。

四条契约，每条都对应一次真实的失败模式：

1. **只追加**：09:00 定的条目一个字不动（旧条目原样保留、id 不变）；
2. **额度共享**：追加不能把当天探针推过 6 条；
3. **权威校验只有一处**：校验不过就**回滚**，队列不能留下半条脏数据
   （ADR-0098 的教训：写进队列 ≠ 发得出去，而中间没有任何一步会告诉你）；
4. **主语测试不过不许进队列**（ADR-0097）：探针也一样，不是只有长文。
"""
import json
import tempfile
import unittest
from pathlib import Path

from growth import hot_probe


def good(title="英伟达员工早上收到的信：CEO 换了人，活没变",
         body="英伟达官网把临时 CEO 排到了简介第一位。对员工来说，这条新闻落到手上"
              "的样子很具体：早上开会，老板换了个名字，手里的项目、排期、周报一个字没变。"):
    return {"pattern": "问句好奇缺口", "topic": "英伟达CEO更替", "title": title, "body": body}


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "growth" / "data").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def write_queue(self, date, probes):
        p = self.root / "growth" / "data" / f"probes-{date}.json"
        p.write_text(json.dumps({"date": date, "probes": probes}, ensure_ascii=False,
                                indent=2) + "\n", encoding="utf-8")
        return p

    def read_queue(self, date):
        p = self.root / "growth" / "data" / f"probes-{date}.json"
        return json.loads(p.read_text(encoding="utf-8"))

    def stub_validator(self, will_send_indexes):
        """放一个假的 publish_probe.py：只吐 JSON，用来测回滚。"""
        d = self.root / ".agents" / "skills" / "newsagg-publish" / "scripts"
        d.mkdir(parents=True)
        payload = {"ok": True, "will_send": [{"index": i} for i in will_send_indexes],
                   "skipped": []}
        (d / "publish_probe.py").write_text(
            "print(%r)\n" % json.dumps(payload), encoding="utf-8")


class TestPending(_Base):
    def test_reports_room_and_uncovered_cluster(self):
        self.write_queue("2026-12-01", [{"id": "p1", "title": "某条旧探针"},
                                        {"id": "p2", "title": "另一条旧探针"}])
        rep = {"ok": True, "date": "2026-12-01", "clusters": [
            {"label": "英伟达", "must_cover": True, "in_plan": False, "is_rest": False,
             "n_titles": 31, "n_sources": 3, "best_rank": 1, "best_source": "36kr",
             "samples": ["黄仁勋辞职"]},
            {"label": "智能体", "must_cover": False, "in_plan": False, "is_rest": False,
             "n_titles": 5, "n_sources": 2, "best_rank": 8, "best_source": "csdn",
             "samples": ["x"]},
        ]}
        out = hot_probe.pending("2026-12-01", root=self.root, report=rep)
        self.assertTrue(out["ok"])
        self.assertEqual(out["room"], 4)
        self.assertEqual([m["label"] for m in out["must_cover"]], ["英伟达"])
        self.assertEqual([m["label"] for m in out["to_fill"]], ["英伟达"])

    def test_cluster_already_in_queue_is_not_filled(self):
        self.write_queue("2026-12-01", [{"id": "p1", "title": "黄仁勋辞职那天，英伟达员工收到一封信"}])
        rep = {"ok": True, "clusters": [
            {"label": "英伟达", "must_cover": True, "in_plan": False, "is_rest": False,
             "n_titles": 31, "n_sources": 3, "best_rank": 1, "best_source": "36kr",
             "samples": ["黄仁勋辞职"]}]}
        out = hot_probe.pending("2026-12-01", root=self.root, report=rep)
        self.assertTrue(out["must_cover"][0]["covered_in_queue"])
        self.assertEqual(out["to_fill"], [])


class TestAppend(_Base):
    def test_missing_queue_is_false_not_raise(self):
        out = hot_probe.append([good()], date="2026-12-02", root=self.root, validate=False)
        self.assertFalse(out["ok"])
        self.assertIn("队列不存在", out["reason"])

    def test_only_appends_and_preserves_existing(self):
        before = [{"id": "p1", "pattern": "问句好奇缺口", "title": "旧的", "body": "x" * 100,
                   "score": 60, "passed": True}]
        self.write_queue("2026-12-01", before)
        out = hot_probe.append([good()], date="2026-12-01", root=self.root, validate=False)
        self.assertTrue(out["ok"], out)
        q = self.read_queue("2026-12-01")
        self.assertEqual(q["probes"][0], before[0])          # 旧条目一个字没动
        self.assertEqual(q["probes"][1]["id"], "hp1")
        self.assertEqual(q["probes"][1]["added_by"], "hot")

    def test_rejects_bad_items(self):
        self.write_queue("2026-12-01", [])
        out = hot_probe.append([{"title": "英伟达辞职", "body": "短"}],
                               date="2026-12-01", root=self.root, validate=False)
        self.assertFalse(out["ok"])
        problems = " ".join(out["rejected"][0]["problems"])
        self.assertIn("主语测试", problems)

    def test_quota_is_shared_with_the_0900_batch(self):
        self.write_queue("2026-12-01", [{"id": f"p{i}", "title": f"旧{i}"} for i in range(1, 6)])
        out = hot_probe.append([good(), good(title="英伟达老板换人，员工的周报一个字没改")],
                               date="2026-12-01", root=self.root, validate=False,
                               max_per_day=6)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["n_after"], 6)
        self.assertEqual(len(out["rejected"]), 1)
        self.assertIn("额度", " ".join(out["rejected"][0]["problems"]))

    def test_duplicate_title_rejected(self):
        t = good()["title"]
        self.write_queue("2026-12-01", [{"id": "p1", "title": t, "body": "y" * 100}])
        out = hot_probe.append([good()], date="2026-12-01", root=self.root, validate=False)
        self.assertFalse(out["ok"])
        self.assertIn("重复", " ".join(out["rejected"][0]["problems"]))

    def test_dry_does_not_write(self):
        self.write_queue("2026-12-01", [])
        out = hot_probe.append([good()], date="2026-12-01", root=self.root, validate=False, dry=True)
        self.assertTrue(out["ok"])
        self.assertEqual(self.read_queue("2026-12-01")["probes"], [])

    def test_rollback_when_authoritative_validator_skips_it(self):
        """校验器说「这条发不出去」→ 队列必须回到追加前的原文。"""
        p = self.write_queue("2026-12-01", [{"id": "p1", "title": "旧的"}])
        raw_before = p.read_text(encoding="utf-8")
        self.stub_validator(will_send_indexes=[])            # 承认 0 条
        out = hot_probe.append([good()], date="2026-12-01", root=self.root, validate=True)
        self.assertFalse(out["ok"])
        self.assertTrue(out["rolled_back"])
        self.assertEqual(p.read_text(encoding="utf-8"), raw_before)

    def test_validator_accepts_keeps_the_row(self):
        p = self.write_queue("2026-12-01", [{"id": "p1", "title": "旧的"}])
        self.stub_validator(will_send_indexes=[1, 2])
        out = hot_probe.append([good()], date="2026-12-01", root=self.root, validate=True)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["validated"]["will_send"], [1, 2])
        self.assertEqual(len(self.read_queue("2026-12-01")["probes"]), 2)
        self.assertTrue(p.exists())

    def test_score_filled_from_scorer_when_absent(self):
        self.write_queue("2026-12-01", [])
        out = hot_probe.append([good()], date="2026-12-01", root=self.root, validate=False)
        self.assertTrue(out["ok"])
        self.assertGreaterEqual(out["added"][0]["score"], 0)
        self.assertEqual(self.read_queue("2026-12-01")["probes"][0]["score"],
                         out["added"][0]["score"])


if __name__ == "__main__":
    unittest.main()
