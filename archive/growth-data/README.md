# growth/data/ —— 运行时产物

- `D1-probe-kit-2026-11-07.md`：一周冲刺 D1 可直接发的 6 条微头条探针 + 1 篇长文示范。
  素材来自 `reports/performance.jsonl` 与 `.newsagg/triage/2026-11-06-decision.json` 的真实锚点，
  7 条标题全部过 `score_title` 发布门，长文首段 13 字、正文 787 字、0 小标题。
- `ctr-log.jsonl`：`python -m growth review` 读回真实表现后写下的**负样本**
  （CTR < 0.3% 且展现 ≥ 200）。当前 14 条，来自 2026-11-06 对 20 篇历史成稿的首次回流。
  它是 RULES.md 第六节「打分器必须用真实 CTR 校准」的输入，不是日志噪音。
- `craft-rewrite-2026-11-05.md`（第二轮重构，见 [`CRAFT.md`](../../CRAFT.md)）：
  把已发布的 `outputs/2026-11-05-ai-takes-entry-level-jobs.md` 按作家视角完整重写，
  **素材一字未加**，附逐项改写说明。不覆盖原稿（教学副本发布后永不触碰，ADR-0017）。
  `python -m growth craft-compare` 可复测前后差值（只报差值，不下「哪个更好」的结论）。

`D1-probe-kit` / `craft-rewrite` 是**交付样本**，`ctr-log.jsonl` 是**运行产物**
（每次 `review` 追加）。不要手改；要重来就删掉 `ctr-log.jsonl`
再跑一次 `python -m growth review`。

## 自动发布的两份契约（2026-11-08 起）

| 文件 | 谁写 | 谁读 |
|---|---|---|
| `probes-<日期>.json` | 09:00 计划任务（模型判断后落盘） | 21:00 自动发布任务 |
| `publish-<日期>.json` | `publish_daily.py` | 22:00 回流任务 / 简报 |

`probes-<日期>.json` —— 探针队列，**唯一输入**。缺正文的条目会被发布层跳过，
所以字段必须齐：

```json
{
  "date": "2026-11-08",
  "probes": [
    {
      "id": "p1",
      "pattern": "问句好奇缺口",
      "topic": "内存涨价落到自己加内存的人",
      "title": "打工人遇内存涨价，为啥反而省了 2 小时？",
      "body": "因为先算了一笔账再决定不买。……（80~200 字，一个具体的人 + 一个具体动作）",
      "score": 80,
      "passed": true
    }
  ]
}
```

约束（`publish_probe.py` 逐条校验，不过就跳过该条、不拦整批）：

- `title` 2~30 字，且过 `platforms/title-rules.md` + growth 两条实测硬门；
- `body` 20~2000 字（探针目标 80~200 字）；
- 同标题或同正文已发过 → 去重跳过（重跑不重复灌水）；
- 每日 ≤6 条（`--max-per-day`），与长文的「每日 1 篇」各算各的。

`publish-<日期>.json` —— 当晚的实际结果（探针逐条 verdict/gid、长文结果、
跳过的原因），22:00 回流任务用它回答「今晚发了什么」，不靠会话记忆。

