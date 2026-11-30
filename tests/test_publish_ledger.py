"""发布账本的跨环境合并（ADR-0074）。

为什么值得一个测试：账本是**唯一**把平台作品关联回本地成稿的东西
（GLOSSARY「发布账本」条）。它此前不入库，服务器上就没有 → 实测 11 篇
只匹配 9 篇。这个测试钉住的是**合并规则**，因为合并规则一旦写错，
症状是「文章数据在、关联断了」——和没写一样，但更难查。

钉住的几条：
- 归档独有的记录必须保留（另一个环境发的文章不该被本地账本抹掉）。
- 同一 id 取更新的那份（本地标了 `deleted_at` 要能同步到归档）。
- 平手时运行时胜（当前环境刚写的版本是新鲜的）。
- 派生键 `at|slug|mode` 在两台机器上算出来一样。
- 归档写入前必须过凭证扫描，且**跳过**而不是报错（发布已经成功了）。
- `sync_archive` 幂等。

跑法：`python3 -m unittest discover -s tests -v`
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / ".agents" / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

import publish_ledger as pl  # noqa: E402


def _write(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


class MergeRuleTest(unittest.TestCase):
    def test_archive_only_records_are_kept(self) -> None:
        """另一个环境发的文章，本地账本没有它 → 合并后必须还在。"""
        archive = [{"record_id": "a", "at": "2026-10-26T21:00:00+08:00", "gid": "1"}]
        merged = pl.merge([], archive)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["gid"], "1")

    def test_newer_runtime_wins(self) -> None:
        """同一 id 出现两份，取更新的那份。"""
        archive = [{"record_id": "a", "at": "2026-10-26T21:00:00+08:00",
                    "title": "旧的", "updated_at": "2026-10-26T21:00:00+08:00"}]
        runtime = [{"record_id": "a", "at": "2026-10-26T21:00:00+08:00",
                    "title": "新的", "updated_at": "2026-10-27T09:00:00+08:00"}]
        merged = pl.merge(runtime, archive)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "新的")

    def test_tie_goes_to_runtime(self) -> None:
        """平手时运行时胜——当前环境刚写的版本是新鲜的。"""
        archive = [{"record_id": "a", "at": "2026-10-26T21:00:00+08:00", "title": "归档版"}]
        runtime = [{"record_id": "a", "at": "2026-10-26T21:00:00+08:00", "title": "运行时版"}]
        merged = pl.merge(runtime, archive)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "运行时版")

    def test_derived_id_is_stable_across_environments(self) -> None:
        """旧记录没有 record_id，派生键必须在两台机器上一样。"""
        rec = {"at": "2026-10-26T21:00:00+08:00", "slug": "2026-10-26-x", "mode": "publish"}
        self.assertEqual(pl.record_id(rec), pl.record_id(dict(rec)))
        self.assertIn("2026-10-26-x", pl.record_id(rec))

    def test_make_record_id_is_idempotent(self) -> None:
        rec = {"at": "2026-10-26T21:00:00+08:00", "slug": "s", "mode": "publish"}
        first = pl.make_record_id(rec)
        second = pl.make_record_id(rec)
        self.assertEqual(first, second)
        self.assertIn("record_id", rec)

    def test_bad_line_does_not_break_reading(self) -> None:
        """账本是追加写的，进程被杀可能留半行——不该让读者崩。"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "l.jsonl"
            p.write_text('{"a": 1}\n半行\n{"b": 2}\n', encoding="utf-8")
            recs = pl.read_records(p)
            self.assertEqual(len(recs), 2)


class CredentialScanTest(unittest.TestCase):
    def test_credential_key_is_detected(self) -> None:
        self.assertTrue(pl.has_credentials({"sessionid": "abc"}))
        self.assertTrue(pl.has_credentials({"nested": {"ttwid": "x"}}))

    def test_credential_value_pattern_is_detected(self) -> None:
        self.assertTrue(pl.has_credentials({"note": "msToken=abc123"}))
        self.assertTrue(pl.has_credentials({"note": "a_bogus: xyz"}))

    def test_narrative_text_is_not_a_credential(self) -> None:
        """账本里出现过一次误报：叙述文字提到 `page.keyboard.type`。

        这类命中不该让整条记录被跳过——跳过了账本就会说谎，而账本是唯一
        可信记录。所以扫描只对键名与「参数名=值」形态生效。
        """
        rec = {"correction_note": "用 page.keyboard.type 逐字输入标题"}
        self.assertFalse(pl.has_credentials(rec))

    def test_ordinary_record_passes(self) -> None:
        rec = {"at": "2026-10-26T21:00:00+08:00", "slug": "s", "title": "标题",
               "gid": "7700", "verdict": "title_found"}
        self.assertFalse(pl.has_credentials(rec))


