#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微头条探针发布层：把 `growth/data/probes-<日期>.json` 里的探针发出去。

## 为什么需要这一层

GROWTH.md 的新架构是「每天 4~6 条微头条探针，读回真实 CTR，赢家扩写长文」。
在此之前，**没有任何自动化在发探针**：09:00 只产出计划，22:00 只读数据，
`probes_sent_in_window` 恒为空——回路断在「发」这一环。本脚本补的就是它。

## 与 publish.py 的关系

不是另一套发布逻辑。安全门、串行锁、登录预检、反查判据、账本写入**全部复用**
`publish.py`（ADR-0030 要求整个账号的浏览器命令共用一把锁；复制一份就是两把
互不感知的锁 = 没有串行）。这里只多两件事：

1. **微头条没有标题字段**——标题是正文第一行。所以标题硬门（`platforms/title-rules.md`
   + growth 两条实测硬门）在**发送前**逐条校验，过不了的**跳过该条**而不是整批失败。
2. **一条命令只发一条**——探针是 A/B 实验，必须逐条有独立 verdict 与 gid，
   否则读回时数不出「哪条赢了」。

## 闸门（顺序与 publish.py 一致）

  0   熔断（`.newsagg/breaker.json`）
  0.5 每日探针额度（账本里今天已发的微头条条数 ≥ --max-per-day）
  1   队列存在 + 每条标题/正文合法（不合法的跳过，不拦整批）
  1b  去重（同标题或同正文已发过 → 跳过，重跑不重复灌水）
  2   内存预检
  3   登录预检（browser，只读）
  4   逐条发布（`toutiao-ops publish weitoutiao`）
  5   反查（`content list --type weitoutiao` 读回正文/标题，记 gid）

用法：
    python .agents/skills/newsagg-publish/scripts/publish_probe.py --date 2026-11-08
    python .agents/skills/newsagg-publish/scripts/publish_probe.py --mode publish
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import publish as pub  # noqa: E402  复用闸门/锁/预检/账本，见上文

# Windows 控制台默认 GBK：toutiao-ops 输出里的替换字符会让 print 抛
# UnicodeEncodeError。这里统一按 UTF-8 输出，宁可有乱码也不能崩在打印上。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

CST = pub.CST
ledger_mod = pub.ledger_mod

# 微头条正文的硬边界。下限防止"空探针"占额度；上限按平台单条限制留余量。
MIN_BODY = 20
MAX_BODY = 2000
# 默认每日探针额度：GROWTH.md 第 2 节「每日 4~6 条」。
DEFAULT_MAX_PER_DAY = 6
# 只有这些 verdict 意味着「这段文字真的活着在平台上」，才准进重集合。
# draft_saved / draft_failed / publish_failed / login_lost / *_needs_review 都不算：
# 09:00 的 dry-run 自检会在平台上留草稿（ADR-0032），把它当「已发过」会让
# 21:00 的真发被自己的草稿挡死（2026-11-12、11-13 连续两天探针 0 条真发，ADR-0098）。
LIVE_VERDICTS = frozenset({"title_found", "title_found:reviewing"})

_NORM_RE = re.compile(r"[\s，。、：:；;！!？?「」『』“”‘’（）()\[\]【】\-—_·…]+")


def _norm(text: str) -> str:
    return _NORM_RE.sub("", (text or "").strip()).lower()


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _out(obj: dict, code: int = 0) -> int:
    print(json.dumps(obj, ensure_ascii=False, indent=2)[:4000])
    return code


# ── 队列读取与校验 ──────────────────────────────────────────────────────

def load_queue(path: Path) -> dict:
    """读探针队列。坏文件不是"没有探针"——两者必须能分开报。"""
    if not path.exists():
        return {"ok": False, "reason": f"队列不存在：{path}"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError) as exc:
        return {"ok": False, "reason": f"队列不是合法 JSON：{exc}"}
    if not isinstance(data, dict):
        return {"ok": False, "reason": "队列顶层必须是对象"}
    probes = data.get("probes")
    if not isinstance(probes, list):
        return {"ok": False, "reason": "队列缺少 probes 数组"}
    return {"ok": True, "date": str(data.get("date") or ""), "probes": probes,
            "stop_rule": data.get("stop_rule")}


