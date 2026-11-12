# 封面底图改走 ypicture 的 MCP 生图服务

## Context

ADR-0095 让封面底图改由本机 ComfyUI 生成，实现方式是 **直连 ComfyUI 的 HTTP API**
（`/prompt` → `/history` → `/view`），工作流 JSON 复制在 NewsAgg 的
`.agents/skills/newsagg-publish/assets/` 里。这样能跑，但把两件与「出图」无关的东西
也带进了 NewsAgg：ComfyUI 的 API 形态，以及一份会随 ypicture 漂移的工作流副本。

三天后 ypicture 补上了 **MCP 服务**（commit `7bd18c22`，`mcp_server/server.py`）：
它把「工作流选择、排队、进度、失败重试、图片回传」收敛成一个
`generate_image` 工具，用 Streamable HTTP 暴露在 `http://…:8189/mcp`。这正是
ADR-0095 里那张图的上半截该有的抽象层——NewsAgg 只需要说「画什么」，
不需要知道 ComfyUI 的 `prompt_id`/`filename`/`subfolder` 怎么拼。

同时，MCP 端点可以被多个 agent 共用（DSH、Claude Desktop、Cursor、其他项目），
把「这台机器能出图」变成一条有文档、有工具清单的公共能力，而不是每个项目各自
维护一份 ComfyUI 客户端。

## 决定

1. **默认走 MCP，直连降为退路。** 传输顺序：

   ```
   MCP generate_image（NEWSAGG_MCP_URL）
        └─失败→ 直连 ComfyUI（NEWSAGG_COMFY_URL）
                 └─失败→ CC0 照片（仅 photo_query）→ 纯模板
   ```

   `NEWSAGG_IMAGE_TRANSPORT=comfy` 可只走直连；`NEWSAGG_IMAGE_FALLBACK=off`
   可关掉第二级。两级的产物、缓存键、账本字段一致，差别只有
   `transport: mcp|comfy` 与 `server`。

2. **MCP 客户端用标准库实现，不引第三方依赖。** `comfy_cover.py` 里实现
   Streamable HTTP 的三步：`initialize`（拿 `Mcp-Session-Id`）→
   `notifications/initialized` → `tools/call generate_image`。响应可能是
   `application/json`，也可能是 SSE（服务端会先推 progress 通知），两种都解析；
   取 `content` 里的 text 摘要与 base64 image content，自己落盘。
   这样 CI 里仍可 `import` 与 `--dry-run`，不需要装 `mcp` SDK。

3. **端点按候选列表逐个试。** 配置值 → `100.64.0.8` → `127.0.0.1` → `cyx240`。
   同一台机器有三个名字（tailnet IP、回环、MagicDNS），换网络/换机器时不该
   因为一个名字失效就整套降级。

4. **工作流名由 MCP 侧收敛。** `zimage` → `zimage-gguf.json`，
   `sdxl` → `sdxl-basic.json`；MCP 只接受 `ypicture/workflows/` 下的文件名
   （防任意路径）。NewsAgg 不再复制 ypicture 的工作流 JSON；`assets/` 只服务
   直连退路，可用 `NEWSAGG_COMFY_WORKFLOW` 指到别处。

5. **`image_prompt` 只写画面，不写标题。** 见「发现二」：Z-Image 会把中文标题
   直接画在图上。没有 `image_prompt` 时**默认不出底图**
   （`NEWSAGG_IMAGE_PROMPT_FALLBACK=off`），回退 CC0 / 纯模板——「没有图」比
   「一张写着标题的海报」更不伤害点击率。写作阶段要写：物体 + 材质 + 光线 + 景别。

6. **服务常驻化。** 用 ypicture 的 `scripts/install-mcp-task.ps1 -AtLogOn -StartNow`
   注册计划任务 `ypicture-mcp`，开机登录自动拉起；日志在 `logs/mcp-http.log`。

## 发现

### 一、MCP 复用旧代码，把一条已知缺陷也一起继承了