class SyncArchiveTest(unittest.TestCase):
    def _repo(self, td: str) -> Path:
        root = Path(td)
        return root

    def test_sync_writes_archive_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = self._repo(td)
            runtime = pl.runtime_path(root)
            _write(runtime, [
                {"record_id": "a", "at": "2026-10-26T21:00:00+08:00", "gid": "1"},
                {"record_id": "b", "at": "2026-10-27T21:00:00+08:00", "gid": "2"},
            ])
            res1 = pl.sync_archive(root)
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["written"], 2)
            first = pl.archive_path(root).read_text(encoding="utf-8")
            res2 = pl.sync_archive(root)
            self.assertEqual(res2["written"], 2)
            self.assertEqual(pl.archive_path(root).read_text(encoding="utf-8"), first)

    def test_archive_survives_runtime_loss(self) -> None:
        """运行时账本被清空（换机、清运行时）时，归档里的事实不该丢。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._repo(td)
            _write(pl.runtime_path(root), [
                {"record_id": "a", "at": "2026-10-26T21:00:00+08:00", "gid": "1"},
            ])
            pl.sync_archive(root)
            pl.runtime_path(root).unlink()
            merged = pl.read_merged(root)
            self.assertEqual(len(merged), 1)
            self.assertEqual(merged[0]["gid"], "1")

    def test_archive_records_carry_explicit_record_id(self) -> None:
        """归档里的每条都写明 `record_id`，不靠派生键过日。

        派生键（`at|slug|mode`）够用，但显式写出来更耐改：将来补录一条
        记录时若 `at` 写错一次，派生键会分裂成两个 id，而显式 id 不会。
        """
        with tempfile.TemporaryDirectory() as td:
            root = self._repo(td)
            _write(pl.runtime_path(root), [
                {"at": "2026-10-26T21:00:00+08:00", "slug": "s1", "mode": "publish"},
            ])
            pl.sync_archive(root)
            recs = pl.read_records(pl.archive_path(root))
            self.assertEqual(len(recs), 1)
            self.assertTrue(recs[0].get("record_id"))
            self.assertEqual(recs[0]["record_id"], pl.record_id(recs[0]))

    def test_credential_record_is_skipped_not_fatal(self) -> None:
        """含凭证的记录被跳过，但同步本身不失败。"""
        with tempfile.TemporaryDirectory() as td:
            root = self._repo(td)
            _write(pl.runtime_path(root), [
                {"record_id": "a", "at": "2026-10-26T21:00:00+08:00", "gid": "1"},
                {"record_id": "b", "at": "2026-10-26T22:00:00+08:00",
                 "sessionid": "leaked"},
            ])
            res = pl.sync_archive(root)
            self.assertTrue(res["ok"])
            self.assertEqual(res["skipped_for_credentials"], 1)
            self.assertEqual(res["written"], 1)
            content = pl.archive_path(root).read_text(encoding="utf-8")
            self.assertNotIn("leaked", content)


class DailyLimitGateTest(unittest.TestCase):
    """「每日 1 篇」这道闸的门源（ADR-0014 / ADR-0059）。

    ## 为什么这个测试必须存在

    这道闸从 ADR-0074 落地起就**一直在空转**：`publish.py` 的
    `repo_root_of()` 上溯了三级而不是两级，于是它去找**仓库父目录**下的
    账本——那里什么都没有，`read_merged()` 恒返回空，`count_published_today()`
    恒返回 `[]`，闸门永远放行。

    它此前没有任何测试覆盖，而闸门「不报错、只是不拦」的失败形态意味着
    症状永远不会显现，直到某天真发了两篇。ADR-0057 的判据在这里正好适用：
    **测试只存在于有东西跑它的时候。**

    钉住两件事：
    1. `repo_root_of()` 必须真的指回仓库根（`<root>/.newsagg/publish-ledger.jsonl`
       的上两级）。
    2. 端到端：写一条今天真发的记录 → 闸门必须看见它。
    """

    def _load_publish(self):
        import importlib.util

        path = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts" / "publish.py"
        spec = importlib.util.spec_from_file_location("_pub_under_test", path)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        return mod

    def test_repo_root_of_points_at_repo_root(self) -> None:
        """账本是 `<root>/.newsagg/publish-ledger.jsonl`，上两级就是根。"""
        pub = self._load_publish()
        fake_root = Path(tempfile.gettempdir()) / "newsagg-repo-x"
        ledger = fake_root / ".newsagg" / "publish-ledger.jsonl"
        self.assertEqual(pub.repo_root_of(ledger), fake_root.resolve())

    def test_gate_counts_todays_publish(self) -> None:
        """今天真发了一篇 → 闸门必须数到 1（这正是空转时做不到的）。"""
        pub = self._load_publish()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ledger = root / ".newsagg" / "publish-ledger.jsonl"
            _write(ledger, [
                {"at": "2026-10-28T00:44:59+08:00", "slug": "a", "mode": "publish",
                 "verdict": "title_found"},
            ])
            done = pub.count_published_today(ledger, "2026-10-28")
            self.assertEqual(len(done), 1, "当天已发的必须被数到")
            self.assertEqual(done[0]["slug"], "a")

    def test_gate_ignores_preview_drafts_and_accidents(self) -> None:
        """dry-run 的草稿不消耗额度；误发也不占额度（ADR-0059 的两条例外）。"""
        pub = self._load_publish()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ledger = root / ".newsagg" / "publish-ledger.jsonl"
            _write(ledger, [
                {"at": "2026-10-28T10:00:00+08:00", "slug": "draft", "mode": "dry-run",
                 "verdict": "draft_saved"},
                {"at": "2026-10-28T11:00:00+08:00", "slug": "acc", "mode": "publish",
                 "verdict": "title_found", "accidental": True},
                {"at": "2026-10-27T21:00:00+08:00", "slug": "yesterday", "mode": "publish",
                 "verdict": "title_found"},
            ])
            self.assertEqual(pub.count_published_today(ledger, "2026-10-28"), [])
            self.assertEqual(len(pub.count_published_today(ledger, "2026-10-27")), 1)

    def test_gate_ignores_weitoutiao_probes(self) -> None:
        """微头条（探针）不吃长文的那 1 篇额度（2026-11-09 线上事故）。

        症状：21:00「探针→长文」同一次运行里，先发出去的 6 条探针让长文被
        「今天已发过长文」挡掉 —— 探针发得越多，长文越发不出去，与编排顺序相反。
        探针有自己的 `count_probes_today`（≤6 条），两本账不能混。
        """
        pub = self._load_publish()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ledger = root / ".newsagg" / "publish-ledger.jsonl"
            _write(ledger, [
                {"at": "2026-11-09T21:00:00+08:00", "kind": "weitoutiao",
                 "slug": "probe-2026-11-09-1", "mode": "publish",
                 "verdict": "title_found"},
                {"at": "2026-11-09T21:01:00+08:00",
                 "slug": "probe-2026-11-09-2", "mode": "publish",
                 "verdict": "title_found"},
                {"at": "2026-11-09T21:05:00+08:00", "kind": "article",
                 "slug": "2026-11-09-article", "mode": "publish",
                 "verdict": "title_found"},
            ])
            done = pub.count_published_today(ledger, "2026-11-09")
            self.assertEqual([r["slug"] for r in done], ["2026-11-09-article"],
                             "只有长文占长文额度，探针两条都不算")


class PublishBodyFileTest(unittest.TestCase):
    """交给平台的正文不能带标题行（2026-10-30 实测：手机上标题显示了两遍）。

    根因不是排版，是**同一个语义有两个输入源**：`read_publish_snapshot()` 早就把
    标题与正文分开了（api 写路径一直传 strip 后的 `body`），浏览器写路径却重新读了
    `outputs/<slug>.md` 原文件。而浏览器恰好是生产路径（ADR-0073/0080），于是每一篇
    的正文第一行都是 `# 标题`，平台又把标题渲染在标题栏——读者看到两遍。

    连带后果值得单独记：`prose_tags` 也是按 strip 后的 `body` 算的，所以「标签算的
    那份正文」与「平台收到的那份正文」不是同一份。修法是让两条写路径共用同一份。
    """

    def _load_publish(self):
        import importlib.util

        path = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts" / "publish.py"
        spec = importlib.util.spec_from_file_location("_pub_body_under_test", path)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        return mod

    def test_body_file_drops_title_line(self) -> None:
        pub = self._load_publish()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = root / "outputs"
            out.mkdir(parents=True)
            (out / "2026-10-30-x.md").write_text(
                "# 一个标题\n\n第一段。\n\n第二段。\n", encoding="utf-8")

            title, body = pub.read_publish_snapshot(out, "2026-10-30-x")
            self.assertEqual(title, "一个标题")
            self.assertFalse(body.lstrip().startswith("# "), "正文不该再带标题行")

            p = pub.write_body_file(root, "2026-10-30-x", body)
            self.assertTrue(p.exists())
            self.assertEqual(p.read_text(encoding="utf-8"), body,
                             "正文必须逐字节交出去，不能顺手删改别的")
            self.assertNotIn("一个标题", p.read_text(encoding="utf-8"), "标题不该出现在正文里")
            self.assertIn(".newsagg", str(p), "临时正文放 .newsagg/tmp（gitignore，事后可核对）")

    def test_browser_publish_uses_stripped_body(self) -> None:
        """源码级断言：浏览器路径必须交 strip 后的正文，而不是原文件。

        这一条钉的是「线有没有接上」——2026-10-30 之前这里写的是
        `--content-file outputs/<slug>.md`，功能测试全绿，只有人在手机上才看得见。
        """
        src = (ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts"
               / "publish.py").read_text(encoding="utf-8")
        # 用 assertTrue 而不是 assertIn：assertIn 失败时会把整个源文件打出来，
        # 报告里只剩下几千行源码，真正的那一句反而找不到。
        self.assertTrue("str(write_body_file(root, args.slug, body))" in src,
                        "浏览器路径没有交 strip 后的正文（write_body_file）")
        self.assertFalse('"--content-file", str(root / "outputs" / f"{args.slug}.md")' in src,
                         "又改回传原文件了：正文会带上标题行，平台上标题显示两遍")


class PublishMetaBlockTest(unittest.TestCase):
    """文末「## 元信息」是工作台，不是正文（2026-11-30 事故）。

    写作约定要求把挂卡 / 事件锚 / 演算口径写进成稿文末，好让循环 C 能归因。
    发布侧此前只剥 H1，于是那一整段（576 字，含内部词「挂卡」）被原样发到了平台上。

    这一类事故的形状值得记住：**功能全绿、报告全绿、只有读者看得见**。和 10-30 的
    标题发两遍同型——缺的不是某条规则，是「正文到哪结束」这件事从来没被定义过。
    """

    def _load_publish(self):
        import importlib.util

        path = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts" / "publish.py"
        spec = importlib.util.spec_from_file_location("_pub_meta_under_test", path)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        return mod

    def test_meta_block_is_cut_from_body(self) -> None:
        pub = self._load_publish()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "outputs"
            out.mkdir(parents=True)
            (out / "2026-11-30-x.md").write_text(
                "# 一个标题\n\n第一段判断。\n\n第二段正文。\n\n"
                "## 元信息\n\n- 挂卡：`some-card.md`\n- 事件锚：某媒体 — https://example.com\n",
                encoding="utf-8")

            title, body = pub.read_publish_snapshot(out, "2026-11-30-x")
            self.assertEqual(title, "一个标题")
            self.assertIn("第二段正文", body)
            self.assertNotIn("元信息", body, "元信息标题被发到平台了")
            self.assertNotIn("挂卡", body, "内部词「挂卡」被发到平台了")
            self.assertNotIn("example.com", body, "出处链接不该进读者正文")

    def test_other_meta_headings_are_cut_too(self) -> None:
        pub = self._load_publish()
        for heading in ("## 改写说明", "## 对照表", "## 附录", "## 注释"):
            body = f"正文一句。\n\n{heading}\n\n不该发出去的内容。\n"
            self.assertNotIn("不该发出去", pub.strip_meta_block(body),
                             f"{heading} 没有被剥掉")

    def test_body_without_meta_block_is_untouched(self) -> None:
        pub = self._load_publish()
        body = "第一段。\n\n## 小标题\n\n第二段。\n"
        self.assertEqual(pub.strip_meta_block(body), body,
                         "没有元信息块时不该改动正文")

    def test_live_20261130_article_body_is_clean(self) -> None:
        """拿事故当天的真实成稿回归：正文里不许留元信息块。"""
        pub = self._load_publish()
        md = ROOT / "outputs" / "2026-11-30-cheaper-model-bigger-bill.md"
        if not md.exists():
            self.skipTest("事故当天成稿不在仓库里")
        _, body = pub.read_publish_snapshot(md.parent, md.stem)
        self.assertNotIn("元信息", body)
        self.assertNotIn("挂卡", body)
        self.assertNotIn("标题问句已用数字还上", body)
        self.assertIn("账单降不降", body, "正文本身不该被误删")


if __name__ == "__main__":
    unittest.main()
