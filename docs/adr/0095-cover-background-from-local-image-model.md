# 封面底图改由本机生图模型生成（文字层仍归确定性排版）

> **2026-11-12 修订**：传输层改由 [ADR-0096](0096-cover-images-through-ypicture-mcp.md)
> 接管——默认走 ypicture 的 MCP 服务，直连 ComfyUI 降为退路；本文关于「只生成
> 底图、文字层归 PIL、失败回退、seed/账本」的决定继续生效。

## Context

ADR-0044 的 Consequences 里写过一句「封面仍然不用新闻原图，**也不引入图片生成模型**
（无 provider key，Q43/B）」。当时的约束是真的：云端生图按张计费，而无人值守每天
都要出一张封面；没有 key，就没有这条链路。

现在约束变了。本机已经按「电脑适配生图模型规模」那套方案装好了 ComfyUI：

| 项 | 值 |
| --- | --- |
| 显卡 | AMD Radeon RX 6600 / 8GB / gfx1032（RDNA2，无 FP8） |
| 图像模型 | Z-Image-Turbo Q4_K_M GGUF（3.59GB）+ Qwen3-4B 文本编码器（7.5GB，offload 到内存） |
| 出图参数 | 8 步 / cfg 1.0 / `res_multistep` + `simple` / `ModelSamplingAuraFlow shift=3` |
| 实测 | 1024×576 约 **69 秒**（模型已加载；首次含加载约 2~3 分钟） |
| 服务 | `http://127.0.0.1:8188`，同时经 Tailscale 暴露为 `http://100.64.0.8:8188` |

也就是说：**这条路不再有边际成本**。每天一张封面的 GPU 时间可以忽略，而 ADR-0044
反复强调的「封面要让人一眼抓住」恰恰是图能补上的——纯模板封面的亮像素占比只有
9%，加一条照片带之后视觉重心完全不同。

同时，ADR-0048 的 CC0 照片层暴露了一个结构性弱点：Commons 的免费素材供给与话题
相关性经常对不上（实测 10 个真实话题里 2 个合格候选为 0，「多数日子会回退」）。
生图模型可以直接画这篇文章讲的东西，不受素材库供给限制。

## 决定

1. **只生成底图，不生成文字。** 扩散模型画不了「在 156px 信息流卡片下仍可读的
   中文数字」，也画不出 3:2 安全区。所以分工固定为：

   ```
   comfy_cover.py  ──▶ 1024×576 底图 ──▶ make_cover.py 裁成 1200×337 照片带
                                             └─ 下半幅 PIL 排字 + 跑完全部自检
   ```

   文字层、样式目录（ADR-0067）、对比度自检（ADR-0070）、3:2 安全区（ADR-0049）
   一个都没有变。生图只是把 `--photo` 的来源换了一个。

2. **提示词是写作阶段的判断，不是脚本的猜测。** spec 新增可选字段 `image_prompt`
   （中文，描述画面，不要写文字/水印）。优先级：

   | 顺序 | 来源 | 性质 |
   | --- | --- | --- |
   | 1 | `image_prompt` | 写作阶段显式判断（推荐） |
   | 2 | `photo_query` | 旧字段兼容；仍是显式判断 |
   | 3 | 封面论据（kicker + payoff/statement/line1+line2） | 兜底，保证「有关」 |
   | 4 | 标题 | 最后兜底 |

   兜底路径**不承诺相关性**——这和 ADR-0044 对「自动推导只能切分标题」的判断同源：
   脚本不知道文章讲了什么。所以简报会打印实际提示词，供人抽查。

3. **失败回退，绝不阻断发布。** 兜底链变成：

   ```
   本机生图（ComfyUI） ──失败──▶ CC0 照片（仅当 spec 有 photo_query） ──失败──▶ 纯模板封面
   ```

   `NEWSAGG_COVER_IMAGE=off` 可以整条关闭生图。服务没开时 `is_up()` 3 秒返回，
   不会把「本机没开 ComfyUI」拖成一次十几分钟的等待。

4. **结果可复现、可回查。** seed = `crc32/sha256(date|slug|prompt)`（也可由
   `image_seed` 钉死）；图片旁的 `.meta.json` 记提示词哈希，提示词没变的重跑直接
   复用已有图（`--force` 强制重出）。每次生成/失败都追加到
   `.newsagg/covers/images.jsonl`：提示词、seed、模型、耗时、sha256、错误原因。
   这不是合规装饰——「这张图是哪来的、当时提示词是什么」只有账本能回答。

5. **生成完卸载模型。** 发布紧接着要起 Chrome，ADR-0023 要求可用内存 ≥ 800MB；
   Z-Image 的 7.5GB 文本编码器会 offload 到内存，不卸会把发布逼到 swap 上。
   `generate()` 结束后调用 ComfyUI `/free`（尽力而为，失败只警告）。

6. **不引入云端 provider key。** 链路里没有任何付费 API；`WEWRITE_IMAGE_*` 保持空，
   vendored wewrite 的图片 provider 代码不参与本项目封面。

