# NewsAgg — agent 笔记

## 当前流水线（2026-12 重构）

先读 `README-REFACTOR.md`：只有一个 21:00 定时任务——last30days 研究 → 写作 → 发布 → 读回 → 简报。
写作规范在 `growth/WRITING.md`；研究/桥接代码在 `growth/research.py`、`growth/adapter.py`、`growth/hot.py`。

`GROWTH.md`、`CRAFT.md`、`docs/adr/`、`knowledge/cards/`、旧的 `growth/engine.py|craft.py|claim.py` 以及
`newsagg-collect` / `newsagg-triage` 技能已在 2026-12 重构中归档到 `archive/`，只作历史参考——不要再把它们当作运行规则调用。

## Agent 技能

### 议题跟踪

议题与规格写成 `.scratch/<feature-slug>/` 下的 Markdown（不依赖 `gh`，也不依赖 GitHub Issues）。见 `docs/agents/issue-tracker.md`。

### 分诊标签

五个规范分诊角色（标签字符串与角色名相同），外加 `bug`/`enhancement` 两类。见 `docs/agents/triage-labels.md`。

### 领域文档

历史档案：根目录 `GLOSSARY.md` + `docs/adr/`；同样的注意事项见 `docs/agents/domain.md`。

`reference/` 不在 git 里，但带有必需的本地补丁——调试某个源或发布链路之前，先看 `docs/reference-patches.md`（打了什么补丁、弄丢会坏什么）。
DailyHotApi 的条目是历史（采集层已退役）；toutiao-ops 的发布补丁仍然适用。
