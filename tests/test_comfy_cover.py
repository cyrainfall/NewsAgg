"""封面底图本地生图（ADR-0095）。

为什么值得测试：这条链路是无人值守的，失败必须**降级而不是阻断发布**，
而最容易静默出错的两处是：
- 提示词选错了来源（拿标题当画面描述，图与文章无关）；
- 负向条件覆盖正向提示词（Z-Image 的负向是 ConditioningZeroOut，往上游
  继续钻会摸到正向编码器——第一版真踩了，出一张按负面词画的图）。

这里不联网、不跑模型：只钉「请求长什么样」与「缓存/降级怎么判」。
真实出图由 run_all.sh 在每天第 3 段验证。

跑法：`python3 -m unittest discover`（仓库根）
"""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import tempfile
from unittest import mock
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CC = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts" / "comfy_cover.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cc = _load("newsagg_comfy_cover", CC)


class TestPrompt(unittest.TestCase):
    def test_explicit_image_prompt_wins(self):
        prompt, src = cc.build_prompt(
            {"image_prompt": "堆叠的内存条", "photo_query": "ram sticks",
             "kicker": "K", "payoff": "P"}, "标题")
        self.assertEqual(src, "image_prompt")
        self.assertIn("堆叠的内存条", prompt)
        self.assertNotIn("ram sticks", prompt)
        self.assertIn("no text", prompt.lower())

    def test_photo_query_is_respected(self):
        """旧 spec 只写了 photo_query，仍应被当作显式判断，而不是被论据覆盖。"""
        prompt, src = cc.build_prompt({"photo_query": "data center"}, "标题")
        self.assertEqual(src, "photo_query")
        self.assertIn("data center", prompt)

    def test_cover_argument_fallback(self):
        prompt, src = cc.build_prompt(
            {"kicker": "Gartner 预测", "payoff": "只肯多付 17%"}, "标题")
        self.assertEqual(src, "cover_argument")
        self.assertIn("Gartner 预测", prompt)
        self.assertIn("只肯多付 17%", prompt)
        self.assertNotIn("标题", prompt)

    def test_title_is_last_resort(self):
        prompt, src = cc.build_prompt({}, "AI 股在跌，内存条在涨")
        self.assertEqual(src, "title")
        self.assertIn("AI 股在跌", prompt)

    def test_prompt_is_capped(self):
        prompt, _ = cc.build_prompt({"image_prompt": "猫" * 400}, "标题")
        # 上限只约束主题部分；场景/无文字后缀固定存在
        self.assertLessEqual(len(prompt),
                             cc.MAX_PROMPT_CHARS + len(cc.SCENE_SUFFIX) + 10)

    def test_existing_no_text_is_not_doubled(self):
        prompt, _ = cc.build_prompt({"image_prompt": "一只猫，无文字"}, "标题")
        self.assertEqual(prompt.count("无文字"), 1)


class TestSeed(unittest.TestCase):
    def test_deterministic(self):
        a = cc.seed_for("2026-11-08", "slug", "prompt", {})
        b = cc.seed_for("2026-11-08", "slug", "prompt", {})
        self.assertEqual(a, b)
        self.assertGreaterEqual(a, 0)

    def test_changes_with_day(self):
        a = cc.seed_for("2026-11-08", "slug", "prompt", {})
        b = cc.seed_for("2026-11-09", "slug", "prompt", {})
        self.assertNotEqual(a, b)

    def test_spec_can_pin(self):
        self.assertEqual(cc.seed_for("2026-11-08", "slug", "p", {"image_seed": 7}), 7)


