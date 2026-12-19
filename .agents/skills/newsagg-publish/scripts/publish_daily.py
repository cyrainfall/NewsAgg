#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布日模块：把「今天这篇长文发出去了吗」收成一个接口。

21:00 定时任务只调这一个入口（探针/微头条与观点卡已随 2026-12 重构归档）：

    python .agents/skills/newsagg-publish/scripts/publish_daily.py --mode publish --date <今天>
    python .agents/skills/newsagg-publish/scripts/publish_daily.py --check-blocked

接口：

    run(date, mode="publish", *, root=None, publish_fn=None, environ=None) -> report
    check_blocked(*, root=None) -> {"blocked": bool, "reason": ..., "tripped_at": ...}

报告写到 `growth/data/publish-<date>.json`（publish）或
`publish-<date>-dry-run.json`（dry-run）；dry-run 不再覆盖当日真实发布报告。

红灯语义（用户 2026-12-19 确认）：publish 模式下只有「今天这篇已发布并反查成功」
与「今天已经发过长文（合法跳过、不重发）」算 ok=true；缺稿、缺封面、缺一级标题、
标题门拒绝、熔断、发布/反查失败、异常一律 ok=false。dry-run 的 ok 只表示草稿是否
保存成功。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import publish as pub  # noqa: E402
import publish_ledger as ledger_mod  # noqa: E402

# Windows 控制台默认 GBK：子进程输出里的替换字符会让 print 直接抛
# UnicodeEncodeError，把一次「本来只是跳过」的运行变成崩溃。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

CST = pub.CST


def repo_root() -> Path:
    return pub.repo_root()


def report_path(root: Path, date: str, mode: str) -> Path:
    """publish 与 dry-run 各写各的报告文件，演练不覆盖生产报告。"""
    name = (f"publish-{date}.json" if mode == "publish"
            else f"publish-{date}-dry-run.json")
    return root / "growth" / "data" / name


def find_article(root: Path, date: str) -> tuple[dict | None, str | None]:
    """当天成稿 + 封面。返回 ({"slug", "cover"}, None) 或 (None, 原因)。

    只认 `<date>-*.md`：跨日补发是显式动作（`--date`），不该被自动流程吞掉
    ——否则「今天没写稿」会被昨天的稿悄悄填上，账本与简报都会失真。
    """
    mds = sorted((root / "outputs").glob(f"{date}-*.md"))
    if not mds:
        return None, "no_article"
    for md in mds:
        cover = root / "outputs" / "covers" / f"{md.stem}.png"
        if cover.exists():
            return {"slug": md.stem, "cover": cover}, None
    return None, "no_cover"


def _missing_article(date: str, reason: str) -> dict:
    messages = {
        "no_article": f"当天无成稿：outputs/{date}-*.md",
        "no_cover": f"当天成稿缺封面：outputs/{date}-*.md 的 cover 不存在",
    }
    message = messages.get(reason, f"当天没有可发布的长文（{reason}）")
    return {
        "ok": False,
        "missing": True,
        "required": True,
        "severity": "error",
        "stage": "input",
        "reason": reason,
        "message": message,
        "skipped": message,
        "how_to_fix": "21:00 任务需先产出 outputs/<日期>-*.md + outputs/covers/<slug>.png；缺稿即红灯",
    }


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


def check_blocked(*, root: Path | None = None) -> dict:
    """熔断是否阻断今天的发布；只读 `breaker.json`，不写报告、不清熔断。"""
    root = Path(root) if root is not None else repo_root()
    st = pub.Breaker(root / ".newsagg" / "breaker.json").state()
    blocked = bool(st.get("tripped"))
    return {
        "blocked": blocked,
        "reason": st.get("reason") if blocked else None,
        "tripped_at": st.get("tripped_at") if blocked else None,
    }


def run(
    date: str,
    mode: str = "publish",
    *,
    root: Path | None = None,
    publish_fn=None,
    environ: dict | None = None,
) -> dict:
    """发布日期 D 的长文，返回并落盘发布报告。

    顺序是契约的一部分：publish 模式下先查账本（今天已发过长文 → 合法跳过），
    再找成稿+封面，最后调用发布内核。这样「已发过」不会因为当天成稿/封面文件
    已不在而被误报成缺稿。
    """
    if mode not in ("publish", "dry-run"):
        raise ValueError(f"未知 mode：{mode!r}（只接受 publish / dry-run）")
    root = Path(root) if root is not None else repo_root()
    publish_fn = publish_fn or pub.publish_article

    boot = bootstrap_env(root, environ)
    report: dict = {
        "date": date,
        "mode": mode,
        "env": {"dotenv_keys": boot["dotenv_keys"], "notes": boot["notes"]},
        "article": None,
        "ok": False,
    }

    def _finish() -> dict:
        out = report_path(root, date, mode)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    # 1) 今天已发过长文：合法跳过，不重发（也不要求成稿/封面此刻仍在）
    if mode == "publish":
        done = ledger_mod.published_articles(root, date)
        if done:
            report["article"] = {
                "skipped": "今天已发过长文（ADR-0014 每日 1 篇）",
                "slug": done[0].get("slug"),
                "published_today": [
                    {"slug": r.get("slug"), "at": r.get("at"),
                     "gid": r.get("gid"), "verdict": r.get("verdict")}
                    for r in done
                ],
            }
            report["ok"] = True
            return _finish()

    # 2) 找当天的成稿 + 封面
    found, reason = find_article(root, date)
    if not found:
        report["article"] = _missing_article(date, reason or "no_article")
        report["ok"] = False
        return _finish()

    # 3) 调用发布内核；异常也必须在发布报告里留下红灯，简报心跳不能丢
    slug = found["slug"]
    cover = found["cover"]
    try:
        result = publish_fn(slug, cover, mode=mode, root=root)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "stage": "exception", "slug": slug,
                  "message": f"{type(exc).__name__}: {exc}"}
    if not isinstance(result, dict):
        result = {"ok": False, "stage": "exception", "slug": slug,
                  "message": f"发布内核返回了非 dict：{type(result).__name__}"}
    else:
        result = dict(result)
        result.setdefault("slug", slug)
    report["article"] = result
    report["ok"] = bool(result.get("ok"))
    return _finish()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NewsAgg 发布日：发布今天这篇长文")
    ap.add_argument("--date", default=None, help="内容日（默认今天 Asia/Shanghai）")
    ap.add_argument("--mode", choices=["publish", "dry-run"], default="publish",
                    help="默认 publish；dry-run 只存草稿并写独立报告")
    ap.add_argument("--check-blocked", action="store_true",
                    help="只回答熔断是否阻断（退出 0，不写报告）")
    a = ap.parse_args(argv)
    date = a.date or datetime.now(CST).strftime("%Y-%m-%d")

    if a.check_blocked:
        print(json.dumps(check_blocked(), ensure_ascii=False, indent=2))
        return 0

    report = run(date, a.mode)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