## 实现与验证

- 新模块：`.agents/skills/newsagg-publish/scripts/comfy_cover.py`（纯标准库，
  Python 3.9 可 import，CI 里可 `--dry-run`）。
- 工作流：`.agents/skills/newsagg-publish/assets/{zimage,sdxl}-cover.api.json`
  （API 格式，不依赖 ypicture 的 UI→API 转换器；模型文件名可用
  `NEWSAGG_COVER_UNET/CLIP/VAE/CKPT` 覆盖）。
- `make_cover.py` 新增 `--photo-source ai|cc0` 与 `--image-report`，报告里多出
  `photo_source` 与 `image`（模型/seed/提示词/耗时）；`brief.py` 据此分别渲染
  「本地生图」与「CC0 照片」两套证据链——生图没有许可证可查，套用照片那套
  「账本里查不到」会变成每天一次的假告警。
- 实测（2026-11-08，本机）：1024×576 / 8 步 **68.7 秒**，产出 653KB PNG；
  与 spec 的论据合成 1200×675 封面后 `problems: [] warnings: []`，缩略图下
  主元素 47.7px。同一提示词 + seed 重跑走缓存，0 秒。合成结果留在
  `outputs/covers/_adr0095-demo.png`（运行时产物，不入库）。
- 测试：`tests/test_comfy_cover.py`（15 例）钉住提示词优先级、seed 确定性、
  工作流补丁、缓存复用与降级。

### 过程中发现并修掉的一个真缺陷

Z-Image 的负向条件不是文本编码节点，而是 `ConditioningZeroOut(正向编码器)`。
第一版 `_upstream()` 只看「是不是 TextEncode」，找不到就继续往上游钻——于是负向
那条线摸到了正向编码器，**把正向提示词覆盖成负面词**，出一张按
`text, watermark, signature…` 画的图。修法是把 `Conditioning*` 当作终止节点，
并且正负节点相同时不写负向。这类图不会报错、自检也全过（文字层是好的），
只能靠「生成的图明显不对」发现——又一个「通过式失败」。

### 另两处只有换到 Windows 才暴露的路径/编码问题

1. **`mktemp -t` 的 `/tmp` 与 Windows Python 的 `/tmp` 不是同一个目录。** Git Bash 的
   `mktemp -t` 返回 `/tmp/newsagg-image.xxx`（= `C:\Users\…\AppData\Local\Temp`），而
   Windows 版 Python 把 `/tmp/...` 解析成 `C:\tmp\...`——`make_cover` 读不到生图 JSON，
   报告里的 `image` 恒为 `null`。修法：临时文件一律用**仓库内相对路径**
   （`mktemp .newsagg/tmp/newsagg-image.XXXXXX`），bash 与 Python 看到同一个文件。
   这个坑对原有的 `COVER_JSON` / `PHOTO_JSON` 同样存在。
2. **`open(sys.argv[1])` 在 Windows 上按 cp936 解码，而产出是 UTF-8。** `run_all.sh`
   里那几段用 `| true` 兜住的 JSON 解析会**静默**失败——封面自检警告打不出来、
   CC0 照片的 `photo_query` 也读不到。修法是全部显式 `encoding="utf-8"`，并让
   `comfy_cover.py` / `make_cover.py` 的 stdout 钉成 UTF-8（重定向时不再跟 locale 走）。

两条都属于「在 macOS 上永远不会出现」的形态。它们不改变设计，但如果不修，本机
（ADR-0079：唯一的运行环境）上这条链路会以「图出不来 / 元数据丢失」的方式坏掉。

## Consequences

- **封面从「论据排版」变成「论据 + 配图」**。视觉位置多了一半信息量，但也多了一个
  可能出错的东西：图画得再好，如果与文章无关，就是负资产。语义相关性**没有**自动
  检查（同 DESIGN.md 残余风险 37 的形状），缓解只有「简报打印提示词 + 人偶尔看图」。
- **写作阶段多一个判断**：写 spec 时要回答「这篇文章该配什么画面」。不写也能出图
  （兜底到论据/标题），但兜底只能保证字面相关。
- **本机负载**：每天一张 69 秒的 GPU 任务，生成后卸载模型。服务不可用时静默降级，
  发布链路不感知。
- **可移植性**：服务器/其他机器上没有 ComfyUI 时，`NEWSAGG_COVER_IMAGE=off` 或让它
  自然回退即可；工作流里的模型文件名可用环境变量覆盖，不必改仓库。
- **安全边界不变**：仍然只连本机/tailnet 的 ComfyUI（无鉴权，见 ypicture 一侧的
  提醒：不要开 Funnel、不要暴露公网）。本改动没有新增监听端口，也没有新增外发请求。
- **ADR-0044 的那句「不引入图片生成模型」作废**，理由是约束已消失（本地零边际成本）；
  其余关于「封面承载视觉论据、字号测量、3:2 安全区、自检读产出物」的决定**全部继续
  生效**。ADR-0048 的 CC0 规则保留，但降为兜底路径。
