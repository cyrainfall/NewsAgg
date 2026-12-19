# -*- coding: utf-8 -*-
"""事件簇：把规范选题信号聚成「跨源同题」（只做纯聚类）。

- 输入是 `growth.pool` 归一化后的记录（或兼容旧记录的 `sources`/`source`）；
- 一个簇「跨源」= distinct 真实 sources ≥ 2；
- 不做文件 IO、不读研究笔记、不写文章/状态。

旧版按中文标题做 2~4 字滑窗；新输入是中英混排的社区标题，所以：
- 拉丁取整词（≥3 字母）
- 中文取 2~4 字滑窗
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from .pool import item_sources

CST = timezone(timedelta(hours=8))

DEFAULTS = {
    "min_titles": 2,        # 至少 2 条不同标题才成簇
    "min_sources": 2,       # 「跨源」= 至少 2 个源
    "min_df": 2,            # 词组至少在 2 条标题出现
    "label_len": (2, 4),
}

# 赛道词/泛词：不指向具体事件
GENERIC_TERMS = {
    "ai", "gpt", "llm", "api", "app", "agent", "agents", "mcp", "rag",
    "gpu", "cpu", "sdk", "ide", "the", "and", "for", "with", "that", "this",
    "how", "why", "what", "new", "from", "your", "you", "are", "was", "can",
    "not", "but", "use", "using", "into", "about", "more", "than", "one",
    "今天", "昨天", "明天", "我们", "你们", "他们", "自己", "什么", "为什么",
    "怎么", "如何", "一个", "这个", "那个", "可以", "已经", "还是", "但是",
    "因为", "所以", "如果", "没有", "不是", "就是", "这样", "那样", "第一",
    "最新", "全部", "开始", "进行", "问题", "事情", "时候", "现在", "科技",
    "行业", "市场", "公司", "员工", "用户", "产品", "数据", "技术", "模型",
    "互联网", "人工智能", "程序员", "开发者", "工程师", "老板", "职场",
    "openai", "claude", "chatgpt", "gemini", "deepseek", "cursor",
    "code", "coding", "tools", "tool",
}

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_LATIN = re.compile(r"[a-z]{3,}")


def _norm(title: str) -> str:
    return (title or "").strip().lower()


def _tokens(title: str):
    """返回可成簇的词：拉丁整词 + 中文 2~4 字滑窗。"""
    t = _norm(title)
    out = set()
    for w in _LATIN.findall(t):
        if w not in GENERIC_TERMS:
            out.add(w)
    for run in _CJK_RUN.findall(t):
        for size in range(2, 5):
            for i in range(len(run) - size + 1):
                g = run[i:i + size]
                if g not in GENERIC_TERMS:
                    out.add(g)
    return out


def cluster(items: list, config: dict | None = None) -> list[dict]:
    cfg = {**DEFAULTS, **(config or {})}
    rows = [it for it in (items or []) if isinstance(it, dict) and (it.get("title") or "").strip()]
    if not rows:
        return []

    # 每条标题的 token 集合（按标题去重）
    by_title: dict[str, list[dict]] = {}
    for r in rows:
        by_title.setdefault(_norm(r["title"]), []).append(r)
    toks = {t: _tokens(t) for t in by_title}
    # 按 distinct 标题计 df：「同标题同源」的两条不算跨标题频次
    df = Counter()
    for t, ts in toks.items():
        df.update(ts)

    cands = [(g, c) for g, c in df.items() if c >= cfg["min_df"]]
    cands.sort(key=lambda x: (-x[1], -len(x[0]), x[0]))

    assigned: set[str] = set()
    out: list[dict] = []
    for g, c in cands:
        members_title = [t for t in by_title if g in toks[t] and t not in assigned]
        if len(members_title) < cfg["min_titles"]:
            continue
        members = [r for t in members_title for r in by_title[t]]
        sources = sorted({s for r in members for s in item_sources(r)})
        if len(sources) < cfg["min_sources"]:
            # 同源重复不是「跨源同题」：让更具体的词继续尝试
            continue
        assigned.update(members_title)
        out.append({
            "key": g,
            "label": g,
            "n_titles": len(members_title),
            "n_items": len(members),
            "n_sources": len(sources),
            "sources": sources,
            "samples": [by_title[t][0]["title"] for t in members_title[:3]],
            "urls": [r.get("url") for r in members if r.get("url")][:3],
            "titles": sorted(members_title),
            "engagement": sum(int(r.get("hot") or 0) for r in members),
        })
    out.sort(key=lambda c: (-c["n_sources"], -c["n_titles"], c["label"]))
    return out


def report(items: list, *, date: str | None = None, limit: int = 12,
           config: dict | None = None, pool_summary: dict | None = None) -> dict:
    """对给定规范记录聚类；调用方从 pool 读记录/摘要，本函数不碰文件。"""
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    items = items or []
    clusters = cluster(items, config)
    if pool_summary is None:
        pool_summary = {
            "items": len(items),
            "sources": sorted({s for item in items for s in item_sources(item)}),
            "source_status": {},
        }
    return {
        "ok": True,
        "date": d,
        "pool": pool_summary,
        "clusters": clusters[:limit],
        "n_cross_source": len(clusters),
    }


def render(rep: dict) -> str:
    if not rep.get("ok"):
        return f"[hot] {rep.get('reason')}"
    lines = [f"[hot] {rep['date']} 池 {rep['pool']['items']} 条 / "
             f"{rep['n_cross_source']} 个跨源簇（≥2 源）"]
    for c in rep["clusters"]:
        lines.append(f"  ● {c['label']}：{c['n_titles']} 条 / {c['n_sources']} 源 "
                     f"{'、'.join(c['sources'])} / 互动 {c['engagement']}")
    return "\n".join(lines)
