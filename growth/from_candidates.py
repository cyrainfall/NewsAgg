# -*- coding: utf-8 -*-
"""候选池 → 需求侧选题打分的桥。

`.newsagg/candidates/<date>.json` 是采集层的产物（items[] + hot_history），
`growth/engine.py::score_topic` 吃的是 {title, hot, climbing}。
没有这座桥，09:00 的定时任务只能拿 demo 假数据跑 plan——那正是
「记录了但没有消费者」的变体：计划看着有了，其实没接真实原料。

纯标准库，Python 3.9+。`python -m growth from-candidates [date]`。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .engine import CONFIG

CST = timezone(timedelta(hours=8))


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def candidates_path(date: str | None = None) -> Path:
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    return repo_root() / ".newsagg" / "candidates" / f"{d}.json"


def _rank_of(obs: dict):
    """取一次观测的上游位次刻度 `(rank-1)/(rank_total-1)`（ADR-0056 口径）。"""
    if not isinstance(obs, dict):
        return None
    r, rt = obs.get("rank"), obs.get("rank_total")
    if not isinstance(r, int) or not isinstance(rt, int) or rt <= 1:
        return None
    return (r - 1) / (rt - 1)


def is_climbing(item: dict) -> bool:
    """位次在往上走：末观测刻度比首观测低 0.10 以上（ADR-0056 的经验阈值）。

    没有 rank_total / 观测不足时返回 False，不拿池内名次冒充——
    那个错误在 ADR-0056 里被专门记过一次：池子缩水会把退步读成爬升。
    """
    hist = item.get("hot_history") or []
    if not isinstance(hist, list) or len(hist) < 2:
        return False
    first, last = _rank_of(hist[0]), _rank_of(hist[-1])
    if first is None or last is None:
        return False
    return (last - first) <= -0.10


def load_topics_from_items(items: list, limit: int = 60) -> list[dict]:
    """纯函数版：把 items[] 转成 score_topic 的输入。便于测试，也便于别处复用。"""
    if not isinstance(items, list):
        return []
    rows = []
    for it in items:
        if not isinstance(it, dict):
            continue
        title = (it.get("title") or "").strip()
        if not title:
            continue
        hot = it.get("hot")
        # hot 在采集层是量级差五个数量级的原始值（ADR-0056）。
        # score_topic 用它做 0~10 的时效加分，所以按「同一源内位次」映射，
        # 而不是把千万级原值丢进去——那会让所有条目都拿满时效分。
        rank = it.get("rank")
        rank_total = it.get("rank_total")
        if isinstance(rank, int) and isinstance(rank_total, int) and rank_total > 1:
            hot_score = round(10 * (1 - (rank - 1) / (rank_total - 1)), 1)
        else:
            hot_score = 0
        rows.append({
            "title": title,
            "source": it.get("source") or "",
            "hot": hot_score,
            "hot_raw": hot,
            "climbing": is_climbing(it),
        })
    rows.sort(key=lambda r: -r["hot"])
    return rows[:limit]


def load_topics(date: str | None = None, limit: int = 60) -> list[dict]:
    """把候选池转成 score_topic 的输入，按上游热度降序取前 N 条。

    只读、不落盘、不编造：title / hot / climbing 全部来自采集层真实字段。
    """
    path = candidates_path(date)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return load_topics_from_items(data.get("items") or [], limit)


def brief(date: str | None = None) -> dict:
    """给定时任务用的一句话摘要 + 真实选题（不打分，打分由调用方做）。"""
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    path = candidates_path(d)
    topics = load_topics(d)
    return {
        "date": d,
        "config_version": CONFIG.get("config_version"),
        "path": str(path),
        "exists": path.exists(),
        "n_items": len(topics),
        "n_climbing": sum(1 for t in topics if t["climbing"]),
        "topics": topics,
        "note": "hot 为同源位次映射的 0~10 分（不是原始 hot 值）；climbing 按 ADR-0056 位次刻度判定。",
    }


if __name__ == "__main__":
    import sys
    print(json.dumps(brief(sys.argv[1] if len(sys.argv) > 1 else None),
                     ensure_ascii=False, indent=2))