class TestPatchWorkflow(unittest.TestCase):
    def _api(self, name: str):
        return json.loads((cc.ASSETS / name).read_text(encoding="utf-8"))

    def test_zimage_negative_does_not_clobber_positive(self):
        """Z-Image 负向是 ConditioningZeroOut（无文本节点）。往上游钻会摸到
        正向编码器，第一版就这样把 prompt 覆盖成 negative。"""
        api = self._api("zimage-cover.api.json")
        info = cc.patch_workflow(api, "为一篇讲内存涨价的文章配图", "bad", 42,
                                 1024, 576, "prefix")
        self.assertEqual(api["3"]["inputs"]["text"], "为一篇讲内存涨价的文章配图")
        self.assertEqual(api["4"]["class_type"], "ConditioningZeroOut")
        self.assertEqual(api["7"]["inputs"]["seed"], 42)
        self.assertEqual((api["5"]["inputs"]["width"], api["5"]["inputs"]["height"]),
                         (1024, 576))
        self.assertEqual(api["10"]["inputs"]["filename_prefix"], "prefix")
        self.assertIn("z-image", info["model"])

    def test_sdxl_sets_both_text_nodes(self):
        api = self._api("sdxl-cover.api.json")
        cc.patch_workflow(api, "positive text", "negative text", 1, 1024, 576, "p")
        self.assertEqual(api["2"]["inputs"]["text"], "positive text")
        self.assertEqual(api["3"]["inputs"]["text"], "negative text")
        self.assertEqual(api["4"]["class_type"], "EmptyLatentImage")

    def test_env_overrides_model_names(self):
        api = self._api("zimage-cover.api.json")
        cc.apply_env_models(api, {"NEWSAGG_COVER_UNET": "other.gguf",
                                  "NEWSAGG_COVER_VAE": "other_vae.safetensors",
                                  "NEWSAGG_COVER_CLIP": "other_clip.safetensors"})
        self.assertEqual(api["1"]["inputs"]["unet_name"], "other.gguf")
        self.assertEqual(api["8"]["inputs"]["vae_name"], "other_vae.safetensors")
        self.assertEqual(api["2"]["inputs"]["clip_name"], "other_clip.safetensors")


class TestReuse(unittest.TestCase):
    def test_matching_meta_short_circuits_without_network(self):
        """重跑同一天时，提示词没变就不该再占 3 分钟 GPU，也不该碰网络。"""
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bg.png"
            out.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
            meta = out.with_suffix(".png.meta.json")
            meta.write_text(json.dumps({"prompt": "P", "seed": 7, "model": "m",
                                        "sha256": "x"}), encoding="utf-8")
            r = cc.generate("P", out, seed=7, reuse=True,
                            server="http://127.0.0.1:1", workflow=Path("nope"))
            self.assertTrue(r["ok"])
            self.assertTrue(r["cached"])
            self.assertEqual(r["seed"], 7)

    def test_changed_prompt_does_not_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bg.png"
            out.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
            out.with_suffix(".png.meta.json").write_text(
                json.dumps({"prompt": "OLD", "seed": 7}), encoding="utf-8")
            # 钉死直连且关掉回退：既不发真请求，也保证两条路都失败后抛错。
            env = {"NEWSAGG_IMAGE_TRANSPORT": "comfy",
                   "NEWSAGG_IMAGE_FALLBACK": "off"}
            # 2026-11-12：这条测试原来只靠「127.0.0.1:1 连不上」来制造失败，
            # 于是它的结论取决于环境。跑单条能过、跑整个文件偶发挂过一次
            # （那次 is_up 的行为与平时不同，49 秒后返回了正常结果）。
            # 现在把两条生成路径都显式打桩：被测的是「缓存有没有短路」，
            # 不是「网络能不能连上」。
            with mock.patch.dict(os.environ, env), \
                 mock.patch.object(cc, "_generate_mcp",
                                   side_effect=RuntimeError("disabled")), \
                 mock.patch.object(cc, "_generate_comfy",
                                   side_effect=RuntimeError("no server")) as comfy:
                with self.assertRaises(RuntimeError):
                    cc.generate("NEW", out, seed=7, reuse=True,
                                server="http://127.0.0.1:1", workflow=Path("nope"))
            self.assertTrue(comfy.called, "缓存未命中时必须真的去生成，不能静默复用旧图")

    def test_cached_is_a_pure_prompt_and_seed_check(self):
        """缓存判据单独钉住：提示词或 seed 任一不同都不算命中。"""
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bg.png"
            out.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
            out.with_suffix(".png.meta.json").write_text(
                json.dumps({"prompt": "OLD", "seed": 7}), encoding="utf-8")
            self.assertEqual(cc._cached(out, "NEW", 7, None), {},
                             "换了提示词不能命中缓存")
            self.assertEqual(cc._cached(out, "OLD", 8, None), {},
                             "换了 seed 不能命中缓存")
            hit = cc._cached(out, "OLD", 7, None)
            self.assertTrue(hit.get("cached"))
            self.assertEqual(hit.get("seed"), 7)

