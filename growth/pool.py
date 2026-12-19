# -*- coding: utf-8 -*-
"""选题信号池（候选池）模块：`.newsagg/candidates/<date>.json` 的唯一所有者。

它拥有：路径（候选池 / raw 目录）、规范记录的形状、source_status 合并、raw 文件
枚举（含同名主题重跑的 `-raw-YYYY-MM-DD[-i].json` 后缀）、跨 raw 去重与合并、
以及给 brief / verify / hot 用的摘要查询。

两种上游方言由 `growth.adapter` 转成规范记录；`growth.hot` 只对规范记录做聚类。
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))
REPO = Path(__file__).resolve().parents[1]


def today() -> str:
    return datetime.now(CST).strftime("%Y-%m-%d")


def candidates_path(date: str | None = None, *, root: Path | None = None) -> Path:
    d = date or today()
    return Path(root or REPO) / ".newsagg" / "candidates" / f"{d}.json"


def raw_dir(date: str | None = None, *, root: Path | None = None) -> Path:
    d = date or today()
    return Path(root or REPO) / "growth" / "data" / "last30days" / d / "raw"


def raw_files(date: str | None = None, *, root: Path | None = None) -> list[Path]:
    """该日可供建池的 raw 文件：`*-raw*.json` + `discover-pending.json`。

    包含 last30days 同名主题重跑时产生的 `-raw-YYYY-MM-DD.json` /
    `-raw-YYYY-MM-DD-i.json`；排序固定，状态合并与去重不随调用顺序漂移。
    """
    sd = raw_dir(date, root=root)
    if not sd.exists():
        return []
    files = set(sd.glob("*-raw*.json"))
    pending = sd / "discover-pending.json"
    if pending.exists():
        files.add(pending)
    return sorted(files)


def item_sources(item: dict) -> list[str]:
    """一条规范记录的来源集合；兼容历史记录里的单个 `source` 字段。"""
    if not isinstance(item, dict):
        return []
    raw = item.get("sources")
    if isinstance(raw, (list, tuple, set)):
        return sorted({str(s) for s in raw if s})
    if isinstance(raw, str) and raw:
        return [raw]
    legacy = item.get("source")
    return [str(legacy)] if legacy else []


def _normalize_status(value) -> str:
    if isinstance(value, dict):
        value = value.get("state") or value.get("status") or "unknown"
    return str(value)


def merge_source_status(raws: list[dict]) -> dict:
    """确定性合并各 raw 的 source_status。

    优先级：ok > partial > no-results > 其余失败态（按传入 raw 顺序保留首个）。
    """
    merged: dict[str, str] = {}
    for raw in raws:
        raw = raw or {}
        ss = raw.get("source_status") or (raw.get("report") or {}).get("source_status") or {}
        if not isinstance(ss, dict):
            continue
        for src, value in ss.items():
            state = _normalize_status(value)
            prev = merged.get(src)
            if state == "ok":
                merged[src] = "ok"
            elif state == "partial":
                if prev != "ok":
                    merged[src] = "partial"
            elif state == "no-results":
                if prev not in ("ok", "partial"):
                    merged[src] = "no-results"
            else:
                if prev is None:
                    merged[src] = state
    return merged


def source_problems(source_status: dict | None) -> dict:
    """哪些源不应被当作正常：ok / no-results 之外都算（partial 仍是有问题）。"""
    return {k: v for k, v in (source_status or {}).items()
            if v not in ("ok", "no-results")}


def _query_of(raw: dict) -> str:
    return str(raw.get("query") or raw.get("domain")
               or (raw.get("report") or {}).get("domain") or "")


def _dedupe(items: list[dict]) -> list[dict]:
    """按 url（无 url 时 id）合并同一天的重复信号；来源取并集、hot 取最大。"""
    order: list[str] = []
    merged: dict[str, dict] = {}
    for raw in items:
        item = dict(raw)
        key = str(item.get("url") or item.get("id") or "")
        if not key:
            continue
        if key not in merged:
            merged[key] = item
            order.append(key)
            continue
        prev = merged[key]
        sources = sorted(set(item_sources(prev)) | set(item_sources(item)))
        keep = item if int(item.get("hot") or 0) > int(prev.get("hot") or 0) else prev
        other = prev if keep is item else item
        keep = dict(keep)
        keep["sources"] = sources
        for field in ("published_at", "cluster_id", "relevance_score", "desc", "url"):
            if not keep.get(field) and other.get(field):
                keep[field] = other[field]
        merged[key] = keep
    return [merged[k] for k in order]


def load(date: str | None = None, *, root: Path | None = None) -> dict | None:
    """读某日候选池；不存在或读不出来返回 None。"""
    path = candidates_path(date, root=root)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def summary(date: str | None = None, *, root: Path | None = None) -> dict:
    """池摘要：条目数、真实来源集合、状态与有问题的源。"""
    d = date or today()
    payload = load(d, root=root)
    if payload is None:
        return {"ok": False, "date": d,
                "reason": f"候选池不存在：{candidates_path(d, root=root)}"}
    items = payload.get("items") or []
    sources = sorted({s for item in items for s in item_sources(item)})
    status = payload.get("source_status") or {}
    return {
        "ok": True,
        "date": d,
        "items": len(items),
        "sources": sources,
        "source_status": status,
        "source_problems": source_problems(status),
    }


def build_candidates(raw_paths: list[Path], date: str | None = None, *,
                     root: Path | None = None) -> dict:
    """把若干 raw JSON 归一化、去重并写候选池；同时留档 raw 与 sources.json。"""
    from . import adapter

    d = date or today()
    paths = sorted(Path(p) for p in raw_paths)
    raws: list[dict] = []
    raw_items: list[dict] = []
    queries: list[str] = []
    for p in paths:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        raws.append(data)
        q = _query_of(data)
        if q and q not in queries:
            queries.append(q)
        raw_items.extend(adapter.convert(data))
    items = _dedupe(raw_items)

    rd = raw_dir(d, root=root)
    rd.mkdir(parents=True, exist_ok=True)
    for p in paths:
        try:
            shutil.copy2(p, rd / p.name)
        except OSError:
            pass
    status = merge_source_status(raws)
    (rd.parent / "sources.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

    payload = {
        "date": d,
        "collected_at": datetime.now(CST).isoformat(timespec="seconds"),
        "timezone": "Asia/Shanghai",
        "queries": queries,
        "items": items,
        "counts": {
            "fetched": len(raw_items),
            "kept": len(items),
            "kept_new": len(items),
        },
        "source_status": status,
    }
    cp = candidates_path(d, root=root)
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


__all__ = [
    "CST",
    "REPO",
    "build_candidates",
    "candidates_path",
    "item_sources",
    "load",
    "merge_source_status",
    "raw_dir",
    "raw_files",
    "source_problems",
    "summary",
    "today",
]
