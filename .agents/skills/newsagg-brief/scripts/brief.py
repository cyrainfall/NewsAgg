#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""简报层（2026-12 重构版）：新五段式简报，写入 reports/<日期>.md。

它是看守（GitHub Action）的心跳文件：**无条件每日存在**，缺数据时也写。

新五段（路径不变，内容随新链路走）：
  ① 今日信号      —— last30days 跨源事件簇（≥2 源）
  ② 本篇          —— 今日成稿 slug / 标题
  ③ 发布结果      —— publish-<date>.json 的探针 + 长文结果
  ④ 表现读回      —— performance-status.json + performance.jsonl 最新快照
  ⑤ 需你介入      —— 红灯 / 失败 / 源降级

只读不写：所有字段来自运行产物；缺失时写「未产出」，不编造。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))


def repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def read_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _load_growth(root: Path):
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        from growth import hot, pool
        return hot, pool
    except Exception:
        return None, None


def _load_observations(root: Path):
    lib = root / ".agents" / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        import performance_observations
        return performance_observations
    except Exception:
        return None


def _read_perf(root: Path, date: str) -> dict:
    """读 performance-status.json 与当天发布文章的最新观测行。"""
    obs = _load_observations(root)
    if obs is None:
        return {"status": None, "rows": [], "unmatched": [], "cookie_expiry": {}}
    return obs.readback_summary(root, date)


def section_signal(root: Path, date: str) -> list[str]:
    out = ["## ① 今日信号", ""]
    hot, pool = _load_growth(root)
    if hot is None or pool is None:
        out += ["候选池不可用：growth.pool / growth.hot 不可用", ""]
        return out
    payload = pool.load(date, root=root)
    if payload is None:
        summary = pool.summary(date, root=root)
        out += [f"候选池不可用：{summary.get('reason')}", ""]
        return out
    summary = pool.summary(date, root=root)
    rep = hot.report(payload.get("items") or [], date=date, pool_summary=summary)
    cross = rep.get("clusters") or []
    out += [f"池 {summary.get('items', 0)} 条 / {rep.get('n_cross_source', 0)} 个跨源簇（≥2 源）"]
    if cross:
        for c in cross[:8]:
            out += [f"- **{c['label']}**（{c['n_titles']} 条 / {c['n_sources']} 源 "
                    f"{'、'.join(c['sources'])} / 互动 {c['engagement']}）"]
    else:
        out += ["- 今日无跨源簇（≥2 源）。"]
    out += [""]
    return out


def section_article(root: Path, date: str) -> list[str]:
    out = ["## ② 本篇", ""]
    outs = sorted((root / "outputs").glob(f"{date}-*.md"))
    if not outs:
        out += ["本日无成稿。", ""]
        return out
    for md in outs:
        title = ""
        try:
            title = md.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
        except (OSError, IndexError):
            pass
        cover = root / "outputs" / "covers" / f"{md.stem}.png"
        out += [f"- `{md.stem}`：{title}（封面：{'有' if cover.exists() else '缺'}）"]
    out += [""]
    return out


def section_publish(root: Path, date: str) -> list[str]:
    out = ["## ③ 发布结果", ""]
    rep = read_json(root / "growth" / "data" / f"publish-{date}.json")
    if not rep:
        out += ["publish-<今日>.json 未产出（21:00 发布任务未运行）。", ""]
        return out
    out += [f"- 整轮：ok={rep.get('ok')}（mode={rep.get('mode')}）"]
    # 旧报告（2026-12 重构前）仍有 probes/card 段；新报告只有长文，不再打印它们。
    if "probes" in rep:
        probes = rep.get("probes") or {}
        if probes.get("skipped"):
            out += [f"- 探针：跳过（{probes.get('skipped')}）"]
        else:
            out += [f"- 探针：sent {probes.get('sent', 0)} / failed {probes.get('failed', 0)}"]
    art = rep.get("article") or {}
    if art.get("missing"):
        out += [f"- 长文：**缺稿**（{art.get('skipped') or art.get('severity')}）"]
    elif art.get("skipped"):
        out += [f"- 长文：跳过（{art.get('skipped')}）"]
    else:
        out += [f"- 长文：{art.get('verdict') or art.get('status') or '（无 verdict）'} "
                f"slug={art.get('slug')}"]
    for w in (rep.get("card") or {}).get("warnings") or []:
        out += [f"- 卡警告：{w}"]
    out += [""]
    return out


