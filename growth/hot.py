# -*- coding: utf-8 -*-
"""事件簇（event salience）：把「当天大家在讨论同一件事」数出来。

## 为什么需要它（ADR-0099）

`score_topic` 的四维（痛点/具体对象/可行动/时效）全部是「读者处境」语言，
而「当天最大的新闻」不是读者的处境，是公众的注意力。2026-11-13 实测：

    黄仁勋辞职       31 条去重标题 / 3 个源 / 36kr 榜一 + ithome 榜一
    score_topic     25~50 分，全部低于 55 门 → 一条都没进计划
    当天选中的两条   各 1 条、1 个源（零跨源验证）

也就是说：系统里已经有一个近乎完美的重要性代理（跨源同题簇），
但没有任何判据读它——`load_topics` 只用它做 top-60 截断，截完就扔；
`score_topic` 把它压成 0 或 1 分（`min(10, int(hot // 10))`，而 hot 已被
归一化成 0~10）。

本模块只做一件事：把候选池聚成事件簇，输出
`去重条数 / 覆盖源数 / 最高榜位 / 是否被 55 门拦掉 / plan 有没有提它`。

## 边界（这是观测镜，不是门）

- 不写 plan、不发内容、不进任何门、不改 `score_topic`。
- 阈值是**观测参数**（`DEFAULTS`），不是规则参数——Phase 2 观察够样本
  才会升成准入判据，届时才进 CONFIG 与 RULES.md。
- 聚类是确定性的：词频 + 贪心种子生长，不用 embedding、不用模型，
  同一份池子跑两次结果一字不差（可写回归测试，可复盘）。

## 为什么按「去重标题」数，而不是按条目数

2026-11-13 实测：41 条原始条目按标点归一化后只有 31 条不同标题——
ithome 把「即刻生效！黄仁勋辞去…」以不同榜位重复了 4 次。
直接 `len(items)` 会让一个站刷屏伪造出量级，所以一切计数先归一到标题。
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import from_candidates as fc
from .engine import CST, _norm_title, score_topic

# ── 观测参数（不是规则；Phase 2 才谈要不要升成门）──────────────────────
DEFAULTS = {
    "min_df": 4,            # 一个词组至少在几条不同标题里出现，才算「同题」候选
    "min_titles": 3,        # 簇小到这个程度没有观测价值
    "must_titles": 8,       # 准入测线①：去重标题数
    "must_sources": 2,      # 准入测线①的第二个条件：至少覆盖两个源
    "strong_sources": 3,    # 准入测线②：覆盖三个源即准入（不看条数）
    "require_niche": True,  # 赛道门槛：必须命中 niche 词，否则追热点会拖散垂直度
    "label_len": (2, 4),    # 候选词组长度（中文实体名多为 2~4 字）
}

# 通用词：会在很多标题里出现，但不指向任何一件具体的事。
# 这是语言事实，不是调参旋钮——所以写死在模块里，不进 CONFIG。
GENERIC_TERMS = {
    "今天", "昨天", "明天", "我们", "你们", "他们", "自己", "什么", "为什么",
    "怎么", "如何", "一个", "这个", "那个", "可以", "已经", "还是", "但是",
    "因为", "所以", "如果", "没有", "不是", "就是", "这样", "那样", "第一",
    "第二", "最新", "全部", "开始", "进行", "问题", "事情", "时候", "现在",
    "科技", "行业", "市场", "公司", "员工", "用户", "产品", "数据", "技术",
    "模型", "互联网", "人工智能", "程序员", "开发者", "工程师", "打工人",
    "大厂", "工资", "岗位", "工作", "公司", "老板", "职场", "招聘", "面试",
    "openai", "claude", "chatgpt", "gemini", "deepseek", "cursor",
    # 拉丁整词：它们在本赛道里等同标点（赛道词，不指向具体事件）
    "ai", "gpt", "llm", "api", "app", "ceo", "it", "ok", "www", "com",
    "html", "css", "js", "qa", "pc", "iphone", "app", "pro", "max",
    "agent", "agents", "mcp", "rag", "gpu", "cpu", "sdk", "ide", "vibecoding",
}

# 二字中文词歧义率太高：「发布 / 时代 / 程序 / 智能 / 开源」都是构词片段，
# 谁都能认领七八条不相关的标题。所以中文簇名要求 ≥3 字，二字实体走白名单。
TWO_CHAR_ENTITIES = {
    "苹果", "华为", "小米", "腾讯", "阿里", "百度", "字节", "美团", "京东",
    "滴滴", "快手", "推特", "谷歌", "微软", "高通", "索尼", "三星", "优步",
}

_CJK = re.compile(r"[\u4e00-\u9fff]")


_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")

# 词组尾巴上的功能词/动词：命中基本就是「实体 + 动词」的截断（黄仁勋辞 / 英伟达去），
# 不是实体本身。只对 ≥3 字生效——二字实体（华为 / 阿里）靠白名单兜住。
FRAGMENT_TAIL = set("辞去的了是在和与就都也还又把被让给对从到以而但并或及等说看做着过将要会"
                    "称发宣布告称")
_LATIN = re.compile(r"[a-z]{2,}")


def _grams(text: str, lo: int, hi: int):
    """滑动窗口取中文词组 + 整词取拉丁词。

    拉丁字母**不能**按窗口切：切成 2 字片段会产出「en / de / in / ge」这类
    伪实体，一个词能认领十几条不相关的标题（2026-11-13 首次跑就撞上了）。
    """
    for run in _CJK_RUN.findall(text):
        for size in range(lo, hi + 1):
            for i in range(len(run) - size + 1):
                yield run[i:i + size]
    for tok in _LATIN.findall(text):
        yield tok


def _demoted(cands: list, df) -> set:
    """同频次下被更长词组包含的，是片段：「据中心」⊂「数据中心」。

    不处理的话，短词会先认领标题（排序里短词优先），于是簇名变成半截词。
    """
    terms = {g for g, _ in cands}
    out = set()
    for g in terms:
        if len(g) < 2 or g in TWO_CHAR_ENTITIES:
            continue   # 白名单二字实体（华为/苹果）是实体本体，不是谁的片段
        for h in terms:
            if len(h) > len(g) and g in h and df[h] == df[g]:
                out.add(g)
                break
    return out


def _is_fragment(g: str) -> bool:
    """「黄仁勋辞」「英伟达去」这类尾巴是功能词的中文片段：不是实体本身。"""
    return bool(_CJK_RUN.fullmatch(g)) and len(g) >= 3 and g[-1] in FRAGMENT_TAIL


def _row_of(item: dict) -> dict:
    """把一条候选压成聚类要用的最小事实集（不做任何判断）。"""
    title = (item.get("title") or "").strip()
    return {
        "title": title,
        "norm": _norm_title(title),
        "source": item.get("source") or "",
        "rank": item.get("rank"),
        "rank_total": item.get("rank_total"),
        "hot": item.get("hot"),
        "niche": [w for w in (item.get("niche_hits") or []) if w],
        "first_seen": item.get("first_seen") or "",
        "url": item.get("url") or "",
    }


def _aggregate(members: list[dict]) -> dict:
    """一个簇的客观指标：全部是数出来的，没有一项是判断出来的。"""
    titles = sorted({m["norm"] for m in members})
    sources = sorted({m["source"] for m in members if m["source"]})
    ranked = [m for m in members
              if isinstance(m.get("rank"), int) and isinstance(m.get("rank_total"), int)
              and m["rank_total"] > 1]
    best = min(ranked, key=lambda m: (m["rank"], -m["rank_total"])) if ranked else None
    niche, seen = [], set()
    for m in members:
        for w in m["niche"]:
            if w not in seen:
                seen.add(w)
                niche.append(w)
    stamps = sorted(m["first_seen"] for m in members if m["first_seen"])
    # 代表标题：优先榜位最高的那条，其次最早出现的
    head = best["title"] if best else members[0]["title"]
    samples = [head]
    for m in members:
        if m["title"] not in samples:
            samples.append(m["title"])
        if len(samples) >= 3:
            break
    return {
        "n_titles": len(titles),
        "n_items": len(members),
        "n_sources": len(sources),
        "sources": sources,
        "best_rank": best["rank"] if best else None,
        "best_rank_total": best["rank_total"] if best else None,
        "best_source": best["source"] if best else None,
        "niche": niche,
        "first_seen": stamps[0] if stamps else None,
        "last_seen": stamps[-1] if stamps else None,
        "samples": samples,
        "urls": [m["url"] for m in members if m["url"]][:3],
        "titles": titles,
    }


def _label_of(members: list[dict], lo: int, hi: int) -> tuple[str, int, list]:
    """簇名 = 在该簇标题里出现最多的词组（同频取更长、再取字典序，保证确定性）。

    同时返回 top-3 词组——单看一个簇名会丢信息：`英伟达` 是当日最大簇，
    但真正的事件是 `黄仁勋`（同一簇里 31/35 条都提到他）。
    """
    df: Counter = Counter()
    for t in {m["norm"] for m in members}:
        df.update(set(_grams(t, lo, hi)))
    ranked = []
    for g, c in df.items():
        if g in GENERIC_TERMS or len(g) < lo:
            continue
        if _is_fragment(g):
            continue
        if _CJK_RUN.fullmatch(g) and len(g) == 2 and g not in TWO_CHAR_ENTITIES:
            continue
        ranked.append((c, 0 if g in TWO_CHAR_ENTITIES else 1, len(g), g))
    keep = [(c, w, ln, g) for c, w, ln, g in ranked if c >= 2]
    frag = _demoted([(g, c) for c, w, ln, g in keep],
                    {g: c for c, w, ln, g in keep})
    keep.sort(key=lambda x: (0 if x[3] not in frag else 1, -x[0], x[1], x[2], x[3]))
    ranked = keep
    if not ranked:
        return "", 0, []
    c0, _, _, g0 = ranked[0]
    # alt 只在「覆盖了本簇一半以上标题」的词里选：否则会混进「任英伟」这种半截词
    alts = [{"term": g, "titles": c} for c, _, _, g in ranked
            if c * 2 >= c0][:5]
    return g0, c0, alts


def cluster(items: list, config: dict | None = None) -> list[dict]:
    """把候选池聚成事件簇（贪心种子生长：词频高的词组先认领标题）。

    返回按 `n_titles` 降序的簇列表。每个标题只属于一个簇——先被认领的赢，
    因为候选词组已按 (跨标题频次↓, 长度↓, 字典序) 排过序。
    """
    cfg = {**DEFAULTS, **(config or {})}
    lo, hi = cfg["label_len"]
    rows = [_row_of(it) for it in (items or []) if isinstance(it, dict)]
    rows = [r for r in rows if r["norm"]]
    if not rows:
        return []

    by_norm: dict[str, list[dict]] = {}
    for r in rows:
        by_norm.setdefault(r["norm"], []).append(r)

    df: Counter = Counter()
    for t in by_norm:
        df.update(set(_grams(t, lo, hi)))
    cands = [(g, c) for g, c in df.items()
             if c >= cfg["min_df"] and g not in GENERIC_TERMS and not g.isdigit()]
    cands = [(g, c) for g, c in cands
             if not (_CJK_RUN.fullmatch(g) and len(g) == 2 and g not in TWO_CHAR_ENTITIES)
             and not _is_fragment(g)]
    frag = _demoted(cands, df)
    cands.sort(key=lambda x: (0 if x[0] not in frag else 1,
                              -x[1], 0 if x[0] in TWO_CHAR_ENTITIES else 1,
                              len(x[0]), x[0]))

    assigned: set[str] = set()
    out: list[dict] = []
    for g, c in cands:
        members_norm = [t for t in by_norm if g in t and t not in assigned]
        if len(members_norm) < cfg["min_titles"]:
            continue
        assigned.update(members_norm)
        members = [r for t in members_norm for r in by_norm[t]]
        label, label_df, alts = _label_of(members, lo, hi)
        agg = _aggregate(members)
        agg.update({"key": g, "label": label or g, "label_titles": label_df or c,
                    "alt_terms": alts})
        out.append(agg)

    # 剩下的散条：单条事件也算观测（它们是「没形成簇」的那一半）
    rest = [r for t, rs in by_norm.items() if t not in assigned for r in rs]
    rest_agg = _aggregate(rest) if rest else None

    out.sort(key=lambda x: (-x["n_titles"], x["label"]))
    for c_ in out:
        c_["is_rest"] = False

    # 散条：没形成簇的那一半。它是观测的对照项，不参与「应当覆盖」的判定。
    if rest_agg is not None:
        rest_agg.update({"key": "", "label": "（未成簇的散条）", "label_titles": 0,
                         "alt_terms": [], "is_rest": True})
        out.append(rest_agg)
    return out


_REPO = Path(__file__).resolve().parents[1]


def _plan_text(date: str | None) -> str:
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    plan = _REPO / "growth" / "data" / f"plan-{d}.md"
    try:
        return _norm_title(plan.read_text(encoding="utf-8"))
    except OSError:
        return ""


def verdicts(c: dict, plan_text: str, config: dict | None = None) -> dict:
    """给一个簇下三条**可复核**的观测结论（全是布尔，不是分数）。"""
    cfg = {**DEFAULTS, **(config or {})}
    if c.get("is_rest"):
        return {"niche_ok": bool(c["niche"]), "rule_a": False, "rule_b": False,
                "must_cover": False, "in_plan": True, "missed": False}
    niche_ok = bool(c["niche"]) or not cfg["require_niche"]
    rule_a = c["n_titles"] >= cfg["must_titles"] and c["n_sources"] >= cfg["must_sources"]
    rule_b = c["n_sources"] >= cfg["strong_sources"] and c["n_titles"] >= cfg["min_titles"]
    must = bool(niche_ok and (rule_a or rule_b))
    # 覆盖判定看整簇的词，不只看簇名：簇名可能是「英伟达」而计划里写的是「黄仁勋」。
    keys = {_norm_title(c["label"])}
    for t in (c.get("alt_terms") or [])[:5]:
        term = _norm_title(str(t.get("term") if isinstance(t, dict) else t))
        if term:
            keys.add(term)
    keys.discard("")
    in_plan = bool(plan_text) and any(k in plan_text for k in keys)
    return {
        "niche_ok": niche_ok,
        "rule_a": rule_a,
        "rule_b": rule_b,
        "must_cover": must,
        "in_plan": in_plan,
        "missed": bool(must and not in_plan),
    }


def report(date: str | None = None, limit: int = 8, config: dict | None = None) -> dict:
    """当天的事件簇观测报告（只读；不存在候选池时返回 ok:false，不抛异常）。"""
    cfg = {**DEFAULTS, **(config or {})}
    d = date or datetime.now(CST).strftime("%Y-%m-%d")
    path = fc.candidates_path(d)
    if not path.exists():
        return {"ok": False, "date": d, "reason": f"候选池不存在：{path}",
                "hint": "08:00/13:00/18:00 采集任务会生成它；不要改用假数据。"}
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("items") or []
    clusters = cluster(items, cfg)
    plan_text = _plan_text(d)

    rows, missed = [], []
    gate = cfg.get("gate")
    from .engine import CONFIG as _ENGINE_CONFIG
    gate = _ENGINE_CONFIG["topic_publish_gate"] if gate is None else gate
    for c in clusters:
        v = verdicts(c, plan_text, cfg)
        titles = c.get("titles") or []
        top = c["samples"][0] if c["samples"] else ""
        score = score_topic({"title": top, "hot": 9.0})
        passed = sum(1 for t in titles
                     if score_topic({"title": t, "hot": 9.0})["score"] >= gate)
        row = {**c, **v, "top_score": score["score"],
               "top_score_passed": score["passed"], "gate": gate,
               "n_gate_pass": passed}
        row.pop("titles", None)
        rows.append(row)
        if v["missed"]:
            missed.append({"label": c["label"], "n_titles": c["n_titles"],
                           "n_sources": c["n_sources"], "n_gate_pass": passed,
                           "samples": c["samples"][:2]})

    return {
        "ok": True,
        "date": d,
        "pool": {
            "path": str(path),
            "collected_at": raw.get("collected_at"),
            "items": len(items),
            "unique_titles": len({_norm_title((i.get("title") or "")) for i in items}),
            "sources": sorted({(i.get("source") or "") for i in items if i.get("source")}),
        },
        "params": cfg,
        "plan_exists": bool(plan_text),
        "clusters": rows[:limit],
        "must_cover_missed": missed,
        "note": "观测镜：不进任何门。must_cover 只是「按这三条测线应当被计划覆盖」的标记。",
    }


def shadow(days: int = 7, end: str | None = None, config: dict | None = None) -> dict:
    """连续多日的 shadow 汇总：一周里有几次 A 类事件、漏了几次。

    这是 ADR-0099 的验收工具——「要不要开自动补投」这个问题，只能用这几天的
    真实数字回答，不能用一天的印象回答。
    """
    from datetime import timedelta

    cfg = {**DEFAULTS, **(config or {})}
    end_d = (datetime.fromisoformat(end).date() if end
             else datetime.now(CST).date())
    rows = []
    for i in range(days - 1, -1, -1):
        d = (end_d - timedelta(days=i)).isoformat()
        if not fc.candidates_path(d).exists():
            rows.append({"date": d, "ok": False, "reason": "当日无候选池"})
            continue
        rep = report(d, limit=50, config=cfg)
        if not rep.get("ok"):
            rows.append({"date": d, "ok": False, "reason": rep.get("reason")})
            continue
        mc = [c for c in rep["clusters"] if c.get("must_cover")]
        rows.append({
            "date": d, "ok": True,
            "pool_items": rep["pool"]["items"],
            "unique_titles": rep["pool"]["unique_titles"],
            "plan_exists": rep.get("plan_exists"),
            "must_cover": len(mc),
            "covered": [c["label"] for c in mc if c.get("in_plan")],
            "missed": [{"label": c["label"], "n_titles": c["n_titles"],
                        "n_sources": c["n_sources"]} for c in mc if c.get("missed")],
        })

    with_pool = [r for r in rows if r["ok"]]
    total_must = sum(len(r["covered"]) + len(r["missed"]) for r in with_pool)
    total_missed = sum(len(r["missed"]) for r in with_pool)
    return {
        "ok": True,
        "days": days,
        "with_pool": len(with_pool),
        "days_with_must_cover": sum(1 for r in with_pool if r["must_cover"]),
        "total_must_cover": total_must,
        "total_missed": total_missed,
        "miss_rate": round(total_missed / total_must, 3) if total_must else None,
        "rows": rows,
        "note": "shadow：只统计，不驱动任何动作。miss_rate 用「簇」为单位，不是「条」。",
    }


def render(rep: dict) -> str:
    """一行一簇的人读版本（写进 plan 与简报用）。"""
    if not rep.get("ok"):
        return f"[hot] {rep.get('reason')}"
    lines = [f"[hot] {rep['date']} 池 {rep['pool']['items']} 条 / "
             f"{rep['pool']['unique_titles']} 个去重标题 / {len(rep['pool']['sources'])} 源"]
    for c in rep["clusters"]:
        flag = "●应覆盖" if c["must_cover"] else "○"
        seen = "已在计划" if c["in_plan"] else ("漏了" if c["missed"] else "—")
        alts = "/".join(t["term"] for t in (c.get("alt_terms") or [])[:3])
        lines.append(
            f"  {flag} {c['label']}（{alts}）：{c['n_titles']} 条去重 / {c['n_sources']} 源 / "
            f"最高榜位 {c['best_rank']}（{c['best_source']}）/ 选题分 {c['top_score']} "
            f"（过门 {c['n_gate_pass']} 条）/ {seen}")
    if rep["must_cover_missed"]:
        lines.append("  漏掉的：" + "、".join(m["label"] for m in rep["must_cover_missed"]))
    return "\n".join(lines)
