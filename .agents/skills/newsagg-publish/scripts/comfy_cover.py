#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 ypicture 的 MCP 生图服务（或直连 ComfyUI）生成封面配图（ADR-0095/0096）。

为什么需要它：封面的**文字层**必须由确定性排版负责（ADR-0044：字号测量、
3:2 安全区、缩略图可读性、对比度自检），扩散模型做不了这件事；但**底图**
恰好是它擅长的。所以分工是：

    MCP generate_image / ComfyUI  ──▶ 1024×576 底图
                                        └─ make_cover.py 裁成上半幅 + 下半幅排字自检

生成失败**不是错误**：编排器会按 ADR-0013 的兜底链继续（CC0 照片 → 纯模板），
这条链路的价值是「让封面有图」，不是「让发布依赖生图服务」。

## 走哪条路

默认优先 **MCP**（`NEWSAGG_MCP_URL`，默认 `http://100.64.0.8:8189/mcp`）：
它把工作流、排队、进度、图片回传都收敛成一个 `generate_image` 工具，别的 agent
也能用同一入口。MCP 不可用时自动回退**直连 ComfyUI**（`NEWSAGG_COMFY_URL`），
再失败才轮到 CC0 照片 / 纯模板。两段的产物、缓存、账本字段完全一致。

## 提示词从哪来

优先级：spec 的 `image_prompt` > spec 的 `photo_query` > 封面论据（kicker +
payoff/statement/line1+line2）> 标题。前两个是写作阶段的显式判断；后两个是
兜底——它们只能保证「和这篇文章有关」，保证不了「这张图画对了」。

## 可复现性

seed 由 `date|slug|prompt` 的 sha256 决定（同一天同一篇重跑出同一张图），
也可以在 spec 里写 `image_seed` 钉死。输出旁的 `.meta.json` 记录提示词哈希，
重跑时提示词没变就**直接复用已有图**，不再占 3 分钟 GPU（`--force` 可强制重出）。

## 环境变量

    NEWSAGG_MCP_URL         默认 http://100.64.0.8:8189/mcp（自动再试 localhost）
    NEWSAGG_IMAGE_TRANSPORT mcp（默认）| comfy（只直连）
    NEWSAGG_IMAGE_FALLBACK  mcp 失败后是否再试直连 ComfyUI（默认 on）
    NEWSAGG_COMFY_URL       直连地址，默认 http://127.0.0.1:8188
    NEWSAGG_COVER_MODEL     zimage（默认，中文理解强）| sdxl（快）
    NEWSAGG_COMFY_WORKFLOW  直连时的 API 格式工作流（MCP 模式忽略）
    NEWSAGG_COVER_TIMEOUT   等待出图的秒数，默认 900
    NEWSAGG_COVER_UNET / CLIP / VAE / CKPT
                            直连时覆盖工作流里的模型文件名

只依赖标准库：放 CI 里也能 import 与 --dry-run，不需要装 requests/Pillow。
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Windows 上 stdout 被重定向时默认用 locale（cp936），而调用方按 UTF-8 读 JSON。
# 中文提示词会让这个差异直接变成 UnicodeDecodeError——钉死成 UTF-8。
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

