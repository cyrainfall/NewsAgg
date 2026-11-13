# -*- coding: utf-8 -*-
"""事件簇观测镜（ADR-0099）：只观测、不进任何门的回归。

每条用例都对应 2026-11-13 首次实跑时踩到的一个坑：

1. 跨源同题 → 成簇，且够得上「应当覆盖」的测线；
2. 同一标题以不同榜位重复出现 → 不许伪造量级（41 条原始 / 31 条去重那次）；
3. 二字构词片段（发布 / 时代 / 程序 / 智能）不许当簇名；
4. 拉丁字母不许按窗口切（en / de / in / ge 那次伪实体）；
5. 散条桶永不判「应当覆盖」；
6. 赛道门槛：不命中 niche 的簇不判「应当覆盖」；
7. 确定性：同一份池子跑两次，输出一字不差（可复盘的前提）；
8. plan 里提到过 → 不算漏；
9. 候选池缺失 → ok:false，不抛异常。
"""
import json
import unittest

from growth import hot


def mk(title, source="36kr", rank=1, total=50, niche=None,
       first="2026-11-13T08:00:00+08:00"):
    return {"title": title, "source": source, "rank": rank, "rank_total": total,
            "hot": 10, "niche_hits": ["AI"] if niche is None else niche,
            "first_seen": first, "url": f"https://example.invalid/{title}"}


class TestCluster(unittest.TestCase):
    def test_cross_source_cluster_is_must_cover(self):
        items = [mk(f"黄仁勋辞去英伟达CEO第{i}次反转", source=("36kr" if i % 2 else "ithome"),
                    rank=i + 1)
                 for i in range(10)]
        clusters = hot.cluster(items)
        top = clusters[0]
        self.assertEqual(top["n_titles"], 10)
        self.assertEqual(top["n_sources"], 2)
        self.assertEqual(top["best_rank"], 1)
        v = hot.verdicts(top, "")
        self.assertTrue(v["must_cover"])
        self.assertTrue(v["missed"])          # plan 没提 → 漏了
        self.assertFalse(top["is_rest"])

    def test_duplicate_rank_rows_do_not_inflate_titles(self):
        """一个站把同一标题以不同榜位重复：n_items 涨，n_titles 不涨。"""
        items = [mk("即刻生效！黄仁勋辞去英伟达总裁", source="ithome", rank=r)
                 for r in (1, 13, 25, 37)]
        clusters = hot.cluster(items)
        self.assertEqual(len(clusters), 1)     # 只有散条桶
        self.assertEqual(clusters[0]["is_rest"], True)
        self.assertEqual(clusters[0]["n_items"], 4)
        self.assertEqual(clusters[0]["n_titles"], 1)

    def test_two_char_fragment_is_not_a_label(self):
        items = [mk(f"发布了一则通知第{i}号", source=("36kr" if i % 2 else "ithome"),
                    rank=i + 1, niche=[])
                 for i in range(9)]
        clusters = hot.cluster(items)
        labels = [c["label"] for c in clusters]
        self.assertNotIn("发布", labels)
        self.assertTrue(all(len(c["label"]) != 2 or c["label"] in hot.TWO_CHAR_ENTITIES
                            for c in clusters if not c["is_rest"]))

    def test_two_char_entity_whitelist_still_clusters(self):
        items = [mk(f"华为第{i}次调整招聘口径", source=("36kr" if i % 2 else "ithome"),
                    rank=i + 1)
                 for i in range(9)]
        clusters = hot.cluster(items)
        self.assertFalse(clusters[0]["is_rest"])
        self.assertIn("华为", [c["label"] for c in clusters])

    def test_latin_fragments_do_not_become_entities(self):
        """拉丁词不能切成 en / de / in 这种伪实体。"""
        items = [mk(f"第{i}篇讲 agent 的教程", source=("juejin" if i % 2 else "csdn"),
                    rank=i + 1, niche=[])
                 for i in range(9)]
        clusters = hot.cluster(items)
        labels = {c["label"] for c in clusters}
        for frag in ("en", "de", "in", "ge", "le", "nt"):
            self.assertNotIn(frag, labels)

    def test_rest_bucket_never_must_cover(self):
        unrelated = [
            "全国铁路今日调图", "苹果发布新款耳机", "某市暴雨橙色预警", "高校新增三个专业",
            "国产大飞机完成试飞", "咖啡豆价格创新高", "地铁新线年底开通", "博物馆夜场开放",
            "芯片出口数据回暖", "流浪猫领养活动", "马拉松报名启动", "老旧小区加装电梯",
            "快递新规明起实施", "电影票房破十亿", "水稻新品种亩产提升", "图书馆延长开放",
            "新能源汽车下乡", "城中村改造提速", "演唱会门票秒空", "航班因暴雨延误",
        ]
        items = [mk(t, source=f"src{i}", rank=i + 1) for i, t in enumerate(unrelated)]
        clusters = hot.cluster(items)
        rest = [c for c in clusters if c["is_rest"]]
        self.assertEqual(len(rest), 1)
        self.assertFalse(hot.verdicts(rest[0], "")["must_cover"])

    def test_niche_required(self):
        items = [mk(f"某流量明星第{i}次上热搜", source=("36kr" if i % 2 else "ithome"),
                    rank=i + 1, niche=[])
                 for i in range(10)]
        clusters = hot.cluster(items)
        top = clusters[0]
        self.assertEqual(top["n_sources"], 2)
        v = hot.verdicts(top, "")
        self.assertFalse(v["niche_ok"])
        self.assertFalse(v["must_cover"])

    def test_deterministic(self):
        items = [mk(f"英伟达第{i}次调整对华供货", source=("36kr" if i % 3 else "ithome"),
                    rank=i + 1) for i in range(12)]
        a = json.dumps(hot.cluster(items), ensure_ascii=False, sort_keys=True)
        b = json.dumps(hot.cluster(items), ensure_ascii=False, sort_keys=True)
        self.assertEqual(a, b)

    def test_alt_terms_keep_the_specific_entity(self):
        """簇名可能是不太具体的实体（英伟达），alt_terms 里要留下真正的事件（黄仁勋）。"""
        items = [mk(f"黄仁勋辞去英伟达CEO第{i}天", source=("36kr" if i % 2 else "ithome"),
                    rank=i + 1) for i in range(10)]
        top = hot.cluster(items)[0]
        self.assertIn("黄仁勋", [t["term"] for t in top["alt_terms"]])


