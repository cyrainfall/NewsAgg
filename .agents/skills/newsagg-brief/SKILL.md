# newsagg-brief — 简报层（2026-12 重构版）

把当日运行结果汇成五段式简报，写入 `reports/<日期>.md`。

新五段：① 今日信号 / ② 本篇 / ③ 发布结果 / ④ 表现读回 / ⑤ 需你介入。
路径与「必须每日存在」的心跳约定不变（看守直接读 `reports/<日期>.md`）。

## 执行

```bash
# 写入 reports/<日期>.md
python3 .agents/skills/newsagg-brief/scripts/brief.py

# 只打印预览
python3 .agents/skills/newsagg-brief/scripts/brief.py --stdout
```

只读不写：读 `.newsagg/candidates/<日期>.json`、`growth/data/publish-<日期>.json`、
`reports/performance.jsonl`、`.newsagg/performance-status.json`；缺失写「未产出」，不编造。