DEFAULT_SERVER = "http://127.0.0.1:8188"
DEFAULT_MCP_URL = os.environ.get("NEWSAGG_MCP_URL", "http://100.64.0.8:8189/mcp")
# 同一台机器的三个可达名字：配置值、tailnet IP、回环。配置写成域名/IP 都能用，
# 换机器/换网时不必改代码——逐个试，连上就用。
MCP_URL_CANDIDATES = (
    DEFAULT_MCP_URL,
    "http://100.64.0.8:8189/mcp",
    "http://127.0.0.1:8189/mcp",
    "http://cyx240:8189/mcp",
)
MCP_PROTOCOL = "2025-11-25"
# MCP 只接受 ypicture/workflows/ 下的文件名；直连模式用的是本地 assets。
MCP_WORKFLOWS = {"zimage": "zimage-gguf.json", "sdxl": "sdxl-basic.json"}
MCP_MODEL_LABELS = {
    "zimage-gguf.json": "Z-Image-Turbo（MCP）",
    "sdxl-basic.json": "SDXL（MCP）",
}
DEFAULT_TIMEOUT = 900
ASSETS = Path(__file__).resolve().parent.parent / "assets"
DEFAULT_SIZE = (1024, 576)  # 16:9；make_cover 会从中间裁出 1200x337 的照片带
MAX_PROMPT_CHARS = 240
# 场景提示词后缀。Z-Image 的中文文字渲染能力很强，把「标题/论点/主题：X」直接
# 塞进正向词会被它当成**海报上的字**画出来（实测：一张 1024×576 的图上直接写出
# 标题）。所以只接受「画面里有什么」的描述，并用英文 no-text 约束压住排版倾向。
SCENE_SUFFIX = (
    "，真实场景，电影感光影，浅景深，构图干净，主体居中；"
    "no text, no letters, no words, no typography, no poster, no logo, no watermark"
)
# 没有 image_prompt 时是否允许拿标题/论据当提示词。默认关闭：那种提示词会被
# 渲染成文字海报，而「没有图」比「一张写着标题的图」更不伤害信息流点击。
PROMPT_FALLBACK_ENV = "NEWSAGG_IMAGE_PROMPT_FALLBACK"
NEGATIVE = "text, watermark, signature, letters, logo, blurry, low quality, jpeg artifacts"


def eprint(*a) -> None:
    print(*a, file=sys.stderr)


def now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ── HTTP（只读 GET / POST JSON；错误必须把 body 透出来）────────────────


def _req(url: str, payload=None, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url)
    if payload is not None:
        req.data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req.add_header("Content-Type", "application/json; charset=utf-8")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise RuntimeError("ComfyUI HTTP %s %s\n%s" % (e.code, url, body)) from None


def is_up(server: str = DEFAULT_SERVER, timeout: int = 3) -> bool:
    try:
        _req(server.rstrip("/") + "/system_stats", timeout=timeout)
        return True
    except Exception:
        return False


def free_models(server: str = DEFAULT_SERVER) -> None:
    """生成完把模型从显存/内存里卸掉。

    为什么必须做：本机只有 48GB 内存，Z-Image 的 7.5GB 文本编码器会 offload
    到内存；紧接着 run_all 要起 Chrome 发布（ADR-0023 要求可用内存 ≥ 800MB）。
    不卸载的话，一次封面生成就能把发布那一步逼到 swap 上。
    """
    try:
        _req(server.rstrip("/") + "/free",
             {"unload_models": True, "free_memory": True}, timeout=15)
    except Exception as e:  # 尽力而为：卸载失败不该让封面失败
        eprint("注意：释放 ComfyUI 模型失败（%s）" % e)


# ── 提示词与种子 ─────────────────────────────────────────────────────


def _clean(s: str) -> str:
    return " ".join(str(s or "").split()).strip(" 。，,.;；")


def build_prompt(spec: dict, title: str) -> tuple[str, str]:
    """返回 (prompt, 来源)。来源写进报告，便于回答「这张图是怎么来的」。"""
    spec = spec or {}
    explicit = _clean(spec.get("image_prompt") or "")
    if explicit:
        subject, source = explicit, "image_prompt"
    else:
        query = _clean(spec.get("photo_query") or "")
        if query:
            subject, source = query, "photo_query"
        else:
            body = _clean(
                spec.get("payoff")
                or spec.get("statement")
                or " ".join(
                    x for x in (_clean(spec.get("line1") or ""),
                                _clean(spec.get("line2") or "")) if x
                )
            )
            kicker = _clean(spec.get("kicker") or "")
            subject = "，".join(x for x in (kicker, body) if x)
            source = "cover_argument" if subject else "title"
            if not subject:
                subject = _clean(title) or "AI 与开发者工具"

    if len(subject) > MAX_PROMPT_CHARS:
        subject = subject[:MAX_PROMPT_CHARS].rstrip("，, ")
    prompt = subject
    # 显式提示词可能已经写了 no text；不重复追加，但构图/画质后缀仍保留
    if "无文字" not in prompt and "no text" not in prompt.lower():
        prompt += SCENE_SUFFIX
    return prompt, source


