#!/usr/bin/env python3
"""简报层：把当日运行结果汇成五段式简报（ADR-0019）。

设计依据：
- ADR-0019 固定五段式：①今日结论 ②采集与分拣概览 ③本篇与发布结果
  ④资产变动 ⑤需你介入的事项
- ADR-0032 dry-run 有副作用，需在简报中提示清理草稿
- ADR-0006 简报必须**无条件每日存在**（它是心跳）：弃权日也要发

本脚本只做汇整（确定性工作）。它读各阶段的产物，不重新判断。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CST = timezone(timedelta(hours=8))


def repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


# 发布账本的唯一读取入口（ADR-0074）：运行时账本 + 入库归档的合并视图。
# 简报要报的「误发待处理」「微头条泄漏」都来自账本；服务器上没有运行时
# 账本时这些事项会静默消失——那正是「记录了但没有消费者」的另一种形态。
_LIB_DIR = repo_root() / ".agents" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from publish_ledger import read_merged  # noqa: E402


def read_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def read_ledger(path: Path, date_prefix: str) -> list[dict]:
    """读**某一天**的账本记录。

    ⚠️ ADR-0074：这里刻意**不**读合并视图的调用方自己传路径——合并视图由
    `read_merged(root)` 提供，调用方给的是运行时账本路径。保留这个函数的
    签名是因为 `section_actions` 收到的是 `ledger_path`，而它要的是「全部
    记录」（见 `read_ledger_all`）。
    """
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(rec.get("at", "")).startswith(date_prefix):
            out.append(rec)
    return out


def read_ledger_all(path: Path) -> list[dict]:
    """读**全部**账本记录，不管日期。

    `read_ledger()` 按日期前缀过滤，那是给「今天发了什么」用的。但有些事实没有
    过期日期——比如一条已经发出去、删不掉的微头条（ADR-0047）。它发生在哪天不重要，
    重要的是它现在还在平台上。只在当天简报里提一次，等于让它静默消失。
    """
    path = Path(path)
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


# ADR-0021 Decision 四：Agent-Reach 的渠道体检进第 ⑤ 段。
# 放在同目录、单独一个模块，是因为它有**自己的失败语义**——它是一个活跃的
# 外部依赖（ADR-0021 不钉版本），可能没装、可能超时、可能输出不可解析。
# 这些都必须降级成「读不到」而不是让简报失败：简报必须无条件每日存在
# （ADR-0006）。ADR-0021 承诺了这条通路五年没实现，这里是第一次接上。
import importlib.util as _ilu

def _load_source_health():
    """按路径加载同目录的 source_health 模块。

    不用 `import source_health`：简报是脚本，`python3 path/to/brief.py` 运行时
    同目录**不一定**在 sys.path 里（脚本所在目录会在，但 `python3 -m` 或
    被 import 时不一定）。按路径加载最稳，也和 tests/ 里的做法一致。
    """
    p = Path(__file__).resolve().parent / "source_health.py"
    spec = _ilu.spec_from_file_location("newsagg_source_health", p)
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod



def unwrap(raw):
    """决策文件形状是 {date, decision:{...}, ...}；也接受扁平对象。

    这个解包必须统一，否则会出现"某一段读得到、另一段读不到"的静默空白
    （本文件早期版本就在 ① 段落上犯过这个错）。
    """
    if not raw:
        return {}
    return raw.get("decision", raw) if isinstance(raw, dict) else {}


def _is_weitoutiao(rec: dict) -> bool:
    """这条记录是不是微头条（ADR-0047）。

    `content list` 把文章与微头条混在同一个列表返回，两者都能匹配上本地标题。
    微头条是同一次发布动作的产物，不能算成「我们的文章」——否则简报会多出
    一行与文章同名、数字极小的「文章」，读起来像是发重了（10-18 就是如此）。
    老记录没有 `kind` 字段，按 gid 位数回退：文章 19 位、微头条 16 位。
    """
    kind = rec.get("kind")
    if kind in ("article", "weitoutiao"):
        return kind == "weitoutiao"
    gid = str(rec.get("gid") or "")
    return bool(gid) and len(gid) <= 17


def _photo_attribution(root: Path, photo_path: str) -> str:
    """从照片账本里查出这张图当时依据的许可证与出处（ADR-0048）。

    为什么要进简报：照片层只接受 CC0 / 公有领域，但「图文无关」没有自动检查
    （残余风险 37）。这条来源行是给人抽查用的唯一抓手——否则「今天用了哪张图、
    凭什么说它能用」在流水线里完全没有出口。

    查不到就返回空串而不是编一句。**账本读不到不等于这张图有问题，
    也不等于它没问题**——简报里少一行，比印一行假来源好。
    """
    if not photo_path:
        return ""
    ledger = root / ".newsagg" / "photos" / "ledger.jsonl"
    if not ledger.exists():
        return ""
    want = str(photo_path)
    for line in ledger.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(rec.get("local") or "") != want:
            continue
        parts = []
        if rec.get("license"):
            parts.append(f"许可证 {rec['license']}")
        if rec.get("file_title"):
            parts.append(f"来源 {rec['file_title']}")
        if rec.get("artist"):
            parts.append(f"作者 {rec['artist']}")
        if rec.get("descriptionurl"):
            parts.append(str(rec["descriptionurl"]))
        return "；".join(parts)
    return ""


def read_performance(root: Path) -> dict:
    """读表现数据回路的状态（ADR-0010 循环 C）。

    它有两半：入库的历史（`reports/performance.jsonl`）与运行时的本次结果
    （`.newsagg/performance-status.json`）。后者决定"读到了没有"——表现数据
    是经浏览器会话读的（Q41），浏览器失效时它和发布链路一起失明，
    这正是简报必须显式呈现、而不是静默显示"无数据"的原因（ADR-0010）。
    """
    out: dict = {"available": False, "status": None, "records": [],
                 "frequency": {}, "articles": {}}

    store = root / "reports" / "performance.jsonl"
    if store.exists():
        for line in store.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out["records"].append(json.loads(line))
            except json.JSONDecodeError:
                continue  # 容忍坏行

    st = read_json(root / ".newsagg" / "performance-status.json")
    if st:
        out["status"] = st
        out["available"] = bool(st.get("ok"))

    freq = read_json(root / ".newsagg" / "frequency.json")
    if freq:
        out["frequency"] = freq

    # 每篇取最新观测（用于 ③ 段呈现本篇表现）
    for r in out["records"]:
        if not r.get("ours"):
            continue
        if _is_weitoutiao(r):
            continue  # ADR-0047：微头条不算一篇文章
        key = r.get("gid") or r.get("slug")
        if key:
            out["articles"][key] = r
    return out


def fmt_rate(rate) -> str:
    if rate is None:
        return "无"
    try:
        return f"{float(rate):.2%}"
    except (TypeError, ValueError):
        return "无"


def fmt_metrics(metrics: dict | None) -> str:
    m = metrics or {}
    label = {"showCount": "展现", "readCount": "阅读", "diggCount": "点赞",
             "commentCount": "评论", "repinCount": "转发"}
    parts = [f"{label[k]} {m[k]}" for k in label if k in m]
    return " / ".join(parts) if parts else "无"


def fmt_detail(detail: dict | None) -> str:
    """单篇详细指标（ADR-0068）。这三个是 `content list` 不给的、后台弹层里有的。

    口径（ADR-0068 核实）：
      - `-1` = 数据未就绪（作品发布**次日 14:00 后**才可查）→ 显示「未就绪」
      - `0`  = 已就绪但为 0 → 显示 0，不当成缺失
    `click_rate_rank` 的值**就是**后台文案「超过 N% 同类作品」的 N。
    """
    d = detail or {}
    parts: list[str] = []
    for key, label in (("read_complete_rate", "完读率"), ("read_duration", "时长")):
        if key not in d:
            continue
        v = d[key]
        if v == -1:
            parts.append(f"{label}未就绪")
        elif key == "read_duration":
            parts.append(f"{label} {int(v)}s")
        else:
            parts.append(f"{label} {v:.0f}%")
    rank = d.get("click_rate_rank")
    if isinstance(rank, (int, float)) and not isinstance(rank, bool) and rank != -1:
        parts.append(f"超过 {int(rank)}% 同类")
    return " / ".join(parts)


def clip(text: str, limit: int) -> str:
    """按句截断，而不是按字符硬切。

    理由（实测 2026-10-17）：硬切会把理由砍在半句上，读者拿到的是
    「…现有 6 张卡无一接得住「AI 资本定价」这一议题。它够格建新卡——可复用性明确：
    能接住融资、估值、资本开支、算力投资回报等未来新闻，且与现有卡形成互补（现有卡
    都在谈「技术」，没有一张谈「钱」）。但本轮每日成文上限为 1，已在与 Meta 开源簇的排序中让」
    ——最后半句没了，而 ADR-0019 说简报是**人机接口**、⑤ 段承载所有需要人否决的事项。
    砍在句末至少让每一段可读；若单句本身就超长，才退回硬切。
    """
    s = str(text or "")
    if len(s) <= limit:
        return s
    head = s[:limit]
    # 优先在句末断开（中文句号/问号/叹号/分号，或英文句点后跟空格）
    for mark in ("。", "？", "！", "；", ". "):
        cut = head.rfind(mark)
        if cut > limit * 0.5:
            return head[:cut + len(mark)].rstrip()
    return head.rstrip() + "…"


def _fmt_age(minutes) -> str:
    """把分钟数写成「分钟」或「小时」，避免出现「1230.9分」这种读不出量级的写法。

    陈旧阈值现在是**按源**算的（ADR-0043），github 的阈值是 2160 分钟。以分钟为单位
    呈现长周期源，会让「阈值 2160.0 分」看起来像一个荒谬的数字——读者得自己在脑子里
    除 60 才能判断这是 36 小时。简报是人机接口（ADR-0019），它不该要求人做换算。
    """
    if minutes is None:
        return "未知"
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        return str(minutes)
    if m >= 120:
        return f"{m / 60:.1f}小时"
    return f"{m:.0f}分钟"


def read_run_status(root: Path, date: str) -> dict:
    """读本轮运行的成败（ADR-0038）。

    `.newsagg/` 是运行时状态、不入库，看守读不到；但简报可以。因此编排器每轮
    无论成败都写一份 run-status，由简报把它呈现给人——这是把"主系统自己失败了"
    这件事从 `.newsagg/` 带到 `reports/` 的唯一通路。

    只有当这份状态属于本简报的日期时才采用，避免把昨天失败写在今天简报里。
    """
    st = read_json(root / ".newsagg" / "run-status.json")
    if not st or str(st.get("date")) != date:
        return {}
    return st


def section_conclusion(decision, publish_recs, date: str, perf: dict | None = None,
                       run_status: dict | None = None) -> list[str]:
    out = ["## ① 今日结论", ""]
    d = unwrap(decision)

    # 运行失败优先于一切：此时"没发布"不是判断，是故障。
    rs = run_status or {}
    if rs and not rs.get("ok"):
        # 例外（2026-10-31 实测）：`daily_limit` 不是故障，是闸门按设计拒绝。
        # 它此前被渲染成「系统在运行途中失败了」，而 ⑤ 还写着「修复后重跑」——
        # 照那句话走只有两种结局：重跑仍被拦（白跑一轮），或去掉闸门变成
        # 重复发文（ADR-0059 的教训）。设计内的拒绝必须与故障分开报。
        if str(rs.get("stage") or "") == "daily_limit":
            out += ["**今日额度已用尽，本轮未发布**（ADR-0014：每个日历日最多 1 篇）。",
                    "",
                    "> 这是闸门按设计拦下的，**不是故障，也不是弃权**——系统跑完了，只是没发。",
                    "> **不要重跑，更不要加 `--allow-daily-override`**：那会变成重复发文。",
                    "> 成稿已经写好并留在本地 `outputs/`，处置见 ⑤。",
                    ""]
            detail = (rs.get("detail") or "").strip()
            if detail:
                out += ["```", detail[:1200], "```", ""]
            return out
        out += [f"**本轮运行未完成**（阶段 `{rs.get('stage')}`）：{rs.get('reason')}",
                "",
                "> 这不是「今日无选题」，也不是弃权——系统在运行途中失败了。",
                "> 它已经把自己的成败写进本简报，因此看守不会把这天当成正常日。",
                ""]
        detail = (rs.get("detail") or "").strip()
        if detail:
            out += ["```", detail[:1200], "```", ""]
        return out

    if not d:
        # 降频跳过日会刻意不产出决策文件。若不特判，① 段会写成"无决策记录"，
        # 那正是 ADR-0019 要求区分开的两种情形之一（"系统没跑"）——会误报。
        freq = (perf or {}).get("frequency") or {}
        if freq.get("downshifted"):
            out += [f"**降频跳过日**（系统处于自动降频状态，自 {freq.get('since')} 起隔日发文）。",
                    "今日只出简报，不采集、不写作、不发布。",
                    "",
                    "> 这是 ADR-0010 的设计行为，不是故障；也不是「今日无选题」。",
                    f"> 恢复需人工确认：{freq.get('how_to_clear') or '删除 .newsagg/frequency.json'}",
                    ""]
            return out
        out += ["**无决策记录**（分拣层今日未运行或未产出）。", ""]
        return out

    # 熔断优先呈现
    tripped = [r for r in publish_recs if r.get("verdict") in
               ("login_lost", "rejected", "not_published_needs_review", "publish_failed")]
    if tripped:
        r = tripped[-1]
        out += [f"**熔断 / 需处理**。发布环节未完成：`{r.get('verdict')}`", ""]
        return out

    action = d.get("action")
    if action == "abstain":
        reason = d.get("abstain_reason") or "（未说明）"
        out += [f"**弃权**。原因：{reason}", ""]
        out += ["> 弃权是合法结果，不是故障。本行存在的意义是让看守能区分"
                "「今日无选题」与「系统没跑」。", ""]
    elif action in ("continue", "new"):
        published = [r for r in publish_recs if str(r.get("verdict", "")).startswith("title_found")
                     or r.get("verdict") == "draft_saved"]
        if published:
            r = published[-1]
            v = r.get("verdict")
            if v == "draft_saved":
                out += [f"**已存草稿（dry-run）**：《{r.get('title','')}》", ""]
                out += ["> dry-run 会在账号上留真实草稿，需人工到 "
                        "mp.toutiao.com 草稿箱清理（ADR-0032）。", ""]
            else:
                state = v.split(":")[-1] if ":" in v else v
                out += [f"**已发布**：《{r.get('title','')}》（状态：{state}）", ""]
                # ADR-0051：平台实际收到的标题可能被输入框吞字，与成稿标题不同。
                # 不写出来，你会照着简报里的标题去后台搜，然后搜不到。
                shown = str(r.get("title_on_platform") or "").strip()
                if shown and shown != str(r.get("title") or "").strip():
                    out += [f"> ⚠ 平台实际标题是《{shown}》——成稿标题「{r.get('title','')}」"
                            f"在输入框里被吞了字（ADR-0051）。到后台按**实际标题**查。", ""]
        else:
            summary = clip((d.get("event") or {}).get("summary", ""), 120)
            out += [f"**已成稿，尚未发布**。选题：{summary}", ""]
    elif action == "skip":
        out += [f"**跳过**。卡 {d.get('card_file')} 已含该事件且无新进展。", ""]
    else:
        out += [f"**未识别的决策**：`{action}`", ""]
    return out


def _norm_issue(text: str) -> str:
    """议题归一化键，**必须与 `card_backlog.norm_issue` 逐字节一致**（ADR-0042）。

    简报只是回声，不产生计数，所以它不需要自己的口径——它需要与那个
    真正数数的模块用同一把尺子。导不进来时退回空串（回声整段不印），
    而不是自己写一份：一份漂移的归一化会让回声指向另一条台账，
    显示「第 3 次」而实际记在别的键下，比不显示更坏。
    """
    mod = _load_card_backlog()
    if mod is None:
        return ""
    try:
        return mod.norm_issue(text)
    except Exception:
        return ""


def _backlog_echo(item: dict, backlog: dict | None) -> str:
    """把一个「无卡可接」条目接回台账，返回一行回声（ADR-0083）。

    这一行是整套改动的对外可见面：它回答「这件事我上次见过吗、第几次了、
    上一次为什么没为它建卡」。在此之前简报只是**打印**这条事件，
    没有数字、没有前情，所以它每一轮都像第一次出现。

    没有台账（老日期、或采集刚跑第一轮）时返回空串——**不要编一个「第 1 次」**，
    那会让「没见过」和「第一次」看起来一样。
    """
    issue = str(item.get("issue") or "").strip()
    if not issue:
        return ""
    issues = (backlog or {}).get("issues") or {}
    if not issues:
        return ""
    # 归一化只留一份实现（ADR-0042）：这里绝不能自己写一份正则，
    # 否则它与 triage 计数用的那份一旦漂移，回声就会指向另一条（或不存在的）台账。
    key = _norm_issue(issue)
    e = issues.get(key)
    if not isinstance(e, dict):
        return ""
    n = int(e.get("times_seen") or 0)
    if n <= 0:
        return ""
    # 门槛取台账里带过来的那个数（`triage` 写进输入包），缺省 2 与常量一致。
    threshold = int((backlog or {}).get("threshold") or 2)
    bits = [f"台账：该议题第 {n} 次出现（首见 {e.get('first_seen')}）"]
    reasons = e.get("reasons") or {}
    last_seen = e.get("last_seen")
    last_reason = reasons.get(last_seen) if isinstance(reasons, dict) else None
    if last_reason:
        bits.append(f"上次（{last_seen}）不建的理由：{clip(last_reason, 200)}")
    if e.get("card_file"):
        bits.append("已挂卡")
    elif n >= threshold:
        # 门槛数字从台账读，不写死：`TIMES_SEEN_THRESHOLD` 是要按实测分布调整的
        # 一个常量（ADR-0083 未做项），写死会让回声与实际判据悄悄分家。
        bits.append(f"**已达建卡门槛（第 {threshold} 次起算）**——不建就要给 no_card_reason")
    return "；".join(bits)


def section_overview(candidates, decision, trend_summary=None, backlog=None) -> list[str]:
    # 输入包给的是台账摘要（没有 `issues`），回声要读完整台账——否则 ② 段那句
    # 「第 N 次出现」在生产里永远是空的（与 ④ 段同一个缺陷，见 `_load_backlog_full`）。
    backlog = _load_backlog_full(backlog)
    out = ["## ② 采集与分拣概览", ""]
    if candidates:
        c = candidates.get("counts", {})
        runs = candidates.get("collection_runs") or []
        out += [f"- 采集 {c.get('fetched',0)} 条 → 赛道预筛后 {c.get('kept',0)} 条"
                f"（丢弃 {c.get('dropped',0)}）"]
        # ADR-0006：白天采 2–3 次以捕捉事件发酵过程。采了几次、每次进来多少条
        # 新条目，正是"发酵"的可观测形式——不呈现就等于白采。
        if runs:
            # kept_new 在早期版本里是 None（字段尚未写入），`.get(k, '?')` 的默认值
            # 不会生效（键存在、值是 None），会印出「新 ?」这种读不懂的东西。
            def _kn(r):
                v = r.get("kept_new")
                return "未记录" if v is None else v
            out += [f"- 今日采集 {len(runs)} 次：" + "、".join(
                f"{str(r.get('at',''))[11:16]}（新 {_kn(r)}）" for r in runs)]
        out += [f"- 源：{c.get('sources_ok',0)} 成功 / {c.get('sources_failed',0)} 失败"]
        stale = candidates.get("stale_sources") or []
        if stale:
            out += [f"- **陈旧源**（updateTime 超过该源自身的刷新周期）："
                    + "、".join(f"{s['source']}({_fmt_age(s.get('age_minutes'))}"
                               f" / 阈值 {_fmt_age(s.get('threshold_minutes'))})" for s in stale)]
        # 字段名是 failures（list[dict]），早期版本误读 failed_sources 导致这段永远空白
        failed = [f.get("source") for f in (candidates.get("failures") or [])]
        if failed:
            out += [f"- **失效源**：{', '.join(map(str, failed))}"]
        # 同一轮里已兜底成功的源不算失败，但值得一行——它说明聚合接口在抖
        # （ADR-0066）。不印出来，`recoveries` 就是个死字段（ADR-0062 的判据）。
        recovered = [f for f in (candidates.get("recoveries") or [])]
        if recovered:
            out += ["- **源兜底成功**（聚合接口出错、已改用原始接口，数据是齐的）："
                    + "、".join(
                        f"{f.get('source')}（{str(f.get('error',''))[:60]} → {f.get('recovered_by')}）"
                        for f in recovered)]
    else:
        out += ["- （无采集记录）"]

    # 位次趋势的**覆盖率**（ADR-0056）。这一行必须出现在简报里：trend 是分拣排序的
    # 依据之一，而它在「今天只采了一次」时会整池退化成 unknown。若简报只说
    # 「分拣已完成」，本人会以为排序看过爬升——实际那一轮排序退回了当前热度。
    # 不呈现信号质量，等于把「看不见」印成「没变化」。
    ts = trend_summary or {}
    by_state = ts.get("by_state") or {}
    if by_state:
        computable = sum(by_state.get(k, 0) for k in ("climbing", "steady", "cooling"))
        total = sum(by_state.values())
        line = (f"- 位次趋势：{computable}/{total} 条可算"
                f"（climbing {by_state.get('climbing',0)}"
                f" / steady {by_state.get('steady',0)}"
                f" / cooling {by_state.get('cooling',0)}"
                f"；unknown {by_state.get('unknown',0)}"
                f" / absent {by_state.get('absent',0)} 不参与排序）")
        srcs = ts.get("by_position_source") or {}
        if srcs:
            line += "｜位次来源 " + "、".join(f"{k} {v}" for k, v in sorted(srcs.items()))
        out += [line]
        if computable == 0:
            # 整池不可算是**信号失效**，不是「大家都很稳」。用加粗把它从
            # 「一行统计」升成「需要你知道的事」，否则它会被扫过去。
            out += ["- **本轮 trend 不可用**：没有任何条目能算出位次变化，"
                    "分拣已退回「当前热度 + 卡匹配度」排序（不是「所有条目都没动」）"]

    if decision:
        low = decision.get("low_confidence_skipped") or []
        if low:
            out += ["", "**低置信度（已跳过）**："]
            for it in low:
                out += [f"- {clip(it.get('event',''), 120)}（{it.get('confidence')}）"]
                if it.get("why"):
                    out += [f"  - {clip(it['why'], 400)}"]
        nca = decision.get("no_card_available") or []
        if nca:
            out += ["", "**值得关注但无卡可接**（供你人工指定）："]
            for it in nca:
                # ADR-0083：`issue` 是台账的计数键，也是**人事后指定建卡时要用的名字**。
                # 此前这一节只印事件与理由，所以你想「就这个议题建张卡」时，
                # 手里只有一句新闻描述，得自己重新想一个议题名——而分拣那边
                # 用的名字可能完全不同，于是台账又记成两个议题。
                issue = str(it.get("issue") or "").strip()
                if issue:
                    out += [f"- 「{clip(issue, 60)}」：{clip(it.get('event',''), 120)}"]
                else:
                    out += [f"- {clip(it.get('event',''), 120)}"]
                if it.get("why"):
                    out += [f"  - {clip(it['why'], 400)}"]
                # ADR-0083：这一节此前是**死胡同**——写进简报就没了，下一轮分拣
                # 重新全量读卡，看不到「上一轮有人说这议题该建卡」。13 轮 0 张卡
                # 的直接原因就是这句话没有回声。现在把它的第几次出现印出来。
                echo = _backlog_echo(it, backlog)
                if echo:
                    out += [f"  - {echo}"]
        note = (decision.get("decision") or decision).get("ranking_note")
        if note:
            out += ["", f"**排序说明**：{clip(note, 800)}"]
    out += [""]
    return out


_ENDING_LABEL = {
    "action": "行动句收尾",
    "boundary": "边界句收尾",
    "none": "既非行动也非边界",
}


def fmt_body_tags(rec: dict) -> list[str]:
    """把账本里的 `body_tags` 印成人能读的几行（`platforms/prose-rules.md`）。

    **为什么简报要印它。** `title_tags` 从 2026-10-27 起就在账本里，但从没有
    任何代码读过它——那是本仓重复出现的失败形态：「记录下来」被当成「已经做完」。
    正文标签如果也只在账本里躺着，几个月后它会和 title_tags 一样没人看。
    印出来，人才能在每天扫简报时看见「收尾是不是又滑回边界句了」。

    账本里的老记录没有 `body_tags`（本次改造之前发的），这时**什么都不印**，
    不印「无标签」——「没打标签」与「打了标签说没问题」在简报上必须可区分。
    """
    tags = rec.get("body_tags") or {}
    if not isinstance(tags, dict) or not tags:
        return []
    out: list[str] = []

    em = tags.get("ending_mode") or {}
    if em.get("mode"):
        out.append(f"收尾：{_ENDING_LABEL.get(em['mode'], em['mode'])}")

    cs = tags.get("contrast_has_source") or {}
    total = cs.get("reversed_total") or 0
    if total:
        src = cs.get("with_source") or 0
        # 0 处来源是这轮复盘的主要发现（38 处反转句、0 处给对照），
        # 所以它在简报上不该只是一个数字，得带一句「这意味着什么」。
        note = "（反转句多数没交代『多数人会怎么读』）" if src == 0 else ""
        out.append(f"反转句：{src}/{total} 句有对照来源{note}")

    prec = tags.get("has_precedent") or {}
    out.append("先例段：" + ("有" if prec.get("hit") else "无"))

    prior = tags.get("quotes_own_prior") or {}
    if prior.get("hit"):
        out.append("引了自己上一篇的结论")

    return out


def section_article(decision, publish_recs, body_dir: Path, perf: dict | None = None) -> list[str]:
    out = ["## ③ 本篇文章与发布结果", ""]
    d = unwrap(decision)

    # 表现数据（ADR-0010 循环 C）：呈现的是**已发表文章**的最新一次读回，
    # 不是今天这篇——今天这篇当天还没有数据（这句必须说清，否则会误导）。
    # 放在弃权早返回之前：弃权日恰恰是本人最想看已发文章表现的时候。
    perf_block: list[str] = []
    if perf and perf.get("articles"):
        perf_block = ["", "**已发表文章的表现**（截至本次读回，累计值）："]
        rows = sorted(perf["articles"].values(),
                      key=lambda r: str(r.get("published_at") or ""))
        for r in rows:
            perf_block += [f"- {r.get('title','')}：阅读率 {fmt_rate(r.get('read_rate'))}"
                           f"（{fmt_metrics(r.get('metrics'))}）"]
            # ADR-0068：完读率、时长、「超过 N% 同类」是 `content list` 不给的。
            # 它们是唯一能回答「内容留得住人但标题拉不来人吗」的指标——
            # 10-20 那篇完读率超过 96% 同类而点击率只超过 2% 同类，就是靠这个读出来的。
            det = fmt_detail(r.get("detail"))
            if det:
                perf_block += [f"  - {det}"]

    if not d or d.get("action") == "abstain":
        out += ["本日无文章。"]
        out += perf_block
        out += [""]
        return out

    ev = d.get("event") or {}
    if ev:
        out += [f"- 事件：{clip(ev.get('summary',''), 200)}"]
    if d.get("card_file"):
        out += [f"- 接卡：{d['card_file']}（匹配度 {d.get('confidence')}）"]
    if d.get("whats_new"):
        out += [f"- 新在哪：{d['whats_new']}"]
    # 钱落点（ADR-0058）：分拣判定的角色落点。此前它只有生产者、没有消费者——
    # 写进决策 JSON 就再没人读过（写作阶段拿不到、简报也不印）。现在两头都接上：
    # 写作阶段作为硬约束（build_brief.py），简报作为人事后复核「这篇文章该对谁说话」
    # 的唯一窗口。整段印出来而不是截断：它是散文，截断会把「具体到角色」压成空话。
    money_point = (d.get("money_point") or "").strip()
    if money_point:
        out += ["", f"**钱落点（分拣判定）**：{money_point}"]

    pending = [r for r in publish_recs if r.get("verdict") in
               ("not_published_needs_review", "publish_failed", "login_lost")]
    if pending:
        out += ["", "**待处理成稿**（不重发，等人核实，ADR-0011）："]
        for r in pending:
            out += [f"- {r.get('title','')}  ← `{r.get('verdict')}`"]

    drafts = [r for r in publish_recs if r.get("verdict") == "draft_saved"]
    if drafts:
        out += ["", "**本次为 dry-run**：已创建草稿，需人工清理。"]

    # 正文结构标签（`platforms/prose-rules.md`）：只呈现、不评判。
    # 挂在「本篇」这一节而不是 ⑤ 段，因为它是**这一篇长什么样**的事实，
    # 不是需要人动手的事项——⑤ 段只放需要否决/介入的东西。
    # 取最后一条带标签的记录：当天可能有 dry-run 草稿记录排在正式发布之后，
    # 但草稿也有 body_tags（标签在发布门之前就打了），所以按「有没有标签」
    # 而非「是不是最后一条」来选，避免拿一条没打标签的记录把整段吞掉。
    tagged = [r for r in publish_recs if (r.get("body_tags") or {})]
    tag_lines = fmt_body_tags(tagged[-1]) if tagged else []
    if tag_lines:
        out += ["", "**正文结构**（观察项，不拦发）："]
        out += [f"- {ln}" for ln in tag_lines]

    out += perf_block
    out += [""]
    return out


def section_assets(decision, cards_dir: Path, article_slug: str | None = None,
                   backlog: dict | None = None, date: str = "") -> list[str]:
    out = ["## ④ 资产变动", ""]
    before = len(list(cards_dir.glob("*.md"))) if cards_dir.exists() else 0
    out += [f"- 观点卡总数：{before}"]
    d = unwrap(decision)
    if d.get("action") == "new":
        cf = d.get("card_file")
        exists = bool(cf) and (cards_dir / str(cf)).exists()
        out += [f"- **新建卡**：{d.get('new_issue')}（可复用性：{clip(d.get('reusable_because',''), 300)}）"]
        out += [f"- 卡文件：{cf or '（决策未给出）'}{'' if exists else '——**文件不存在**'}"]
    elif d.get("action") == "continue":
        cf = str(d.get("card_file") or "")
        # 写回是否真的落地，只能看卡里有没有「来源 <slug>」这一行——
        # 它是 writeback.py 写入修订时的固定格式，也是它自己的幂等判据。
        # 此前这里印的是固定文案「待发布成功后写回」，在发布成功且写回已完成时
        # 会长期显示成"还没写"，与事实相反（2026-10-18 实测）。
        landed = False
        card_path = cards_dir / cf if cf else None
        if card_path and card_path.exists() and article_slug:
            landed = f"来源 {article_slug}" in card_path.read_text(encoding="utf-8")
        status = "已写回，带**未复核**标记（ADR-0026 循环 A）" if landed else "**未写回**（发布未成功，或写回失败）"
        out += [f"- **修订**：{cf} — {status}"]
    out += _card_stock_lines(cards_dir, backlog, date)
    # 治理建议（退役/合并）由分拣层在需要时提供
    for key, label in (("retire_suggestions", "退役建议"), ("merge_suggestions", "合并建议")):
        items = (decision or {}).get(key) or []
        if items:
            out += ["", f"**{label}**（等你否决）："]
            for it in items:
                out += [f"- {it}"]
    out += [""]
    return out


def _load_backlog_full(backlog: dict | None) -> dict | None:
    """把输入包里的「台账摘要」换成完整台账。

    ⚠️ 这是 2026-10-31 发现的一个**生产里空转、测试里全绿**的缺陷：
    输入包的 `backlog` 字段给的是摘要——`threshold / review_days / due /
    open_issues / path`，**没有 `issues`**（那份逐议题的表在台账文件里）。
    而 ④ 段要按 `issues` 逐条判断「到期未建卡」，于是：

      - 生产：`issues` 读不到 → 到期列表恒空 → 「到期未建卡」与
        「台账：N 个议题在跟」**从来没印过**；
      - 测试：用例手造了带 `issues` 的 dict → 全绿。

    这就是本仓库反复出现的那一类（判据接上了、但接错了字段），所以修在
    消费方而不是让输入包变胖。**注意摘要里连 `path` 都没有**（2026-10-30 实测：
    只有 `threshold / review_days / due / open_issues / note`），所以真正走的是
    默认台账路径；`path` 只是给将来留的口子。
    注意 `backlog is None` 时**不读**——那是「没有台账」（老日期重放），
    凭空读当天的台账去印「无到期」等于编。
    """
    if not isinstance(backlog, dict) or backlog.get("issues"):
        return backlog
    mod = _load_card_backlog()
    if mod is None:
        return backlog
    raw_path = backlog.get("path")
    ledger = (Path(str(raw_path)) if raw_path else
              repo_root() / ".newsagg" / "triage" / "card-backlog.json")
    try:
        full = mod.load(ledger)
    except (OSError, ValueError):
        return backlog
    return full or backlog


def _card_stock_lines(cards_dir: Path, backlog: dict | None, date: str) -> list[str]:
    """卡库的两条体检线（ADR-0083）：到期议题、退役候选。

    这两条此前**都不存在**，而它们各自对应一个一直在漏的洞：
    - 到期议题：13 轮 0 张卡，每次都没人知道「这个议题已经第 2 次了」
    - 退役候选：ADR-0007 写了退役，但 `created` 从未被读进内存，
      「建卡 30 天一次没接住新闻」在全系统算不出来

    只印**需要动作的**：到期议题印前 5 条、退役候选印前 3 条。
    没有就印「无」——一行「无」比整段消失更有用，它证明这一轮真的查过。
    """
    out = []
    if not cards_dir.exists():
        return out
    backlog = _load_backlog_full(backlog)

    cards = []
    for p in sorted(cards_dir.glob("*.md")):
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        fm = _parse_card_fm(text)
        cards.append({"file": p.name, "issue": fm.get("issue") or p.stem,
                      "created": fm.get("created"), "last_written": fm.get("last_written"),
                      "status": fm.get("status") or "active"})
    active = [c for c in cards if str(c.get("status")) == "active"]

    # ① 到期议题：出现次数够了、却仍没有卡
    due = []
    if backlog:
        issues = backlog.get("issues") or {}
        have = {c["file"] for c in cards}
        for e in issues.values():
            if not isinstance(e, dict):
                continue
            cf = e.get("card_file")
            if cf and cf in have:
                continue
            n = int(e.get("times_seen") or 0)
            if n >= int(backlog.get("threshold") or 2):
                due.append((n, e.get("issue") or "?", e.get("last_seen")))
        due.sort(key=lambda x: -x[0])
    if due:
        out += ["", f"- **到期未建卡**（同一议题第 {int(backlog.get('threshold') or 2)} 次起算，ADR-0083）："]
        for n, issue, last in due[:5]:
            out += [f"  - {issue}——第 {n} 次出现（最近 {last}）"]
        if len(due) > 5:
            out += [f"  - 另有 {len(due) - 5} 个"]
    # ② 退役候选：建满 30 天，一次都没被 continue（`last_written` 为空）
    # 判定委托给 `card_backlog.retire_candidates`（ADR-0042：同一判据只留一份实现）。
    # 简报这里自己数一遍日期差，就会重演 ADR-0042 的漂移——两份口径一旦分家，
    # 会出现「简报说它该退了、校验器说它还没到」这种谁也说不清的状态。
    backlog_mod = _load_card_backlog()
    today = date or datetime.now(CST).strftime("%Y-%m-%d")
    review_days = 30
    if backlog_mod:
        review_days = getattr(backlog_mod, "REVIEW_DAYS", 30)
        retired = backlog_mod.retire_candidates(active, today)
    else:  # 模块缺失时退回最小实现，不让这条线整段消失
        retired = []
        for c in active:
            created = str(c.get("created") or "")[:10]
            if not created or c.get("last_written"):
                continue
            try:
                age = (datetime.fromisoformat(today) - datetime.fromisoformat(created)).days
            except ValueError:
                continue
            if age >= review_days:
                retired.append({"age_days": age, "issue": c["issue"], "file": c["file"]})
        retired.sort(key=lambda x: -x["age_days"])
    if retired:
        out += ["", f"- **退役候选**（建卡满 {review_days} 天、一次都没接住新闻，ADR-0007）："]
        for c in retired[:3]:
            out += [f"  - {c.get('issue')}（{c.get('file')}，已 {c.get('age_days')} 天）"]
        out += ["  - 只是候选：改 `status: retired` 才生效，机器不自动退役"]

    # ③ 两条线都查过、都没东西：要留一行「查过了」。
    # 这一段此前是静默的：`due` 与 `retired` 都空时 ④ 段只剩「卡总数」，
    # 读者分不清「今天确实没有」与「这段根本没跑」——而本模块的 docstring
    # 早就写着「没有就印『无』，一行『无』比整段消失更有用」。承诺与实现分家。
    if backlog and (backlog.get("issues") or {}) and not due and not retired:
        out += [f"- 台账：{len(backlog.get('issues') or {})} 个议题在跟，无到期未建卡；"
                f"无退役候选（建卡满 {review_days} 天起算）"]
    return out


def _load_card_backlog():
    """加载 `card_backlog` 模块（议题台账唯一实现，ADR-0042/0083）。

    与 `_parse_card_fm` 同样的取舍：导不进来返回 None 而不是崩——简报是每日心跳
    （ADR-0038），台账模块缺失只该让「台账回声」那几行不出现，不该让整份简报消失。
    """
    try:
        here = Path(__file__).resolve().parent
        triage_dir = here.parents[1] / "newsagg-triage" / "scripts"
        if str(triage_dir) not in sys.path:
            sys.path.insert(0, str(triage_dir))
        import card_backlog  # noqa: PLC0415
        return card_backlog
    except Exception:
        return None


def _parse_card_fm(text: str) -> dict:
    """取观点卡 frontmatter（复用 cardfm 唯一实现，ADR-0042）。

    自己再写一份 YAML 解析就会重演 ADR-0042 的三份拷贝漂移。这里 import 失败
    时**返回空 dict 而不是崩**——简报是每日心跳（ADR-0038），
    一个 frontmatter 解析器缺失不该让整份简报消失。
    """
    try:
        here = Path(__file__).resolve().parent
        triage_dir = here.parents[1] / "newsagg-triage" / "scripts"
        if str(triage_dir) not in sys.path:
            sys.path.insert(0, str(triage_dir))
        import cardfm  # noqa: PLC0415
        fm, _body, _ = cardfm.parse_frontmatter(text)
        return fm if isinstance(fm, dict) else {}
    except Exception:
        return {}


def section_actions(publish_recs, candidates, decision, cover_path: Path | None, article_slug: str | None, perf: dict | None = None, run_status: dict | None = None, ledger_path: Path | None = None, cover_report: dict | None = None, photo_line: str = "", date: str = "", root: Path | None = None, all_recs: list[dict] | None = None) -> list[str]:
    out = ["## ⑤ 需你介入的事项", ""]
    any_item = False
    root = root or repo_root()

    tripped = [r for r in publish_recs if r.get("verdict") in
               ("login_lost", "rejected", "publish_failed", "not_published_needs_review")]
    if tripped:
        any_item = True
        r = tripped[-1]
        out += [f"**熔断待处理**：`{r.get('verdict')}`"]
        out += [""]
        if r.get("verdict") == "login_lost":
            out += ["重新扫码：`node index.js auth login`（HOME=<repo>/.home 指向仓内）"]
        if r.get("verdict") == "rejected":
            out += ["内容被平台拒审——检查是否触发合规红线（直接关系信用分，ADR-0013）"]
        if r.get("verdict") == "not_published_needs_review":
            out += ["发布结果未知，请到 mp.toutiao.com 作品列表核实是否已发出（**不要重发**）"]
        out += ["", "解除熔断：修复后删除 `.newsagg/breaker.json`（ADR-0011）", ""]

    drafts = [r for r in publish_recs if r.get("verdict") == "draft_saved"]
    if drafts:
        any_item = True
        out += ["**清理 dry-run 草稿**：mp.toutiao.com → 草稿箱（ADR-0032）", ""]

    if article_slug and cover_path and cover_path.exists():
        any_item = True
        out += [f"**教学副本已就绪**：`outputs/{article_slug}.md`",
                "  你若修改并 push，系统下次运行会 diff 学习（ADR-0026 循环 B）。", ""]

    failed = [f.get("source") for f in ((candidates or {}).get("failures") or [])]
    if failed:
        any_item = True
        out += [f"**信源失效**：{', '.join(map(str, failed))}", ""]

    # 微头条泄漏（ADR-0047）：一次发布动作本该只产出一篇文章。若反查发现同一
    # 标题下还有微头条，说明 `--no-weitoutiao` 没生效——10-14 与 10-18 各发生过一次，
    # 两次都被反查判成 title_found、无人知晓。平台侧无法经本 CLI 删除，
    # 只能人工处置，所以必须在这里显式列出。
    #
    # ⚠️ 这里读的是**全部**账本，不是当天那几条：泄漏一旦发生就永久存在（删不掉），
    # 只在当天简报里提醒一次等于让它消失。提醒在两个终态下才停，而这两个终态
    # **不是同一件事**（ADR-0055）：
    #   `leak_resolved_at`  = 人删掉了那条微头条
    #   `leak_accepted_at`  = 人决定保留（2026-10-22 用户明确表示「保留即可」）
    # 早先只有前者，于是「决定保留」只能被记成「已删除」——账本会说谎，
    # 而账本是复盘时唯一的事实来源。所以宁可多一个字段。
    # ADR-0074：账本读**合并视图**（运行时 + 入库归档）。服务器上没有运行时
    # 账本，如果这里只读 `ledger_path` 指向的运行时文件，「同发了微头条」
    # 「误发待删除」这些**没有过期日期**的事项会在服务器上静默消失。
    # 调用方可以直接传 `all_recs`（已经算好的合并结果）；没传时才回落到
    # 只读 ledger_path —— 那是测试与旧调用方的兼容路径。
    if all_recs is None:
        all_recs = read_ledger_all(ledger_path) if ledger_path else []
    leaks = [r for r in all_recs
             if r.get("weitoutiao_leak")
             and not r.get("leak_resolved_at")
             and not r.get("leak_accepted_at")]
    if leaks:
        any_item = True
        out += ["**同发了微头条，需要你手工删除**（ADR-0047）："]
        for r in leaks:
            out += [f"- {str(r.get('at',''))[:10]}《{r.get('title','')}》"
                    f" ← gid {r.get('weitoutiao_leak')}"]
        out += ["  发布页的「发布得更多收益」默认**未勾选**，旧代码却无条件点了一下、",
                "  反而把它勾上。发布链已改为「先读状态、只在该取消时点、点后读回验证」，",
                "  但已经发出去的删不掉（CLI 无删除能力）。",
                "  处理方式二选一，写进 `.newsagg/publish-ledger.jsonl` 对应记录：",
                "    `\"leak_resolved_at\": \"<日期>\"` —— 你删掉了那条微头条",
                "    `\"leak_accepted_at\": \"<日期>\"` —— 你决定保留它（ADR-0055）",
                "  写了任一个，这条提醒就会停。",
                ""]

    # 误发（ADR-0059）：账本里 `accidental: true` 是「不该发、但已经发出去了」的文章。
    # `count_published_today` 会跳过它（不占当日额度），但**跳过不等于解决**——平台侧
    # 还挂着那篇重复文章，只有人能在 Web 后台删掉。
    #
    # ADR-0059 当时只做到「留在账本里」，没做消费者：简报不读这两个字段，于是系统
    # 自己知道自己误发了，却从不告诉唯一能处理这件事的人。这是同一族缺陷（记录了但
    # 没有实现）的第七次，也是最短命的一次——ADR-0059 写完的第二天就复现了。
    # 与微头条泄漏同理：一旦发生就永久存在，所以每个终态都要显式写回账本才停。
    accidents = [r for r in all_recs if r.get("accidental") and not r.get("deleted_at")]
    if accidents:
        any_item = True
        out += ["**误发了一篇，需要你手工删除**（ADR-0059）："]
        for r in accidents:
            out += [f"- {str(r.get('at',''))[:10]}《{r.get('title','')}》"
                    f" ← gid {r.get('gid','')}"]
        out += ["  这些是绕过「每日 1 篇」上限测试时真的发出去的重复文章。",
                "  发布链本身没有重试，问题出在测试放行路径等于测试发布（ADR-0059）。",
                "  toutiao-ops CLI 没有 delete 命令，只能在头条 Web 后台删：",
                "  创作中心 → 内容管理 → 找到该篇 → 删除。",
                "  删完把 `\"deleted_at\": \"<日期>\"` 写进 `.newsagg/publish-ledger.jsonl` 对应记录，",
                "  这条提醒就会停。**不要**只把 `accidental` 改成 false——那会让账本说谎。",
                ""]

    # 决定保留的那些，只在**做决定那天**确认一次，之后不再出现。
    # 若每天都列一遍，「保留」就变成了另一种形式的提醒——用户要的是安静，
    # 不是换一种措辞的唠叨。事实本身留在账本里，简报不必每天复述。
    #
    # 这一段必须独立于上面的 `if leaks`：同一天完全可能既有「刚决定保留的」，
    # 又有「还没人处理的」。写进 else 分支会让前者在后者存在时静默消失——
    # 而「我昨天让你保留的那两条，今天没出现在简报里」正是最容易被误读成
    # 「指令没生效」的形态。
    accepted_today = [r for r in all_recs
                      if r.get("weitoutiao_leak")
                      and not r.get("leak_resolved_at")
                      and str(r.get("leak_accepted_at", ""))[:10] == date]
    if accepted_today:
        any_item = True
        out += ["**微头条按你的决定保留，不再提醒**（ADR-0055）："]
        for r in accepted_today:
            out += [f"- {str(r.get('at',''))[:10]}《{r.get('title','')}》"
                    f" ← gid {r.get('weitoutiao_leak')}"]
        out += [""]

    # 封面自检（ADR-0044 发现六）：封面质量问题的旧形态是**静默**——自检只回报
    # 一个常量、警告没人读。而「封面只是在复述标题」「缩略图下字太小」都不会让
    # 发布失败，只会让这篇白写。无人值守时没有第二双眼睛，所以必须在这里出现。
    # 数据来自 run_all.sh 存下的 `.newsagg/covers/<date>.report.json`。
    if cover_report:
        warns = cover_report.get("warnings") or []
        probs = cover_report.get("problems") or []
        # 底图来源（ADR-0095 / ADR-0048）：本地生图与 Commons 照片的证据链完全不同。
        # 生图没有许可证可查，硬走「照片账本里查不到」会变成一条每天出现的假告警；
        # 它该被核对的是「这张图画的是不是这篇文章」——那只能靠人看，这里给提示词。
        img = cover_report.get("image") or {}
        is_ai = (cover_report.get("photo_source") == "ai") or bool(img)
        if cover_report.get("photo_enabled") and is_ai:
            any_item = True
            detail = " · ".join(x for x in (
                img.get("model") or "本地生图",
                ("seed %s" % img["seed"]) if img.get("seed") is not None else "",
                ("%.0fs" % float(img["elapsed_sec"])) if img.get("elapsed_sec") else
                ("复用已有图" if img.get("cached") else ""),
            ) if x)
            out += [f"**封面配图（本地生图 / ADR-0095）**：{detail}"]
            prompt = str(img.get("prompt") or "").strip()
            if prompt:
                if len(prompt) > 100:
                    prompt = prompt[:100] + "…"
                out += [f"  - 提示词：{prompt}"]
            out += ["  - 抽查点：这张图画的是不是这篇文章（语义相关性无自动校验）。",
                    ""]
        elif cover_report.get("photo_enabled"):
            any_item = True
            # 兜底照片（ADR-0048）：Commons CC0，必须能回查到许可证与出处。
            out += [f"**封面照片**：{cover_report.get('photo') or ''}"]
            if photo_line:
                out += [f"  - {photo_line}"]
            else:
                out += ["  - （照片账本里查不到这张图的许可证记录——ADR-0048 要求可回查，"
                        "请确认 .newsagg/photos/ledger.jsonl 是否被清空过）"]
            out += [""]
        if warns or probs or cover_report.get("restates_title"):
            any_item = True
            out += ["**封面自检**（ADR-0044）："]
            for p in probs:
                out += [f"- ✗ {p}"]
            for w in warns:
                out += [f"- ! {w}"]
            if cover_report.get("restates_title"):
                out += ["  这张封面没有说出标题以外的任何东西。信息流里标题就印在封面",
                        "  旁边，复述等于浪费了唯一一块视觉位置。修法：写作阶段写",
                        "  `.newsagg/covers/<日期>.json` 给出视觉论据（`--spec`）。"]
            out += [""]

    # 运行失败（ADR-0038）：`.newsagg/run-status.json` 不入库、看守读不到，
    # 所以它必须在这里出现——否则"系统今天跑挂了"就没有任何出口。
    rs = run_status or {}
    if rs and not rs.get("ok"):
        any_item = True
        if str(rs.get("stage") or "") == "daily_limit":
            out += ["**今日额度已用（ADR-0014），本轮未发布**：闸门拦下的，不是故障，系统没有半途而废。",
                    "  处置二选一：① 明天首条通道把它补发（`bash .agents/skills/newsagg-collect/scripts/run_all.sh --date <今天> --after-write --publish`），"
                    "② 留作风格教学副本不补发。**别既补发又跑新选题——会撞同一个日历日闸。**",
                    "  **不要重跑今天的流程，也不要加 `--allow-daily-override`。**",
                    ""]
        else:
            out += [f"**本轮运行未完成**：阶段 `{rs.get('stage')}` — {rs.get('reason')}",
                    "  产出可能不完整。修复后重跑：`bash .agents/skills/newsagg-collect/scripts/run_all.sh`",
                    ""]

    # 降级完成（ADR-0061）：跑完了，但有一处让步。与 ok=0 分开是因为它的处置
    # 完全不同——不需要「修复后重跑」，只需要人知道「这一轮少了什么」。
    # 当前唯一来源是 ① 远端不可达（代理/网络问题），让步是「收尾没 push」。
    degraded = (rs.get("degraded") or "").strip() if rs else ""
    if degraded:
        any_item = True
        out += ["**本轮降级完成**（不是失败，但有一处让步）：", f"- {degraded}", ""]

    # 信源健康（ADR-0021 Decision 四）：Agent-Reach 的 tier-0 渠道体检。
    # 这一段**独立取数**，不依赖采集层的 failed_sources——采集层只知道
    # DailyHotApi 那七个源，而 Agent-Reach 探测的是另外那批深度信源
    # （github / rss / exa / youtube / v2ex / web）。两者互补：前者说
    # 「热榜源挂了」，后者说「热榜源之外的那层也没了」。
    try:
        _sh = _load_source_health()
        _health = _sh.read_health(root)
        _items = _sh.render(_health)
    except Exception:  # noqa: BLE001 —— 体检跑不起来绝不能让简报出不来（ADR-0006）
        _items = []
    if _items:
        any_item = True
        out += _items

    if perf:
        freq = perf.get("frequency") or {}
        if freq.get("downshifted"):

            any_item = True
            out += [f"**系统已自动降频（隔日发文）**，自 {freq.get('since')} 起。",
                    f"  原因：{freq.get('reason') or '（未记录）'}",
                    "  这是 ADR-0010 的设计行为，不是故障——但它会让系统**变得更不活跃**，",
                    "  产出下降本身会掩盖问题的严重性，所以必须在这里告警。",
                    f"  恢复需人工确认：{freq.get('how_to_clear') or '删除 .newsagg/frequency.json'}",
                    ""]

        status = perf.get("status")
        if status and not status.get("ok"):
            any_item = True
            out += [f"**表现数据读回失败**：{status.get('reason')}（阶段 {status.get('stage')}）",
                    "  它和发布链路共用浏览器会话（ADR-0010），因此失败往往与登录态相关；",
                    "  本次运行不受影响，但排序参考与降频判据暂时是旧的。",
                    ""]
            st = status.get("detail") or {}
            if st.get("lock_timeout"):
                out += ["  等待浏览器锁超时——检查是否有残留的锁文件或并发进程（ADR-0030）。", ""]

        # 注入的 cookie 快过期（ADR-0071 残余风险 69）。
        #
        # 为什么这一段值得单独存在：cookie 过期的症状是「纯 HTTP 全部 401，
        # 浏览器后端还好」——那个现象看起来像代码坏了，不像凭证过期，
        # 于是会去查代码而不是查证书。而过期**之前**是唯一能从容处理的时候。
        #
        # 判据在 performance 那边算（那里知道 cookie 文件在哪、有没有过期时间），
        # 这里只负责呈现——同 ADR-0021 的分工：算在产生数据的地方，说在简报里。
        _ck = (status or {}).get("cookie_expiry") or {}
        if _ck.get("level") in ("expiring", "expired"):
            any_item = True
            out += [f"**注入的 cookie {_ck.get('level') == 'expired' and '已过期' or '快过期'}**"
                    f"（ADR-0071）：{_ck.get('message')}",
                    "  纯 HTTP 链路（表现数据、登录预检、反查）依赖它。",
                    "  重新导出：",
                    "    python3 scripts/export-cookies.py --browser chrome "
                    "--out .newsagg/toutiao-cookies.json",
                    "    scp .newsagg/toutiao-cookies.json <服务器>:/root/.newsagg/toutiao-cookies.json",
                    "    ssh <服务器> 'chmod 600 /root/.newsagg/toutiao-cookies.json'",
                    ""]

    if not any_item:
        out += ["无。", ""]
    return out


def section_judgment_review(root: Path, date: str, slug: str | None) -> list[str]:
    """⑥ 今日判断复盘（ADR-0097）：把今天那条判断摆到人面前。

    它是「机器判 + 人事后反馈」里**人的那一端**：没有这一段，手感就没有入口，
    反方句式会退化成机器自说自话。所以它只负责呈现与邀请，不评分、不判定。

    刻意放在 ①–⑤ 之后：ADR-0019 的五段是心跳结构，看守按序号校验；
    追加第六段不改那五段，心跳不受影响。
    """
    out = ["## ⑥ 今日判断复盘", ""]

    claim_text = ""
    plan = root / "growth" / "data" / f"plan-{date}.md"
    if plan.exists():
        text = plan.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^#{1,6}[ \t]*判断（反方句式）[ \t]*$", text, re.MULTILINE)
        if m:
            rest = text[m.end():].lstrip("\r\n")
            sm = re.search(r"^#", rest, re.MULTILINE)
            claim_text = (rest[:sm.start()] if sm else rest).strip()

    title = ""
    md = None
    if slug:
        cand = root / "outputs" / f"{slug}.md"
        md = cand if cand.exists() else None
    if md is None:
        outs = sorted((root / "outputs").glob(f"{date}-*.md"))
        md = outs[-1] if outs else None
    if md is not None:
        for line in md.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break

    if claim_text:
        out += ["**写作前写下的判断**（成稿首段应就是它）：", "",
                f"> {claim_text}", ""]
    else:
        out += ["**没有判断段**：今天的 plan 里缺 `## 判断（反方句式）`，"
                "即 09:00 没过内涵门（ADR-0097）。", ""]

    if title:
        out += [f"**标题**：{title}", ""]

    out += ["回一句「这篇薄在哪」，即落成 `growth/RULES.md` 的一条修改；"
            "不回视为默认接受。", ""]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="生成五段式简报（ADR-0019）")
    ap.add_argument("--date", default=None, help="日期 YYYY-MM-DD，默认今天")
    ap.add_argument("--out", default=None)
    ap.add_argument("--stdout", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    root = repo_root()
    now = datetime.now(CST)
    date = args.date or f"{now:%Y-%m-%d}"

    cand = read_json(root / ".newsagg" / "candidates" / f"{date}.json")
    dec_path = root / ".newsagg" / "triage" / f"{date}-decision.json"
    decision = read_json(dec_path)
    # 分拣**输入包**（不只是决策）：位次趋势的覆盖率只存在于这里（ADR-0056）。
    # 决策文件里只有模型写下的 ranking_note，看不出「这一轮到底有没有 trend 可用」——
    # 而简报的职责正是让人一眼看出信号是否退化。
    triage_input = read_json(root / ".newsagg" / "triage" / f"{date}-input.json")
    # ADR-0074：读合并视图（运行时账本 + 入库归档）。服务器上没有运行时
    # 账本，只读它会漏掉另一个环境发过的文章——「今天发了什么」会空着。
    merged_ledger = read_merged(root)
    publish_recs = [r for r in merged_ledger
                    if str(r.get("at", "")).startswith(date)]

    # 找当日成稿与封面
    slug = None
    cover = None
    if decision:
        d = decision.get("decision", decision)
        ev = (d.get("event") or {}).get("summary", "")
        # 成稿 slug 约定：<date>-<theme>；从 outputs 里按日期前缀找
        outs = sorted((root / "outputs").glob(f"{date}-*.md"))
        if outs:
            slug = outs[-1].stem
            c = root / "outputs" / "covers" / f"{slug}.png"
            cover = c if c.exists() else None

    lines = [f"# NewsAgg 简报 {date}", ""]
    perf = read_performance(root)
    run_status = read_run_status(root, date)
    lines += section_conclusion(decision, publish_recs, date, perf, run_status)
    # 议题台账（ADR-0083）：简报的两处回声——②概览里每个「无卡可接」条目的
    # 第几次出现，以及④资产里的到期议题与退役候选。都从**同一份输入包**取，
    # 而输入包本来就已在这里读进来了（只差没用）。台账文件缺失时退化为 None，
    # 两处都按「没有台账」渲染——不会凭空造出「第 1 次」。
    backlog = (triage_input or {}).get("backlog")
    lines += section_overview(cand, decision, (triage_input or {}).get("trend_summary"), backlog)
    lines += section_article(decision, publish_recs, root / ".newsagg" / "bodies", perf)
    lines += section_assets(decision, root / "knowledge" / "cards", slug, backlog, date)
    cover_report = read_json(root / ".newsagg" / "covers" / f"{date}.report.json")
    lines += section_actions(publish_recs, cand, decision, cover, slug, perf, run_status,
                             ledger_path=root / ".newsagg" / "publish-ledger.jsonl",
                             all_recs=merged_ledger,
                             cover_report=cover_report,
                             photo_line=_photo_attribution(
                                 root, (cover_report or {}).get("photo_path") or ""),
                             date=date, root=root)

    # ⑥ 是追加段（ADR-0097），不移动 ①–⑤：看守按序号校验心跳（ADR-0038）。
    lines += section_judgment_review(root, date, slug)

    lines += ["---", f"*生成于 {now.isoformat()} ｜ 时区 Asia/Shanghai*"]
    md = "\n".join(lines)

    if args.stdout:
        print(md)
        return 0

    out = Path(args.out) if args.out else root / "reports" / f"{date}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")

    print(json.dumps({
        "ok": True, "out": str(out), "date": date,
        "has_decision": decision is not None,
        "has_candidates": cand is not None,
        "publish_records": len(publish_recs),
        "performance_available": bool(perf.get("available")),
        "run_ok": run_status.get("ok") if run_status else None,
        "sections": 6,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
