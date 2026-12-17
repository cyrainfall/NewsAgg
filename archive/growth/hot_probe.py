# -*- coding: utf-8 -*-
"""热点补投：把「未覆盖的 A 类事件」接进当晚的探针队列（ADR-0099 Phase 3）。

## 为什么走探针，不走长文

误准入的代价不对等：多写一条 80~200 字的微头条 = 一次廉价实验；漏掉当天
最大的新闻 = 一整天没有反应，而且**没有人会发现**（2026-11-13 那次就是）。
GROWTH.md 的第一条原则本来就是「探针便宜、放大昂贵」——所以新鲜、不确定、
可能爆也可能扑的判断，一律用最便宜的通道去接。长文仍按 09:00 的判断走。

## 三条硬约束（缺一条就不要这段代码）

1. **只追加，不改写**：09:00 定的条目一条不动，新条目带 `added_by: "hot"`。
2. **额度共享**：当天探针 ≤ `--max-per-day`（默认 6），和 09:00 那批同一个池子。
3. **权威校验只有一处**：写完后立刻调 `publish_probe.py --validate-only`，
   新增条目不在 `will_send` 里就**回滚**（把队列原文写回去）。
   本模块只做结构性预检（长度/主语/队列内去重），判定权不复制一份——
   ADR-0030「复用而不是复制」。

## 现在的位置

Phase 3 的**工具**，还没有接定时任务：ADR-0099 要求先跑满 5 天 shadow，
再决定要不要在 18:30 自动开闸。所以本模块默认 `--dry` 之外的写操作需要
显式 `--append`，且不会自己启动。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .claim import check_subject
from .engine import CST, _norm_title, score_title

DEFAULT_MAX_PER_DAY = 6
VALUE = ".agents/skills/newsagg-publish/scripts/publish_probe.py"

_NORM_RE = re.compile(r"[\s，。、：:；;！!？?「」『』“”‘’（）()\[\]【】\-—_·…]+")


def _repo(root) -> Path:
    return Path(root) if root else Path(__file__).resolve().parents[1]


def queue_path(date: str | None = None, root=None) -> Path:
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    return _repo(root) / "growth" / "data" / f"probes-{d}.json"


def load_queue(date: str | None = None, root=None) -> dict:
    """读队列原文（保留它的一切字段；本模块从不"整理"别人的文件）。"""
    p = queue_path(date, root)
    if not p.exists():
        return {"ok": False, "path": p, "reason": f"队列不存在：{p}",
                "raw": None, "data": {"date": date, "probes": []}}
    try:
        raw = p.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError) as exc:
        return {"ok": False, "path": p, "reason": f"队列读不了：{exc}",
                "raw": None, "data": {"date": date, "probes": []}}
    probes = data.get("probes")
    if not isinstance(probes, list):
        return {"ok": False, "path": p, "reason": "队列缺少 probes 数组",
                "raw": raw, "data": data}
    return {"ok": True, "path": p, "raw": raw, "data": data,
            "probes": [x for x in probes if isinstance(x, dict)]}


def quota(date: str | None = None, root=None, max_per_day: int = DEFAULT_MAX_PER_DAY) -> dict:
    q = load_queue(date, root)
    n = len(q["probes"])
    return {"n_current": n, "max_per_day": max_per_day,
            "room": max(0, max_per_day - n)}


def _check_item(it: dict, existing_norms: set[str]) -> tuple[list, list]:
    """结构预检。真正的判定权在 publish_probe.py（这里只挡明显不能发的）。"""
    problems, warns = [], []
    title = str(it.get("title") or "").strip()
    body = str(it.get("body") or "").strip()
    if not (2 <= len(title) <= 30):
        problems.append(f"title 长度 {len(title)}，需 2~30")
    if not (20 <= len(body) <= 2000):
        problems.append(f"body 长度 {len(body)}，需 20~2000")
    if _norm_title(title) in existing_norms:
        problems.append("标题与本队列已有条目重复")
    if title:
        try:
            s = score_title(title)
            if s.get("hard_fail"):
                problems.append("标题硬门：" + "；".join(s["hard_fail"]))
            elif not s.get("passed"):
                warns.append(f"打分 {s.get('score')} < 60（不是硬门，但偏低）")
        except Exception as exc:  # noqa: BLE001  打分器坏了不该静默放行
            problems.append(f"score_title 失败：{exc}")
        subj = check_subject(title)
        if not subj.get("ok"):
            problems.append("主语测试不过（ADR-0097）：" + str(subj.get("reason") or "标题里没有具体的人"))
    if body and not (80 <= len(body) <= 200):
        warns.append(f"正文 {len(body)} 字，偏离探针目标 80~200")
    return problems, warns


def pending(date: str | None = None, root=None, max_per_day: int = DEFAULT_MAX_PER_DAY,
            config: dict | None = None, report: dict | None = None) -> dict:
    """要补什么：未覆盖的 A 类事件 + 剩余额度。不写任何文件。

    `report` 可注入（测试用）：它默认由 `hot.report()` 现算，而那个函数总是读
    真实仓的候选池——注入点让本函数能在临时 root 上测。
    """
    from . import hot as hotmod

    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    q = load_queue(d, root)
    room = max(0, max_per_day - len(q["probes"]))
    rep = report if report is not None else hotmod.report(d, limit=8, config=config)
    if not rep.get("ok"):
        return {"ok": False, "date": d, "reason": rep.get("reason"),
                "room": room, "n_current": len(q["probes"])}

    seen = {_norm_title(str(p.get("title") or "")) for p in q["probes"]}
    missed = []
    for c in rep["clusters"]:
        if not c.get("must_cover"):
            continue
        key = _norm_title(c["label"])
        covered_in_queue = any(key and key in t for t in seen)
        missed.append({
            "label": c["label"],
            "n_titles": c["n_titles"], "n_sources": c["n_sources"],
            "best_rank": c["best_rank"], "best_source": c["best_source"],
            "samples": c["samples"][:3],
            "covered_in_queue": covered_in_queue,
        })
    todo = [m for m in missed if not m["covered_in_queue"]]
    return {
        "ok": True, "date": d,
        "queue": str(q["path"]), "n_current": len(q["probes"]),
        "room": room, "max_per_day": max_per_day,
        "must_cover": missed, "to_fill": todo[:room],
        "note": "只报不写。要写用 --append <file.json>，写完会被 publish_probe --validate-only 复核。",
    }


def _authoritative(date: str, root) -> dict:
    """调权威校验器（唯一判定权在 publish_probe.py，本模块不复制一份）。"""
    script = _repo(root) / VALUE
    if not script.exists():
        return {"ok": False, "reason": f"校验器不存在：{script}"}
    try:
        proc = subprocess.run([sys.executable, str(script), "--date", date, "--validate-only"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=180)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "reason": f"校验器调用失败：{exc}"}
    out = (proc.stdout or "").strip()
    dec = json.JSONDecoder()
    for i, ch in enumerate(out):
        if ch != "{":
            continue
        try:
            obj, _ = dec.raw_decode(out[i:])
        except ValueError:
            continue
        if isinstance(obj, dict):
            obj["_rc"] = proc.returncode
            return obj
    return {"ok": False, "reason": "校验器没有输出 JSON", "stdout_tail": out[-400:],
            "stderr_tail": (proc.stderr or "")[-400:]}


def append(items: list, date: str | None = None, root=None, dry: bool = False,
           validate: bool = True, max_per_day: int = DEFAULT_MAX_PER_DAY) -> dict:
    """把若干条探针追加进队列（只追加；写完用权威校验器复核，不过就回滚）。"""
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    q = load_queue(d, root)
    if not q["ok"]:
        return {"ok": False, "reason": q["reason"], "queue": str(q["path"])}

    existing = q["probes"]
    room = max(0, max_per_day - len(existing))
    norms = {_norm_title(str(p.get("title") or "")) for p in existing}
    accepted, rejected = [], []
    for raw in items or []:
        if not isinstance(raw, dict):
            rejected.append({"item": raw, "problems": ["不是对象"]})
            continue
        if len(accepted) >= room:
            rejected.append({"title": raw.get("title"), "problems": ["超出每日额度"]})
            continue
        problems, warns = _check_item(raw, norms)
        if problems:
            rejected.append({"title": raw.get("title"), "problems": problems, "warns": warns})
            continue
        norms.add(_norm_title(str(raw.get("title") or "")))
        accepted.append({"raw": raw, "warns": warns})

    if not accepted:
        return {"ok": False, "date": d, "reason": "没有可追加的条目",
                "rejected": rejected, "room": room, "n_current": len(existing)}

    start = len(existing)
    added, accepted_warns = [], []
    for i, a in enumerate(accepted, 1):
        raw = a["raw"]
        title = str(raw.get("title") or "").strip()
        score = raw.get("score")
        if not isinstance(score, int) or score <= 0:
            score = score_title(title).get("score", 0)   # 队列里的 score 要能对上打分器
        if a["warns"]:
            accepted_warns.append({"title": title, "warns": a["warns"]})
        added.append({
            "id": f"hp{i}",
            "pattern": str(raw.get("pattern") or "热点补投"),
            "topic": str(raw.get("topic") or ""),
            "title": str(raw.get("title") or "").strip(),
            "body": str(raw.get("body") or "").strip(),
            "score": int(score),
            "passed": True,
            "added_by": "hot",
        })

    data = dict(q["data"])
    data["probes"] = existing + added
    out = {"ok": True, "date": d, "dry": dry, "queue": str(q["path"]),
           "n_before": start, "n_after": len(data["probes"]),
           "added": [{k: v for k, v in a.items() if k != "body"} for a in added],
           "rejected": rejected, "accepted_warns": accepted_warns}

    if dry:
        out["note"] = "dry：没有写文件。"
        return out

    try:
        q["path"].write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8", newline="\n")
    except OSError as exc:
        return {"ok": False, "reason": f"写队列失败：{exc}", "queue": str(q["path"])}

    if not validate:
        out["validated"] = None
        return out

    v = _authoritative(d, root)
    ok_idx = {w.get("index") for w in (v.get("will_send") or []) if isinstance(w, dict)}
    mine = set(range(start + 1, start + 1 + len(added)))
    if not mine <= ok_idx:
        # 回滚：把原文写回去，一个字不改。
        try:
            if q["raw"] is not None:
                q["path"].write_text(q["raw"], encoding="utf-8", newline="\n")
            else:
                q["path"].unlink(missing_ok=True)
            rolled = True
        except OSError:
            rolled = False
        return {"ok": False, "date": d, "reason": "权威校验没过，已回滚",
                "rolled_back": rolled, "queue": str(q["path"]),
                "added_indexes": sorted(mine), "will_send_indexes": sorted(x for x in ok_idx if x),
                "validator": v}

    out["validated"] = {"will_send": sorted(x for x in ok_idx if x),
                        "skipped": v.get("skipped"), "ok": v.get("ok")}
    return out
