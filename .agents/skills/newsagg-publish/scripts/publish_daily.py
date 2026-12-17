#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日自动发布：一条命令跑完「探针 + 长文」。

21:00 定时任务只调这一个入口，理由是无人值守下命令越多、越容易漏一步
（ADR-0038 的同一教训：编排器必须只有一个入口）。

顺序：

  1. **探针**（`publish_probe.py`）：队列存在就发；不存在就跳过并说明
     ——「今天没有探针计划」是合法结果，不是失败。
  2. **长文**（`publish.py`）：只有当天存在成稿 **且** 封面存在 **且** 今天
     还没发过长文时才发。没有成稿就跳过——本脚本**不写稿**，写稿是模型的事。

退出码：0 = 全部按预期完成（含"本来就没什么可发"）；1 = 有真失败。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import publish as pub  # noqa: E402

# Windows 控制台默认 GBK：子进程输出里的替换字符会让 print 直接抛
# UnicodeEncodeError，把一次「本来只是跳过」的运行变成崩溃。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

CST = pub.CST


def _run(cmd: list[str], timeout: int = 900) -> tuple[int, str, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def _parse(stdout: str) -> dict:
    """子脚本都打印 JSON；解析失败就把原文带回去，不假装成功。"""
    if "{" not in stdout:
        return {}
    try:
        return json.loads(stdout[stdout.find("{"):])
    except (json.JSONDecodeError, ValueError):
        return {}


def find_article(root: Path, date: str) -> tuple[str, Path] | None:
    """当天成稿 + 封面。返回 (slug, cover) 或 None。

    只认 `<date>-*.md`：跨日补发是显式动作（`--date`），不该被自动流程吞掉
    ——否则「今天没写稿」会被昨天的稿悄悄填上，账本与简报都会失真。
    """
    for md in sorted((root / "outputs").glob(f"{date}-*.md")):
        cover = root / "outputs" / "covers" / f"{md.stem}.png"
        if cover.exists():
            return md.stem, cover
    return None


_CARD_RE = re.compile(r"^\s*(?:card_file|card)\s*[:：]\s*([^\s]+\.md)\s*$", re.M)


def resolve_card(root: Path, date: str) -> dict:
    """找出今天这篇长文承接的是哪张观点卡（ADR-0037）。

    ## 为什么要在自动入口里解一次

    2026-11-10 实测：`publish_daily.py` 调 `publish.py` 时**从来没传过 `--card-file`**，
    于是账本里每一篇长文的 `card_file` 都是 null。后果有三层：

    1. 循环 C 无法把表现数据归因回卡（ADR-0037 的目的直接没了）；
    2. 同结构冷却失去依据——11-09 那篇「刚用过」在确定性判据里完全不可见；
    3. 谁在复用同一张卡，只能靠人回忆。

    判据顺序：先看 09:00 写的 `growth/data/card-<日期>.txt`（一行一个卡文件名），
    再退回 `plan-<日期>.md` 里 `card: xxx.md` 那一行。都找不到**不拦发布**——
    缺卡是记录问题，不是内容问题；但会把 `card_missing` 写进报告，
    未挂卡的文章另有冷却桶兜着（growth/engine.py 的 structure_cooldown）。
    """
    cards_dir = root / "knowledge" / "cards"
    if not cards_dir.exists():
        # 2026-12 重构：观点卡层已归档（archive/knowledge/cards），不挂卡也不告警。
        return {"file": None, "source": None, "warnings": []}
    candidates: list[tuple[str, str]] = []

    sidecar = root / "growth" / "data" / f"card-{date}.txt"
    if sidecar.exists():
        try:
            # utf-8-sig：09:00 侧写这份 sidecar 时可能带 BOM（2026-12-15 实测）。
            # 纯 utf-8 读进来会让文件名以 \ufeff 开头，`knowledge/cards/<name>`
            # 于是不存在，长文被记成 card_file=null —— 卡明明在，归因却断了。
            text = sidecar.read_text(encoding="utf-8-sig", errors="replace").strip()
        except OSError:
            text = ""
        for line in text.splitlines():
            name = line.strip().lstrip("-*").strip().lstrip("\ufeff").strip()
            if name.endswith(".md"):
                candidates.append((name, "card-<date>.txt"))
                break

    plan = root / "growth" / "data" / f"plan-{date}.md"
    if not candidates and plan.exists():
        try:
            text = plan.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        m = _CARD_RE.search(text)
        if m:
            candidates.append((m.group(1), f"plan-{date}.md"))

    warnings: list = []
    for name, source in candidates:
        path = cards_dir / name
        if path.exists():
            return {"file": name, "source": source, "warnings": warnings}
        warnings.append(f"{source} 指向的卡不存在：knowledge/cards/{name}")


    return {"file": None, "source": None, "warnings": warnings}


def bootstrap_env(root: Path, environ: dict | None = None) -> dict:
    """让「21:00 只跑这一条命令」在**任何** shell 下都成立。

    ## 两个真实踩过的坑（2026-11-09 实测）

    1. `publish_daily.py` 自己不读 `.env`。定时任务若不经 `set -a; . ./.env`，
       `NEWSAGG_PUBLISH_BACKEND` 就缺失 → 回落到 api 后端 → 本机读不到 Chrome
       cookie → 预检必报 `login_lost`，还会顺手把熔断踢起来。而 `.env` 的注释
       早就写着「定时任务由调度器直接拉起，不能依赖手动 export」——只是没人读它。
    2. `TEMP`/`TMP` 可能是 MSYS 风格（`/c/Users/...`）。Node 不认这种路径，
       Playwright 的 `mkdtemp` 直接 ENOENT，而错误会被归成 `login_lost`——
       一次纯路径问题被读成一次登录失效，排查方向全错。

    所以入口自己补：缺哪个键就从 `.env` 补（已存在的环境变量优先，不覆盖调度器
    显式设置的意图）；TEMP/TMP 不是可用路径就归一到 `<repo>/buildtmp`。
    只做配置补齐，不动任何判据、不绕任何闸门。
    """
    env = os.environ if environ is None else environ
    loaded: list = []
    notes: list = []

    env_file = root / ".env"
    if env_file.exists():
        try:
            text = env_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if not key or key in env:
                continue
            env[key] = value
            loaded.append(key)

    # ③ 登录态：browser 后端要求 INJECT=1 **且** FILE 有值（browser.js:88）。
    # `.env` 只设了 INJECT，漏了 FILE —— 那台机器上 Playwright 的持久化 profile
    # 不落盘，不注入 cookie 就等于每次都以未登录身份开浏览器。这里补默认路径。
    if str(env.get("NEWSAGG_COOKIE_INJECT") or "").strip() in ("1", "true", "True", "yes"):
        cookie = str(env.get("NEWSAGG_COOKIE_FILE") or "").strip()
        cookie_path = Path(cookie)
        if cookie and not cookie_path.is_absolute():
            cookie_path = root / cookie_path
        if not cookie or not cookie_path.exists():
            fallback = root / ".newsagg" / "toutiao-cookies.json"
            if fallback.exists():
                env["NEWSAGG_COOKIE_FILE"] = str(fallback)
                notes.append(f"NEWSAGG_COOKIE_FILE 缺失/不可用，回落到 {fallback}")

    tmp = (env.get("TEMP") or env.get("TMP") or "").strip()
    if (not tmp) or tmp.startswith("/") or not Path(tmp).exists():
        target = root / "buildtmp"
        try:
            target.mkdir(parents=True, exist_ok=True)
            env["TEMP"] = env["TMP"] = str(target)
            notes.append(f"TEMP/TMP 归一到 {target}（原值 {tmp!r} 不是 Node 可用的路径）")
        except OSError as exc:  # 建不出来就照实报，让上层去报环境失败
            notes.append(f"TEMP 目录不可用且无法创建 buildtmp：{exc}")

    return {"dotenv_keys": len(loaded), "loaded": loaded,
            "tmp": env.get("TMP"), "notes": notes}


def missing_article_report(date: str) -> dict:
    """当天没有成稿时的报告块：这是一种**失败**，不是一个合法的跳过。

    GROWTH.md 第 2 节（2026-11-12 用户指令）：长文必须每天一篇。09:00 必须产出
    `outputs/<日期>-*.md` + `outputs/covers/<slug>.png` + `growth/data/card-<日期>.txt`。
    21:00 只负责发「当天已存在」的稿，绝不在发布现场写稿——但「没有稿」必须报红，
    因为它的真实原因在上游（09:00 没跑/没写），不在这里。
    """
    return {
        "skipped": f"当天无成稿+封面（outputs/{date}-*.md + cover）",
        "missing": True,
        "required": True,
        "severity": "error",
        "how_to_fix": "21:00 任务需先产出 outputs/<日期>-*.md + cover；缺稿即红灯",
    }


def overall_ok(report: dict) -> bool:
    """整轮是否成功。

    三种「不是失败」的情形必须先被排除，否则闸门会天天误报：
    - 探针队列不存在（09:00 判定今天不做探针计划）；
    - 显式 --skip-probes / --skip-article；
    - 今天已发过长文（ADR-0014 每日 1 篇，这是成功）。
    而「长文缺稿」（`missing: True`）必须判失败——见 missing_article_report()。
    """
    ok = True
    for key in ("probes", "article"):
        part = report.get(key) or {}
        if part.get("missing"):
            ok = False
            continue
        if part.get("skipped"):
            continue
        if part.get("stage") == "input" and not part.get("queue_exists"):
            part["skipped"] = part.get("message") or "没有探针队列"
            continue
        if part.get("ok") is False:
            ok = False
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="每日自动发布：探针 + 长文")
    ap.add_argument("--date", default=None, help="内容日（默认今天 Asia/Shanghai）")
    ap.add_argument("--mode", choices=["dry-run", "publish"], default="publish",
                    help="默认 publish（这是自动发布入口）；dry-run 只存草稿")
    ap.add_argument("--max-probes", type=int, default=6)
    ap.add_argument("--skip-probes", action="store_true")
    ap.add_argument("--skip-article", action="store_true")
    ap.add_argument("--allow-daily-override", action="store_true")
    ap.add_argument("--daily-override-reason", default="")
    args = ap.parse_args()

    root = pub.repo_root()
    boot = bootstrap_env(root)
    date = args.date or datetime.now(CST).strftime("%Y-%m-%d")
    card = resolve_card(root, date)
    report: dict = {"date": date, "mode": args.mode,
                    "env": {"dotenv_keys": boot["dotenv_keys"], "notes": boot["notes"]},
                    "card": card, "probes": None, "article": None}

    # ── 1) 探针 ──
    if args.skip_probes:
        report["probes"] = {"skipped": "--skip-probes"}
    else:
        queue = root / "growth" / "data" / f"probes-{date}.json"
        cmd = [sys.executable, str(_SCRIPT_DIR / "publish_probe.py"),
               "--date", date, "--mode", args.mode,
               "--max-per-day", str(args.max_probes)]
        rc, out, err = _run(cmd)
        parsed = _parse(out)
        report["probes"] = parsed or {"ok": False, "rc": rc, "stdout_tail": out[-800:],
                                      "stderr_tail": err[-400:]}
        report["probes"]["rc"] = rc
        report["probes"]["queue_exists"] = queue.exists()

    # ── 2) 长文 ──
    if args.skip_article:
        report["article"] = {"skipped": "--skip-article"}
    else:
        found = find_article(root, date)
        if found is None:
            # 2026-11-12 用户指令：长文每天必须一篇。缺稿不再是「合法跳过」，
            # 而是**失败**——21:00 不写稿（写稿是 09:00 的事），但必须让这一天变红，
            # 否则空窗会连续发生而没人发现（11-10、11-11 就是这么连着的）。
            report["article"] = missing_article_report(date)
        elif args.mode == "publish" and not args.allow_daily_override \
                and pub.count_published_today(root / ".newsagg" / "publish-ledger.jsonl", date):
            report["article"] = {"skipped": "今天已发过长文（ADR-0014 每日 1 篇）"}
        else:
            slug, cover = found
            cmd = [sys.executable, str(_SCRIPT_DIR / "publish.py"),
                   "--slug", slug, "--cover", str(cover), "--mode", args.mode]
            # ADR-0037：把卡带下去，账本才有归因键（缺卡不拦发，只记 warning）。
            if card.get("file"):
                cmd += ["--card-file", str(card["file"])]
            if args.allow_daily_override:
                cmd += ["--allow-daily-override",
                        "--daily-override-reason", args.daily_override_reason or "（自动入口显式指定）"]
            rc, out, err = _run(cmd, timeout=1200)
            parsed = _parse(out)
            report["article"] = parsed or {"ok": False, "rc": rc, "stdout_tail": out[-800:],
                                           "stderr_tail": err[-400:]}
            report["article"]["rc"] = rc
            report["article"]["slug"] = slug

    ok = overall_ok(report)
    report["ok"] = ok
    # 落一份可读的报告：22:00 的回流任务与简报据此回答「今晚到底发了什么」，
    # 而不是靠会话记忆。`.newsagg/` 不入库，所以落 growth/data/（入仓可查）。
    out_path = root / "growth" / "data" / f"publish-{date}.json"
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    report["report_path"] = str(out_path)
    print(json.dumps(report, ensure_ascii=False, indent=2)[:6000])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())