def classify_probe(probe: dict, rules: dict, tr, growth_engine: bool = True) -> dict:
    """单条探针的合法性。返回 {'ok': bool, 'problems': [...]}。

    标题硬门与文章同源（`platforms/title-rules.md` + growth 两条实测硬门）：
    探针是标题实验，带病上线只会把"这个句式不行"读成噪音。
    """
    problems: list[str] = []
    title = str(probe.get("title") or "").strip()
    body = str(probe.get("body") or "").strip()
    if not title:
        problems.append("缺少 title")
    else:
        lo, hi = rules.get("min_len") or 2, rules.get("max_len") or 30
        n = len(title)
        if n < lo or n > hi:
            problems.append(f"标题长度 {n} 不在 {lo}~{hi} 字")
        if rules.get("loaded"):
            try:
                problems.extend(tr.check_title(title, rules, growth_engine=growth_engine))
            except TypeError:
                # 老版本 check_title 没有 growth_engine 参数
                problems.extend(tr.check_title(title, rules))
    if not body:
        problems.append("缺少 body")
    elif len(body) < MIN_BODY:
        problems.append(f"正文只有 {len(body)} 字（<{MIN_BODY}），算不上一条探针")
    elif len(body) > MAX_BODY:
        problems.append(f"正文 {len(body)} 字超过单条上限 {MAX_BODY}")
    return {"ok": not problems, "problems": problems, "title": title, "body": body}


def already_sent(root: Path, probe: dict, sent_titles: set, sent_hashes: set) -> str | None:
    """去重：同一标题或同一正文已发过就不再发（重跑不重复灌水）。"""
    key = _norm(probe.get("title", ""))
    if key and key in sent_titles:
        return "同标题今天/历史上已发过"
    h = _sha(str(probe.get("body") or ""))
    if h in sent_hashes:
        return "同正文已发过"
    return None


def _is_live(rec: dict) -> bool:
    """这条账本记录是否代表「平台上真有一条作品」。

    只有反查找到过（title_found / title_found:reviewing）才算。草稿、失败、
    待人工复核都不算：草稿在平台上不是作品，失败根本没有作品。
    没有 verdict 的旧行退化为「看有没有 gid」——gid 是平台分配的身份（ADR-0053）。
    """
    v = str(rec.get("verdict") or "").strip()
    if v:
        return v in LIVE_VERDICTS
    return bool(rec.get("gid"))


def ledger_fingerprints(root: Path) -> tuple[set, set]:
    """账本里**真的发出去过**的（归一化标题, 正文哈希）。

    读的是**合并视图**（运行时 + 入库归档，ADR-0074）：只看运行时，换机/重建
    之后就会把已经发过的探针再发一遍——而重复发文是平台明令禁止的。

    但「记账了」不等于「发出去了」：09:00 的 dry-run 自检会在平台上留下
    `draft_saved` 行（ADR-0032 已知行为）。若把它当成已发过，21:00 的真发
    会被**自己早上留下的草稿**挡死——2026-11-12 与 11-13 连续两天探针
    0 条真发、`probes_sent_in_window` 恒为 0，就是这个门在空转。
    """
    titles: set[str] = set()
    hashes: set[str] = set()
    try:
        records = ledger_mod.read_merged(root)
    except Exception:  # noqa: BLE001  账本坏了不该拦住发布，但会少一层去重
        return titles, hashes
    for rec in records:
        if str(rec.get("kind") or "") not in ("weitoutiao", "probe"):
            continue
        if not _is_live(rec):
            continue
        for k in ("title", "title_on_platform"):
            t = _norm(str(rec.get(k) or ""))
            if t:
                titles.add(t)
        h = str(rec.get("body_sha256") or "")
        if h:
            hashes.add(h)
    return titles, hashes


def count_probes_today(root: Path, date: str) -> list[dict]:
    """今天已经真发出去几条探针（额度判据与文章独立：探针按条计）。"""
    done = []
    try:
        records = ledger_mod.read_merged(root)
    except Exception:  # noqa: BLE001
        return done
    for rec in records:
        if str(rec.get("kind") or "") not in ("weitoutiao", "probe"):
            continue
        if not str(rec.get("at", "")).startswith(date):
            continue
        if rec.get("accidental"):
            continue
        if str(rec.get("verdict") or "") in pub.PUBLISHED_VERDICTS:
            done.append(rec)
    return done


