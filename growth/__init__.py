"""NewsAgg 增长回路（2026-11-06 重构）。

唯一 KPI：CTR。唯一消费者：unittest（`tests/test_growth.py`）。
规则人类可读版见 `growth/RULES.md`，机读阈值见 `engine.CONFIG`。
"""
from .engine import (
    CONFIG,
    diagnose,
    score_title,
    score_topic,
    build_plan,
    review,
    load_performance,
    latest_per_article,
)
from . import craft  # 叙事观测镜（CRAFT.md）：只观察，不判定

__all__ = [
    "CONFIG",
    "diagnose",
    "score_title",
    "score_topic",
    "build_plan",
    "review",
    "load_performance",
    "latest_per_article",
    "craft",
]