def seed_for(date: str, slug: str, prompt: str, spec: dict) -> int:
    explicit = (spec or {}).get("image_seed")
    if isinstance(explicit, int):
        return explicit
    raw = "%s|%s|%s" % (date, slug, prompt)
    return int(hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8], 16) % (2 ** 31 - 1)


# ── 工作流补丁 ───────────────────────────────────────────────────────


def _upstream(api: dict, link, depth: int = 0):
    """沿一条连线往上游找到文本编码节点，返回其 id 或 None。

    ⚠️ 遇到 `Conditioning*`（如 `ConditioningZeroOut`）必须**停住**，不能继续往
    上游钻。Z-Image 的负向条件是 `ConditioningZeroOut(positive 编码器)`，继续钻
    会摸到正向编码器，于是负向提示词把正向提示词覆盖掉——实测第一版就是这样，
    出一张完全按负面词画的图。判据是「是不是文本编码器」，不是「能不能走到」。
    """
    if not (isinstance(link, list) and len(link) == 2) or depth > 8:
        return None
    nid = str(link[0])
    node = api.get(nid)
    if not node:
        return None
    if "TextEncode" in node["class_type"]:
        return nid
    if node["class_type"].startswith("Conditioning"):
        return None
    for v in node["inputs"].values():
        found = _upstream(api, v, depth + 1)
        if found:
            return found
    return None


def _set_all(api: dict, class_type: str, field: str, value) -> int:
    n = 0
    for node in api.values():
        if node["class_type"] == class_type and field in node["inputs"]:
            node["inputs"][field] = value
            n += 1
    return n


def apply_env_models(api: dict, env=None) -> None:
    """换机器时只改环境变量，不改仓库里的工作流 JSON。"""
    env = os.environ if env is None else env
    mapping = [
        ("NEWSAGG_COVER_UNET", "UnetLoaderGGUF", "unet_name"),
        ("NEWSAGG_COVER_CKPT", "CheckpointLoaderSimple", "ckpt_name"),
        ("NEWSAGG_COVER_CLIP", "CLIPLoader", "clip_name"),
        ("NEWSAGG_COVER_VAE", "VAELoader", "vae_name"),
    ]
    for key, cls, field in mapping:
        val = (env.get(key) or "").strip()
        if val:
            _set_all(api, cls, field, val)


def patch_workflow(api: dict, prompt: str, negative: str, seed: int,
                   width: int, height: int, prefix: str,
                   steps=None, cfg=None) -> dict:
    """把提示词 / 种子 / 尺寸写进 API 工作流，返回实际用到的信息。

    只改**接到采样器上的**编码节点（`positive` / `negative` 连线），
    不按 class_type 一锅端——多编码器工作流里那样做会把正向词写进负向词。
    """
    samplers = [nid for nid, n in api.items() if "Sampler" in n["class_type"]]
    if not samplers:
        raise RuntimeError("工作流里没有采样器节点")
    for nid in samplers:
        inputs = api[nid]["inputs"]
        pos = _upstream(api, inputs.get("positive"))
        if pos:
            api[pos]["inputs"]["text"] = prompt
        neg = _upstream(api, inputs.get("negative"))
        if neg and neg != pos:
            api[neg]["inputs"]["text"] = negative
        for field in ("seed", "noise_seed"):
            if field in inputs:
                inputs[field] = seed
        if steps:
            if "steps" in inputs:
                inputs["steps"] = int(steps)
        if cfg is not None:
            if "cfg" in inputs:
                inputs["cfg"] = float(cfg)

    for node in api.values():
        if node["class_type"] in ("EmptyLatentImage", "EmptySD3LatentImage"):
            node["inputs"]["width"] = int(width)
            node["inputs"]["height"] = int(height)
        if node["class_type"] == "SaveImage" and prefix:
            node["inputs"]["filename_prefix"] = prefix

    model = ""
    for node in api.values():
        ins = node["inputs"]
        if node["class_type"] == "UnetLoaderGGUF":
            model = ins.get("unet_name") or model
        elif node["class_type"] == "CheckpointLoaderSimple":
            model = ins.get("ckpt_name") or model
    return {"model": model, "samplers": samplers}


def workflow_for(kind: str, explicit: str = "") -> Path:
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else Path.cwd() / p
    name = "sdxl-cover.api.json" if kind == "sdxl" else "zimage-cover.api.json"
    return ASSETS / name