def section_perf(root: Path, date: str) -> list[str]:
    out = ["## ④ 表现读回", ""]
    info = _read_perf(root, date)
    st = info["status"]
    if st:
        out += [f"- performance-status：ok={st.get('ok')} at={st.get('at')} "
                f"articles_on_platform={st.get('articles_on_platform')} "
                f"articles_matched={st.get('articles_matched')}"]
        parse = st.get("parse") or {}
        if parse.get("page_ignored") is not None:
            out += [f"- 分页：page_ignored={parse.get('page_ignored')}（服务端不认 offset 时重跑会看不到旧内容）"]
    else:
        out += ["- performance-status.json 未产出。"]
    rows = info["rows"]
    out += [f"- 今日发布内容的表现行：{len(rows)} 条"]
    for r in rows[:12]:
        title = str(r.get("title") or "")[:40].replace("\n", " ")
        m = r.get("metrics") or {}
        out += [f"  - {title}：展现 {m.get('showCount')} / 阅读 {m.get('readCount')} "
                f"({r.get('slug')})"]
    unmatched = info.get("unmatched") or []
    if unmatched:
        out += [f"- 平台未匹配本地的作品：{len(unmatched)} 条"]
    out += [""]
    return out


def section_actions(root: Path, date: str) -> list[str]:
    out = ["## ⑤ 需你介入的事项", ""]
    items: list[str] = []
    rep = read_json(root / "growth" / "data" / f"publish-{date}.json")
    if rep is None:
        items.append("21:00 发布任务没有产出 `publish-<今日>.json`——检查定时任务是否送达。")
    else:
        if not rep.get("ok"):
            items.append(f"21:00 整轮失败（ok=false）：{(rep.get('article') or {}).get('skipped') or '见 publish 报告'}。")
        art = rep.get("article") or {}
        if art.get("missing") or art.get("severity") == "error":
            items.append("长文缺稿（当天无成稿+封面）——写稿任务断了。")
    _, pool = _load_growth(root)
    if pool is None:
        items.append("候选池不可用：growth.pool 不可用。")
    else:
        summary = pool.summary(date, root=root)
        if not summary.get("ok"):
            items.append(f"候选池不存在：`.newsagg/candidates/{date}.json`——研究任务未产出。")
        else:
            bad = summary.get("source_problems") or {}
            if bad:
                items.append("源降级：" + "、".join(f"{k}={v}" for k, v in bad.items())
                             + "（免费源/未配置，不做修复动作，只报告）")
    st = read_json(root / ".newsagg" / "performance-status.json") or {}
    if st and not st.get("ok"):
        items.append("表现读回失败（performance-status.ok=false）：沿用旧快照，不熔断。")
    info = _read_perf(root, date)
    ce = info.get("cookie_expiry") or {}
    if ce.get("level") in ("expiring", "expired"):
        items.append(ce.get("message") or f"注入的 cookie 状态：{ce.get('level')}")
    if not items:
        items.append("无。")
    out += [f"- {i}" for i in items]
    out += [""]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="生成新五段式简报（心跳）")
    ap.add_argument("--date", default=None)
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args(argv)

    root = repo_root()
    now = datetime.now(CST)
    date = args.date or now.strftime("%Y-%m-%d")

    lines = [f"# NewsAgg 简报 {date}", ""]
    lines += section_signal(root, date)
    lines += section_article(root, date)
    lines += section_publish(root, date)
    lines += section_perf(root, date)
    lines += section_actions(root, date)
    lines += ["---", f"*生成于 {now.isoformat()} ｜ 时区 Asia/Shanghai*"]
    md = "\n".join(lines)

    if args.stdout:
        print(md)
        return 0
    out = root / "reports" / f"{date}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "date": date}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