# ── 反查：微头条的正文/标题匹配 ─────────────────────────────────────────

def _iter_bases(payload: dict):
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return
    for wrapper in items:
        data = wrapper.get("data") if isinstance(wrapper, dict) else None
        if not isinstance(data, list):
            continue
        for cell in data:
            base = ((cell.get("assembleCell") or {}).get("itemCell") or {}).get("articleBase") \
                if isinstance(cell, dict) else None
            if isinstance(base, dict):
                yield base


def match_probe(payload: dict, title: str, body: str) -> dict | None:
    """在作品列表里按正文/标题找回这条探针，并顺手取出 gid（ADR-0053）。

    微头条的 `title` 字段可能被平台截断，所以正文前 30 字是可匹配的更稳判据；
    两者任一命中即算找到——但绝不因为"找不到"就重发（ADR-0011）。
    """
    want = [p for p in (_norm(title), _norm(title)[:12],
                       _norm(body)[:30], _norm(body)[:15]) if p]
    for base in _iter_bases(payload):
        text = str(base.get("content") or base.get("title") or "")
        nt = _norm(text)
        if any(p in nt for p in want):
            return {
                "gid": str(base.get("gidStr") or "").strip() or None,
                "title_on_platform": str(base.get("title") or "").strip() or None,
                "url": base.get("articleURL") or base.get("displayURL"),
            }
    return None


