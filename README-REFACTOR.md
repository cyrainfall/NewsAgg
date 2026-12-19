# NewsAgg（2026-12 重构）

运行骨架只有一条定时任务（21:00）：**研究 → 写作 → 发布 → 读回表现 → 简报**。

- 研究：vendored 的 `.agents/skills/last30days/`（v4.10.0，commit 736e2ea，不改上游）
- 选题信号池：`growth/pool.py`（`.newsagg/candidates/<date>.json` 的唯一所有者；`growth/adapter.py` 把两种 raw 方言纯转换成规范记录，真实来源集合在 `sources`；状态合并/去重/重跑后缀纳入都在 pool）
- 事件簇：`growth/hot.py`（纯聚类；按记录的真实 `sources` 集合计数，只输出跨源 ≥2 源的簇）
- 写作规范：`growth/WRITING.md`（判断卡必填 + 正文写法 + 检查清单，依据 `.scratch/writing-quality/research.md`）
- 简报：`.agents/skills/newsagg-brief/scripts/brief.py`（新五段：今日信号/本篇/发布结果/表现读回/需你介入）
- 发布：`.agents/skills/newsagg-publish/scripts/publish_daily.py`（发布日模块，只发当天长文；探针/观点卡已归档；dry-run 另写 `publish-<date>-dry-run.json`）
- 发布账本：`.agents/lib/publish_ledger.py`（`record_publish` 写入运行时并自动同步 `reports/publish-ledger.jsonl`；每日发布判定与平台作品 → slug 解析也由它拥有）
- 表现读回：`.agents/skills/newsagg-performance/scripts/performance.py`（写入与查询经 `.agents/lib/performance_observations.py`；brief / verify / title-regression 共用同一读回语义）

## 已归档（archive/，只读，不参与运行）

观点卡（`archive/knowledge/cards`）、旧 `growth/` 判断层（engine / claim / craft / cooldown / hot_probe / from_candidates）、
旧计划与队列（`archive/growth-data`）、旧候选（`archive/candidates`）、旧成稿（`archive/outputs`）、
`GROWTH.md` / `CRAFT.md`（`archive/docs`）、采集/分拣技能（`archive/skills/newsagg-collect`、`newsagg-triage`）。

## 验收（6abc，两周后）

1. 每日跨源事件（≥2 源）中位数 ≥ 3
2. 模板标题（`为什么反而` / `外包程序员` 等）占比 ≤ 20%
3. 回路可用性：24h 内能读回当日每篇的展现/阅读并写进简报

命令：`python -m growth verify --days 14`