# ── MCP 客户端（Streamable HTTP，只用标准库）──────────────────────────
#
# 协议要点（2025-11-25）：
#   1. POST initialize，响应头带 Mcp-Session-Id；
#   2. POST notifications/initialized（202，无 body）；
#   3. POST tools/call，服务端可能先推若干条 progress 通知，最后才是带 id 的响应。
# 响应可以是 application/json，也可以是 text/event-stream——两种都解析。
# 所有请求都要带 Accept: application/json, text/event-stream。


class McpConnectError(RuntimeError):
    """连不上 MCP 服务（DNS/拒绝/超时），与「服务端报错」区分开。"""


def mcp_urls() -> list:
    """按优先级去重：运行时配置 → tailnet IP → 回环 → MagicDNS。"""
    seen, out = set(), []
    # 运行时读一次：CLI 的 --mcp-url 与测试里的 env 覆盖都靠它生效。
    cands = (os.environ.get("NEWSAGG_MCP_URL") or DEFAULT_MCP_URL,) + MCP_URL_CANDIDATES
    for u in cands:
        u = (u or "").strip()
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def _rpc_messages(body: str) -> list:
    """从 JSON 或 SSE 里取出 JSON-RPC 消息。"""
    body = (body or "").strip()
    if not body:
        return []
    if body[:1] in ("{", "["):
        try:
            obj = json.loads(body)
            return obj if isinstance(obj, list) else [obj]
        except Exception:
            return []
    msgs, data = [], []
    for line in body.splitlines():
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line.strip() and data:
            raw = "\n".join(data)
            data = []
            try:
                msgs.append(json.loads(raw))
            except Exception:
                pass
    if data:
        try:
            msgs.append(json.loads("\n".join(data)))
        except Exception:
            pass
    return msgs


def _mcp_post(url: str, payload: dict, timeout: int, session: str = ""):
    req = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    if session:
        req.add_header("Mcp-Session-Id", session)
        req.add_header("MCP-Protocol-Version", MCP_PROTOCOL)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, headers, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise RuntimeError("MCP HTTP %s %s\n%s" % (e.code, url, body)) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise McpConnectError("%s（%s）" % (url, e)) from None


def _mcp_handshake(url: str, timeout: int = 20) -> str:
    status, headers, body = _mcp_post(url, {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": MCP_PROTOCOL, "capabilities": {},
                   "clientInfo": {"name": "newsagg-cover", "version": "1"}},
    }, timeout=timeout)
    msg = next((m for m in _rpc_messages(body) if m.get("id") == 1), None)
    if msg is None:
        raise RuntimeError("MCP initialize 没有返回结果（HTTP %s）" % status)
    if "error" in msg:
        raise RuntimeError("MCP initialize 失败：%s" % json.dumps(msg["error"], ensure_ascii=False))
    session = headers.get("mcp-session-id", "")
    if session:
        _mcp_post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                  timeout=10, session=session)
    return session


def _mcp_tool(url: str, session: str, name: str, args: dict, timeout: int) -> dict:
    _, _, body = _mcp_post(url, {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": name, "arguments": args},
    }, timeout=timeout + 180, session=session)
    msg = next((m for m in _rpc_messages(body) if m.get("id") == 2), None)
    if msg is None:
        raise RuntimeError("MCP %s 没有返回结果（只收到进度事件？）" % name)
    if "error" in msg:
        raise RuntimeError("MCP %s 错误：%s" % (name, json.dumps(msg["error"], ensure_ascii=False)))
    result = msg.get("result") or {}
    if result.get("isError"):
        texts = [c.get("text") for c in result.get("content") or [] if c.get("type") == "text"]
        raise RuntimeError("MCP %s 执行失败：%s" % (name, " / ".join(texts)[:500]))
    return result


def _mcp_extract(result: dict) -> tuple:
    """返回 (摘要 dict, 图片字节)。"""
    summary, blob = {}, None
    for c in result.get("content") or []:
        if c.get("type") == "text" and not summary:
            try:
                obj = json.loads(c.get("text") or "")
                if isinstance(obj, dict):
                    summary = obj
            except Exception:
                pass
        elif c.get("type") == "image" and blob is None:
            try:
                blob = base64.b64decode(c.get("data") or "")
            except Exception:
                blob = None
    if not blob:
        raise RuntimeError("MCP 返回里没有 image content")
    return summary, blob