class TestAssets(unittest.TestCase):
    def test_workflows_exist_and_are_api_format(self):
        for name in ("zimage-cover.api.json", "sdxl-cover.api.json"):
            p = cc.ASSETS / name
            self.assertTrue(p.exists(), name)
            api = json.loads(p.read_text(encoding="utf-8"))
            self.assertTrue(any("Sampler" in n["class_type"] for n in api.values()))
            self.assertTrue(any(n["class_type"] == "SaveImage" for n in api.values()))


class TestMcpProtocol(unittest.TestCase):
    def test_sse_messages_include_progress_and_result(self):
        body = (
            "event: message\n"
            'data: {"jsonrpc":"2.0","method":"notifications/progress",'
            '"params":{"progress":1}}\n\n'
            "event: message\n"
            'data: {"jsonrpc":"2.0","id":2,"result":{"content":[]}}\n\n'
        )
        msgs = cc._rpc_messages(body)
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[0]["method"], "notifications/progress")
        self.assertEqual(msgs[1]["id"], 2)

    def test_plain_json_response(self):
        msgs = cc._rpc_messages('{"jsonrpc":"2.0","id":1,"result":{}}')
        self.assertEqual(msgs[0]["id"], 1)

    def test_extract_text_summary_and_image(self):
        blob = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        result = {"content": [
            {"type": "text", "text": json.dumps({"seed": 7, "prompt_id": "p"})},
            {"type": "image", "mimeType": "image/png",
             "data": base64.b64encode(blob).decode("ascii")},
        ]}
        summary, out = cc._mcp_extract(result)
        self.assertEqual(summary["seed"], 7)
        self.assertEqual(out, blob)

    def test_extract_without_image_raises(self):
        with self.assertRaises(RuntimeError):
            cc._mcp_extract({"content": [{"type": "text", "text": "{}"}]})

    def test_url_candidates_are_deduped_and_include_loopback(self):
        urls = cc.mcp_urls()
        self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(any("127.0.0.1:8189" in u for u in urls))
        self.assertTrue(any("100.64.0.8:8189" in u for u in urls))


class TestTransportFallback(unittest.TestCase):
    def _out(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return Path(td.name) / "bg.png"

    def test_mcp_failure_falls_back_to_comfy(self):
        env = {"NEWSAGG_IMAGE_TRANSPORT": "mcp", "NEWSAGG_IMAGE_FALLBACK": "on"}
        sentinel = {"ok": True, "transport": "comfy"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(cc, "_generate_mcp", side_effect=RuntimeError("down")), \
             mock.patch.object(cc, "_generate_comfy", return_value=sentinel) as comfy:
            r = cc.generate("P", self._out(), seed=1)
        self.assertEqual(r, sentinel)
        self.assertTrue(comfy.called)

    def test_mcp_failure_without_fallback_raises(self):
        env = {"NEWSAGG_IMAGE_TRANSPORT": "mcp", "NEWSAGG_IMAGE_FALLBACK": "off"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(cc, "_generate_mcp", side_effect=RuntimeError("down")), \
             mock.patch.object(cc, "_generate_comfy") as comfy:
            with self.assertRaises(RuntimeError):
                cc.generate("P", self._out(), seed=1)
        self.assertFalse(comfy.called)

    def test_comfy_only_transport_skips_mcp(self):
        env = {"NEWSAGG_IMAGE_TRANSPORT": "comfy"}
        sentinel = {"ok": True, "transport": "comfy"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(cc, "_generate_mcp") as mcp, \
             mock.patch.object(cc, "_generate_comfy", return_value=sentinel):
            r = cc.generate("P", self._out(), seed=1)
        self.assertEqual(r, sentinel)
        self.assertFalse(mcp.called)

    def test_mcp_success_does_not_touch_comfy(self):
        env = {"NEWSAGG_IMAGE_TRANSPORT": "mcp"}
        sentinel = {"ok": True, "transport": "mcp"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(cc, "_generate_mcp", return_value=sentinel), \
             mock.patch.object(cc, "_generate_comfy") as comfy:
            r = cc.generate("P", self._out(), seed=1)
        self.assertEqual(r, sentinel)
        self.assertFalse(comfy.called)


if __name__ == "__main__":
    unittest.main()
