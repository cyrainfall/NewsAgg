# -*- coding: utf-8 -*-
"""last30days 的两种上游方言 → 规范选题信号（只做纯转换）。

两种方言：
- topic 研究：`results[]` 里的条目（`source` 是字符串，带 `cluster_id`/`published_at`）；
- discovery：`report.topics[]`（`sources[]` 是真实来源集合，带证据与 momentum）。

规范记录（一条选题信号）：
`id / title / desc / url / sources / hot / engagement / published_at / rank /
rank_total / query / cluster_id / relevance_score / origin`，discovery 另带
`evidence_urls / momentum / corroboration_count`。来源集合永远叫 `sources`，
不再有伪来源 `last30days-discovery`。

路径、读写、去重、source_status 合并都在 `growth.pool`；本模块不碰文件。
"""
from __future__ import annotations


def _engagement_points(eng) -> int:
    if not isinstance(eng, dict):
        return 0
    p = eng.get("points") or eng.get("likes") or eng.get("stars") or 0
    c = eng.get("comments") or eng.get("replies") or 0
    try:
        return int(p) + int(c)
    except (TypeError, ValueError):
        return 0


def _as_sources(value) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value if v]
    return []


def result_to_item(r: dict, index: int, total: int, query: str) -> dict | None:
    """一条 last30days result → 一条规范选题信号。"""
    if not isinstance(r, dict):
        return None
    title = (r.get("title") or "").strip()
    if not title:
        return None
    eng = r.get("engagement")
    eng = eng if isinstance(eng, dict) else {}
    return {
        "id": r.get("candidate_id") or r.get("url") or f"{query}#{index}",
        "title": title,
        "desc": (r.get("summary") or "")[:300],
        "url": r.get("url") or "",
        "sources": _as_sources(r.get("source")),
        "hot": _engagement_points(eng),
        "engagement": eng,
        "published_at": r.get("published_at") or "",
        "rank": index + 1,
        "rank_total": total,
        "query": query,
        "cluster_id": r.get("cluster"),
        "relevance_score": r.get("relevance_score"),
        "origin": "topic",
    }


def discovery_topics(raw: dict) -> list[dict]:
    """discover-pending.json → report.topics[]，每个话题一条规范信号。"""
    report = raw.get("report") if isinstance(raw, dict) else None
    report = report if isinstance(report, dict) else {}
    topics = report.get("topics")
    if not isinstance(topics, list):
        return []
    out = []
    for i, t in enumerate(topics):
        if not isinstance(t, dict):
            continue
        name = (t.get("name") or "").strip()
        if not name:
            continue
        eng = t.get("engagement_by_source")
        eng = eng if isinstance(eng, dict) else {}
        hot = 0
        for src_eng in eng.values():
            if isinstance(src_eng, dict):
                hot += int(src_eng.get("points") or 0) + int(src_eng.get("comments") or 0)
        urls = t.get("evidence_urls")
        urls = urls if isinstance(urls, list) else []
        out.append({
            "id": f"discover-{t.get('rank', i + 1)}",
            "title": name,
            "desc": (t.get("why_spiking") or "")[:300],
            "url": urls[0] if urls else "",
            "sources": _as_sources(t.get("sources")),
            "hot": hot,
            "engagement": eng,
            "published_at": t.get("published_at") or "",
            "rank": t.get("rank", i + 1),
            "rank_total": len(topics),
            "query": report.get("domain") or raw.get("domain") or "",
            "cluster_id": t.get("cluster_id"),
            "relevance_score": t.get("relevance_score"),
            "origin": "discovery",
            "evidence_urls": urls[:5],
            "momentum": t.get("momentum"),
            "corroboration_count": t.get("corroboration_count"),
        })
    return out


def convert(raw: dict, query: str | None = None) -> list[dict]:
    """把一份 last30days raw JSON 转成规范选题信号列表。"""
    if not isinstance(raw, dict):
        return []
    if isinstance(raw.get("report"), dict) and raw["report"].get("topics"):
        return discovery_topics(raw)
    results = raw.get("results")
    if not isinstance(results, list):
        return []
    q = query or raw.get("query") or raw.get("domain") or ""
    total = len(results)
    out = []
    for i, r in enumerate(results):
        item = result_to_item(r, i, total, q)
        if item:
            out.append(item)
    return out


__all__ = ["convert", "discovery_topics", "result_to_item"]