def _generate_mcp(prompt: str, out: Path, *, model_kind: str, seed: int,
                  width: int, height: int, steps, timeout: int,
                  free: bool) -> dict:
    wf = MCP_WORKFLOWS.get(model_kind, MCP_WORKFLOWS["zimage"])
    args = {"prompt": prompt, "workflow": wf, "negative": NEGATIVE,
            "width": int(width), "height": int(height), "seed": int(seed),
            "timeout": int(min(max(timeout, 30), 3600))}
    if steps:
        args["steps"] = int(steps)

    last_err = None
    chosen = None
    session = ""
    for url in mcp_urls():
        try:
            session = _mcp_handshake(url)
            chosen = url
            break
        except McpConnectError as e:
            last_err = e
            eprint("MCP 连不上：%s" % e)
    if not chosen:
        raise RuntimeError("MCP 服务都连不上（%s）" % (last_err or "无可用地址"))

    t0 = time.time()
    result = _mcp_tool(chosen, session, "generate_image", args, timeout)
    summary, blob = _mcp_extract(result)
    elapsed = round(time.time() - t0, 1)
    if len(blob) < 1024:
        raise RuntimeError("MCP 返回的图片过小（%d 字节）" % len(blob))
    if not (blob[:8] == b"\x89PNG\r\n\x1a\n" or blob[:2] == b"\xff\xd8"):
        raise RuntimeError("MCP 返回的不是图片（前 8 字节：%r）" % blob[:8])

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)
    digest = _sha256(blob)
    actual_seed = summary.get("seed", seed)
    info = {
        "model": MCP_MODEL_LABELS.get(wf, wf),
        "workflow": wf,
        "prompt_id": summary.get("prompt_id", ""),
        "server": chosen,
        "transport": "mcp",
    }
    _write_meta(out, prompt, actual_seed, info, width, height, digest, elapsed)
    if free:
        # MCP 没有 unload 工具，但 ComfyUI 的 /free 仍可用；卸掉是为了不挤占
        # 紧接着发布用的内存（ADR-0023）。ComfyUI 可能不在 MCP 同一台机器上。
        free_models(os.environ.get("NEWSAGG_COMFY_URL", DEFAULT_SERVER))
    return {"ok": True, "cached": False, "out": str(out), "seed": actual_seed,
            "prompt": prompt, "model": info["model"], "workflow": wf,
            "transport": "mcp", "server": chosen,
            "prompt_id": info["prompt_id"], "elapsed_sec": elapsed,
            "bytes": len(blob), "sha256": digest}


# ── 主流程 ───────────────────────────────────────────────────────────


