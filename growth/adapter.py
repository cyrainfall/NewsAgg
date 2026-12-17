# -*- coding: utf-8 -*-
"""last30days → NewsAgg 候选池（数据契约保持 `.newsagg/candidates/<date>.json`）。

职责边界：
- 只做**确定性转换**：把 last30days 的 raw JSON 结果映射成候选池 `items[]`。
- 不做任何写作/判断：选哪条话题写、怎么写，由 21:00 的 agent 完成。
- 原始产物原样保存在 `growth/data/last30days/<date>/raw/`，供查证。

输入（任选其一）：
- topic 研究：`last30days.py "<topic>" --emit=json --save-dir ...`
  输出 JSON 顶层有 `results[]`（title/source/url/engagement/published_at/...）
  和 `clusters[]`、`source_status{}`。
- 发现（--discover）：结果可能是 `Nothing solid this window`（results 为空）。

用法：
    python -m growth adapter <raw.json> [<raw2.json> ...] --date 2026-12-17
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def candidates_path(date: str | None = None) -> Path:
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    return repo_root() / ".newsagg" / "candidates" / f"{d}.json"


def raw_dir(date: str | None = None) -> Path:
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    return repo_root() / "growth" / "data" / "last30days" / d / "raw"


def _engagement_points(eng) -> int:
    if not isinstance(eng, dict):
        return 0
    p = eng.get("points") or eng.get("likes") or eng.get("stars") or 0
    c = eng.get("comments") or eng.get("replies") or 0
    try:
        return int(p) + int(c)
    except (TypeError, ValueError):
        return 0


def result_to_item(r: dict, index: int, total: int, query: str) -> dict | None:
    """一条 last30days result → 一条 candidates item。"""
    if not isinstance(r, dict):
        return None
    title = (r.get("title") or "").strip()
    if not title:
        return None
    eng = r.get("engagement") or {}
    return {
        "source": r.get("source") or "last30days",
        "id": r.get("candidate_id") or r.get("url") or f"{query}#{index}",
        "title": title,
        "desc": (r.get("summary") or "")[:300],
        "hot": _engagement_points(eng),
        "engagement": eng if isinstance(eng, dict) else {},
        "url": r.get("url") or "",
        "cover": "",
        "rank": index + 1,
        "rank_total": total,
        "shape": "last30days",
        "niche_hits": [],
        "cluster_id": r.get("cluster"),
        "topic_query": query,
        "relevance_score": r.get("relevance_score"),
        "published_at": r.get("published_at") or "",
        "first_seen": r.get("published_at") or "",
        "hot_history": [],
        "seen_in_last_run": True,
    }


def _discovery_topics(raw: dict) -> list[dict]:
    """discover-pending.json → topics[]（每个话题一个条目）。"""
    report = raw.get("report") or {}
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
        eng = t.get("engagement_by_source") or {}
        hot = 0
        for src_eng in eng.values():
            if isinstance(src_eng, dict):
                hot += int(src_eng.get("points") or 0) + int(src_eng.get("comments") or 0)
        urls = t.get("evidence_urls") or []
        out.append({
            "source": "last30days-discovery",
            "id": f"discover-{t.get('rank', i + 1)}",
            "title": name,
            "desc": (t.get("why_spiking") or "")[:300],
            "hot": hot,
            "engagement": eng if isinstance(eng, dict) else {},
            "url": urls[0] if urls else "",
            "cover": "",
            "rank": t.get("rank", i + 1),
            "rank_total": len(topics),
            "shape": "last30days-discovery",
            "niche_hits": [],
            "topic_query": report.get("domain") or raw.get("domain") or "",
            "sources": t.get("sources") or [],
            "momentum": t.get("momentum"),
            "evidence_urls": urls[:5],
            "corroboration_count": t.get("corroboration_count"),
            "first_seen": raw.get("generated_at") or "",
            "hot_history": [],
            "seen_in_last_run": True,
        })
    return out


def convert(raw: dict, query: str | None = None) -> list[dict]:
    """把一份 last30days raw JSON 里的 results[] 全量映射成 items[]。"""
    if not isinstance(raw, dict):
        return []
    # discover-pending.json（discovery 协议）：话题在 report.topics
    if isinstance(raw.get("report"), dict) and raw["report"].get("topics"):
        return _discovery_topics(raw)
    results = raw.get("results")
    if not isinstance(results, list):
        return []
    q = query or raw.get("query") or raw.get("domain") or ""
    total = len(results)
    out = []
    for i, r in enumerate(results):
        it = result_to_item(r, i, total, q)
        if it:
            out.append(it)
    return out


def source_status(raws: list[dict]) -> dict:
    """合并各 raw 里的 source_status：ok / no-results / 其他失败态。"""
    merged: dict[str, str] = {}
    for raw in raws:
        ss = (raw or {}).get("source_status") or ((raw or {}).get("report") or {}).get("source_status") or {}
        if not isinstance(ss, dict):
            continue
        for src, state in ss.items():
            if isinstance(state, dict):
                state = state.get("state") or state.get("status") or "unknown"
            state = str(state)
            # 同一源在不同 query 下状态可能不同：ok 优先，否则保留首个非 ok 状态
            if merged.get(src) == "ok":
                continue
            merged[src] = state
    return merged


def build_candidates(raw_paths: list[Path], date: str | None = None) -> dict:
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    raws, items, queries = [], [], []
    for p in raw_paths:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
        raws.append(data)
        queries.append(data.get("query") or data.get("domain") or "")
        items.extend(convert(data))

    # 原始产物留档
    rd = raw_dir(d)
    rd.mkdir(parents=True, exist_ok=True)
    for p in raw_paths:
        try:
            shutil.copy2(p, rd / Path(p).name)
        except OSError:
            pass
    (rd.parent / "sources.json").write_text(
        json.dumps(source_status(raws), ensure_ascii=False, indent=2), encoding="utf-8")

    now = datetime.now(CST).isoformat(timespec="seconds")
    payload = {
        "date": d,
        "collected_at": now,
        "timezone": "Asia/Shanghai",
        "shape": "last30days",
        "queries": [q for q in queries if q],
        "items": items,
        "counts": {
            "fetched": len(items),
            "kept": len(items),
            "kept_new": len(items),
        },
        "source_status": source_status(raws),
    }
    cp = candidates_path(d)
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="last30days raw → 候选池")
    ap.add_argument("raw", nargs="+", help="last30days raw JSON 文件（topic 研究）")
    ap.add_argument("--date", default=None)
    a = ap.parse_args(argv)
    payload = build_candidates([Path(x) for x in a.raw], a.date)
    print(json.dumps({
        "ok": True,
        "date": payload["date"],
        "items": len(payload["items"]),
        "queries": payload["queries"],
        "source_status": payload["source_status"],
        "path": str(candidates_path(payload["date"])),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