# ── 主流程 ─────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="NewsAgg 微头条探针发布层")
    ap.add_argument("--date", default=None, help="内容日（默认今天，Asia/Shanghai）")
    ap.add_argument("--queue", default=None,
                    help="探针队列路径（默认 growth/data/probes-<date>.json）")
    ap.add_argument("--mode", choices=["dry-run", "publish"], default="dry-run",
                    help="dry-run 存草稿（默认）；publish 真发")
    ap.add_argument("--max-per-day", type=int, default=DEFAULT_MAX_PER_DAY,
                    help=f"每日探针额度（默认 {DEFAULT_MAX_PER_DAY} 条）")
    ap.add_argument("--declaration", default="个人观点",
                    help="作品声明（ADR-0046 的同一决定：个人观点）")
    ap.add_argument("--min-free-mb", type=int, default=800, help="发布前可用内存下限（ADR-0023）")
    ap.add_argument("--lock-timeout", type=float, default=300.0)
    ap.add_argument("--account", default="default")
    ap.add_argument("--validate-only", action="store_true",
                    help="只跑队列校验与去重、不发也不碰浏览器（09:00 写完后自检用）")
    args = ap.parse_args()

    root = pub.repo_root()
    now = datetime.now(CST)
    date = args.date or now.strftime("%Y-%m-%d")
    queue_path = Path(args.queue) if args.queue else root / "growth" / "data" / f"probes-{date}.json"
    breaker = pub.Breaker(root / ".newsagg" / "breaker.json")
    ledger = root / ".newsagg" / "publish-ledger.jsonl"

    # ── 门 0：熔断 ──
    st = breaker.state()
    if st.get("tripped"):
        return _out({"ok": False, "stage": "breaker",
                     "message": "熔断中，拒绝发布。修复后删除 .newsagg/breaker.json 解除。",
                     "reason": st.get("reason"), "tripped_at": st.get("tripped_at")}, 1)

    # ── 门 1：队列 ──
    q = load_queue(queue_path)
    if not q["ok"]:
        # 没有队列 ≠ 失败：09:00 没产计划是合法结果，但要能被简报看见。
        return _out({"ok": False, "stage": "input", "date": date,
                     "message": q["reason"],
                     "how_to_fix": "09:00 的增长计划任务会在判断完成后写 growth/data/probes-<日期>.json"},
                    1)

    # ── 门 0.5：每日探针额度（真发才查）──
    if args.mode == "publish":
        done = count_probes_today(root, date)
        if len(done) >= args.max_per_day:
            return _out({"ok": False, "stage": "daily_limit", "date": date,
                         "message": f"今天已发 {len(done)} 条探针，达到额度 {args.max_per_day}。",
                         "published_today": [{"title": r.get("title"), "gid": r.get("gid")}
                                             for r in done]}, 1)

    # ── 门 1b：逐条校验 + 去重 ──
    tr = pub._load_title_rules()
    rules = tr.load_rules(root)
    sent_titles, sent_hashes = ledger_fingerprints(root)

    will_send: list[dict] = []
    skipped: list[dict] = []
    for i, probe in enumerate(q["probes"], 1):
        if not isinstance(probe, dict):
            skipped.append({"index": i, "reason": "不是对象"})
            continue
        c = classify_probe(probe, rules, tr)
        if not c["ok"]:
            skipped.append({"index": i, "title": probe.get("title"), "reason": "门 1",
                            "problems": c["problems"]})
            continue
        dup = already_sent(root, probe, sent_titles, sent_hashes)
        if dup:
            skipped.append({"index": i, "title": c["title"], "reason": "去重", "problems": [dup]})
            continue
        will_send.append({"index": i, **c,
                          "pattern": probe.get("pattern"), "topic": probe.get("topic"),
                          "score": probe.get("score")})

    if not will_send:
        return _out({"ok": True, "date": date, "mode": args.mode,
                     "published": [], "skipped": skipped,
                     "message": "没有可发的探针（全部被门或去重拦下）"}, 0)

    # 额度剩余量决定这批最多发几条
    remaining = args.max_per_day
    if args.mode == "publish":
        remaining = max(0, args.max_per_day - len(count_probes_today(root, date)))
    batch = will_send[:remaining]
    for extra in will_send[remaining:]:
        skipped.append({"index": extra["index"], "title": extra["title"],
                        "reason": "daily_limit", "problems": ["今日额度已满，留到下一轮/明天"]})

    if args.validate_only:
        # 自检出口：只回答「这些条目今晚发得出去吗」，不发、不碰浏览器。
        return _out({"ok": True, "validate_only": True, "date": date,
                     "will_send": [{"index": p["index"], "title": p["title"],
                                    "pattern": p.get("pattern")} for p in batch],
                     "skipped": skipped}, 0)

    # ── 门 2：内存 ──
    mem_ok, mem_msg = pub.memory_check(args.min_free_mb)
    if not mem_ok:
        breaker.trip("memory_insufficient", {"detail": mem_msg, "date": date})
        return _out({"ok": False, "stage": "memory", "message": mem_msg}, 1)

    # ── 环境（与 publish.py 相同：HOME 重定向，状态与浏览器缓存一起走）──
    ws_home = root / ".home"
    ws_home.mkdir(parents=True, exist_ok=True)
    env = {
        "TT_CLI_DIR": str(root / "reference" / "toutiao-ops" / "cli"),
        "ENVIRON": {
            **os.environ,
            "HOME": str(ws_home),
            "USERPROFILE": str(ws_home),   # Windows 的 homedir() 看它（见 publish.py 同类注释）
            "PATH": f"{root / '.uv-bin'}:{os.environ.get('PATH', '')}",
        },
    }

    results: list[dict] = []
    with pub.FileLock(root / ".newsagg" / "browser.lock", timeout=args.lock_timeout):
        # ── 门 3：登录预检（browser：写路径本来就要它）──
        login_ok = False
        for attempt in range(1, 4):
            ok, kind, code = pub._login_probe("browser", args.account, env)
            if ok:
                login_ok = True
                break
            if kind == "login_lost":
                break
            time.sleep(5)
        if not login_ok:
            breaker.trip("login_lost", {"date": date, "stage": "probe_auth"})
            return _out({"ok": False, "stage": "auth",
                         "message": "登录预检失败，已熔断",
                         "how_to_fix": "在本机浏览器登录 mp.toutiao.com 后重跑（HOME=<repo>/.home）"}, 1)

        # ── 门 4：逐条发布 ──
        for probe in batch:
            content = probe["title"] + "\n\n" + probe["body"]
            cmd = ["publish", "weitoutiao", "--content", content,
                   "--declaration", args.declaration, "--account", args.account]
            if args.mode == "dry-run":
                cmd.append("--draft")
            code, out, err = pub.run_toutiao(cmd, env, timeout=420)
            kind = pub.classify_failure(out + err)
            rec = {
                "at": datetime.now(CST).isoformat(),
                "kind": "weitoutiao",
                "slug": f"probe-{date}-{probe['index']}",
                "title": probe["title"],
                "title_on_platform": probe["title"],
                "pattern": probe.get("pattern"),
                "topic": probe.get("topic"),
                "score": probe.get("score"),
                "body_sha256": _sha(probe["body"]),
                "body_chars": len(probe["body"]),
                "mode": args.mode,
                "steps": [{"step": "publish" if args.mode == "publish" else "draft",
                           "backend": "browser", "code": code, "kind": kind}],
                "stdout_tail": out[-600:],
                "daily_override": None,
                "card_file": None,
            }
            ledger_mod.make_record_id(rec)
            if args.mode == "publish":
                if code != 0:
                    if kind == "concurrency":
                        rec["verdict"] = "unknown_needs_review"
                        rec["note"] = "并发冲突：结果未知，不自动重试（ADR-0011）"
                    elif kind == "login_lost":
                        breaker.trip("login_lost", {"slug": rec["slug"]})
                        rec["verdict"] = "login_lost"
                    else:
                        rec["verdict"] = "publish_failed"
                    pub.append_ledger(ledger, rec)
                    results.append({"ok": False, "title": probe["title"],
                                    "verdict": rec["verdict"], "error": err[-200:]})
                    if kind == "login_lost":
                        break   # 登录失效：后面的也别试了
                    continue
                time.sleep(6)   # 给平台一点时间进列表
                # 微头条发出去常常先进入「审核中」，默认只看 published 会把一次
                # 真实发布报成 title_not_found——而那正是最容易诱使人重发的错判。
                # 所以 published 查不到时再查一次 reviewing；两次都查不到才判未发出。
                found = None
                rec["verify_status"] = "published"
                for status in ("published", "reviewing"):
                    rc, cout, cerr = pub.run_toutiao(
                        ["content", "list", "--type", "weitoutiao", "--limit", "30",
                         "--status", status, "--account", args.account], env, timeout=240)
                    rec["verify_code"] = rc
                    if rc != 0:
                        continue
                    try:
                        payload = json.loads(cout)
                        hit = match_probe(payload, probe["title"], probe["body"])
                        if hit:
                            found = "title_found" if status == "published" \
                                else "title_found:reviewing"
                            rec["verify_status"] = status
                            if hit.get("gid"):
                                rec["gid"] = hit["gid"]
                            if hit.get("title_on_platform"):
                                rec["title_on_platform"] = hit["title_on_platform"]
                            break
                    except (json.JSONDecodeError, ValueError) as exc:
                        # 解析失败 ≠ 没发出去（ADR-0045/0011）：不重发，交人工核实。
                        rec["verify_parse_error"] = f"{exc}；输出前 200 字：{cout[:200]}"
                        found = "verify_parse_failed"
                        break
                rec["verify_result"] = found or "title_not_found"
                if found in (None, "verify_parse_failed"):
                    rec["verdict"] = "unknown_needs_review" if found else "not_published_needs_review"
                else:
                    rec["verdict"] = found
                pub.append_ledger(ledger, rec)
                ok = rec["verdict"] in ("title_found", "title_found:reviewing")
                results.append({"ok": ok, "title": probe["title"],
                                "verdict": rec["verdict"], "gid": rec.get("gid")})
            else:
                rec["verdict"] = "draft_saved" if code == 0 else "draft_failed"
                pub.append_ledger(ledger, rec)
                results.append({"ok": code == 0, "title": probe["title"],
                                "verdict": rec["verdict"], "error": err[-200:]})

    failed = [r for r in results if not r["ok"]]
    return _out({
        "ok": not failed,
        "date": date, "mode": args.mode,
        "queue": str(queue_path),
        "sent": len(results), "failed": len(failed),
        "published": results, "skipped": skipped,
    }, 0 if not failed else 1)


if __name__ == "__main__":
    sys.exit(main())