def _sha256(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def _load_meta(meta_path: Path) -> dict:
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_ledger(path: Path, rec: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        eprint("注意：写生图账本失败（%s）" % e)


def _write_meta(out: Path, prompt: str, seed: int, info: dict,
                width: int, height: int, digest: str, elapsed: float) -> None:
    meta_path = out.with_suffix(out.suffix + ".meta.json")
    meta = {"at": now_iso(), "prompt": prompt, "seed": seed,
            "model": info.get("model", ""), "workflow": info.get("workflow", ""),
            "transport": info.get("transport", ""), "server": info.get("server", ""),
            "width": width, "height": height, "sha256": digest,
            "elapsed_sec": elapsed}
    try:
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                             encoding="utf-8")
    except Exception as e:
        eprint("注意：写生图元数据失败（%s）" % e)


def _cached(out: Path, prompt: str, seed: int, workflow) -> dict:
    old = _load_meta(out.with_suffix(out.suffix + ".meta.json"))
    if old.get("prompt") != prompt or old.get("seed") != seed:
        return {}
    return {"ok": True, "cached": True, "out": str(out), "seed": seed,
            "prompt": prompt, "model": old.get("model", ""),
            "workflow": str(workflow or old.get("workflow", "")),
            "transport": old.get("transport", "comfy"),
            "server": old.get("server", ""), "elapsed_sec": 0,
            "bytes": out.stat().st_size, "sha256": old.get("sha256", "")}


def _generate_comfy(prompt: str, out: Path, *, server: str, workflow: Path,
                    seed: int, width: int, height: int, steps, cfg,
                    timeout: int, free: bool) -> dict:
    """直连 ComfyUI（MCP 不可用时的退路）。"""
    if not is_up(server):
        raise RuntimeError("ComfyUI 没在跑：%s" % server)
    if workflow is None or not Path(workflow).exists():
        raise RuntimeError("找不到工作流：%s" % workflow)
    api = json.loads(Path(workflow).read_text(encoding="utf-8-sig"))
    apply_env_models(api)
    info = patch_workflow(api, prompt, NEGATIVE, seed, width, height,
                          "newsagg-cover", steps=steps, cfg=cfg)

    t0 = time.time()
    resp = json.loads(_req(server + "/prompt",
                           {"prompt": api, "client_id": "newsagg-cover"},
                           timeout=120))
    pid = resp.get("prompt_id")
    if not pid:
        raise RuntimeError("提交失败：%s" % json.dumps(resp, ensure_ascii=False))
    eprint("已提交（ComfyUI）：prompt_id=%s seed=%s" % (pid, seed))

    headline = None
    while True:
        time.sleep(2)
        hist = json.loads(_req(server + "/history/" + pid, timeout=30))
        if pid in hist:
            entry = hist[pid]
            status = entry.get("status") or {}
            if status.get("status_str") == "error":
                msgs = status.get("messages") or []
                raise RuntimeError("执行失败：%s" % json.dumps(msgs, ensure_ascii=False))
            for node_out in (entry.get("outputs") or {}).values():
                for img in node_out.get("images") or []:
                    headline = img
                    break
                if headline:
                    break
            break
        el = time.time() - t0
        if el > timeout:
            raise TimeoutError("等待超时 %ds（任务可能仍在队列里）" % timeout)
        if int(el) % 15 == 0:
            eprint("  ... %ds" % int(el))

    if not headline:
        raise RuntimeError("执行完成但没有图片输出")
    q = urllib.parse.urlencode({
        "filename": headline.get("filename"),
        "subfolder": headline.get("subfolder") or "",
        "type": headline.get("type") or "output",
    })
    blob = _req(server + "/view?" + q, timeout=120)
    if len(blob) < 1024:
        raise RuntimeError("下载到的图片过小（%d 字节）" % len(blob))
    # PNG / JPEG 魔数：防止把 ComfyUI 的错误页当成图片存下来
    if not (blob[:8] == b"\x89PNG\r\n\x1a\n" or blob[:2] == b"\xff\xd8"):
        raise RuntimeError("下载内容不是图片（前 8 字节：%r）" % blob[:8])

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(blob)
    digest = _sha256(blob)
    elapsed = round(time.time() - t0, 1)
    info.update({"workflow": str(workflow), "transport": "comfy",
                 "server": server, "prompt_id": pid})
    _write_meta(out, prompt, seed, info, width, height, digest, elapsed)
    if free:
        free_models(server)

    return {"ok": True, "cached": False, "out": str(out), "seed": seed,
            "prompt": prompt, "model": info.get("model", ""),
            "workflow": str(workflow), "transport": "comfy", "server": server,
            "prompt_id": pid, "elapsed_sec": elapsed,
            "bytes": len(blob), "sha256": digest}


def generate(prompt: str, out: Path, *, server: str = DEFAULT_SERVER,
             workflow: Path = None, seed: int = 0, width: int = DEFAULT_SIZE[0],
             height: int = DEFAULT_SIZE[1], steps=None, cfg=None,
             reuse: bool = True, force: bool = False,
             timeout: int = DEFAULT_TIMEOUT, free: bool = True,
             model_kind: str = "zimage") -> dict:
    """出图。默认先走 MCP，失败再直连 ComfyUI（可用环境变量关掉）。"""
    server = server.rstrip("/")
    out = Path(out)

    if reuse and not force and out.exists():
        hit = _cached(out, prompt, seed, workflow)
        if hit:
            return hit

    transport = (os.environ.get("NEWSAGG_IMAGE_TRANSPORT") or "mcp").strip().lower()
    fallback = (os.environ.get("NEWSAGG_IMAGE_FALLBACK") or "on").strip().lower()
    fallback = fallback not in ("off", "0", "false", "no")
    errors = []

    if transport != "comfy":
        try:
            return _generate_mcp(prompt, out, model_kind=model_kind, seed=seed,
                                 width=width, height=height, steps=steps,
                                 timeout=timeout, free=free)
        except Exception as e:
            errors.append("mcp: %s" % e)
            eprint("MCP 生图失败：%s" % e)
            if not fallback:
                raise RuntimeError(" | ".join(errors)) from None

    if transport != "mcp" or fallback:
        try:
            return _generate_comfy(prompt, out, server=server, workflow=workflow,
                                   seed=seed, width=width, height=height,
                                   steps=steps, cfg=cfg, timeout=timeout, free=free)
        except Exception as e:
            errors.append("comfy: %s" % e)
            raise RuntimeError("生图失败（MCP 与直连都不可用）：%s" % " | ".join(errors)) from None

    raise RuntimeError("生图失败：%s" % " | ".join(errors))


def main() -> int:
    ap = argparse.ArgumentParser(description="用 ComfyUI 生成封面配图（ADR-0095）")
    ap.add_argument("--spec", default="", help="封面 spec（读取 image_prompt / image_seed / style）")
    ap.add_argument("--slug", default="", help="成稿 slug（没有 spec 时从 outputs/<slug>.md 读标题）")
    ap.add_argument("--title", default="", help="直接给标题（优先于 --slug）")
    ap.add_argument("--date", default="", help="日期 YYYY-MM-DD（默认今天，用于 seed 与提示词）")
    ap.add_argument("--out", required=True, help="底图输出路径（PNG）")
    ap.add_argument("--server", default=os.environ.get("NEWSAGG_COMFY_URL", DEFAULT_SERVER),
                    help="直连 ComfyUI 地址（MCP 不可用时的退路）")
    ap.add_argument("--mcp-url", default=os.environ.get("NEWSAGG_MCP_URL", ""),
                    help="MCP 端点，默认 http://100.64.0.8:8189/mcp")
    ap.add_argument("--transport", default=os.environ.get("NEWSAGG_IMAGE_TRANSPORT", "mcp"),
                    choices=["mcp", "comfy"], help="mcp=优先 MCP / comfy=只直连")
    ap.add_argument("--model", default=os.environ.get("NEWSAGG_COVER_MODEL", "zimage"),
                    choices=["zimage", "sdxl"])
    ap.add_argument("--workflow", default=os.environ.get("NEWSAGG_COMFY_WORKFLOW", ""))
    ap.add_argument("--width", type=int, default=DEFAULT_SIZE[0])
    ap.add_argument("--height", type=int, default=DEFAULT_SIZE[1])
    ap.add_argument("--steps", type=int, default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--timeout", type=int, default=int(os.environ.get("NEWSAGG_COVER_TIMEOUT", DEFAULT_TIMEOUT)))
    ap.add_argument("--force", action="store_true", help="忽略已存在的同提示词底图，强制重出")
    ap.add_argument("--no-free", action="store_true", help="生成后不卸载模型")
    ap.add_argument("--ledger", default="", help="生图账本（默认 .newsagg/covers/images.jsonl）")
    ap.add_argument("--dry-run", action="store_true", help="只打印请求，不提交")
    args = ap.parse_args()

    date = args.date or datetime.date.today().isoformat()
    spec = {}
    if args.spec:
        sp = Path(args.spec)
        if not sp.exists():
            print(json.dumps({"ok": False, "error": "找不到 spec：%s" % sp},
                             ensure_ascii=False))
            return 1
        try:
            spec = json.loads(sp.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            print(json.dumps({"ok": False, "error": "spec 不是合法的 UTF-8 JSON：%s" % e},
                             ensure_ascii=False))
            return 1
        if not isinstance(spec, dict):
            print(json.dumps({"ok": False, "error": "spec 必须是 JSON 对象"},
                             ensure_ascii=False))
            return 1

    title = args.title
    slug = args.slug
    if not title and slug:
        root = Path(__file__).resolve().parents[4]
        md = root / "outputs" / ("%s.md" % slug)
        if md.exists():
            import re
            m = re.match(r"^#\s+(.+)$", md.read_text(encoding="utf-8"), re.M)
            title = m.group(1).strip() if m else ""

    prompt, source = build_prompt(spec, title)
    seed = args.seed if args.seed is not None else seed_for(date, slug, prompt, spec)
    workflow = workflow_for(args.model, args.workflow)
    # 没有显式画面描述时，标题/论据会被模型画成一张「写着字的图」。默认不生成，
    # 让编排器走 CC0 / 纯模板；写作阶段补上 image_prompt 后才有本地生图底图。
    fallback_prompt = source in ("cover_argument", "title")
    allow_fallback = (os.environ.get(PROMPT_FALLBACK_ENV) or "off").strip().lower() in (
        "on", "1", "true", "yes")
    if fallback_prompt and not allow_fallback and not args.dry_run:
        rec = {"at": now_iso(), "date": date, "slug": slug, "ok": False,
               "skipped": True, "prompt_source": source, "prompt": prompt,
               "error": "没有 image_prompt（spec 里写一句画面描述才能生成底图）；"
                        "回退到 CC0 / 纯模板。要强制用标题当提示词设 %s=on"
                        % PROMPT_FALLBACK_ENV}
        _write_ledger(Path(args.ledger) if args.ledger else
                      Path(".newsagg/covers/images.jsonl"), rec)
        print(json.dumps(rec, ensure_ascii=False, indent=1))
        return 1
    if args.mcp_url:
        os.environ["NEWSAGG_MCP_URL"] = args.mcp_url
    if args.transport:
        os.environ["NEWSAGG_IMAGE_TRANSPORT"] = args.transport

    if args.dry_run:
        if args.transport != "comfy":
            wf = MCP_WORKFLOWS.get(args.model, MCP_WORKFLOWS["zimage"])
            mcp_args = {"prompt": prompt, "workflow": wf, "negative": NEGATIVE,
                        "width": args.width, "height": args.height, "seed": seed,
                        "timeout": min(max(args.timeout, 30), 3600)}
            if args.steps:
                mcp_args["steps"] = args.steps
            print(json.dumps({"ok": True, "dry_run": True, "transport": "mcp",
                              "url": mcp_urls()[0], "tool": "generate_image",
                              "arguments": mcp_args, "prompt_source": source,
                              "would_skip": fallback_prompt and not allow_fallback},
                             ensure_ascii=False, indent=1))
            return 0
        api = json.loads(workflow.read_text(encoding="utf-8-sig"))
        apply_env_models(api)
        info = patch_workflow(api, prompt, NEGATIVE, seed, args.width, args.height,
                              "newsagg-cover", steps=args.steps)
        print(json.dumps({"ok": True, "dry_run": True, "transport": "comfy",
                          "prompt": prompt, "prompt_source": source, "seed": seed,
                          "model": info.get("model", ""), "workflow": str(workflow),
                          "request": api}, ensure_ascii=False, indent=1))
        return 0

    try:
        r = generate(prompt, Path(args.out), server=args.server, workflow=workflow,
                     seed=seed, width=args.width, height=args.height,
                     steps=args.steps, force=args.force, model_kind=args.model,
                     timeout=args.timeout, free=not args.no_free)
    except Exception as e:
        rec = {"at": now_iso(), "date": date, "slug": slug, "ok": False,
               "error": str(e), "prompt": prompt, "seed": seed,
               "model": args.model, "server": args.server}
        _write_ledger(Path(args.ledger) if args.ledger else
                      Path(".newsagg/covers/images.jsonl"), rec)
        print(json.dumps(rec, ensure_ascii=False, indent=1))
        return 1

    rec = {"at": now_iso(), "date": date, "slug": slug, "prompt_source": source, **r}
    _write_ledger(Path(args.ledger) if args.ledger else
                  Path(".newsagg/covers/images.jsonl"), rec)
    print(json.dumps({k: rec.get(k) for k in
                      ("ok", "cached", "out", "seed", "prompt", "prompt_source",
                       "model", "workflow", "transport", "server", "prompt_id",
                       "elapsed_sec", "bytes", "sha256")},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