第一次通过 MCP 出的图是一张**写着「中居国」的大字报**，而不是内存/硬件画面。
排查后发现不是提示词问题：MCP 的 `comfy_client.generate` 会同时应用
`positive:.text=…` 与 `negative:.text=…`，而 Z-Image 工作流的负向条件是
`ConditioningZeroOut(正向编码器)`；`comfy_gen.walk_for_encoder` 从负向线上游
继续钻，摸到了**正向编码器**，于是 negative 把 positive 覆盖成
`text, watermark, signature…`——模型忠实地画了「文字」。

这与 ADR-0095 里 NewsAgg 自己踩过的是同一个缺陷（`_upstream` 必须把
`Conditioning*` 当终止节点）。修在 ypicture 的 `scripts/lib/comfy_gen.py`：
遇到 `Conditioning*` 停住，负向线不再回指正向节点。重启 MCP 后同一提示词
正常出图。

**教训：** 把能力包成服务不会自动修掉服务里的缺陷；接入方仍然要拿**产出物**
（不是「调用成功」）做验收。第一次 MCP 返回 `ok: true`、60.8 秒、594KB，
但图片是错的——只看返回码会漏掉。

### 二、Z-Image 会把「标题」画成文字，提示词必须描述场景

修掉负向覆盖后，用标题兜底仍然出文字海报：

```
prompt = "编辑插图，主题：内存涨价与整机成本，…无文字…"
→ 图上真的写着「内存涨与整机成本」/「内存涨机」
```

同样的提示词**直连 ComfyUI 也复现**，所以问题在模型/提示词，不在 MCP。
换成场景描述后正常：

```
"电脑主板上的内存条与散热片特写，冷蓝色调，微距摄影，浅景深"
→ 一张干净的内存条微距照片，无文字
```

因此：`image_prompt` 必须是**画面描述**；`build_prompt` 删掉了
`编辑插图，主题：` 前缀，改成场景后缀
（`真实场景，电影感光影，浅景深，构图干净；no text, no letters…`），
并且没有 `image_prompt` 时默认不生成。

### 三、计划任务在重启后并不在

`ypicture-mcp` 计划任务此前没有注册（或未带 logon 触发），2026-11-11 22:38
重启后 8189 没有监听，但没有任何告警。现在用 `-AtLogOn -StartNow` 注册，
`get /tn` 可见 Running；日志与端口都在。这是「本地服务靠人记得启动」的老问题
（同 ADR-0079 的形态），常驻化后仍建议在看守里加一条 `curl :8189/mcp` 探活。

## 验证

- 协议：`initialize` → `notifications/initialized` → `tools/list`（7 个工具）→
  `tools/call generate_image` 全通。
- 出图（MCP，Z-Image，1024×576）：**60.8 秒**（冷启动后首张）/ **46.7~48.7 秒**
  （模型已加载），返回 594~885KB PNG；`content` 同时含 text 摘要与 image content。
- 合成：`make_cover --photo … --photo-source ai --image-report …` →
  `problems: [] warnings: []`，报告里 `image.transport=mcp`。
- 直连退路：同一提示词 `--transport comfy` 正常出图（用于对照，证明提示词问题
  与传输无关）。
- 测试：`tests/test_comfy_cover.py` 新增 MCP 解析/回退用例，仍不联网。

## Consequences

- **NewsAgg 不再持有工作流副本**（MCP 路径），工作流/模型升级只需改 ypicture 一处。
- **多一个进程依赖**：MCP 服务没起时，直连仍能出图；两者都没起才回退模板。
  两条路都失败时错误会同时列出 `mcp:` 与 `comfy:` 两段原因，不再是「ComfyUI 没在跑」
  这种只覆盖一半链路的提示。
- **base64 传输**：1024×576 PNG 约 0.6~0.9MB，HTTP body 会膨胀 33%。对每天一张图
  可以忽略；批量场景应改用 `submit_image` + `get_image` 或 `save_dir`。
- **MCP 无鉴权**：与 ComfyUI 相同，只在 tailnet 内使用；不要把 8189 暴露到公网。
- **提示词质量成为主要风险**：`image_prompt` 写错（写成标题/论点）会得到文字海报，
  而自检只看排版。缓解是写作阶段的写法约束 + 简报打印实际提示词（残余风险 39）。
- **ADR-0095 的「直连 ComfyUI」降为退路**，其余决定（只生成底图、文字层归 PIL、
  失败回退、seed 可复现、账本）全部继续生效。
