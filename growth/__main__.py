# -*- coding: utf-8 -*-
"""NewsAgg 新链路 CLI（2026-12 重构）。

    python -m growth adapter <raw.json> ... [--date D]   last30days → 候选池
    python -m growth hot [--date D] [--text]             跨源事件簇
    python -m growth verify --days 14                    验收统计（6ab）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))
REPO = Path(__file__).resolve().parents[1]


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


TEMPLATE_RE = re.compile(r"为什么反而|外包程序员|为啥先|为什么.*先")


def template_stats(outputs_dir: Path, days: int = 14) -> dict:
    """模板标题占比（6b 验收）：最近 days 天 outputs 里长文标题命中模板的比例。"""
    files = sorted(outputs_dir.glob("*.md"))
    picked = files[-days:] if days else files
    total, hit = 0, 0
    for f in picked:
        try:
            first = f.read_text(encoding="utf-8").splitlines()[0]
        except (OSError, IndexError):
            continue
        title = first.lstrip("# ").strip()
        total += 1
        if TEMPLATE_RE.search(title):
            hit += 1
    return {"files": total, "template_hits": hit,
            "template_ratio": round(hit / total, 3) if total else None}


def cross_source_stats(days: int = 14, end: datetime | None = None) -> dict:
    """6a 验收：每日跨源簇（≥2 源）数量的中位数。"""
    from . import hot as h
    end = end or datetime.now(CST)
    vals = []
    for i in range(days):
        d = (end - timedelta(days=i)).strftime("%Y-%m-%d")
        rep = h.report(d)
        if rep.get("ok"):
            vals.append(rep.get("n_cross_source", 0))
    vals.sort()
    med = vals[len(vals) // 2] if vals else None
    return {"days_with_pool": len(vals), "counts": vals,
            "median_cross_source": med}


def readback_coverage(date: str | None = None) -> dict:
    """6c 验收：当日成稿是否在 24h 内读回表现。"""
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    perf = REPO / "reports" / "performance.jsonl"
    if not perf.exists():
        return {"date": d, "ok": False, "reason": "performance.jsonl 不存在"}
    found = 0
    need = 0
    for line in perf.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("date") == d and r.get("ours") and r.get("kind") == "article":
            need += 1
    outs = list((REPO / "outputs").glob(f"{d}-*.md"))
    return {"date": d, "articles_today": len(outs), "performance_rows": need,
            "covered": need >= len(outs) and len(outs) > 0}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="growth", description="NewsAgg 新链路 CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("adapter", help="last30days raw JSON → 候选池")
    p.add_argument("raw", nargs="+")
    p.add_argument("--date", default=None)

    p = sub.add_parser("hot", help="事件簇（跨源同题）")
    p.add_argument("--date", default=None)
    p.add_argument("--limit", type=int, default=12)
    p.add_argument("--text", action="store_true")

    p = sub.add_parser("verify", help="验收统计（6abc）")
    p.add_argument("--days", type=int, default=14)

    a = ap.parse_args(argv)

    if a.cmd == "adapter":
        from . import adapter
        return adapter.main([*a.raw, "--date", a.date] if a.date else a.raw)
    if a.cmd == "hot":
        from . import hot
        rep = hot.report(a.date, limit=a.limit)
        print(hot.render(rep) if a.text else json.dumps(rep, ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "verify":
        _print({
            "cross_source": cross_source_stats(a.days),
            "templates": template_stats(REPO / "outputs", a.days),
            "readback_today": readback_coverage(),
        })
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
