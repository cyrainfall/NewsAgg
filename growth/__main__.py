# -*- coding: utf-8 -*-
"""NewsAgg 增长回路 CLI。

    python -m growth diagnose
    python -m growth score-title "标题"
    python -m growth score-topics <file.json>
    python -m growth plan [--topics <file.json>]
    python -m growth review
    python -m growth demo          # 不依赖真实数据，演示整条回路
    python -m growth craft <file>  # 叙事观测镜（只观察，不判定、不拦发）
    python -m growth craft-compare # 原稿 vs 作家视角重写稿的前后对照
    python -m growth craft-demo    # 演示观测镜读一篇真实成稿
    python -m growth hot           # 事件簇观测（ADR-0099）：只观测，不进任何门
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .engine import (CONFIG, CST, diagnose, score_title, score_topic, build_plan,
                     review, structure_cooldown)
from . import claim, craft, from_candidates, hot, hot_probe


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _demo_topics():
    """不依赖热榜也能跑通的示范候选（需求侧，非行业综述）。"""
    return [
        {"title": "被裁后投了 30 份简历没回音，问题出在 AI 经验那一栏", "hot": 9, "climbing": True},
        {"title": "老板要求用 AI 写周报，反而多加了 2 小时返工", "hot": 8, "climbing": True},
        {"title": "接外包的前端，这类单子的报价这半年被压了三成", "hot": 7},
        {"title": "AI 行业进入新阶段：模型格局全景观察", "hot": 10},  # 应被负信号压到不过门
        {"title": "Gemini 与 Claude 单价对比评测", "hot": 6},
    ]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="growth", description="NewsAgg 增长回路")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("diagnose", help="漏斗诊断")
    p = sub.add_parser("score-title", help="标题打分")
    p.add_argument("title")
    p = sub.add_parser("score-topics", help="需求侧选题打分")
    p.add_argument("file", nargs="?", default=None)
    p = sub.add_parser("plan", help="生成当日探针矩阵")
    p.add_argument("--topics", default=None)
    p = sub.add_parser("review", help="回流真实 CTR，产出明日改写")
    p.add_argument("--perf", default=None)
    sub.add_parser("demo", help="演示整条回路（不依赖真实数据）")
    # ── 叙事观测镜（CRAFT.md）：只观察，不判定 ──────────────────────
    p = sub.add_parser("craft", help="叙事观测镜：只输出观察，不评分、不拦发")
    p.add_argument("file", nargs="?", default=None,
                   help="markdown 稿件路径；省略则用一篇仓内真实成稿做演示")
    sub.add_parser("craft-compare", help="原稿 vs 作家视角重写稿：只报差值，不下结论")
    sub.add_parser("craft-demo", help="演示观测镜读一篇真实成稿")
    p = sub.add_parser("from-candidates", help="候选池 → 需求侧选题（定时任务用）")
    p.add_argument("date", nargs="?", default=None)
    p = sub.add_parser("cooldown", help="09:00 用：长文能不能写——同结构冷却 3 天")
    p.add_argument("--date", default=None, help="内容日（默认今天 Asia/Shanghai）")
    p.add_argument("--days", type=int, default=None,
                   help="冷却天数（默认 CONFIG.structure_cooldown_days=3）")
    p = sub.add_parser("daily-plan", help="09:00 用：真实候选池 → 打分 → 探针矩阵")
    p.add_argument("date", nargs="?", default=None)
    p = sub.add_parser("hot", help="观测：事件簇（当天大家在讨论什么，ADR-0099）")
    p.add_argument("--date", default=None, help="内容日（默认今天 Asia/Shanghai）")
    p.add_argument("--limit", type=int, default=8, help="最多输出几个簇")
    p.add_argument("--text", action="store_true", help="输出人读版本而不是 JSON")
    p = sub.add_parser("hot-probe",
                       help="热点补投：未覆盖的 A 类事件 → 探针队列（ADR-0099 Phase 3，默认只报不写）")
    p.add_argument("--date", default=None, help="内容日（默认今天 Asia/Shanghai）")
    p.add_argument("--append", default=None,
                   help="把 JSON 文件里的探针追加进队列（[{title,body,pattern,topic}]）")
    p.add_argument("--dry", action="store_true", help="只打印将要追加的内容，不写文件")
    p.add_argument("--max-per-day", type=int, default=6, help="当天探针总额度")
    p = sub.add_parser("hot-shadow", help="连续多日事件簇 shadow 汇总（ADR-0099 验收用）")
    p.add_argument("--days", type=int, default=7, help="看最近几天")
    p.add_argument("--end", default=None, help="截止日（默认今天）")
    p = sub.add_parser("check-claim",
                       help="写作前：内涵（反方句式）+ 主语测试（ADR-0097）")
    p.add_argument("--title", default=None,
                   help="标题：只跑主语测试（探针也用它）")
    p.add_argument("--text", default=None,
                   help="直接给一段内涵，判「反方/分歧/理由」三段是否齐")
    p.add_argument("--date", default=None,
                   help="内容日：校验 growth/data/plan-<日期>.md 的「判断」段")
    p.add_argument("--file", default=None, help="直接指定 plan 文件")

    a = ap.parse_args(argv)

    _REPO = Path(__file__).resolve().parents[1]
    _ORIG = _REPO / "outputs" / "2026-11-05-ai-takes-entry-level-jobs.md"
    _REWRITE = _REPO / "growth" / "data" / "craft-rewrite-2026-11-05.md"
    if a.cmd == "check-claim":
        if a.text is not None or a.title is not None:
            _print(claim.check_all(a.title or "", a.text))
        else:
            date = a.date or datetime.now(CST).strftime("%Y-%m-%d")
            path = Path(a.file) if a.file else (
                _REPO / "growth" / "data" / f"plan-{date}.md")
            r = claim.check_plan(path)
            r["date"] = date
            _print(r)
    elif a.cmd == "cooldown":
        _print(structure_cooldown(date=a.date, days=a.days))
    elif a.cmd == "hot":
        rep = hot.report(a.date, limit=a.limit)
        print(hot.render(rep) if a.text else json.dumps(rep, ensure_ascii=False, indent=2))
    elif a.cmd == "hot-shadow":
        _print(hot.shadow(days=a.days, end=a.end))
    elif a.cmd == "hot-probe":
        if a.append:
            payload = json.loads(Path(a.append).read_text(encoding="utf-8"))
            items = payload.get("probes") if isinstance(payload, dict) else payload
            _print(hot_probe.append(items or [], date=a.date, dry=a.dry,
                                    max_per_day=a.max_per_day))
        else:
            _print(hot_probe.pending(a.date, max_per_day=a.max_per_day))
    elif a.cmd == "from-candidates":
        _print(from_candidates.brief(a.date))
    elif a.cmd == "daily-plan":
        b = from_candidates.brief(a.date)
        topics = b["topics"]
        if not topics:
            _print({"ok": False, "reason": f"当日候选池不存在或为空：{b['path']}",
                    "hint": "08:00 采集任务会生成它；不要改用 demo 假数据。"})
        else:
            scored = sorted((score_topic(t) for t in topics), key=lambda x: -x["score"])
            plan = build_plan(topics, date=b["date"])
            # 事件簇（ADR-0099）：shadow 阶段只报告，不参与 picked/probes 的生成。
            # 它回答的是 score_topic 答不了的那个问题——「今天大家在讨论什么」。
            hr = hot.report(b["date"], limit=6)
            must = [{"label": c["label"], "alt_terms": [t["term"] for t in c["alt_terms"][:3]],
                     "n_titles": c["n_titles"], "n_sources": c["n_sources"],
                     "best_rank": c["best_rank"], "best_source": c["best_source"],
                     "samples": c["samples"][:2], "top_score": c["top_score"]}
                    for c in (hr.get("clusters") or []) if c.get("must_cover")]
            _print({
                "ok": True, "date": b["date"],
                "config_version": CONFIG.get("config_version"),
                "candidates": b["n_items"], "climbing": b["n_climbing"],
                "top_topics": scored[:6],
                "probes": plan["probes"],
                "hot": {
                    "ok": hr.get("ok", False),
                    "must_cover": must,
                    "clusters": (hr.get("clusters") or [])[:5],
                    "note": "观测：不进任何门。must_cover 是「按测线应当被计划覆盖」的标记，"
                            "shadow 阶段不改 probes；09:00 必须把它写进 plan 并说明覆盖与否。",
                },
                "stop_rule": plan["stop_rule"],
            })
    elif a.cmd == "craft":
        path = Path(a.file) if a.file else _ORIG
        _print(craft.observe(craft.load(path)))
    elif a.cmd == "craft-compare":
        _print(craft.compare(craft.load(_ORIG), craft.load(_REWRITE)))
    elif a.cmd == "craft-demo":
        o = craft.observe(craft.load(_ORIG))
        print("=== 观测镜（只观察，不评分）===")
        print("稿子：", o["title"])
        print("可见画面 %d 处 / 感官 %d 处 / 在场帧 %d 处 / 批注员 %d 处"
              % (o["scene_hits"], o["sense_hits"], o["embodied_frames"],
                 o["annotator_self_hits"]))
        if o["embodied_frame_samples"]:
            print("在场帧样例：")
            for s in o["embodied_frame_samples"][:3]:
                print("  ·", s)
        print("段落节奏 CV %.3f，单句成段 %d 处，收尾形态 %s"
              % (o["paragraph_char_cv"], o["one_sentence_paragraphs"],
                 "、".join(o["ending_shape"])))
        print("提醒（问题，不是判定）：")
        for r in o["reminders"]:
            print("  -", r)
        print("\n对照重写稿：python -m growth craft-compare")
    elif a.cmd == "diagnose":
        _print(diagnose())
    elif a.cmd == "score-title":
        _print(score_title(a.title))
    elif a.cmd == "score-topics":
        topics = json.loads(Path(a.file).read_text(encoding="utf-8")) if a.file else _demo_topics()
        _print(sorted((score_topic(t) for t in topics), key=lambda x: -x["score"]))
    elif a.cmd == "plan":
        topics = json.loads(Path(a.topics).read_text(encoding="utf-8")) if a.topics else _demo_topics()
        _print(build_plan(topics))
    elif a.cmd == "review":
        _print(review(a.perf))
    elif a.cmd == "demo":
        print("=== 1) 基线漏斗 ===")
        _print(diagnose())
        print("=== 2) 标题打分：旧稿 vs 新规则 ===")
        for t in [
            "Meta 开源 8160 亿参数模型：模型免费，运维不免费",
            "想靠 AI 做副业的人：年入 10 万美元的只有 2.4%",
            "被裁后我把简历里的「AI 经验」删了，面试反而多了 3 个",
            "打工人用 Cursor，为啥有人省了 2 小时？",
        ]:
            r = score_title(t)
            print(f"  {r['score']:3d}  {'PASS' if r['passed'] else 'FAIL':4s}  {t}"
                  + (f"  [硬门: {'; '.join(r['hard_fail'])}]" if r["hard_fail"] else ""))
        print("=== 3) 需求侧选题打分 ===")
        for s in sorted((score_topic(t) for t in _demo_topics()), key=lambda x: -x["score"]):
            print(f"  {s['score']:3d}  {'PASS' if s['passed'] else 'FAIL':4s}  {s['title']}")
        print("=== 4) 当日探针矩阵 ===")
        pl = build_plan(_demo_topics())
        for p in pl["probes"]:
            print(f"  [{p['pattern']}] {p['score']:3d} {'PASS' if p['passed'] else 'FAIL':4s}  {p['title']}")
        print("=== 5) 回流（真实表现）===")
        rv = review()
        print("  赢家:", len(rv["winners"]), "停投:", len(rv["losers"]),
              "大池信号:", len(rv["big_pool_signals"]))
        print("  明日改写:", rv["tomorrow_rewrite"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
