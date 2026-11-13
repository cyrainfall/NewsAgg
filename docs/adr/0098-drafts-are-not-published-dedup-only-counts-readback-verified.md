# 草稿不是「已发过」：探针去重只认反查找到的作品

## Context

`probes_sent_in_window` 从 11-09 之后一直是 0，`diagnose` 的 `probes_in_window` 恒为
空数组。表象是「探针没发」，但队列每天都在正常生成（11-12 四条、11-13 四条，
标题过门、正文 90–131 字、`passed: true`）。发布报告里 `probes: {}`，
而 `ok: true`——失败被吃掉了。

把回路收紧到一条命令上：

```
python .agents/skills/newsagg-publish/scripts/publish_probe.py --date 2026-11-13 --validate-only
```

输出：4 条全部 `reason: 去重`、`problems: 同标题今天/历史上已发过`。这些标题
**当天从未发出去过**。

## 根因

`publish_probe.py::ledger_fingerprints()` 只按 `kind`（`weitoutiao` / `probe`）
筛账本，**不看 verdict**：只要账本里出现过一个同标题，就进不去重集合。

而 09:00 的增长计划任务最后一步自检是
`publish_daily.py --mode dry-run`，按 ADR-0032 它会**在平台上真的存一份草稿**，
并写一行 `verdict: draft_saved`、`gid: null` 的账本记录。于是：

```
09:00  dry-run  →  平台多 4 份草稿，账本多 4 行 draft_saved
21:00  真发     →  去重命中自己的草稿  →  4 条全跳过  →  probes: {}
```

连续两天（11-12、11-13）都是这个形状。账号上只有草稿、没有作品，去重却认为
「已经发过了」。这与 ADR-0091（闸门从不触发）、ADR-0081（每日限额门从未生效）
是同一族：**门的输入比门想表达的东西宽**——「记账了」被当成了「发出去了」。

## 决定

1. **只有「平台上真有一条作品」的账本行才进重。** 白名单
   `LIVE_VERDICTS = {title_found, title_found:reviewing}`——它们的共同点是
   **反查在作品列表里找到了它**并拿到 gid。草稿（`draft_saved`）、失败
   （`publish_failed` / `login_lost`）、待人工（`*_needs_review`）一律不占坑。
2. **没有 verdict 的历史行退化为看 gid**（ADR-0053：gid 才是身份）。有 gid
   说明平台上确有该作品；没有就不占坑。
3. **失败的重发仍然安全**：`publish_failed` 不再占坑，但反查（ADR-0051）仍是
   判定成败的唯一依据，重发时若平台已有同名作品，反查会找到它并记 `title_found`。
   去重放宽的是「没发成的不许挡下一次」，不是「不再反查」。

## 不做（本轮）

**没有把 dry-run 的草稿从平台上清掉，也没有改 09:00 的自检方式。**
`--mode dry-run` 会留草稿这件事由 ADR-0032 记录在案，它本身是对的（草稿可复用、
可人工接管）。本轮只让草稿不再冒充已发。副作用是账号上会持续积累未发布的草稿，
要解决得改自检契约（例如 dry-run 只校验不落平台），那是一次独立改动。

## 验证

回路（同一条命令）：

| | will_send | skipped |
|---|---|---|
| 修前 | — | 4（全是「去重」） |
| 修后 | **4** | 0 |

回归测试 `tests/test_probe_publish.py`：
`test_draft_saved_does_not_block_a_real_publish`、
`test_failed_publish_does_not_block_a_retry`（先红后绿）。

## Consequences

- **今晚 21:00 起探针才第一次真的发出去**（11-09 之后第一次）。此前所有基于
  「微头条探针」的 CTR 结论都缺样本，包括 ADR-0097 那条 7 天验证窗口——它会
  从今晚重新起算。
- **平台上遗留 8 份草稿**（11-12、11-13 各 4 份），属未发布状态，不影响去重，
  但会挤占创作中心的草稿列表，需要人偶尔清理一次。
- **门槛放宽的方向是「更敢发」**，因此重复发文的风险由反查（ADR-0051）而不由
  去重兜底；这是有意的——去重的职责是防重复灌水，不是防重复检测失败。