class TestVerdicts(unittest.TestCase):
    def _cluster(self, **over):
        base = {"label": "英伟达", "n_titles": 31, "n_sources": 3, "niche": ["英伟达"],
                "is_rest": False}
        base.update(over)
        return base

    def test_plan_mention_is_not_missed(self):
        v = hot.verdicts(self._cluster(), hot._norm_title("今日主线：英伟达 CEO 更替"))
        self.assertTrue(v["in_plan"])
        self.assertFalse(v["missed"])

    def test_rule_a_needs_both_titles_and_sources(self):
        self.assertFalse(hot.verdicts(self._cluster(n_titles=12, n_sources=1), "")["rule_a"])
        self.assertTrue(hot.verdicts(self._cluster(n_titles=8, n_sources=2), "")["rule_a"])

    def test_alt_term_counts_as_coverage(self):
        """簇名是「英伟达」而计划里写的是「黄仁勋」——也该算覆盖。"""
        c = self._cluster(label="英伟达", alt_terms=[{"term": "英伟达"}, {"term": "黄仁勋"}])
        v = hot.verdicts(c, hot._norm_title("今天的判断：黄仁勋辞职没人能给基准"))
        self.assertTrue(v["in_plan"])
        self.assertFalse(v["missed"])

    def test_rule_b_three_sources_is_enough(self):
        v = hot.verdicts(self._cluster(n_titles=4, n_sources=3), "别的")
        self.assertTrue(v["rule_b"])
        self.assertTrue(v["must_cover"])


class TestShadow(unittest.TestCase):
    def test_no_pool_days_are_empty_not_error(self):
        rep = hot.shadow(days=3, end="1999-01-01")
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["with_pool"], 0)
        self.assertEqual(rep["total_must_cover"], 0)
        self.assertIsNone(rep["miss_rate"])
        self.assertEqual([r["ok"] for r in rep["rows"]], [False, False, False])


class TestReport(unittest.TestCase):
    def test_missing_pool_returns_ok_false(self):
        rep = hot.report("1999-01-01")
        self.assertFalse(rep["ok"])
        self.assertIn("候选池不存在", rep["reason"])

    def test_render_is_one_line_per_cluster(self):
        rep = {"ok": True, "date": "2026-11-13",
               "pool": {"items": 3, "unique_titles": 2, "sources": ["a", "b"]},
               "clusters": [{"label": "英伟达", "alt_terms": [{"term": "黄仁勋"}],
                             "n_titles": 31, "n_sources": 3, "best_rank": 1,
                             "best_source": "36kr", "top_score": 75, "n_gate_pass": 2,
                             "must_cover": True, "in_plan": False, "missed": True}],
               "must_cover_missed": [{"label": "英伟达"}]}
        text = hot.render(rep)
        self.assertIn("英伟达", text)
        self.assertIn("漏了", text)
        self.assertEqual(len(text.splitlines()), 3)   # 头一行 + 一簇 + 漏掉的


if __name__ == "__main__":
    unittest.main()
