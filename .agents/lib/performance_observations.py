"""表现观察模块：`reports/performance.jsonl` 的行语义、写入与查询。

`reports/performance.jsonl` 里一行是一次**观察**（某次读回某篇平台作品）。磁盘上沿用
历史字段名：

- `date`：**观察日**（读回那天；`performance.py` 给列表里每篇作品都盖当天）
- `published_at`：平台发布时间（老数据里可能没有；它的日期才是文章的发布日期）
- `collected_at`：这次读回的时刻
- `ours`：是否本地成稿；`kind`：`article` / `weitoutiao`
- `gid`：平台唯一标识；`slug`：本地成稿 slug（匹配不到时为空）

旧读者曾各自按 `date` / `published_at` / `pub_date` 选行、各自去重，结果
`growth verify` 把旧文的读回算成今天成稿的覆盖，brief 又把同一篇列两遍。
这里把「观察日 vs 发布日」「每篇最新一次」「哪些行算我们的文章」收拢成一个模块：
`performance.py` 写，brief / verify / title-regression 只通过本模块读。
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

STORE_REL = Path("reports") / "performance.jsonl"
STATUS_REL = Path(".newsagg") / "performance-status.json"

# 100 是经验值：本号正常文章的展现量在 600–2000 之间，而「刚发布不到一天」的
# 那几篇是 7–9。取 100 把「还在补数据的窗口期」整段排除掉，又不会误伤任何一篇
# 已经跑起来的文章。它和源健康状况的 TTL 一样，是从数据分布里借来的常量。
MIN_SHOW_FOR_RATE = 100


def store_path(root: Path) -> Path:
    return Path(root) / STORE_REL


def status_path(root: Path) -> Path:
    return Path(root) / STATUS_REL


def read_rows(root: Path) -> list[dict]:
    """读全部观察行；坏行跳过，不因一行脏数据丢掉整段历史。"""
    path = store_path(root)
    if not path.exists():
        return []
    out: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def write_rows(root: Path, rows: list[dict]) -> None:
    """整表写回（先写临时文件再原子替换，避免半截 JSONL）。"""
    path = store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8",
    )
    tmp.replace(path)


def record_kind(rec: dict) -> str:
    """历史记录里的 `kind`；老记录没有这个字段，按 gid 位数回退。

    `reports/performance.jsonl` 是跨环境保留的入库文件，里面已经有修复前写下
    的记录（kind 缺失），而其中一条正是微头条。若只认新字段，那条微头条会继续
    留在基准序列里。
    """
    kind = rec.get("kind")
    if kind in ("article", "weitoutiao"):
        return kind
    gid = str(rec.get("gid") or "")
    if gid and len(gid) <= 17:
        return "weitoutiao"
    return "article"


def read_rate_of(metrics: dict) -> float | None:
    """按平台两个计数器算阅读率；算不出有意义的比率时返回 None。

    三种「算不出」：
    1. `showCount` 为 0/缺失 —— 没被展现，比率无定义（不是 0）。
    2. `showCount` 低于 `MIN_SHOW_FOR_RATE` —— 样本太小。
    3. 阅读数大于展现数 —— 两条计数不同步的窗口期（实测 120%）。

    两条写路径（浏览器拦截 / 纯 HTTP 列表）共用这一份实现。
    """
    show = metrics.get("showCount")
    read = metrics.get("readCount")
    if not show or read is None:
        return None
    if show < MIN_SHOW_FOR_RATE:
        return None
    rate = read / show
    if rate > 1.0:
        return None
    return rate


def _recency(rec: dict) -> tuple[str, str]:
    """同一篇文章的两次观察，哪次更新。"""
    return (str(rec.get("date") or ""), str(rec.get("collected_at") or ""))


def latest_per_article(records: list[dict], ours_only: bool = True) -> list[dict]:
    """每篇文章取最新一次观测，再按发布时间排序。"""
    latest: dict[str, dict] = {}
    for r in records:
        if ours_only and not r.get("ours"):
            continue
        # 微头条不算一篇（同一次发布动作的产物，标题与文章相同）。
        if record_kind(r) != "article":
            continue
        key = r.get("gid") or r.get("slug")
        if not key:
            continue
        prev = latest.get(key)
        if prev is None or _recency(r) > _recency(prev):
            latest[key] = r
    return sorted(latest.values(), key=lambda r: (str(r.get("published_at") or ""),
                                                 str(r.get("date") or "")))


def latest_articles(root: Path, *, ours_only: bool = True) -> list[dict]:
    """从存储读每篇最新一次观测（默认只算我们的文章）。"""
    return latest_per_article(read_rows(root), ours_only=ours_only)


def _published_on(rec: dict) -> str:
    """平台发布日；`pub_date` 只是旧读数留下的别名，从未被写出。"""
    return str(rec.get("published_at") or rec.get("pub_date") or "")[:10]


def rows_for_publication_date(root: Path, date: str, *, ours_only: bool = True) -> list[dict]:
    """发布日期 = date 的文章，每篇只取最新一次观测。

    brief ④ 段用它：同一篇不会在不同读回日出现两次，探针/未匹配作品不会混入。
    """
    picked = [r for r in read_rows(root) if _published_on(r) == date]
    return latest_per_article(picked, ours_only=ours_only)


def coverage(root: Path, date: str) -> dict:
    """日期 date 的每篇成稿是否都能在观察存储里找到。

    判据按**成稿 slug** 对齐，不看观察日：旧文的读回行不算今天成稿的覆盖。
    没有成稿时 covered=false（一天没产出不是「覆盖完成」）。
    """
    outs = sorted((Path(root) / "outputs").glob(f"{date}-*.md"))
    slugs = [md.stem for md in outs]
    series = latest_per_article(read_rows(root), ours_only=True)

    by_slug: dict[str, dict] = {}
    for row in series:
        slug = str(row.get("slug") or "")
        if not slug:
            continue
        prev = by_slug.get(slug)
        if prev is None or _recency(row) > _recency(prev):
            by_slug[slug] = row

    observed: list[dict] = []
    missing: list[str] = []
    for slug in slugs:
        row = by_slug.get(slug)
        if row is None:
            missing.append(slug)
        else:
            observed.append({
                "slug": slug,
                "collected_at": row.get("collected_at"),
                "published_at": row.get("published_at"),
                "read_rate": row.get("read_rate"),
            })
    return {
        "date": date,
        "articles_today": len(slugs),
        "observed": observed,
        "missing": missing,
        "covered": bool(slugs) and not missing,
    }


def _read_status(root: Path) -> dict | None:
    path = status_path(root)
    if not path.exists():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


def readback_summary(root: Path, date: str) -> dict:
    """简报 ④/⑤ 段需要的读回视图：状态、当天发布的文章行、未匹配项、cookie 到期。"""
    status = _read_status(root)
    return {
        "status": status,
        "rows": rows_for_publication_date(root, date),
        "unmatched": (status or {}).get("unmatched") or [],
        "cookie_expiry": (status or {}).get("cookie_expiry") or {},
    }


def evaluate(records: list[dict], *, window: int, coldstart: int,
             low_ratio: float, low_streak: int) -> dict:
    """对比自身基准，判断是否应降频。"""
    series = latest_per_article(records)
    evaluated = [r for r in series if r.get("read_rate") is not None]

    result: dict = {
        "articles_seen": len(series),
        "articles_evaluated": len(evaluated),
        "effective": {"window": window, "coldstart": coldstart,
                      "low_ratio": low_ratio, "low_streak": low_streak},
        "status": "ok",
        "baseline_read_rate": None,
        "threshold": None,
        "low_streak": 0,
    }

    if len(evaluated) < coldstart:
        result["status"] = "cold_start"
        result["note"] = (
            f"已评估 {len(evaluated)} 篇 < 冷启动豁免 {coldstart} 篇："
            "不建立基准、不判降频"
        )
        return result

    history = evaluated[:-1][-window:]
    if len(history) < 2:
        result["status"] = "cold_start"
        result["note"] = f"可用历史只有 {len(history)} 篇，不足以形成基准"
        return result

    baseline = statistics.median([r["read_rate"] for r in history])
    threshold = baseline * low_ratio

    streak = 0
    for r in reversed(evaluated):
        if _is_low(r["read_rate"], threshold):
            streak += 1
        else:
            break

    result.update({
        "baseline_read_rate": round(baseline, 6),
        "threshold": round(threshold, 6),
        "low_streak": streak,
        "history": [
            {"slug": r.get("slug"), "date": r.get("date"), "read_rate": r.get("read_rate"),
             "metrics": r.get("metrics")}
            for r in history
        ],
        "latest": {
            "slug": evaluated[-1].get("slug"),
            "title": evaluated[-1].get("title"),
            "date": evaluated[-1].get("date"),
            "read_rate": evaluated[-1].get("read_rate"),
            "metrics": evaluated[-1].get("metrics"),
        },
    })

    if streak >= low_streak:
        result["status"] = "downshift"
        result["reason"] = (
            f"连续 {streak} 篇阅读率低于自身基准的 {low_ratio:.0%}"
            f"（基准 {baseline:.4%}，阈值 {threshold:.4%}）"
        )
    return result


def _is_low(rate: float, threshold: float) -> bool:
    """基准为 0 时，`rate < threshold` 恒为假——那会让一串零阅读永远不触发降频。"""
    if threshold <= 0:
        return rate <= 0.0
    return rate < threshold


def merge_records(existing: list[dict], incoming: list[dict], *,
                  preserve_detail: bool = True) -> dict:
    """把本轮观察并入已有行：同一 `(观察日, gid)` 就地更新；返回三组行。"""
    by_key = {(str(r.get("date")), str(r.get("gid"))): i
              for i, r in enumerate(existing)}
    records = list(existing)
    new_records: list[dict] = []
    updated_records: list[dict] = []
    for raw in incoming:
        a = dict(raw)
        k = (str(a.get("date")), str(a.get("gid")))
        i = by_key.get(k)
        if i is None:
            by_key[k] = len(records)
            records.append(a)
            new_records.append(a)
            continue
        old = records[i]
        # 保留上一轮的 detail：离线复算或平台暂时 1003 时本轮拿不到，
        # 直接覆盖会把已经拿到的完读率/时长擦掉。
        if preserve_detail and not a.get("detail") and old.get("detail"):
            a["detail"] = old["detail"]
        if old != a:
            records[i] = a
            updated_records.append(a)
    return {"records": records, "new_records": new_records,
            "updated_records": updated_records}


def upsert(root: Path, incoming: list[dict], *, preserve_detail: bool = True,
           persist: bool = True) -> dict:
    """并入本轮观察；有变化才落盘。`persist=False` 用于 dry-run（只算不写）。"""
    merged = merge_records(read_rows(root), incoming, preserve_detail=preserve_detail)
    if persist and (merged["new_records"] or merged["updated_records"]):
        write_rows(root, merged["records"])
    return merged


__all__ = [
    "MIN_SHOW_FOR_RATE",
    "STORE_REL",
    "STATUS_REL",
    "coverage",
    "evaluate",
    "latest_articles",
    "latest_per_article",
    "merge_records",
    "read_rate_of",
    "read_rows",
    "readback_summary",
    "record_kind",
    "rows_for_publication_date",
    "status_path",
    "store_path",
    "upsert",
    "write_rows",
]
